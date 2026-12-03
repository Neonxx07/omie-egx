# 57. Whole-market end-of-day prices from EGX market-watch (D1)

Date: 2026-11-17

## Status

Accepted by the repository owner (2026-11-17 brief "Approved Next Execution Phase", D1).
Builds on ADR 0046 (private EGX collection), ADR 0044 (the light scheduled job) and
ADR 0055. Answers audit 2026-11-16 item A11.

## Context

The brief asked for a nightly whole-market price pipeline, with TradingView evaluated
"subject to permitted automated usage", provider-neutral, with provenance, validation,
retries, duplicate detection, coverage reporting, missed-run recovery, no silent
overwrite and no success claimed on partial coverage.

## Decision

1. **Provider: EGX `market-watch`, already captured nightly.** One unauthenticated request
   returns every security that traded in the session (224 on 2026-11-15) with high, low,
   close, previous close and its date, volume, value, trades and market value.
   **TradingView is not used:** its Terms of Use §12 forbid "any robot, spider, scraper ...
   or other automated means ... to access, monitor, copy, collect, or extract any ...
   market data", "accessing or querying internal or undocumented endpoints" (which is how
   tvDatafeed works) and using it "to create, compile, or supplement any database"; §3
   licenses data for display only. It fails the brief's "permitted automated usage" test.
   It stays an on-demand tool (ADR 0056), not a source of the warehouse.
2. **Provider-neutral table.** `silver/eod_prices/eod_prices.parquet` (`warehouse.eod`) is
   keyed by (ISIN, session, provider) with the source file, its SHA-256 and capture time on
   every row. Another provider adds rows under its own name; nothing assumes EGX.
3. **Never overwrite.** Raw captures are never replaced (`write_capture` keeps a changed
   answer as `.v2`). A held row is never changed: the same values again are a duplicate;
   different values go to `revisions.parquet`.
4. **Validation.** Flags kept on the row, never dropped: future session, missing or
   non-positive close, missing high/low, high below low, close outside the day's range
   (EGX's official close can be), a move of more than 20% from the previous close,
   negative volume/value/trades. A capture made during a session is not loaded.
5. **Coverage.** market-watch lists only securities that traded (every row has volume;
   all 14 absences checked against Mubasher had no trade that day). A session is
   `complete` when its rows equal EGX's own `totalCount` on one page. Non-trading and
   departed securities are named. A newly missed session makes the run `PARTIAL` (exit 1);
   it is then kept as a known gap and listed on every run.
6. **Missed-run recovery.** The capture runs at 17:30, then hourly 15:35–09:35 and at
   login, capturing only when `session_due` says the latest finished session is not held
   (and never during trading hours). The loader and the forward journal run hourly
   18:45–09:45 and at login (`com.omie.prices.nightly`). A session lost anyway keeps its
   close-only trace, from the next snapshot's previous close, apart in
   `recovered_closes.parquet`, never as a price row.
7. **Not adjusted.** EGX prices are as traded. Consumers adjust: `trader.eod_join`
   applies EGX's own ex-date factor (the previous close it lowers) of 5% or more, and
   quarantines a stock whose adjustment cannot be verified.

## Consequences

* Two sessions were lost before this existed: 2026-10-08 is no session (holiday), and
  2026-11-11 is a real gap (the capture timed out); its 223 closes are recovered apart.
* market-watch has no opening price (its `openPrice` equals the previous close on every
  row), so `open` is empty. EGX30 is held only from the nightly `index-data` snapshots
  (from 2026-10-07; price index).
* Limitations: `docs/research/d1_prices_2026-11-17.md`.

## Addendum 2026-11-18: run states and attempt records

Every load run ends in exactly one state (`warehouse.eod.run_state`): `success`, `partial`,
`failed`, `no_expected_session` or `awaiting_source`; weekends and holidays are never
`partial`. Each run is one line in `egx_data/manifests/eod_runs.jsonl`, each launchd start
of the capture one line in `logs/capture_attempts.jsonl` of the staging folder. The
forward journal is held when a load failed or the newest session was cut short. A dated
universe file is written per session; `tools/omie_eod_quality.py` recomputes the checks over
the whole table without writing to it. Details: `docs/research/d1_c5_foundation_2026-11-18.md`.
