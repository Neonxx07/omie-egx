---
name: omie-brief
description: >-
  The OMIE Eye, the owner's daily EGX brief: the cash yardstick, the EGX 30
  regime and its record since 2005, the owner's switch rule, market breadth,
  value traded and flows, unusual volume, stock signals that survive the luck
  test, the portfolio and its risk budget, every actionable signal already
  pre-checked against the owner's rules, and the prediction journal's live
  record. Shows the latest saved brief by default; refreshes only when asked.
  Use when the user says "morning brief", "the Eye", "how's the market",
  "brief me", "what happened today on EGX", "how's my portfolio", or "refresh
  the brief".
argument-hint: "[refresh] [news]"
---

# omie-brief

The brief is computed by rule from OMIE's private data (`trader.eye`); its
bottom line is never written freehand, and neither is your summary of it.

Run from the project root:

```bash
ls egx_data/eye/                                   # saved briefs, brief_<date>.md
.venv/bin/python tools/omie_eye.py                 # refresh: build today's brief
.venv/bin/python tools/omie_eye.py --news          # also fetch today's EGX disclosures (1 request)
```

## Saved or refreshed

**Default: read the latest saved brief** (`egx_data/eye/brief_<date>.md`).
The schedule (`scripts/omie-eye-schedule`, 18:15 local by default) writes one
every evening, so a saved brief is usually current. No request is made.

**Refresh only when the user asks**, or when the latest brief is older than
the last EGX trading day (Sunday to Thursday) and they want today's. Say
first what a refresh does:

- imports the scheduled job's captures (a local copy);
- may make **EGX requests** to backfill price history, inside the shared
  collection lock and daily budget (EGX's appliance has refused at about 25 a
  day; the scheduled capture uses about 11), and stops at any refusal;
- may fetch split calendars and history from the owner's **EODHD**
  subscription, with the key from the macOS Keychain; it never prompts and
  never prints the key;
- with `--news`, one more EGX request for the day's disclosures;
- scores and extends the prediction journal (append-only, ADR 0049).

Never pass `--notify`; that is for the scheduled job.

## Steps

1. Find the latest brief and its date. If the user asked for a refresh (or
   agreed to one after you said the saved brief is stale), run the Eye and
   use what it prints.
2. Lead with the **Bottom line** section as written: the yardstick, the
   regime, the owner's switch, how many stock signals survive the luck test,
   the portfolio, the risk budget per trade.
3. If the journal reports a **break** (`PREDICTION JOURNAL BROKEN`), say so
   before anything else.
4. Then what the user asked about: market, signals, portfolio, pre-checks.
   Quote numbers with their basis and date as the brief gives them.
5. Each pre-checked trade in the brief already has a PASS or BLOCK. To act on
   one, run `/omie-check` on that exact order today; a brief's pre-check is
   not a ticket.
6. Name every gap the brief names (missing closes, stocks without enough
   history, price sources that disagree). Do not fill them in.

## What it never does

- Never rewrites the bottom line in stronger words ("buy", "strong signal")
  than the brief uses.
- Never runs a refresh on its own initiative or from a scheduled task you
  create: the launchd schedule already does that.
- Never edits the journal, a brief, or `owner_settings.json`. When the CBE
  rate changes, tell the user; the brief itself asks them to update the file.
- Never uses ESTHMR data in or alongside the brief's figures (ADR 0048 §5).
- Never publishes a brief or the portfolio: no artifact, upload, message or
  commit (ADR 0046; `egx_data/` is private).
- Never places an order.

## Safety

- History and the owner's own rules, not a forecast and not financial advice.
- The brief says "none of this is certain"; keep that in your answer.
