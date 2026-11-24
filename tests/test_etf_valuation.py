import json
import re
import statistics

import pandas as pd
import pytest
from conftest import DEMO, csv_rows, load_script, read_only_json

ev = load_script("ashare-etf-valuation", "etf_valuation")
PREFIX = "ashare-etf-valuation_"
PE_HEAD = "日期,指数,等权静态市盈率,静态市盈率,静态市盈率中位数,等权滚动市盈率,滚动市盈率,滚动市盈率中位数\n"


def test_percentile_and_status():
    assert ev.percentile([1, 2, 3, 4], 3) == 75.0
    assert round(ev.percentile([2, 1, 3], 1), 2) == 33.33  # 完整精度，输出时才取整
    assert [ev.valuation_status(p) for p in (29.99, 30, 70, 70.01)] == ["低估", "适中", "适中", "高估"]


def test_maps():
    assert len(ev.ETF_MAP) == 10 and len(ev.INDEXES) == 12
    assert ev.ETF_MAP["510300"] == ev.ETF_MAP["159919"] == ("沪深300", "000300")
    assert {ev.INDEXES[n] for n in ("上证380", "中证100", "中证800")} == {"000009", "000903", "000906"}
    assert all(ev.INDEXES[name] == code for name, code in ev.ETF_MAP.values())
    assert ev.resolve_target("sh510050", None) == ("510050", "上证50", "000016")
    assert ev.resolve_target(None, "中证800") == ev.resolve_target(None, "000906") == (None, "中证800", "000906")


def test_fixture_shape():
    pe, pb = csv_rows(DEMO / "index_pe__000300.csv"), csv_rows(DEMO / "index_pb__000300.csv")
    assert len(pe) == len(pb) == 263 and [r["日期"] for r in pe] == [r["日期"] for r in pb]
    assert pe[0]["日期"] == "2016-11-04" and pe[-1]["日期"] == "2026-11-20"
    assert all(9 <= float(r["滚动市盈率"]) <= 16 for r in pe)
    assert all(1.1 <= float(r["市净率"]) <= 1.8 for r in pb)


def test_story_510300(demo, tmp_path, capsys):
    assert ev.main(["--code", "510300", "--date", "20261120", "--output-dir", str(tmp_path)]) == 0
    md = capsys.readouterr().out
    assert "跟踪指数：沪深300" in md and "PE（TTM）" in md and "PB" in md
    assert re.findall(r"^## (.+)$", md, re.M) == ["估值概览", "历史区间", "免责声明"]
    assert md.splitlines()[0] == "# ETF 估值分位（2026-11-20）" and "回放模式" in md.split("\n## ")[0]
    d = json.loads((tmp_path / "ashare-etf-valuation_510300_20261120.json").read_text(encoding="utf-8"))
    data = d["data"]
    assert (data["etf_code"], data["index"], data["index_code"]) == ("510300", "沪深300", "000300")
    assert 0 <= data["pe_percentile"] <= 100 and data["status"] in {"低估", "适中", "高估"}
    pe = [(r["日期"], float(r["滚动市盈率"])) for r in csv_rows(DEMO / "index_pe__000300.csv")]
    win = [v for day, v in pe if "2016-11-20" <= day <= "2026-11-20"]
    assert data["pe_percentile"] == round(sum(v <= win[-1] for v in win) / len(win) * 100, 2)
    assert not any("不足" in w for w in d["warnings"])
    assert d["as_of"] == "2026-11-20" and data["pe_ttm"] == win[-1]
    assert data["window"] == {"start": "2016-11-20", "end": "2026-11-20", "years": 10.0}
    assert data["pe_stats"] == {"min": min(win), "median": round(statistics.median(win), 2), "max": max(win)}
    pb = [(r["日期"], float(r["市净率"])) for r in csv_rows(DEMO / "index_pb__000300.csv")]
    pb_win = [v for day, v in pb if "2016-11-20" <= day <= "2026-11-20"]
    assert data["pb"] == pb_win[-1]
    assert data["pb_percentile"] == round(sum(v <= pb_win[-1] for v in pb_win) / len(pb_win) * 100, 2)
    assert data["pb_stats"]["min"] == min(pb_win) and data["pb_stats"]["max"] == max(pb_win)
    assert data["status"] == ev.valuation_status(data["pe_percentile"]) and f"估值状态：{data['status']}" in md


@pytest.mark.parametrize("code", ["588000", "abc"])
def test_unsupported_etf(demo, tmp_path, capsys, code):
    assert ev.main(["--code", code, "--output-dir", str(tmp_path)]) == 2
    err = capsys.readouterr().err
    assert f"不支持的 ETF 代码：{code}" in err and all(c in err for c in ev.ETF_MAP)
    assert "Traceback" not in err and not list(tmp_path.iterdir())


def test_index_option(demo, tmp_path, capsys):
    for i, index in enumerate(["沪深300", "000300"]):
        out = tmp_path / str(i)
        assert ev.main(["--index", index, "--date", "20261120", "--output-dir", str(out)]) == 0
        data = read_only_json(out, PREFIX + "000300_")["data"]
        assert data["etf_code"] is None and data["index_code"] == "000300" and data["index"] == "沪深300"
    assert "指数：沪深300（000300）" in capsys.readouterr().out
    assert ev.main(["--index", "999999", "--output-dir", str(tmp_path / "x")]) == 2
    err = capsys.readouterr().err
    assert "不支持的指数：999999" in err and all(f"{n}（{c}）" in err for n, c in ev.INDEXES.items())


def test_159919_same_index(demo, tmp_path):
    assert ev.main(["--code", "159919", "--date", "20261120", "--output-dir", str(tmp_path)]) == 0
    data = read_only_json(tmp_path, PREFIX + "159919_")["data"]
    assert data["etf_code"] == "159919" and data["index_code"] == "000300"


def test_short_history_warning(demo, tmp_path):
    assert ev.main(["--code", "510300", "--years", "15", "--output-dir", str(tmp_path)]) == 0
    doc = read_only_json(tmp_path, PREFIX)
    assert [w for w in doc["warnings"] if "不足 15 年" in w] == [f"{m} 历史数据仅 10.0 年，不足 15 年，已按全部历史计算"
                                                                for m in ("PE", "PB")]
    window = doc["data"]["window"]
    assert window["start"] == "2016-11-04" and window["years"] < 15


@pytest.mark.parametrize("pb_file", [None, "日期,指数,市净率,等权市净率,市净率中位数\n2010-01-08,,1.5,,\n"])
def test_pb_missing_degrades(replay_copy, tmp_path, capsys, pb_file):
    if pb_file is None:
        replay_copy(drop=["index_pb__000300.csv"])
    else:  # PB 最后一条早于统计窗口
        replay_copy(files={"index_pb__000300.csv": pb_file})
    assert ev.main(["--code", "510300", "--output-dir", str(tmp_path / "out")]) == 0
    md = capsys.readouterr().out
    doc = read_only_json(tmp_path / "out", PREFIX)
    d = doc["data"]
    assert d["pb"] is None and d["pb_percentile"] is None and d["pb_stats"] is None
    assert doc["warnings"] and any("PB 数据暂不可用" in w for w in doc["warnings"])
    assert d["pe_percentile"] is not None and "PB：数据暂不可用" in md


def test_dropna_date_filter_and_leap_day(replay_copy, tmp_path):
    rows = ["2014-02-27,,,,,,10,", "2014-02-28,,,,,,11,", "2020-06-01,,,,,,-,", "2022-01-01,,,,,,13,",
            "2024-02-29,,,,,,12,", "2024-03-01,,,,,,20,"]
    replay_copy(files={"index_pe__000300.csv": PE_HEAD + "\n".join(rows) + "\n"})
    assert ev.main(["--index", "000300", "--date", "20240302", "--output-dir", str(tmp_path / "out")]) == 0
    doc = read_only_json(tmp_path / "out", PREFIX)
    assert doc["as_of"] == "2024-03-01"
    assert ev.main(["--index", "000300", "--date", "2024-02-29", "--output-dir", str(tmp_path / "leap")]) == 0
    doc = read_only_json(tmp_path / "leap", PREFIX)
    d = doc["data"]
    assert doc["as_of"] == "2024-02-29" and d["pe_ttm"] == 12.0
    assert d["window"] == {"start": "2014-02-28", "end": "2024-02-29", "years": 10.0}
    assert d["pe_percentile"] == 66.67 and d["pe_stats"] == {"min": 11.0, "median": 12.0, "max": 13.0}
    assert d["status"] == "适中" and not any(w.startswith("PE 历史数据仅") for w in doc["warnings"])
    assert any(w.startswith("PB 历史数据仅 ") and "不足 10 年" in w for w in doc["warnings"])  # demo 的 PB 从 2016 年起
    # PB 同样截到 --date，与 PE 的日期不一致时给出提示
    pb_day, pb = [(r["日期"], float(r["市净率"])) for r in csv_rows(DEMO / "index_pb__000300.csv")
                  if r["日期"] <= "2024-02-29"][-1]
    assert d["pb"] == pb and f"PB 数据截至 {pb_day}，早于 PE 数据日期 2024-02-29" in doc["warnings"]


@pytest.mark.parametrize("pe_file", [None, PE_HEAD, PE_HEAD + "2026-11-21,,,,,,12,\n"])
def test_pe_unavailable_exit_3(replay_copy, tmp_path, capsys, pe_file):
    if pe_file is None:
        replay_copy(drop=["index_pe__000300.csv"])
    else:
        replay_copy(files={"index_pe__000300.csv": pe_file})
    assert ev.main(["--code", "510300", "--date", "20261120", "--output-dir", str(tmp_path / "out")]) == 3
    err = capsys.readouterr().err
    assert "数据获取失败" in err and "Traceback" not in err and not (tmp_path / "out").exists()


@pytest.mark.parametrize("argv", [[], ["--code", "510300", "--index", "沪深300"], ["--code", "510300", "--years", "0"],
                                  ["--code", "510300", "--years", "x"], ["--code", "510300", "--date", "20261301"]])
def test_bad_args(demo, tmp_path, argv):
    assert ev.main([*argv, "--output-dir", str(tmp_path / "out")]) == 2
    assert not (tmp_path / "out").exists()


def test_pb_uses_requested_cutoff(replay_copy, tmp_path):
    pe = (DEMO / "index_pe__000300.csv").read_text(encoding="utf-8").splitlines(keepends=True)
    replay_copy(files={"index_pe__000300.csv": "".join(pe[:-2])})  # PE 截至 2026-10-23，PB 截至 2026-11-20
    assert ev.main(["--code", "510300", "--date", "20261120", "--output-dir", str(tmp_path / "out")]) == 0
    doc = read_only_json(tmp_path / "out", PREFIX)
    pb = {r["日期"]: float(r["市净率"]) for r in csv_rows(DEMO / "index_pb__000300.csv")}
    assert doc["as_of"] == "2026-10-23" and doc["data"]["pb"] == pb["2026-11-20"] != pb["2026-10-23"]
    assert "PB 数据截至 2026-11-20，晚于 PE 数据日期 2026-10-23" in doc["warnings"]


def test_newer_pb_inside_window_counted(tmp_path, monkeypatch):
    fx = tmp_path / "fx"
    fx.mkdir()
    (fx / "index_pe__000300.csv").write_text("日期,滚动市盈率\n2025-11-20,15\n2026-11-19,20\n", encoding="utf-8")
    (fx / "index_pb__000300.csv").write_text("日期,市净率\n2025-11-19,1\n2026-11-19,3\n2026-11-20,2\n", encoding="utf-8")
    monkeypatch.setenv(ev.ac.FIXTURES_ENV, str(fx))
    assert ev.main(["--code", "510300", "--date", "20261120", "--years", "1", "--output-dir", str(tmp_path / "out")]) == 0
    doc = read_only_json(tmp_path / "out", PREFIX)
    d = doc["data"]
    assert doc["as_of"] == "2026-11-19" and (d["pe_ttm"], d["pe_percentile"]) == (20.0, 100.0)
    assert (d["pb"], d["pb_percentile"], d["pb_stats"]) == (2.0, 50.0, {"min": 2.0, "median": 2.5, "max": 3.0})


def test_short_pe_history_does_not_cut_pb(tmp_path, monkeypatch):
    # PE 只有半年历史时，PB 仍按 --date 往前 1 年（2025-11-22 起）取样，三条都在窗口内
    fx = tmp_path / "fx"
    fx.mkdir()
    (fx / "index_pe__000300.csv").write_text("日期,滚动市盈率\n2026-06-01,20\n2026-11-20,10\n", encoding="utf-8")
    (fx / "index_pb__000300.csv").write_text("日期,市净率\n2026-01-01,1\n2026-11-20,2\n2026-11-21,1.5\n",
                                             encoding="utf-8")
    monkeypatch.setenv(ev.ac.FIXTURES_ENV, str(fx))
    assert ev.main(["--code", "510300", "--date", "20261122", "--years", "1", "--output-dir", str(tmp_path / "out")]) == 0
    doc = read_only_json(tmp_path / "out", PREFIX)
    d = doc["data"]
    assert (d["pe_percentile"], d["window"]["start"]) == (50.0, "2026-06-01")
    assert d["pb_window"] == {"start": "2026-01-01", "end": "2026-11-22", "years": 0.9}
    assert "PB 历史数据仅 0.9 年，不足 1 年，已按全部历史计算" in doc["warnings"]
    md = (tmp_path / "out" / "ashare-etf-valuation_510300_20261120.md").read_text(encoding="utf-8")
    assert "统计窗口：PE 2026-06-01 至 2026-11-22（0.5 年）；PB 2026-01-01 至 2026-11-22（0.9 年）" in md
    assert (d["pb"], d["pb_percentile"], d["pb_stats"]) == (1.5, 66.67, {"min": 1.0, "median": 1.5, "max": 2.0})


def test_non_finite_observations_ignored(tmp_path, monkeypatch, capsys):
    # inf 不是有效估值：跳过它，当前值取 2026-11-19 的那一条
    fx = tmp_path / "fx"
    fx.mkdir()
    (fx / "index_pe__000300.csv").write_text("日期,滚动市盈率\n2026-11-19,10\n2026-11-20,inf\n", encoding="utf-8")
    (fx / "index_pb__000300.csv").write_text("日期,市净率\n2026-11-19,1.5\n2026-11-20,-inf\n", encoding="utf-8")
    monkeypatch.setenv(ev.ac.FIXTURES_ENV, str(fx))
    assert ev.main(["--code", "510300", "--date", "20261120", "--output-dir", str(tmp_path / "out")]) == 0
    md = capsys.readouterr().out
    doc = read_only_json(tmp_path / "out", PREFIX)
    d = doc["data"]
    assert doc["as_of"] == "2026-11-19" and (d["pe_ttm"], d["pe_percentile"]) == (10.0, 100.0)
    assert d["pe_stats"] == {"min": 10.0, "median": 10.0, "max": 10.0} and d["pb"] == 1.5
    assert "PE（TTM）：10.00，历史分位 100.00%" in md and "inf" not in md


def test_window_anchored_to_cutoff(demo, tmp_path):
    assert ev.main(["--code", "510300", "--date", "20261122", "--years", "1", "--output-dir", str(tmp_path)]) == 0
    doc = read_only_json(tmp_path, PREFIX)
    d = doc["data"]
    assert doc["as_of"] == "2026-11-20"
    assert d["window"] == {"start": "2025-11-22", "end": "2026-11-22", "years": 1.0}
    for col, file, key in (("滚动市盈率", "index_pe__000300.csv", "pe"), ("市净率", "index_pb__000300.csv", "pb")):
        win = [float(r[col]) for r in csv_rows(DEMO / file) if "2025-11-22" <= r["日期"] <= "2026-11-20"]
        assert d[f"{key}_stats"]["min"] == min(win) and d[f"{key}_stats"]["max"] == max(win)
        assert d[f"{key}_percentile"] == round(sum(v <= win[-1] for v in win) / len(win) * 100, 2)


def test_status_uses_full_precision(replay_copy, tmp_path):
    days = [f"{d:%Y-%m-%d}" for d in pd.bdate_range(end="2026-11-20", periods=2007)]
    values = [10] * 1404 + [20] * 602 + [10]  # 分位 1405 / 2007 = 70.00498%，显示 70.00%，但已高于 70
    replay_copy(files={"index_pe__000300.csv": PE_HEAD + "".join(f"{d},,,,,,{v},\n" for d, v in zip(days, values))})
    assert ev.main(["--index", "000300", "--date", "20261120", "--output-dir", str(tmp_path)]) == 0
    d = read_only_json(tmp_path, PREFIX)["data"]
    assert (d["pe_percentile"], d["status"]) == (70.0, "高估")
