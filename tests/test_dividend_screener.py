import re
from datetime import date

import pytest
from conftest import DEMO, load_script, read_only_json

import ashare_common as ac

ds = load_script("ashare-dividend-screener", "dividend_screener")
PREFIX = "ashare-dividend-screener_"


def test_report_periods():
    assert ds.report_periods(date(2026, 11, 20)) == ["20251231", "20260630"]
    assert ds.report_periods(date(2026, 4, 30)) == ["20241231", "20250630"]
    assert ds.report_periods(date(2026, 5, 1)) == ["20250630", "20251231"]
    assert ds.report_periods(date(2026, 9, 1)) == ["20251231", "20260630"]
    assert ds.report_periods(date(2026, 8, 31)) == ["20250630", "20251231"]


def test_story_screen(demo, tmp_path, capsys):
    assert ds.main(["--date", "20261120", "--min-yield", "3", "--top", "20", "--output-dir", str(tmp_path)]) == 0
    md = capsys.readouterr().out
    assert re.findall(r"^## (.+)$", md, re.M) == ["筛选条件", "筛选结果", "免责声明"]
    assert md.splitlines()[0] == f"# 高股息筛选（{ac.today_cn():%Y-%m-%d}）"
    assert "回放模式" in md.split("\n## ")[0]
    assert (tmp_path / f"{PREFIX}{ac.today_cn():%Y%m%d}.md").exists()
    doc = read_only_json(tmp_path, PREFIX)
    d = doc["data"]
    assert doc["as_of"] == ac.today_cn().isoformat()
    assert d["periods"] == ["20251231", "20260630"] and d["count"] > 20 and len(d["items"]) == 20
    ys = [i["dividend_yield"] for i in d["items"]]
    assert ys == sorted(ys, reverse=True) and min(ys) >= 3.0
    assert not any("ST" in i["name"].upper() or "退" in i["name"] for i in d["items"])
    assert all(i["pe"] > 0 and i["mv_yi"] >= 50 for i in d["items"])
    assert "股息率" in md and f"符合条件 {d['count']} 只，展示前 20 只" in md
    assert "| 代码 | 名称 | 最新价(元) | 每股分红(元) | 股息率 | 动态市盈率 | 总市值(亿元) | 派息率 | 标记 |" in md
    table = md.split("## 筛选结果")[1].split("\n## ")[0]
    assert table.count("\n|") == 2 + 20


def test_scenarios(demo, tmp_path):
    assert ds.main(["--date", "20261120", "--min-yield", "0", "--top", "500", "--output-dir", str(tmp_path)]) == 0
    d = read_only_json(tmp_path, PREFIX)["data"]
    by_code = {i["code"]: i for i in d["items"]}
    assert d["count"] == len(d["items"])
    assert by_code["601988"]["dps"] == 0.24 and by_code["601988"]["dividend_yield"] == 4.8
    assert by_code["601988"]["price"] == 5.0 and by_code["601988"]["payout_ratio"] == 17.33
    assert by_code["600015"]["dps"] == 0.15 and by_code["600015"]["payout_ratio"] is None
    assert not {"600234", "600087", "600010", "603999"} & set(by_code)
    assert by_code["600050"]["payout_ratio"] == 133.33 and "派息率>100%" in by_code["600050"]["flags"]
    assert by_code["601988"]["flags"] == []
    assert all(i["dps"] > 0 for i in d["items"])  # 没有分红方案的股票不进入结果


def test_no_match_is_ok(demo, tmp_path, capsys):
    assert ds.main(["--min-yield", "99", "--output-dir", str(tmp_path)]) == 0
    md = capsys.readouterr().out
    d = read_only_json(tmp_path, PREFIX)["data"]
    assert d["items"] == [] and d["count"] == 0
    assert "（无数据）" in md and "符合条件 0 只" in md


def test_one_period_missing(replay_copy, tmp_path):
    replay_copy(drop=["dividend_plan__20260630.csv"])
    out = tmp_path / "out"
    assert ds.main(["--date", "20261120", "--min-yield", "0", "--top", "500", "--output-dir", str(out)]) == 0
    doc = read_only_json(out, PREFIX)
    assert any("20260630" in w and "分红数据暂不可用" in w for w in doc["warnings"])
    by_code = {i["code"]: i for i in doc["data"]["items"]}
    assert by_code["601988"]["dps"] == 0.13 and "600015" not in by_code


def test_both_periods_missing(replay_copy, tmp_path, capsys):
    replay_copy(drop=["dividend_plan__20251231.csv", "dividend_plan__20260630.csv"])
    out = tmp_path / "out"
    assert ds.main(["--date", "20261120", "--output-dir", str(out)]) == 0
    md = capsys.readouterr().out
    doc = read_only_json(out, PREFIX)
    # 两期分红都拿不到时没法筛选：JSON 用 null 表示「结果不可用」，不能写成「筛完了，0 只符合」
    assert doc["data"]["items"] is None and doc["data"]["count"] is None
    assert len([w for w in doc["warnings"] if "分红数据暂不可用" in w]) == 2
    assert "数据暂不可用" in md.split("## 筛选结果")[1]


@pytest.mark.parametrize("empty", [False, True])
def test_spot_missing_exit_3(replay_copy, tmp_path, capsys, empty):
    if empty:
        replay_copy(files={"a_spot.csv": (DEMO / "a_spot.csv").read_text(encoding="utf-8").splitlines()[0] + "\n"})
    else:
        replay_copy(drop=["a_spot.csv"])
    assert ds.main(["--output-dir", str(tmp_path / "out")]) == 3
    err = capsys.readouterr().err
    assert ("数据源返回空数据" if empty else "a_spot.csv") in err and "Traceback" not in err
    assert not (tmp_path / "out").exists()


@pytest.mark.parametrize("argv", [["--top", "0"], ["--min-yield", "x"], ["--date", "2026-13-01"]])
def test_bad_args(demo, tmp_path, capsys, argv):
    assert ds.main([*argv, "--output-dir", str(tmp_path)]) == 2
    assert "Traceback" not in capsys.readouterr().err
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("flag", ["--min-yield", "--min-mv"])
@pytest.mark.parametrize("value", ["nan", "inf", "-inf"])
def test_non_finite_threshold_rejected(demo, tmp_path, capsys, flag, value):
    assert ds.main(["--date", "20261120", f"{flag}={value}", "--output-dir", str(tmp_path)]) == 2
    err = capsys.readouterr().err
    assert f"{flag} 必须是有限的数字" in err and "Traceback" not in err
    assert not list(tmp_path.iterdir())


def test_filter_and_sort_use_full_precision(replay_copy, tmp_path):
    plan_head = "代码,方案进度,现金分红比例,每股收益\n"
    replay_copy(files={  # 股息率 2.996% / 3.004% 显示都是 3.00%；派息率 100.004% 显示为 100.00%
        "a_spot.csv": "代码,名称,最新价,市盈率-动态,总市值\n600519,Demo,10,20,10000000000\n"
                      "600000,Demo2,10,20,10000000000\n600001,Demo3,10,20,10000000000\n",
        "dividend_plan__20251231.csv": plan_head + "600519,Approved,2.996,1\n600000,Approved,3.004,1\n"
                                                   "600001,Approved,10.0004,1\n",
        "dividend_plan__20260630.csv": plan_head + "600519,Approved,0,1\n"})
    assert ds.main(["--date", "20261120", "--min-yield", "3", "--output-dir", str(tmp_path / "a")]) == 0
    items = read_only_json(tmp_path / "a", PREFIX)["data"]["items"]
    assert [i["code"] for i in items] == ["600001", "600000"]  # 2.996% 不满足 ≥ 3
    assert items[1]["dividend_yield"] == 3.0
    assert items[0]["payout_ratio"] == 100.0 and items[0]["flags"] == [ds.PAYOUT_FLAG]
    assert ds.main(["--date", "20261120", "--min-yield", "2.99", "--output-dir", str(tmp_path / "b")]) == 0
    items = read_only_json(tmp_path / "b", PREFIX)["data"]["items"]
    assert [(i["code"], i["dividend_yield"]) for i in items] == [("600001", 10.0), ("600000", 3.0), ("600519", 3.0)]


def test_backup_source_uses_pe_ttm(replay_copy, tmp_path, capsys):
    # push2 快照拿不到时改用数据中心的日终估值：没有动态市盈率，改按市盈率 TTM 过滤，表头和条件都写明
    replay_copy(drop=["a_spot.csv"], files={"a_spot_dc.csv": (
        "交易日,代码,名称,最新价,涨跌幅,总市值,市盈率-TTM\n2026-11-20,601988,中国银行,5,0.2,1500000000000,6\n"
        "2026-11-20,600010,亏损演示,5,0.1,10000000000,-2\n")})
    out = tmp_path / "out"
    assert ds.main(["--date", "20261120", "--min-yield", "0", "--output-dir", str(out)]) == 0
    md = capsys.readouterr().out
    doc = read_only_json(out, PREFIX)
    assert doc["as_of"] == "2026-11-20" and md.startswith("# 高股息筛选（2026-11-20）")
    assert [(i["code"], i["dividend_yield"], i["pe"]) for i in doc["data"]["items"]] == [("601988", 4.8, 6.0)]
    assert "| 股息率 | 市盈率TTM |" in md and "市盈率TTM ≤ 0 或缺失" in md and "动态市盈率" not in md
    assert any(w.startswith("主数据源获取失败") and ac.SPOT_BACKUP_NOTE in w for w in doc["warnings"])
