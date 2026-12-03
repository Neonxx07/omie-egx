---
name: omie-value
description: >-
  Undervaluation screen, OMIE's main purpose. Ranks every liquid, profitable
  EGX stock by earnings yield (1 / P/E) from EGX's own daily stock-info, shows
  each stock's P/E against its sector's median, its dividend yield, and
  value-trap flags (suspiciously low P/E, a recent loss or profit fall in
  EGX's results announcements, a steep price fall, a stale price, a recent
  corporate action). Reads data already on this laptop; makes no request.
  Use when the user says "undervalued", "cheap stocks", "value stocks",
  "what is cheap", "lowest P/E", "is X cheap", "rank by P/E", or "value
  screen".
argument-hint: "[--all] [--sector NAME]"
---

# omie-value

The screen ranks by rule (`trader.value`). Report what it prints; never
re-rank it, never drop its flags, and never call a stock a buy.

Run from the project root:

```bash
.venv/bin/python tools/omie_value.py                 # the 25 cheapest
.venv/bin/python tools/omie_value.py --all           # every screened stock
.venv/bin/python tools/omie_value.py --sector Banks  # one sector
```

## How to report it

* Lead with the cheapest stocks that carry **no** flag; a flagged stock is
  cheap for a reason someone must check first.
* Always give the P/E **beside its sector's median**. A bank at P/E 4 and a
  pharma company at P/E 4 are not the same discount.
* For "is X cheap?", give X's rank, its P/E, its sector median and its
  flags.
* Say the evidence plainly:
  * earnings yield is the factor that held in Egypt, 1997–2025
    (`docs/research/atlas/batch0_jkp_egypt.md`), but as an academic,
    long-short, pre-cost result;
  * OMIE has not yet tested a long-only version on EGX (Batch 2, waiting
    for financial statements).

## What the screen cannot see

* the earnings period behind EGX's P/E (not stated by EGX);
* debt and cash (P/E is not EV/EBIT);
* growth or quality (needs statements);
* loss-makers (never "cheap").

Facts and rules, not a recommendation. Before any trade, `/omie-check`.
