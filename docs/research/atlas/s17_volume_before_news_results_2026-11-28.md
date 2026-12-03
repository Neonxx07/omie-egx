# S17 v1 result: unusual volume before EGX news — FAIL (2026-11-28)

Preregistration: `s17_volume_before_news_prereg.md` (committed 1eb5ce3 before the count).
Run: `tools/omie_s17_volume_news.py` (13 s), events in `egx_data/research/s17/events_v1.parquet`,
counting test `tests/test_s17.py`. One run, as registered.

## Result

7,719 spikes (volume ≥ 5× the 20-session median, turnover ≥ EGP 100k), 2020-02 → 2026-11, survivors.

| | all | 2020-02..2022-12 | 2023-01..end |
|---|---|---|---|
| spikes | 7,719 | 3,097 | 4,622 |
| **lift: results announcement within 5 sessions** | **0.99 [0.91, 1.07]** | 0.95 [0.83, 1.10] | 1.01 [0.91, 1.12] |
| lift within 1 session | 0.97 | 0.99 | 0.96 |
| up spikes, net 20 sessions from t+1 | +3.5% [1.9, 5.0] | +2.9% [0.7, 5.1] | +3.8% [1.9, 5.9] |
| up spikes, net 5 sessions | −0.2% | −0.3% | −0.1% |
| down spikes (scored as a short), net 5 / 20 | −2.7% / −5.5% | −2.1% / −5.0% | −3.3% / −6.0% |

**Rule 1 FAIL:** a volume spike makes a results announcement in the next 1–5 sessions no more
likely than on an ordinary day in the same month. On EGX, unusual volume does not run ahead of
results news.

**Rule 2 "passes" for up spikes at 20 sessions, but it is market drift, not information.** The
prereg scored raw returns after costs, not returns against the market (a flaw in the prereg,
recorded here, not repaired in v1). Unregistered context, same data: an ordinary day with
turnover ≥ EGP 100k is followed by **+3.9%** over the same 20 sessions (EGX rose strongly in
EGP); up spikes by +5.5% before costs, about 1.6 points more, against a round-trip cost of about
2.0%. Down spikes are followed by +3.4%, the same as ordinary down days (+3.3%).

**RESULT: FAIL.** Step 2 (an intraday volume watcher) is not built on this evidence.

## What this does and does not say

* It says: on EGX, 2020–2026, a big volume day is not a usable early warning of results
  announcements, and buying after it does not beat an ordinary day after costs.
* It does not test other news (deals, legal, ownership changes, government decisions): those
  disclosure sections are not complete yet. Nor intraday timing (daily data only), nor the
  32 companies that left since 2020.
* A v2 would need: returns against the market (equal-weight pool), and the complete disclosure
  sections (the archive is filling nightly). Registered only if the owner asks.
