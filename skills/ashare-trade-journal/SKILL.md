---
name: ashare-trade-journal
description: 交易日志与绩效统计。把每笔买卖记进本地 CSV 交易日志（写入前按日期重放校验，卖出不能超过持仓），并按 FIFO 撮合平仓，统计平仓笔数、已实现盈亏、胜率、盈亏比、最大单笔亏损、按代码汇总和当前持仓的含费成本均价。纯本地计算，无需联网和 API key。触发语如「记一笔交易」「交易日志」「胜率」「盈亏比」「我这个月做得怎么样」。
---

# 交易日志与绩效统计

## 何时使用

- 用户成交了一笔买入或卖出，想记下来（「记一笔交易」「今天 10 块买了 1000 股平安银行」）。
- 用户想复盘自己的交易绩效：胜率、盈亏比、已实现盈亏、最大单笔亏损、哪只股票赚得多。
- 常与 ashare-position-sizer 搭配：先用仓位技能算出计算股数，成交后用本技能记账，定期出绩效报告。
- 只支持普通买入、卖出（做多），不支持做空。

## 依赖

仅标准库。不需要 akshare、pandas，也不需要联网。

## 运行

记一笔交易（`add` 只追加日志、打印一行确认，不生成报告文件）：

```
python "${CLAUDE_SKILL_DIR}/scripts/trade_journal.py" add --journal trade_journal.csv --date 2026-11-02 --code 000001 --side buy --price 10 --qty 1000 --fee 5
python "${CLAUDE_SKILL_DIR}/scripts/trade_journal.py" add --journal trade_journal.csv --date 2026-11-10 --code 000001 --side sell --price 11 --qty 1000 --fee 10 --note 止盈
```

生成绩效报告：

```
python "${CLAUDE_SKILL_DIR}/scripts/trade_journal.py" report --journal trade_journal.csv
python "${CLAUDE_SKILL_DIR}/scripts/trade_journal.py" report --journal trade_journal.csv --start 2026-11-01 --end 2026-11-30
```

如果 Agent 不替换 `${CLAUDE_SKILL_DIR}`，就改用本 SKILL.md 所在目录的路径。macOS / Linux 上可以用 `python3`。`--journal` 是相对当前目录的路径，同一个用户请始终用同一个日志文件。报告打印到 stdout，同时保存到 `--output-dir`（默认 `reports`）下的 `ashare-trade-journal_YYYYMMDD.md` 和同名 `.json`。

## 参数

`add` 子命令：

| 参数 | 说明 |
|---|---|
| `--journal` | 交易日志 CSV 路径，默认 `trade_journal.csv`；不存在时自动创建（含父目录） |
| `--date` | 成交日期，YYYY-MM-DD（也接受 YYYYMMDD），默认今天 |
| `--code` | 股票代码（必填），如 `000001`、`sh600519`、`00700`，会归一化后保存 |
| `--side` | `buy` 或 `sell`（必填） |
| `--price` | 成交价（必填，大于 0） |
| `--qty` | 成交股数（必填，正整数） |
| `--fee` | 这笔交易的费用合计（佣金、印花税、过户费等），默认 0 |
| `--note` | 备注，可选。以 `=`、`+`、`-`、`@`、制表符或单引号开头时，写入 CSV 会在前面加一个单引号，Excel 打开时按文本显示、不当成公式；读取日志时自动去掉。以 `-` 开头的备注要写成 `--note=-止损` |

`report` 子命令：

| 参数 | 说明 |
|---|---|
| `--journal` | 交易日志 CSV 路径，默认 `trade_journal.csv` |
| `--start` / `--end` | 只统计卖出日期落在区间内的平仓记录；`--end` 同时作为报告日期，不传时为今天 |
| `--output-dir` | 报告目录，默认 `reports` |

日志 CSV 的列固定为 `date,code,side,price,qty,fee,note`，UTF-8（带 BOM）编码，可以用 Excel 打开查看；手工编辑后请另存为「CSV UTF-8」。

退出码：0 成功；2 输入错误（例如卖出数量超过当时持仓、日期格式不对、日志文件找不到或格式不对），错误信息为中文，写在 stderr，此时日志文件不会被改动。

## 输出解读

- 先看「绩效汇总」里的**平仓笔数**、**已实现盈亏合计**、**胜率**和**盈亏比**，再看**最大单笔亏损**。
- 口径：每条卖出记录算一笔平仓，按 FIFO 撮合之前的买入批次；平仓盈亏 =（卖出金额 − 卖出费用）−（撮合到的买入金额 + 按股数分摊的买入费用）。盈亏为 0 的平仓计入笔数，但既不算盈利也不算亏损。
- 盈亏比 = 平均盈利 ÷ |平均亏损|；没有盈利笔或没有亏损笔时显示 `-`。
- 每笔平仓、按代码汇总和当前持仓都带币种（JSON 中为 `currency`：`CNY` 或 `HKD`），金额就是该币种的金额。
- 「当前持仓」列出剩余股数和含费成本均价，始终基于日志全部记录，不受 `--start` / `--end` 影响。
- 概括示例：「11 月共平仓 2 笔，已实现盈亏 725.00 元，胜率 50.00%，盈亏比 3.79，最大单笔亏损 -260.00 元；当前仍持有 600519 共 100 股，含费成本均价 1500.05 元。」

## 局限

- 不接实时行情，因此不计算浮动盈亏，也不计算收益率曲线、回撤。
- 不导入券商对账单，不支持融资融券、做空，也不处理分红、送转、配股带来的成本和股数调整。
- 费用由用户自己填写，脚本不按费率自动计算佣金和印花税。
- 不做汇率换算。港股（港元）和 A 股（人民币元）记在同一个日志里时，金额按币种分别统计：JSON 的 `data.by_currency` 每个币种一项，`data.summary` 的 `currency` 和金额类字段（`total_pnl`、`avg_win`、`avg_loss`、`payoff_ratio`、`max_loss`）为 `null`；报告的「绩效汇总」改为按币种的表。

## 回答要求

- 必须保留报告末尾的免责声明。
- 不得给出买卖建议，不说「建议买入」「建议卖出」，只转述统计结果。
- 注明报告日期（报告标题中的日期）和统计区间，并说明这是基于用户自己记录的交易做的离线计算，不含实时行情。
- `add` 成功后，向用户复述脚本打印的「已记录：…」那一行；被拒绝时转述 stderr 中的中文原因。
