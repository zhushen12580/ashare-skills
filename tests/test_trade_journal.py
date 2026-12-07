import os
import subprocess
import sys
from datetime import date

import pytest
from conftest import ROOT, csv_rows, load_script, read_only_json

tj = load_script("ashare-trade-journal", "trade_journal")
SCRIPT = ROOT / "skills" / "ashare-trade-journal" / "scripts" / "trade_journal.py"
PREFIX = "ashare-trade-journal_"

STORY = [
    ["--date", "2026-11-02", "--code", "000001", "--side", "buy", "--price", "10", "--qty", "1000", "--fee", "5"],
    ["--date", "2026-11-03", "--code", "600000", "--side", "buy", "--price", "8", "--qty", "500", "--fee", "5"],
    ["--date", "2026-11-10", "--code", "000001", "--side", "sell", "--price", "11", "--qty", "1000", "--fee", "10"],
    ["--date", "2026-11-12", "--code", "600000", "--side", "sell", "--price", "7.5", "--qty", "500", "--fee", "5"],
    ["--date", "2026-11-13", "--code", "600519", "--side", "buy", "--price", "1500", "--qty", "100", "--fee", "5"]]


def _add(j, *args) -> int:
    return tj.main(["add", "--journal", str(j), *args])


def _story(j):
    for a in STORY:
        assert _add(j, *a) == 0


def _report(j, out, *args) -> dict:
    assert tj.main(["report", "--journal", str(j), "--output-dir", str(out), *args]) == 0
    return read_only_json(out, PREFIX)["data"]


def test_story_report(tmp_path, capsys):
    j = tmp_path / "j.csv"
    _story(j)
    assert tj.main(["report", "--journal", str(j), "--output-dir", str(tmp_path)]) == 0
    md = capsys.readouterr().out
    for s in ["平仓笔数：2 笔", "已实现盈亏合计：725.00 元", "胜率：50.00%", "盈亏比：3.79", "最大单笔亏损：-260.00 元",
              "1500.05"]:
        assert s in md
    assert "建议买入" not in md and "回放模式" not in md
    d = read_only_json(tmp_path, PREFIX)["data"]
    s = d["summary"]
    assert (s["trades"], s["total_pnl"], s["win_rate"], s["payoff_ratio"], s["max_loss"]) == (2, 725.0, 50.0, 3.79, -260.0)
    assert (s["wins"], s["losses"], s["avg_win"], s["avg_loss"]) == (1, 1, 985.0, -260.0)
    assert s["currency"] == "CNY" and d["by_currency"] == [{"currency": "CNY", **{k: v for k, v in s.items()
                                                                                  if k != "currency"}}]
    assert [c["pnl"] for c in d["closed"]] == [985.0, -260.0]
    assert d["closed"][0] == {"date": "2026-11-10", "code": "000001", "currency": "CNY", "qty": 1000, "cost": 10005.0,
                              "proceeds": 10990.0, "pnl": 985.0, "pnl_pct": 9.85}
    assert d["by_code"] == [{"code": "000001", "currency": "CNY", "trades": 1, "pnl": 985.0},
                            {"code": "600000", "currency": "CNY", "trades": 1, "pnl": -260.0}]
    assert d["open_positions"] == [{"code": "600519", "currency": "CNY", "qty": 100, "avg_cost": 1500.05}]


def test_add_prints_confirmation(tmp_path, capsys):
    assert _add(tmp_path / "j.csv", *STORY[0]) == 0
    assert capsys.readouterr().out.strip() == "已记录：2026-11-02 买入 000001 1000 股 @ 10.00，费用 5.00"


def test_add_normalizes_code_and_defaults(tmp_path, monkeypatch):
    monkeypatch.setattr(tj.ac, "today_cn", lambda: date(2026, 11, 20))
    j = tmp_path / "j.csv"
    assert _add(j, "--code", "sh600519", "--side", "buy", "--price", "1500", "--qty", "100", "--note", "a,\"b\"") == 0
    assert csv_rows(j) == [{"date": "2026-11-20", "code": "600519", "side": "buy", "price": "1500", "qty": "100",
                            "fee": "0", "note": "a,\"b\""}]  # 价格按输入原样写入


@pytest.mark.parametrize("note", ["=1+1", "+1", "-止损", "@SUM(A1)", "\t=1", "\r=1", "'=1", "'普通", "''", "普通 =1"])
def test_note_formula_is_inert_and_round_trips(tmp_path, note):
    j = tmp_path / "j.csv"
    assert _add(j, *STORY[0], f"--note={note}") == 0  # 「-止损」要用 = 连写，否则 argparse 当成选项
    stored = csv_rows(j)[0]["note"]
    assert not stored.startswith(tj.FORMULA_PREFIXES)  # Excel 不会把它当公式
    assert tj.load(j)[0]["note"] == note


def test_note_from_old_journal_kept(tmp_path):
    j = tmp_path / "j.csv"
    j.write_text("date,code,side,price,qty,fee,note\n2026-11-02,000001,buy,10,100,0,'引号开头\n", encoding="utf-8-sig")
    assert tj.load(j)[0]["note"] == "'引号开头"


def test_mixed_currencies_not_summed(tmp_path, capsys):
    j = tmp_path / "j.csv"
    for code in ("00700", "600519"):
        assert _add(j, "--date", "2026-11-23", "--code", code, "--side", "buy", "--price", "10", "--qty", "100") == 0
        assert _add(j, "--date", "2026-11-23", "--code", code, "--side", "sell", "--price", "11", "--qty", "100") == 0
    assert _add(j, "--date", "2026-11-23", "--code", "00700", "--side", "buy", "--price", "10", "--qty", "100") == 0
    capsys.readouterr()
    d = _report(j, tmp_path / "out")
    s = d["summary"]
    assert (s["trades"], s["wins"], s["win_rate"], s["currency"]) == (2, 2, 100.0, None)
    assert s["total_pnl"] is None and s["avg_win"] is None and s["payoff_ratio"] is None
    assert [(b["currency"], b["trades"], b["total_pnl"]) for b in d["by_currency"]] == [("CNY", 1, 100.0), ("HKD", 1, 100.0)]
    assert [c["currency"] for c in d["closed"]] == ["HKD", "CNY"]
    assert [(b["code"], b["currency"]) for b in d["by_code"]] == [("00700", "HKD"), ("600519", "CNY")]
    assert d["open_positions"] == [{"code": "00700", "currency": "HKD", "qty": 100, "avg_cost": 10.0}]
    md = capsys.readouterr().out
    assert "200.00" not in md and "不做汇率换算" in md
    assert "| 港元 | 1 | 100.00% | 100.00 港元 |" in md and "| 人民币元 | 1 | 100.00% | 100.00 元 |" in md


def test_hk_only_labels_hkd(tmp_path, capsys):
    j = tmp_path / "j.csv"
    assert _add(j, "--date", "2026-11-23", "--code", "00700", "--side", "buy", "--price", "10", "--qty", "100") == 0
    assert _add(j, "--date", "2026-11-23", "--code", "00700", "--side", "sell", "--price", "11", "--qty", "100") == 0
    capsys.readouterr()
    d = _report(j, tmp_path / "out")
    assert (d["summary"]["currency"], d["summary"]["total_pnl"]) == ("HKD", 100.0)
    assert "已实现盈亏合计：100.00 港元" in capsys.readouterr().out


def test_oversell_rejected(tmp_path, capsys):
    j = tmp_path / "j.csv"
    _story(j)
    before = j.read_bytes()
    assert _add(j, "--code", "000001", "--side", "sell", "--price", "12", "--qty", "100") == 2
    err = capsys.readouterr().err
    assert "卖出数量超过持仓" in err and "Traceback" not in err
    assert j.read_bytes() == before and len(j.read_text(encoding="utf-8-sig").splitlines()) == 6


def test_backdated_sell_rejected(tmp_path):
    j = tmp_path / "j.csv"
    assert _add(j, "--date", "2026-11-05", "--code", "000001", "--side", "buy", "--price", "10", "--qty", "100") == 0
    assert _add(j, "--date", "2026-11-04", "--code", "000001", "--side", "sell", "--price", "10", "--qty", "100") == 2


def test_same_day_buy_then_sell_ok(tmp_path):
    j = tmp_path / "j.csv"
    assert _add(j, "--date", "2026-11-05", "--code", "000001", "--side", "buy", "--price", "10", "--qty", "100") == 0
    assert _add(j, "--date", "2026-11-05", "--code", "000001", "--side", "sell", "--price", "11", "--qty", "100") == 0


def test_replay_message():
    rows = [{"date": date(2026, 11, 5), "code": "000001", "side": "buy", "price": 10.0, "qty": 100, "fee": 0.0},
            {"date": date(2026, 11, 6), "code": "000001", "side": "sell", "price": 10.0, "qty": 300, "fee": 0.0}]
    with pytest.raises(tj.ac.UsageError, match="卖出数量超过持仓：000001 在 2026-11-06 持仓 100 股，卖出 300 股"):
        tj.replay(rows)


def test_csv_format(tmp_path):
    j = tmp_path / "j.csv"
    _story(j)
    raw = j.read_bytes()
    assert raw.startswith(b"\xef\xbb\xbf") and raw.count(b"\xef\xbb\xbf") == 1
    lines = raw.decode("utf-8-sig").splitlines()
    assert lines[0] == "date,code,side,price,qty,fee,note" and len(lines) == 6


def test_append_after_missing_final_newline(tmp_path):
    j = tmp_path / "j.csv"
    j.write_text("date,code,side,price,qty,fee,note\n2026-11-02,000001,buy,10,1000,5,", encoding="utf-8")
    assert _add(j, *STORY[2]) == 0
    assert [r["side"] for r in csv_rows(j)] == ["buy", "sell"]


def test_fifo_partial(tmp_path):
    j = tmp_path / "j.csv"
    for a in [["--date", "2026-11-02", "--side", "buy", "--price", "10", "--qty", "100", "--fee", "1"],
              ["--date", "2026-11-03", "--side", "buy", "--price", "12", "--qty", "100", "--fee", "1"],
              ["--date", "2026-11-04", "--side", "sell", "--price", "13", "--qty", "150", "--fee", "3"]]:
        assert _add(j, "--code", "300750", *a) == 0
    closed, open_positions = tj.replay(tj.load(j))
    assert (closed[0]["cost"], closed[0]["proceeds"], closed[0]["pnl"]) == (1601.5, 1947.0, 345.5)
    assert open_positions == [{"code": "300750", "currency": "CNY", "qty": 50, "avg_cost": 12.01}]


def test_sub_cent_pnl_classified_before_rounding(tmp_path, capsys):
    # 港股 1.001 买、1.002 卖赚 0.001 港元：先取整到分会变成 0，被算成既不盈利也不亏损
    j = tmp_path / "j.csv"
    assert _add(j, "--date", "2026-11-02", "--code", "00700", "--side", "buy", "--price", "1.001", "--qty", "1") == 0
    assert _add(j, "--date", "2026-11-03", "--code", "00700", "--side", "sell", "--price", "1.002", "--qty", "1") == 0
    s = _report(j, tmp_path / "out")["summary"]
    assert (s["trades"], s["wins"], s["losses"], s["win_rate"], s["total_pnl"]) == (1, 1, 0, 100.0, 0.0)
    assert "胜率：100.00%" in capsys.readouterr().out


@pytest.mark.parametrize("sell,pnl", [("1.005", 0.01), ("1.015", 0.02), ("0.995", -0.01)])
def test_cents_round_half_up(tmp_path, sell, pnl):
    # 金额按四舍五入保留到分，不用银行家舍入（0.005 → 0.01，不是 0.00）
    j = tmp_path / "j.csv"
    assert _add(j, "--date", "2026-11-02", "--code", "00700", "--side", "buy", "--price", "1", "--qty", "1") == 0
    assert _add(j, "--date", "2026-11-03", "--code", "00700", "--side", "sell", "--price", sell, "--qty", "1") == 0
    d = _report(j, tmp_path / "out")
    assert (d["closed"][0]["pnl"], d["summary"]["total_pnl"]) == (pnl, pnl)


def test_break_even_is_neither_win_nor_loss(tmp_path):
    # 浮点下 0.1 + 0.2 ≠ 2 × 0.15，按完整精度比较时打平的交易会被算成亏损
    j = tmp_path / "j.csv"
    for a in [["--date", "2026-11-02", "--side", "buy", "--price", "0.1", "--qty", "1"],
              ["--date", "2026-11-02", "--side", "buy", "--price", "0.2", "--qty", "1"],
              ["--date", "2026-11-03", "--side", "sell", "--price", "0.15", "--qty", "2"],
              ["--date", "2026-11-04", "--side", "buy", "--price", "10", "--qty", "3", "--fee", "1"],
              ["--date", "2026-11-05", "--side", "sell", "--price", "10.5", "--qty", "3", "--fee", "0.5"]]:
        assert _add(j, "--code", "00700", *a) == 0
    d = _report(j, tmp_path / "out")
    assert [c["pnl"] for c in d["closed"]] == [0.0, 0.0]
    assert (d["summary"]["wins"], d["summary"]["losses"], d["summary"]["win_rate"]) == (0, 0, 0.0)


def test_report_date_filter(tmp_path):
    j = tmp_path / "j.csv"
    _story(j)
    d = _report(j, tmp_path / "a", "--start", "2026-11-11")
    assert (d["summary"]["trades"], d["summary"]["total_pnl"]) == (1, -260.0)
    assert [p["code"] for p in d["open_positions"]] == ["600519"]
    d = _report(j, tmp_path / "b", "--end", "2026-11-10")
    assert [c["code"] for c in d["closed"]] == ["000001"]
    assert list((tmp_path / "b").glob(f"{PREFIX}20261110.json"))


def test_report_bad_range(tmp_path, capsys):
    j = tmp_path / "j.csv"
    _story(j)
    assert tj.main(["report", "--journal", str(j), "--start", "2026-11-12", "--end", "2026-11-11",
                    "--output-dir", str(tmp_path)]) == 2


def test_report_missing_journal(tmp_path, capsys):
    assert tj.main(["report", "--journal", str(tmp_path / "nope.csv"), "--output-dir", str(tmp_path)]) == 2
    err = capsys.readouterr().err
    assert "找不到交易日志" in err and "Traceback" not in err


def test_empty_journal_report(tmp_path, capsys):
    j = tmp_path / "j.csv"
    j.write_text("date,code,side,price,qty,fee,note\n", encoding="utf-8-sig")
    d = _report(j, tmp_path / "out")
    assert d["summary"]["trades"] == 0
    assert d["summary"]["win_rate"] is None and d["summary"]["payoff_ratio"] is None
    assert d["closed"] == [] and d["open_positions"] == []
    md = capsys.readouterr().out
    assert "平仓笔数：0 笔" in md and "盈亏比：-" in md and "（无数据）" in md


@pytest.mark.parametrize("text", [
    "date,code,side,price,qty\n",
    "",
    "date,code,side,price,qty,fee,note\n2026/11/02,000001,buy,10,100,0,\n",
    "date,code,side,price,qty,fee,note\n2026-11-02,000001,hold,10,100,0,\n",
    "date,code,side,price,qty,fee,note\n2026-11-02,000001,buy,abc,100,0,\n",
    "date,code,side,price,qty,fee,note\n2026-11-02,000001,buy,10,0,0,\n",
    "date,code,side,price,qty,fee,note\n2026-11-02,000001,buy,10,100,-1,\n",
    "date,code,side,price,qty,fee,note\n2026-11-02,000001,buy,10\n",
    "date,code,side,price,qty,fee,note\n2026-11-02,00700,buy,1e308,2,0,\n2026-11-03,00700,sell,1e308,2,0,\n",
])
def test_bad_journal_file(tmp_path, capsys, text):
    j = tmp_path / "j.csv"
    j.write_text(text, encoding="utf-8")
    assert tj.main(["report", "--journal", str(j), "--output-dir", str(tmp_path)]) == 2
    err = capsys.readouterr().err
    assert "交易日志" in err and "Traceback" not in err


def test_gbk_journal_rejected(tmp_path, capsys):
    j = tmp_path / "j.csv"
    j.write_bytes("date,code,side,price,qty,fee,note\n2026-11-02,000001,buy,10,100,0,备注\n".encode("gbk"))
    assert tj.main(["report", "--journal", str(j), "--output-dir", str(tmp_path)]) == 2
    assert "UTF-8" in capsys.readouterr().err


@pytest.mark.parametrize("args", [
    ["--qty", "0"], ["--qty", "1.5"], ["--price", "-1"], ["--price", "0"], ["--price", "nan"], ["--fee", "-1"],
    ["--side", "hold"], ["--date", "2026/11/02"], ["--code", "abc"],
    ["--price", "1e308"], ["--price", "1000001"], ["--qty", "1000000000001"], ["--fee", "1e308"],
])
def test_add_validation(tmp_path, capsys, args):
    base = {"--date": "2026-11-02", "--code": "000001", "--side": "buy", "--price": "10", "--qty": "100"}
    base.update(dict(zip(args[::2], args[1::2])))
    j = tmp_path / "j.csv"
    assert _add(j, *[x for kv in base.items() for x in kv]) == 2
    assert not j.exists() and "Traceback" not in capsys.readouterr().err


def test_add_creates_parent_dir(tmp_path):
    j = tmp_path / "sub" / "j.csv"
    assert _add(j, *STORY[0]) == 0
    assert j.is_file() and not list((tmp_path / "sub").glob("*.md"))


def test_runs_without_pandas_or_akshare(tmp_path):
    j = tmp_path / "j.csv"
    code = ("import sys, runpy; sys.modules['pandas'] = None; sys.modules['akshare'] = None; "
            f"sys.path.insert(0, r'{SCRIPT.parent}'); sys.argv = ['x', 'add', '--journal', r'{j}', '--code', '000001', "
            f"'--side', 'buy', '--price', '10', '--qty', '100']; runpy.run_path(r'{SCRIPT}', run_name='__main__')")
    assert subprocess.run([sys.executable, "-c", code], capture_output=True).returncode == 0
    assert j.is_file()


def test_cli_stdout_is_utf8_when_piped(tmp_path):
    j = tmp_path / "j.csv"
    _story(j)
    env = {k: v for k, v in os.environ.items() if k not in ("PYTHONIOENCODING", "PYTHONUTF8")}
    r = subprocess.run([sys.executable, str(SCRIPT), "report", "--journal", str(j), "--output-dir", str(tmp_path)],
                       capture_output=True, env=env)
    assert r.returncode == 0 and "平仓笔数" in r.stdout.decode("utf-8") and b"Traceback" not in r.stderr


def test_truncated_row_rejected(tmp_path, capsys):
    j = tmp_path / "short.csv"
    body = "2026-11-02,000001,buy,10,100,0,\n2026-11-20,000001,buy,10,100\n"
    j.write_text("date,code,side,price,qty,fee,note\n" + body, encoding="utf-8")
    assert tj.main(["report", "--journal", str(j), "--output-dir", str(tmp_path / "out")]) == 2
    err = capsys.readouterr().err
    assert f"交易日志 {j} 第 3 行无效：少于 7 列" in err and "Traceback" not in err
    assert not (tmp_path / "out").exists()
    assert _add(j, *STORY[0]) == 2 and j.read_text(encoding="utf-8").endswith(body)


@pytest.mark.parametrize("body, line", [
    ("\n2026-11-20,000001,buy,10,100\n", 3),  # 空行跳过，但物理行号要算上
    ("\n\r\n\n2026-11-20,000001,buy,10,100\n", 5),
    ('2026-11-02,000001,buy,10,100,0,"多行\n备注"\n\n2026-11-20,000001,buy,10,100\n', 5),
    ('\n2026-11-20,000001,buy,10,100,0,"多行\n备注",x\n', 3),  # 跨行记录报它的起始行
])
def test_bad_row_line_number_after_blank_rows(tmp_path, capsys, body, line):
    j = tmp_path / "blank.csv"
    j.write_bytes(("date,code,side,price,qty,fee,note\n" + body).encode("utf-8"))
    assert tj.main(["report", "--journal", str(j), "--output-dir", str(tmp_path / "out")]) == 2
    assert f"交易日志 {j} 第 {line} 行无效" in capsys.readouterr().err


def test_explicitly_empty_optional_fields_ok(tmp_path):
    j = tmp_path / "j.csv"
    j.write_text("date,code,side,price,qty,fee,note\n2026-11-02,000001,buy,10,100,,\n", encoding="utf-8")
    d = _report(j, tmp_path / "out")
    assert d["open_positions"] == [{"code": "000001", "currency": "CNY", "qty": 100, "avg_cost": 10.0}]


def test_unrepresentable_payoff_ratio_flagged(tmp_path, capsys):
    j = tmp_path / "ratio.csv"
    j.write_text("date,code,side,price,qty,fee,note\n2026-11-01,000001,buy,2e-320,1,0,\n"
                 "2026-11-02,000001,sell,1e-320,1,0,\n2026-11-03,000001,buy,1,1,0,\n2026-11-04,000001,sell,2,1,0,\n",
                 encoding="utf-8")
    assert tj.main(["report", "--journal", str(j), "--output-dir", str(tmp_path / "out")]) == 0
    doc = read_only_json(tmp_path / "out", PREFIX)
    s = doc["data"]["summary"]
    assert (s["trades"], s["wins"], s["losses"], s["win_rate"], s["total_pnl"]) == (2, 1, 1, 50.0, 1.0)
    assert s["payoff_ratio"] is None and doc["data"]["by_currency"][0]["payoff_ratio"] is None
    assert any("盈亏比超出可表示范围" in w for w in doc["warnings"])
    md = capsys.readouterr().out
    assert "盈亏比超出可表示范围" in md and "盈亏比：-" in md and "## 当前持仓" in md


def test_unrepresentable_pnl_pct_flagged(tmp_path, capsys):
    j = tmp_path / "tiny.csv"
    j.write_text("date,code,side,price,qty,fee,note\n2026-11-01,000001,buy,5e-324,1,0,\n"
                 "2026-11-02,000001,sell,1,1,0,\n", encoding="utf-8")
    assert tj.main(["report", "--journal", str(j), "--output-dir", str(tmp_path / "out")]) == 0
    doc = read_only_json(tmp_path / "out", PREFIX)
    assert doc["data"]["closed"][0]["pnl_pct"] is None and doc["data"]["summary"]["total_pnl"] == 1.0
    assert "2026-11-02 卖出 000001 的盈亏率超出可表示范围（成本接近 0），记为不可用" in doc["warnings"]
    assert "inf" not in capsys.readouterr().out


@pytest.mark.parametrize("body, line", [
    ("2026-11-20,000001,buy,10,100,0," + "x" * 131073 + "\n", 2),  # 超过 csv 模块的字段长度上限
    ('2026-11-20,000001,buy,10,100,0,"unterminated\n2026-11-21,000001,sell,20,100,0,ok\n', 2),  # 引号不成对会吞掉后面的行
    ("2026-11-20,000001,buy,10,100,0,ok\n2026-11-21,000001,sell,20,100,0,a,b\n", 3),  # 备注里的逗号没有加引号
], ids=["field-too-long", "unterminated-quote", "extra-field"])
def test_malformed_csv_rejected(tmp_path, capsys, body, line):
    j = tmp_path / "bad.csv"
    j.write_text("date,code,side,price,qty,fee,note\n" + body, encoding="utf-8")
    assert tj.main(["report", "--journal", str(j), "--output-dir", str(tmp_path / "out")]) == 2
    err = capsys.readouterr().err
    assert f"交易日志 {j} 第 {line} 行" in err and "Traceback" not in err and not (tmp_path / "out").exists()
    assert _add(j, *STORY[0]) == 2 and j.read_text(encoding="utf-8").endswith(body)


@pytest.mark.parametrize(("note", "code"), [
    ("x" * 131072, 0), ("x" * 131073, 2), ("=" + "x" * 131071, 2)],  # 第 3 个加单引号转义后是 131,073 个字符
    ids=["at-limit", "over-limit", "over-limit-after-escape"])
def test_add_note_must_be_readable(tmp_path, capsys, note, code):
    # review finding：add 接受了超过 csv 读取上限（131,072 个字符）的备注，之后 report 读不回这份日志
    j = tmp_path / "j.csv"
    assert _add(j, *STORY[0], "--note", note) == code
    if code:
        assert not j.exists() and "备注过长" in capsys.readouterr().err
    else:
        assert _report(j, tmp_path / "out")["open_positions"]


def test_csv_price_precision_kept(tmp_path, capsys):
    j = tmp_path / "cent.csv"
    j.write_text("date,code,side,price,qty,fee,note\n2026-11-02,000001,buy,1000,1000000000000,0,\n"
                 "2026-11-03,000001,sell,1000.00000000000001,1000000000000,0,\n", encoding="utf-8")
    d = _report(j, tmp_path / "out", "--end", "20261103")
    s = d["summary"]
    assert (s["wins"], s["win_rate"], s["total_pnl"]) == (1, 100.0, 0.01) and d["closed"][0]["pnl"] == 0.01
    assert "已实现盈亏合计：0.01 元" in capsys.readouterr().out


def test_add_price_precision_kept(tmp_path):
    j = tmp_path / "j.csv"
    assert _add(j, "--date", "2026-11-02", "--code", "000001", "--side", "buy", "--price", "10", "--qty", "100") == 0
    assert _add(j, "--date", "2026-11-03", "--code", "000001", "--side", "sell", "--price", "10.0000000000000001",
                "--qty", "100", "--fee", "0.00000000000001") == 0
    assert csv_rows(j)[1]["price"] == "10.0000000000000001"
    s = _report(j, tmp_path / "out")["summary"]
    assert (s["trades"], s["wins"], s["losses"]) == (1, 0, 0)  # 卖出差价恰好被费用抵消：打平


@pytest.mark.parametrize("value", ["1e-99999999", "1e99999999", "inf", "nan", "abc", "1/3"])
def test_unusable_price_rejected(tmp_path, capsys, value):
    j = tmp_path / "j.csv"
    j.write_text(f"date,code,side,price,qty,fee,note\n2026-11-02,000001,buy,{value},100,0,\n", encoding="utf-8")
    assert tj.main(["report", "--journal", str(j), "--output-dir", str(tmp_path / "out")]) == 2
    err = capsys.readouterr().err
    assert f"交易日志 {j} 第 2 行无效" in err and "Traceback" not in err
    assert _add(j, "--code", "000001", "--side", "buy", "--price", value, "--qty", "100") == 2


def test_concurrent_sells_serialized(tmp_path):
    # 8 个进程同时卖出全部持仓：校验和追加必须串行，只能成功一笔，日志仍然可以出报告
    j = tmp_path / "race.csv"
    j.write_text("\n".join(["date,code,side,price,qty,fee,note", *["2026-11-19,600000,buy,1,1,0,"] * 10000,
                            "2026-11-19,000001,buy,10,100,0,"]) + "\n", encoding="utf-8")
    argv = [sys.executable, str(SCRIPT), "add", "--journal", str(j), "--date", "20261120", "--code", "000001",
            "--side", "sell", "--qty", "100", "--price", "11"]
    procs = [subprocess.Popen(argv, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE) for _ in range(8)]
    results = [(p.wait(timeout=120), p.stderr.read().decode("utf-8")) for p in procs]
    assert sorted(rc for rc, _ in results) == [0] + [2] * 7, results
    assert all("卖出数量超过持仓" in err for rc, err in results if rc == 2)
    assert [r["side"] for r in csv_rows(j)].count("sell") == 1
    assert _report(j, tmp_path / "out")["summary"]["trades"] == 1
