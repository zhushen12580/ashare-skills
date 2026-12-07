"""交易日志与绩效统计：记账、FIFO 撮合平仓、统计胜率和盈亏比（只用标准库）。"""

import argparse
import csv
import math
import os
import sys
from collections import defaultdict
from contextlib import contextmanager
from decimal import Decimal
from fractions import Fraction
from pathlib import Path

import ashare_common as ac

SKILL = "ashare-trade-journal"
COLUMNS = ["date", "code", "side", "price", "qty", "fee", "note"]
SIDES = {"buy": "买入", "sell": "卖出"}
FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")  # Excel 会把以这些字符开头的单元格当成公式
CURRENCY_LABELS = {"CNY": "人民币元", "HKD": "港元"}
MONEY_FIELDS = ("total_pnl", "avg_win", "avg_loss", "payoff_ratio", "max_loss")
MAX_PRICE, MAX_QTY, MAX_FEE = 1e6, 10**12, 1e12  # 上限保证金额换回浮点数时不会溢出


def _currency(code: str) -> str:
    return "HKD" if len(code) == 5 else "CNY"  # 归一化后港股 5 位、A 股 6 位


def _cents(x: Fraction | None) -> float | None:
    """盈亏按完整精度判断和汇总，只在输出时四舍五入到分（0.005 → 0.01，-0.005 → -0.01）。"""
    if x is None:
        return None
    cents = math.floor(abs(x) * 100 + Fraction(1, 2))
    return (cents if x >= 0 else -cents) / 100


def _ratio(num: Fraction, den: Fraction) -> float | None:
    """分母极小时（例如价格 1e-320），盈亏比、盈亏率超出浮点范围，记为 None，由 _report 提示。"""
    try:
        return _cents(num / den)
    except OverflowError:
        return None


def _escape_note(note: str) -> str:
    """写入 CSV 前，在以公式字符或单引号开头的备注前加一个单引号，Excel 会把它当文本显示。"""
    return "'" + note if note.startswith((*FORMULA_PREFIXES, "'")) else note


def _unescape_note(note: str) -> str:
    """_escape_note 的逆操作；手工写的「'普通文字」不是本脚本转义的，原样保留。"""
    return note[1:] if note.startswith("'") and note[1:].startswith((*FORMULA_PREFIXES, "'")) else note


def _check(ok: bool, msg: str) -> None:
    if not ok:
        raise ac.UsageError(msg)


def _validate(t: dict) -> dict:
    _check(t["side"] in SIDES, f"买卖方向必须是 buy 或 sell：{t['side']}")
    _check(math.isfinite(t["price"]) and 0 < t["price"] <= MAX_PRICE, f"价格必须为正数且不超过 {MAX_PRICE:,.0f}")
    _check(0 < t["qty"] <= MAX_QTY, f"数量必须为正整数且不超过 {MAX_QTY:,}")
    _check(math.isfinite(t["fee"]) and 0 <= t["fee"] <= MAX_FEE, f"费用不能为负数，也不能超过 {MAX_FEE:,.0f}")
    return {**t, "code": ac.norm_code(t["code"])[0]}


def load(path: Path) -> list[dict]:
    path = Path(path)
    if not path.is_file():
        raise ac.UsageError(f"找不到交易日志：{path}")
    rows, line = [], 1  # line：当前记录的起始行号
    try:
        with open(path, encoding="utf-8-sig", newline="") as f:
            reader = csv.reader(f, strict=True)  # strict：引号不成对时报错，而不是把后面的行吞进备注
            _check(next(reader, None) == COLUMNS, f"交易日志表头应为 {','.join(COLUMNS)}：{path}")
            line = reader.line_num + 1
            for fields in reader:
                if not fields:  # 空行跳过（与 DictReader 一致），但它占的行号要算上
                    line = reader.line_num + 1
                    continue
                try:
                    _check(len(fields) <= len(COLUMNS), f"多于 {len(COLUMNS)} 列（备注含逗号时需加引号）")
                    _check(len(fields) >= len(COLUMNS), f"少于 {len(COLUMNS)} 列（fee、note 可以留空，但逗号不能省）")
                    r = dict(zip(COLUMNS, fields))
                    rows.append(_validate({
                        "date": ac.parse_date(r["date"]), "code": r["code"], "side": r["side"],
                        "price": ac.parse_decimal(r["price"]), "qty": int(r["qty"]),
                        "fee": ac.parse_decimal(r["fee"] or "0"),
                        "note": _unescape_note(r["note"] or "")}))
                except (TypeError, ValueError, argparse.ArgumentTypeError, ac.UsageError) as e:
                    raise ac.UsageError(f"交易日志 {path} 第 {line} 行无效：{e}") from e
                line = reader.line_num + 1
    except csv.Error as e:
        raise ac.UsageError(f"交易日志 {path} 第 {line} 行起 CSV 格式错误（引号不成对或字段过长）：{e}") from e
    except UnicodeDecodeError as e:
        raise ac.UsageError(f"交易日志不是 UTF-8 编码（Excel 请另存为「CSV UTF-8」）：{path}") from e
    except OSError as e:
        raise ac.UsageError(f"无法读取交易日志 {path}：{e}") from e
    return rows


def replay(rows: list[dict]) -> tuple[list[dict], list[dict]]:
    lots = defaultdict(list)  # code → FIFO 买入批次 [剩余股数, 买入价, 每股费用]
    closed = []
    for t in sorted(rows, key=lambda r: r["date"]):  # 稳定排序：同日按文件顺序
        # 按十进制价格精确计算：浮点下 0.1 + 0.2 ≠ 2 × 0.15，打平的交易会被算成亏损
        code, qty, price, fee = t["code"], t["qty"], Fraction(t["price"]), Fraction(t["fee"])
        if t["side"] == "buy":
            lots[code].append([qty, price, fee / qty])
            continue
        held = sum(lot[0] for lot in lots[code])
        _check(qty <= held, f"卖出数量超过持仓：{code} 在 {t['date']} 持仓 {held} 股，卖出 {qty} 股")
        cost, left = Fraction(0), qty
        while left:
            lot = lots[code][0]
            n = min(left, lot[0])
            cost += n * lot[1] + n * lot[2]
            lot[0] -= n
            left -= n
            if not lot[0]:
                lots[code].pop(0)
        proceeds = price * qty - fee
        closed.append({"date": t["date"], "code": code, "currency": _currency(code), "qty": qty,
                       "cost": cost, "proceeds": proceeds, "pnl": proceeds - cost})  # 完整精度，输出时由 _rounded 取整
    open_positions = []
    for code, ls in sorted(lots.items()):
        if qty := sum(n for n, _, _ in ls):
            avg = sum(n * (p + f) for n, p, f in ls) / qty
            open_positions.append({"code": code, "currency": _currency(code), "qty": qty,
                                   "avg_cost": _cents(avg)})
    return closed, open_positions


def summarize(closed: list[dict]) -> dict:
    """currency 为唯一的币种；涉及多个币种时 currency 和金额类字段都为 null（没有约定汇率，不能相加）。"""
    pnls = [c["pnl"] for c in closed]
    wins, losses = [x for x in pnls if x > 0], [x for x in pnls if x < 0]
    avg_win = sum(wins) / len(wins) if wins else None
    avg_loss = sum(losses) / len(losses) if losses else None
    currencies = {c["currency"] for c in closed}
    out = {"currency": next(iter(currencies)) if len(currencies) == 1 else None,
           "trades": len(pnls), "wins": len(wins), "losses": len(losses), "win_rate": ac.pct(len(wins), len(pnls)),
           "total_pnl": _cents(sum(pnls)), "avg_win": _cents(avg_win), "avg_loss": _cents(avg_loss),
           "payoff_ratio": _ratio(avg_win, abs(avg_loss)) if wins and losses else None,
           "max_loss": _cents(min(losses, default=None))}
    return {**out, **dict.fromkeys(MONEY_FIELDS)} if len(currencies) > 1 else out


def _by_currency(closed: list[dict]) -> list[dict]:
    return [summarize([c for c in closed if c["currency"] == cur]) for cur in sorted({c["currency"] for c in closed})]


def _by_code(closed: list[dict]) -> list[dict]:
    acc = {}
    for c in closed:
        n, pnl = acc.get(c["code"], (0, 0))
        acc[c["code"]] = (n + 1, pnl + c["pnl"])
    return [{"code": k, "currency": _currency(k), "trades": n, "pnl": _cents(p)} for k, (n, p) in sorted(acc.items())]


def _rounded(c: dict) -> dict:
    return {**c, "cost": _cents(c["cost"]), "proceeds": _cents(c["proceeds"]), "pnl": _cents(c["pnl"]),
            "pnl_pct": _ratio(c["pnl"] * 100, c["cost"])}  # 买入价 > 0，成本不会为 0


def _money(x, currency: str | None) -> str:
    return "-" if x is None else f"{ac.fmt_num(x, comma=True)} {'港元' if currency == 'HKD' else '元'}"


def _sections(d: dict, start, end) -> list[tuple[str, str]]:
    s = d["summary"]
    summary = [f"- 统计区间（按卖出日期）：{start or '最早'} 至 {end or '最新'}",
               f"- 平仓笔数：{s['trades']} 笔", f"- 盈利笔数：{s['wins']} 笔；亏损笔数：{s['losses']} 笔",
               f"- 胜率：{ac.fmt_pct(s['win_rate'])}"]
    if len(d["by_currency"]) > 1:
        rows = [[CURRENCY_LABELS[b["currency"]], b["trades"], ac.fmt_pct(b["win_rate"])]
                + [_money(b[k], b["currency"]) for k in ("total_pnl", "avg_win", "avg_loss")]
                + [ac.fmt_num(b["payoff_ratio"]), _money(b["max_loss"], b["currency"])] for b in d["by_currency"]]
        summary += ["", "平仓涉及多个币种，金额类指标按币种分别统计，不做汇率换算：", "", ac.md_table(
            ["币种", "平仓笔数", "胜率", "已实现盈亏合计", "平均盈利", "平均亏损", "盈亏比", "最大单笔亏损"], rows)]
    else:
        cur = s["currency"]
        summary += [f"- 币种：{CURRENCY_LABELS.get(cur, '-')}", f"- 已实现盈亏合计：{_money(s['total_pnl'], cur)}",
                    f"- 平均盈利：{_money(s['avg_win'], cur)}；平均亏损：{_money(s['avg_loss'], cur)}",
                    f"- 盈亏比：{ac.fmt_num(s['payoff_ratio'])}", f"- 最大单笔亏损：{_money(s['max_loss'], cur)}"]
    closed = [[c["date"], c["code"], CURRENCY_LABELS[c["currency"]], c["qty"], ac.fmt_num(c["cost"], comma=True),
               ac.fmt_num(c["proceeds"], comma=True), ac.fmt_num(c["pnl"], comma=True), ac.fmt_pct(c["pnl_pct"])]
              for c in d["closed"]]
    by_code = [[b["code"], CURRENCY_LABELS[b["currency"]], b["trades"], ac.fmt_num(b["pnl"], comma=True)]
               for b in d["by_code"]]
    holdings = [[p["code"], CURRENCY_LABELS[p["currency"]], p["qty"], ac.fmt_num(p["avg_cost"])]
                for p in d["open_positions"]]
    return [
        ("绩效汇总", "\n".join(summary)),
        ("平仓明细", ac.md_table(["卖出日期", "代码", "币种", "股数", "成本", "卖出净额", "盈亏", "盈亏率"], closed)),
        ("按代码汇总", ac.md_table(["代码", "币种", "平仓笔数", "盈亏"], by_code)),
        ("当前持仓", ac.md_table(["代码", "币种", "持仓股数", "含费成本均价"], holdings)
         + "\n\n金额按各行的币种计（A 股为人民币元，港股为港元）；成本均价含买入费用；不接实时行情，不计算浮动盈亏。"),
    ]


@contextmanager
def _locked(path: Path):
    """跨进程串行执行 add 的「重放校验 + 追加」：并发卖出不能都通过同一份持仓校验。
    锁加在旁边的 <日志>.lock 上，用完不删：删掉再新建，正在等锁的进程和新进程会各锁一个文件。"""
    lock = path.with_name(path.name + ".lock")
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        f = open(lock, "a+b")
    except OSError as e:
        raise ac.UsageError(f"无法写入交易日志 {path}：{e}") from e
    with f:
        if os.name != "nt":
            import fcntl
            fcntl.flock(f, fcntl.LOCK_EX)  # 关闭文件时自动释放
            yield
            return
        import msvcrt
        for _ in range(6):  # LK_LOCK 每次最多等约 10 秒
            try:
                f.seek(0)
                msvcrt.locking(f.fileno(), msvcrt.LK_LOCK, 1)
                break
            except OSError:
                pass
        else:
            raise ac.UsageError(f"交易日志 {path} 正被其他进程写入，等待超过 1 分钟，请稍后重试")
        try:
            yield
        finally:
            f.seek(0)
            msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, 1)


def _append(path: Path, t: dict) -> None:
    new = not path.exists()
    try:
        lead = "" if new or path.read_bytes().endswith(b"\n") else "\r\n"  # 手工编辑后末行可能没有换行
        # 新文件用 utf-8-sig 写 BOM；追加用 utf-8，不能写第二个 BOM
        with open(path, "w" if new else "a", encoding="utf-8-sig" if new else "utf-8", newline="") as f:
            f.write(lead)
            w = csv.writer(f)
            if new:
                w.writerow(COLUMNS)
            w.writerow([_escape_note(t[c]) if c == "note" else t[c] for c in COLUMNS])
    except OSError as e:
        raise ac.UsageError(f"无法写入交易日志 {path}：{e}") from e


def _add(args) -> int:
    t = _validate({"date": args.date or ac.today_cn(), "code": args.code, "side": args.side, "price": args.price,
                   "qty": args.qty, "fee": args.fee, "note": args.note})
    limit = csv.field_size_limit()  # load 用的 csv 读取上限：写进去的备注必须读得回来
    _check(len(_escape_note(t["note"])) <= limit, f"备注过长：写入日志后超过 {limit:,} 个字符，report 将无法读取")
    path = Path(args.journal)
    with _locked(path):
        replay([*(load(path) if path.exists() else []), t])  # 持仓为负时抛 UsageError，不写文件
        _append(path, t)
    nd = 3 if len(t["code"]) == 5 else 2  # 归一化后港股 5 位、A 股 6 位
    print(f"已记录：{t['date']} {SIDES[t['side']]} {t['code']} {t['qty']} 股 @ {ac.fmt_num(t['price'], nd)}，"
          f"费用 {ac.fmt_num(t['fee'])}")
    return 0


def _report(args) -> int:
    _check(not (args.start and args.end and args.start > args.end), "--start 不能晚于 --end")
    closed, open_positions = replay(load(Path(args.journal)))
    closed = [c for c in closed
              if (args.start is None or c["date"] >= args.start) and (args.end is None or c["date"] <= args.end)]
    data = {"closed": [_rounded(c) for c in closed], "summary": summarize(closed), "by_currency": _by_currency(closed),
            "by_code": _by_code(closed), "open_positions": open_positions}
    warnings = [f"{CURRENCY_LABELS[b['currency']]}平仓的盈亏比超出可表示范围（平均亏损接近 0），记为不可用"
                for b in data["by_currency"] if b["wins"] and b["losses"] and b["payoff_ratio"] is None]
    warnings += [f"{c['date']} 卖出 {c['code']} 的盈亏率超出可表示范围（成本接近 0），记为不可用"
                 for c in data["closed"] if c["pnl_pct"] is None]
    ac.emit(SKILL, "交易日志与绩效统计", _sections(data, args.start, args.end), data,
            as_of=args.end or ac.today_cn(), params=vars(args), output_dir=args.output_dir, warnings=warnings,
            offline=True)
    return 0


def _main(argv: list[str] | None) -> int:
    p = ac.ArgumentParser(description="交易日志与绩效统计（只用标准库）")
    sub = p.add_subparsers(dest="command", required=True)
    a = sub.add_parser("add", help="追加一笔交易")
    a.add_argument("--journal", default="trade_journal.csv", help="交易日志 CSV 路径，默认 trade_journal.csv")
    a.add_argument("--date", type=ac.parse_date, help="成交日期 YYYY-MM-DD，默认今天")
    a.add_argument("--code", required=True, help="股票代码")
    a.add_argument("--side", choices=["buy", "sell"], required=True, help="买卖方向")
    a.add_argument("--price", type=ac.parse_decimal, required=True, help="成交价")
    a.add_argument("--qty", type=int, required=True, help="成交股数（正整数）")
    a.add_argument("--fee", type=ac.parse_decimal, default=Decimal(0), help="费用合计（佣金、印花税等），默认 0")
    a.add_argument("--note", default="", help="备注")
    r = sub.add_parser("report", help="生成绩效报告")
    r.add_argument("--journal", default="trade_journal.csv", help="交易日志 CSV 路径，默认 trade_journal.csv")
    r.add_argument("--start", type=ac.parse_date, help="按卖出日期过滤的起始日")
    r.add_argument("--end", type=ac.parse_date, help="按卖出日期过滤的截止日，同时作为报告日期")
    r.add_argument("--output-dir", default="reports")
    args = p.parse_args(argv)
    return _add(args) if args.command == "add" else _report(args)


def main(argv: list[str] | None = None) -> int:
    return ac.run(_main, argv)


if __name__ == "__main__":
    sys.exit(main())
