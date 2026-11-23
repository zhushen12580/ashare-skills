import shutil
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


def test_sync_common_runs(tmp_path):
    # 在临时目录里跑，不改动仓库里的副本：否则这个用例会掩盖 test_common_copies_identical 应该发现的不一致
    (tmp_path / "tools").mkdir()
    shutil.copy(ROOT / "tools" / "sync_common.py", tmp_path / "tools")
    shutil.copytree(ROOT / "shared", tmp_path / "shared", ignore=shutil.ignore_patterns("__pycache__"))
    for name in ("ashare-a", "ashare-b"):
        (tmp_path / "skills" / name).mkdir(parents=True)
        (tmp_path / "skills" / name / "SKILL.md").write_text("x", encoding="utf-8")
    r = subprocess.run([sys.executable, "tools/sync_common.py"], cwd=tmp_path, capture_output=True)
    assert r.returncode == 0
    src = (ROOT / "shared" / "ashare_common.py").read_bytes()
    assert all((tmp_path / "skills" / n / "scripts" / "ashare_common.py").read_bytes() == src for n in ("ashare-a", "ashare-b"))
