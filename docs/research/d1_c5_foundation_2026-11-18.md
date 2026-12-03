# D1 + C5 foundation: verified status, provider assessment, D2–D7 plan (2026-11-18)

Prompt 2 of 3 (owner, 2026-11-18). Everything below was checked against code, tests, logs
and the data on this laptop on 2026-11-18; a status in a document was not taken on trust.
No trade, no capital moved; money stays in T-bills.

## 1. Verified repository status

| Item | Status | Evidence |
|---|---|---|
| C0 B2-VQ single run | Done | commit b8325ca; `batch2_vq_results_2026-11-16.md`; not shown (holdout gate fails) |
| C1 cards pre-registration | Done | `docs/research/atlas/cards_prereg.md` |
| C2 situations | Done; month-end look-ahead fixed 2026-11-17 | `trader/situations.py`, `month_ends`; 165,618 rows identical before/after |
| C3 case count | Done; 1 of 13 types passes (F5), no card action | commit 7f7ab74; 26 ledger rows |
| C4 card writer | Done | `trader/card.py`, task 018 |
| C5 forward journal | Live since the 2026-11-17 session, watch-only | replay PASS (44 nights); first live night 2026-11-17: 0 signals, 0 entries, 0 marks (`egx_data/cards/forward_2026-11-17.md`); the journal file is created with its first event |
| C6–C9 | Not started (prerequisites below) | roadmap boxes unticked; no `tools/omie_cards.py` |
| D1 nightly whole-market prices | Done, with 2026-11-18 additions (§3) | 28 sessions held 2026-10-07 → 2026-11-17, 6,245 rows, 0 cut short |
| D2 suspicious one-day prices | Partly: the bad-print rule is applied inside C5 marks only | `card_journal.clean_closes` |
| D3 tickers without history | Open; the count is disputed (§6) | |
| D4 delisted companies | Open | |
| D5 dividends / total return | Open; every benchmark is price-only and says so | prereg §3 |
| D6 EGX30 | Partly: `silver/index_daily` ends **2026-09-20** (confirmed); nightly `index-data` snapshots hold EGX30 from 2026-10-07; 2026-09-21 → 2026-10-06 missing | |
| D7 statement dates | Open | |
| Paper portfolio | Ledgers intact (`omie_paper.py --verify`); marked to 2026-11-15 | its price source `stock_info_history` ends 2026-11-15; 2026-11-16/17 marks wait for that source (§7) |

**Conflicting or obsolete documentation**

* `ROADMAP_2027.md` cites `docs/research/atlas/data_limitations.md`; the file does not exist.
* D3 is "37 unmapped + 4 failed" (owner brief), "41" (audit A1), "55" (roadmap, Prompt 2).
  None is reproducible from today's data; §6 D3 sets one counted definition.
  *Correction 2026-11-22:* "55" is reproduced (Mubasher's 264 tickers minus 209 with
  history; `d3_tickers_2026-11-22.md`); "25" counts EGX securities without Mubasher history.
* `d1_prices_2026-11-17.md` describes a COMPLETE / PARTIAL verdict; superseded by the five run
  states below (ADR 0057 addendum).
* Prompt 2 §3.4 asks to check robots.txt and terms and not to bypass blocks; ADR 0055 (owner,
  2026-11-17) says blocks and robots.txt do not stop collection. ADR 0055 is not changed here.
  What was found is recorded (§2); D1 bypasses nothing: market-watch is one public,
  unauthenticated JSON request a night.

## 2. D1 architecture and provider assessment

```
launchd com.omie.egx.daily (17:30, hourly 15:35-09:35, at login; stdlib runtime in
  ~/Library/Application Support/OMIE)  ->  raw/daily/<date>/market-watch.json (+ .meta, never overwritten)
      every start -> logs/capture_attempts.jsonl  (not_due | lock_held | captured | partly_failed)
launchd com.omie.prices.nightly (hourly 18:45-09:45, at login) and the 18:15 Eye
  -> tools/omie_eod.py -> silver/eod_prices/eod_prices.parquet (append-only; revisions apart)
      every run -> manifests/eod_runs.jsonl (state), manifests/eod_load_*.json (coverage)
      new session -> silver/eod_prices/universe/universe_<session>.parquet
  -> forward journal (held when the load failed or the newest session was cut short)
```

| Provider | Role | Completeness | Terms / access | Verdict |
|---|---|---|---|---|
| EGX market-watch (`beta.egx.com.eg/api/bff/egx/market-watch`) | **Primary** | every traded security in one answer; `totalCount` checked; 28/28 sessions complete | public, no login; robots.txt not readable (the host's firewall answers "Request Rejected" to `/robots.txt`; `www.egx.com.eg` did not answer); no published API terms found | keep; the only source that is the exchange itself |
| Mubasher daily | History before 2026-10-07; reconciliation | 98.9% of closes exact vs EGX; differences = Mubasher back-adjustment | session export from the owner's account (ADR 0046) | history only |
| TradingView (`egxdata.tradingview`, tvDatafeed) | Cross-check only | 2026-11-18 test, 8 stocks × 40 bars: 7 EGP stocks 28/28 closes and volumes exact; MOIL (USD) 21/28 exact, max diff 0.007; it holds 2026-11-11 (which D1 missed) and a **partial bar for today while the session trades** | unofficial websocket client, "nologin" mode; TradingView's terms do not grant automated extraction; exchange-licensed delayed data | not a production provider; may fill a gap only as a separate, labelled source (§6 D2), never as an EGX capture |
| EODHD | — | free tier FAILED 9/18 (2026-11-08) | API key, paid tiers | not used for D1 |
| egx.news | — | API encrypted; written news fabricated | — | not used (ADR 0058) |

Fast answers do not prove completeness: completeness is judged only by EGX's own `totalCount`.
The provider is replaceable: `warehouse.eod` keys rows by `(isin, session, provider)` and
every row carries `provider`, `source_file`, `source_sha256`, `captured_at`.

**Limits.** One market-wide request, so there are no per-ticker retries: a failed request is
retried by the next hourly run until the next session opens; after that the session is a
missed session (reported once, then listed as a known gap; its close-only trace is kept
apart in `recovered_closes`). market-watch lists only securities that traded; a security
absent for 20 held sessions is `inactive` (suspended or delisted: the source cannot tell).
US-dollar-quoted listings (10 in the securities master, e.g. MOIL, EGSA) carry prices in USD
and traded value in EGP; the table has no currency column, the universe file does.

## 3. D1 implementation (2026-11-18 additions) and tests

* **Run states** (`warehouse.eod.run_state`): `success` (latest finished session held),
  `partial` (a session loaded now was cut short, or a session newly missed),
  `failed` (exception or no table), `no_expected_session` (Friday/Saturday with the last
  session held, or a holiday: a capture after 17:00 still showed the session before),
  `awaiting_source` (the expected session not held yet, no holiday evidence). Weekends and
  holidays are never partial. The expected session turns at 15:00 Cairo.
* **Attempt records**: `manifests/eod_runs.jsonl`, one line per load (start, finish, trigger
  manual/scheduled, expected session, latest held, latest capture, coverage, flags, newly
  missed, state, reason, normalization version); `logs/capture_attempts.jsonl` in the staging
  folder, one line per launchd start of the capture (outcome, exit code, sources failed).
* **Normalization version** `eod-v1` in every manifest and run record.
* **Dated universe**: `silver/eod_prices/universe/universe_<session>.parquet` (first/last
  session, sessions traded, sessions absent, status, currency and type from the master).
  2026-11-17: 222 traded, 10 not traded, 2 inactive; 219 EGP, 10 USD, 5 not in the master.
* **Same ISIN twice in one snapshot**: the first row is kept, the count reported (was
  silently turned into a revision against itself).
* **Quality report** `tools/omie_eod_quality.py` (whole table, recomputed, writes only a
  manifest). 2026-11-18: 28 of 30 Sunday–Thursdays held (2026-11-11 missed, 2026-10-08
  holiday), 0 cut short, 0 duplicate keys, 0 high < low, 0 non-positive closes, 0 repeated
  (stale) rows, 111 closes outside the day's range (EGX's official close can be, audit A4),
  4 moves beyond 20%, 17 volume spikes (> 20× own median), 6 rows whose value/volume falls
  outside the range (securities missing from the master; likely further USD listings).
* **The forward journal waits** when the load failed or the newest session was cut short
  (`omie_eod.journal_hold`), in both the nightly job and the Eye.

Tests (made-up data): `packages/warehouse/tests/test_eod.py` (16, of which 5 new: expected
session boundary at 15:00 and across the weekend and UTC midnight; every state; duplicate in
one snapshot; universe statuses; each quality check incl. the USD exemption) and
`tests/test_eod_runner.py` (2: journal hold; exit codes). Real runs 2026-11-18 12:55:
`RESULT: SUCCESS - 2026-11-17 held` (manual and scheduled); capture at login:
`{"outcome": "not_due", "exit_code": 0}` (a trading Wednesday at 12:56).

## 4. C5 status and tests

Implemented exactly as `cards_forward_v1_prereg.md`; no file hashed into `rules_sha256`
(`situations.py`, `case_count.py`, `card_journal.py`, the prereg) was changed today.

| Prompt 2 requirement | Where |
|---|---|
| Only information available at the signal | night-by-night replay = all-data run (PASS, 16 signals, 19 marks) |
| Point-in-time snapshot of inputs and versions | `features`, `rules_sha256`, `data_sha256` on every signal; hash chain |
| Generation time, session, entry convention, reference price | `written_at`, `session`, entry = next session's close, `close` |
| Outcomes only once available | a mark waits for the session after its horizon |
| No duplicates on rerun | idempotence checked by the replay; history never re-signalled (unit test) |
| Invalid / missing / expired kept | late signals kept `on_time: false`; `no_trade` after 60 sessions; bad prints replaced before marks; quarantine for unverifiable splits |
| Signal vs executable performance | signal marks in the journal (gross, net of round-trip cost); portfolio ledgers separate |
| Costs | fees + 2 × half-spread from 20 sessions (prereg rule 13) |
| No fill at an unavailable price | entry is the next session's official close, after the signal night |

**Not in C5 v1 (by its registration, not omitted):** a liquidity cap on executable size;
dividends in returns (needs D5); a `price_source` field per signal (the provider is
implied: Mubasher before the junction, EGX after it, both named in the nightly report).
Adding any of these is a new registered version (v2) written before an outcome is seen,
owner's decision.

## 5. Scheduler reliability and recovery

* Evidence: 2026-11-16 was missed at 17:30 (Mac asleep) and captured by the hourly retry;
  2026-11-17 captured at 15:35, loaded by the 18:15 Eye, journal run 18:58. All three jobs
  last exit 0.
* `pmset`: sleep allowed, Power Nap on, wake-on-LAN on, no scheduled wake for 17:30. launchd
  runs a calendar job missed during sleep once at wake; it cannot run while the Mac is off.
  The hourly calendar to 09:35 next morning means any wake before the next session opens
  recovers the session. A Mac shut down from 15:00 to the next 09:30 loses that session for
  good (EGX does not serve past market-watch): it is then reported as missed, kept as a known
  gap, and its close-only trace recorded apart.
* Optional (owner): `sudo pmset repeat wake MTWRFSU 17:25:00` wakes a sleeping Mac (not a
  shut-down one) before the capture.
* **Manual recovery**, in order:
  1. `~/Library/Application\ Support/OMIE/runtime/run_daily.py --force` with the staged
     interpreter (or `scripts/omie-schedule run-now`): capture now;
  2. `.venv/bin/python tools/omie_nightly_prices.py`: load, then the journal if allowed;
  3. `.venv/bin/python tools/omie_eod_quality.py`: coverage and checks;
  4. `tail -3 egx_data/manifests/eod_runs.jsonl` and
     `tail -3 ~/Library/Application\ Support/OMIE/logs/capture_attempts.jsonl`.

## 6. D2–D7 issue plan (and D8)

Order: D6 → D8 → D2 → D3 → D4 → D5 → D7 (each line names what it needs).

* **D6 EGX30 (first; needs nothing).** Fill 2026-09-21 → 2026-10-06 from EGX's index history
  page or Mubasher's index chart, as a separate provider with provenance; nightly from
  `index-data` continues. Total-return index: check whether EGX publishes an EGX30 total-return series (not yet
  confirmed); collect it if so, else price-only stays labelled. Daily T-bill accrual from the
  auction table.
* **D8 currency (new, found 2026-11-18; needs nothing).** Add the quote currency to the
  price rows' consumers: check whether value/market-cap in situations/VQ mixes USD prices
  with EGP statements for the 10 USD listings. Until checked, results on those 10 are
  suspect. A registered result is re-run only as a new version, never edited.
* **D2 suspicious prints (needs D6 for the market move).** The 166 from the audit plus the
  quality report's keys: for each, EGX market-watch (if held), Mubasher, TradingView
  (separate source), the EGX disclosure that day. Outcome per row: confirmed / corrected
  (in a corrections table with source, never editing the row) / unresolved.
* **D3 tickers (needs D8's master).** One counted definition: securities EGX listed (master
  + market-watch since 2026-10-07) with no Mubasher history. Today: 25 market-watch
  securities (several are bonds, rights lines or funds) and 16 master equities. Per ticker:
  new listing, suspension, provider gap or delisting, from its EGX profile and disclosures.
* **D4 delisted (needs D3).** Universe by month from EGX delisting disclosures and Mubasher
  profiles; securities without prices are listed as such, never filled.
* **D5 dividends (needs D4 for the universe).** Cash dividends from EGX disclosures checked
  against `last_cash_dividend` in `stock_info_history`; price-return and total-return
  series built separately; C5 marks stay price-only until a v2 says otherwise.
* **D7 statement dates (needs nothing; slow).** Store each statement's publication time from
  the EGX disclosure, not the fiscal period end; where none is found, the stock's own
  longest past lag (audit fallback).

Each fix lands as its own task file, tests on made-up data, a manifest on real data.

## 7. Remaining blockers

* Paper portfolio 2026-11-16/17 marks: wait for `stock_info_history`; switching the paper
  source to the EOD table would change a frozen setup (owner).
* C6 nightly cards: needs D2–D6 and a type that passes with action; C7, C8 (gold slice:
  owner), C9 after C6.
* POUL merger factor: only from an official EGX corporate-action notice (not invented).
* Private GitHub backup: secrets scan first (owner decision pending).
