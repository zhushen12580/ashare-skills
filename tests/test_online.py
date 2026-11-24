"""联网冒烟测试：默认不运行，手动触发 python -m pytest -m online。回放环境变量已由 conftest 清除。"""

import pytest
from conftest import load_script

pytestmark = pytest.mark.online

# 东方财富 push2 对短时间内的连续请求按 IP 限流（akshare 注释：翻页约 5 页即封）。按 push2 请求数从少到多排列：
# a_spot 要翻约 55 页，两个用它的用例放最后，免得它触发的限流让排在后面的用例连带失败
CASES = [
    ("ashare-connect-flow", "connect_flow", []),
    ("ashare-limit-up-review", "limit_up_review", []),
    ("ashare-earnings-calendar", "earnings_calendar", []),
    ("ashare-etf-valuation", "etf_valuation", ["--code", "510300"]),
    ("ashare-technical-analysis", "technical_analysis", ["--code", "600519"]),
    ("ashare-sector-rotation", "sector_rotation", []),
    ("ashare-market-breadth", "market_breadth", []),
    ("ashare-dividend-screener", "dividend_screener", []),
]


@pytest.mark.parametrize(("skill", "script", "args"), CASES, ids=[c[0] for c in CASES])
def test_live_report(skill, script, args, tmp_path, capsys):
    pytest.importorskip("akshare")
    rc = load_script(skill, script).main([*args, "--output-dir", str(tmp_path)])
    out, err = capsys.readouterr()
    assert rc == 0, err
    assert "## 免责声明" in out
