"""A 股大盘宽度：涨跌家数、涨跌幅分布、主要指数（快照接口，不支持历史日期）。"""

import sys
from bisect import bisect_left, bisect_right

import ashare_common as ac

SKILL = "ashare-market-breadth"
BUCKETS = ["≤-7%", "(-7%,-5%]", "(-5%,-3%]", "(-3%,0)", "0", "(0,3%)", "[3%,5%)", "[5%,7%)", "≥7%"]
INDEX_CODES = ["000001", "399001", "399006", "000300", "000688"]


def bucket(x: float) -> int:
    if x == 0:
        return 4
    return bisect_left([-7, -5, -3], x) if x < 0 else 5 + bisect_right([3, 5, 7], x)


def sentiment(up_ratio: float | None) -> str | None:
    if up_ratio is None:
        return None
    return "普涨" if up_ratio >= 70 else "偏强" if up_ratio >= 50 else "偏弱" if up_ratio >= 30 else "普跌"


def breadth(df) -> dict:
    price, chg = ac.to_num(df[ac.find_col(df, "最新价")]), ac.to_num(df[ac.find_col(df, "涨跌幅")])
    active = price.notna() & chg.notna()  # 停牌 = 最新价或涨跌幅为空
    c = chg[active]
    up, down, flat = int((c > 0).sum()), int((c < 0).sum()), int((c == 0).sum())
    counts = c.map(bucket).value_counts()
    turnover = ac.to_num(df[ac.find_col(df, "成交额")])[active].sum(min_count=1)  # 全部缺失时为 NaN，输出 null
    return {"total": len(df), "up": up, "down": down, "flat": flat, "suspended": int((~active).sum()),
            "up_ratio": ac.pct(up, up + down + flat), "median_change": round(c.median(), 2),
            "mean_change": round(c.mean(), 2), "turnover_yi": round(turnover / 1e8, 2),
            "distribution": [{"bucket": b, "count": int(counts.get(i, 0))} for i, b in enumerate(BUCKETS)]}


def indices(df) -> list[dict]:
    codes = df[ac.find_col(df, "代码")].astype(str).str.zfill(6)
    names = df[ac.find_col(df, "名称")]
    close, chg = ac.to_num(df[ac.find_col(df, "最新价")]), ac.to_num(df[ac.find_col(df, "涨跌幅")])
    out = []
    for code in INDEX_CODES:
        hit = df.index[codes == code]
        if len(hit):
            i = hit[0]
            out.append({"code": code, "name": names[i], "close": round(close[i], 2), "change_pct": round(chg[i], 2)})
    return out


def _sections(d: dict) -> list[tuple[str, str]]:
    if d["indices"] is None:
        idx = "数据暂不可用"
    else:
        idx = ac.md_table(["指数", "代码", "最新点位", "涨跌幅"],
                          [[i["name"], i["code"], ac.fmt_num(i["close"]), ac.fmt_pct(i["change_pct"])]
                           for i in d["indices"]])
    counts = "\n".join([
        f"- 市场情绪：{d['sentiment'] or '-'}（上涨占比 {ac.fmt_pct(d['up_ratio'])}）",
        f"- 上涨 {d['up']} 家，下跌 {d['down']} 家，平盘 {d['flat']} 家，停牌 {d['suspended']} 家，合计 {d['total']} 家",
        f"- 中位数涨跌幅：{ac.fmt_pct(d['median_change'])}；等权平均涨跌幅：{ac.fmt_pct(d['mean_change'])}",
        f"- 成交额合计（亿元）：{ac.fmt_num(d['turnover_yi'])}",
        "",
        "统计范围为沪深京全部 A 股；停牌（最新价或涨跌幅为空）的股票不计入涨跌家数、分布、中位数和成交额。",
    ])
    traded = d["up"] + d["down"] + d["flat"]
    dist = ac.md_table(["涨跌幅区间", "家数", "占比"],
                       [[b["bucket"], b["count"], ac.fmt_pct(ac.pct(b["count"], traded))] for b in d["distribution"]])
    return [("主要指数", idx), ("涨跌家数", counts), ("涨跌幅分布", dist)]


def _main(argv: list[str] | None) -> int:
    p = ac.ArgumentParser(description="A 股大盘宽度：涨跌家数、涨跌幅分布、主要指数（快照，不支持历史日期）")
    p.add_argument("--output-dir", default="reports", help="报告目录，默认 reports")
    args = p.parse_args(argv)

    spot, as_of, note = ac.spot_snapshot()
    b = breadth(spot)
    warnings, idx = [note] if note else [], None
    if as_of != ac.today_cn():  # 备用源是某个交易日的日终数据，指数却只有当前快照，可能已是之后的交易日
        warnings.append(f"主要指数只有实时快照，无法确认与宽度数据（{as_of} 交易日）是同一交易日，本次不展示")
    else:
        try:
            idx = indices(ac.fetch("index_spot"))
        except ac.DataError as e:
            warnings.append(f"主要指数数据暂不可用：{e}")
    active = b["up"] + b["down"] + b["flat"]
    data = {**b, "indices": idx, "sentiment": sentiment(b["up"] / active * 100 if active else None)}  # 完整精度判断
    ac.emit(SKILL, "A 股大盘宽度", _sections(data), data, as_of=as_of, params=vars(args),
            output_dir=args.output_dir, warnings=warnings)
    return 0


def main(argv: list[str] | None = None) -> int:
    return ac.run(_main, argv)


if __name__ == "__main__":
    sys.exit(main())
