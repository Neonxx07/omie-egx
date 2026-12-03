---
name: omie-check
description: >-
  Pre-trade check. Measures one proposed EGX order against the owner's rules
  before the owner places it themselves at their broker: a stop, the
  loss at the stop against 1% risk per trade, the 20% one-position cap, cash
  for the buy and its costs, the round-trip cost (broker fees, EGX, MCDR, FRA,
  stamp duty), whether the target beats a month of the cash yardstick, the
  EGX 30 regime, same-day (T+0) tier rules, and whether any setup has a
  proven edge. Prints PASS or BLOCK with each check. OMIE never places an
  order. Use when the user says "check this trade", "can I buy", "should I
  sell", "is this within my rules", "size this", "how many shares", or after
  /omie-scan, always before a trade.
argument-hint: "buy|sell TICKER [--shares N] [--stop P] [--target P] [--price P] [--same-day]"
---

# omie-check

The gate between an idea and the owner's broker. A BLOCK is final for that
order as written. A PASS means only that the order keeps to the owner's
rules; it is not a recommendation and not the owner's yes.

Run from the project root:

```bash
.venv/bin/python tools/omie_check.py buy RAYA                       # OMIE sizes it and sets the stop
.venv/bin/python tools/omie_check.py buy KRDI --shares 1500 --stop 0.30
.venv/bin/python tools/omie_check.py buy AAAA --stop 9.4 --target 11.8
.venv/bin/python tools/omie_check.py sell BTFH                      # the whole holding
.venv/bin/python tools/omie_check.py buy AAAA --same-day            # a T+0 round trip
```

The verdict is the **first line** of the output (`PASS:` or `BLOCK:`), and the
exit code agrees: 0 on PASS, 1 on BLOCK. Exit 1 with no verdict line means the
trade could not be checked at all (no holdings file, no close held and no
`--price`); exit 2 is a malformed command. Say why, and treat it as not
passed.

## What it reads and writes

| file | what |
| --- | --- |
| `egx_data/reference/holdings.json` | cash and positions, entered by the owner from their broker (private) |
| `egx_data/reference/owner_settings.json` | the cash yardstick (CBE overnight deposit rate) |
| the warehouse and the latest market-watch capture | price, history, tier, regime, today's signals |
| `egx_data/journal/journal.jsonl` | the check builds the day's brief, which records the day's predictions (ADR 0049); repeats are skipped, so running it again adds nothing |

No EGX request is made. The price defaults to the **latest EGX close held**,
not a live quote.

## The checks

| check | blocks when |
| --- | --- |
| stop | no stop given and OMIE has no history to set one, or the stop is not below the entry |
| risk | shares × (entry − stop) is over 1% of everything the owner has |
| cap | the position after the buy is over 20% of everything |
| size | the limits allow no shares at this stop |
| cash | the buy and its costs need more than the cash on record |
| costs | the round trip costs more than 1% of the order |
| beats cash | the move to the target does not beat costs plus a month of the yardstick |
| regime | buying while every EGX 30 trend rule says cash |
| same day | a same-day round trip in a tier that is not T+0 |
| held | selling shares the owner does not hold (OMIE plans exits, not shorts) |

`evidence` and a missing target are warnings, not blocks: say them.

## Steps

1. Get the order from the user: side, ticker, and any shares, stop, target or
   price they name. Use only what they said. If OMIE has no history for the
   stock, the check blocks for want of a stop: ask the user for their stop,
   do not choose one.
2. Run the check. Only exit 0 with a `PASS:` line is a pass; anything else is
   not. Report the verdict and every line in plain words. For a
   BLOCK, give the reason and what would change it (fewer shares, a closer
   stop, a different target, more cash), and let the user decide.
3. If anything about the order changes — shares, stop, target, price, side —
   run the check again. A PASS covers the exact order it printed, on the data
   date it used, and nothing else.
4. On a PASS, show the order as a ticket the user will enter at their broker
   themselves:

   ```
   PASS — BUY 1,200 AAAA at about 10.20 EGP (latest close 2026-10-28)
     stop 9.40 · target 11.80 · loss at the stop ≈ EGP 960 · round trip ≈ 0.34%
     Place it yourself in their broker. OMIE does not place orders.
   ```

5. After the user says they placed it, `egx_data/reference/holdings.json`
   needs the new position and cash. Ask for the figures from the broker's own
   screen (units, average cost, cash). Show the exact change and write it only
   after the user says yes to that change. Never estimate fills or fees.

## What it never does

- Never places, sends or drafts an order anywhere. There is no broker
  connection; never ask for broker credentials, and never operate broker in a
  browser.
- Never treats a PASS as a recommendation or as the user's yes.
- Never changes a limit (`trader.sizing.Limits`, `trader.check.MAX_COST`,
  `owner_settings.json`) or chooses a stop, target or share count to make an
  order pass. Limits are the owner's to change, in code they edit.
- Never uses ESTHMR data as an input to a check (ADR 0048 §5).
- Never publishes a check or the holdings: no artifact, upload, message or
  commit (ADR 0046; `egx_data/` is private).

## Safety

- Facts and the owner's own rules, not financial advice.
- One order per check, one order per ticket. Never "check all and place all".
