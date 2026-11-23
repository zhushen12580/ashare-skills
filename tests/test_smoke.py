import subprocess
import sys
from datetime import timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_constants():
    import ashare_common as ac

    assert ac.VERSION == "0.1.0"
    assert ac.DISCLAIMER.startswith("本报告由开源脚本") and ac.DISCLAIMER.endswith("入市需谨慎。")
    assert "不构成任何投资建议" in ac.DISCLAIMER
    assert ac.TZ_CN.utcoffset(None) == timedelta(hours=8)


def test_sync_common_runs():
    r = subprocess.run([sys.executable, "tools/sync_common.py"], cwd=ROOT, capture_output=True)
    assert r.returncode == 0
