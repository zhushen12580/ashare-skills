"""ashare-skills 公共模块（唯一源文件，由 tools/sync_common.py 复制到各技能的 scripts/）。"""

import argparse
import json
import math
import os
import re
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

VERSION = "0.1.0"
TZ_CN = timezone(timedelta(hours=8))
DISCLAIMER = (
    "本报告由开源脚本基于 AKShare 获取的公开免费数据自动生成，仅供学习与研究参考，不构成任何投资建议。"
    "数据可能存在延迟、缺失或错误，请以交易所和上市公司公告为准。投资有风险，入市需谨慎。"
)
FIXTURES_ENV = "ASHARE_SKILLS_FIXTURES"
REPLAY_NOTE = "回放模式：数据来自录制样本，非实时行情"
DATA_SOURCE = "AKShare 公开数据（东方财富、新浪、乐咕乐股等）"


class UsageError(Exception):
    """用法或输入错误，退出码 2。"""


class DataError(Exception):
    """数据源错误，退出码 3。"""


def today_cn() -> date:
    return datetime.now(TZ_CN).date()


def parse_date(s: str) -> date:
    if re.fullmatch(r"\d{8}|\d{4}-\d{2}-\d{2}", s, re.A):
        try:
            return datetime.strptime(s.replace("-", ""), "%Y%m%d").date()
        except ValueError:
            pass
    raise argparse.ArgumentTypeError(f"无效日期：{s}（格式为 YYYYMMDD 或 YYYY-MM-DD）")


def replay_dir() -> Path | None:
    d = os.environ.get(FIXTURES_ENV)
    return Path(d) if d else None


def norm_code(raw: str) -> tuple[str, str]:
    s = raw.strip().upper()
    if m := re.fullmatch(r"(?:SH|SZ|BJ)?(\d{6})(?:\.(?:SH|SZ|BJ))?", s, re.A):
        return m[1], "A"
    if m := re.fullmatch(r"(?:HK)?(\d{1,5})(?:\.HK)?", s, re.A):
        return m[1].zfill(5), "HK"
    raise UsageError(f"无法识别的代码：{raw}")


def _na(x) -> bool:
    return x is None or x != x


def pct(num, den) -> float | None:
    return None if num is None or not den else round(num / den * 100, 2)


def fmt_num(x, nd: int = 2, comma: bool = False) -> str:
    return "-" if _na(x) else f"{x:{',' if comma else ''}.{nd}f}"


def fmt_pct(x) -> str:
    return "-" if _na(x) else f"{fmt_num(x)}%"


def fmt_yi(yuan) -> str:
    return "-" if _na(yuan) else fmt_num(yuan / 1e8)


def md_table(headers: list[str], rows: list[list]) -> str:
    if not rows:
        return "（无数据）"

    def line(cells) -> str:
        return "| " + " | ".join("-" if _na(v) else " ".join(str(v).replace("|", "\\|").splitlines())
                                 for v in cells) + " |"

    return "\n".join([line(headers), line(["---"] * len(headers)), *(line(r) for r in rows)])


def _clean(o):
    if isinstance(o, dict):
        return {k: _clean(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [_clean(v) for v in o]
    if o is None or isinstance(o, (str, bool, int)):
        return o
    if o != o:  # NaN、NaT
        return None
    if isinstance(o, float):
        return float(o) if math.isfinite(o) else None
    if isinstance(o, date):  # 含 datetime、pd.Timestamp
        return o.isoformat()
    if hasattr(o, "item"):  # numpy 标量
        return _clean(o.item())
    return str(o)  # Path 等


def emit(skill: str, title: str, sections: list[tuple[str, str]], data: dict, *, as_of: date, params: dict,
         output_dir, key: str | None = None, warnings=(), offline: bool = False) -> tuple[Path, Path]:
    now = datetime.now(TZ_CN)
    warns = ([] if offline or not replay_dir() else [REPLAY_NOTE]) + list(warnings)
    source = "用户输入，离线计算" if offline else DATA_SOURCE
    parts = [f"# {title}（{as_of:%Y-%m-%d}）", f"数据来源：{source}｜生成时间：{now:%Y-%m-%d %H:%M:%S}（UTC+8）"]
    if warns:
        parts.append("\n".join(f"> 提示：{w}" for w in warns))
    parts += [f"## {h}\n\n{body}" for h, body in sections]
    parts.append(f"## 免责声明\n\n{DISCLAIMER}")
    md = "\n\n".join(parts) + "\n"
    doc = {"skill": skill, "version": VERSION, "generated_at": now.isoformat(timespec="seconds"),
           "as_of": as_of, "params": params, "data": data, "warnings": warns, "disclaimer": DISCLAIMER}
    text = json.dumps(_clean(doc), ensure_ascii=False, indent=2, allow_nan=False)

    out = Path(output_dir)
    stem = f"{skill}_{key}_{as_of:%Y%m%d}" if key else f"{skill}_{as_of:%Y%m%d}"
    md_path, js_path = out / f"{stem}.md", out / f"{stem}.json"
    try:
        out.mkdir(parents=True, exist_ok=True)
        md_path.write_text(md, encoding="utf-8")
        js_path.write_text(text + "\n", encoding="utf-8")
    except OSError as e:
        raise UsageError(f"无法写入输出目录 {output_dir}：{e}") from e
    print(md, end="")
    print(f"已保存：{md_path}", file=sys.stderr)
    print(f"已保存：{js_path}", file=sys.stderr)
    return md_path, js_path


def run(main_fn, argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8")
        except (AttributeError, ValueError):
            pass
    try:
        rc = main_fn(argv)
    except UsageError as e:
        print(f"错误：{e}", file=sys.stderr)
        return 2
    except DataError as e:
        print(f"数据获取失败：{e}", file=sys.stderr)
        return 3
    except ImportError as e:
        print(f"缺少依赖 {e.name or e}，请运行 pip install akshare pandas", file=sys.stderr)
        return 4
    except SystemExit as e:
        return e.code or 0
    return 0 if rc is None else rc
