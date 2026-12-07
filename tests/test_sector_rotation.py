import json
import re
import sys
import types

import pandas as pd
import pytest
from conftest import DEMO, csv_rows, load_script, read_only_json

import ashare_common as ac

sr = load_script("ashare-sector-rotation", "sector_rotation")
PREFIX = "ashare-sector-rotation_"


def test_assign_quadrants():
    q = sr.assign_quadrants({"A": 5, "B": 4, "C": -1, "D": -2, "E": 9}, {"A": 8, "B": 3, "C": 4, "D": -5})
    assert list(q) == list(sr.QUADRANTS)
    assert {k: [i["name"] for i in v] for k, v in q.items()} == \
        {"持续强势": ["A"], "轮动转强": ["B"], "轮动转弱": ["C"], "持续弱势": ["D"]}
    assert q["持续强势"][0] == {"name": "A", "r5": 5.0, "prior": 3.0}


def test_assign_quadrants_empty_and_sorted():
    assert sr.assign_quadrants({"A": 1}, {"B": 2}) == {k: [] for k in sr.QUADRANTS}
    q = sr.assign_quadrants({"A": 1, "B": 3, "C": 2}, {"A": 1, "B": 3, "C": 2})  # prior 全为 0，都算前强
    assert [i["name"] for i in q["持续强势"]] == ["B", "C"] and [i["name"] for i in q["轮动转弱"]] == ["A"]


def test_replay_industry(demo, tmp_path, capsys):
    assert sr.main(["--output-dir", str(tmp_path)]) == 0
    md = capsys.readouterr().out
    for h in ["## 今日涨幅前 10", "## 今日跌幅前 10", "## 主力净流入前 10", "## 轮动象限", *sr.QUADRANTS]:
        assert h in md
    assert md.splitlines()[0].startswith("# 行业板块轮动")
    assert re.findall(r"^## (.+)$", md, re.M) == ["今日涨幅前 10", "今日跌幅前 10", "主力净流入前 10", "轮动象限",
                                                  "免责声明"]
    assert "回放模式" in md.split("\n## ")[0]
    assert (tmp_path / f"ashare-sector-rotation_industry_{ac.today_cn():%Y%m%d}.md").exists()
    doc = read_only_json(tmp_path, "ashare-sector-rotation_industry_")
    d = doc["data"]
    assert d["type"] == "industry" and doc["params"]["top"] == 10
    assert list(d["quadrants"]) == list(sr.QUADRANTS)
    names = [i["name"] for v in d["quadrants"].values() for i in v]
    five = {r["名称"] for r in csv_rows(DEMO / "sector_flow_rank__industry-5d.csv")}
    ten = {r["名称"] for r in csv_rows(DEMO / "sector_flow_rank__industry-10d.csv")}
    assert len(names) == len(set(names)) and set(names) == five & ten and "五日独有板块" not in names
    assert all(d["quadrants"].values())  # 演示数据 4 个象限都不为空
    for v in d["quadrants"].values():
        assert [i["r5"] for i in v] == sorted((i["r5"] for i in v), reverse=True)
    assert md.count("\n### ") == 4
    chg = [i["change_pct"] for i in d["today_top"]]
    assert len(chg) == 10 and chg == sorted(chg, reverse=True)
    bottom = [i["change_pct"] for i in d["today_bottom"]]
    assert len(bottom) == 10 and bottom == sorted(bottom) and bottom[0] < chg[-1]
    inflow = [i["main_inflow_yi"] for i in d["inflow_top"]]
    assert inflow == sorted(inflow, reverse=True) and None not in inflow
    today = csv_rows(DEMO / "sector_flow_rank__industry-today.csv")
    missing = next(r for r in today if r["今日主力净流入-净额"] == "-")
    assert d["today_top"][0] == {"name": missing["名称"], "change_pct": float(missing["今日涨跌幅"]),
                                 "main_inflow_yi": None}
    best = max(today, key=lambda r: float(r["今日主力净流入-净额"]) if r["今日主力净流入-净额"] != "-" else -1e20)
    assert d["inflow_top"][0]["main_inflow_yi"] == round(float(best["今日主力净流入-净额"]) / 1e8, 2)
    assert d["net_flow_top"] is None  # 东方财富只有主力净流入，没有全部资金净额


def test_concept_title(demo, tmp_path, capsys):
    assert sr.main(["--type", "concept", "--output-dir", str(tmp_path)]) == 0
    assert "概念板块" in capsys.readouterr().out.splitlines()[0]
    assert read_only_json(tmp_path, "ashare-sector-rotation_concept_")["data"]["type"] == "concept"


def test_top_option(demo, tmp_path, capsys):
    assert sr.main(["--top", "3", "--output-dir", str(tmp_path)]) == 0
    md = capsys.readouterr().out
    assert "## 今日涨幅前 3" in md
    d = read_only_json(tmp_path, PREFIX)["data"]
    assert len(d["today_top"]) == 3
    quadrant = md.split("### 持续强势")[1].split("\n### ")[0]
    assert quadrant.count("\n|") == 2 + 3  # 表头、分隔行 + 最多 3 行
    assert len(d["quadrants"]["持续强势"]) > 3  # JSON 保留全部板块


@pytest.mark.parametrize("argv", [["--type", "region"], ["--top", "0"], ["--top", "x"]])
def test_bad_args(demo, tmp_path, capsys, argv):
    assert sr.main([*argv, "--output-dir", str(tmp_path)]) == 2
    assert "Traceback" not in capsys.readouterr().err
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("files", [None, "empty"])
def test_main_table_failure_exits_3(replay_copy, tmp_path, capsys, files):
    name = "sector_flow_rank__industry-10d.csv"
    if files is None:
        replay_copy(drop=[name])
    else:
        replay_copy(files={name: (DEMO / name).read_text(encoding="utf-8").splitlines()[0] + "\n"})
    assert sr.main(["--output-dir", str(tmp_path / "out")]) == 3
    err = capsys.readouterr().err
    assert ("数据源返回空数据" if files else name) in err and "Traceback" not in err
    assert not (tmp_path / "out").exists()


THS_TODAY = ("序号,行业,行业指数,行业-涨跌幅,流入资金,流出资金,净额,公司家数,领涨股,领涨股-涨跌幅,当前价\n"
             "1,元件,18770.7,2.23,27.67,25.02,2.65,14,演示A,10.01,32.67\n2,保险,1985.54,-1.5,36.7,23,13.69,5,演示B,3.12,35.72\n")
THS_HEAD = "序号,行业,公司家数,行业指数,阶段涨跌幅,流入资金,流出资金,净额\n"


def test_backup_source_ths(replay_copy, tmp_path, capsys):
    # 东方财富任何一张表拿不到时，3 张表都改用同花顺（两边板块名称不同，不能混用）；资金一栏改为同花顺的资金净额
    replay_copy(drop=["sector_flow_rank__industry-10d.csv"], files={
        "ths_industry_flow__today.csv": THS_TODAY,
        "ths_industry_flow__5d.csv": THS_HEAD + "1,元件,63,1,2.30%,1,1,-7.26\n2,保险,5,1,0.36%,1,1,-0.97\n"
                                                "3,银行,84,1,-1.16%,1,1,-4.53\n",
        "ths_industry_flow__10d.csv": THS_HEAD + "1,元件,63,1,5.00%,1,1,1\n2,保险,5,1,-1.00%,1,1,1\n"})
    assert sr.main(["--output-dir", str(tmp_path)]) == 0
    md = capsys.readouterr().out
    doc = read_only_json(tmp_path, PREFIX)
    d = doc["data"]
    assert re.findall(r"^## (.+)$", md, re.M) == ["今日涨幅前 10", "今日跌幅前 10", "主力净流入前 10", "资金净额前 10",
                                                  "轮动象限", "免责声明"]
    # 同花顺的「净额」是全部资金的净额，不能当成主力净流入：主力一节标为不可用，资金净额单列
    inflow_md = md.split("## 主力净流入前 10")[1].split("\n## ")[0]
    assert "数据暂不可用" in inflow_md and "|" not in inflow_md
    assert "今日资金净额（亿元）" in md and "今日主力净流入（亿元）" not in md
    assert d["today_top"] == [{"name": "元件", "change_pct": 2.23, "net_flow_yi": 2.65},
                              {"name": "保险", "change_pct": -1.5, "net_flow_yi": 13.69}]
    assert d["inflow_top"] is None
    assert [i["name"] for i in d["net_flow_top"]] == ["保险", "元件"]
    assert "main_inflow_yi" not in json.dumps(d)
    assert d["quadrants"] == {"持续强势": [{"name": "元件", "r5": 2.3, "prior": 2.7}], "轮动转强": [], "轮动转弱": [],
                              "持续弱势": [{"name": "保险", "r5": 0.36, "prior": -1.36}]}
    note = next(w for w in doc["warnings"] if w.startswith("主数据源获取失败"))
    assert "sector_flow_rank__industry-10d.csv" in note and sr.THS_NOTE in note


def test_backup_source_ths_missing_page_warns(replay_copy, tmp_path, capsys):
    # 同花顺中间页返回空表时序号有空档：照常出报告，但提示缺了几个名次，不能悄悄当成全部板块
    replay_copy(drop=["sector_flow_rank__industry-10d.csv"], files={
        "ths_industry_flow__today.csv": THS_TODAY,
        "ths_industry_flow__5d.csv": THS_HEAD + "1,元件,63,1,2.30%,1,1,-7.26\n4,保险,5,1,0.36%,1,1,-0.97\n",
        "ths_industry_flow__10d.csv": THS_HEAD + "1,元件,63,1,5.00%,1,1,1\n2,保险,5,1,-1.00%,1,1,1\n"})
    assert sr.main(["--output-dir", str(tmp_path)]) == 0
    md = capsys.readouterr().out
    warns = read_only_json(tmp_path, PREFIX)["warnings"]
    gap = "同花顺「5日排行」资金流有 2 个名次所在的页面没有返回数据，相关排行和轮动象限只基于返回的 2 个板块"
    assert [w for w in warns if w.startswith("同花顺「")] == [gap] and f"> 提示：{gap}" in md


def test_live_ths_first_page_without_page_info_exits_3(monkeypatch, tmp_path, capsys):
    # review finding：东方财富失败后，同花顺第 1 页有数据却没有页码，旧代码当成只有 1 页，照常出排行、没有任何提示
    calls = []

    def down(**kw):
        raise ConnectionError("push2 断开")

    def ths(url, referer):
        calls.append(url.split("/page/")[1].split("/")[0])
        cols = ["序号", "行业", "涨跌幅", "净额(亿)"] if "board/" not in url else ["序号", "行业", "阶段涨跌幅", "净额(亿)"]
        return pd.DataFrame([[1, "行业甲", "1.5%", 1.25]], columns=cols).to_html(index=False, classes="m-table")

    monkeypatch.setitem(sys.modules, "akshare", types.SimpleNamespace(stock_sector_fund_flow_rank=down))
    monkeypatch.setattr(ac, "_ths_get", ths)
    monkeypatch.setattr(ac.time, "sleep", lambda s: None)
    assert sr.main(["--output-dir", str(tmp_path)]) == 3
    assert "同花顺分页不可靠：第 1 页有数据但没有页码" in capsys.readouterr().err
    assert calls == ["1"] * 3 and not list(tmp_path.iterdir())  # fetch 重取 3 次后放弃，不写报告


def test_live_ths_symbols(monkeypatch, tmp_path):
    calls = []

    def down(**kw):
        raise ConnectionError("push2 断开")

    def ths(url, referer):  # 同花顺概念资金流的 ajax 页面，表头与真实页面相同
        calls.append(url.split("/funds/")[1].split("field/")[0])
        cols = ["序号", "行业", "涨跌幅", "净额(亿)"] if "board/" not in url else ["序号", "行业", "阶段涨跌幅", "净额(亿)"]
        chg = "1.5%" if "board/" not in url else "2.00%" if "board/5/" in url else "3.00%"
        table = pd.DataFrame([[1, "概念甲", chg, 1.25]], columns=cols).to_html(index=False, classes="m-table")
        return f'{table}<span class="page_info">1/1</span>'

    monkeypatch.setitem(sys.modules, "akshare", types.SimpleNamespace(stock_sector_fund_flow_rank=down))
    monkeypatch.setattr(ac, "_ths_get", ths)
    monkeypatch.setattr(ac.time, "sleep", lambda s: None)
    assert sr.main(["--type", "concept", "--output-dir", str(tmp_path)]) == 0
    assert calls == ["gnzjl/", "gnzjl/board/5/", "gnzjl/board/10/"]
    d = read_only_json(tmp_path, "ashare-sector-rotation_concept_")["data"]
    assert d["today_top"] == [{"name": "概念甲", "change_pct": 1.5, "net_flow_yi": 1.25}]
    assert d["inflow_top"] is None and d["net_flow_top"] == d["today_top"]
    assert d["quadrants"]["持续强势"] == [{"name": "概念甲", "r5": 2.0, "prior": 1.0}]
