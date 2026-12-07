import argparse
import json
import re
import subprocess
import sys
import types
from datetime import date

import pandas as pd
import pytest
from conftest import ROOT

import ashare_common as ac


@pytest.mark.parametrize("raw,expected", [
    ("600519", ("600519", "A")), ("sh600519", ("600519", "A")), ("600519.SH", ("600519", "A")),
    ("SZ000001", ("000001", "A")), ("000001.sz", ("000001", "A")), ("920001", ("920001", "A")),
    ("00700", ("00700", "HK")), ("0700.HK", ("00700", "HK")), ("hk00700", ("00700", "HK")),
    ("700", ("00700", "HK")), (" 600519 ", ("600519", "A"))])
def test_norm_code(raw, expected):
    assert ac.norm_code(raw) == expected


@pytest.mark.parametrize("raw", ["abc", "", "6005190", "600519.HK", "６００５１９"])
def test_norm_code_rejects(raw):
    with pytest.raises(ac.UsageError, match="无法识别的代码"):
        ac.norm_code(raw)


def test_parse_date():
    assert ac.parse_date("20261120") == date(2026, 11, 20)
    assert ac.parse_date("2026-11-20") == date(2026, 11, 20)
    for bad in ["2026/11/20", "2026111", "20261320", "x"]:
        with pytest.raises(argparse.ArgumentTypeError):
            ac.parse_date(bad)
    assert ac.parse_date("19900101") == date(1990, 1, 1) and ac.parse_date("20991231") == date(2099, 12, 31)
    for far in ["00010101", "19891231", "21000101", "99991231"]:
        with pytest.raises(argparse.ArgumentTypeError, match="超出支持的日期范围"):
            ac.parse_date(far)


def test_today_and_replay_dir(monkeypatch):
    assert isinstance(ac.today_cn(), date)
    assert ac.replay_dir() is None
    monkeypatch.setenv(ac.FIXTURES_ENV, "tests/fixtures/demo")
    assert ac.replay_dir().name == "demo"


def test_pct():
    assert ac.pct(1, 4) == 25.0
    assert ac.pct(1, 3) == 33.33
    assert ac.pct(1, 0) is None
    assert ac.pct(None, 3) is None
    assert ac.pct(1, None) is None


def test_formatters():
    assert ac.fmt_num(20000, comma=True) == "20,000.00"
    assert ac.fmt_num(1500.05) == "1500.05"
    assert ac.fmt_num(1.23456, 3) == "1.235"
    assert ac.fmt_num(None) == "-"
    assert ac.fmt_num(float("nan")) == "-"
    assert ac.fmt_pct(3) == "3.00%"
    assert ac.fmt_pct(None) == "-"
    assert ac.fmt_yi(123456789) == "1.23"
    assert ac.fmt_yi(None) == "-"


def test_md_table():
    assert ac.md_table(["a", "b"], [[1, None], ["x|y", 2.5]]) == (
        "| a | b |\n| --- | --- |\n| 1 | - |\n| x\\|y | 2.5 |")
    assert ac.md_table(["a"], [[float("nan")], ["l1\nl2"]]) == "| a |\n| --- |\n| - |\n| l1 l2 |"
    assert ac.md_table(["a"], []) == "（无数据）"


def test_emit_writes_md_and_json(tmp_path, capsys):
    md_p, js_p = ac.emit("ashare-demo", "演示报告", [("第一节", "内容")], {"x": 1},
                         as_of=date(2026, 11, 20), params={"p": 1}, output_dir=tmp_path / "out", key="600519")
    assert md_p.name == "ashare-demo_600519_20261120.md" and js_p.suffix == ".json"
    assert js_p.name == "ashare-demo_600519_20261120.json"
    md = md_p.read_text(encoding="utf-8")
    assert md.startswith("# 演示报告（2026-11-20）")
    assert re.search(r"^数据来源：AKShare .+｜生成时间：\d{4}-\d\d-\d\d \d\d:\d\d:\d\d（UTC\+8）$", md, re.M)
    assert "提示：" not in md
    assert re.findall(r"^## (.+)$", md, re.M) == ["第一节", "免责声明"]
    assert "## 第一节\n\n内容\n\n## 免责声明" in md
    assert md.rstrip().endswith(ac.DISCLAIMER)
    out, err = capsys.readouterr()
    assert out.strip() == md.strip() and "已保存" in err and "已保存" not in out
    assert err.count("已保存：") == 2
    doc = json.loads(js_p.read_text(encoding="utf-8"))
    assert list(doc) == ["skill", "version", "generated_at", "as_of", "params", "data", "warnings", "disclaimer"]
    assert doc["as_of"] == "2026-11-20" and doc["generated_at"].endswith("+08:00") and doc["warnings"] == []
    assert doc["skill"] == "ashare-demo" and doc["version"] == ac.VERSION and doc["disclaimer"] == ac.DISCLAIMER
    assert doc["params"] == {"p": 1} and doc["data"] == {"x": 1}

    md_p, _ = ac.emit("ashare-demo", "演示报告", [], {}, as_of=date(2026, 11, 20), params={},
                      output_dir=tmp_path / "out")
    assert md_p.name == "ashare-demo_20261120.md"


def test_emit_replay_note(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv(ac.FIXTURES_ENV, str(tmp_path))
    md_p, js_p = ac.emit("ashare-demo", "t", [("一", "x")], {}, as_of=date(2026, 11, 20), params={},
                         output_dir=tmp_path, warnings=["另一条"])
    head = md_p.read_text(encoding="utf-8").split("\n## ")[0]
    assert f"> 提示：{ac.REPLAY_NOTE}\n> 提示：另一条" in head
    assert json.loads(js_p.read_text(encoding="utf-8"))["warnings"] == [ac.REPLAY_NOTE, "另一条"]

    md_p, js_p = ac.emit("ashare-demo", "t", [("一", "x")], {}, as_of=date(2026, 11, 20), params={},
                         output_dir=tmp_path, offline=True)
    md = md_p.read_text(encoding="utf-8")
    assert "回放模式" not in md and "数据来源：用户输入，离线计算" in md
    assert json.loads(js_p.read_text(encoding="utf-8"))["warnings"] == []


def test_emit_json_is_strict(tmp_path, capsys):
    import numpy as np
    import pandas as pd

    data = {"a": float("nan"), "b": np.int64(3), "c": np.float64("nan"), "d": date(2026, 1, 2),
            "e": [float("inf")], "f": np.bool_(True), "g": pd.NaT, "h": (np.float64(1.5), pd.Timestamp("2026-11-20"))}
    _, js_p = ac.emit("ashare-demo", "t", [], data, as_of=date(2026, 11, 20),
                      params={"out": tmp_path}, output_dir=tmp_path)
    text = js_p.read_text(encoding="utf-8")
    assert "NaN" not in text and "Infinity" not in text
    doc = json.loads(text)
    assert doc["data"] == {"a": None, "b": 3, "c": None, "d": "2026-01-02", "e": [None], "f": True,
                           "g": None, "h": [1.5, "2026-11-20T00:00:00"]}
    assert doc["params"] == {"out": str(tmp_path)}


def test_emit_unwritable_dir(tmp_path, capsys):
    (tmp_path / "f").write_text("x")
    with pytest.raises(ac.UsageError, match="无法写入输出目录"):
        ac.emit("ashare-demo", "t", [], {}, as_of=date(2026, 11, 20), params={},
                output_dir=tmp_path / "f" / "sub")
    assert capsys.readouterr().out == ""


def test_run_exit_codes(capsys):
    def raiser(exc):
        def main_fn(argv):
            raise exc
        return main_fn

    def bad_args(argv):
        argparse.ArgumentParser().parse_args(["--nope"])

    assert ac.run(raiser(ac.UsageError("参数不对")), []) == 2
    assert ac.run(raiser(ac.DataError("接口变了")), []) == 3
    assert ac.run(raiser(ImportError("x", name="pandas")), []) == 4
    assert ac.run(bad_args, []) == 2
    assert ac.run(lambda argv: None, []) == 0
    assert ac.run(lambda argv: 5, []) == 5
    err = capsys.readouterr().err
    assert "错误：参数不对" in err and "数据获取失败：接口变了" in err
    assert "缺少依赖 pandas，请运行 pip install akshare pandas" in err
    assert "Traceback" not in err


@pytest.mark.parametrize("argv, expected", [
    ([], "错误：缺少必填参数：--code"),
    (["--code", "1", "--x"], "错误：无法识别的参数：--x"),
    (["--code", "1", "--side", "x"], "错误：参数 --side：取值 'x' 无效，可选："),
    (["--code", "1", "--qty", "1.5"], "错误：参数 --qty：无效的值：'1.5'"),
    (["--code", "1", "--day", "2026"], "错误：参数 --day：无效日期：2026"),
    (["--code"], "错误：参数 --code：缺少取值"),
    (["--code", "1", "--a", "--b"], "错误：参数 --b：不能与以下参数同时使用：--a"),
])
def test_argument_parser_errors_in_chinese(capsys, argv, expected):
    p = ac.ArgumentParser(prog="demo")
    p.add_argument("--code", required=True)
    p.add_argument("--side", choices=["buy", "sell"])
    p.add_argument("--qty", type=int)
    p.add_argument("--day", type=ac.parse_date)
    g = p.add_mutually_exclusive_group()
    g.add_argument("--a", action="store_true")
    g.add_argument("--b", action="store_true")
    assert ac.run(p.parse_args, argv) == 2
    err = capsys.readouterr().err
    assert expected in err and err.startswith("用法：demo") and "error:" not in err and "usage:" not in err


def test_argument_parser_one_of_required(capsys):
    p = ac.ArgumentParser(prog="demo")
    g = p.add_mutually_exclusive_group(required=True)
    g.add_argument("--a")
    g.add_argument("--b")
    assert ac.run(p.parse_args, []) == 2
    assert "错误：必须提供以下参数之一：--a --b" in capsys.readouterr().err


def test_import_is_stdlib_only():
    code = ("import sys; sys.path.insert(0, 'shared'); import ashare_common; "
            "print('pandas' in sys.modules, 'akshare' in sys.modules)")
    r = subprocess.run([sys.executable, "-c", code], cwd=ROOT, capture_output=True, text=True)
    assert r.stdout.strip() == "False False"


def test_fetch_replay_keeps_strings(tmp_path, monkeypatch):
    (tmp_path / "a_hist__600519.csv").write_text("日期,代码,收盘\n2026-11-20,000001,10.50\n", encoding="utf-8")
    monkeypatch.setenv(ac.FIXTURES_ENV, str(tmp_path))
    monkeypatch.setitem(sys.modules, "akshare", None)  # 回放模式下一旦 import akshare 就会报错
    df = ac.fetch("a_hist", "600519")
    assert df.loc[0, "代码"] == "000001" and df.loc[0, "收盘"] == "10.50"


def test_fetch_replay_without_key(tmp_path, monkeypatch):
    (tmp_path / "a_spot.csv").write_text("﻿代码,最新价\n600519,-\n", encoding="utf-8")
    monkeypatch.setenv(ac.FIXTURES_ENV, str(tmp_path))
    df = ac.fetch("a_spot")
    assert list(df.columns) == ["代码", "最新价"] and df.loc[0, "代码"] == "600519" and df.loc[0, "最新价"] == "-"


def test_fetch_replay_missing_file(tmp_path, monkeypatch):
    monkeypatch.setenv(ac.FIXTURES_ENV, str(tmp_path))
    with pytest.raises(ac.DataError, match="回放文件不存在") as ei:
        ac.fetch("zt_pool", "20261120")
    assert "zt_pool__20261120.csv" in str(ei.value)


def test_fetch_replay_unparsable_file(tmp_path, monkeypatch):
    (tmp_path / "a_spot.csv").write_text("", encoding="utf-8")
    monkeypatch.setenv(ac.FIXTURES_ENV, str(tmp_path))
    with pytest.raises(ac.DataError, match="回放文件无法解析"):
        ac.fetch("a_spot")


def test_fetch_rejects_bad_key_and_name():
    for key in ["../x", "a b", "", "a_b"]:
        with pytest.raises(ValueError):
            ac.fetch("a_hist", key)
    with pytest.raises(ValueError):
        ac.fetch("nope")


def _fake_ak(monkeypatch, **funcs):
    monkeypatch.setitem(sys.modules, "akshare", types.SimpleNamespace(**funcs))


def test_fetch_live_uses_first_existing_alias(monkeypatch):
    calls = []

    def fake(**kw):
        calls.append(kw)
        return pd.DataFrame({"代码": ["000001"], "收盘": [10.5]})

    _fake_ak(monkeypatch, stock_zh_a_hist=fake)
    df = ac.fetch("a_hist", "600519", symbol="600519")
    assert calls == [{"symbol": "600519"}] and df.loc[0, "代码"] == "000001" and df.loc[0, "收盘"] == "10.5"

    _fake_ak(monkeypatch, stock_zh_a_hist_em=lambda **kw: pd.DataFrame({"x": ["em"]}), stock_zh_a_hist=fake)
    assert ac.fetch("a_hist").loc[0, "x"] == "em" and len(calls) == 1


def test_fetch_live_default_kwargs(monkeypatch):
    calls = []
    _fake_ak(monkeypatch, stock_zh_index_spot_em=lambda **kw: calls.append(kw) or pd.DataFrame({"a": [1]}))
    ac.fetch("index_spot")
    ac.fetch("index_spot", symbol="上证系列指数")
    assert calls == [{"symbol": "沪深重要指数"}, {"symbol": "上证系列指数"}]


def test_fetch_live_retries(monkeypatch):
    sleeps, n = [], {"calls": 0}
    monkeypatch.setattr(ac.time, "sleep", sleeps.append)

    def flaky(**kw):
        n["calls"] += 1
        if n["calls"] < 3:
            raise ConnectionError("断了")
        return pd.DataFrame({"a": [1]})

    _fake_ak(monkeypatch, stock_zh_a_spot_em=flaky)
    assert ac.fetch("a_spot").loc[0, "a"] == "1" and sleeps == [1, 2] and n["calls"] == 3

    sleeps.clear()

    def broken(**kw):
        raise ConnectionError("断了")

    _fake_ak(monkeypatch, stock_zh_a_spot_em=broken)
    with pytest.raises(ac.DataError, match=r"a_spot（stock_zh_a_spot_em）请求失败：ConnectionError: 断了"):
        ac.fetch("a_spot")
    assert sleeps == [1, 2]


def test_fetch_live_rate_limit_not_retried(monkeypatch):
    sleeps, calls = [], []
    monkeypatch.setattr(ac.time, "sleep", sleeps.append)

    class RateLimitError(Exception):
        pass

    class Push2RateLimitError(RateLimitError, ConnectionError):  # 与 akshare.utils.http 中的继承关系相同
        pass

    def banned(**kw):
        calls.append(kw)
        raise Push2RateLimitError("东方财富 push2 行情服务器断开了连接")

    _fake_ak(monkeypatch, stock_zh_a_spot_em=banned)
    with pytest.raises(ac.DataError, match="限流") as ei:
        ac.fetch("a_spot")
    assert len(calls) == 1 and sleeps == []
    assert "Push2RateLimitError" in str(ei.value) and "push2 行情服务器断开了连接" in str(ei.value)


def test_fetch_live_none_result_is_empty(monkeypatch):
    sleeps, calls = [], []
    monkeypatch.setattr(ac.time, "sleep", sleeps.append)

    def no_data(**kw):
        calls.append(kw)
        data_json = {"result": None}  # 东方财富没有数据时的响应
        return data_json["result"]["pages"]  # 与 akshare 的 stock_yysj_em 相同，报 TypeError

    _fake_ak(monkeypatch, stock_yysj_em=no_data)
    df = ac.fetch("report_schedule", key="20261231", date="20261231")
    assert df.empty and len(calls) == 1 and sleeps == []

    def bad_signature(**kw):
        raise TypeError("stock_yysj_em() got an unexpected keyword argument 'date'")

    _fake_ak(monkeypatch, stock_yysj_em=bad_signature)
    with pytest.raises(ac.DataError, match="TypeError: stock_yysj_em"):
        ac.fetch("report_schedule", key="20261231", date="20261231")


def test_fetch_live_bad_return(monkeypatch):
    monkeypatch.setattr(ac.time, "sleep", lambda s: None)
    _fake_ak(monkeypatch, stock_zh_a_spot_em=lambda **kw: None)
    with pytest.raises(ac.DataError, match="a_spot"):
        ac.fetch("a_spot")
    _fake_ak(monkeypatch, stock_zh_a_spot_em=lambda **kw: pd.DataFrame())
    df = ac.fetch("a_spot")
    assert df.empty and len(df.columns) == 0


def test_fetch_live_missing_function(monkeypatch):
    _fake_ak(monkeypatch)
    with pytest.raises(ac.DataError, match="akshare") as ei:
        ac.fetch("a_hist")
    assert "stock_zh_a_hist_em" in str(ei.value) and "pip install -U akshare" in str(ei.value)


def test_fetch_live_without_akshare(monkeypatch):
    monkeypatch.setitem(sys.modules, "akshare", None)
    with pytest.raises(ImportError):
        ac.fetch("a_spot")


def test_to_num_and_to_date():
    s = ac.to_num(pd.Series(["1.5", "-", None, "3"]))
    assert s[0] == 1.5 and pd.isna(s[1]) and pd.isna(s[2]) and s[3] == 3.0
    d = ac.to_date(pd.Series(["2026-11-20", None, "bad"]))
    assert d[0] == date(2026, 11, 20) and type(d[0]) is date and pd.isna(d[1]) and pd.isna(d[2])
    assert ac.to_date(pd.Series(["20261121"]))[0] == date(2026, 11, 21)


def test_to_num_non_finite_is_missing():
    s = ac.to_num(pd.Series(["inf", "-inf", "Infinity", "-Infinity", "1e999", "2"]))
    assert s[:5].isna().all() and s[5] == 2.0


def test_find_col():
    df = pd.DataFrame(columns=["序号", "名称", "今日主力净流入-净额", "今日超大单净流入-净额"])
    assert ac.find_col(df, "主力净流入-净额") == "今日主力净流入-净额"
    assert ac.find_col(pd.DataFrame(columns=["今日涨跌幅", "涨跌幅"]), "涨跌幅") == "涨跌幅"
    with pytest.raises(ac.DataError, match="成交额"):
        ac.find_col(df, "成交额")


def test_latest_trade_date(tmp_path, monkeypatch):
    (tmp_path / "trade_calendar.csv").write_text("trade_date\n2026-11-19\n2026-11-20\n2026-11-23\n",
                                                 encoding="utf-8")
    monkeypatch.setenv(ac.FIXTURES_ENV, str(tmp_path))
    assert ac.latest_trade_date(date(2026, 11, 22)) == date(2026, 11, 20)
    assert ac.latest_trade_date(date(2026, 11, 20)) == date(2026, 11, 20)
    with pytest.raises(ac.DataError, match="2020-01-01"):
        ac.latest_trade_date(date(2020, 1, 1))


def test_fetch_replay_unreadable_file(tmp_path, monkeypatch):
    # 回放文件被其他进程独占打开（Windows 上表现为 PermissionError）：数据错误，退出码 3，报出文件路径
    (tmp_path / "a_spot.csv").write_text("代码\n600519\n", encoding="utf-8")
    monkeypatch.setenv(ac.FIXTURES_ENV, str(tmp_path))

    def locked(path, **kw):
        raise PermissionError(13, "Permission denied", str(path))

    monkeypatch.setattr(pd, "read_csv", locked)
    with pytest.raises(ac.DataError, match="回放文件无法读取") as ei:
        ac.fetch("a_spot")
    assert "a_spot.csv" in str(ei.value)


def test_with_backup():
    def fail(msg):
        def f():
            raise ac.DataError(msg)
        return f

    assert ac.with_backup(lambda: 1, fail("不该调用"), "改用备用") == (1, None)
    result, note = ac.with_backup(fail("主源限流"), lambda: 2, "已改用备用源 X")
    assert result == 2 and note == "主数据源获取失败（主源限流），已改用备用源 X"
    with pytest.raises(ac.DataError, match="主源限流；备用数据源也失败：备用断了"):
        ac.with_backup(fail("主源限流"), fail("备用断了"), "已改用备用源 X")

    def missing_dep():
        raise ImportError("akshare")

    with pytest.raises(ImportError):  # 缺少依赖不换源，照常退出码 4
        ac.with_backup(missing_dep, lambda: 2, "已改用备用源 X")


def _dc_rows(day, codes):
    return [{"TRADE_DATE": f"{day} 00:00:00", "SECURITY_CODE": c, "SECURITY_NAME_ABBR": f"股{c}", "CLOSE_PRICE": 10.5,
             "CHANGE_RATE": 1.25, "TOTAL_MARKET_CAP": 1e10, "PE_TTM": 12.5} for c in codes]


def test_fetch_live_datacenter_valuation(monkeypatch):
    calls = []

    def fake_get(params):
        calls.append(params)
        if params["pageSize"] == "1":  # 第一次请求：找最近一个已发布的交易日
            return {"pages": 9, "data": _dc_rows("2026-11-24", ["000001"])}
        page = int(params["pageNumber"])
        return {"pages": 2, "data": _dc_rows("2026-11-24", ["000001", "000002"] if page == 1 else ["920001"])}

    monkeypatch.setattr(ac, "_dc_get", fake_get)
    _fake_ak(monkeypatch)  # akshare 中没有这个函数，由本模块实现
    df = ac.fetch("a_spot_dc")
    assert list(df.columns) == ["交易日", "代码", "名称", "最新价", "涨跌幅", "总市值", "市盈率-TTM"]
    assert df["代码"].tolist() == ["000001", "000002", "920001"] and set(df["交易日"]) == {"2026-11-24"}
    assert df.loc[0, "最新价"] == "10.5" and df.loc[0, "市盈率-TTM"] == "12.5"
    assert calls[0]["filter"].startswith("(TRADE_DATE>=") and calls[0]["sortTypes"] == "-1"
    assert [c.get("pageNumber") for c in calls[1:]] == ["1", "2"]
    assert all(c["filter"] == "(TRADE_DATE='2026-11-24')" for c in calls[1:])


@pytest.mark.parametrize("page2", [None, {"pages": 2, "data": []}, {"pages": 2, "data": None}])
def test_fetch_live_datacenter_partial_pages_fail(monkeypatch, page2):
    # 声明了 2 页、第 2 页却没有数据：不能把第 1 页的部分股票当成全市场返回
    def fake_get(params):
        if params["pageSize"] == "1":
            return {"pages": 9, "data": _dc_rows("2026-11-20", ["000001"])}
        return {"pages": 2, "data": _dc_rows("2026-11-20", ["000001"])} if params["pageNumber"] == "1" else page2

    monkeypatch.setattr(ac, "_dc_get", fake_get)
    monkeypatch.setattr(ac.time, "sleep", lambda s: None)
    _fake_ak(monkeypatch)
    with pytest.raises(ac.DataError, match=r"a_spot_dc.*分页不完整.*共 2 页.*第 2 页没有返回数据"):
        ac.fetch("a_spot_dc")


@pytest.mark.parametrize("page2, err", [
    ({"pages": 2, "data": [{}]}, r"第 2 页有无效记录"),  # 空记录：没有代码
    ({"pages": 2, "data": _dc_rows("2026-11-19", ["000002"])}, r"第 2 页有无效记录"),  # 交易日对不上
    ({"pages": 2, "data": _dc_rows("2026-11-20", ["000001"])}, r"第 2 页重复返回了股票 000001"),  # 重复第 1 页
    ({"pages": 2, "count": 3, "data": _dc_rows("2026-11-20", ["000002"])}, r"分页信息前后不一致"),  # 总条数中途才出现
])
def test_fetch_live_datacenter_invalid_pages_fail(monkeypatch, page2, err):
    # 每页都有数据，但有效且不重复的股票不足：同样不能当成全市场
    def fake_get(params):
        if params["pageSize"] == "1":
            return {"pages": 9, "data": _dc_rows("2026-11-20", ["000001"])}
        return {"pages": 2, "data": _dc_rows("2026-11-20", ["000001"])} if params["pageNumber"] == "1" else page2

    monkeypatch.setattr(ac, "_dc_get", fake_get)
    monkeypatch.setattr(ac.time, "sleep", lambda s: None)
    _fake_ak(monkeypatch)
    with pytest.raises(ac.DataError, match=r"a_spot_dc.*东方财富数据中心.*" + err):
        ac.fetch("a_spot_dc")


def test_spot_snapshot_rejects_duplicate_backup_page(monkeypatch):
    # finding 原场景：主源失败，备用源第 2 页重复第 1 页时 spot_snapshot 要报错，不能拿 2 行重复数据当全市场
    def fake_get(params):
        if params["pageSize"] == "1":
            return {"pages": 9, "data": _dc_rows("2026-11-20", ["000001"])}
        return {"pages": 2, "data": _dc_rows("2026-11-20", ["000001"])}

    def fake_spot():
        raise RuntimeError("Push2RateLimitError")

    monkeypatch.setattr(ac, "_dc_get", fake_get)
    monkeypatch.setattr(ac.time, "sleep", lambda s: None)
    _fake_ak(monkeypatch, stock_zh_a_spot_em=fake_spot)
    with pytest.raises(ac.DataError, match=r"a_spot（stock_zh_a_spot_em）.*备用数据源也失败.*重复返回了股票 000001"):
        ac.spot_snapshot()


@pytest.mark.parametrize("meta, err", [
    # finding 原场景：第 1 页说 3 页 3 条，第 2 页缩成 2 页 2 条，不能不取第 3 页就返回
    ([(3, 3), (2, 2), (3, 3)], r"分页信息前后不一致：第 1 页为共 3 页 3 条，第 2 页变成共 2 页 2 条"),
    ([(2, 3), (2, 3)], r"分页不完整：共 3 条记录，只拿到 2 条"),
    ([(0, None)], r"分页信息无效：第 1 页有数据，却返回共 0 页"),  # 不能只凭第 1 页就当成全市场
    ([("2", None)], r"分页信息无效：第 1 页有数据，却返回共 '2' 页"),
])
def test_spot_snapshot_rejects_inconsistent_backup_pagination(monkeypatch, meta, err):
    def fake_get(params):
        if params["pageSize"] == "1":
            return {"pages": 9, "data": _dc_rows("2026-11-20", ["000001"])}
        page = int(params["pageNumber"])
        pages, count = meta[page - 1]
        return {"pages": pages, "count": count, "data": _dc_rows("2026-11-20", [f"00000{page}"])}

    def fake_spot():
        raise RuntimeError("Push2RateLimitError")

    monkeypatch.setattr(ac, "_dc_get", fake_get)
    monkeypatch.setattr(ac.time, "sleep", lambda s: None)
    _fake_ak(monkeypatch, stock_zh_a_spot_em=fake_spot)
    with pytest.raises(ac.DataError, match=r"a_spot（stock_zh_a_spot_em）.*备用数据源也失败.*" + err):
        ac.spot_snapshot()


def test_fetch_live_datacenter_no_data_is_empty(monkeypatch):
    monkeypatch.setattr(ac, "_dc_get", lambda params: None)  # 东方财富没有数据时 result 为 null
    _fake_ak(monkeypatch)
    assert ac.fetch("a_spot_dc").empty


THS_NOW_COLS = ["序号", "行业", "行业指数", "涨跌幅", "流入资金(亿)", "流出资金(亿)", "净额(亿)", "公司家数", "领涨股",
                "涨跌幅", "当前价(元)"]


def _ths_page(rows, page, pages, cols=THS_NOW_COLS):
    """同花顺资金流 ajax 页面的最小样本：一张 m-table 表格加「当前页/总页数」。"""
    table = pd.DataFrame(rows, columns=cols).to_html(index=False, classes="m-table")
    return f'{table}<span class="page_info">{page}/{pages}</span>'


def test_ths_token_uses_current_server_time(monkeypatch, tmp_path):
    # finding 根因：akshare 自带的 ths.js 把 TOKEN_SERVER_TIME 写死在 2019 年，同花顺开启校验时返回 401 验证页
    js = tmp_path / "ths.js"
    js.write_text("var TOKEN_SERVER_TIME = 1572845499.629;\nfunction v () { return 'tok' }\n", encoding="utf-8")
    evaluated = []

    class FakeRacer:
        def eval(self, src):
            evaluated.append(src)

        def call(self, fn):
            return f"{fn}-token"

    monkeypatch.setitem(sys.modules, "py_mini_racer", types.SimpleNamespace(MiniRacer=FakeRacer))
    monkeypatch.setitem(sys.modules, "akshare.datasets", types.SimpleNamespace(get_ths_js=lambda name: js))
    monkeypatch.setattr(ac.time, "time", lambda: 1796609105.792)
    assert ac._ths_token() == "v-token"
    assert evaluated[0].startswith("var TOKEN_SERVER_TIME = 1796609105.792;") and "1572845499" not in evaluated[0]


def test_fetch_live_ths_fund_flow(monkeypatch):
    urls = []

    def fake_get(url, referer):
        urls.append((url, referer))
        page = 1 if "/page/1/" in url else 2
        return _ths_page([[page, f"行业{page}", 100, "1.5%" if page == 1 else "-2%", 3, 2, 1, 10, "龙头", "9%", 8]],
                         page, 2)

    monkeypatch.setattr(ac, "_ths_get", fake_get)
    _fake_ak(monkeypatch)  # akshare 中没有这个函数，由本模块实现
    df = ac.fetch("ths_industry_flow", key="today", symbol="即时")
    assert list(df.columns) == ["序号", "行业", "行业指数", "行业-涨跌幅", "流入资金", "流出资金", "净额", "公司家数",
                                "领涨股", "领涨股-涨跌幅", "当前价"]  # 与 akshare 的 stock_fund_flow_industry 一致
    assert df["行业"].tolist() == ["行业1", "行业2"] and df["行业-涨跌幅"].tolist() == ["1.5%", "-2%"]
    assert urls == [(f"http://data.10jqka.com.cn/funds/hyzjl/field/tradezdf/order/desc/page/{p}/ajax/1/free/1/",
                     "http://data.10jqka.com.cn/funds/hyzjl/") for p in (1, 2)]


def test_fetch_live_ths_rejected_is_data_error(monkeypatch):
    # finding 原场景：同花顺返回 401 和反爬验证页（没有表格和页数），akshare 报 AttributeError；现在给出中文说明
    calls = []

    def fake_requests_get(url, headers, timeout):
        calls.append(headers["hexin-v"])
        return types.SimpleNamespace(status_code=401, text='<html><body><script src="chameleon.js"></script>')

    monkeypatch.setitem(sys.modules, "requests", types.SimpleNamespace(get=fake_requests_get))
    monkeypatch.setattr(ac, "_ths_token", lambda: "tok")
    monkeypatch.setattr(ac.time, "sleep", lambda s: None)
    _fake_ak(monkeypatch)
    with pytest.raises(ac.DataError, match=r"ths_concept_flow.*同花顺没有返回数据页（HTTP 401.*gnzjl/board/5/"):
        ac.fetch("ths_concept_flow", key="5d", symbol="5日排行")
    assert calls == ["tok"] * 3  # 每次请求都生成新令牌，失败按 fetch 的规则重试 3 次


def _ths_pages(monkeypatch, pages):
    """第 k 页返回 pages[k-1] 里的序号；空列表表示该页是没有行、也没有页数的空表（同花顺实际出现过）。"""
    def fake_get(url, referer):
        k = int(url.split("/page/")[1].split("/")[0])
        rows = [[s, f"行业{s}", 100, "1%", 3, 2, 1, 10, "龙头", "9%", 8] for s in pages[k - 1]]
        return _ths_page(rows, k, len(pages)) if rows else _ths_page(rows, k, len(pages)).split("<span")[0]

    monkeypatch.setattr(ac, "_ths_get", fake_get)
    monkeypatch.setattr(ac.time, "sleep", lambda s: None)
    _fake_ak(monkeypatch)


@pytest.mark.parametrize("pages", [[[1, 2], [1, 2]], [[1, 2], [4, 3]], [[1, 2], []]])
def test_fetch_live_ths_unreliable_pages_fail(monkeypatch, pages):
    # 第 2 页重复、乱序或末页为空：分页不可靠，不能把重复或缺漏的板块交给轮动象限
    _ths_pages(monkeypatch, pages)
    with pytest.raises(ac.DataError, match=r"同花顺分页不可靠：共 2 页"):
        ac.fetch("ths_industry_flow", key="today", symbol="即时")


@pytest.mark.parametrize(("info", "shown"), [("2/3", "第 2/3 页"), ("", "没有页码"), ("1/2", "第 1/2 页")])
def test_fetch_live_ths_page_total_changed_fails(monkeypatch, info, shown):
    # release finding：第 1 页显示 1/2、第 2 页显示 2/3（取数途中板块增加），旧代码只按第 1 页取 2 页，悄悄漏掉第 3 页
    seen = []

    def fake_get(url, referer):
        k = int(url.split("/page/")[1].split("/")[0])
        seen.append(k)
        page = _ths_page([[k, f"行业{k}", 100, "1%", 3, 2, 1, 10, "龙头", "9%", 8]], 1, 2)
        return page if k == 1 else page.replace(' class="page_info">1/2', f' class="page_info">{info}')

    monkeypatch.setattr(ac, "_ths_get", fake_get)
    monkeypatch.setattr(ac.time, "sleep", lambda s: None)
    _fake_ak(monkeypatch)
    with pytest.raises(ac.DataError, match=f"同花顺分页不可靠：第 1 页显示共 2 页，第 2 页显示{shown}"):
        ac.fetch("ths_industry_flow", key="today", symbol="即时")
    assert seen == [1, 2] * 3  # 整份数据按 fetch 的规则重取 3 次


def test_fetch_live_ths_first_page_total_below_page_fails(monkeypatch):
    # release finding：第 1 页有数据却显示 1/0，旧代码照常出排行；总页数小于当前页码说明分页信息无效
    seen = []

    def fake_get(url, referer):
        seen.append(int(url.split("/page/")[1].split("/")[0]))
        return _ths_page([[1, "行业1", 100, "1%", 3, 2, 1, 10, "龙头", "9%", 8]], 1, 0)

    monkeypatch.setattr(ac, "_ths_get", fake_get)
    monkeypatch.setattr(ac.time, "sleep", lambda s: None)
    _fake_ak(monkeypatch)
    with pytest.raises(ac.DataError, match="同花顺分页不可靠：第 1 页显示共 0 页，第 1 页显示第 1/0 页"):
        ac.fetch("ths_industry_flow", key="today", symbol="即时")
    assert seen == [1] * 3


def test_fetch_live_ths_cached_empty_page_bypassed(monkeypatch):
    # release finding：同花顺页面经 CDN 缓存（Cache-Control: max-age=60），源站暂时返回的空表被缓存后，
    # 30 秒内按原 URL 重取拿到的都是这张空表，板块轮动退出 3。重取必须绕过缓存
    rows = [[1, "行业1", 100, "1%", 3, 2, 1, 10, "龙头", "9%", 8]]
    origin = iter([_ths_page([], 1, 1).split("<span")[0]] + [_ths_page(rows, 1, 1)] * 9)
    cache, clock = {}, [1796600000.0]

    def fake_requests_get(url, headers, timeout):
        cache.setdefault(url, next(origin))  # 按完整 URL（含查询串）缓存
        return types.SimpleNamespace(status_code=200, text=cache[url])

    monkeypatch.setitem(sys.modules, "requests", types.SimpleNamespace(get=fake_requests_get))
    monkeypatch.setattr(ac, "_ths_token", lambda: "tok")
    monkeypatch.setattr(ac.time, "time", lambda: clock[0])
    monkeypatch.setattr(ac.time, "sleep", lambda s: clock.__setitem__(0, clock[0] + s))
    _fake_ak(monkeypatch)
    assert ac.fetch("ths_industry_flow", key="today", symbol="即时")["行业"].tolist() == ["行业1"]
    assert len(cache) == 2  # 第 1 次是空表，等 5 秒后换了新的 URL 取到数据


def test_fetch_live_ths_transient_empty_page_refetched(monkeypatch):
    # finding 的另一种成因：第 1 页暂时是空表（没有页数），akshare 读 page_info 报 AttributeError；现在稍等重取
    rows = [[1, "行业1", 100, "1%", 3, 2, 1, 10, "龙头", "9%", 8]]
    replies = [_ths_page([], 1, 1).split("<span")[0], _ths_page([], 1, 1).split("<span")[0], _ths_page(rows, 1, 1)]
    waits = []
    monkeypatch.setattr(ac, "_ths_get", lambda url, referer: replies.pop(0))
    monkeypatch.setattr(ac.time, "sleep", waits.append)
    _fake_ak(monkeypatch)
    assert ac.fetch("ths_industry_flow", key="10d", symbol="10日排行")["行业"].tolist() == ["行业1"]
    assert waits == [5, 10] and not replies


def test_fetch_live_ths_empty_middle_page_leaves_gap(monkeypatch):
    # 实测概念「即时」第 6 页是空表：其余页照常返回，缺的名次留在序号空档里，由技能脚本写进提示
    _ths_pages(monkeypatch, [[1, 2], [], [5]])
    df = ac.fetch("ths_concept_flow", key="today", symbol="即时")
    assert df["序号"].tolist() == ["1", "2", "5"]
