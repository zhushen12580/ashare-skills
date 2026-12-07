import json
import re

from conftest import ROOT

import ashare_common as ac

SKILL_DIRS = sorted(p.parent for p in (ROOT / "skills").glob("*/SKILL.md"))
SECTIONS = ["何时使用", "依赖", "运行", "参数", "输出解读", "局限", "回答要求"]
BAD_FIRST_CHARS = "-?:,[]{}#&*!|>'\"%@`"


def parse_frontmatter(text: str) -> tuple[dict, str]:
    assert text.startswith("---\n"), "SKILL.md 必须以 --- 开头"
    head, sep, body = text[4:].partition("\n---\n")
    assert sep, "frontmatter 没有结束的 ---"
    fields = {}
    for line in head.splitlines():
        key, colon, value = line.partition(": ")
        assert colon, f"frontmatter 行缺少 ': '：{line!r}"
        fields[key] = value
    return fields, body


def _load(name: str) -> dict:
    return json.loads((ROOT / ".claude-plugin" / name).read_text(encoding="utf-8"))


def _skills():
    for d in SKILL_DIRS:
        yield d, *parse_frontmatter((d / "SKILL.md").read_text(encoding="utf-8"))


def test_parse_frontmatter():
    fields, body = parse_frontmatter("---\nname: x\ndescription: a: b\n---\n# 标题\n")
    assert fields == {"name": "x", "description": "a: b"}
    assert body == "# 标题\n"


def test_marketplace_manifest():
    m = _load("marketplace.json")
    assert m["name"] == "ashare-skills"
    assert m["owner"]["name"]
    assert len(m["plugins"]) == 1
    assert m["plugins"][0]["name"] == "ashare-skills"
    assert m["plugins"][0]["source"] == "./"


def test_plugin_manifest():
    p = _load("plugin.json")
    for k in ("name", "version", "description", "license"):
        assert isinstance(p[k], str) and p[k], k
    assert p["author"]["name"]
    assert isinstance(p["keywords"], list) and p["keywords"]
    assert p["name"] == _load("marketplace.json")["plugins"][0]["name"]
    assert p["version"] == ac.VERSION
    assert p["license"] == "MIT"


def test_skill_frontmatter():
    for d, fields, _ in _skills():
        assert set(fields) == {"name", "description"}, d
        assert fields["name"] == d.name
        desc = fields["description"]
        assert 0 < len(desc) <= 1024, d
        assert ": " not in desc and " #" not in desc, d
        assert desc[0] not in BAD_FIRST_CHARS, d


def test_skill_body_sections():
    for d, _, body in _skills():
        assert re.findall(r"^## (.+?)\s*$", body, re.M) == SECTIONS, d


def test_skill_scripts_exist():
    for d, _, body in _skills():
        scripts = re.findall(r"\$\{CLAUDE_SKILL_DIR\}/scripts/([\w-]+\.py)", body)
        assert scripts, d
        for s in scripts:
            assert (d / "scripts" / s).is_file(), d / "scripts" / s


def test_common_copies_identical():
    src = (ROOT / "shared" / "ashare_common.py").read_bytes()
    for d in SKILL_DIRS:
        assert (d / "scripts" / "ashare_common.py").read_bytes() == src, d


def test_skill_dirs_hold_only_skill_and_scripts():
    for d in SKILL_DIRS:  # 技能目录会被原样安装，不能夹带临时文件
        files = {p.relative_to(d).as_posix() for p in d.rglob("*") if p.is_file() and "__pycache__" not in p.parts}
        extra = {f for f in files if f != "SKILL.md" and not re.fullmatch(r"scripts/\w+\.py", f)}
        assert not extra, (d, extra)


def test_exactly_ten_skills():
    assert {p.name for p in (ROOT / "skills").iterdir() if p.is_dir()} == {
        "ashare-market-breadth", "ashare-sector-rotation", "ashare-connect-flow", "ashare-limit-up-review",
        "ashare-technical-analysis", "ashare-dividend-screener", "ashare-position-sizer", "ashare-trade-journal",
        "ashare-earnings-calendar", "ashare-etf-valuation"}


def test_env_example_lists_replay_switch():
    text = (ROOT / ".env.example").read_text(encoding="utf-8")
    assert re.search(rf"^{ac.FIXTURES_ENV}=$", text, re.M)  # 默认留空 = 实时模式


def test_readmes():
    zh = (ROOT / "README.zh-CN.md").read_text(encoding="utf-8")
    assert all(f"\n## {h}\n" in zh for h in ("安装", "使用", "运行测试与参与开发", "数据来源与免责声明"))
    assert "README.zh-CN.md" in (ROOT / "README.md").read_text(encoding="utf-8") and "README.md" in zh
    for name in ("README.md", "README.zh-CN.md"):
        assert (ROOT / name).read_text(encoding="utf-8").splitlines()[-1] == "Built with Claude Code & Codex", name


def test_requirements_ascii():
    # 旧版 pip 按系统区域编码读取 requirements（中文 Windows 为 GBK），非 ASCII 字符会导致安装失败
    for name in ("requirements.txt", "requirements-dev.txt"):
        assert (ROOT / name).read_bytes().isascii(), name
