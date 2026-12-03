"""个股技术面（A 股与港股）：均线、MACD、RSI、布林带、ATR 与 52 周高低点，基于日线前复权数据。"""

import math
import sys
from datetime import timedelta

import ashare_common as ac

SKILL = "ashare-technical-analysis"
LOOKBACK_DAYS = 400  # 从截止日往前取的自然日数
MIN_ROWS = 60
MA_WINDOWS = (5, 10, 20, 60)
WEEKS_52 = 250  # 52 周高低点取最近 250 个交易日
MARKETS = {
    "A": {"name": "a_hist", "label": "A 股", "currency": "CNY", "currency_cn": "人民币元", "unit": "元", "nd": 2,
          "vol_unit": "手"},
    "HK": {"name": "hk_hist", "label": "港股", "currency": "HKD", "currency_cn": "港元", "unit": "港元", "nd": 3,
           "vol_unit": "股"},
}
COLUMNS = {"close": "收盘", "high": "最高", "low": "最低", "volume": "成交量", "change_pct": "涨跌幅"}
MACD_KEYS = ("dif", "dea", "hist", "cross", "cross_days_ago")
TX_NOTE = "已改用腾讯证券的日线（前复权）：涨跌幅按相邻两个交易日的收盘价计算，成交量由股换算为手"


def macd(close):
    dif = close.ewm(span=12, adjust=False).mean() - close.ewm(span=26, adjust=False).mean()
    dea = dif.ewm(span=9, adjust=False).mean()
    return dif, dea, 2 * (dif - dea)


def wilder(s, n: int = 14):
    """Wilder 平滑：首值取前 n 个有效值的简单平均，之后 avg = (avg × (n − 1) + x) / n；
    不足 n 个有效值时为 NaN，首值之后的缺失值沿用上一个平均。"""
    import pandas as pd

    out, seed, avg = [], [], None
    for x in s.tolist():
        if x == x:
            if avg is not None:
                avg = (avg * (n - 1) + x) / n
            elif len(seed := seed + [x]) == n:
                avg = sum(seed) / n
        out.append(math.nan if avg is None else avg)
    return pd.Series(out, index=s.index, dtype=float)


def rsi_wilder(close, n: int = 14):
    """平均跌幅为 0 时 rs 为 inf，RSI 为 100；涨跌都为 0 时 0/0 为 NaN。"""
    delta = close.diff()
    gain, loss = wilder(delta.clip(lower=0), n), wilder((-delta).clip(lower=0), n)
    return 100 - 100 / (1 + gain / loss)


def atr_wilder(high, low, close, n: int = 14):
    import pandas as pd

    prev = close.shift()
    tr = pd.concat([high - low, (high - prev).abs(), (low - prev).abs()], axis=1).max(axis=1, skipna=True)
    return wilder(tr, n)  # 第一根 K 线没有前收盘，TR = 最高 − 最低


def bollinger(close, n: int = 20, k: float = 2):
    mid = close.rolling(n).mean()
    sd = close.rolling(n).std(ddof=0)
    return mid + k * sd, mid, mid - k * sd


def find_cross(diff: list[float]) -> tuple[str | None, int | None]:
    """diff 为 DIF − DEA；只看最后 3 个位置，取最近的一次交叉，返回 (类型, 距今交易日数)。"""
    n = len(diff)
    for i in range(n - 1, max(n - 4, 0), -1):
        if diff[i - 1] <= 0 < diff[i]:
            return "金叉", n - 1 - i
        if diff[i - 1] >= 0 > diff[i]:
            return "死叉", n - 1 - i
    return None, None


def ma_alignment(close: float, ma: dict) -> str | None:
    vals = [close, *(ma[f"ma{w}"] for w in MA_WINDOWS)]
    if None in vals:
        return None
    pairs = list(zip(vals, vals[1:]))
    if all(a > b for a, b in pairs):
        return "多头排列"
    return "空头排列" if all(a < b for a, b in pairs) else "交织"


def _r(x, nd: int) -> float | None:
    return None if x is None or x != x else round(float(x), nd)


def _load(code: str, name: str, day):
    """[day − 400 天, day] 内的日线，按日期升序，索引从 0 开始。"""
    import pandas as pd

    start = day - timedelta(days=LOOKBACK_DAYS)
    df = ac.fetch(name, key=code, symbol=code, period="daily", start_date=f"{start:%Y%m%d}",
                  end_date=f"{day:%Y%m%d}", adjust="qfq")
    bars = pd.DataFrame({"date": ac.to_date(df[ac.find_col(df, "日期")]),
                         **{k: ac.to_num(df[ac.find_col(df, c)]) for k, c in COLUMNS.items()}})
    return _window(bars, code, start, day)


def _load_tx(code: str, day):
    """A 股备用源：腾讯日线没有涨跌幅列，按相邻两根 K 线的收盘价计算；成交量单位是股，换算成手。"""
    import pandas as pd

    start = day - timedelta(days=LOOKBACK_DAYS)
    prefix = "bj" if code.startswith(("4", "8", "92")) else "sh" if code.startswith(("5", "6", "9")) else "sz"
    df = ac.fetch("a_hist_tx", key=code, symbol=prefix + code, start_date=f"{start:%Y%m%d}",
                  end_date=f"{day:%Y%m%d}", adjust="qfq")
    bars = pd.DataFrame({"date": ac.to_date(df[ac.find_col(df, "date")]),
                         **{k: ac.to_num(df[ac.find_col(df, k)]) for k in ("close", "high", "low")},
                         "volume": ac.to_num(df[ac.find_col(df, "volume")]) / 100})
    bars = _window(bars, code, start, day)
    return bars.assign(change_pct=bars["close"] / bars["close"].shift() * 100 - 100)


def _window(bars, code: str, start, day):
    import pandas as pd

    keep = pd.Series([d == d and start <= d <= day for d in bars["date"]], index=bars.index, dtype=bool)  # NaT != NaT
    bars = bars[keep].dropna(subset=["close"]).sort_values("date", kind="stable").reset_index(drop=True)
    if bars.empty:
        raise ac.DataError(f"截至 {day} 没有 {code} 的行情数据")
    return bars


def _analyze(code: str, market: str, bars, warnings: list[str]) -> dict:
    nd = MARKETS[market]["nd"]
    close, n = bars["close"], len(bars)
    closes, vols = close.tolist(), bars["volume"].tolist()
    last = bars.iloc[-1]
    ma_full = {f"ma{w}": sum(closes[-w:]) / w if n >= w else None for w in MA_WINDOWS}  # 判断用完整精度，输出才取整
    ma = {k: _r(v, nd) for k, v in ma_full.items()}
    if n >= MIN_ROWS:
        dif, dea, hist = macd(close)
        cross, ago = find_cross((dif - dea).tolist())
        macd_d = {"dif": _r(dif.iloc[-1], 3), "dea": _r(dea.iloc[-1], 3), "hist": _r(hist.iloc[-1], 3),
                  "cross": cross, "cross_days_ago": ago}
    else:
        macd_d = dict.fromkeys(MACD_KEYS)
        warnings.append(f"历史数据仅 {n} 行（不足 {MIN_ROWS} 行），MA60、均线排列与 MACD 输出为 null")
    if n <= 14:
        warnings.append(f"历史数据仅 {n} 行：RSI14 需要至少 15 行、ATR14 需要至少 14 行，不足时输出为 null")
    rsi_full = rsi_wilder(close).iloc[-1]
    rsi = _r(rsi_full, 2)
    upper, mid, lower = (_r(s.iloc[-1], nd) for s in bollinger(close))
    atr = atr_wilder(bars["high"], bars["low"], close).iloc[-1]
    high_full = bars["high"].tail(WEEKS_52).max()
    high_52w, low_52w = _r(high_full, nd), _r(bars["low"].tail(WEEKS_52).min(), nd)
    prev5 = sum(vols[-6:-1]) / 5 if n >= 6 else None
    return {"code": code, "market": market, "currency": MARKETS[market]["currency"],
            "last": {"date": last["date"], "close": round(closes[-1], nd), "change_pct": _r(last["change_pct"], 2),
                     "volume": None if vols[-1] != vols[-1] else int(vols[-1])},
            "ma": ma, "ma_alignment": ma_alignment(closes[-1], ma_full),
            "macd": macd_d, "rsi14": rsi,
            "rsi_state": None if rsi is None else "超买" if rsi_full > 70 else "超卖" if rsi_full < 30 else "中性",
            "boll": {"upper": upper, "mid": mid, "lower": lower},
            "atr14": _r(atr, nd), "stop_ref": _r(closes[-1] - 2 * atr, nd),
            "high_52w": high_52w, "low_52w": low_52w,
            "pct_from_high": None if high_52w is None else ac.pct(closes[-1] - high_full, high_full),
            "volume_ratio": _r(vols[-1] / prev5, 2) if prev5 else None}


def _sections(d: dict, bars) -> list[tuple[str, str]]:
    m = MARKETS[d["market"]]
    nd, unit = m["nd"], m["unit"]

    def p(x) -> str:
        return ac.fmt_num(x, nd)

    last, c = d["last"], d["last"]["close"]
    overview = "\n".join([
        f"市场：{m['label']}｜币种：{m['currency_cn']}",
        "",
        f"数据为日线前复权，共 {len(bars)} 根 K 线（{bars['date'].iloc[0]} 至 {last['date']}）。",
        "",
        ac.md_table(["日期", f"收盘价（{unit}）", "涨跌幅", f"成交量（{m['vol_unit']}）", "量比"],
                    [[last["date"], p(c), ac.fmt_pct(last["change_pct"]), last["volume"],
                      ac.fmt_num(d["volume_ratio"])]]),
        "",
        "量比 = 最新成交量 / 前 5 个交易日平均成交量。",
    ])
    ma_rows = [[f"MA{w}", p(v := d["ma"][f"ma{w}"]), ac.fmt_pct(None if v is None else ac.pct(c - v, v))]
               for w in MA_WINDOWS]
    ma_text = ac.md_table(["均线", f"数值（{unit}）", "收盘价相对均线"], ma_rows) + "\n\n" + \
        f"均线排列：{d['ma_alignment'] or '数据不足，无法判断'}" + \
        "（收盘价 > MA5 > MA10 > MA20 > MA60 为多头排列，完全相反为空头排列，其余为交织）"
    k = d["macd"]
    if k["dif"] is None:
        macd_text = f"历史数据不足 {MIN_ROWS} 行，不输出 MACD。"
    else:
        cross = f"最近 3 个交易日内出现{k['cross']}（距今 {k['cross_days_ago']} 个交易日）" if k["cross"] \
            else "最近 3 个交易日内没有金叉或死叉"
        macd_text = "MACD(12,26,9)：DIF = EMA12 − EMA26，DEA = DIF 的 EMA9，柱 = 2 ×（DIF − DEA）。\n\n" + \
            ac.md_table(["DIF", "DEA", "MACD 柱"], [[ac.fmt_num(k[x], 3) for x in ("dif", "dea", "hist")]]) + \
            f"\n\n{cross}。"
    rsi_text = f"RSI14（Wilder 平滑）：{ac.fmt_num(d['rsi14'])}，状态：{d['rsi_state'] or '-'}" + \
        "（>70 为超买，<30 为超卖，其余为中性）。"
    b = d["boll"]
    boll_text = "布林带(20,2)：中轨为 20 日均线，上下轨为中轨 ± 2 倍总体标准差。\n\n" + \
        ac.md_table([f"上轨（{unit}）", f"中轨（{unit}）", f"下轨（{unit}）", f"收盘价（{unit}）"],
                    [[p(b["upper"]), p(b["mid"]), p(b["lower"]), p(c)]])
    levels = "\n".join([
        f"- 52 周最高：{p(d['high_52w'])} {unit}；52 周最低：{p(d['low_52w'])} {unit}"
        f"（最近 {WEEKS_52} 个交易日的最高价 / 最低价，不足时取全部）",
        f"- 收盘价距 52 周高点：{ac.fmt_pct(d['pct_from_high'])}",
        f"- 布林上轨：{p(b['upper'])} {unit}；布林下轨：{p(b['lower'])} {unit}",
        f"- ATR14（Wilder 平滑）：{p(d['atr14'])} {unit}",
        f"- ATR 止损参考：收盘价 − 2 × ATR14 = {p(d['stop_ref'])} {unit}（波动幅度参考，不构成操作建议）",
    ])
    return [("概览", overview), ("均线", ma_text), ("MACD", macd_text), ("RSI", rsi_text), ("布林带", boll_text),
            ("关键价位", levels)]


def _main(argv: list[str] | None) -> int:
    p = ac.ArgumentParser(description="个股技术面（A 股与港股）：均线、MACD、RSI、布林带、ATR 与关键价位")
    p.add_argument("--code", required=True, help="A 股或港股代码，例如 600519、sh600519、00700、0700.HK")
    p.add_argument("--date", type=ac.parse_date, help="截止日 YYYYMMDD，默认今天")
    p.add_argument("--output-dir", default="reports", help="报告目录，默认 reports")
    args = p.parse_args(argv)

    code, market = ac.norm_code(args.code)
    day = args.date or ac.today_cn()
    if market == "A":
        bars, note = ac.with_backup(lambda: _load(code, "a_hist", day), lambda: _load_tx(code, day), TX_NOTE)
    else:
        bars, note = _load(code, "hk_hist", day), None
    warnings: list[str] = [note] if note else []
    data = _analyze(code, market, bars, warnings)
    ac.emit(SKILL, f"{code} 技术面分析（{MARKETS[market]['label']}）", _sections(data, bars), data,
            as_of=data["last"]["date"], params=vars(args), output_dir=args.output_dir, key=code, warnings=warnings)
    return 0


def main(argv: list[str] | None = None) -> int:
    return ac.run(_main, argv)


if __name__ == "__main__":
    sys.exit(main())
