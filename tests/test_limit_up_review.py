import json
import re
from contextlib import ExitStack
from datetime import date

import pandas as pd
import pytest
from conftest import DEMO, csv_rows, load_script, read_only_json

import ashare_common as ac

lu = load_script("ashare-limit-up-review", "limit_up_review")
PREFIX = "ashare-limit-up-review_"


def test_replay_report(demo, tmp_path, capsys):
    assert lu.main(["--date", "20261120", "--output-dir", str(tmp_path)]) == 0
    md = capsys.readouterr().out
    assert "## 连板梯队" in md and "## 行业分布" in md and "封板率" in md
    assert re.findall(r"^## (.+)$", md, re.M) == ["概况", "连板梯队", "行业分布", "昨日涨停今日表现", "免责声明"]
    assert "回放模式" in md.split("\n## ")[0]
    doc = json.loads((tmp_path / "ashare-limit-up-review_20261120.json").read_text(encoding="utf-8"))
    assert doc["as_of"] == "2026-11-20"
    d = doc["data"]
    assert d["date"] == "2026-11-20"
    assert (d["limit_up"], d["broken"], d["limit_down"]) == (45, 15, 6)
    assert d["seal_rate"] == round(d["limit_up"] / (d["limit_up"] + d["broken"]) * 100, 2) == 75.0
    assert d["max_streak"] == 5
    assert [(g["streak"], g["count"]) for g in d["ladder"]] == [(5, 1), (4, 2), (3, 4), (2, 8)]
    pool = csv_rows(DEMO / "zt_pool__20261120.csv")
    assert d["ladder"][0]["names"] == [r["名称"] for r in pool if r["连板数"] == "5"]
    assert all(len(g["names"]) == g["count"] for g in d["ladder"])
    assert [i["industry"] for i in d["industries"]] == ["半导体", "汽车零部件", "通信设备", "软件开发", "电力"]
    assert [i["count"] for i in d["industries"]] == [12, 9, 7, 6, 4]
    prev = csv_rows(DEMO / "zt_previous__20261120.csv")
    assert d["previous"]["count"] == len(prev) == 50
    assert d["previous"]["avg_change"] == round(sum(float(r["涨跌幅"]) for r in prev) / 50, 2)
    assert d["previous"]["up_ratio"] == round(sum(float(r["涨跌幅"]) > 0 for r in prev) / 50 * 100, 2)
    assert d["promotion_rate"] == 30.0


def test_default_date_is_latest_trade_day(demo, tmp_path, monkeypatch):
    monkeypatch.setattr(ac, "today_cn", lambda: date(2026, 11, 22))
    assert lu.main(["--output-dir", str(tmp_path)]) == 0
    assert (tmp_path / "ashare-limit-up-review_20261120.json").exists()


def test_previous_missing_degrades(replay_copy, tmp_path, capsys):
    replay_copy(drop=["zt_previous__20261120.csv"])
    out = tmp_path / "out"
    assert lu.main(["--date", "20261120", "--output-dir", str(out)]) == 0
    doc = read_only_json(out, PREFIX)
    assert doc["data"]["previous"] is None and doc["data"]["promotion_rate"] is None
    assert any("昨日涨停" in w for w in doc["warnings"])
    assert "数据暂不可用" in capsys.readouterr().out.split("## 昨日涨停今日表现")[1]


@pytest.mark.parametrize("drop, field", [("zt_broken__20261120.csv", "broken"),
                                         ("zt_down__20261120.csv", "limit_down")])
def test_broken_missing_gives_null_seal_rate(replay_copy, tmp_path, capsys, drop, field):
    replay_copy(drop=[drop])
    out = tmp_path / "out"
    assert lu.main(["--date", "20261120", "--output-dir", str(out)]) == 0
    doc = read_only_json(out, PREFIX)
    assert doc["data"][field] is None and doc["data"]["limit_up"] == 45
    assert doc["data"]["seal_rate"] == (None if field == "broken" else 75.0)
    assert len(doc["warnings"]) == 2  # 回放提示 + 本条降级说明
    assert "数据暂不可用" in capsys.readouterr().out


def test_weekend_date_exit_3(demo, tmp_path, capsys):
    assert lu.main(["--date", "20261121", "--output-dir", str(tmp_path)]) == 3
    err = capsys.readouterr().err
    assert "涨停池仅支持近期交易日" in err and "zt_pool__20261121.csv" in err and "Traceback" not in err
    assert not list(tmp_path.iterdir())


def test_empty_pool_exit_3(replay_copy, tmp_path, capsys):
    header = (DEMO / "zt_pool__20261120.csv").read_text(encoding="utf-8").splitlines()[0]
    replay_copy(files={"zt_pool__20261120.csv": header + "\n"})
    assert lu.main(["--date", "20261120", "--output-dir", str(tmp_path / "out")]) == 3
    err = capsys.readouterr().err
    assert "数据源返回空数据" in err and "涨停池仅支持近期交易日" in err


def test_missing_name_kept_in_ladder(replay_copy, tmp_path, capsys):
    replay_copy(files={"zt_pool__20261120.csv": "连板数,名称,所属行业\n2,,test\n2,甲,test\n"})
    out = tmp_path / "out"
    assert lu.main(["--date", "20261120", "--output-dir", str(out)]) == 0
    assert read_only_json(out, PREFIX)["data"]["ladder"] == [{"streak": 2, "count": 2, "names": [None, "甲"]}]
    assert "| 2 板 | 2 | （名称缺失）、甲 |" in capsys.readouterr().out


def test_missing_name_with_pandas3_string_inference():
    # pandas 3 默认推断 str 类型：Series.map 返回的 None 会被变回 NaN，拼接梯队名称时崩溃
    # pandas 2 用 future.infer_string 模拟；pandas 3 起这是默认行为，该选项已弃用（4.0 删除）
    # pandas 2.0 没有该选项，2.1/2.2 开启后需要 pyarrow（不是本项目依赖），无法模拟时跳过
    with ExitStack() as stack:
        try:
            if int(pd.__version__.split(".")[0]) < 3:
                stack.enter_context(pd.option_context("future.infer_string", True))
            df = pd.DataFrame({"连板数": [2, 2], "名称": [None, "甲"], "所属行业": ["电子", "电子"]})
        except (pd.errors.OptionError, ImportError) as e:
            pytest.skip(f"pandas {pd.__version__} 无法模拟 pandas 3 的 str 推断：{e}")
        assert lu.pool_stats(df)["ladder"] == [{"streak": 2, "count": 2, "names": [None, "甲"]}]


def test_invalid_streak_treated_as_missing(replay_copy, tmp_path):
    replay_copy(files={"zt_pool__20261120.csv": "连板数,名称,所属行业\ninf,甲,test\n-inf,乙,test\n2.5,丙,test\n"
                                                  "nan,丁,test\n0,戊,test\n2,己,test\n"})
    out = tmp_path / "out"
    assert lu.main(["--date", "20261120", "--output-dir", str(out)]) == 0
    d = read_only_json(out, PREFIX)["data"]
    assert (d["limit_up"], d["max_streak"]) == (6, 2)
    assert d["ladder"] == [{"streak": 2, "count": 1, "names": ["己"]}]


def test_only_invalid_streak_ok(replay_copy, tmp_path):
    replay_copy(files={"zt_pool__20261120.csv": "连板数,名称,所属行业\ninf,Test,Example\n"})
    out = tmp_path / "out"
    assert lu.main(["--date", "20261120", "--output-dir", str(out)]) == 0
    d = read_only_json(out, PREFIX)["data"]
    assert (d["limit_up"], d["max_streak"], d["ladder"]) == (1, None, [])


@pytest.mark.parametrize("pool, limit_up, max_streak, first", [
    (",Sample,Test\n", 1, None, 0),
    (",甲,test\n2,乙,test\n1,丙,test\n", 3, 2, 1),
])
def test_missing_streak_flagged(replay_copy, tmp_path, capsys, pool, limit_up, max_streak, first):
    replay_copy(files={"zt_pool__20261120.csv": "连板数,名称,所属行业\n" + pool})
    out = tmp_path / "out"
    assert lu.main(["--date", "20261120", "--output-dir", str(out)]) == 0
    doc = read_only_json(out, PREFIX)
    d = doc["data"]
    assert (d["limit_up"], d["max_streak"], d["streak_missing"]) == (limit_up, max_streak, 1)
    assert d["previous"]["count"] == 50 and d["promotion_rate"] is None
    assert any("连板数缺失" in w and "晋级率" in w for w in doc["warnings"])
    md = capsys.readouterr().out
    assert "其余为首板" not in md
    assert f"首板 {first} 家；另有 1 家连板数缺失" in md
    assert "晋级率：不可用（1 家涨停股连板数缺失）" in md


def test_no_missing_streak_reports_zero(demo, tmp_path, capsys):
    assert lu.main(["--date", "20261120", "--output-dir", str(tmp_path)]) == 0
    assert read_only_json(tmp_path, PREFIX)["data"]["streak_missing"] == 0
    assert "合计 15 家；其余为首板。" in capsys.readouterr().out
