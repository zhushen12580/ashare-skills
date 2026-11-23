"""ashare-skills 公共模块（唯一源文件，由 tools/sync_common.py 复制到各技能的 scripts/）。"""

from datetime import timedelta, timezone

VERSION = "0.1.0"
TZ_CN = timezone(timedelta(hours=8))
DISCLAIMER = (
    "本报告由开源脚本基于 AKShare 获取的公开免费数据自动生成，仅供学习与研究参考，不构成任何投资建议。"
    "数据可能存在延迟、缺失或错误，请以交易所和上市公司公告为准。投资有风险，入市需谨慎。"
)
