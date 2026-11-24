import os
import subprocess
import sys

import pytest
from conftest import ROOT, load_script, read_only_json

ps = load_script("ashare-position-sizer", "position_sizer")
SCRIPT = ROOT / "skills" / "ashare-position-sizer" / "scripts" / "position_sizer.py"
PREFIX = "ashare-position-sizer_"


def _data(out, *args) -> dict:
    assert ps.main([*args, "--output-dir", str(out)]) == 0
    return read_only_json(out, PREFIX)["data"]


def test_story_basic(tmp_path, capsys):
    assert ps.main(["--capital", "100000", "--risk-pct", "1", "--entry", "10", "--stop", "9.5",
                    "--output-dir", str(tmp_path)]) == 0
    md = capsys.readouterr().out
    for s in ["2000 股（20 手）", "20,000.00 元", "20.00%", "1,000.00 元", "10.50", "11.00", "11.50",
              "T+1 与跌停限制下可能无法按止损价卖出，实际亏损可能大于计算值"]:
        assert s in md
    assert "建议买入" not in md and "回放模式" not in md
    d = read_only_json(tmp_path, PREFIX)["data"]
    assert (d["shares"], d["position_value"], d["position_pct"], d["max_loss"]) == (2000, 20000.0, 20.0, 1000.0)
    assert d["targets"] == {"r1": 10.5, "r2": 11.0, "r3": 11.5}
    assert d["capped_by"] is None and d["risk_budget"] == 1000.0 and d["risk_per_share"] == 0.5


def test_star_market_333(tmp_path, capsys):
    d = _data(tmp_path, "--capital", "100000", "--risk-pct", "1", "--entry", "50", "--stop", "47",
              "--code", "688981")
    assert d["shares"] == 333
    assert (d["lot_rule"]["min"], d["lot_rule"]["step"]) == (200, 1)
    md = capsys.readouterr().out
    assert "333 股" in md and "手）" not in md
    assert list(tmp_path.glob(f"{PREFIX}688981_*.json"))


def test_lot_rules():
    def ms(code, lot=None):
        r = ps.lot_rule(code, lot)
        return r["min"], r["step"]

    assert ms("830799") == ms("920001") == ms("430047") == (100, 1)
    assert ms("688981") == ms("689009") == (200, 1)
    assert ms("600000") == ms(None) == ms("300750") == (100, 100)
    assert ms("00700", 500) == (500, 500)
    assert ps.lot_rule("00700", 500)["market"] == "HK"
    with pytest.raises(ps.ac.UsageError, match="港股每手股数不统一，请用 --lot 指定"):
        ps.lot_rule("00700", None)
    with pytest.raises(ps.ac.UsageError):
        ps.lot_rule("00700", 0)


def test_below_min_lot_is_zero(tmp_path):
    assert ps.main(["--capital", "10000", "--entry", "50", "--stop", "47", "--code", "688981",
                    "--output-dir", str(tmp_path)]) == 0
    doc = read_only_json(tmp_path, PREFIX)
    assert doc["data"]["shares"] == 0 and doc["data"]["max_loss"] == 0
    assert doc["warnings"]


def test_float_error_does_not_lose_a_lot(tmp_path):
    d = _data(tmp_path, "--capital", "100000", "--risk-pct", "1", "--entry", "1.3", "--stop", "1.2")
    assert d["shares"] == 10000


def test_risk_per_share_not_rounded_before_sizing(tmp_path):
    # 每股风险 0.00104：先四舍五入成 0.001 再算会得到 100000 股、实际亏损 104 元，超出 100 元风险预算
    d = _data(tmp_path, "--capital", "100000", "--risk-pct", "0.1", "--entry", "1", "--stop", "0.99896")
    assert d["shares"] == 96100 and d["risk_per_share"] == 0.00104 and d["capped_by"] is None
    assert d["shares"] * (1 - 0.99896) <= d["risk_budget"] == 100.0 and d["max_loss"] == 99.94


@pytest.mark.parametrize("entry,stop,risk_pct", [("1", "0.99896", "0.1"), ("10.3", "9.8", "1"), ("3.33", "3.17", "0.7"),
                                                 ("12.34", "11.111", "2"), ("7.77", "7.769", "0.05")])
def test_max_loss_within_budget(tmp_path, entry, stop, risk_pct):
    d = _data(tmp_path, "--capital", "100000", "--risk-pct", risk_pct, "--entry", entry, "--stop", stop)
    exact = d["shares"] * (float(entry) - float(stop))
    assert exact <= d["risk_budget"] + 1e-6 and d["max_loss"] == round(exact, 2)
    assert (d["shares"] + 100) * (float(entry) - float(stop)) > d["risk_budget"] or d["capped_by"]


@pytest.mark.parametrize("capital,shares", [("360000", 72000), ("1000000000", 200000000)])
def test_float_noise_does_not_lose_a_share(tmp_path, capital, shares):
    # 4.07 - 4.02 在二进制浮点里略大于 0.05，3600 / 它 = 71999.999…，按 1 股递增时不能因此少算一股
    d = _data(tmp_path, "--capital", capital, "--entry", "4.07", "--stop", "4.02", "--code", "688001")
    assert (d["shares"], d["capped_by"]) == (shares, None)


@pytest.mark.parametrize("entry,shares", [("10.0000000000000001", 1900), ("10." + "0" * 40 + "1", 1900),
                                          ("10." + "0" * 40, 2000)])
def test_input_precision_kept(tmp_path, entry, shares):
    # float 会把 10.0000000000000001 读成 10：2000 股按实际买入价的亏损超出 1000 元风险预算
    d = _data(tmp_path, "--capital", "100000", "--risk-pct", "1", "--entry", entry, "--stop", "9.5")
    assert d["shares"] == shares and d["max_loss"] <= d["risk_budget"] == 1000.0 and d["entry"] == 10.0


def test_params_record_exact_inputs(tmp_path, capsys):
    # 按 JSON 记录的参数重跑，得到同样的股数；float 会把买入价记成 10.0，重跑得 2000 股
    assert ps.main(["--capital", "1E+5", "--risk-pct", "1", "--entry", "10.0000000000000001", "--stop", "9.5",
                    "--output-dir", str(tmp_path / "a")]) == 0
    md = capsys.readouterr().out
    doc = read_only_json(tmp_path / "a", PREFIX)
    p = doc["params"]
    assert (p["capital"], p["risk_pct"], p["entry"], p["stop"], p["stop_pct"]) == ("1E+5", "1", "10.0000000000000001",
                                                                                   "9.5", None)
    assert "| 买入价 | 10.0000000000000001 |" in md and "| 总资金 | 100,000.00 元 |" in md
    argv = [x for k in ("capital", "risk_pct", "max_position_pct", "entry", "stop") for x in (f"--{k.replace('_', '-')}", p[k])]
    assert ps.main([*argv, "--output-dir", str(tmp_path / "b")]) == 0
    assert read_only_json(tmp_path / "b", PREFIX)["data"] == doc["data"] and doc["data"]["shares"] == 1900


@pytest.mark.parametrize("args", [["--entry", "10." + "0" * 1000 + "1", "--stop", "9.5"],
                                  ["--entry", "10", "--stop", "9.5", "--risk-pct", "1e-999999999"],
                                  ["--entry", "10", "--stop", "sNaN"], ["--entry", "10", "--stop", "abc"],
                                  ["--entry", "1e100000000", "--stop-pct", "5"]])
def test_unsupported_precision_rejected(tmp_path, capsys, args):
    assert ps.main(["--capital", "100000", *args, "--output-dir", str(tmp_path)]) == 2
    err = capsys.readouterr().err
    assert any(m in err for m in ("小数位数不能超过 1000 位", "不是有效的数字", "数字过大")) and "Traceback" not in err


def test_tiny_risk_is_valid(tmp_path):
    d = _data(tmp_path, "--capital", "100000", "--entry", "10", "--stop", "9.99999")
    assert (d["shares"], d["capped_by"], d["max_loss"]) == (10000, "capital", 0.1)


def test_capped(tmp_path):
    base = ["--capital", "100000", "--risk-pct", "5", "--entry", "10", "--stop", "9.9"]
    d = _data(tmp_path / "a", *base)
    assert (d["shares"], d["capped_by"]) == (10000, "capital")
    d = _data(tmp_path / "b", *base, "--max-position-pct", "10")
    assert (d["shares"], d["capped_by"]) == (1000, "max_position_pct")


def test_target_profit_uses_full_precision(tmp_path, capsys):
    # 每股风险 0.1234567 有 7 位小数，按取整到 6 位的值乘股数，1R 盈利会和最大亏损差出几十元
    d = _data(tmp_path, "--capital", "1000000000", "--entry", "1.2345678", "--stop", "1.1111111")
    md = capsys.readouterr().out
    assert d["max_loss"] == 9999992.7 and "| 1R | 1.36 | 9,999,992.70 元 |" in md
    assert "| 3R | 1.60 | 29,999,978.10 元 |" in md


def test_stop_pct(tmp_path):
    d = _data(tmp_path, "--capital", "100000", "--entry", "10", "--stop-pct", "5")
    assert d["stop"] == 9.5 and d["shares"] == 2000


@pytest.mark.parametrize("capital,entry,pct,stop,shares", [("70000", "10", "7", "9.3", 1000),
                                                       ("66000", "3.3", "10", "2.97", 2000)])
def test_stop_pct_equals_explicit_stop(tmp_path, capital, entry, pct, stop, shares):
    # 浮点下 10 × (1 − 0.07) = 9.299999…，每股风险略大于 0.7，会少算一手
    base = ["--capital", capital, "--entry", entry, "--code", "688001"]
    by_pct, by_stop = _data(tmp_path / "pct", *base, "--stop-pct", pct), _data(tmp_path / "stop", *base, "--stop", stop)
    assert by_pct["stop"] == float(stop) and by_pct["shares"] == by_stop["shares"] == shares


def test_stop_pct_story_lot(tmp_path):
    d = _data(tmp_path, "--capital", "70000", "--entry", "10", "--stop-pct", "7")
    assert (d["stop"], d["shares"], d["max_loss"]) == (9.3, 1000, 700.0)


@pytest.mark.parametrize("args,msg", [
    (["--capital", "1e40", "--entry", "10", "--stop", "9"], "资金不能超过"),
    (["--capital", "1000000000001", "--entry", "10", "--stop", "9"], "资金不能超过"),
    (["--capital", "100000", "--entry", "0.0009", "--stop", "0.0001", "--code", "00700", "--lot", "100"], "买入价必须在"),
    (["--capital", "100000", "--entry", "0.009", "--stop", "0.001"], "买入价必须在 0.01 到"),
    (["--capital", "100000", "--entry", "1e-300", "--stop", "1e-301"], "买入价必须在"),
    (["--capital", "100000", "--entry", "1000001", "--stop", "9"], "买入价必须在"),
])
def test_out_of_range_rejected(tmp_path, capsys, args, msg):
    assert ps.main([*args, "--output-dir", str(tmp_path)]) == 2
    err = capsys.readouterr().err
    assert msg in err and "Traceback" not in err and not list(tmp_path.iterdir())


def test_range_limits_accepted(tmp_path):
    d = _data(tmp_path / "a", "--capital", "1000000000000", "--entry", "0.01", "--stop", "0.005", "--code", "688001")
    assert (d["shares"], d["capped_by"]) == (2000000000000, None)
    d = _data(tmp_path / "hk", "--capital", "100000", "--entry", "0.001", "--stop", "0.0006", "--code", "00700",
              "--lot", "1000")
    assert (d["shares"], d["targets"]["r1"]) == (2500000, 0.001)
    d = _data(tmp_path / "b", "--capital", "1000000000000", "--entry", "1000000", "--stop", "999999.999")
    assert (d["shares"], d["capped_by"]) == (1000000, "capital")


@pytest.mark.parametrize("args", [
    ["--capital", "-1", "--entry", "10", "--stop", "9.5"],
    ["--capital", "inf", "--entry", "10", "--stop", "9.5"],
    ["--capital", "100000", "--entry", "nan", "--stop", "9.5"],
    ["--capital", "100000", "--entry", "10", "--stop", "0"],
    ["--capital", "100000", "--entry", "10", "--stop", "9.5", "--risk-pct", "0"],
    ["--capital", "100000", "--entry", "10", "--stop", "9.5", "--risk-pct", "101"],
    ["--capital", "100000", "--entry", "10", "--stop", "9.5", "--max-position-pct", "0"],
    ["--capital", "100000", "--entry", "10", "--stop-pct", "100"],
    ["--capital", "100000", "--entry", "10", "--stop-pct", "0"],
    ["--capital", "100000", "--entry", "10", "--stop", "9.5", "--stop-pct", "5"],
    ["--capital", "100000", "--entry", "10"],
    ["--capital", "100000", "--entry", "10", "--stop", "9.5", "--code", "abc"],
])
def test_bad_inputs(tmp_path, capsys, args):
    assert ps.main([*args, "--output-dir", str(tmp_path)]) == 2
    captured = capsys.readouterr()
    assert "Traceback" not in captured.err and captured.out == ""


@pytest.mark.parametrize("stop", ["10.5", "10", "10.00001"])
def test_stop_not_below_entry(tmp_path, capsys, stop):
    assert ps.main(["--capital", "100000", "--entry", "10", "--stop", stop, "--output-dir", str(tmp_path)]) == 2
    err = capsys.readouterr().err
    assert "止损价必须低于买入价" in err and "Traceback" not in err


def test_hk(tmp_path, capsys):
    assert ps.main(["--capital", "100000", "--entry", "300", "--stop", "290", "--code", "00700",
                    "--output-dir", str(tmp_path)]) == 2
    assert "港股每手股数不统一" in capsys.readouterr().err
    d = _data(tmp_path, "--capital", "100000", "--entry", "300", "--stop", "290", "--code", "00700", "--lot", "100")
    assert d["shares"] > 0 and d["shares"] % 100 == 0
    md = capsys.readouterr().out
    assert "港元" in md and "300.000" in md and f"（{d['shares'] // 100} 手）" in md


def test_runs_without_pandas_or_akshare(tmp_path):
    code = ("import sys, runpy; sys.modules['pandas'] = None; sys.modules['akshare'] = None; "
            f"sys.path.insert(0, r'{SCRIPT.parent}'); sys.argv = ['x', '--capital', '100000', '--entry', '10', "
            f"'--stop', '9.5', '--output-dir', r'{tmp_path}']; runpy.run_path(r'{SCRIPT}', run_name='__main__')")
    assert subprocess.run([sys.executable, "-c", code], capture_output=True).returncode == 0


def test_cli_stdout_is_utf8_when_piped(tmp_path):
    env = {k: v for k, v in os.environ.items() if k not in ("PYTHONIOENCODING", "PYTHONUTF8")}
    r = subprocess.run([sys.executable, str(SCRIPT), "--capital", "100000", "--entry", "10", "--stop", "9.5",
                        "--output-dir", str(tmp_path)], capture_output=True, env=env)
    assert r.returncode == 0 and "计算股数" in r.stdout.decode("utf-8") and b"Traceback" not in r.stderr


def test_position_pct_from_exact_value(tmp_path, capsys):
    d = _data(tmp_path, "--capital", "0.015", "--entry", "0.001", "--stop", "0.0005", "--risk-pct", "100",
              "--code", "00700", "--lot", "1")
    assert (d["shares"], d["position_pct"], d["position_value"], d["capped_by"]) == (15, 100.0, 0.02, "capital")
    md = capsys.readouterr().out
    assert "占总资金：100.00%" in md and "仓位金额：0.02 港元" in md
