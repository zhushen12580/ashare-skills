import re
import sys
import types
from collections import Counter
from datetime import date

import pandas as pd
import pytest
from conftest import DEMO, csv_rows, load_script, read_only_json

ec = load_script("ashare-earnings-calendar", "earnings_calendar")
PREFIX = "ashare-earnings-calendar_"
SCHEDULE = DEMO / "report_schedule__20260930.csv"
FORECAST = DEMO / "earnings_forecast__20260930.csv"
STORY = ["--date", "20261020", "--days", "14", "--period", "20260930"]
TYPES = {"预增", "略增", "扭亏", "续盈", "预减", "略减", "首亏", "续亏", "不确定"}


def _event(r: dict) -> str | None:
    return r["实际披露时间"] or ec.planned_date(r["首次预约时间"], r["一次变更日期"], r["二次变更日期"], r["三次变更日期"])


def _section(md: str, title: str) -> str:
    return md.split(f"## {title}")[1].split("\n## ")[0]


def test_auto_period():
    cases = {(2026, 1, 1): "20251231", (2026, 4, 30): "20251231", (2026, 5, 1): "20260630", (2026, 8, 31): "20260630",
             (2026, 9, 1): "20260930", (2026, 10, 31): "20260930", (2026, 11, 1): "20261231", (2026, 12, 31): "20261231"}
    assert all(ec.auto_period(date(*k)) == v for k, v in cases.items())


def test_planned_date():
    assert ec.planned_date("2026-10-25", "2026-10-28", None, "") == "2026-10-28"
    assert ec.planned_date("a", "b", "c", "d") == "d" and ec.planned_date(None, float("nan"), "", None) is None
    assert ec.planned_date("2026-10-25", None, None, None) == "2026-10-25"


def test_fixture_shape():
    rows = csv_rows(SCHEDULE)
    by_code = {r["股票代码"]: r for r in rows}
    assert 100 <= len(rows) <= 140 and len(by_code) == len(rows)
    assert all("2026-10-10" <= x <= "2026-10-31"
               for r in rows for x in (r["首次预约时间"], r["一次变更日期"], r["二次变更日期"], r["三次变更日期"]) if x)
    mt = by_code["600519"]
    assert (mt["股票简称"], mt["首次预约时间"], mt["一次变更日期"]) == ("贵州茅台", "2026-10-25", "2026-10-28")
    assert not (mt["二次变更日期"] or mt["三次变更日期"] or mt["实际披露时间"])
    assert by_code["000858"]["实际披露时间"] == "2026-10-15"
    assert sum(bool(r["二次变更日期"] or r["三次变更日期"]) for r in rows) >= 5
    assert sum("2026-10-20" <= r["实际披露时间"] <= "2026-11-02" for r in rows) >= 10

    fc = csv_rows(FORECAST)
    assert 50 <= len(fc) <= 70 and {r["预告类型"] for r in fc} == TYPES
    assert len({r["股票代码"] for r in fc if r["预告类型"] == "预增"}) >= 12
    assert any(r["股票代码"] == "600519" and r["预告类型"] == "预增" for r in fc)
    assert sum(not r["业绩变动幅度"] for r in fc) == 2
    dup = [c for c, n in Counter(r["股票代码"] for r in fc).items() if n > 1]
    assert len(dup) == 1 and len({r["预测指标"] for r in fc if r["股票代码"] == dup[0]}) == 2


def test_story_window(demo, tmp_path, capsys):
    assert ec.main([*STORY, "--output-dir", str(tmp_path)]) == 0
    md = capsys.readouterr().out
    assert re.findall(r"^## (.+)$", md, re.M) == ["按日披露数量", "披露明细", "业绩预告分布", "业绩预告明细", "免责声明"]
    assert md.splitlines()[0] == "# 财报日历（20260930 报告期）（2026-10-20）"
    assert "回放模式" in md.split("\n## ")[0]
    assert (tmp_path / f"{PREFIX}20261020.md").exists()
    doc = read_only_json(tmp_path, PREFIX)
    d = doc["data"]
    assert doc["as_of"] == "2026-10-20"
    assert d["period"] == "20260930" and d["window"] == ["2026-10-20", "2026-11-02"]
    assert all("2026-10-20" <= x["date"] <= "2026-11-02" for x in d["by_day"])
    days = [x["date"] for x in d["by_day"]]
    assert days == sorted(days)
    md_days = re.findall(r"^\| (\d{4}-\d{2}-\d{2}) \|", _section(md, "按日披露数量"), re.M)
    assert md_days == days

    expected = Counter(x for x in map(_event, csv_rows(SCHEDULE)) if x and "2026-10-20" <= x <= "2026-11-02")
    assert {x["date"]: x["count"] for x in d["by_day"]} == expected
    total = sum(expected.values())
    assert total > 50 and f"共 {total} 家" in md
    assert len(d["items"]) == 50 and set(d["items"][0]) == {"code", "name", "scheduled", "actual"}
    events = [i["actual"] or i["scheduled"] for i in d["items"]]
    assert events == sorted(events) and all("2026-10-20" <= x <= "2026-11-02" for x in events)
    assert len(re.findall(r"^\| \d{6} \|", _section(md, "披露明细"), re.M)) == 50


def test_codes_filter(demo, tmp_path, capsys):
    argv = ["--date", "20261020", "--days", "14", "--codes", "600519, sz000858,"]  # 不传 --period：自动取 20260930
    assert ec.main([*argv, "--output-dir", str(tmp_path)]) == 0
    md = capsys.readouterr().out
    d = read_only_json(tmp_path, PREFIX)["data"]
    assert d["period"] == "20260930"
    assert d["items"] == [{"code": "600519", "name": "贵州茅台", "scheduled": "2026-10-28", "actual": None}]
    detail = _section(md, "披露明细")
    assert sorted(re.findall(r"^\| (\d{6}) \|", detail, re.M)) == ["000858", "600519"]
    assert "窗口内无披露计划" in detail and "窗口内无披露计划" not in detail.split("600519")[1].split("\n")[0]
    assert {i["code"] for i in d["forecasts"]["items"]} <= {"600519", "000858"}
    assert any(i["code"] == "600519" and i["type"] == "预增" for i in d["forecasts"]["items"])
    assert sum(x["count"] for x in d["by_day"]) > 50  # --codes 只影响明细，按日统计仍是全市场


@pytest.mark.parametrize("codes", ["600519,858", "600519，000858"])
def test_codes_powershell_array(demo, tmp_path, capsys, codes):
    # PowerShell 把未加引号的 600519,000858 当成数字数组，实际传入 "600519,858"；纯数字按 A 股补足 6 位；也接受全角逗号
    assert ec.main([*STORY, "--codes", codes, "--output-dir", str(tmp_path)]) == 0
    detail = _section(capsys.readouterr().out, "披露明细")
    assert sorted(re.findall(r"^\| (\d{6}) \|", detail, re.M)) == ["000858", "600519"]


def test_forecast_top10(demo, tmp_path):
    assert ec.main([*STORY, "--output-dir", str(tmp_path)]) == 0
    f = read_only_json(tmp_path, PREFIX)["data"]["forecasts"]
    items = f["items"]
    assert len(items) == 10 and all(i["type"] == "预增" for i in items)
    assert set(items[0]) == {"code", "name", "type", "indicator", "change_pct", "notice_date"}
    pcts = [i["change_pct"] for i in items]
    assert None not in pcts and pcts == sorted(pcts, reverse=True)
    assert len({i["code"] for i in items}) == 10

    rows = csv_rows(FORECAST)
    first = {}
    for r in rows:
        first.setdefault(r["股票代码"], r)
    assert {t["type"]: t["count"] for t in f["by_type"]} == Counter(r["预告类型"] for r in first.values())
    counts = [t["count"] for t in f["by_type"]]
    assert counts == sorted(counts, reverse=True)
    # 重复代码保留文件中的第一行
    dup = next(c for c, n in Counter(r["股票代码"] for r in rows).items() if n > 1)
    item = next(i for i in items if i["code"] == dup)
    assert item["indicator"] == first[dup]["预测指标"] and item["change_pct"] == float(first[dup]["业绩变动幅度"])
    assert item["notice_date"] == first[dup]["公告日期"]


def test_forecast_missing_degrades(replay_copy, tmp_path, capsys):
    replay_copy(drop=["earnings_forecast__20260930.csv"])
    out = tmp_path / "out"
    assert ec.main([*STORY, "--output-dir", str(out)]) == 0
    md = capsys.readouterr().out
    doc = read_only_json(out, PREFIX)
    assert doc["data"]["forecasts"] is None and doc["data"]["by_day"]
    assert any("业绩预告数据暂不可用" in w for w in doc["warnings"])
    assert "数据暂不可用" in _section(md, "业绩预告分布") and "数据暂不可用" in _section(md, "业绩预告明细")


def test_schedule_missing_exit_3(replay_copy, tmp_path, capsys):
    replay_copy(drop=["report_schedule__20260930.csv"])
    assert ec.main([*STORY, "--output-dir", str(tmp_path / "out")]) == 3
    err = capsys.readouterr().err
    assert "report_schedule__20260930.csv" in err and "Traceback" not in err
    assert not (tmp_path / "out").exists()


@pytest.mark.parametrize("fixtures", ["no-such-dir", None])
def test_schedule_missing_in_november_exit_3(replay_copy, monkeypatch, tmp_path, capsys, fixtures):
    # 回放文件缺失是数据错误，即使 11–12 月年报预约尚未公布，也不能当成「暂无预约数据」
    if fixtures:
        monkeypatch.setenv(ec.ac.FIXTURES_ENV, fixtures)
    else:
        replay_copy()  # 演示数据没有 20261231 期
    assert ec.main(["--date", "20261123", "--output-dir", str(tmp_path / "out")]) == 3
    err = capsys.readouterr().err
    assert "数据获取失败" in err and "report_schedule__20261231.csv" in err and "Traceback" not in err
    assert not (tmp_path / "out").exists()


def _null_result(**kw):
    data_json = {"result": None}  # 东方财富没有数据时的响应
    return data_json["result"]["pages"]  # 与 akshare 的 stock_yysj_em 相同，报 TypeError


def _fake_ak(monkeypatch, schedule):
    monkeypatch.setattr(ec.ac.time, "sleep", lambda s: None)
    forecast = lambda **kw: pd.read_csv(FORECAST, dtype=str)  # noqa: E731
    monkeypatch.setitem(sys.modules, "akshare", types.SimpleNamespace(stock_yysj_em=schedule, stock_yjyg_em=forecast))


def test_live_unpublished_schedule_hints(monkeypatch, tmp_path, capsys):
    # 年报预约公布之前，东方财富返回 result 为 null，akshare 报 TypeError；这是确认的「暂无数据」
    _fake_ak(monkeypatch, _null_result)
    out = tmp_path / "out"
    assert ec.main(["--date", "20261123", "--output-dir", str(out)]) == 0
    md = capsys.readouterr().out
    doc = read_only_json(out, PREFIX)
    assert doc["data"]["period"] == "20261231" and doc["data"]["by_day"] == [] and doc["data"]["forecasts"]
    assert any("暂无预约数据" in w and "12 月下旬" in w for w in doc["warnings"])
    assert "12 月下旬" in md and "（无数据）" in _section(md, "按日披露数量")


def test_live_request_failure_in_november_exit_3(monkeypatch, tmp_path, capsys):
    def down(**kw):
        raise ConnectionError("连接被重置")

    _fake_ak(monkeypatch, down)
    assert ec.main(["--date", "20261123", "--output-dir", str(tmp_path / "out")]) == 3
    err = capsys.readouterr().err
    assert "report_schedule（stock_yysj_em）请求失败：ConnectionError" in err and "Traceback" not in err
    assert not (tmp_path / "out").exists()


def test_bad_period(demo, tmp_path, capsys):
    assert ec.main(["--period", "20260931", "--output-dir", str(tmp_path)]) == 2
    assert "0331" in capsys.readouterr().err and not list(tmp_path.iterdir())


@pytest.mark.parametrize("argv,msg", [(["--period", "2026093"], "0930"), (["--days", "0"], "--days"),
                                      (["--codes", "0700.HK"], "仅支持 A 股"), (["--codes", "600519,hk00700"], "仅支持 A 股"),
                                      (["--codes", "abc"], "无法识别"), (["--codes", ","], "没有有效代码"), (["--codes", "1234567"], "无法识别"),
                                      (["--date", "2026-13-01"], "无效日期"),
                                      (["--days", "99999999"], "日期范围"), (["--date", "99991231", "--days", "2"], "日期范围")])
def test_bad_args(demo, tmp_path, capsys, argv, msg):
    assert ec.main([*argv, "--output-dir", str(tmp_path)]) == 2
    err = capsys.readouterr().err
    assert msg in err and "Traceback" not in err
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("day,period,hint", [("20261120", "20261231", True), ("20261020", "20260930", False)])
def test_empty_schedule_hint(replay_copy, tmp_path, capsys, day, period, hint):
    header = SCHEDULE.read_text(encoding="utf-8").splitlines()[0] + "\n"
    replay_copy(files={f"report_schedule__{period}.csv": header})
    out = tmp_path / "out"
    assert ec.main(["--date", day, "--output-dir", str(out)]) == 0
    md = capsys.readouterr().out
    doc = read_only_json(out, PREFIX)
    d = doc["data"]
    assert d["period"] == period and d["by_day"] == [] and d["items"] == []
    assert any("暂无预约数据" in w for w in doc["warnings"])
    assert ("12 月下旬" in md) is hint
    assert "（无数据）" in _section(md, "按日披露数量")
