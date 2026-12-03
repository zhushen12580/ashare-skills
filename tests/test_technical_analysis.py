import json
import re
import sys
import types

import pandas as pd
import pytest
from conftest import DEMO, csv_rows, load_script, read_only_json

import ashare_common as ac

ta = load_script("ashare-technical-analysis", "technical_analysis")
PREFIX = "ashare-technical-analysis_"


def _run(code: str, day: str, out) -> int:
    return ta.main(["--code", code, "--date", day, "--output-dir", str(out)])


def _closes(name: str, day: str) -> list[float]:
    return [float(r["收盘"]) for r in csv_rows(DEMO / name) if r["日期"] <= day]


def test_bollinger_known_values():
    close = pd.Series(range(1, 21), dtype=float, index=range(100, 120))
    upper, mid, lower = ta.bollinger(close)
    assert list(mid.index) == list(close.index)
    assert mid.iloc[-1] == 10.5
    assert upper.iloc[-1] == pytest.approx(10.5 + 2 * 5.766281, abs=1e-4)
    assert lower.iloc[-1] == pytest.approx(10.5 - 2 * 5.766281, abs=1e-4)
    assert mid.iloc[:19].isna().all()


def test_rsi_all_up_is_100():
    assert ta.rsi_wilder(pd.Series(range(1, 31), dtype=float)).iloc[-1] == 100
    assert ta.rsi_wilder(pd.Series(range(30, 0, -1), dtype=float)).iloc[-1] == 0
    assert pd.isna(ta.rsi_wilder(pd.Series([5.0] * 20)).iloc[-1])


def test_wilder_seeds_with_first_full_average():
    # 第一个值取前 14 个有效值的简单平均（不是拿第一个观测值当初值），之后 avg = (13 × avg + x) / 14；缺失值沿用上一个平均
    s = pd.Series([float("nan"), *range(1, 16), float("nan")], index=range(10, 27))
    w = ta.wilder(s)
    assert list(w.index) == list(s.index) and w.iloc[:14].isna().all()
    assert w.iloc[14] == 7.5 and w.iloc[15] == pytest.approx((13 * 7.5 + 15) / 14) and w.iloc[16] == w.iloc[15]
    assert ta.rsi_wilder(pd.Series(range(1, 15), dtype=float)).isna().all()  # 14 个收盘价只有 13 个涨跌，不足 14 个


def test_rsi_atr_seed_cli(replay_copy, tmp_path, capsys):
    # 15 个交易日：前 14 个涨跌是一涨一跌、幅度相同，Wilder RSI 为 50；ATR 首值 = 前 14 个 TR 的平均 17/14，再递推一次
    bars = [(100, 101, 99), (101, 102, 99)] + [(100, 101, 100)] * 13
    rows = [f"2026-11-{i:02d},{c},{h},{lo},100,0" for i, (c, h, lo) in enumerate(bars, 1)]
    replay_copy(files={"a_hist__600519.csv": "日期,收盘,最高,最低,成交量,涨跌幅\n" + "\n".join(rows) + "\n"})
    assert _run("600519", "20261115", tmp_path) == 0
    d = read_only_json(tmp_path, PREFIX)["data"]
    assert (d["rsi14"], d["rsi_state"]) == (50.0, "中性")
    assert d["atr14"] == round((13 * 17 / 14 + 1) / 14, 2) == 1.2 and d["stop_ref"] == 97.6


def test_rsi_atr_too_short_is_null(replay_copy, tmp_path, capsys):
    rows = [f"2026-11-{i:02d},{100 + i},{101 + i},{99 + i},100,1" for i in range(1, 14)]
    replay_copy(files={"a_hist__600519.csv": "日期,收盘,最高,最低,成交量,涨跌幅\n" + "\n".join(rows) + "\n"})
    assert _run("600519", "20261120", tmp_path) == 0
    doc = read_only_json(tmp_path, PREFIX)
    d = doc["data"]
    assert d["rsi14"] is None and d["rsi_state"] is None and d["atr14"] is None and d["stop_ref"] is None
    assert any("RSI14" in w and "ATR14" in w for w in doc["warnings"])


def test_atr_constant_range():
    n = 30
    close, high, low = (pd.Series([v] * n) for v in (10.0, 11.0, 9.0))
    assert ta.atr_wilder(high, low, close).iloc[-1] == pytest.approx(2.0)


def test_macd_basic():
    dif, dea, hist = ta.macd(pd.Series([10.0] * 40, index=range(5, 45)))
    assert list(dif.index) == list(range(5, 45))
    assert dif.iloc[-1] == dea.iloc[-1] == hist.iloc[-1] == 0
    dif, dea, hist = ta.macd(pd.Series(range(1, 61), dtype=float))
    assert dif.iloc[-1] > 0 and hist.iloc[-1] == pytest.approx(2 * (dif.iloc[-1] - dea.iloc[-1]))


def test_find_cross():
    assert ta.find_cross([-1, -0.5, 0.2]) == ("金叉", 0)
    assert ta.find_cross([-1, 0.5, 0.6, 0.7]) == ("金叉", 2)
    assert ta.find_cross([-1, 0.5, 0.6, 0.7, 0.8]) == (None, None)
    assert ta.find_cross([1, -0.2]) == ("死叉", 0)
    assert ta.find_cross([1, -0.2, 0.3]) == ("金叉", 0)  # 取最近的一次
    assert ta.find_cross([0.5]) == (None, None) and ta.find_cross([]) == (None, None)


def test_ma_alignment():
    assert ta.ma_alignment(10, {"ma5": 9, "ma10": 8, "ma20": 7, "ma60": 6}) == "多头排列"
    assert ta.ma_alignment(6, {"ma5": 7, "ma10": 8, "ma20": 9, "ma60": 10}) == "空头排列"
    assert ta.ma_alignment(8, {"ma5": 9, "ma10": 7, "ma20": 10, "ma60": 6}) == "交织"
    assert ta.ma_alignment(10, {"ma5": 9, "ma10": 9, "ma20": 7, "ma60": 6}) == "交织"  # 相等不算排列
    assert ta.ma_alignment(10, {"ma5": 9, "ma10": 8, "ma20": 7, "ma60": None}) is None


def test_replay_600519(demo, tmp_path, capsys):
    assert _run("600519", "20261120", tmp_path) == 0
    md = capsys.readouterr().out
    for h in ["## 均线", "## MACD", "## RSI", "## 布林带", "## 关键价位", "ATR 止损参考"]:
        assert h in md
    assert re.findall(r"^## (.+)$", md, re.M) == ["概览", "均线", "MACD", "RSI", "布林带", "关键价位", "免责声明"]
    assert md.splitlines()[0] == "# 600519 技术面分析（A 股）（2026-11-20）"
    assert "回放模式" in md.split("\n## ")[0] and "市场：A 股｜币种：人民币元" in md
    doc = json.loads((tmp_path / "ashare-technical-analysis_600519_20261120.json").read_text(encoding="utf-8"))
    d = doc["data"]
    closes = _closes("a_hist__600519.csv", "2026-11-20")
    assert d["ma"]["ma5"] == round(sum(closes[-5:]) / 5, 2)
    assert d["ma"]["ma60"] == round(sum(closes[-60:]) / 60, 2)
    assert d["ma_alignment"] in {"多头排列", "空头排列", "交织"}
    assert (d["code"], d["market"], d["currency"]) == ("600519", "A", "CNY")
    assert d["last"]["date"] == "2026-11-20" and d["last"]["close"] == closes[-1]
    assert abs(d["stop_ref"] - (d["last"]["close"] - 2 * d["atr14"])) <= 0.02  # atr14 已四舍五入，允许 1–2 分误差
    assert f"收盘价 − 2 × ATR14 = {d['stop_ref']:.2f}" in md
    m = d["macd"]
    assert None not in (m["dif"], m["dea"], m["hist"]) and abs(m["hist"] - 2 * (m["dif"] - m["dea"])) <= 0.002
    assert (m["cross"] is None) == (m["cross_days_ago"] is None) and m["cross"] in {None, "金叉", "死叉"}
    assert 0 <= d["rsi14"] <= 100 and d["rsi_state"] in {"超买", "超卖", "中性"}
    assert d["boll"]["lower"] < d["boll"]["mid"] < d["boll"]["upper"]
    rows = [r for r in csv_rows(DEMO / "a_hist__600519.csv") if r["日期"] <= "2026-11-20"][-250:]
    assert d["high_52w"] == max(float(r["最高"]) for r in rows)
    assert d["low_52w"] == min(float(r["最低"]) for r in rows)
    assert d["pct_from_high"] == pytest.approx((d["last"]["close"] / d["high_52w"] - 1) * 100, abs=0.006)
    assert d["pct_from_high"] <= 0
    vols = [float(r["成交量"]) for r in rows]
    assert d["volume_ratio"] == round(vols[-1] / (sum(vols[-6:-1]) / 5), 2)
    assert doc["as_of"] == "2026-11-20"


def test_hk_00700(demo, tmp_path, capsys):
    assert _run("00700", "20261120", tmp_path) == 0
    md = capsys.readouterr().out
    assert "港股" in md and "港元" in md and md.splitlines()[0].startswith("# 00700 技术面分析（港股）")
    d = read_only_json(tmp_path, PREFIX + "00700_")["data"]
    assert (d["market"], d["currency"]) == ("HK", "HKD")
    closes = _closes("hk_hist__00700.csv", "2026-11-20")
    assert d["last"]["close"] == closes[-1] and d["ma"]["ma5"] == round(sum(closes[-5:]) / 5, 3)


def test_code_variants(demo, tmp_path, capsys):
    assert _run("0700.HK", "20261120", tmp_path) == 0
    assert read_only_json(tmp_path, PREFIX)["data"]["code"] == "00700"
    assert (tmp_path / "ashare-technical-analysis_00700_20261120.json").exists()


def test_bad_code(demo, tmp_path, capsys):
    assert _run("abc", "20261120", tmp_path) == 2
    err = capsys.readouterr().err
    assert "无法识别的代码" in err and "Traceback" not in err
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("day", ["00010101", "19891231", "99991231"])
def test_date_out_of_range(demo, tmp_path, capsys, day):
    assert _run("600519", day, tmp_path) == 2
    err = capsys.readouterr().err
    assert "超出支持的日期范围" in err and "Traceback" not in err
    assert not list(tmp_path.iterdir())


def test_weekend_date_uses_last_bar(demo, tmp_path, capsys):
    assert _run("600519", "20261122", tmp_path) == 0
    doc = read_only_json(tmp_path, PREFIX)
    assert doc["as_of"] == "2026-11-20" and doc["data"]["last"]["date"] == "2026-11-20"
    assert (tmp_path / "ashare-technical-analysis_600519_20261120.json").exists()


def test_date_filter(demo, tmp_path, capsys):
    assert _run("600519", "20261113", tmp_path) == 0
    doc = read_only_json(tmp_path, PREFIX)
    closes = _closes("a_hist__600519.csv", "2026-11-13")
    assert doc["data"]["ma"]["ma5"] == round(sum(closes[-5:]) / 5, 2) and doc["as_of"] == "2026-11-13"


def test_date_before_data(demo, tmp_path, capsys):
    assert _run("600519", "20200101", tmp_path) == 3
    err = capsys.readouterr().err
    assert "没有 600519 的行情数据" in err and "Traceback" not in err
    assert not list(tmp_path.iterdir())


def test_header_only_exit_3(replay_copy, tmp_path, capsys):
    header = (DEMO / "a_hist__600519.csv").read_text(encoding="utf-8").splitlines()[0]
    replay_copy(files={"a_hist__600519.csv": header + "\n"})
    assert _run("600519", "20261120", tmp_path / "out") == 3
    err = capsys.readouterr().err
    assert "没有 600519 的行情数据" in err and "Traceback" not in err


def test_missing_replay_file_exit_3(demo, tmp_path, capsys):
    assert _run("000001", "20261120", tmp_path) == 3
    assert "a_hist__000001.csv" in capsys.readouterr().err


def test_short_history(replay_copy, tmp_path, capsys):
    lines = (DEMO / "a_hist__600519.csv").read_text(encoding="utf-8").splitlines()
    replay_copy(files={"a_hist__600519.csv": "\n".join([lines[0], *lines[-40:]]) + "\n"})
    assert _run("600519", "20261120", tmp_path / "out") == 0
    doc = read_only_json(tmp_path / "out", PREFIX)
    d = doc["data"]
    assert d["ma"]["ma60"] is None and d["ma_alignment"] is None
    assert all(v is None for v in d["macd"].values())
    assert d["ma"]["ma20"] is not None and d["boll"]["mid"] is not None and d["atr14"] is not None
    assert any("不足 60 行" in w for w in doc["warnings"])


def test_fixture_ohlc_consistent():
    for name, nd in (("a_hist__600519.csv", 2), ("hk_hist__00700.csv", 3)):
        rows = csv_rows(DEMO / name)
        assert 250 < len(rows) < 500 and rows[-1]["日期"] == "2026-11-20"
        assert [r["日期"] for r in rows] == sorted(r["日期"] for r in rows)
        for r in rows:
            o, c, h, lo = (float(r[k]) for k in ("开盘", "收盘", "最高", "最低"))
            assert h >= max(o, c) and lo <= min(o, c) and len(r["收盘"].split(".")[1]) == nd


def test_alignment_uses_full_precision(replay_copy, tmp_path):
    days = pd.bdate_range(end="2026-11-20", periods=60).strftime("%Y-%m-%d")
    closes = ["10.00"] * 50 + ["10.01"] * 6 + ["10.02"] * 4  # 收盘 > MA5 > MA10 > MA20 > MA60，取整后 MA5 = 收盘
    rows = [f"{d},{c},{c},{c},100,0" for d, c in zip(days, closes)]
    replay_copy(files={"a_hist__600519.csv": "日期,收盘,最高,最低,成交量,涨跌幅\n" + "\n".join(rows) + "\n"})
    assert _run("600519", "20261120", tmp_path) == 0
    d = read_only_json(tmp_path, "ashare-technical-analysis_")["data"]
    assert d["ma"] == {"ma5": 10.02, "ma10": 10.01, "ma20": 10.01, "ma60": 10.0}  # 显示值照常取整
    assert d["ma_alignment"] == "多头排列"


@pytest.mark.parametrize("volume", ["inf", "-inf"])
def test_non_finite_volume_is_missing(replay_copy, tmp_path, capsys, volume):
    replay_copy(files={"a_hist__600519.csv": f"日期,收盘,最高,最低,成交量,涨跌幅\n2026-11-20,10,11,9,{volume},1\n"})
    assert _run("600519", "20261120", tmp_path) == 0
    md = capsys.readouterr().out
    d = read_only_json(tmp_path, PREFIX)["data"]
    assert d["last"]["volume"] is None and d["volume_ratio"] is None
    assert "| 2026-11-20 | 10.00 | 1.00% | - | - |" in md and "inf" not in md


def test_backup_source_tencent(replay_copy, tmp_path, capsys):
    # 东方财富日线拿不到时改用腾讯日线：成交量由股换算为手，涨跌幅按相邻收盘价计算，其余指标与主源一致
    rows = csv_rows(DEMO / "a_hist__600519.csv")
    tx = "date,open,close,high,low,volume,turnover,amount\n" + "".join(
        f"{r['日期']},{r['开盘']},{r['收盘']},{r['最高']},{r['最低']},{int(r['成交量']) * 100},0.1,{r['成交额']}\n"
        for r in rows)
    fx = replay_copy(files={"a_hist_tx__600519.csv": tx})
    assert _run("600519", "20261120", tmp_path / "em") == 0
    (fx / "a_hist__600519.csv").unlink()
    capsys.readouterr()
    assert _run("600519", "20261120", tmp_path / "tx") == 0
    md = capsys.readouterr().out
    em, doc = read_only_json(tmp_path / "em", PREFIX)["data"], read_only_json(tmp_path / "tx", PREFIX)
    tx_data = doc["data"]
    assert {k: v for k, v in tx_data.items() if k != "last"} == {k: v for k, v in em.items() if k != "last"}
    closes = _closes("a_hist__600519.csv", "2026-11-20")
    assert tx_data["last"] == {**em["last"], "change_pct": round((closes[-1] / closes[-2] - 1) * 100, 2)}
    assert any(w.startswith("主数据源获取失败") and ta.TX_NOTE in w for w in doc["warnings"]) and ta.TX_NOTE in md


@pytest.mark.parametrize(("code", "symbol"), [("600519", "sh600519"), ("688981", "sh688981"), ("000001", "sz000001"),
                                              ("300750", "sz300750"), ("920001", "bj920001"), ("430047", "bj430047")])
def test_live_tencent_symbol(monkeypatch, tmp_path, code, symbol):
    calls = []

    def down(**kw):
        raise ConnectionError("push2his 断开")

    def tx(**kw):
        calls.append(kw)
        return pd.DataFrame({"date": ["2026-11-19", "2026-11-20"], "close": [10, 11], "high": [11, 12],
                             "low": [9, 10], "volume": [100000, 200000]})

    monkeypatch.setitem(sys.modules, "akshare", types.SimpleNamespace(stock_zh_a_hist_em=down, stock_zh_a_hist_tx=tx))
    monkeypatch.setattr(ac.time, "sleep", lambda s: None)
    assert _run(code, "20261120", tmp_path) == 0
    assert calls[0]["symbol"] == symbol and calls[0]["adjust"] == "qfq" and calls[0]["end_date"] == "20261120"
    last = read_only_json(tmp_path, PREFIX)["data"]["last"]
    assert last == {"date": "2026-11-20", "close": 11.0, "change_pct": 10.0, "volume": 2000}


def test_missing_code_chinese_diagnostic(tmp_path, capsys):
    assert ta.main(["--output-dir", str(tmp_path)]) == 2
    err = capsys.readouterr().err
    assert "缺少必填参数：--code" in err and "error:" not in err and "Traceback" not in err
