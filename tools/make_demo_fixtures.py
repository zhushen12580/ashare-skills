"""确定性合成 tests/fixtures/demo/ 下的演示 fixture（只用标准库，列名与 AKShare 一致，数值为演示值）。

用法：python tools/make_demo_fixtures.py
每个 builder 使用自己的固定随机种子，新增 builder 不会改变已有文件。
"""

import csv
import random
import sys
from datetime import date, timedelta
from pathlib import Path

DEMO = Path(__file__).resolve().parents[1] / "tests" / "fixtures" / "demo"


def write_csv(out: Path, filename: str, columns: list[str], rows: list[dict]) -> None:
    out.mkdir(parents=True, exist_ok=True)
    with open(out / filename, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, columns, restval="", lineterminator="\n")
        w.writeheader()
        w.writerows(rows)


def _f(x: float, nd: int = 2) -> str:
    return f"{round(x, nd) + 0.0:.{nd}f}"  # + 0.0 避免出现 "-0.00"


# ---------- 大盘：a_spot（stock_zh_a_spot_em）与 index_spot（stock_zh_index_spot_em） ----------

SPOT_COLUMNS = ["序号", "代码", "名称", "最新价", "涨跌幅", "涨跌额", "成交量", "成交额", "振幅", "最高", "最低",
                "今开", "昨收", "量比", "换手率", "市盈率-动态", "市净率", "总市值", "流通市值", "涨速", "5分钟涨跌",
                "60日涨跌幅", "年初至今涨跌幅"]
# 代码, 名称, 最新价, 涨跌幅, 市盈率-动态, 总市值（元）；None 表示停牌 / 缺失
SPOT_FIXED = [
    ("600519", "贵州茅台", 1500.00, 0.50, 22.50, 1884000000000),
    ("000858", "五粮液", 130.00, -0.30, 15.00, 505000000000),
    ("000001", "平安银行", 11.00, -3.00, 5.00, 213000000000),
    ("600000", "浦发银行", 8.00, 5.00, 6.00, 235000000000),
    ("601988", "中国银行", 5.00, 0.00, 6.50, 1470000000000),
    ("600036", "招商银行", 40.00, 3.00, 7.00, 1000000000000),
    ("600015", "华夏银行", 7.00, -5.00, 4.50, 111000000000),
    ("601398", "工商银行", 6.00, 7.00, 6.00, 2140000000000),
    ("600010", "包钢股份", 2.00, -7.00, -50.00, 90000000000),
    ("600050", "中国联通", 5.00, 0.00, 20.00, 160000000000),
    ("600234", "*ST演示", 3.00, 5.03, 12.00, 6000000000),
    ("600087", "退市演示", 1.00, -10.00, 8.00, 5500000000),
    ("603999", "小盘演示", 10.00, 1.00, 10.00, 3000000000),
    ("000002", "万科A", None, None, None, 100000000000),
    ("688981", "中芯国际", 50.00, 2.00, 80.00, 400000000000),
    ("300750", "宁德时代", 200.00, 1.50, 25.00, 900000000000),
]
# 生成行的代码段：(起, 止), 行数；合计 284
CODE_RANGES = [((600001, 606000), 130), ((1, 3000), 60), ((300001, 301600), 50), ((688001, 689000), 26),
               ((830000, 840000), 9), ((920000, 921000), 9)]
# 9 个分布档内可取的涨跌幅范围（端点都在档内）
BUCKET_RANGES = [(-10, -7), (-6.99, -5), (-4.99, -3), (-2.99, -0.01), (0, 0), (0.01, 2.99), (3, 4.99),
                 (5, 6.99), (7, 10)]


def _spot_row(rng: random.Random, code: str, name: str, price, chg, pe, mv: float) -> dict:
    float_mv = mv * rng.uniform(0.6, 1)
    row = {"代码": code, "名称": name, "总市值": round(mv), "流通市值": round(float_mv),
           "市盈率-动态": "" if pe is None else pe if isinstance(pe, str) else _f(pe),
           "市净率": _f(rng.uniform(0.5, 8)), "60日涨跌幅": _f(rng.uniform(-25, 35)),
           "年初至今涨跌幅": _f(rng.uniform(-30, 60))}
    if price is None:  # 停牌：行情类字段留空，只保留昨收
        return {**row, "昨收": _f(rng.uniform(3, 60))}
    prev = price / (1 + chg / 100)
    open_ = prev * (1 + rng.uniform(-1, 1) / 100)
    high = max(price, open_) * (1 + rng.uniform(0, 1.5) / 100)
    low = min(price, open_) * (1 - rng.uniform(0, 1.5) / 100)
    turnover_rate = rng.uniform(0.3, 8)
    amount = float_mv * turnover_rate / 100
    return {**row, "最新价": _f(price), "涨跌幅": _f(chg), "涨跌额": _f(price - prev),
            "成交量": round(amount / price / 100), "成交额": round(amount), "振幅": _f((high - low) / prev * 100),
            "最高": _f(high), "最低": _f(low), "今开": _f(open_), "昨收": _f(prev),
            "量比": _f(rng.uniform(0.5, 2.5)), "换手率": _f(turnover_rate),
            "涨速": _f(rng.uniform(-0.5, 0.5)), "5分钟涨跌": _f(rng.uniform(-0.8, 0.8))}


def a_spot_rows() -> list[dict]:
    """300 行全市场快照：前 16 行为 SPOT_FIXED，其余 284 行为生成行（结果确定）。"""
    rng = random.Random(20261120)
    rows = [_spot_row(rng, *r) for r in SPOT_FIXED]
    taken = {r[0] for r in SPOT_FIXED}
    codes = []
    for (lo, hi), n in CODE_RANGES:
        codes += rng.sample([c for c in (f"{i:06d}" for i in range(lo, hi)) if c not in taken], n)
    rng.shuffle(codes)
    # 下标 0-4 停牌；5-9 涨跌幅 0.00；10-36 每档 3 行；37-41 市盈率为 "-"；42-43 名称含 ST；
    # 44-123 为高股息候选（市值 60-2000 亿元、市盈率为正、价格 3-60 元）
    for i, code in enumerate(codes):
        name = f"{'ST' if i in (42, 43) else ''}演示股份{i + 1:03d}"
        if i < 5:
            price = chg = None
        else:
            if i < 10:
                chg = 0.0
            elif i < 37:
                chg = round(rng.uniform(*BUCKET_RANGES[(i - 10) % 9]), 2)
            else:
                chg = max(-10.0, min(10.0, round(rng.gauss(0.4, 2.6), 2)))
            price = rng.uniform(3, 60) if 44 <= i < 124 else rng.uniform(2, 120)
        if 44 <= i < 124:
            pe, mv = rng.uniform(5, 40), rng.uniform(6e9, 2e11)
        else:
            lo, hi = rng.choice([(2e9, 6e9), (6e9, 5e10), (5e10, 3e11), (3e11, 2e12)])
            pe, mv = ("-" if 37 <= i < 42 else rng.uniform(-30, 120)), rng.uniform(lo, hi)
        rows.append(_spot_row(rng, code, name, price, chg, pe, mv))
    return [{"序号": n, **r} for n, r in enumerate(rows, 1)]


INDEX_COLUMNS = ["序号", "代码", "名称", "最新价", "涨跌幅", "涨跌额", "成交量", "成交额", "振幅", "最高", "最低",
                 "今开", "昨收", "量比"]
INDEXES = [("000001", "上证指数", 3925.36, 0.62), ("399001", "深证成指", 13158.27, 0.85),
           ("399006", "创业板指", 3102.54, 1.21), ("000300", "沪深300", 4628.19, 0.48),
           ("000688", "科创50", 1385.66, 1.57), ("000016", "上证50", 3021.47, 0.31),
           ("000905", "中证500", 7318.92, 0.94), ("000852", "中证1000", 7652.08, 1.12),
           ("399005", "中小100", 8211.35, 0.77), ("899050", "北证50", 1452.83, -0.46)]


def build_market(out: Path) -> None:
    write_csv(out, "a_spot.csv", SPOT_COLUMNS, a_spot_rows())
    rng = random.Random(1120)
    rows = []
    for n, (code, name, close, chg) in enumerate(INDEXES, 1):
        prev = close / (1 + chg / 100)
        open_ = prev * (1 + rng.uniform(-0.3, 0.3) / 100)
        high = max(close, open_) * (1 + rng.uniform(0, 0.6) / 100)
        low = min(close, open_) * (1 - rng.uniform(0, 0.6) / 100)
        amount = rng.uniform(1e10, 6e11)
        rows.append({"序号": n, "代码": code, "名称": name, "最新价": _f(close), "涨跌幅": _f(chg),
                     "涨跌额": _f(close - prev), "成交量": round(amount / close / 10), "成交额": round(amount),
                     "振幅": _f((high - low) / prev * 100), "最高": _f(high), "最低": _f(low), "今开": _f(open_),
                     "昨收": _f(prev), "量比": _f(rng.uniform(0.7, 1.5))})
    write_csv(out, "index_spot.csv", INDEX_COLUMNS, rows)


# ---------- 交易日历：trade_calendar（tool_trade_date_hist_sina） ----------

# 2025-10 至 2026 年的休市日：按往年惯例推定的近似值，不是交易所正式公告
HOLIDAYS = ({date(2025, 10, d) for d in range(1, 9)} | {date(2026, 2, d) for d in range(16, 21)}
            | {date(2026, 5, d) for d in range(1, 6)} | {date(2026, 10, d) for d in range(1, 9)}
            | {date(2026, 1, 1), date(2026, 4, 6), date(2026, 6, 19), date(2026, 9, 25)})


def trade_days(start: date, end: date) -> list[date]:
    """[start, end] 内的工作日，去掉 HOLIDAYS。"""
    days = (start + timedelta(n) for n in range((end - start).days + 1))
    return [d for d in days if d.weekday() < 5 and d not in HOLIDAYS]


def build_calendar(out: Path) -> None:
    write_csv(out, "trade_calendar.csv", ["trade_date"],
              [{"trade_date": d.isoformat()} for d in trade_days(date(2025, 9, 1), date(2026, 12, 31))])


# ---------- 涨停复盘：stock_zt_pool_em / _zbgc_em / _dtgc_em / _previous_em，交易日 2026-11-20 ----------

ZT_POOL_COLUMNS = ["序号", "代码", "名称", "涨跌幅", "最新价", "成交额", "流通市值", "总市值", "换手率", "封板资金",
                   "首次封板时间", "最后封板时间", "炸板次数", "涨停统计", "连板数", "所属行业"]
ZT_BROKEN_COLUMNS = ["序号", "代码", "名称", "涨跌幅", "最新价", "涨停价", "成交额", "流通市值", "总市值", "换手率",
                     "涨速", "首次封板时间", "炸板次数", "涨停统计", "振幅", "所属行业"]
ZT_DOWN_COLUMNS = ["序号", "代码", "名称", "涨跌幅", "最新价", "成交额", "流通市值", "总市值", "动态市盈率", "换手率",
                   "封单资金", "最后封板时间", "板上成交额", "连续跌停", "开板次数", "所属行业"]
ZT_PREVIOUS_COLUMNS = ["序号", "代码", "名称", "涨跌幅", "最新价", "涨停价", "成交额", "流通市值", "总市值", "换手率",
                       "涨速", "振幅", "昨日封板时间", "昨日连板数", "涨停统计", "所属行业"]
ZT_STREAKS = {5: 1, 4: 2, 3: 4, 2: 8, 1: 30}  # 连板数: 家数
ZT_INDUSTRIES = {"半导体": 12, "汽车零部件": 9, "通信设备": 7, "软件开发": 6, "电力": 4, "化学制品": 3,
                 "光伏设备": 2, "医疗器械": 2}
OTHER_INDUSTRIES = ["银行", "证券", "白酒", "中药", "游戏", "消费电子", "煤炭开采", "房地产开发"]


def _limit(code: str) -> int:
    return 20 if code.startswith(("30", "68")) else 10  # 创业板 / 科创板 20%，主板 10%


def _hms(rng: random.Random, after: int = 0) -> tuple[str, int]:
    """交易时段内的随机时刻（HHMMSS），不早于 after 秒。"""
    lo, hi = rng.choice([(9 * 3600 + 1500, 11 * 3600 + 1800), (13 * 3600, 14 * 3600 + 3420)])
    t = max(after, rng.randint(lo, hi))
    return f"{t // 3600:02d}{t // 60 % 60:02d}{t % 60:02d}", t


def _zt_base(rng: random.Random, code: str, name: str, chg: float, price: float, industry: str) -> dict:
    float_mv = rng.uniform(2e9, 8e10)
    rate = rng.uniform(1, 25)
    return {"代码": code, "名称": name, "涨跌幅": _f(chg), "最新价": _f(price), "成交额": round(float_mv * rate / 100),
            "流通市值": round(float_mv), "总市值": round(float_mv * rng.uniform(1, 1.6)), "换手率": _f(rate),
            "所属行业": industry}


def build_limit_up(out: Path) -> None:
    rng = random.Random(20261121)
    taken = {r[0] for r in SPOT_FIXED}
    main_board = rng.sample([c for c in (f"{i:06d}" for i in [*range(600001, 606000), *range(1, 3000)])
                             if c not in taken], 89)
    growth = rng.sample([f"{i:06d}" for i in [*range(300001, 301600), *range(688001, 689000)]], 12)
    ladder_codes, first_codes = main_board[:15], main_board[15:37] + growth[:8]
    rng.shuffle(first_codes)
    industries = [i for i, n in ZT_INDUSTRIES.items() for _ in range(n)]
    rng.shuffle(industries)

    # 涨停池：连板（≥2 板）用主板代码，首板混有 20% 涨跌幅的创业板 / 科创板
    pool, ladder = [], []
    for n, (streak, industry) in enumerate(zip([s for s, k in ZT_STREAKS.items() for _ in range(k)], industries)):
        code = ladder_codes.pop() if streak > 1 else first_codes.pop()
        chg, price = _limit(code) - rng.uniform(0, 0.1), rng.uniform(3, 60)
        first, t = _hms(rng)
        opened = rng.choice([0, 0, 0, 1, 2])
        row = {**_zt_base(rng, code, f"涨停演示{n + 1:02d}", chg, price, industry),
               "封板资金": round(rng.uniform(2e7, 1.5e9)), "首次封板时间": first,
               "最后封板时间": _hms(rng, t)[0] if opened else first, "炸板次数": opened,
               "涨停统计": f"{streak}/{streak}", "连板数": streak}
        pool.append(row)
        if streak > 1:
            ladder.append((row, streak))
    rng.shuffle(pool)
    write_csv(out, "zt_pool__20261120.csv", ZT_POOL_COLUMNS, [{"序号": n, **r} for n, r in enumerate(pool, 1)])

    other_industries = list(ZT_INDUSTRIES) + OTHER_INDUSTRIES
    broken = []
    for n, code in enumerate(main_board[37:48] + growth[8:], 1):
        chg, price = rng.uniform(-3, _limit(code) - 0.5), rng.uniform(3, 60)
        broken.append({**_zt_base(rng, code, f"炸板演示{n:02d}", chg, price, rng.choice(other_industries)),
                       "序号": n, "涨停价": _f(price / (1 + chg / 100) * (1 + _limit(code) / 100)),
                       "涨速": _f(rng.uniform(-1, 1)), "首次封板时间": _hms(rng)[0], "炸板次数": rng.randint(1, 6),
                       "涨停统计": "1/1", "振幅": _f(rng.uniform(5, 18))})
    write_csv(out, "zt_broken__20261120.csv", ZT_BROKEN_COLUMNS, broken)

    down = []
    for n, code in enumerate(main_board[48:54], 1):
        row = _zt_base(rng, code, f"跌停演示{n:02d}", -10 + rng.uniform(0, 0.1), rng.uniform(2, 30),
                       rng.choice(other_industries))
        down.append({**row, "序号": n, "动态市盈率": _f(rng.uniform(-60, 80)), "封单资金": round(rng.uniform(1e7, 5e8)),
                     "最后封板时间": _hms(rng)[0], "板上成交额": round(row["成交额"] * rng.uniform(0.2, 0.8)),
                     "连续跌停": rng.choice([1, 1, 1, 2, 3]), "开板次数": rng.choice([0, 0, 1, 2])})
    write_csv(out, "zt_down__20261120.csv", ZT_DOWN_COLUMNS, down)

    # 昨日涨停池：今日连板的 15 家（今日再次涨停）+ 35 家其他主板股（18 涨、2 平、15 跌）
    previous = [{**{k: row[k] for k in ("代码", "名称", "涨跌幅", "最新价", "成交额", "流通市值", "总市值", "换手率",
                                        "所属行业")},
                 "涨停价": row["最新价"], "昨日连板数": streak - 1, "涨停统计": f"{streak - 1}/{streak - 1}"}
                for row, streak in ladder]
    changes = [rng.uniform(0.01, 9.9) for _ in range(18)] + [0.0] * 2 + [rng.uniform(-10, -0.01) for _ in range(15)]
    for n, (code, chg) in enumerate(zip(main_board[54:], changes), 1):
        price, streak = rng.uniform(3, 60), rng.choice([1, 1, 1, 2])
        previous.append({**_zt_base(rng, code, f"昨涨演示{n:02d}", chg, price, rng.choice(other_industries)),
                         "涨停价": _f(price / (1 + chg / 100) * 1.1), "昨日连板数": streak,
                         "涨停统计": f"{streak}/{streak}"})
    for row in previous:
        row.update({"涨速": _f(rng.uniform(-1, 1)), "振幅": _f(rng.uniform(2, 15)), "昨日封板时间": _hms(rng)[0]})
    rng.shuffle(previous)
    write_csv(out, "zt_previous__20261120.csv", ZT_PREVIOUS_COLUMNS,
              [{"序号": n, **r} for n, r in enumerate(previous, 1)])


# ---------- 板块轮动：sector_flow_rank（stock_sector_fund_flow_rank），今日 / 5日 / 10日 ----------

SECTOR_NAMES = {
    "industry": ["银行", "证券", "保险", "半导体", "消费电子", "通信设备", "软件开发", "计算机设备", "光伏设备", "电池",
                 "电力行业", "煤炭行业", "石油行业", "钢铁行业", "有色金属", "化学制品", "化学原料", "汽车整车",
                 "汽车零部件", "工程机械", "专用设备", "通用设备", "电网设备", "航天航空", "船舶制造", "房地产开发",
                 "工程建设", "水泥建材", "酿酒行业", "食品饮料", "家电行业", "纺织服装", "医疗器械", "化学制药", "中药",
                 "生物制品", "医疗服务", "游戏", "文化传媒", "物流行业"],
    "concept": ["人工智能", "机器人概念", "算力概念", "数据中心", "东数西算", "芯片概念", "存储芯片", "光刻机",
                "第三代半导体", "华为概念", "鸿蒙概念", "信创", "数据要素", "云计算", "网络安全", "低空经济", "无人驾驶",
                "新能源车", "固态电池", "钠离子电池", "储能", "氢能源", "光伏概念", "风能", "核电", "特高压",
                "卫星互联网", "6G概念", "量子通信", "元宇宙", "虚拟现实", "短剧游戏", "创新药", "减肥药", "医疗美容",
                "预制菜", "跨境电商", "一带一路", "国企改革", "中特估"],
}
SECTOR_FLOWS = ["主力", "超大单", "大单", "中单", "小单"]
SECTOR_PERIODS = [("today", "今日", 1), ("5d", "5日", 5), ("10d", "10日", 10)]  # slug, 列名前缀, 成交额倍数
SECTOR_NO_FLOW = 19  # 第 20 个名称：今日主力净流入-净额为 "-"，今日涨幅最大


def _sector_row(rng: random.Random, p: str, name: str, chg: float, days: int) -> dict:
    amount = rng.uniform(5e9, 8e10) * days
    main = amount * rng.uniform(-8, 8) / 100
    huge = main * rng.uniform(0.4, 0.8)
    mid = -main * rng.uniform(0.3, 0.7)
    flows = dict(zip(SECTOR_FLOWS, [main, huge, main - huge, mid, -main - mid]))
    row = {"名称": name, f"{p}涨跌幅": _f(chg), f"{p}主力净流入最大股": f"演示股份{rng.randint(1, 300):03d}"}
    for k, v in flows.items():
        row.update({f"{p}{k}净流入-净额": round(v), f"{p}{k}净流入-净占比": _f(v / amount * 100)})
    return row


def build_sector(out: Path) -> None:
    rng = random.Random(20261122)
    for kind, names in SECTOR_NAMES.items():
        # 近 5 日涨跌幅 r5、再往前 5 日涨跌幅 prior；10日涨跌幅按两段复利合成
        r5 = {n: rng.uniform(-8, 10) for n in [*names, "五日独有板块", "十日独有板块"]}
        prior = {n: rng.uniform(-8, 8) for n in r5}
        changes = {  # 5日表为第 1-39 个名称 + 五日独有板块，10日表为第 2-40 个 + 十日独有板块
            "today": {n: 6.5 if i == SECTOR_NO_FLOW else rng.uniform(-4, 4) for i, n in enumerate(names)},
            "5d": {n: r5[n] for n in [*names[:39], "五日独有板块"]},
            "10d": {n: ((1 + r5[n] / 100) * (1 + prior[n] / 100) - 1) * 100 for n in [*names[1:], "十日独有板块"]},
        }
        for slug, p, days in SECTOR_PERIODS:
            rows = [_sector_row(rng, p, n, chg, days) for n, chg in changes[slug].items()]
            if slug == "today":
                rows[SECTOR_NO_FLOW][f"{p}主力净流入-净额"] = "-"
            rows.sort(key=lambda r: r[f"{p}主力净流入-净额"] if r[f"{p}主力净流入-净额"] != "-" else -1e20,
                      reverse=True)  # 数据源按主力净流入排序，缺失值在最后
            columns = ["序号", "名称", f"{p}涨跌幅",
                       *(f"{p}{k}净流入-{m}" for k in SECTOR_FLOWS for m in ("净额", "净占比")), f"{p}主力净流入最大股"]
            write_csv(out, f"sector_flow_rank__{kind}-{slug}.csv", columns,
                      [{"序号": n, **r} for n, r in enumerate(rows, 1)])


# ---------- 沪深港通：hsgt_hist（stock_hsgt_hist_em）与 hsgt_summary（stock_hsgt_fund_flow_summary_em） ----------

HSGT_COLUMNS = ["日期", "当日成交净买额", "买入成交额", "卖出成交额", "历史累计净买额", "当日资金流入", "当日余额", "持股市值",
                "领涨股", "领涨股-涨跌幅", "{i}", "{i}-涨跌幅", "领涨股-代码"]
HSGT_LEADERS = {"south": [("腾讯控股", "00700"), ("美团-W", "03690"), ("小米集团-W", "01810"), ("阿里巴巴-W", "09988"),
                          ("中芯国际", "00981"), ("比亚迪股份", "01211")],
                "north": [("贵州茅台", "600519"), ("宁德时代", "300750"), ("中芯国际", "688981"), ("招商银行", "600036"),
                          ("五粮液", "000858"), ("工商银行", "601398")]}
HSGT_INDEX = {"south": ("恒生指数", 26318.42, 0.73), "north": ("沪深300", 4628.19, 0.48)}  # 11-20 收盘与涨跌幅
SUMMARY_COLUMNS = ["交易日", "类型", "板块", "资金方向", "交易状态", "成交净买额", "资金净流入", "当日资金余额", "上涨数",
                   "持平数", "下跌数", "相关指数", "指数涨跌幅"]


def build_connect(out: Path) -> None:
    rng = random.Random(20261123)
    days = trade_days(date(2026, 1, 1), date(2026, 11, 20))[-40:][::-1]  # 倒序写入，检验脚本会先排序
    south_net = {}
    for side in ("south", "north"):
        index, close, chg = HSGT_INDEX[side]
        cum, quota, rows = (45210.36, 840, []) if side == "south" else (18725.51, 1040, [])  # 北向累计值停在规则调整前
        for i, d in enumerate(days):
            net = rng.uniform(5, 90) if i < 3 else -rng.uniform(5, 60) if i == 3 else rng.uniform(-70, 110)
            buy = rng.uniform(450, 950)
            inflow = rng.uniform(-20, 120)
            leader, code = rng.choice(HSGT_LEADERS[side])
            row = {"日期": d.isoformat(), "当日资金流入": _f(inflow), "当日余额": _f(quota - inflow),
                   "持股市值": round(rng.uniform(4.2e12, 4.8e12)), "领涨股": leader, "领涨股-涨跌幅": _f(rng.uniform(1, 12)),
                   index: _f(close), f"{index}-涨跌幅": _f(chg), "领涨股-代码": code}
            if side == "south":  # 北向：2024-08-19 起不披露成交净买额与买卖成交额，三列为空
                south_net[d] = round(net, 2)
                row.update({"当日成交净买额": _f(net), "买入成交额": _f(buy), "卖出成交额": _f(buy - net),
                            "历史累计净买额": _f(cum)})
                cum -= net
            else:
                row["历史累计净买额"] = _f(cum)
            rows.append(row)
            close, chg = close / (1 + chg / 100), rng.uniform(-2, 2)
        write_csv(out, f"hsgt_hist__{side}.csv", [c.format(i=index) for c in HSGT_COLUMNS], rows)

    # 当日概况：南向两条通道的成交净买额之和等于南向 2026-11-20 的当日成交净买额；北向两行为空
    day = days[0]
    sh = round(south_net[day] * 0.6, 2)
    channels = [("沪港通", "沪股通", "北向", None, "上证指数", 0.62), ("深港通", "深股通", "北向", None, "深证成指", 0.85),
                ("沪港通", "港股通(沪)", "南向", sh, "恒生指数", 0.73),
                ("深港通", "港股通(深)", "南向", south_net[day] - sh, "恒生指数", 0.73)]
    rows = []
    for kind, board, direction, net, index, chg in channels:
        up, flat = rng.randint(300, 900), rng.randint(20, 120)
        rows.append({"交易日": day.isoformat(), "类型": kind, "板块": board, "资金方向": direction, "交易状态": "收盘",
                     "成交净买额": "" if net is None else _f(net),
                     "资金净流入": "" if net is None else _f(net * rng.uniform(0.8, 1.2)),
                     "当日资金余额": _f(rng.uniform(380, 520)), "上涨数": up, "持平数": flat,
                     "下跌数": rng.randint(200, 1500 - up - flat), "相关指数": index, "指数涨跌幅": _f(chg)})
    write_csv(out, "hsgt_summary.csv", SUMMARY_COLUMNS, rows)


# ---------- 技术面：a_hist（stock_zh_a_hist，前复权日线）与 hk_hist（stock_hk_hist） ----------

A_HIST_COLUMNS = ["日期", "股票代码", "开盘", "收盘", "最高", "最低", "成交量", "成交额", "振幅", "涨跌幅", "涨跌额", "换手率"]
HK_HIST_COLUMNS = [c for c in A_HIST_COLUMNS if c != "股票代码"]
# 文件名, 代码（A 股才写入股票代码列）, 中枢价, 价格位数, 成交量范围, 每单位成交量的股数, 总股本
HIST_SPECS = [("a_hist__600519.csv", "600519", 1500, 2, (18000, 60000), 100, 1.256e9),  # 成交量单位：手
              ("hk_hist__00700.csv", None, 600, 3, (9e6, 3e7), 1, 9.2e9)]  # 成交量单位：股


def build_hist(out: Path) -> None:
    rng = random.Random(20261124)
    days = trade_days(date(2025, 9, 1), date(2026, 11, 20))
    for filename, code, base, nd, (vmin, vmax), unit, shares in HIST_SPECS:
        prev, rows = float(base), []
        for d in days:  # 围绕中枢价的均值回归随机游走；先取整开盘 / 收盘，保证最高 ≥ max、最低 ≤ min
            close = round(prev * (1 + rng.gauss(0, 0.013) + 0.04 * (base - prev) / base), nd)
            open_ = round(prev * (1 + rng.gauss(0, 0.005)), nd)
            high = round(max(open_, close) * (1 + rng.uniform(0, 0.012)), nd)
            low = round(min(open_, close) * (1 - rng.uniform(0, 0.012)), nd)
            vol = round(rng.uniform(vmin, vmax))
            row = {"日期": d.isoformat(), "开盘": _f(open_, nd), "收盘": _f(close, nd), "最高": _f(high, nd),
                   "最低": _f(low, nd), "成交量": vol, "成交额": round(vol * unit * (high + low) / 2),
                   "振幅": _f((high - low) / prev * 100), "涨跌幅": _f((close / prev - 1) * 100),
                   "涨跌额": _f(close - prev, nd), "换手率": _f(vol * unit / shares * 100)}
            if code:
                row["股票代码"] = code
            rows.append(row)
            prev = close
        write_csv(out, filename, A_HIST_COLUMNS if code else HK_HIST_COLUMNS, rows)


# ---------- 股息筛选：dividend_plan（stock_fhps_em），报告期 20251231 / 20260630 ----------

FHPS_COLUMNS = ["代码", "名称", "送转股份-送转总比例", "送转股份-送转比例", "送转股份-转股比例", "现金分红-现金分红比例",
                "现金分红-股息率", "每股收益", "每股净资产", "每股公积金", "每股未分配利润", "净利润同比增长", "总股本",
                "预案公告日", "股权登记日", "除权除息日", "方案进度", "最新公告日期"]
# 代码, 报告期, 每 10 股派现（元）, 每股收益（None 为随机）, 方案进度（None 为随机）
DIVIDEND_FIXED = [("601988", "20251231", 1.30, 0.75, None), ("601988", "20260630", 1.10, None, None),
                  ("600015", "20251231", 5.00, None, "股东大会否决"), ("600015", "20260630", 1.50, None, None),
                  ("600234", "20251231", 3.00, None, None), ("600087", "20251231", 1.00, None, None),
                  ("600010", "20251231", 1.00, None, None), ("603999", "20251231", 5.00, None, None),
                  ("600050", "20251231", 2.00, 0.15, None)]
# 报告期: (预案公告日起点, 预案公告日跨度天数, 股权登记日所在区间)
DIVIDEND_DATES = {"20251231": (date(2026, 3, 15), 44, (date(2026, 6, 1), date(2026, 7, 31))),
                  "20260630": (date(2026, 8, 10), 20, (date(2026, 9, 15), date(2026, 11, 13)))}


def _fhps_row(rng: random.Random, spot: dict, period: str, ratio: float, eps, progress) -> dict:
    price = float(spot["最新价"])
    eps = ratio / 10 / rng.uniform(0.3, 0.9) if eps is None else eps  # 派息率 30%-90%
    progress = progress or rng.choice(["实施分配", "实施分配", "董事会预案"])
    plan_start, span, (reg_lo, reg_hi) = DIVIDEND_DATES[period]
    announced = plan_start + timedelta(rng.randint(0, span))
    row = {"代码": spot["代码"], "名称": spot["名称"], "现金分红-现金分红比例": _f(ratio),
           "现金分红-股息率": _f(ratio / 10 / price * rng.uniform(0.9, 1.1), 6), "每股收益": _f(eps, 4),
           "每股净资产": _f(rng.uniform(2, 12), 4), "每股公积金": _f(rng.uniform(0.1, 5), 4),
           "每股未分配利润": _f(rng.uniform(0.2, 8), 4), "净利润同比增长": _f(rng.uniform(-30, 40), 4),
           "总股本": round(float(spot["总市值"]) / price), "预案公告日": announced.isoformat(), "方案进度": progress,
           "最新公告日期": announced.isoformat()}
    if rng.random() < 0.1:  # 少数方案带送转
        give, convert = rng.choice([0, 1]), rng.choice([2, 3, 4])
        row.update({"送转股份-送转总比例": give + convert, "送转股份-送转比例": give or "", "送转股份-转股比例": convert})
    if progress == "实施分配":  # 除权除息日为股权登记日的下一个交易日
        days = trade_days(reg_lo, reg_hi)
        i = rng.randrange(len(days) - 1)
        row.update({"股权登记日": days[i].isoformat(), "除权除息日": days[i + 1].isoformat(),
                    "最新公告日期": (days[i] - timedelta(3)).isoformat()})
    return row


def build_dividend(out: Path) -> None:
    rng = random.Random(20261125)
    spot = a_spot_rows()
    by_code, n = {r["代码"]: r for r in spot}, len(SPOT_FIXED)
    rows = {p: [] for p in DIVIDEND_DATES}
    for code, period, ratio, eps, progress in DIVIDEND_FIXED:
        rows[period].append(_fhps_row(rng, by_code[code], period, ratio, eps, progress))
    # 高股息候选（a_spot_rows 生成行下标 44-123）：两期合计股息率 1.5%-7.5%，其中 48 只有中报分红
    candidates = spot[n + 44:n + 124]
    interim = {r["代码"] for r in rng.sample(candidates, 48)}
    for r in candidates:
        total = rng.uniform(1.5, 7.5) / 100 * float(r["最新价"]) * 10  # 两期每 10 股派现合计
        share = rng.uniform(0.55, 0.75) if r["代码"] in interim else 1
        rows["20251231"].append(_fhps_row(rng, r, "20251231", round(total * share, 2), None, None))
        if r["代码"] in interim:
            rows["20260630"].append(_fhps_row(rng, r, "20260630", round(total * (1 - share), 2), None, None))
    # 其他 33 只（不含停牌股）：只有年报分红，股息率 0.2%-2.5%
    for r in rng.sample(spot[n + 5:n + 44] + spot[n + 124:], 33):
        ratio = round(rng.uniform(0.2, 2.5) / 100 * float(r["最新价"]) * 10, 2)
        rows["20251231"].append(_fhps_row(rng, r, "20251231", ratio, None, None))
    for period, items in rows.items():
        rng.shuffle(items)
        write_csv(out, f"dividend_plan__{period}.csv", FHPS_COLUMNS, items)


# ---------- 财报日历：report_schedule（stock_yysj_em）与 earnings_forecast（stock_yjyg_em），报告期 20260930 ----------

SCHEDULE_DATES = ["首次预约时间", "一次变更日期", "二次变更日期", "三次变更日期"]
YYSJ_COLUMNS = ["序号", "股票代码", "股票简称", *SCHEDULE_DATES, "实际披露时间"]
YJYG_COLUMNS = ["序号", "股票代码", "股票简称", "预测指标", "业绩变动", "预测数值", "业绩变动幅度", "业绩变动原因", "预告类型",
                "上年同期值", "公告日期"]
SCHEDULE_RECORDED = date(2026, 10, 22)  # 模拟录制日：计划日不晚于这一天的公司已有实际披露时间
# 预告类型: (家数, 业绩变动幅度范围, 上年同期为亏损)
FORECAST_TYPES = {"预增": (14, (50, 300), False), "略增": (8, (10, 50), False), "扭亏": (7, (100, 250), True),
                  "续盈": (4, (-10, 30), False), "预减": (8, (-90, -50), False), "略减": (6, (-50, -10), False),
                  "首亏": (6, (-300, -100), False), "续亏": (5, (-80, 50), True), "不确定": (1, (-30, 30), False)}
FORECAST_REASONS = ["主营产品销量增长，毛利率提升", "原材料价格回落，成本下降", "市场需求下滑，产品价格下跌",
                    "计提资产减值准备", "非经常性损益影响", "新产能投产，规模效应显现"]
NET_PROFIT, DEDUCTED = "归属于上市公司股东的净利润", "扣除非经常性损益后的净利润"


def _forecast_row(rng: random.Random, spot: dict, ftype: str, chg, indicator: str, notice: str) -> dict:
    """chg 为 None 时业绩变动幅度和预测数值留空；金额单位为元。"""
    _, span, loss = FORECAST_TYPES[ftype]
    base = rng.uniform(5e7, 5e9) * (-1 if loss else 1)
    value = base + abs(base) * (rng.uniform(*span) if chg is None else chg) / 100
    move = "业绩变动幅度暂无法准确预计" if chg is None else f"预计2026年1-9月{indicator}同比变动{_f(chg)}%"
    return {"股票代码": spot["代码"], "股票简称": spot["名称"], "预测指标": indicator, "业绩变动": move,
            "预测数值": "" if chg is None else round(value), "业绩变动幅度": "" if chg is None else _f(chg),
            "业绩变动原因": rng.choice(FORECAST_REASONS), "预告类型": ftype, "上年同期值": round(base), "公告日期": notice}


def build_earnings(out: Path) -> None:
    rng = random.Random(20261126)
    spot = a_spot_rows()  # spot[0] 为 600519 贵州茅台，spot[1] 为 000858 五粮液
    days = trade_days(date(2026, 10, 10), date(2026, 10, 31))
    # 600519：计划日取一次变更日期 10-28（窗口内、尚未披露）；000858：10-15 已披露（在 10-20 起的窗口之外）
    schedule = [{"股票代码": "600519", "股票简称": "贵州茅台", "首次预约时间": "2026-10-25", "一次变更日期": "2026-10-28"},
                {"股票代码": "000858", "股票简称": "五粮液", "首次预约时间": "2026-10-15", "实际披露时间": "2026-10-15"}]
    for i, r in enumerate(rng.sample(spot[2:], 118)):
        dates = rng.sample(days, 1 + (i < 30) + (i < 8) + (i < 3))  # 22 行一次变更、5 行二次变更、3 行三次变更
        row = {"股票代码": r["代码"], "股票简称": r["名称"], **{c: d.isoformat() for c, d in zip(SCHEDULE_DATES, dates)}}
        if dates[-1] <= SCHEDULE_RECORDED:  # 已披露：多数按计划日，少数提前 1-2 个交易日
            row["实际披露时间"] = days[max(0, days.index(dates[-1]) - rng.choice([0, 0, 0, 1, 2]))].isoformat()
        schedule.append(row)
    schedule.sort(key=lambda x: x["首次预约时间"])
    write_csv(out, "report_schedule__20260930.csv", YYSJ_COLUMNS, [{"序号": n, **x} for n, x in enumerate(schedule, 1)])

    # 业绩预告：59 个代码；600519 预增、000858 略增；dup 预增两行（第二行为扣非净利润，幅度更大）；
    # 预增、不确定各有一行业绩变动幅度为空
    notices = [d.isoformat() for d in trade_days(date(2026, 9, 21), SCHEDULE_RECORDED)]
    pool = iter(rng.sample(spot[2:], 57))
    dup = next(pool)
    entries = [(spot[0], "预增", 85.0), (spot[1], "略增", 18.5), (dup, "预增", 280.0)]
    for ftype, (count, span, _) in FORECAST_TYPES.items():
        for j in range(count - sum(e[1] == ftype for e in entries)):
            empty = j == 0 and ftype in ("预增", "不确定")
            entries.append((next(pool), ftype, None if empty else round(rng.uniform(*span), 2)))
    rng.shuffle(entries)
    rows = []
    for r, ftype, chg in entries:
        rows.append(_forecast_row(rng, r, ftype, chg, NET_PROFIT, rng.choice(notices)))
        if r is dup:
            rows.append(_forecast_row(rng, r, ftype, 350.0, DEDUCTED, rows[-1]["公告日期"]))
    write_csv(out, "earnings_forecast__20260930.csv", YJYG_COLUMNS, [{"序号": n, **x} for n, x in enumerate(rows, 1)])


# ---------- ETF 估值：index_pe（stock_index_pe_lg）与 index_pb（stock_index_pb_lg），沪深300 ----------

INDEX_PE_COLUMNS = ["日期", "指数", "等权静态市盈率", "静态市盈率", "静态市盈率中位数", "等权滚动市盈率", "滚动市盈率",
                    "滚动市盈率中位数"]
INDEX_PB_COLUMNS = ["日期", "指数", "市净率", "等权市净率", "市净率中位数"]


def build_valuation(out: Path) -> None:
    """2016-11-04 起每 14 天一行至 2026-11-20（263 行）；滚动市盈率在 [9, 16] 内反射随机游走，市净率跟随 PE 落在 [1.1, 1.8]。"""
    rng = random.Random(20261127)
    first = date(2016, 11, 4)
    pe_rows, pb_rows, pe = [], [], 12.0
    for i in range((date(2026, 11, 20) - first).days // 14 + 1):
        pe += rng.gauss(0, 0.35)
        pe = 32 - pe if pe > 16 else 18 - pe if pe < 9 else pe
        static = pe * rng.uniform(1.02, 1.08)
        ew, median = pe * rng.uniform(1.6, 1.9), pe * rng.uniform(1.8, 2.2)
        pb = min(1.8, max(1.1, 1.1 + (pe - 9) / 7 * 0.7 + rng.gauss(0, 0.03)))
        day = (first + timedelta(days=14 * i)).isoformat()
        level = _f(pe * (300 + 3.5 * i * 14 / 365.25))  # 指数点位 = PE × 逐年增长的每股收益
        pe_rows.append({"日期": day, "指数": level, "等权静态市盈率": _f(ew * static / pe), "静态市盈率": _f(static),
                        "静态市盈率中位数": _f(median * static / pe), "等权滚动市盈率": _f(ew), "滚动市盈率": _f(pe),
                        "滚动市盈率中位数": _f(median)})
        pb_rows.append({"日期": day, "指数": level, "市净率": _f(pb), "等权市净率": _f(pb * rng.uniform(1.3, 1.5)),
                        "市净率中位数": _f(pb * rng.uniform(1.4, 1.7))})
    write_csv(out, "index_pe__000300.csv", INDEX_PE_COLUMNS, pe_rows)
    write_csv(out, "index_pb__000300.csv", INDEX_PB_COLUMNS, pb_rows)


BUILDERS = [build_market, build_calendar, build_limit_up, build_sector, build_connect, build_hist, build_dividend,
            build_earnings, build_valuation]


def main(out: Path = DEMO) -> int:
    for build in BUILDERS:
        build(out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
