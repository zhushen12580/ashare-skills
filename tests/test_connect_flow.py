import re

from conftest import DEMO, csv_rows, load_script, read_only_json

cf = load_script("ashare-connect-flow", "connect_flow")
PREFIX = "ashare-connect-flow_"


def test_streak():
    assert cf.streak([1, 2, -1, 3, 4]) == 2 and cf.streak([1, -2, -3]) == -2
    assert cf.streak([5, 0]) == 0 and cf.streak([]) == 0 and cf.streak([1, None]) == 0
    assert cf.streak([None, 1, 0, -1]) == -1 and cf.streak([1, 2, 3]) == 3


def test_replay_report(demo, tmp_path, capsys):
    assert cf.main(["--date", "20261120", "--output-dir", str(tmp_path)]) == 0
    md = capsys.readouterr().out
    assert "## 南向资金" in md and "## 北向资金" in md
    assert re.findall(r"^## (.+)$", md, re.M) == ["当日概况", "南向资金", "北向资金", "免责声明"]
    assert md.splitlines()[0] == "# 沪深港通资金（2026-11-20）" and "回放模式" in md.split("\n## ")[0]
    doc = read_only_json(tmp_path, PREFIX)
    d = doc["data"]
    sb = d["southbound"]
    assert len(sb["daily"]) == 20 and sb["daily"][-1]["date"] == "2026-11-20"
    assert [x["date"] for x in sb["daily"]] == sorted(x["date"] for x in sb["daily"])
    assert sb["sum_5d"] == round(sum(x["net_buy"] for x in sb["daily"][-5:]), 2)
    assert sb["sum_20d"] == round(sum(x["net_buy"] for x in sb["daily"]), 2)
    assert sb["streak"] == 3
    nb = d["northbound"]
    assert nb["disclosed"] is False and all(x["net_buy"] is None and x["turnover"] is None for x in nb["daily"])
    assert len(nb["daily"]) == 20 and nb["note"] == cf.NORTH_NOTE
    north_md = md.split("## 北向资金")[1]
    assert "未披露" in north_md and "2024-08-19" in north_md
    assert re.search(r"\| 0\.00 \|", north_md) is None
    assert len(d["summary"]) == 4 and doc["as_of"] == "2026-11-20"
    assert all(s["net_buy"] is None for s in d["summary"] if s["direction"] == "北向")
    south_total = sum(s["net_buy"] for s in d["summary"] if s["direction"] == "南向")
    assert round(south_total, 2) == sb["daily"][-1]["net_buy"]
    assert (tmp_path / "ashare-connect-flow_20261120.json").exists()


def test_date_and_days_filter(demo, tmp_path, capsys):
    assert cf.main(["--date", "20261118", "--days", "5", "--output-dir", str(tmp_path)]) == 0
    doc = read_only_json(tmp_path, PREFIX)
    daily = doc["data"]["southbound"]["daily"]
    assert len(daily) == 5 and daily[-1]["date"] == "2026-11-18" and doc["as_of"] == "2026-11-18"
    assert doc["data"]["southbound"]["sum_20d"] is not None  # 合计基于全部不晚于 --date 的序列
    assert doc["data"]["summary"] is None and doc["warnings"]  # 概况只有 2026-11-20 的数据


def test_non_trading_day_uses_previous(demo, tmp_path, capsys):
    assert cf.main(["--date", "20261122", "--output-dir", str(tmp_path)]) == 0
    assert read_only_json(tmp_path, PREFIX)["as_of"] == "2026-11-20"


def test_north_disclosed(replay_copy, tmp_path, capsys):
    header = (DEMO / "hsgt_hist__north.csv").read_text(encoding="utf-8").splitlines()[0]
    pad = "," * (header.count(",") - 3)
    rows = ["2026-11-18,12.5,600.25,587.75", "2026-11-19,-3.2,,410.0", "2026-11-20,8.08,500.5,492.42"]
    replay_copy(files={"hsgt_hist__north.csv": "\n".join([header, *(r + pad for r in rows)]) + "\n"})
    assert cf.main(["--date", "20261120", "--output-dir", str(tmp_path / "out")]) == 0
    md = capsys.readouterr().out
    nb = read_only_json(tmp_path / "out", PREFIX)["data"]["northbound"]
    assert nb["disclosed"] is True and nb["note"] == ""
    assert nb["daily"] == [{"date": "2026-11-18", "net_buy": 12.5, "turnover": 1188.0},
                           {"date": "2026-11-19", "net_buy": -3.2, "turnover": None},
                           {"date": "2026-11-20", "net_buy": 8.08, "turnover": 992.92}]
    assert "2024-08-19" not in md.split("## 北向资金")[1]


def test_summary_missing_degrades(replay_copy, tmp_path, capsys):
    replay_copy(drop=["hsgt_summary.csv"])
    assert cf.main(["--date", "20261120", "--output-dir", str(tmp_path / "out")]) == 0
    md = capsys.readouterr().out
    doc = read_only_json(tmp_path / "out", PREFIX)
    assert doc["data"]["summary"] is None and any("hsgt_summary" in w for w in doc["warnings"])
    assert "数据暂不可用" in md.split("## 当日概况")[1].split("\n## ")[0]


def test_no_data_before_date(demo, tmp_path, capsys):
    assert cf.main(["--date", "20200101", "--output-dir", str(tmp_path)]) == 3
    err = capsys.readouterr().err
    assert "没有南向资金数据" in err and "Traceback" not in err
    assert not list(tmp_path.iterdir())


def test_bad_days(demo, tmp_path, capsys):
    assert cf.main(["--days", "0", "--output-dir", str(tmp_path)]) == 2
    assert not list(tmp_path.iterdir())


def test_fixture_south_is_descending():
    dates = [r["日期"] for r in csv_rows(DEMO / "hsgt_hist__south.csv")]
    assert len(dates) == 40 and dates == sorted(dates, reverse=True) and dates[0] == "2026-11-20"


def test_streak_uses_unrounded_net(replay_copy, tmp_path, capsys):
    header = "日期,当日成交净买额,买入成交额,卖出成交额\n"
    replay_copy(files={"hsgt_hist__south.csv": header + "2026-11-19,-0.003,1,1\n2026-11-20,0.004,1,1\n",
                       "hsgt_hist__north.csv": header + "2026-11-20,,1,1\n"})
    assert cf.main(["--date", "20261120", "--output-dir", str(tmp_path / "out")]) == 0
    sb = read_only_json(tmp_path / "out", PREFIX)["data"]["southbound"]
    assert sb["streak"] == 1 and [x["net_buy"] for x in sb["daily"]] == [-0.0, 0.0]
    assert "连续 1 日净买入" in capsys.readouterr().out


def test_non_finite_summary_count_is_null(replay_copy, tmp_path):
    text = (DEMO / "hsgt_summary.csv").read_text(encoding="utf-8").replace(",817,33,282,", ",inf,33,-inf,")
    replay_copy(files={"hsgt_summary.csv": text})
    assert cf.main(["--date", "20261120", "--output-dir", str(tmp_path / "out")]) == 0
    row = read_only_json(tmp_path / "out", PREFIX)["data"]["summary"][0]
    assert (row["board"], row["up"], row["flat"], row["down"]) == ("沪股通", None, 33, None)
