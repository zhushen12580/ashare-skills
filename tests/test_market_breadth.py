import importlib.util
import os
import re
import subprocess
import sys
import types

import pytest
from conftest import DEMO, ROOT, csv_rows, load_script, read_only_json

import ashare_common as ac

mb = load_script("ashare-market-breadth", "market_breadth")
SCRIPT = ROOT / "skills" / "ashare-market-breadth" / "scripts" / "market_breadth.py"
PREFIX = "ashare-market-breadth_"


def test_bucket_boundaries():
    cases = {-10: 0, -7: 0, -6.99: 1, -5: 1, -4.99: 2, -3: 2, -2.99: 3, -0.01: 3, 0: 4, 0.01: 5,
             2.99: 5, 3: 6, 4.99: 6, 5: 7, 6.99: 7, 7: 8, 10: 8}
    assert all(mb.bucket(x) == b for x, b in cases.items()) and len(mb.BUCKETS) == 9


def test_sentiment():
    cases = {70: "普涨", 69.99: "偏强", 50: "偏强", 49.99: "偏弱", 30: "偏弱", 29.99: "普跌", None: None}
    assert all(mb.sentiment(x) == s for x, s in cases.items())


def test_replay_report(demo, tmp_path, capsys):
    assert mb.main(["--output-dir", str(tmp_path)]) == 0
    md = capsys.readouterr().out
    assert re.findall(r"^## (.+)$", md, re.M) == ["主要指数", "涨跌家数", "涨跌幅分布", "免责声明"]
    assert "回放模式" in md.split("\n## ")[0]
    assert (tmp_path / f"ashare-market-breadth_{ac.today_cn():%Y%m%d}.md").exists()
    d = read_only_json(tmp_path, PREFIX)["data"]
    rows = csv_rows(DEMO / "a_spot.csv")
    assert d["total"] == len(rows) == 300
    assert d["up"] + d["down"] + d["flat"] + d["suspended"] == d["total"] and d["suspended"] == 6
    assert len(d["distribution"]) == 9 and all(b["count"] > 0 for b in d["distribution"])
    assert sum(b["count"] for b in d["distribution"]) == d["up"] + d["down"] + d["flat"]
    assert d["up"] == sum(1 for r in rows if r["最新价"] and r["涨跌幅"] and float(r["涨跌幅"]) > 0)
    assert d["sentiment"] in {"普涨", "偏强", "偏弱", "普跌"}
    assert [i["code"] for i in d["indices"]] == ["000001", "399001", "399006", "000300", "000688"]


def test_index_missing_degrades(replay_copy, tmp_path, capsys):
    replay_copy(drop=["index_spot.csv"])
    out = tmp_path / "out"
    assert mb.main(["--output-dir", str(out)]) == 0
    assert "数据暂不可用" in capsys.readouterr().out
    doc = read_only_json(out, PREFIX)
    assert doc["data"]["indices"] is None
    assert any("主要指数" in w for w in doc["warnings"])


def test_missing_fixture_dir_exit_3(monkeypatch, tmp_path, capsys):
    monkeypatch.setenv(ac.FIXTURES_ENV, "no-such-dir")
    assert mb.main(["--output-dir", str(tmp_path)]) == 3
    err = capsys.readouterr().err
    assert all(s in err for s in ["数据获取失败", "no-such-dir", "a_spot.csv"]) and "Traceback" not in err


def test_empty_spot_exits_3(replay_copy, tmp_path, capsys):
    header = (DEMO / "a_spot.csv").read_text(encoding="utf-8").splitlines()[0]
    replay_copy(files={"a_spot.csv": header + "\n"})
    assert mb.main(["--output-dir", str(tmp_path / "out")]) == 3
    assert "数据源返回空数据" in capsys.readouterr().err


@pytest.mark.parametrize("turnover,expected,shown", [("-", None, "成交额合计（亿元）：-"), ("0", 0.0, "成交额合计（亿元）：0.00"),
                                                     ("123456789", 1.23, "成交额合计（亿元）：1.23")])
def test_turnover_missing_is_null(replay_copy, tmp_path, capsys, turnover, expected, shown):
    # 第二行成交额缺失，第三行停牌（不计入成交额）
    replay_copy(files={"a_spot.csv": f"最新价,涨跌幅,成交额\n10,1,{turnover}\n10,-1,-\n,,5\n"})
    out = tmp_path / "out"
    assert mb.main(["--output-dir", str(out)]) == 0
    assert shown in capsys.readouterr().out
    assert read_only_json(out, PREFIX)["data"]["turnover_yi"] == expected


def test_live_rate_limit_exit_3(monkeypatch, tmp_path, capsys):
    # 联网验收时东方财富 push2 限流（akshare 的 Push2RateLimitError）：退出码 3，中文诊断，不打印堆栈
    class RateLimitError(Exception):
        pass

    class Push2RateLimitError(RateLimitError, ConnectionError):  # 与 akshare.utils.http 中的继承关系相同
        pass

    def banned(**kw):
        raise Push2RateLimitError("东方财富 push2 行情服务器断开了连接")

    monkeypatch.setitem(sys.modules, "akshare", types.SimpleNamespace(stock_zh_a_spot_em=banned))
    assert mb.main(["--output-dir", str(tmp_path / "out")]) == 3
    err = capsys.readouterr().err
    assert "数据获取失败：a_spot（stock_zh_a_spot_em）被数据源限流" in err and "Traceback" not in err
    assert not (tmp_path / "out").exists()


def test_cli_exit_3_without_traceback(tmp_path):
    env = {k: v for k, v in os.environ.items() if k not in ("PYTHONIOENCODING", "PYTHONUTF8")}
    env[ac.FIXTURES_ENV] = "no-such-dir"
    r = subprocess.run([sys.executable, str(SCRIPT), "--output-dir", str(tmp_path)], capture_output=True,
                       env=env, cwd=tmp_path)
    err = r.stderr.decode("utf-8")
    assert r.returncode == 3 and "数据获取失败" in err and "Traceback" not in err


def test_missing_pandas_exits_4(tmp_path):
    code = ("import sys, runpy; sys.modules['pandas'] = None; "
            f"sys.path.insert(0, r'{SCRIPT.parent}'); sys.argv = ['x', '--output-dir', r'{tmp_path}']; "
            f"runpy.run_path(r'{SCRIPT}', run_name='__main__')")
    env = {**os.environ, ac.FIXTURES_ENV: str(DEMO)}
    r = subprocess.run([sys.executable, "-c", code], capture_output=True, env=env)
    assert r.returncode == 4 and "pip install akshare pandas" in r.stderr.decode("utf-8")


def test_demo_fixtures_reproducible(tmp_path):
    spec = importlib.util.spec_from_file_location("make_demo_fixtures", ROOT / "tools" / "make_demo_fixtures.py")
    gen = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(gen)
    assert gen.main(tmp_path) == 0
    files = sorted(p.name for p in tmp_path.iterdir())
    assert "a_spot.csv" in files and "index_spot.csv" in files
    for name in files:
        assert (tmp_path / name).read_bytes() == (DEMO / name).read_bytes(), name


def test_sentiment_uses_full_precision(replay_copy, tmp_path):
    head = (DEMO / "a_spot.csv").read_text(encoding="utf-8").splitlines()[0]
    rows = [f"{i},{600000 + i},S{i},10,{1 if i < 1402 else -1}" + ",0" * 18 for i in range(2003)]
    replay_copy(files={"a_spot.csv": head + "\n" + "\n".join(rows) + "\n"})  # 上涨 1402 / 2003 = 69.99501%，显示 70.00%
    assert mb.main(["--output-dir", str(tmp_path / "out")]) == 0
    d = read_only_json(tmp_path / "out", PREFIX)["data"]
    assert (d["up"], d["up_ratio"], d["sentiment"]) == (1402, 70.0, "偏强")
