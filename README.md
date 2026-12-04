# ashare-skills

**10 China A-share & Hong Kong stock analysis skills for Claude Code and Codex. Ask for today's market review in Chinese, get a report built from free data. No API key.**

English | [简体中文](README.zh-CN.md)

<p align="center">
  <img src="docs/images/limit-up-review.png" width="720" alt="Limit-up review report: limit-up, broken-board and limit-down counts, seal rate, consecutive-board ladder and industry mix">
</p>
<p align="center"><sub>Actual output of the limit-up review skill, run in replay mode on the bundled synthetic demo data (no network needed).</sub></p>

Each skill is a directory with a `SKILL.md` (when to use it, how to run it, how to read the result) and a Python script. The scripts pull free data through [AKShare](https://github.com/akfamily/akshare), so no API key or paid account is needed, and every run prints a Chinese Markdown report and saves the same report plus a structured JSON file. All numbers are computed by the scripts; the agent only picks the skill, builds the arguments and explains the output.

## Features

- **Free, no key.** All market data comes from free public sources through AKShare. The position sizer and the trade journal use only the Python standard library.
- **The whole routine, not one endpoint.** Daily review (breadth, sectors, limit-ups, Stock Connect), stock checks (technicals, dividend screener, earnings calendar), valuation (ETF PE / PB percentile), risk (position sizer) and bookkeeping (trade journal).
- **A-share rules built in.** Price limits, T+1, the 200-share minimum on the STAR Market, the Beijing Stock Exchange, Hong Kong board lots, and the northbound disclosure change of 2024-08-19 (undisclosed figures show as 「未披露」, never as 0).
- **Numbers from scripts, not from the model.** Every `SKILL.md` documents how each figure is calculated, and every run saves a Markdown report plus a JSON file you can feed to your own code.
- **One-command install.** Claude Code plugin marketplace or `npx skills add` (Codex and other agents too).
- **Fails loudly, in Chinese.** Clear exit codes and Chinese error messages without tracebacks. When Eastmoney rate-limits you, four skills switch to a backup source and say so in the report.

| Skill | What it does | Network |
|---|---|---|
| `ashare-market-breadth` | Market breadth: advancers / decliners, 9-bucket change distribution, major indices | Yes |
| `ashare-sector-rotation` | Sector rotation: industry / concept gainers and losers, main-force fund flow, rotation quadrants | Yes |
| `ashare-connect-flow` | Stock Connect flows (southbound / northbound) | Yes |
| `ashare-limit-up-review` | Limit-up / broken-board review: seal rate, consecutive-board ladder, industry mix | Yes |
| `ashare-technical-analysis` | Single-stock technicals (A-share and HK): MA, MACD, RSI, Bollinger Bands, ATR, key levels | Yes |
| `ashare-dividend-screener` | Dividend-yield screener | Yes |
| `ashare-position-sizer` | Position size and stop-loss calculator | No (standard library only) |
| `ashare-trade-journal` | Trade journal and performance stats | No (standard library only) |
| `ashare-earnings-calendar` | Earnings calendar and earnings preannouncements | Yes |
| `ashare-etf-valuation` | ETF valuation percentile (PE / PB history of the tracked index) | Yes |

## Quick start

Requires Python 3.10 or newer.

```powershell
git clone https://github.com/zhushen12580/ashare-skills.git
cd ashare-skills
python -m pip install -r requirements.txt
```

`requirements.txt` installs `akshare` and `pandas`. The position sizer and the trade journal need neither.

See a report right away, offline, on the bundled demo data (this produces the report in the screenshot above):

```bash
ASHARE_SKILLS_FIXTURES=tests/fixtures/demo python skills/ashare-limit-up-review/scripts/limit_up_review.py --date 20261120 --output-dir out
```

In PowerShell:

```powershell
$env:ASHARE_SKILLS_FIXTURES="tests/fixtures/demo"; python skills/ashare-limit-up-review/scripts/limit_up_review.py --date 20261120 --output-dir out; Remove-Item Env:ASHARE_SKILLS_FIXTURES
```

Drop `ASHARE_SKILLS_FIXTURES` and the `--date` to get live data for the latest trading day.

## Installation

Connect the skills to your agent in one of three ways.

**Claude Code plugin marketplace.** Inside Claude Code, run:

```text
/plugin marketplace add zhushen12580/ashare-skills
/plugin install ashare-skills@ashare-skills
```

**`npx skills add`** (Claude Code, Codex and other agents):

```powershell
npx skills add zhushen12580/ashare-skills
npx skills add zhushen12580/ashare-skills -a codex
```

To preview the skills from a local clone without installing anything:

```powershell
npx skills add . --list
```

**Manual copy.** Copy any single `skills/<name>` directory into your project's `.claude/skills/` (or `~/.claude/skills/` for all projects). Each skill directory is self-contained and ships its own copy of `ashare_common.py`, so one skill works without the others. From the root of your clone, set `$projectPath` to your own project and run:

```powershell
$projectPath = "D:\code\my-project"
New-Item -ItemType Directory -Force "$projectPath\.claude\skills"
Copy-Item -Recurse -Force "skills\ashare-technical-analysis" "$projectPath\.claude\skills\"
```

## Usage

### Ask your agent

After the market closes (15:00 China time), ask in Chinese:

```text
用 ashare 技能做今天的收盘复盘
```

The agent runs market breadth, sector rotation, limit-up review and Stock Connect flows, reads the four reports, and sums up market sentiment, leading sectors and fund flows, keeping the disclaimer. Other prompts that work: 「600519 技术面怎么样」, 「沪深300 现在贵不贵」, 「筛一下股息率 4% 以上的股票」, 「10 万本金、1% 风险，10 元买 9.5 止损能买多少股」.

### Replay demo (no network)

Set `ASHARE_SKILLS_FIXTURES` and the scripts read the demo data in `tests/fixtures/demo/` (trading day 2026-11-20) instead of going online. Reports in this mode start with a 「回放模式」 notice. PowerShell:

```powershell
$env:ASHARE_SKILLS_FIXTURES="tests/fixtures/demo"
python skills/ashare-market-breadth/scripts/market_breadth.py --output-dir out
python skills/ashare-limit-up-review/scripts/limit_up_review.py --date 20261120 --output-dir out
python skills/ashare-technical-analysis/scripts/technical_analysis.py --code 600519 --date 20261120 --output-dir out
python skills/ashare-etf-valuation/scripts/etf_valuation.py --code 510300 --date 20261120 --output-dir out
Remove-Item Env:ASHARE_SKILLS_FIXTURES
```

bash:

```bash
export ASHARE_SKILLS_FIXTURES=tests/fixtures/demo
python skills/ashare-market-breadth/scripts/market_breadth.py --output-dir out
python skills/ashare-limit-up-review/scripts/limit_up_review.py --date 20261120 --output-dir out
python skills/ashare-technical-analysis/scripts/technical_analysis.py --code 600519 --date 20261120 --output-dir out
python skills/ashare-etf-valuation/scripts/etf_valuation.py --code 510300 --date 20261120 --output-dir out
unset ASHARE_SKILLS_FIXTURES
```

Market breadth is a live snapshot with no history, so its report is dated the day you run it, even in replay mode.

<details>
<summary>Technical analysis report for 600519 (replay mode, synthetic demo data)</summary>
<p align="center"><img src="docs/images/technical-analysis.png" width="640" alt="Technical analysis report: moving averages, MACD, RSI, Bollinger Bands, ATR stop reference and 52-week range"></p>
</details>

[`.env.example`](.env.example) documents this switch. It is the only environment variable; no API key is needed. The scripts do not read `.env` files, so set the variable in your shell as shown above.

### Offline skills

Position size for 100,000 yuan of capital, 1% risk, entry 10 and stop 9.5 (result: 2000 shares, 20 lots):

```powershell
python skills/ashare-position-sizer/scripts/position_sizer.py --capital 100000 --risk-pct 1 --entry 10 --stop 9.5 --output-dir out
```

Record a trade, then build the performance report (win rate, payoff ratio = average win ÷ |average loss|, open positions):

```powershell
python skills/ashare-trade-journal/scripts/trade_journal.py add --journal out/j.csv --date 2026-11-02 --code 000001 --side buy --price 10 --qty 1000 --fee 5
python skills/ashare-trade-journal/scripts/trade_journal.py report --journal out/j.csv --output-dir out
```

Without `--journal`, the journal is `trade_journal.csv` in the current directory. It is written as UTF-8 with BOM so Excel opens it directly. When one journal holds both A-shares and HK stocks, money figures are reported per currency (CNY / HKD) with no FX conversion.

### Output contract

- stdout carries only the Markdown report. Messages such as 「已保存：…」 go to stderr.
- Each report run writes `<skill>[_<key>]_<YYYYMMDD>.md` and a `.json` with the same name to `reports/` by default (change it with `--output-dir`). A rerun on the same day overwrites them. The one exception is `trade_journal.py add`: it only appends a row to the journal and prints a one-line confirmation. The JSON has `skill`, `version`, `generated_at`, `as_of`, `params`, `data`, `warnings` and `disclaimer`.
- Missing data stays missing: it is shown as 「未披露」 or 「-」 in Markdown and `null` in JSON, never as 0.
- Every report ends with a `## 免责声明` (disclaimer) section.
- Every script accepts `--help`.

| Exit code | Meaning |
|---|---|
| 0 | Success |
| 2 | Usage or input error, such as an unknown stock code |
| 3 | Data source error: network failure, rate limiting, AKShare API change, missing replay file, or empty data |
| 4 | Missing dependency: run `pip install akshare pandas` |

Errors are printed to stderr in Chinese, without a Python traceback.

## How it works

```text
agent ── reads ──> skills/<name>/SKILL.md      when to use it, the command, how to read the output
      ── runs ───> skills/<name>/scripts/*.py
                     fetch() ──> AKShare (live)  or  CSV files in $ASHARE_SKILLS_FIXTURES (replay)
                     compute ──> emit() ──> Markdown on stdout + <skill>[_<key>]_<date>.md / .json in --output-dir
```

- `shared/ashare_common.py` holds the shared plumbing. `fetch()` maps a logical data name to the AKShare function (trying alternative function names, since AKShare renames functions between versions), reads CSV files instead in replay mode, and tries each live request up to 3 times, but stops at once on a rate-limit error because retrying extends the block. `emit()` builds the report, adds the replay notice and the disclaimer, and writes the `.md` and `.json` files. `run()` turns errors into exit codes 2 / 3 / 4.
- AKShare is imported only in live mode and pandas only when needed, so the two offline skills run on the standard library alone.
- Each skill ships its own copy of `ashare_common.py`, so a single skill directory can be copied anywhere and still works. A test checks that every copy is byte-identical to `shared/ashare_common.py`.
- "Today" is computed in UTC+8, and stdout is forced to UTF-8 so Chinese text survives pipes and redirects on Windows.

## Running the tests

```powershell
python -m pip install -r requirements-dev.txt
python -m pytest
python -m pytest --cov=skills --cov=shared --cov-report=term
python -m pytest -m online
python -m ruff check .
```

- `python -m pytest` runs fully offline on the demo fixtures. The online smoke tests are deselected by default.
- `python -m pytest -m online` is optional. It needs network access and makes one real request per networked skill (8 in total). Eastmoney often rate-limits an IP that sends many requests in a short time (`Push2RateLimitError`); market breadth, the dividend screener, sector rotation and A-share technical analysis then switch to a non-push2 backup source (Eastmoney datacenter, Tonghuashun, Tencent) and say so in the report's warnings; other affected skills exit with code 3, stderr says 「被数据源限流」 (rate-limited by the data source), and their tests fail. The first block usually lifts after about 5 minutes, but retrying while blocked extends it, sometimes to 40 minutes or more.
- The coverage run fails if total coverage drops below 80% (`fail_under` in `pyproject.toml`).
- `shared/ashare_common.py` is the only source of the common module. After editing it, run `python tools/sync_common.py` to copy it into every `skills/*/scripts/`, and commit the copies together with it. A test fails if any copy differs.

```powershell
python tools/sync_common.py
```

## Data sources & disclaimer

The data comes from AKShare, which wraps public free sources: Eastmoney (东方财富) for quotes, sector flows, Stock Connect, limit-up pools, dividends and earnings calendars; Sina (新浪) for the trading calendar; and Legulegu (乐咕乐股) for index PE / PB history. These sources may be delayed, incomplete or changed without notice.

The CSV files in `tests/fixtures/demo/` are synthetic. They are generated deterministically by `tools/make_demo_fixtures.py` with AKShare's real column names. They are demo values, not real market data. Maintainers can record real data with `tools/record_fixtures.py`; see `tests/fixtures/demo/README.md`.

Every report carries this disclaimer:

> 本报告由开源脚本基于 AKShare 获取的公开免费数据自动生成，仅供学习与研究参考，不构成任何投资建议。数据可能存在延迟、缺失或错误，请以交易所和上市公司公告为准。投资有风险，入市需谨慎。

English translation: This report was generated automatically by open-source scripts from free public data obtained through AKShare. It is for learning and research only and does not constitute investment advice of any kind. The data may be delayed, incomplete or wrong; the exchanges and listed-company announcements are authoritative. Investing involves risk; enter the market with caution.

## License

MIT. See [LICENSE](LICENSE).

Built with Claude Code & Codex
