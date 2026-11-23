"""确定性合成 tests/fixtures/demo/ 下的演示 fixture（只用标准库，列名与 AKShare 一致，数值为演示值）。

用法：python tools/make_demo_fixtures.py
每个 builder 使用自己的固定随机种子，新增 builder 不会改变已有文件。
"""

import csv
import random
import sys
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


BUILDERS = [build_market]


def main(out: Path = DEMO) -> int:
    for build in BUILDERS:
        build(out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
