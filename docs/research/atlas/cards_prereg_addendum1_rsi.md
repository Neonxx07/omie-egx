# Card situations, addendum 1: RSI types (registered 2026-11-14, before any counting)

**Written before any case is counted.** No situation, RSI value, episode or outcome has been
computed on EGX data. Owner request (2026-11-14): test the TradingView "RSI divergence" and
"Ultimate RSI [LuxAlgo]" ideas in the same C3 run as the other types.
[`cards_prereg.md`](cards_prereg.md) stays in force unchanged; this file adds three tested types.

## 0. Rule amendment (roadmap §11a)

* **Rule 1:** the registered list may hold at most **15** types (was 12), each still built from
  at most 3 features.
* **Rule 2:** two price features are added (§1), with their levels fixed now.
* Ledger: batch `cards_v1` grows from 20 to **26 rows** (13 types × 2 windows). The larger count
  enters the luck correction for every type, including the original ten.

Prior expectation, stated before counting: **weak for D1/D2** (reversal signals; the
2026-10-30 market-drivers study rejected reversals and the factor research found price-only
signals weak in Egypt); **possible for U1** (trend-following, close to the breakout feature,
which was provisional). No independent out-of-sample study of either indicator was found.

## 1. Features (session *d*, data known at *d*'s close only)

All on Mubasher back-adjusted daily closes (`silver/mubasher_daily`); sessions are the dates
present for that stock.

| feature | levels | definition |
|---|---|---|
| **RSI divergence** | bull / bear / none | RSI = Wilder RSI(14) of closes. A **swing low** at session *p* = the lowest close of sessions *p−5 … p+5* (ties: the earliest); it becomes **known at *p+5*** and only then may be used. Same for swing highs (highest close). **bull** on the session a swing low *p₂* becomes known, if the previous swing low *p₁* is 5–60 sessions earlier, close(*p₂*) < close(*p₁*) and RSI(*p₂*) > RSI(*p₁*). **bear**: the mirror with swing highs (higher close, lower RSI). A one-session level. |
| **Ultimate RSI** | up_cross / none | Our own implementation of the published description (no LuxAlgo code is used). Length *n* = 14 on closes: U = highest close of the last *n*, L = lowest; Δ = U − L if U rose today, −(U − L) if L fell today, else close − previous close. URSI = 50 + 50 × RMA(Δ, *n*) ÷ RMA(\|Δ\|, *n*); signal = EMA(URSI, 14). **up_cross** on a session where URSI > 50 and the previous session's URSI ≤ 50, and URSI > signal. Needs 60 sessions of history. |

## 2. The types (added to §3 of cards_prereg.md)

| id | name on the card | levels (all must hold) | expects | why |
|---|---|---|---|---|
| D1 | Bullish RSI divergence | RSI divergence bull | rise | TradingView divergence, bullish reading |
| D2 | Bearish RSI divergence | RSI divergence bear | fall | TradingView divergence, bearish reading |
| U1 | Momentum turning up | Ultimate RSI up_cross · Trend above | rise | LuxAlgo Ultimate RSI, trend-following reading |

Pool, episodes (an episode starts on the signal session; 20 sessions without it before a new
one; one open 12-week window per stock per type), entry at the next close after the signal
session, events after costs, monthly chance, usual chance, minimums, window choice, periods,
pass rule and rule 12 shrink: **exactly as cards_prereg.md §2, §4, §5**.

The 5-session confirmation delay is the honest cost of divergence: on a chart the signal is
drawn at the low, but it could only be known five sessions later, and that is where we enter.

## 3. What this cannot know

The same limits as cards_prereg.md §7. Indicator settings (14, 5, 5–60) are the common
TradingView defaults and are **not tuned**; a different setting is a new version with new rows.
