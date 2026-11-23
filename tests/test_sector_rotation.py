import re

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
