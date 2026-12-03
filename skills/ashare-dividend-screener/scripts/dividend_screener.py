"""A 股股息率筛选：最近一期年报与中报的每股现金分红相加，除以最新价得到股息率，按条件过滤后排序。"""

import math
import sys
from datetime import date

import ashare_common as ac

SKILL = "ashare-dividend-screener"
NA = "数据暂不可用"
PE_LABELS = {"市盈率-动态": "动态市盈率", "市盈率-TTM": "市盈率TTM"}  # 后者为备用数据源的口径
PAYOUT_FLAG = "派息率>100%"


def report_periods(ref: date) -> list[str]:
    """已过法定披露截止日（年报次年 4-30、中报当年 8-31，参考日须严格晚于截止日）的最近一期年报和中报，升序。"""
    annual = ref.year - 1 if ref > date(ref.year, 4, 30) else ref.year - 2
    interim = ref.year if ref > date(ref.year, 8, 31) else ref.year - 1
    return sorted([f"{annual}1231", f"{interim}0630"])


def _plan(period: str) -> dict[str, tuple[float, float]]:
    """{代码: (每股派息, 每股收益)}；剔除方案进度含「停止」「否决」的行，同一代码多行时派息相加、收益取第一行。"""
    df = ac.fetch("dividend_plan", key=period, date=period)
    df = df[~df[ac.find_col(df, "方案进度")].fillna("").str.contains("停止|否决")]
    out = {}
    for code, dps, eps in zip(df[ac.find_col(df, "代码")].astype(str).str.zfill(6),
                              ac.to_num(df[ac.find_col(df, "现金分红比例")]) / 10,
                              ac.to_num(df[ac.find_col(df, "每股收益")])):
        if dps == dps:
            prev_dps, prev_eps = out.get(code, (0.0, eps))
            out[code] = (prev_dps + dps, prev_eps)
    return out


def screen(spot, plans: dict[str, dict], *, min_yield: float, min_mv: float, pe_col: str = "市盈率-动态") -> list[dict]:
    """plans 为 {报告期: _plan 结果}（失败的期不在其中）；返回按股息率降序、通过全部过滤条件的股票。"""
    annual = next((v for p, v in plans.items() if p.endswith("1231")), {})
    cols = [spot[ac.find_col(spot, "代码")].astype(str).str.zfill(6), spot[ac.find_col(spot, "名称")].fillna("")]
    cols += [ac.to_num(spot[ac.find_col(spot, c)]) for c in ("最新价", pe_col, "总市值")]
    items = []
    for code, name, price, pe, mv in zip(*cols):
        dps = sum(v[code][0] for v in plans.values() if code in v)
        # NaN 参与比较时为 False，所以缺失的价格、市盈率、市值都会被剔除
        if not (price > 0 and dps > 0 and pe > 0 and mv >= min_mv * 1e8) or "ST" in name.upper() or "退" in name:
            continue
        dividend_yield = dps / price * 100  # 过滤、排序、标记都用完整精度，输出时才取整
        if dividend_yield < min_yield:
            continue
        a_dps, eps = annual.get(code, (None, None))
        payout = a_dps / eps * 100 if a_dps is not None and eps is not None and eps > 0 else None
        items.append((dividend_yield, {
            "code": code, "name": name, "price": round(price, 2), "dps": round(dps, 4),
            "dividend_yield": round(dividend_yield, 2), "pe": round(pe, 2), "mv_yi": round(mv / 1e8, 2),
            "payout_ratio": None if payout is None else round(payout, 2),
            "flags": [PAYOUT_FLAG] if payout is not None and payout > 100 else []}))
    return [i for _, i in sorted(items, key=lambda t: t[0], reverse=True)]


def _sections(d: dict, args, available: bool, pe_label: str) -> list[tuple[str, str]]:
    labels = "、".join(f"{p}（{'年报' if p.endswith('1231') else '中报'}）" for p in d["periods"])
    cond = "\n".join([
        f"- 报告期：{labels}，两期每股现金分红相加（方案进度含「停止」「否决」的不计入）",
        f"- 股息率下限：{ac.fmt_pct(args.min_yield)}；总市值下限：{ac.fmt_num(args.min_mv)} 亿元",
        f"- 排除：名称含 ST 或「退」、{pe_label} ≤ 0 或缺失、最新价缺失、两期都没有现金分红",
        "- 股息率 = 每股分红 / 最新价 × 100；派息率 = 年报期每股分红 / 年报期每股收益 × 100",
    ])
    if not available:
        return [("筛选条件", cond), ("筛选结果", NA)]
    table = ac.md_table(
        ["代码", "名称", "最新价(元)", "每股分红(元)", "股息率", pe_label, "总市值(亿元)", "派息率", "标记"],
        [[i["code"], i["name"], ac.fmt_num(i["price"]), ac.fmt_num(i["dps"], 4), ac.fmt_pct(i["dividend_yield"]),
          ac.fmt_num(i["pe"]), ac.fmt_num(i["mv_yi"]), ac.fmt_pct(i["payout_ratio"]), "、".join(i["flags"]) or "-"]
         for i in d["items"]])
    return [("筛选条件", cond), ("筛选结果", f"符合条件 {d['count']} 只，展示前 {len(d['items'])} 只\n\n{table}")]


def _main(argv: list[str] | None) -> int:
    p = ac.ArgumentParser(description="A 股股息率筛选：最近一期年报 + 中报每股现金分红 / 最新价")
    p.add_argument("--date", type=ac.parse_date, help="参考日 YYYYMMDD，用来确定报告期，默认今天")
    p.add_argument("--min-yield", type=float, default=3.0, help="股息率下限（%%），默认 3.0")
    p.add_argument("--min-mv", type=float, default=50.0, help="总市值下限（亿元），默认 50")
    p.add_argument("--top", type=int, default=30, help="展示前 N 只，默认 30")
    p.add_argument("--output-dir", default="reports", help="报告目录，默认 reports")
    args = p.parse_args(argv)
    if args.top < 1:
        raise ac.UsageError("--top 必须为正整数")
    for flag, v in (("--min-yield", args.min_yield), ("--min-mv", args.min_mv)):
        if not math.isfinite(v):  # argparse 的 float 会接受 nan、inf
            raise ac.UsageError(f"{flag} 必须是有限的数字：{v}")

    periods = report_periods(args.date or ac.today_cn())
    spot, as_of, note = ac.spot_snapshot()
    pe_col = "市盈率-动态" if note is None else "市盈率-TTM"
    plans, warnings = {}, [note] if note else []
    for period in periods:
        try:
            plans[period] = _plan(period)
        except ac.DataError as e:
            warnings.append(f"报告期 {period} 分红{NA}：{e}")
    if plans:
        items = screen(spot, plans, min_yield=args.min_yield, min_mv=args.min_mv, pe_col=pe_col)
        data = {"periods": periods, "count": len(items), "items": items[:args.top]}
    else:  # 没有任何一期分红就没有筛选结果，null 与「筛完了 0 只」区分开
        data = {"periods": periods, "count": None, "items": None}
    ac.emit(SKILL, "高股息筛选", _sections(data, args, bool(plans), PE_LABELS[pe_col]), data, as_of=as_of,
            params=vars(args), output_dir=args.output_dir, warnings=warnings)
    return 0


def main(argv: list[str] | None = None) -> int:
    return ac.run(_main, argv)


if __name__ == "__main__":
    sys.exit(main())
