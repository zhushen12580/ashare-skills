import json
import re

import pytest
from conftest import load_script

import ashare_common as ac

D = ["--date", "20261120"]
COMMANDS = [
    ("ashare-market-breadth", "market_breadth", []),
    ("ashare-limit-up-review", "limit_up_review", D),
    ("ashare-sector-rotation", "sector_rotation", []),
    ("ashare-sector-rotation", "sector_rotation", ["--type", "concept"]),
    ("ashare-connect-flow", "connect_flow", D),
    ("ashare-technical-analysis", "technical_analysis", ["--code", "600519", *D]),
    ("ashare-technical-analysis", "technical_analysis", ["--code", "00700", *D]),
    ("ashare-dividend-screener", "dividend_screener", [*D, "--min-yield", "3", "--top", "20"]),
    ("ashare-etf-valuation", "etf_valuation", ["--code", "510300", *D]),
    ("ashare-earnings-calendar", "earnings_calendar", ["--date", "20261020", "--days", "14", "--period", "20260930"]),
    ("ashare-earnings-calendar", "earnings_calendar",
     ["--date", "20261020", "--days", "14", "--period", "20260930", "--codes", "600519,000858"]),
    ("ashare-position-sizer", "position_sizer", ["--capital", "100000", "--risk-pct", "1", "--entry", "10", "--stop", "9.5"]),
    ("ashare-position-sizer", "position_sizer",
     ["--capital", "100000", "--risk-pct", "1", "--entry", "50", "--stop", "47", "--code", "688981"]),
]
JOURNAL = [
    ["2026-11-02", "000001", "buy", "10", "1000", "5"],
    ["2026-11-03", "600000", "buy", "8", "500", "5"],
    ["2026-11-10", "000001", "sell", "11", "1000", "10"],
    ["2026-11-12", "600000", "sell", "7.5", "500", "5"],
    ["2026-11-13", "600519", "buy", "1500", "100", "5"],
]
SKILLS = {skill for skill, _, _ in COMMANDS} | {"ashare-trade-journal"}


@pytest.mark.parametrize("skill, script", sorted({(s, m) for s, m, _ in COMMANDS} | {("ashare-trade-journal",
                                                                                    "trade_journal")}))
def test_argparse_errors_are_chinese(capsys, skill, script):
    assert load_script(skill, script).main(["--bogus"]) == 2
    err = capsys.readouterr().err
    assert "错误：" in err and "error:" not in err and "usage:" not in err and "Traceback" not in err


def test_every_report_ends_with_disclaimer(demo, tmp_path, capsys):
    # 每条命令单独一个输出目录：财报日历带不带 --codes 的文件名相同，放一起会互相覆盖
    for i, (skill, script, args) in enumerate(COMMANDS):
        assert load_script(skill, script).main([*args, "--output-dir", str(tmp_path / f"o{i}")]) == 0, (skill, args)
    tj = load_script("ashare-trade-journal", "trade_journal")
    j = str(tmp_path / "j.csv")
    for day, code, side, price, qty, fee in JOURNAL:
        assert tj.main(["add", "--journal", j, "--date", day, "--code", code, "--side", side,
                        "--price", price, "--qty", qty, "--fee", fee]) == 0
    assert tj.main(["report", "--journal", j, "--output-dir", str(tmp_path / "journal")]) == 0
    capsys.readouterr()

    mds, jsons = sorted(tmp_path.rglob("*.md")), sorted(tmp_path.rglob("*.json"))
    assert len(mds) == len(jsons) == len(COMMANDS) + 1
    for p in mds:
        text = p.read_text(encoding="utf-8")
        assert re.findall(r"^## (.+)$", text, re.M)[-1] == "免责声明", p.name
        assert "不构成任何投资建议" in text.rsplit("## 免责声明", 1)[1], p.name
    for p in jsons:
        disclaimer = json.loads(p.read_text(encoding="utf-8"))["disclaimer"]
        assert disclaimer and disclaimer == ac.DISCLAIMER, p.name
    assert len(SKILLS) == 10
    assert all(any(p.name.startswith(f"{s}_") for p in mds + jsons) for s in SKILLS)
