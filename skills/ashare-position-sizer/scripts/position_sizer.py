"""仓位与止损计算：把用户给定的风险参数换算成股数（只用标准库）。"""

import argparse
import math
import sys
from decimal import Decimal, InvalidOperation
from fractions import Fraction

import ashare_common as ac

SKILL = "ashare-position-sizer"
RISK_NOTE = "T+1 与跌停限制下可能无法按止损价卖出，实际亏损可能大于计算值"
MAX_CAPITAL = 1e12  # 上限保证股数不超过 1e15，十进制取整不会超出精度，浮点金额也能精确到分
MAX_PRICE = 1e6
MAX_EXPONENT = 1000  # 只防 1e-999999999、1e999999999 这类输入把精确分数计算拖住，正常输入远达不到


def _check(ok: bool, msg: str) -> None:
    if not ok:
        raise ac.UsageError(msg)


def _num(s: str) -> Decimal:
    """按十进制原样读入：float 会把 10.0000000000000001 读成 10，股数多算、亏损超出风险预算。"""
    try:
        d = Decimal(s)
    except InvalidOperation:
        d = None
    if d is None or not d.is_finite():
        raise argparse.ArgumentTypeError(f"不是有效的数字：{s}")
    if d.as_tuple().exponent < -MAX_EXPONENT:
        raise argparse.ArgumentTypeError(f"小数位数不能超过 {MAX_EXPONENT} 位：{s}")
    if d.as_tuple().exponent > MAX_EXPONENT:
        raise argparse.ArgumentTypeError(f"数字过大：{s}")
    return d


def lot_rule(code: str | None, lot: int | None) -> dict:
    if code is None:
        return {"market": "A", "min": 100, "step": 100, "desc": "未指定代码：按 100 股整手"}
    code, market = ac.norm_code(code)
    if market == "HK":
        _check(lot is not None, "港股每手股数不统一，请用 --lot 指定")
        _check(lot > 0, "--lot 必须为正整数")
        return {"market": "HK", "min": lot, "step": lot, "desc": f"港股：每手 {lot} 股"}
    if code.startswith(("688", "689")):
        return {"market": "A", "min": 200, "step": 1, "desc": "科创板：200 股起买，按 1 股递增"}
    if code.startswith(("4", "8", "92")):
        return {"market": "A", "min": 100, "step": 1, "desc": "北交所：100 股起买，按 1 股递增"}
    return {"market": "A", "min": 100, "step": 100, "desc": "沪深主板 / 创业板：100 股整手"}


def size_position(capital: float | Decimal, entry: float | Decimal, stop: float | Decimal | Fraction,
                  risk_pct: float | Decimal, max_position_pct: float | Decimal, rule: dict) -> dict:
    """股数、亏损和目标价都按用户输入的十进制值用分数精确计算，只在输出时取整。
    二进制浮点下 3600 / (4.07 - 4.02) = 71999.999…，会少算一股。stop 可以是 --stop-pct 算出的 Fraction。"""
    for name, v in (("资金", capital), ("买入价", entry), ("止损价", stop)):
        _check(math.isfinite(v) and v > 0, f"{name}必须为正数")
    _check(capital <= MAX_CAPITAL, f"资金不能超过 {MAX_CAPITAL:,.0f}")
    lo = Decimal("0.001" if rule["market"] == "HK" else "0.01")  # 最小价位；float 的 0.01 略大于 0.01
    _check(lo <= entry <= MAX_PRICE, f"买入价必须在 {lo:g} 到 {MAX_PRICE:,.0f} 之间")
    _check(0 < risk_pct <= 100, "风险比例 --risk-pct 必须在 (0, 100] 内")
    _check(0 < max_position_pct <= 100, "最大仓位比例 --max-position-pct 必须在 (0, 100] 内")
    c, e, s, r, m = (Fraction(str(v)) for v in (capital, entry, stop, risk_pct, max_position_pct))
    risk_per_share = e - s
    _check(risk_per_share > 0, "仅支持做多：止损价必须低于买入价")

    raw = c * r / 100 / risk_per_share
    cap = c * m / 100 / e
    capped_by = None
    if raw > cap:
        raw = cap
        capped_by = "capital" if max_position_pct == 100 else "max_position_pct"
    shares = int(raw // rule["step"]) * rule["step"]
    warnings = []
    if shares < rule["min"]:
        shares = 0
        warnings.append(f"按风险参数计算的股数低于最低买入量 {rule['min']} 股")

    nd = 3 if rule["market"] == "HK" else 2
    position_value = round(float(shares * e), 2)
    return {
        "capital": float(c), "risk_pct": float(r), "entry": float(e), "stop": round(float(s), 6),
        "risk_budget": round(float(c * r / 100), 2), "risk_per_share": round(float(risk_per_share), 6),
        "lot_rule": rule, "shares": shares, "position_value": position_value,
        "position_pct": ac.pct(position_value, float(c)), "max_loss": round(float(shares * risk_per_share), 2),
        "targets": {f"r{k}": round(float(e + k * risk_per_share), nd) for k in (1, 2, 3)},
        "capped_by": capped_by, "warnings": warnings,
        "profits": [round(float(k * shares * risk_per_share), 2) for k in (1, 2, 3)],  # 只用于 Markdown
    }


def _sections(d: dict, code: str | None, max_position_pct: float) -> list[tuple[str, str]]:
    rule = d["lot_rule"]
    nd, unit = (3, "港元") if rule["market"] == "HK" else (2, "元")

    def money(x) -> str:
        return f"{ac.fmt_num(x, comma=True)} {unit}"

    inputs = [["代码", code or "未指定"], ["交易单位", rule["desc"]], ["总资金", money(d["capital"])],
              ["单笔风险比例", ac.fmt_pct(d["risk_pct"])], ["最大仓位比例", ac.fmt_pct(max_position_pct)],
              ["买入价", ac.fmt_num(d["entry"], nd)], ["止损价", ac.fmt_num(d["stop"], nd)]]
    lots = f"（{d['shares'] // rule['step']} 手）" if rule["step"] > 1 else ""
    result = [f"- 风险预算：{money(d['risk_budget'])}", f"- 每股风险：{d['risk_per_share']:.6f}".rstrip("0").rstrip(".") + f" {unit}",
              f"- 计算股数：{d['shares']} 股{lots}", f"- 仓位金额：{money(d['position_value'])}",
              f"- 占总资金：{ac.fmt_pct(d['position_pct'])}", f"- 最大亏损：{money(d['max_loss'])}"]
    if d["capped_by"] == "capital":
        result.append("- 按风险预算算出的股数超过总资金可买数量，已按总资金截断")
    elif d["capped_by"] == "max_position_pct":
        result.append(f"- 按风险预算算出的股数超过最大仓位 {ac.fmt_pct(max_position_pct)}，已按最大仓位截断")
    targets = [[f"{k}R", ac.fmt_num(d["targets"][f"r{k}"], nd), money(d["profits"][k - 1])] for k in (1, 2, 3)]
    return [("输入参数", ac.md_table(["项目", "数值"], inputs)), ("计算结果", "\n".join(result)),
            ("目标价", ac.md_table(["目标", f"价格（{unit}）", "按计算股数的盈利"], targets)), ("风险提示", RISK_NOTE)]


def _main(argv: list[str] | None) -> int:
    p = argparse.ArgumentParser(description="仓位与止损计算（只用标准库）")
    p.add_argument("--capital", type=_num, required=True, help="总资金（元 / 港元）")
    p.add_argument("--entry", type=_num, required=True, help="计划买入价")
    g = p.add_mutually_exclusive_group(required=True)
    g.add_argument("--stop", type=_num, help="止损价")
    g.add_argument("--stop-pct", type=_num, help="止损幅度（%%），止损价 = 买入价 × (1 − 幅度 / 100)")
    p.add_argument("--risk-pct", type=_num, default=Decimal(1), help="单笔风险占总资金的百分比，默认 1")
    p.add_argument("--max-position-pct", type=_num, default=Decimal(100), help="单笔最大仓位百分比，默认 100")
    p.add_argument("--code", help="股票代码，用来确定交易单位")
    p.add_argument("--lot", type=int, help="港股每手股数（港股必填）")
    p.add_argument("--output-dir", default="reports")
    args = p.parse_args(argv)

    stop = args.stop
    if args.stop_pct is not None:
        _check(0 < args.stop_pct < 100, "止损幅度 --stop-pct 必须在 (0, 100) 内")
        # 精确计算：浮点下 10 × (1 − 7 / 100) = 9.299999…，每股风险变大，会少算一手
        stop = Fraction(args.entry) * (1 - Fraction(args.stop_pct) / 100)
    rule = lot_rule(args.code, args.lot)
    res = size_position(args.capital, args.entry, stop, args.risk_pct, args.max_position_pct, rule)
    data = {k: v for k, v in res.items() if k not in ("warnings", "profits")}
    code = ac.norm_code(args.code)[0] if args.code else None
    params = {k: float(v) if isinstance(v, Decimal) else v for k, v in vars(args).items()}
    ac.emit(SKILL, "仓位与止损计算", _sections(res, code, float(args.max_position_pct)), data, as_of=ac.today_cn(),
            params=params, output_dir=args.output_dir, key=code, warnings=res["warnings"], offline=True)
    return 0


def main(argv: list[str] | None = None) -> int:
    return ac.run(_main, argv)


if __name__ == "__main__":
    sys.exit(main())
