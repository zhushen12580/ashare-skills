"""联网冒烟测试：默认不运行，手动触发 python -m pytest -m online。回放环境变量已由 conftest 清除。"""

import pytest
from conftest import load_script

pytestmark = pytest.mark.online

CASES = [
    ("ashare-market-breadth", "market_breadth", []),
    ("ashare-sector-rotation", "sector_rotation", []),
    ("ashare-connect-flow", "connect_flow", []),
    ("ashare-limit-up-review", "limit_up_review", []),
    ("ashare-technical-analysis", "technical_analysis", ["--code", "600519"]),
    ("ashare-dividend-screener", "dividend_screener", []),
    ("ashare-earnings-calendar", "earnings_calendar", []),
    ("ashare-etf-valuation", "etf_valuation", ["--code", "510300"]),
]


@pytest.mark.parametrize(("skill", "script", "args"), CASES, ids=[c[0] for c in CASES])
def test_live_report(skill, script, args, tmp_path, capsys):
    pytest.importorskip("akshare")
    rc = load_script(skill, script).main([*args, "--output-dir", str(tmp_path)])
    out, err = capsys.readouterr()
    assert rc == 0, err
    assert "## 免责声明" in out
