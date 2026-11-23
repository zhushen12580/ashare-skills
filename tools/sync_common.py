"""把 shared/ashare_common.py 复制到每个技能的 scripts/ 目录。"""

import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main() -> int:
    src = ROOT / "shared" / "ashare_common.py"
    skill_dirs = sorted(p.parent for p in (ROOT / "skills").glob("*/SKILL.md"))
    for skill_dir in skill_dirs:
        scripts = skill_dir / "scripts"
        scripts.mkdir(exist_ok=True)
        shutil.copyfile(src, scripts / "ashare_common.py")
    sys.stderr.reconfigure(encoding="utf-8")
    print(f"已同步 {len(skill_dirs)} 个技能", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
