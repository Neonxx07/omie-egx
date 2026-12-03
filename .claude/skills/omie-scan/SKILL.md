---
name: omie-scan
description: >-
  EGX Scanner. Runs OMIE's daily scan (ADR 0048) over the private warehouse:
  every setup (20-day breakout and breakdown, RSI oversold and overbought) on
  every security, each signal with its record — how often it worked on this
  stock before, the base rate it must beat, a false-discovery-controlled
  q-value — sorted into actionable, no edge and insufficient evidence, with an
  entry, stop and target for actionable ones. Reads data already on this
  laptop; makes no EGX request. Use when the user says "scan EGX", "any
  signals today", "what's actionable", "anything to buy", "what fired",
  "run the scanner", or before /omie-check.
argument-hint: "[--horizon 20]"
---

# omie-scan

The scanner says BUY or SELL only as a signal that carries its record. Its
status is set by rule in `trader.signals`, never by the caller, and never by
you: report the status the tool printed.

Run from the project root:

```bash
.venv/bin/python tools/egx_trader.py scan                # 20-session horizon
.venv/bin/python tools/egx_trader.py scan --horizon 10
```

## What it reads and writes

| file | what |
| --- | --- |
| `egx_data/gold/adjusted_prices`, `egx_data/raw/daily/*/market-watch.json` | price history and the daily captures after it |
| `egx_data/gold/corporate_action_quarantine` | sessions excluded from every record |
| `egx_data/external/eodhd_bars` | the owner's vendor history, where EGX's is missing |
| `egx_data/trader/scan_<date>.json` | the full result it writes (private, gitignored) |

## The three statuses

| status | means | how to say it |
| --- | --- | --- |
| `actionable` | enough independent past firings, a hit rate above the base rate, and q ≤ the FDR limit across every security × setup tested — or a live journal verdict of "live edge" (ADR 0049) | a signal with an evidenced edge, with its plan |
| `no_edge` | enough history, not better than the base rate (or the live record contradicts it) | fired, and history says it is no better than any day |
| `insufficient_evidence` | too few past firings to say | fired, too little history to judge |

## Steps

1. Run the scan. Read the first line: how many securities, the **latest
   session held**, the horizon. If that session is not the last EGX trading
   day (EGX trades Sunday to Thursday), say the data is stale and that
   `/omie-brief` with a refresh, or the scheduled capture, brings it up to date.
2. Report actionable signals first, each with its headline, record and plan
   (entry, stop, target, reward to risk) exactly as printed, and every caveat
   under it.
3. Then the others as what they are. Zero actionable is a normal result: say
   "nothing survives the luck test today" and stop there. Do not go looking
   for a candidate among `no_edge` or `insufficient_evidence`.
4. Caveats matter: "no plan" means the two-sigma stop would risk too much of
   the entry; "not on the short-selling list" means a SELL is a signal to
   exit a holding, not to open a short.
5. If the user wants to act on an actionable signal, the next step is
   `/omie-check` for that exact trade.

## Example

```
EGX Trader scan — 47 securities, latest session 2026-10-28, horizon 20 sessions
== actionable (1)
  AAAA: BUY — breakout_20d; worked 41/60 (68%, 90% CI 58%–77%) vs base rate 51% over 20 sessions; q=0.03 of 188 tested | plan: entry 10.2, stop 9.4, target 11.8 (1:2)
== no_edge (1)
  BBBB: no edge — rsi_oversold; worked 28/54 (52%, 90% CI 41%–63%) vs base rate 46% over 20 sessions; q=0.98 of 188 tested
== insufficient_evidence (1)
  CCCC: rsi_oversold fired — insufficient evidence (6 past occurrences)
```

(Synthetic tickers: EGX data is never written into the repository, ADR 0046.)

## What it never does

- Never calls `no_edge` or `insufficient_evidence` a recommendation, and never
  upgrades a status.
- Never uses ESTHMR (the `esthmr` MCP server in `.mcp.json`) as an input to
  a signal or to its interpretation: its terms forbid turning its data into
  trading advice (ADR 0048 §5). If the user wants ESTHMR context, keep it in a
  separate, labelled answer.
- Never publishes a scan: no artifact, no upload, no message to another
  service, no commit of `egx_data/`. EGX data is private research (ADR 0046).
- Never places an order. OMIE has no broker connection.

## Safety

- A signal is a statistic with its record, not a forecast and not financial advice.
- Every figure is from data on this laptop, dated by the session it came from.
