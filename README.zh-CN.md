# ashare-skills

**给 Claude Code / Codex 用的 A 股、港股分析技能包，共 10 个技能。对 Agent 说一句「帮我做今天的收盘复盘」，就能拿到一份用免费数据算出来的中文报告，不需要任何 API key。**

[English](README.md) | 简体中文

<p align="center">
  <img src="docs/images/limit-up-review.png" width="720" alt="涨停复盘报告：涨停、炸板、跌停家数，封板率，连板梯队和行业分布">
</p>
<p align="center"><sub>涨停复盘技能的真实输出：回放模式，使用仓库自带的合成演示数据，不联网。</sub></p>

每个技能是一个目录，内含 `SKILL.md`（何时用、怎么跑、怎么解读）和一个 Python 脚本。脚本通过 [AKShare](https://github.com/akfamily/akshare) 获取免费数据，不需要 API key 或付费账号。每次运行都会在 stdout 打印一份中文 Markdown 报告，并保存同样的报告和一份结构化 JSON。所有数字都由脚本算出，Agent 只负责选技能、拼参数和解读结果。

## 特性

- **免费，不用 key。** 行情数据全部通过 AKShare 从公开免费数据源获取。仓位计算和交易日志只用 Python 标准库。
- **覆盖整条链路，而不是一个接口。** 每日复盘（大盘宽度、板块轮动、涨停复盘、沪深港通）、个股（技术面、股息筛选、财报日历）、估值（ETF 的 PE / PB 分位）、风控（仓位计算）和记账（交易日志）。
- **按 A 股规则设计。** 涨跌停、T+1、科创板 200 股起买、北交所、港股每手股数，以及 2024-08-19 起北向资金披露规则的调整（没披露的数据显示「未披露」，绝不显示为 0）。
- **数字由脚本算，不让大模型拍脑袋。** 每个 `SKILL.md` 都写明了每个数字的计算口径；每次运行都保存一份 Markdown 报告和一份 JSON，方便自己的程序继续加工。
- **一条命令安装。** 支持 Claude Code 插件市场和 `npx skills add`，Codex 等 Agent 也能用。
- **出错就明说，用中文说。** 退出码清晰，错误信息是中文，不打印堆栈。东方财富限流时，有 4 个技能会自动改用备用数据源，并在报告里写明。

| 技能 | 作用 | 是否联网 |
|---|---|---|
| `ashare-market-breadth` | 大盘宽度：涨跌家数、9 档涨跌幅分布、主要指数 | 是 |
| `ashare-sector-rotation` | 板块轮动：行业 / 概念涨跌幅排行、主力资金、轮动象限 | 是 |
| `ashare-connect-flow` | 沪深港通资金（南向 / 北向） | 是 |
| `ashare-limit-up-review` | 涨停 / 炸板复盘：封板率、连板梯队、行业分布 | 是 |
| `ashare-technical-analysis` | 个股技术面（A 股与港股）：均线、MACD、RSI、布林带、ATR、关键价位 | 是 |
| `ashare-dividend-screener` | 股息率筛选 | 是 |
| `ashare-position-sizer` | 仓位与止损计算 | 否（仅标准库） |
| `ashare-trade-journal` | 交易日志与绩效统计 | 否（仅标准库） |
| `ashare-earnings-calendar` | 财报日历与业绩预告 | 是 |
| `ashare-etf-valuation` | ETF 估值分位（跟踪指数的 PE / PB 历史分位） | 是 |

## 快速开始

需要 Python 3.10 或更高版本。

```powershell
git clone https://github.com/zhushen12580/ashare-skills.git
cd ashare-skills
python -m pip install -r requirements.txt
```

`requirements.txt` 会安装 `akshare` 和 `pandas`。仓位计算和交易日志两个技能都不需要它们。

装好之后马上就能离线看一份报告（用的是自带演示数据，生成的就是上面截图里那份）：

```bash
ASHARE_SKILLS_FIXTURES=tests/fixtures/demo python skills/ashare-limit-up-review/scripts/limit_up_review.py --date 20261120 --output-dir out
```

PowerShell：

```powershell
$env:ASHARE_SKILLS_FIXTURES="tests/fixtures/demo"; python skills/ashare-limit-up-review/scripts/limit_up_review.py --date 20261120 --output-dir out; Remove-Item Env:ASHARE_SKILLS_FIXTURES
```

去掉 `ASHARE_SKILLS_FIXTURES` 和 `--date`，就会联网获取最近一个交易日的实时数据。

## 安装

用下面三种方式之一把技能接入 Agent。

**Claude Code 插件市场。** 在 Claude Code 里运行：

```text
/plugin marketplace add zhushen12580/ashare-skills
/plugin install ashare-skills@ashare-skills
```

**`npx skills add`**（Claude Code、Codex 等 Agent 通用）：

```powershell
npx skills add zhushen12580/ashare-skills
npx skills add zhushen12580/ashare-skills -a codex
```

在本地 clone 里预览技能列表、不安装：

```powershell
npx skills add . --list
```

**手动复制。** 把任意一个 `skills/<技能名>` 目录复制到项目的 `.claude/skills/` 下（想让所有项目都能用，就复制到 `~/.claude/skills/`）。每个技能目录都自带一份 `ashare_common.py`，可以单独使用。在 clone 的根目录下，把 `$projectPath` 改成你自己的项目路径，然后运行：

```powershell
$projectPath = "D:\code\my-project"
New-Item -ItemType Directory -Force "$projectPath\.claude\skills"
Copy-Item -Recurse -Force "skills\ashare-technical-analysis" "$projectPath\.claude\skills\"
```

## 使用

### 对 Agent 说

收盘（北京时间 15:00）之后，对 Agent 说：

```text
用 ashare 技能做今天的收盘复盘
```

Agent 会依次运行大盘宽度、板块轮动、涨停复盘和沪深港通资金四个技能，阅读四份报告，再总结当天的市场情绪、主线板块和资金动向，并保留免责声明。其他可用的说法：「600519 技术面怎么样」「沪深300 现在贵不贵」「筛一下股息率 4% 以上的股票」「10 万本金、1% 风险，10 元买 9.5 止损能买多少股」。

### 回放演示（不联网）

设置环境变量 `ASHARE_SKILLS_FIXTURES` 之后，脚本会读取 `tests/fixtures/demo/` 下的演示数据（交易日 2026-11-20），不再联网。这种模式下报告开头会有「回放模式」提示。PowerShell：

```powershell
$env:ASHARE_SKILLS_FIXTURES="tests/fixtures/demo"
python skills/ashare-market-breadth/scripts/market_breadth.py --output-dir out
python skills/ashare-limit-up-review/scripts/limit_up_review.py --date 20261120 --output-dir out
python skills/ashare-technical-analysis/scripts/technical_analysis.py --code 600519 --date 20261120 --output-dir out
python skills/ashare-etf-valuation/scripts/etf_valuation.py --code 510300 --date 20261120 --output-dir out
Remove-Item Env:ASHARE_SKILLS_FIXTURES
```

bash：

```bash
export ASHARE_SKILLS_FIXTURES=tests/fixtures/demo
python skills/ashare-market-breadth/scripts/market_breadth.py --output-dir out
python skills/ashare-limit-up-review/scripts/limit_up_review.py --date 20261120 --output-dir out
python skills/ashare-technical-analysis/scripts/technical_analysis.py --code 600519 --date 20261120 --output-dir out
python skills/ashare-etf-valuation/scripts/etf_valuation.py --code 510300 --date 20261120 --output-dir out
unset ASHARE_SKILLS_FIXTURES
```

大盘宽度是实时快照接口，没有历史数据，所以即使在回放模式下，报告日期也是运行当天。

<details>
<summary>600519 技术面报告（回放模式，合成演示数据）</summary>
<p align="center"><img src="docs/images/technical-analysis.png" width="640" alt="技术面报告：均线、MACD、RSI、布林带、ATR 止损参考和 52 周高低点"></p>
</details>

[`.env.example`](.env.example) 里说明了这个开关。它是唯一的环境变量，不需要任何 API key。脚本不会读取 `.env` 文件，请像上面那样在 shell 里设置。

### 离线技能

10 万元资金、1% 风险、10 元买入、9.5 元止损的仓位计算（结果：2000 股，20 手）：

```powershell
python skills/ashare-position-sizer/scripts/position_sizer.py --capital 100000 --risk-pct 1 --entry 10 --stop 9.5 --output-dir out
```

记一笔交易，再生成绩效报告（胜率、盈亏比、当前持仓）：

```powershell
python skills/ashare-trade-journal/scripts/trade_journal.py add --journal out/j.csv --date 2026-11-02 --code 000001 --side buy --price 10 --qty 1000 --fee 5
python skills/ashare-trade-journal/scripts/trade_journal.py report --journal out/j.csv --output-dir out
```

不传 `--journal` 时，日志文件是当前目录下的 `trade_journal.csv`。它用带 BOM 的 UTF-8 写入，Excel 可以直接打开。A 股和港股记在同一个日志里时，金额按币种（人民币元 / 港元）分别统计，不做汇率换算。

### 输出约定

- stdout 只输出 Markdown 报告。「已保存：…」之类的提示写到 stderr。
- 每次生成报告，都会在 `reports/`（用 `--output-dir` 修改）下写入 `<技能名>[_<key>]_<YYYYMMDD>.md` 和同名 `.json`，同一天重复运行会覆盖。唯一的例外是 `trade_journal.py add`：它只在日志里追加一行，并打印一行确认。JSON 包含 `skill`、`version`、`generated_at`、`as_of`、`params`、`data`、`warnings` 和 `disclaimer`。
- 缺失就是缺失：Markdown 里显示「未披露」或「-」，JSON 里是 `null`，绝不显示为 0。
- 每份报告的最后一节都是 `## 免责声明`。
- 每个脚本都支持 `--help`。

| 退出码 | 含义 |
|---|---|
| 0 | 成功 |
| 2 | 用法或输入错误，例如无法识别的股票代码 |
| 3 | 数据源错误：网络故障、被限流、AKShare 接口变更、回放文件缺失或数据为空 |
| 4 | 缺少依赖：请运行 `pip install akshare pandas` |

错误信息用中文写到 stderr，不打印 Python 堆栈。

## 工作原理

```text
Agent ── 读取 ──> skills/<技能名>/SKILL.md     何时用、运行命令、怎么解读输出
      ── 运行 ──> skills/<技能名>/scripts/*.py
                    fetch() ──> AKShare（实时）  或  $ASHARE_SKILLS_FIXTURES 下的 CSV（回放）
                    计算 ──> emit() ──> stdout 输出 Markdown，--output-dir 下写入 <技能名>[_<key>]_<日期>.md / .json
```

- 公共逻辑都在 `shared/ashare_common.py`。`fetch()` 把逻辑数据名映射到 AKShare 函数（AKShare 不同版本的函数名会变，所以会依次尝试几个候选名）；回放模式下改读 CSV；实时请求最多尝试 3 次，但遇到限流立即停止，因为限流期间重试只会延长封禁。`emit()` 拼装报告、加上回放提示和免责声明，并写出 `.md` 和 `.json`。`run()` 把各类错误映射成退出码 2 / 3 / 4。
- akshare 只在实时模式下导入，pandas 只在需要时导入，所以两个离线技能只靠标准库就能运行。
- 每个技能都自带一份 `ashare_common.py`，单独复制一个技能目录也能用。有测试检查每份副本都和 `shared/ashare_common.py` 逐字节相同。
- 「今天」按 UTC+8 计算；stdout 强制使用 UTF-8，Windows 上用管道或重定向时中文也不会乱码。

## 运行测试与参与开发

```powershell
python -m pip install -r requirements-dev.txt
python -m pytest
python -m pytest --cov=skills --cov=shared --cov-report=term
python -m pytest -m online
python -m ruff check .
```

- `python -m pytest` 完全离线，基于演示数据运行。联网冒烟测试默认被取消选择（deselected）。
- `python -m pytest -m online` 是可选的，需要联网，每个联网技能发一次真实请求（共 8 个）。东方财富经常对短时间内请求较多的 IP 限流（`Push2RateLimitError`），大盘宽度、股息筛选、板块轮动和 A 股技术面会改用不经过 push2 的备用数据源（东方财富数据中心、同花顺、腾讯），并在报告的提示里说明口径变化；其他受影响的技能会以退出码 3 结束，stderr 提示「被数据源限流」，对应的测试失败。第一次限流通常约 5 分钟后解除，但限流期间重试会延长时间，有时达到 40 分钟以上。
- 覆盖率低于 80% 时，带覆盖率的那次运行会失败（`pyproject.toml` 中的 `fail_under`）。
- `shared/ashare_common.py` 是公共模块唯一的源文件。修改之后要运行 `python tools/sync_common.py`，把它复制到每个 `skills/*/scripts/`，并把这些副本一起提交。只要有一份副本不同，测试就会失败。

```powershell
python tools/sync_common.py
```

## 数据来源与免责声明

数据来自 AKShare 封装的公开免费数据源：东方财富（行情、板块资金、沪深港通、涨停池、分红、财报日历）、新浪（交易日历）和乐咕乐股（指数 PE / PB 历史）。这些数据可能有延迟、缺失，接口也可能随时变化。

`tests/fixtures/demo/` 下的 CSV 是合成数据，由 `tools/make_demo_fixtures.py` 按 AKShare 真实的列名确定性生成，只用于演示，不是真实行情。维护者可以用 `tools/record_fixtures.py` 录制真实数据，详见 `tests/fixtures/demo/README.md`。

每份报告都带有这段免责声明：

> 本报告由开源脚本基于 AKShare 获取的公开免费数据自动生成，仅供学习与研究参考，不构成任何投资建议。数据可能存在延迟、缺失或错误，请以交易所和上市公司公告为准。投资有风险，入市需谨慎。

## 许可证

MIT，见 [LICENSE](LICENSE)。

Built with Claude Code & Codex
