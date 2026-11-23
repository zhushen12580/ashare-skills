"""板块轮动：行业 / 概念板块今日涨跌幅与主力资金排行，以及按 5 日、10 日涨跌幅划分的轮动象限（快照接口）。"""

import argparse
import statistics
import sys

import ashare_common as ac

SKILL = "ashare-sector-rotation"
QUADRANTS = ("持续强势", "轮动转强", "轮动转弱", "持续弱势")
TYPES = {"industry": ("行业", "行业资金流"), "concept": ("概念", "概念资金流")}
PERIODS = [("today", "今日"), ("5d", "5日"), ("10d", "10日")]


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


def _rank(t, by: str, n: int, ascending: bool = False) -> list[dict]:
    top = t.dropna(subset=[by]).sort_values(by, ascending=ascending, kind="stable").head(n)
    return [{k: round(v, 2) if isinstance(v, float) else v for k, v in r.items()} for r in top.to_dict("records")]


def _changes(t) -> dict[str, float]:
    t = t.dropna(subset=["change_pct"])
    return dict(zip(t["name"], t["change_pct"]))


def _sections(d: dict, n: int) -> list[tuple[str, str]]:
    def rows(items) -> str:
        return ac.md_table(["排名", "板块", "今日涨跌幅", "今日主力净流入（亿元）"],
                           [[k, i["name"], ac.fmt_pct(i["change_pct"]), ac.fmt_num(i["main_inflow_yi"])]
                            for k, i in enumerate(items, 1)])

    q = d["quadrants"]
    parts = [f"近 5 日涨跌幅取 5 日表，前 5 日涨跌幅近似为 10 日涨跌幅 − 5 日涨跌幅；两项分别与参与划分的 "
             f"{sum(map(len, q.values()))} 个板块的中位数比较（≥ 中位数算强）。只出现在 5 日或 10 日一张表里的板块不参与划分；"
             f"每个象限按 5 日涨跌幅从高到低最多列 {n} 个。"]
    for name, items in q.items():
        table = ac.md_table(["板块", "5日涨跌幅", "前5日涨跌幅（近似）"],
                            [[i["name"], ac.fmt_pct(i["r5"]), ac.fmt_pct(i["prior"])] for i in items[:n]])
        parts.append(f"### {name}（{len(items)} 个）\n\n{table}")
    return [(f"今日涨幅前 {n}", rows(d["today_top"])), (f"今日跌幅前 {n}", rows(d["today_bottom"])),
            (f"主力净流入前 {n}", rows(d["inflow_top"])), ("轮动象限", "\n\n".join(parts))]


def _main(argv: list[str] | None) -> int:
    p = argparse.ArgumentParser(description="板块轮动：今日涨跌幅与主力资金排行、5 日 / 10 日轮动象限（快照）")
    p.add_argument("--type", choices=list(TYPES), default="industry", help="industry（行业，默认）或 concept（概念）")
    p.add_argument("--top", type=int, default=10, help="每张排行表的行数，默认 10")
    p.add_argument("--output-dir", default="reports", help="报告目录，默认 reports")
    args = p.parse_args(argv)
    if args.top < 1:
        raise ac.UsageError("--top 必须为正整数")

    label, sector_type = TYPES[args.type]
    tables = {}
    for slug, period in PERIODS:
        df = ac.fetch("sector_flow_rank", key=f"{args.type}-{slug}", indicator=period, sector_type=sector_type)
        if df.empty:
            raise ac.DataError(f"数据源返回空数据：sector_flow_rank（{sector_type}，{period}）")
        tables[slug] = _table(df)
    today, n = tables["today"], args.top
    data = {"type": args.type, "today_top": _rank(today, "change_pct", n),
            "today_bottom": _rank(today, "change_pct", n, ascending=True),
            "inflow_top": _rank(today, "main_inflow_yi", n),
            "quadrants": assign_quadrants(_changes(tables["5d"]), _changes(tables["10d"]))}
    ac.emit(SKILL, f"{label}板块轮动", _sections(data, n), data, as_of=ac.today_cn(), params=vars(args),
            output_dir=args.output_dir, key=args.type)
    return 0


def main(argv: list[str] | None = None) -> int:
    return ac.run(_main, argv)


if __name__ == "__main__":
    sys.exit(main())
