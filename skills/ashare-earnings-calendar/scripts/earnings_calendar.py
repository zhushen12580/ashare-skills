"""A 股财报日历：未来 N 天的预约披露（按日家数与明细），以及同一报告期的业绩预告分布。"""

import argparse
import re
import sys
from collections import Counter
from datetime import date, timedelta

import ashare_common as ac

SKILL = "ashare-earnings-calendar"
NA = "数据暂不可用"
NO_PLAN = "窗口内无披露计划"
DETAIL_LIMIT, FORECAST_TOP = 50, 10


def auto_period(ref: date) -> str:
    """1-1~4-30 上年年报；5-1~8-31 当年中报；9-1~10-31 当年三季报；11-1~12-31 当年年报。"""
    if ref.month <= 4:
        return f"{ref.year - 1}1231"
    return f"{ref.year}{'0630' if ref.month <= 8 else '0930' if ref.month <= 10 else '1231'}"


def planned_date(first, change1, change2, change3):
    """按三次变更、二次变更、一次变更、首次预约的顺序取第一个非空值（None、NaN、空串都视为空）。"""
    return next((x for x in (change3, change2, change1, first) if not (x is None or x != x or x == "")), None)


def _codes(raw: str | None) -> list[str] | None:
    if raw is None:
        return None
    codes = []
    for part in map(str.strip, re.split(r"[,，]", raw)):
        if not part:
            continue
        # 纯数字一律按 A 股补足 6 位：PowerShell 会把未加引号的 600519,000858 当成数字数组，实际传入 600519,858
        code, market = ac.norm_code(part.zfill(6) if part.isascii() and part.isdigit() else part)
        if market != "A":
            raise ac.UsageError("财报日历仅支持 A 股代码")
        if code not in codes:
            codes.append(code)
    if not codes:
        raise ac.UsageError(f"--codes 中没有有效代码：{raw!r}")
    return codes


def _schedule(df, start: date, end: date) -> tuple[list[tuple[date, dict]], dict[str, str]]:
    """返回 ([(事件日, 明细项)]（按事件日升序）, {代码: 简称})；事件日 = 实际披露时间，为空时取计划日。"""
    codes = df[ac.find_col(df, "股票代码")].astype(str).str.zfill(6)
    names = df[ac.find_col(df, "股票简称")].fillna("")
    cols = [ac.to_date(df[ac.find_col(df, c)]) for c in
            ("首次预约时间", "一次变更日期", "二次变更日期", "三次变更日期", "实际披露时间")]
    events = []
    for code, name, first, c1, c2, c3, actual in zip(codes, names, *cols):
        plan, actual = planned_date(first, c1, c2, c3), (actual if actual == actual else None)
        event = actual or plan
        if event is not None and start <= event <= end:
            events.append((event, {"code": code, "name": name, "scheduled": plan, "actual": actual}))
    return sorted(events, key=lambda e: e[0]), dict(zip(codes, names))


def _forecasts(period: str, codes: list[str] | None) -> dict:
    """按代码去重（保留第一行）后统计预告类型；明细为自选代码，或「预增」中业绩变动幅度前 10。"""
    df = ac.fetch("earnings_forecast", key=period, date=period)
    code_col = ac.find_col(df, "股票代码")
    df = df.assign(**{code_col: df[code_col].astype(str).str.zfill(6)}).drop_duplicates(code_col, keep="first")
    cols = [df[code_col], df[ac.find_col(df, "股票简称")].fillna(""), df[ac.find_col(df, "预告类型")].fillna("-"),
            df[ac.find_col(df, "预测指标")].fillna(""), ac.to_num(df[ac.find_col(df, "业绩变动幅度")]),
            ac.to_date(df[ac.find_col(df, "公告日期")])]
    rows = [{"code": code, "name": name, "type": t, "indicator": ind,
             "change_pct": None if chg != chg else round(chg, 2), "notice_date": None if day != day else day}
            for code, name, t, ind, chg, day in zip(*cols)]
    by_type = [{"type": t, "count": n} for t, n in Counter(r["type"] for r in rows).most_common()]
    if codes is not None:
        items = [r for r in rows if r["code"] in codes]
    else:
        items = sorted((r for r in rows if r["type"] == "预增" and r["change_pct"] is not None),
                       key=lambda r: r["change_pct"], reverse=True)[:FORECAST_TOP]
    return {"by_type": by_type, "items": items}


def _sections(d: dict, codes: list[str] | None, total: int, names: dict[str, str]) -> list[tuple[str, str]]:
    start, end = d["window"]
    daily = f"窗口 {start} 至 {end}，共 {total} 家（事件日 = 实际披露时间，未披露的取最新预约日期）\n\n"
    daily += ac.md_table(["日期", "家数"], [[x["date"], x["count"]] for x in d["by_day"]])

    rows = [[i["code"], i["name"], i["scheduled"], i["actual"]] for i in d["items"]]
    if codes is None:
        head = f"按日期列出前 {len(rows)} 家" if total > len(rows) else "按日期列出全部"
    else:
        head = f"自选代码：{'、'.join(codes)}"
        listed = {i["code"] for i in d["items"]}
        rows += [[c, names.get(c), NO_PLAN, None] for c in codes if c not in listed]
    detail = f"{head}\n\n" + ac.md_table(["代码", "名称", "计划披露日", "实际披露日"], rows)

    fc = d["forecasts"]
    if fc is None:
        return [("按日披露数量", daily), ("披露明细", detail), ("业绩预告分布", NA), ("业绩预告明细", NA)]
    n = sum(t["count"] for t in fc["by_type"])
    dist = f"共 {n} 家（同一代码有多条预告时只计第一条）\n\n" + ac.md_table(
        ["预告类型", "家数", "占比"], [[t["type"], t["count"], ac.fmt_pct(ac.pct(t["count"], n))] for t in fc["by_type"]])
    label = f"自选代码：{'、'.join(codes)}" if codes is not None else f"「预增」中业绩变动幅度前 {FORECAST_TOP} 家"
    fc_detail = f"{label}\n\n" + ac.md_table(
        ["代码", "名称", "预告类型", "预测指标", "业绩变动幅度", "公告日期"],
        [[i["code"], i["name"], i["type"], i["indicator"], ac.fmt_pct(i["change_pct"]), i["notice_date"]]
         for i in fc["items"]])
    return [("按日披露数量", daily), ("披露明细", detail), ("业绩预告分布", dist), ("业绩预告明细", fc_detail)]


def _main(argv: list[str] | None) -> int:
    p = argparse.ArgumentParser(description="A 股财报日历：预约披露时间与业绩预告分布")
    p.add_argument("--date", type=ac.parse_date, help="参考日 YYYYMMDD，默认今天")
    p.add_argument("--days", type=int, default=14, help="窗口天数（含参考日），默认 14")
    p.add_argument("--codes", help="逗号分隔的自选 A 股代码，例如 600519,000858")
    p.add_argument("--period", help="报告期 YYYYMMDD（以 0331、0630、0930、1231 结尾），默认按参考日自动选择")
    p.add_argument("--output-dir", default="reports", help="报告目录，默认 reports")
    args = p.parse_args(argv)
    if args.days < 1:
        raise ac.UsageError("--days 必须为正整数")
    if args.period is not None and not re.fullmatch(r"\d{4}(0331|0630|0930|1231)", args.period, re.A):
        raise ac.UsageError(f"无效报告期：{args.period}（格式为 YYYYMMDD，且以 0331、0630、0930、1231 结尾）")
    codes = _codes(args.codes)
    ref = args.date or ac.today_cn()
    period = args.period or auto_period(ref)
    try:
        start, end = ref, ref + timedelta(args.days - 1)
    except OverflowError:
        raise ac.UsageError("窗口超出日期范围，请减小 --days 或调整 --date") from None

    warnings, events, names = [], [], {}
    hint = "，通常 12 月下旬起陆续公布" if period.endswith("1231") and ref.month >= 11 else ""
    try:
        df = ac.fetch("report_schedule", key=period, date=period)
    except ac.DataError as e:
        if not hint:
            raise
        # ponytail: 年报预约公布之前实时接口直接报错而不是返回空表，所以 11–12 月查年报时把获取失败也当作「暂无预约数据」，
        # 代价是这段时间真正的网络故障也只出警告、退出码为 0
        warnings.append(f"报告期 {period} 暂无预约数据{hint}（{e}）")
    else:
        if df.empty:
            warnings.append(f"报告期 {period} 暂无预约数据{hint}")
        else:
            events, names = _schedule(df, start, end)
    try:
        forecasts = _forecasts(period, codes)
    except ac.DataError as e:
        warnings.append(f"业绩预告{NA}：{e}")
        forecasts = None

    by_day = [{"date": day, "count": n} for day, n in sorted(Counter(e for e, _ in events).items())]
    items = [i for _, i in events if i["code"] in codes] if codes is not None else [i for _, i in events[:DETAIL_LIMIT]]
    data = {"period": period, "window": [start, end], "by_day": by_day, "items": items, "forecasts": forecasts}
    ac.emit(SKILL, f"财报日历（{period} 报告期）", _sections(data, codes, len(events), names), data, as_of=ref,
            params=vars(args), output_dir=args.output_dir, warnings=warnings)
    return 0


def main(argv: list[str] | None = None) -> int:
    return ac.run(_main, argv)


if __name__ == "__main__":
    sys.exit(main())
