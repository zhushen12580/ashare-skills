"""宽基 / 红利 ETF 估值分位：跟踪指数的滚动市盈率（PE TTM）与市净率在近 N 年中的历史分位。"""

import argparse
import statistics
import sys
from datetime import date

import ashare_common as ac

SKILL = "ashare-etf-valuation"
NA = "数据暂不可用"
ETF_MAP = {
    "510050": ("上证50", "000016"), "510300": ("沪深300", "000300"), "159919": ("沪深300", "000300"),
    "510500": ("中证500", "000905"), "512100": ("中证1000", "000852"), "159949": ("创业板50", "399673"),
    "510880": ("上证红利", "000015"), "159905": ("深证红利", "399324"), "159901": ("深证100", "399330"),
    "510180": ("上证180", "000010"),
}
INDEXES = {**dict(ETF_MAP.values()), "上证380": "000009", "中证100": "000903", "中证800": "000906"}


def resolve_target(code: str | None, index: str | None) -> tuple[str | None, str, str]:
    """返回 (etf_code, 指数名, 指数代码)；--index 接受指数名或指数代码。"""
    if code is not None:
        try:
            etf = ac.norm_code(code)[0]
        except ac.UsageError:
            etf = code
        if etf not in ETF_MAP:
            raise ac.UsageError(f"不支持的 ETF 代码：{code}。支持的 ETF：{'、'.join(ETF_MAP)}")
        return etf, *ETF_MAP[etf]
    for name, index_code in INDEXES.items():
        if index.strip() in (name, index_code):
            return None, name, index_code
    raise ac.UsageError(f"不支持的指数：{index}。支持的指数：{'、'.join(f'{n}（{c}）' for n, c in INDEXES.items())}")


def percentile(values: list[float], current: float) -> float:
    """完整精度，估值状态按它判断，输出时才取整。"""
    return sum(v <= current for v in values) / len(values) * 100


def valuation_status(p: float) -> str:
    return "低估" if p < 30 else "高估" if p > 70 else "适中"


def _series(name: str, index_name: str, index_code: str, col: str, end: date) -> list[tuple[date, float]]:
    """升序的 (日期, 值)，已去掉缺失值和晚于 end 的行；为空时抛 DataError。"""
    import pandas as pd

    df = ac.fetch(name, key=index_code, symbol=index_name)
    s = pd.DataFrame({"d": ac.to_date(df[ac.find_col(df, "日期")]), "v": ac.to_num(df[ac.find_col(df, col)])})
    s = s.dropna()
    rows = sorted((d, float(v)) for d, v in zip(s["d"], s["v"]) if d <= end)
    if not rows:
        raise ac.DataError(f"截至 {end} 没有{index_name}（{index_code}）的{col}数据")
    return rows


def _measure(rows: list[tuple[date, float]], start: date) -> tuple[float, float, dict]:
    """(当前值, 窗口内分位, {min, median, max})，当前值取最后一行。"""
    win = [v for d, v in rows if d >= start]
    if not win:
        raise ac.DataError(f"{start} 之后没有数据")
    cur = rows[-1][1]
    stats = {"min": min(win), "median": statistics.median(win), "max": max(win)}
    return round(cur, 2), percentile(win, cur), {k: round(v, 2) for k, v in stats.items()}


def _start(end: date, years: int) -> date:
    """截止日 end 往前 years 年（不是从最后一条数据往前）。"""
    try:
        return end.replace(year=end.year - years)
    except ValueError:  # 2 月 29 日
        return end.replace(year=end.year - years, day=28)


def _window(rows: list[tuple[date, float]], start: date, end: date, years: int, label: str) -> tuple[dict, list[str]]:
    """PE、PB 各自的统计窗口；历史不够长时从该指标的第一条数据开始。"""
    first, last = rows[0][0], rows[-1][0]
    warnings = []
    if first > start:
        warnings.append(f"{label} 历史数据仅 {(last - first).days / 365.25:.1f} 年，不足 {years} 年，已按全部历史计算")
        start = first
    return {"start": start, "end": end, "years": round((end - start).days / 365.25, 1)}, warnings


def _sections(d: dict) -> list[tuple[str, str]]:
    target = (f"ETF：{d['etf_code']}｜跟踪指数" if d["etf_code"] else "指数") + f"：{d['index']}（{d['index_code']}）"
    pb = f"{ac.fmt_num(d['pb'])}，历史分位 {ac.fmt_pct(d['pb_percentile'])}" if d["pb"] is not None else NA
    overview = "\n".join([
        f"- {target}",
        f"- PE（TTM）：{ac.fmt_num(d['pe_ttm'])}，历史分位 {ac.fmt_pct(d['pe_percentile'])}",
        f"- PB：{pb}",
        f"- 估值状态：{d['status']}（按 PE 分位：低于 30% 为低估，30%–70% 为适中，高于 70% 为高估）",
    ])
    def span(w: dict) -> str:
        return f"{w['start']} 至 {w['end']}（{w['years']} 年）"

    windows = f"PE {span(d['window'])}" + (f"；PB {span(d['pb_window'])}" if d["pb_window"] else "")
    rows = [["PE（TTM）", d["pe_ttm"], d["pe_percentile"], d["pe_stats"]]]
    rows.append(["PB", d["pb"], d["pb_percentile"], d["pb_stats"] or {}])
    table = ac.md_table(["指标", "当前值", "历史分位", "最小值", "中位数", "最大值"],
                        [[name, ac.fmt_num(cur), ac.fmt_pct(p), *(ac.fmt_num(s.get(k)) for k in ("min", "median", "max"))]
                         for name, cur, p, s in rows])
    history = f"统计窗口：{windows}；分位 = 窗口内不高于当前值的样本数 / 样本总数 × 100\n\n{table}"
    return [("估值概览", overview), ("历史区间", history)]


def _main(argv: list[str] | None) -> int:
    p = argparse.ArgumentParser(description="ETF 估值分位：跟踪指数的 PE（TTM）/ PB 历史分位")
    g = p.add_mutually_exclusive_group(required=True)
    g.add_argument("--code", help=f"ETF 代码，支持：{'、'.join(ETF_MAP)}")
    g.add_argument("--index", help="指数名称或代码，例如 沪深300、000300")
    p.add_argument("--date", type=ac.parse_date, help="截止日 YYYYMMDD，默认今天")
    p.add_argument("--years", type=int, default=10, help="统计窗口年数，默认 10")
    p.add_argument("--output-dir", default="reports", help="报告目录，默认 reports")
    args = p.parse_args(argv)
    if not 1 <= args.years <= 100:
        raise ac.UsageError("--years 必须是 1–100 之间的整数")

    etf_code, index_name, index_code = resolve_target(args.code, args.index)
    end = args.date or ac.today_cn()
    pe_rows = _series("index_pe", index_name, index_code, "滚动市盈率", end)
    as_of = pe_rows[-1][0]
    start = _start(end, args.years)
    window, warnings = _window(pe_rows, start, end, args.years, "PE")
    pe_ttm, pe_p, pe_stats = _measure(pe_rows, window["start"])
    try:
        pb_rows = _series("index_pb", index_name, index_code, "市净率", end)  # 与 PE 一样截到 --date
        pb_window, pb_warnings = _window(pb_rows, start, end, args.years, "PB")  # 不受 PE 历史长短影响
        pb, pb_p, pb_stats = _measure(pb_rows, pb_window["start"])
        warnings += pb_warnings
        if (pb_day := pb_rows[-1][0]) != as_of:
            warnings.append(f"PB 数据截至 {pb_day}，{'早' if pb_day < as_of else '晚'}于 PE 数据日期 {as_of}")
    except ac.DataError as e:
        pb = pb_p = pb_stats = pb_window = None
        warnings.append(f"PB {NA}：{e}")
    data = {"etf_code": etf_code, "index": index_name, "index_code": index_code, "pe_ttm": pe_ttm,
            "pe_percentile": round(pe_p, 2), "pb": pb,
            "pb_percentile": None if pb_p is None else round(pb_p, 2), "status": valuation_status(pe_p),
            "window": window, "pb_window": pb_window, "pe_stats": pe_stats, "pb_stats": pb_stats}
    ac.emit(SKILL, "ETF 估值分位", _sections(data), data, as_of=as_of, params=vars(args),
            output_dir=args.output_dir, key=etf_code or index_code, warnings=warnings)
    return 0


def main(argv: list[str] | None = None) -> int:
    return ac.run(_main, argv)


if __name__ == "__main__":
    sys.exit(main())
