"""沪深港通资金：南向资金近 N 日净买额、5 日 / 20 日合计与连续天数；北向资金按披露情况如实展示。"""

import sys

import ashare_common as ac

SKILL = "ashare-connect-flow"
NORTH_NOTE = ("自 2024-08-19 起沪深港通北向资金披露规则调整，数据源不再提供每日成交净买额，此处显示为「未披露」，"
              "不代表净买额为 0。")
UNDISCLOSED = "未披露"
NA = "数据暂不可用"


def streak(values: list[float | None]) -> int:
    """从最后一个值往前数连续同号的个数：正数为连续净买入，负数为连续净卖出；遇到 0 或 None 中断。"""
    n = 0
    for v in reversed(values):
        if v is None or v == 0 or (n and (v > 0) != (n > 0)):
            break
        n += 1 if v > 0 else -1
    return n


def _num(x, nd: int | None = 2) -> float | None:
    """nd 为 None 时不舍入。"""
    if x is None or x != x:
        return None
    return float(x) if nd is None else round(float(x), nd)


def _sum(values: list[float | None], n: int) -> float | None:
    tail = values[-n:]
    return round(sum(tail), 2) if len(tail) == n and None not in tail else None


def _hist(key: str, symbol: str, day) -> list[dict]:
    """按日期升序、只保留不晚于 day 的行；金额单位为亿元，未舍入（输出时再保留 2 位）。"""
    df = ac.fetch("hsgt_hist", key=key, symbol=symbol)
    dates = ac.to_date(df[ac.find_col(df, "日期")])
    net, buy, sell = (ac.to_num(df[ac.find_col(df, c)]) for c in ("当日成交净买额", "买入成交额", "卖出成交额"))
    rows = [{"date": d, "net_buy": _num(n, None), "turnover": _num(b + s, None)}  # b 或 s 为 NaN 时为 None
            for d, n, b, s in zip(dates, net, buy, sell) if d == d and d <= day]
    return sorted(rows, key=lambda r: r["date"])


def _summary(as_of) -> list[dict]:
    df = ac.fetch("hsgt_summary")
    df = df[ac.to_date(df[ac.find_col(df, "交易日")]) == as_of]
    if df.empty:
        raise ac.DataError(f"hsgt_summary 中没有 {as_of} 的数据（当日概况只提供最新交易日）")
    text = [df[ac.find_col(df, c)] for c in ("板块", "资金方向", "交易状态", "相关指数")]
    nums = [ac.to_num(df[ac.find_col(df, c)]) for c in ("成交净买额", "上涨数", "持平数", "下跌数", "指数涨跌幅")]

    def count(x) -> int | None:
        return None if x != x else int(x)

    return [{"board": b, "direction": d, "status": s, "net_buy": _num(n), "up": count(u), "flat": count(f),
             "down": count(dn), "index": i, "index_change_pct": _num(c)}
            for b, d, s, i, n, u, f, dn, c in zip(*text, *nums)]


def _yi(x) -> str:
    return UNDISCLOSED if x is None else ac.fmt_num(x)


def _streak_text(n: int) -> str:
    if n > 0:
        return f"连续 {n} 日净买入"
    return f"连续 {-n} 日净卖出" if n < 0 else "最新一日净买额为 0 或缺失"


def _sections(d: dict) -> list[tuple[str, str]]:
    s = d["summary"]
    summary = NA if s is None else ac.md_table(
        ["通道", "资金方向", "交易状态", "成交净买额（亿元）", "上涨数", "持平数", "下跌数", "相关指数", "指数涨跌幅"],
        [[i["board"], i["direction"], i["status"], _yi(i["net_buy"]), i["up"], i["flat"], i["down"], i["index"],
          ac.fmt_pct(i["index_change_pct"])] for i in s])
    sb = d["southbound"]
    south = "\n".join([
        "南向资金为港股通（沪）与港股通（深）合计，正数表示净买入港股。",
        "",
        f"- 近 5 日合计净买额：{ac.fmt_num(sb['sum_5d'])} 亿元",
        f"- 近 20 日合计净买额：{ac.fmt_num(sb['sum_20d'])} 亿元",
        f"- {_streak_text(sb['streak'])}",
        "",
        ac.md_table(["日期", "当日成交净买额（亿元）"], [[i["date"], _yi(i["net_buy"])] for i in sb["daily"]]),
    ])
    nb = d["northbound"]
    head = f"北向成交净买额：{UNDISCLOSED}。{nb['note']}" if not nb["disclosed"] else \
        "北向资金为沪股通与深股通合计；缺失的日期写「未披露」，不代表净买额为 0。"
    north = head + "\n\n" + ac.md_table(["日期", "当日成交净买额（亿元）", "成交总额（亿元）"],
                                        [[i["date"], _yi(i["net_buy"]), _yi(i["turnover"])] for i in nb["daily"]])
    return [("当日概况", summary), ("南向资金", south), ("北向资金", north)]


def _main(argv: list[str] | None) -> int:
    p = ac.ArgumentParser(description="沪深港通资金：南向资金净买额、合计与连续天数，北向资金披露情况")
    p.add_argument("--date", type=ac.parse_date, help="截止日 YYYYMMDD，默认今天")
    p.add_argument("--days", type=int, default=20, help="每日明细的交易日数，默认 20")
    p.add_argument("--output-dir", default="reports", help="报告目录，默认 reports")
    args = p.parse_args(argv)
    if args.days < 1:
        raise ac.UsageError("--days 必须为正整数")

    day = args.date or ac.today_cn()
    south = _hist("south", "南向资金", day)
    if not south:
        raise ac.DataError(f"截至 {day} 没有南向资金数据")
    north = [{"date": r["date"], "net_buy": _num(r["net_buy"]), "turnover": _num(r["turnover"])}
             for r in _hist("north", "北向资金", day)[-args.days:]]
    as_of = south[-1]["date"]
    warnings = []
    try:
        summary = _summary(as_of)
    except ac.DataError as e:
        summary = None
        warnings.append(f"当日概况{NA}：{e}")
    raw = [r["net_buy"] for r in south]  # 连续天数按原始净买额的符号计算：0.004 亿元舍入后是 0，但仍是净买入
    net = [_num(v) for v in raw]
    disclosed = any(r["net_buy"] is not None for r in north)
    data = {"summary": summary,
            "southbound": {"daily": [{"date": r["date"], "net_buy": _num(r["net_buy"])} for r in south[-args.days:]],
                           "sum_5d": _sum(net, 5), "sum_20d": _sum(net, 20), "streak": streak(raw)},
            "northbound": {"disclosed": disclosed, "daily": north, "note": "" if disclosed else NORTH_NOTE}}
    ac.emit(SKILL, "沪深港通资金", _sections(data), data, as_of=as_of, params=vars(args), output_dir=args.output_dir,
            warnings=warnings)
    return 0


def main(argv: list[str] | None = None) -> int:
    return ac.run(_main, argv)


if __name__ == "__main__":
    sys.exit(main())
