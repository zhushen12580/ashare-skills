"""涨停 / 炸板复盘：封板率、连板梯队、行业分布、昨日涨停今日表现（数据源只提供近期交易日）。"""

import sys

import ashare_common as ac

SKILL = "ashare-limit-up-review"
DATE_HINT = "涨停池仅支持近期交易日，且日期需为交易日"
NA = "数据暂不可用"


def pool_stats(df) -> dict:
    streak = ac.to_num(df[ac.find_col(df, "连板数")])
    streak = streak.where((streak >= 1) & (streak % 1 == 0))  # inf、小数、0 等无效连板数按缺失处理
    # 缺失名称 → JSON null；用列表而非 Series，pandas 3 的 str 列会把 None 变回 NaN
    names = [n if isinstance(n, str) else None for n in df[ac.find_col(df, "名称")]]
    industries = df[ac.find_col(df, "所属行业")].dropna().value_counts()
    top = sorted(industries.items(), key=lambda kv: (-kv[1], kv[0]))[:5]
    return {"limit_up": len(df), "max_streak": None if streak.isna().all() else int(streak.max()),
            "ladder": [{"streak": int(s), "count": int((streak == s).sum()), "names": [n for n, hit in zip(names, streak == s) if hit]}
                       for s in sorted(streak[streak >= 2].unique(), reverse=True)],
            "industries": [{"industry": k, "count": int(v)} for k, v in top],
            "multi_board": int((streak >= 2).sum()), "streak_missing": int(streak.isna().sum())}


def previous_stats(df) -> dict:
    chg = ac.to_num(df[ac.find_col(df, "涨跌幅")]).dropna().tolist()
    return {"count": len(df), "avg_change": round(sum(chg) / len(chg), 2) if chg else None,
            "up_ratio": ac.pct(sum(c > 0 for c in chg), len(chg))}


def _aux(name: str, key: str, label: str, summarize, warnings: list):
    try:
        return summarize(ac.fetch(name, key=key, date=key))
    except ac.DataError as e:
        warnings.append(f"{label}{NA}：{e}")
        return None


def _sections(d: dict) -> list[tuple[str, str]]:
    def count(x) -> str:
        return NA if x is None else f"{x} 家"

    missing = d["streak_missing"]
    seal = NA if d["broken"] is None else ac.fmt_pct(d["seal_rate"])
    promo = NA if d["previous"] is None else (f"不可用（{missing} 家涨停股连板数缺失）" if missing
                                              else ac.fmt_pct(d["promotion_rate"]))
    overview = "\n".join([
        f"- 涨停：{count(d['limit_up'])}",
        f"- 炸板：{count(d['broken'])}",
        f"- 跌停：{count(d['limit_down'])}",
        f"- 封板率：{seal}（涨停 /（涨停 + 炸板））",
        f"- 最高连板：{'-' if d['max_streak'] is None else str(d['max_streak']) + ' 板'}",
        f"- 晋级率：{promo}（今日连板 ≥2 板的家数 / 昨日涨停家数）",
    ])
    ladder = ac.md_table(["连板数", "家数", "股票"],
                         [[f"{g['streak']} 板", g["count"], "、".join(n or "（名称缺失）" for n in g["names"])] for g in d["ladder"]])
    multi = sum(g["count"] for g in d["ladder"])
    rest = (f"首板 {d['limit_up'] - multi - missing} 家；另有 {missing} 家连板数缺失，无法判断是否连板。" if missing
            else "其余为首板。")
    ladder += f"\n\n只列连板数 ≥2 的股票，合计 {multi} 家；{rest}"
    inds = ac.md_table(["行业", "涨停家数", "占涨停比"],
                       [[i["industry"], i["count"], ac.fmt_pct(ac.pct(i["count"], d["limit_up"]))]
                        for i in d["industries"]])
    inds += "\n\n按涨停股的「所属行业」统计，取前 5 名。"
    p = d["previous"]
    prev = NA if p is None else "\n".join([
        f"- 昨日涨停：{p['count']} 家",
        f"- 今日平均涨跌幅：{ac.fmt_pct(p['avg_change'])}",
        f"- 今日上涨比例：{ac.fmt_pct(p['up_ratio'])}",
        f"- 晋级率：{promo}",
        "",
        "统计昨日涨停股今天的涨跌幅；平均涨跌幅和上涨比例只计入有涨跌幅数据的股票。",
    ])
    return [("概况", overview), ("连板梯队", ladder), ("行业分布", inds), ("昨日涨停今日表现", prev)]


def _main(argv: list[str] | None) -> int:
    p = ac.ArgumentParser(description="涨停 / 炸板复盘：封板率、连板梯队、行业分布、昨日涨停今日表现")
    p.add_argument("--date", type=ac.parse_date, help="交易日 YYYYMMDD，默认为不晚于今天的最近一个交易日")
    p.add_argument("--output-dir", default="reports", help="报告目录，默认 reports")
    args = p.parse_args(argv)

    day = args.date or ac.latest_trade_date(ac.today_cn())
    key = f"{day:%Y%m%d}"
    try:
        pool = ac.fetch("zt_pool", key=key, date=key)
        if pool.empty:
            raise ac.DataError("数据源返回空数据：zt_pool")
    except ac.DataError as e:
        raise ac.DataError(f"{e}（{DATE_HINT}）") from e
    stats = pool_stats(pool)
    warnings = []
    broken = _aux("zt_broken", key, "炸板池", len, warnings)
    limit_down = _aux("zt_down", key, "跌停池", len, warnings)
    previous = _aux("zt_previous", key, "昨日涨停池", previous_stats, warnings)
    if stats["streak_missing"]:  # 缺失的可能是连板股，≥2 板家数不精确，晋级率不能照算
        warnings.append(f"{stats['streak_missing']} 家涨停股的连板数缺失或无效，未计入连板梯队，晋级率记为不可用")
    data = {"date": day, "limit_up": stats["limit_up"], "broken": broken, "limit_down": limit_down,
            "seal_rate": None if broken is None else ac.pct(stats["limit_up"], stats["limit_up"] + broken),
            "max_streak": stats["max_streak"], "streak_missing": stats["streak_missing"], "ladder": stats["ladder"],
            "industries": stats["industries"], "previous": previous,
            "promotion_rate": None if previous is None or stats["streak_missing"]
            else ac.pct(stats["multi_board"], previous["count"])}
    ac.emit(SKILL, "涨停复盘", _sections(data), data, as_of=day, params=vars(args), output_dir=args.output_dir,
            warnings=warnings)
    return 0


def main(argv: list[str] | None = None) -> int:
    return ac.run(_main, argv)


if __name__ == "__main__":
    sys.exit(main())
