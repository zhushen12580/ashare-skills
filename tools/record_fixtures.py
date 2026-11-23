"""维护者用：联网调用 akshare，把 tests/fixtures/demo/ 下的 fixture 录制成真实数据（每个文件裁剪到 MAX_ROWS 行）。

用法：python tools/record_fixtures.py [--out 目录] [--only 逻辑名 ...]
注意：默认直接覆盖合成的演示数据；录制后要检查测试里针对固定场景的断言。
"""

import argparse
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEMO = ROOT / "tests" / "fixtures" / "demo"
DEMO_DATE = "20261120"
MAX_ROWS = 500


def _hist(code: str) -> dict:  # 与 technical_analysis.py 的实时调用一致：截止日往前 400 个自然日、前复权
    return {"symbol": code, "period": "daily", "start_date": "20251016", "end_date": DEMO_DATE, "adjust": "qfq"}


# (逻辑名, key, kwargs)：kwargs 与各技能实时模式下传给 ac.fetch 的参数完全一致
RECORDS: list[tuple[str, str | None, dict]] = [
    ("trade_calendar", None, {}),
    ("a_spot", None, {}),
    ("index_spot", None, {}),
    *((("sector_flow_rank", f"{t}-{slug}", {"indicator": period, "sector_type": sector_type})
       for t, sector_type in (("industry", "行业资金流"), ("concept", "概念资金流"))
       for slug, period in (("today", "今日"), ("5d", "5日"), ("10d", "10日")))),
    ("hsgt_hist", "south", {"symbol": "南向资金"}),
    ("hsgt_hist", "north", {"symbol": "北向资金"}),
    ("hsgt_summary", None, {}),
    *((name, DEMO_DATE, {"date": DEMO_DATE}) for name in ("zt_pool", "zt_broken", "zt_down", "zt_previous")),
    ("a_hist", "600519", _hist("600519")),
    ("hk_hist", "00700", _hist("00700")),
    ("dividend_plan", "20251231", {"date": "20251231"}),
    ("dividend_plan", "20260630", {"date": "20260630"}),
    ("report_schedule", "20260930", {"date": "20260930"}),
    ("earnings_forecast", "20260930", {"date": "20260930"}),
    ("index_pe", "000300", {"symbol": "沪深300"}),
    ("index_pb", "000300", {"symbol": "沪深300"}),
]
# 按日期升序的序列：录制时取最近的 MAX_ROWS 行（tail），其余取 head
SERIES = {"trade_calendar", "hsgt_hist", "a_hist", "hk_hist", "index_pe", "index_pb"}


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="联网录制回放 fixture（会覆盖目标目录中的同名 CSV）")
    p.add_argument("--out", type=Path, default=DEMO, help="输出目录，默认 tests/fixtures/demo")
    p.add_argument("--only", action="append", choices=sorted({n for n, _, _ in RECORDS}), help="只录制该逻辑名，可重复")
    args = p.parse_args(argv)

    sys.path.insert(0, str(ROOT / "shared"))
    import ashare_common as ac

    os.environ.pop(ac.FIXTURES_ENV, None)  # 必须走实时模式
    sys.stderr.reconfigure(encoding="utf-8")
    args.out.mkdir(parents=True, exist_ok=True)
    failed = 0
    for name, key, kwargs in RECORDS:
        if args.only and name not in args.only:
            continue
        filename = f"{name}__{key}.csv" if key else f"{name}.csv"
        try:
            df = ac.fetch(name, key, **kwargs)
            if df.empty:
                raise ac.DataError("数据源返回空数据")
        except ac.DataError as e:  # 不覆盖已有文件，继续录制其余项
            failed += 1
            print(f"失败 {filename}：{e}", file=sys.stderr)
            continue
        df = df.tail(MAX_ROWS) if name in SERIES else df.head(MAX_ROWS)
        df.to_csv(args.out / filename, index=False, encoding="utf-8", lineterminator="\n")
        print(f"已录制 {filename}：{len(df)} 行", file=sys.stderr)
    return 3 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
