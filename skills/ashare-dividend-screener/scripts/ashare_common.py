"""ashare-skills 公共模块（唯一源文件，由 tools/sync_common.py 复制到各技能的 scripts/）。"""

import argparse
import io
import json
import math
import os
import re
import sys
import time
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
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
DATE_RANGE = (date(1990, 1, 1), date(2099, 12, 31))  # 沪深交易所 1990 年开业；范围外的日期做加减会溢出
MAX_EXPONENT = 1000  # 只防 1e-999999999、1e999999999 这类输入把精确分数计算拖住，正常输入远达不到


class UsageError(Exception):
    """用法或输入错误，退出码 2。"""


class DataError(Exception):
    """数据源错误，退出码 3。"""


def today_cn() -> date:
    return datetime.now(TZ_CN).date()


def parse_date(s: str) -> date:
    if re.fullmatch(r"\d{8}|\d{4}-\d{2}-\d{2}", s, re.A):
        try:
            d = datetime.strptime(s.replace("-", ""), "%Y%m%d").date()
        except ValueError:
            pass
        else:
            lo, hi = DATE_RANGE
            if lo <= d <= hi:
                return d
            raise argparse.ArgumentTypeError(f"超出支持的日期范围：{s}（{lo} 至 {hi}）")
    raise argparse.ArgumentTypeError(f"无效日期：{s}（格式为 YYYYMMDD 或 YYYY-MM-DD）")


def parse_decimal(s: str) -> Decimal:
    """按十进制原样读入金额、价格：float 会把 10.0000000000000001 读成 10。"""
    try:
        d = Decimal(s)
    except InvalidOperation:
        d = None
    if d is None or not d.is_finite():
        raise argparse.ArgumentTypeError(f"不是有效的数字：{s}")
    if d.as_tuple().exponent < -MAX_EXPONENT:
        raise argparse.ArgumentTypeError(f"小数位数不能超过 {MAX_EXPONENT} 位：{s}")
    if d.as_tuple().exponent > MAX_EXPONENT:
        raise argparse.ArgumentTypeError(f"数字过大：{s}")
    return d


_ARGPARSE_ZH = [  # argparse 的英文报错 → 中文，按顺序替换；没覆盖到的句式保留原文
    (r"^the following arguments are required: ", "缺少必填参数："),
    (r"^one of the arguments (.+) is required$", r"必须提供以下参数之一：\1"),
    (r"^unrecognized arguments: ", "无法识别的参数："),
    (r"^ambiguous option: (\S+) could match ", r"选项 \1 有歧义，可能是："),
    (r"^argument (\S+): ", r"参数 \1："),
    (r"invalid choice: (.+) \(choose from (.+)\)$", r"取值 \1 无效，可选：\2"),
    (r"invalid \S+ value: ", "无效的值："),
    (r"expected one argument$", "缺少取值"),
    (r"not allowed with argument ", "不能与以下参数同时使用："),
]


class ArgumentParser(argparse.ArgumentParser):
    """用法错误用中文写到 stderr，退出码仍为 2（与 argparse 一致）。"""

    def error(self, message: str):
        for pattern, zh in _ARGPARSE_ZH:
            message = re.sub(pattern, zh, message)
        sys.stderr.write(self.format_usage().replace("usage: ", "用法：", 1))
        self.exit(2, f"错误：{message}\n")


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


# 以下函数需要 pandas，在函数内延迟导入；akshare 只在实时模式导入
ALIASES = {
    "trade_calendar": ["calendar_trade_date_hist_sina", "tool_trade_date_hist_sina"],
    "a_spot": ["stock_zh_a_spot_em"], "index_spot": ["stock_zh_index_spot_em"],
    "sector_flow_rank": ["stock_fund_flow_sector_rank_em", "stock_sector_fund_flow_rank"],
    "hsgt_hist": ["stock_hsgt_hist_em"], "hsgt_summary": ["stock_hsgt_fund_flow_summary_em"],
    "zt_pool": ["stock_zt_pool_em"], "zt_broken": ["stock_zt_pool_zbgc_em"],
    "zt_down": ["stock_zt_pool_dtgc_em"], "zt_previous": ["stock_zt_pool_previous_em"],
    "a_hist": ["stock_zh_a_hist_em", "stock_zh_a_hist"], "hk_hist": ["stock_hk_hist_em", "stock_hk_hist"],
    "dividend_plan": ["stock_fhps_em"], "report_schedule": ["stock_yysj_em"],
    "earnings_forecast": ["stock_yjyg_em"], "index_pe": ["stock_index_pe_lg"], "index_pb": ["stock_index_pb_lg"],
    # 备用源：主源走东方财富 push2 行情服务器，按 IP 限流很严；备用源不经过 push2，口径不同，由 with_backup 启用
    "a_spot_dc": ["stock_value_all_em"], "a_hist_tx": ["stock_zh_a_hist_tx"],
    "ths_industry_flow": ["ths_fund_flow_industry"], "ths_concept_flow": ["ths_fund_flow_concept"],
}
DEFAULT_KWARGS = {"index_spot": {"symbol": "沪深重要指数"}, "report_schedule": {"symbol": "沪深A股"}}
DC_URL = "https://datacenter-web.eastmoney.com/api/data/v1/get"
DC_VALUE_COLUMNS = {"TRADE_DATE": "交易日", "SECURITY_CODE": "代码", "SECURITY_NAME_ABBR": "名称", "CLOSE_PRICE": "最新价",
                    "CHANGE_RATE": "涨跌幅", "TOTAL_MARKET_CAP": "总市值", "PE_TTM": "市盈率-TTM"}
SPOT_BACKUP_NOTE = ("已改用东方财富数据中心的日终估值数据（报告日期为该数据的交易日）：价格为收盘价，没有成交额，"
                    "停牌股无法区分（计入平盘），市盈率为 TTM")


def _dc_get(params: dict):
    """东方财富数据中心（datacenter-web，不经过 push2）的一次查询，返回 result；没有数据时为 None。"""
    import requests

    r = requests.get(DC_URL, params={**params, "source": "WEB", "client": "WEB"}, timeout=15)
    r.raise_for_status()
    return r.json()["result"]


def stock_value_all_em():
    """全部 A 股最近一个已发布交易日的估值分析（收盘价、涨跌幅、总市值、市盈率 TTM），日终数据。"""
    import pandas as pd

    base = {"reportName": "RPT_VALUEANALYSIS_DET", "columns": ",".join(DC_VALUE_COLUMNS)}
    head = _dc_get({**base, "filter": f"(TRADE_DATE>='{today_cn() - timedelta(days=30)}')",
                    "sortColumns": "TRADE_DATE", "sortTypes": "-1", "pageSize": "1", "pageNumber": "1"})
    if not head or not head.get("data"):
        return pd.DataFrame()
    day = str(head["data"][0]["TRADE_DATE"])[:10]
    # 缺页、空记录、重复页、分页信息中途变化都意味着不是全市场，宁可报错（fetch 会重试）也不返回部分数据
    rows, seen, page, pages, count = [], set(), 1, 1, None
    while page <= pages:
        res = _dc_get({**base, "filter": f"(TRADE_DATE='{day}')", "sortColumns": "SECURITY_CODE", "sortTypes": "1",
                       "pageSize": "5000", "pageNumber": str(page)})
        if not res or not res.get("data"):
            raise DataError(f"东方财富数据中心分页不完整：共 {pages} 页，第 {page} 页没有返回数据")
        if page == 1:
            pages, count = res["pages"], res.get("count")
            if type(pages) is not int or pages < 1:
                raise DataError(f"东方财富数据中心分页信息无效：第 1 页有数据，却返回共 {pages!r} 页")
        elif (res["pages"], res.get("count")) != (pages, count):
            raise DataError(f"东方财富数据中心分页信息前后不一致：第 1 页为共 {pages} 页 {count} 条，"
                            f"第 {page} 页变成共 {res['pages']} 页 {res.get('count')} 条")
        for row in res["data"]:
            code = str(row.get("SECURITY_CODE") or "")
            if not re.fullmatch(r"\d{6}", code) or str(row.get("TRADE_DATE"))[:10] != day:
                raise DataError(f"东方财富数据中心第 {page} 页有无效记录（代码或交易日不符）：{str(row)[:200]}")
            if code in seen:
                raise DataError(f"东方财富数据中心第 {page} 页重复返回了股票 {code}，分页不可靠")
            seen.add(code)
        rows += res["data"]
        page += 1
    if count not in (None, len(rows)):
        raise DataError(f"东方财富数据中心分页不完整：共 {count} 条记录，只拿到 {len(rows)} 条")
    df = pd.DataFrame(rows, columns=list(DC_VALUE_COLUMNS)).rename(columns=DC_VALUE_COLUMNS)
    df["交易日"] = df["交易日"].astype(str).str[:10]
    return df


THS_FLOW_URL = "http://data.10jqka.com.cn/funds/{board}/{period}field/tradezdf/order/desc/page/{page}/ajax/1/free/1/"
THS_FLOW_PERIODS = {"即时": "", "5日排行": "board/5/", "10日排行": "board/10/"}
THS_FLOW_COLUMNS = {"涨跌幅": "行业-涨跌幅", "涨跌幅.1": "领涨股-涨跌幅", "流入资金(亿)": "流入资金",  # 与 akshare 的列名一致
                    "流出资金(亿)": "流出资金", "净额(亿)": "净额", "当前价(元)": "当前价"}


def _ths_token() -> str:
    """同花顺请求头 hexin-v。akshare 自带的 ths.js 把 TOKEN_SERVER_TIME 写死在 2019 年，同花顺开启校验时拒绝这种令牌
    （HTTP 401 加反爬验证页，akshare 的 stock_fund_flow_industry 随后报 AttributeError）；浏览器里这个值是服务器当前时间。"""
    import py_mini_racer
    from akshare.datasets import get_ths_js

    js = Path(get_ths_js("ths.js")).read_text(encoding="utf-8")
    ctx = py_mini_racer.MiniRacer()
    ctx.eval(re.sub(r"TOKEN_SERVER_TIME\s*=\s*[\d.]+", f"TOKEN_SERVER_TIME = {time.time():.3f}", js, count=1))
    return ctx.call("v")


def _ths_get(url: str, referer: str) -> str:
    import requests

    # 同花顺页面经 CDN 缓存（Cache-Control: max-age=60）：源站暂时返回的空表被缓存后，按原 URL 重取拿到的仍是这张空表
    # （2026-12-07 11:35 行业「即时」第 1 页 30 秒内重取 3 次都是空表）。加时间戳参数直接取源站，同 jQuery 的 cache: false
    r = requests.get(f"{url}?_={int(time.time() * 1000)}", headers={"hexin-v": _ths_token(), "Referer": referer, "X-Requested-With": "XMLHttpRequest",
                                   "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                                                 "(KHTML, like Gecko) Chrome/90.0.4430.85 Safari/537.36"}, timeout=15)
    if r.status_code != 200 or "m-table" not in r.text:
        raise DataError(f"同花顺没有返回数据页（HTTP {r.status_code}，通常是反爬验证拒绝了请求）：{url}")
    return r.text


def ths_fund_flow(board: str, symbol: str):
    """同花顺板块资金流（board：hyzjl 行业、gnzjl 概念），列名与 akshare 的 stock_fund_flow_industry 相同。"""
    import pandas as pd

    frames, pages = [], 1
    while len(frames) < pages:
        k = len(frames) + 1
        url = THS_FLOW_URL.format(board=board, period=THS_FLOW_PERIODS[symbol], page=k)
        # 同花顺偶尔对某一页返回没有行、也没有页数的空表（2026-12-07 实测：行业「10日排行」第 1 页约 20 秒后恢复，
        # akshare 读不到页数就报 AttributeError），稍等重取。ponytail: 固定等 5/10/15 秒，空得更久就按下面的规则处理
        for wait in (5, 10, 15, None):
            table = pd.read_html(io.StringIO(text := _ths_get(url, f"http://data.10jqka.com.cn/funds/{board}/")))[0]
            if not table.empty or wait is None:
                break
            time.sleep(wait)
        m = re.search(r'class="page_info">\s*(\d+)/(\d+)\s*<', text)
        if k == 1 and m:
            pages = int(m[2])
        # 第 1 页有数据却没有页码时，无法确认后面还有没有页（行业约 2 页、概念约 8 页），不能把第 1 页当成全部板块
        if not table.empty and k == 1 and m is None:
            raise DataError("同花顺分页不可靠：第 1 页有数据但没有页码，无法确认排行是否完整")
        # 每个非空页的「当前页/总页数」都要与请求的页码和第 1 页的总页数一致，且总页数不小于当前页（1/0 无效）：
        # 总页数在取数途中变了（板块增减），按第 1 页的页数取完会悄悄漏掉板块。抛错后由 fetch 重取整份数据，仍不一致就退出 3
        if not table.empty and (m is None or (int(m[1]), int(m[2])) != (k, pages) or pages < k):
            raise DataError(f"同花顺分页不可靠：第 1 页显示共 {pages} 页，第 {k} 页显示"
                            f"{f'第 {m[1]}/{m[2]} 页' if m else '没有页码'}，页码与请求不符、超出总页数或取数途中板块列表变了")
        frames.append(table)
    df = pd.concat([f for f in frames if not f.empty] or frames, ignore_index=True).rename(columns=THS_FLOW_COLUMNS)
    # 中间页一直是空表（实测概念「即时」第 6 页持续数分钟）时，缺的名次在「序号」里留下空档，由调用方提示；
    # 末页为空、序号重复或乱序说明分页本身不可靠
    seq = pd.to_numeric(df["序号"], errors="coerce")
    if frames[-1].empty and pages > 1 or seq.isna().any() or not (seq.is_monotonic_increasing and seq.is_unique):
        raise DataError(f"同花顺分页不可靠：共 {pages} 页，末页为空或序号重复、乱序")
    return df


_LOCAL = {"stock_value_all_em": stock_value_all_em,  # akshare 里没有、由本模块实现的数据函数
          "ths_fund_flow_industry": lambda symbol: ths_fund_flow("hyzjl", symbol),
          "ths_fund_flow_concept": lambda symbol: ths_fund_flow("gnzjl", symbol)}


def with_backup(primary, backup, note: str):
    """先调 primary()，抛 DataError 时改调 backup()；返回 (结果, 提示或 None)。缺少依赖（ImportError）不换源。"""
    try:
        return primary(), None
    except DataError as e:
        first = e
    try:
        return backup(), f"主数据源获取失败（{first}），{note}"
    except DataError as e:
        raise DataError(f"{first}；备用数据源也失败：{e}") from e


def _nonempty(name: str, **kwargs):
    df = fetch(name, **kwargs)
    if df.empty:
        raise DataError(f"数据源返回空数据：{name}")
    return df


def spot_snapshot():
    """全部 A 股快照，返回 (表, 数据日期, 提示或 None)。主源 a_spot 是 push2 盘中快照（约 55 页，容易被限流），
    失败或为空时改用 a_spot_dc；备用表没有的「成交额」列填空，日期取数据里的交易日。"""
    def backup():
        df = _nonempty("a_spot_dc")
        days = [d for d in to_date(df[find_col(df, "交易日")]) if not _na(d)]
        if not days:
            raise DataError("a_spot_dc 中没有有效的交易日")
        return df.assign(成交额=math.nan), max(days)

    (df, as_of), note = with_backup(lambda: (_nonempty("a_spot"), today_cn()), backup, SPOT_BACKUP_NOTE)
    return df, as_of, note


def fetch(name: str, key: str | None = None, **kwargs):
    import pandas as pd

    if name not in ALIASES or (key is not None and not re.fullmatch(r"[A-Za-z0-9-]+", key)):
        raise ValueError(f"fetch 参数错误：name={name!r}, key={key!r}")
    if (d := replay_dir()) is not None:
        path = d / (f"{name}__{key}.csv" if key else f"{name}.csv")
        if not path.is_file():
            raise DataError(f"回放文件不存在：{path}")
        try:
            return pd.read_csv(path, dtype=str, encoding="utf-8-sig")
        except OSError as e:  # 例如 Windows 上被其他进程独占打开（PermissionError）
            raise DataError(f"回放文件无法读取：{path}：{e}") from e
        except ValueError as e:  # 含 ParserError、EmptyDataError、UnicodeDecodeError
            raise DataError(f"回放文件无法解析：{path}：{e}") from e

    import akshare as ak

    funcs = {n: getattr(ak, n, None) or _LOCAL.get(n) for n in ALIASES[name]}
    func_name = next((n for n, f in funcs.items() if f), None)
    if func_name is None:
        raise DataError(f"akshare 中找不到 {name} 对应的函数（尝试过：{'、'.join(ALIASES[name])}），"
                        "请升级：pip install -U akshare")
    args = {**DEFAULT_KWARGS.get(name, {}), **kwargs}
    for attempt in range(3):
        try:
            df = funcs[func_name](**args)
            break
        except Exception as e:
            # ponytail: 按报错文本识别 akshare 的「接口返回 null、没有数据」（如 data_json["result"]["pages"]）；
            # akshare 改了写法就退回下面的请求失败（退出码 3），不会把故障误报成空数据
            if isinstance(e, TypeError) and "'NoneType' object is not subscriptable" in str(e):
                return pd.DataFrame()
            if any(c.__name__ == "RateLimitError" for c in type(e).__mro__):  # akshare.exceptions.RateLimitError
                raise DataError(f"{name}（{func_name}）被数据源限流，已停止重试（重试会延长限流）："
                                f"{type(e).__name__}: {e}") from e
            if attempt == 2:
                raise DataError(f"{name}（{func_name}）请求失败：{type(e).__name__}: {e}") from e
            time.sleep(attempt + 1)
    if not isinstance(df, pd.DataFrame):
        raise DataError(f"{name}（{func_name}）返回的不是表格：{type(df).__name__}")
    if df.columns.empty:
        return pd.DataFrame()
    return pd.read_csv(io.StringIO(df.to_csv(index=False)), dtype=str)  # 与回放模式的类型保持一致


def to_num(series):
    """inf、-inf 也当缺失：数据源的数值列不会是无穷大，留着会让 int() 溢出、分位和均值失真。"""
    import pandas as pd
    return pd.to_numeric(series, errors="coerce").replace([math.inf, -math.inf], math.nan)


def to_date(series):
    import pandas as pd
    return pd.to_datetime(series, errors="coerce").dt.date


def find_col(df, suffix: str) -> str:
    if suffix in df.columns:
        return suffix
    col = next((c for c in df.columns if str(c).endswith(suffix)), None)
    if col is None:
        raise DataError(f"数据中找不到以「{suffix}」结尾的列，现有列：{'、'.join(map(str, df.columns))}")
    return col


def latest_trade_date(on_or_before: date) -> date:
    df = fetch("trade_calendar")
    days = [d for d in to_date(df[find_col(df, "trade_date")]) if not _na(d) and d <= on_or_before]
    if not days:
        raise DataError(f"交易日历中没有 {on_or_before} 及之前的交易日")
    return max(days)
