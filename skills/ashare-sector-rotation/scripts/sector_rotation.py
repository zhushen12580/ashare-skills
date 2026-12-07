"""板块轮动：行业 / 概念板块今日涨跌幅与主力资金排行，以及按 5 日、10 日涨跌幅划分的轮动象限（快照接口）。"""

import statistics
import sys

import ashare_common as ac

SKILL = "ashare-sector-rotation"
QUADRANTS = ("持续强势", "轮动转强", "轮动转弱", "持续弱势")
TYPES = {"industry": ("行业", "行业资金流"), "concept": ("概念", "概念资金流")}
PERIODS = [("today", "今日"), ("5d", "5日"), ("10d", "10日")]
# 备用源（同花顺）：周期 → (symbol, 涨跌幅列)；「阶段涨跌幅」是带 % 的文本
THS_PERIODS = {"today": ("即时", "行业-涨跌幅"), "5d": ("5日排行", "阶段涨跌幅"), "10d": ("10日排行", "阶段涨跌幅")}
THS_NOTE = ("已改用同花顺的板块资金流：板块分类与东方财富不同；资金一栏为同花顺的资金净额"
            "（流入资金 − 流出资金，不区分主力与散户）")
# 资金列（JSON 字段, 表头），键：是否用了备用源。同花顺的净额不区分主力，不能写进主力净流入字段
FLOWS = {False: ("main_inflow_yi", "今日主力净流入（亿元）"), True: ("net_flow_yi", "今日资金净额（亿元）")}
NO_MAIN_FLOW = "数据暂不可用：备用数据源（同花顺）只提供全部资金的净额，不区分主力资金，见「资金净额前 {n}」。"


def assign_quadrants(r5: dict[str, float], r10: dict[str, float]) -> dict[str, list[dict]]:
    """r5 = 近 5 日涨跌幅，prior = 10 日 − 5 日（近似前 5 日）；各自与中位数比较，≥ 中位数算强。"""
    names = [n for n in r5 if n in r10]
    out = {q: [] for q in QUADRANTS}
    if not names:
        return out
    prior = {n: r10[n] - r5[n] for n in names}
    m5, mp = statistics.median(r5[n] for n in names), statistics.median(prior.values())
    for n in sorted(names, key=lambda n: -r5[n]):
        q = QUADRANTS[2 * (r5[n] < m5) + (prior[n] < mp)]
        out[q].append({"name": n, "r5": round(r5[n], 2), "prior": round(prior[n], 2)})
    return out


def _table(df):
    import pandas as pd

    return pd.DataFrame({"name": df[ac.find_col(df, "名称")], "change_pct": ac.to_num(df[ac.find_col(df, "涨跌幅")]),
                         "main_inflow_yi": ac.to_num(df[ac.find_col(df, "主力净流入-净额")]) / 1e8})


def _em_tables(kind: str, sector_type: str) -> dict:
    tables = {}
    for slug, period in PERIODS:
        df = ac.fetch("sector_flow_rank", key=f"{kind}-{slug}", indicator=period, sector_type=sector_type)
        if df.empty:
            raise ac.DataError(f"数据源返回空数据：sector_flow_rank（{sector_type}，{period}）")
        tables[slug] = _table(df)
    return tables


def _ths_tables(kind: str) -> tuple[dict, list[str]]:
    """3 个周期都取自同花顺：两个数据源的板块名称不同，不能混用。净额本来就是亿元。
    同花顺偶尔有中间页返回空表，缺的名次是「序号」里的空档，写进提示。"""
    import pandas as pd

    tables, warns = {}, []
    for slug, (symbol, chg) in THS_PERIODS.items():
        df = ac.fetch(f"ths_{kind}_flow", key=slug, symbol=symbol)
        if df.empty:
            raise ac.DataError(f"数据源返回空数据：ths_{kind}_flow（{symbol}）")
        if (missing := int(ac.to_num(df[ac.find_col(df, "序号")]).max()) - len(df)) > 0:
            warns.append(f"同花顺「{symbol}」资金流有 {missing} 个名次所在的页面没有返回数据，"
                         f"相关排行和轮动象限只基于返回的 {len(df)} 个板块")
        tables[slug] = pd.DataFrame({"name": df[ac.find_col(df, "行业")],
                                     "change_pct": ac.to_num(df[ac.find_col(df, chg)].str.rstrip("%")),
                                     "net_flow_yi": ac.to_num(df[ac.find_col(df, "净额")])})
    return tables, warns


def _rank(t, by: str, n: int, ascending: bool = False) -> list[dict]:
    top = t.dropna(subset=[by]).sort_values(by, ascending=ascending, kind="stable").head(n)
    return [{k: round(v, 2) if isinstance(v, float) else v for k, v in r.items()} for r in top.to_dict("records")]


def _changes(t) -> dict[str, float]:
    t = t.dropna(subset=["change_pct"])
    return dict(zip(t["name"], t["change_pct"]))


def _sections(d: dict, n: int, backup: bool) -> list[tuple[str, str]]:
    flow, header = FLOWS[backup]

    def rows(items) -> str:
        return ac.md_table(["排名", "板块", "今日涨跌幅", header],
                           [[k, i["name"], ac.fmt_pct(i["change_pct"]), ac.fmt_num(i[flow])]
                            for k, i in enumerate(items, 1)])

    q = d["quadrants"]
    parts = [f"近 5 日涨跌幅取 5 日表，前 5 日涨跌幅近似为 10 日涨跌幅 − 5 日涨跌幅；两项分别与参与划分的 "
             f"{sum(map(len, q.values()))} 个板块的中位数比较（≥ 中位数算强）。只出现在 5 日或 10 日一张表里的板块不参与划分；"
             f"每个象限按 5 日涨跌幅从高到低最多列 {n} 个。"]
    for name, items in q.items():
        table = ac.md_table(["板块", "5日涨跌幅", "前5日涨跌幅（近似）"],
                            [[i["name"], ac.fmt_pct(i["r5"]), ac.fmt_pct(i["prior"])] for i in items[:n]])
        parts.append(f"### {name}（{len(items)} 个）\n\n{table}")
    inflow = [(f"主力净流入前 {n}", rows(d["inflow_top"]))] if not backup else \
        [(f"主力净流入前 {n}", NO_MAIN_FLOW.format(n=n)), (f"资金净额前 {n}", rows(d["net_flow_top"]))]
    return [(f"今日涨幅前 {n}", rows(d["today_top"])), (f"今日跌幅前 {n}", rows(d["today_bottom"])),
            *inflow, ("轮动象限", "\n\n".join(parts))]


def _main(argv: list[str] | None) -> int:
    p = ac.ArgumentParser(description="板块轮动：今日涨跌幅与主力资金排行、5 日 / 10 日轮动象限（快照）")
    p.add_argument("--type", choices=list(TYPES), default="industry", help="industry（行业，默认）或 concept（概念）")
    p.add_argument("--top", type=int, default=10, help="每张排行表的行数，默认 10")
    p.add_argument("--output-dir", default="reports", help="报告目录，默认 reports")
    args = p.parse_args(argv)
    if args.top < 1:
        raise ac.UsageError("--top 必须为正整数")

    label, sector_type = TYPES[args.type]
    (tables, gaps), note = ac.with_backup(lambda: (_em_tables(args.type, sector_type), []),
                                          lambda: _ths_tables(args.type), THS_NOTE)
    today, n, backup = tables["today"], args.top, note is not None
    flow_top = _rank(today, FLOWS[backup][0], n)
    data = {"type": args.type, "today_top": _rank(today, "change_pct", n),
            "today_bottom": _rank(today, "change_pct", n, ascending=True),
            "inflow_top": None if backup else flow_top, "net_flow_top": flow_top if backup else None,
            "quadrants": assign_quadrants(_changes(tables["5d"]), _changes(tables["10d"]))}
    ac.emit(SKILL, f"{label}板块轮动", _sections(data, n, backup), data, as_of=ac.today_cn(),
            params=vars(args), output_dir=args.output_dir, key=args.type, warnings=([note] if note else []) + gaps)
    return 0


def main(argv: list[str] | None = None) -> int:
    return ac.run(_main, argv)


if __name__ == "__main__":
    sys.exit(main())
