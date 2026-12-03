# Cards v1 result: the 13 registered situation types, single C3 run (2026-11-16)

Pre-registration: `cards_prereg.md`, `cards_prereg_addendum1_rsi.md`, data rules
`batch2_addendum3_mubasher_data_rules_2026-11-16.md`. Run once without the final period:
`tools/omie_cards_count.py` (outputs kept privately in `egx_data/research/`). 2025 onward is
untouched. Pool: non-financial liquid stocks, 209-stock Mubasher history 2019-01 → 2026-11.

## Verdicts

| type | name | window | build: chance vs usual | check: chance vs usual (90% low edge) | status |
|---|---|---|---|---|---|
| R1 | Cheap and improving | 12 wk | 56% vs 53% | 70% vs 64% (−6) | does not qualify |
| R2 | Cheap turnaround | – | 7 cases | 3 cases | not enough evidence |
| R3 | Cheap pullback in an uptrend | – | 10 cases, 5 months | 30 cases, 8 months | not enough evidence |
| R4 | Volume breakout | 4 wk | 41% vs 36% | 25% vs 33% (−13) | does not qualify |
| R5 | Growing in an uptrend | 12 wk | 59% vs 53% | 68% vs 63% (−5) | does not qualify |
| F1 | Expensive and weakening | 4 wk | 30% vs 33% | 12% vs 28% | does not qualify |
| F2 | Turned to loss, falling | 12 wk | 64% vs 58% | 48% vs 41% | does not qualify |
| F3 | Expensive and overstretched | 4 wk | 29% vs 27% | 35% vs 21% (+1) | does not qualify |
| F4 | Cheap but collapsing | 4 wk | 31% vs 33% | 3 cases | does not qualify |
| **F5** | **Speculative spike** | **12 wk** | **54% vs 44% (edge 10.01)** | **55% vs 36% (+8)** | **passes** |
| D1 | Bullish RSI divergence | 12 wk | 50% vs 47% | 61% vs 62% | does not qualify |
| D2 | Bearish RSI divergence | 12 wk | 59% vs 54% | 43% vs 39% | does not qualify |
| U1 | Ultimate RSI turning up | 4 wk | 34% vs 30% | 39% vs 33% (−1) | does not qualify |

**One type of thirteen passes, and only just** (build edge 10.01 points against the 10 needed).
Its shown chance after rule 12 is 36% + half of 19 = **45%**, below the 55% needed for any
card action, so **no card would be shown today from any type**.

## Reading it honestly

* **F5 measures volatility more than direction.** Its cases also *rise* more than usual: the
  median 12-week end return is **+5% (build) / +6% (check)**, with the middle half from −11%
  to +28%. A "fall" card built from it would print a target above today's price. Before any
  F5 card is used, the card rule needs a direction check (median end return must agree with
  the expected direction): a new registered version, not a patch.
* **The RSI types (D1, D2, U1) show no edge.** As expected before counting: divergence is a
  reversal signal and reversals do not pay in this market; Ultimate RSI's 4-week edge is 4–6
  points, well below the 10 needed.
* **R3 (cheap pullback in an uptrend)** has the largest edges in both periods (+31/+39 build,
  +37/+19 check) but only 10 and 30 cases in 5 and 8 months: below the registered minimums.
  It is the one to watch as data grows (forward journal), never to use now.
* The fundamentals-plus-trend types (R1, R5) beat the usual chance by 3–6 points in both
  periods, consistently but too small to qualify.
* With B2-VQ also "not shown" (same day), the evidence says: **on EGX 2019–2024, none of the
  simple registered situations gives an edge large enough to act on.**

## Ledger

26 rows (13 types × 2 windows), batch `cards_v1`; total 309.
