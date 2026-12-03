# Live paper portfolio: value top 10, monthly (rules v1, frozen 2026-11-06)

**Question:** does buying the value screen's cheapest unflagged EGX stocks
beat the EGX 30, the EGX 70 EWI and T-bills, after the broker's costs, in real
time?

**Rules SHA-256:** `7780da6fd0b1be4f5b550c8269e87944d05bc43903f4a7012e56388a21a17b76`.
That hash is the first line of the ledger (`egx_data/paper/value_top10_v1.jsonl`,
private). The code (`trader.paper.RULES`) refuses to continue a ledger whose
hash differs. **A change of rule is a new ledger (v2), never an edit.**

| rule | v1 |
|---|---|
| universe | `trader.value.value_screen`: P/E > 0, median value traded ≥ EGP 1m, traded within 30 days |
| rank | earnings yield (1 / EGX P/E), highest first |
| exclude | any stock carrying a value-trap flag |
| slots | 10, equal weight; each slot's shares plus their costs fit in a tenth of the portfolio; whole shares |
| formation | first run in each calendar month, from the latest session held (T) |
| entry | close of the first session **after the day the formation was decided**. EGX's stock-info lags one session, and the brief comes out after the close, so no close known at the decision is ever used |
| rebalance | full, to equal weight, at every formation; sells first; a continuing position is resized only for changes over 5% of its target |
| untraded stock | a selection that does not trade at entry leaves its slot in cash for the month; a sale that cannot trade happens at the first session it does |
| costs | `trader.costs.BROKER_2026`: broker fees, EGX/MCDR/FRA pass-through, 2026 stamp duty |
| dividends | a new cash dividend in EGX's stock-info for a held stock, credited once when first seen, net of 10% withholding tax |
| corporate actions | a listed-shares change with a matching price move (bonus, split) multiplies the shares; without one (a cash capital increase) it is recorded and not applied |
| capital | EGP 100,000 |
| benchmarks | EGX 30 (price index), EGX 70 EWI (price index, captured daily from 2026-11-06), T-bills compounded at the CBE/IMF yield (gross) |

**Audit trail:** each formation keeps the full ranking down to the tenth
selection, flagged stocks and their flags included, plus the SHA-256 of the
input tables. Every trade, dividend, share change and daily mark is a line,
each line hashed with the one before it (`tools/omie_paper.py --verify`).

**What it does not do:**
* Benchmarks carry no dividends; the portfolio does. This flatters the
  portfolio by roughly the market's dividend yield and is said in every report.
* No T-bill tax, so the cash yardstick is generous to cash.
* Uninvested cash earns nothing.
* EGX does not state the earnings period behind its P/E.

**Reading it:** a month is noise. The record starts to mean something after
6–12 monthly periods, and even then it is one strategy on one market.

**First formation:** 2026-11, from data of 2026-11-04, decided 2026-11-06:
LCSW, EGBE, SAUD, QNBE, MASR, VLMR, CIEB, BONY, EXPA, ELKA. Skipped for flags:
RTVC and VLMRA (P/E suspiciously low).

## Implementation corrections (rules unchanged; dated, never retroactive)

**2026-11-07: results flags judged on the group figure.** The screen's
"recent loss or profit fall" flag read the *latest-filed* results form. When
a company files both, the parent-only form often comes minutes after the
group (consolidated) form and replaced it. MASR, 2026-08-23: group profit
−20% (should flag), parent alone +623% (did not). Found by cross-checking
ESTHMR, which reports the group figure. The flag now judges each company's
latest reported period, on the group figure where both exist
(`trader.value._results_flags`, test
`test_the_group_figure_is_judged_when_a_parent_only_form_is_filed_later`).

* The rule's wording ("any stock carrying a value-trap flag") and the rules
  hash are unchanged; the code now applies the rule as written.
* **The November 2026 formation is not changed.** Re-screened on
  2026-11-07, three of its ten carry flags: LCSW and MASR (group profit fell
  22% and 20%: this correction) and ELKA (2025 profit 3.3x its usual: the
  results archive grew, not this correction). They stay in November's
  portfolio, and the monthly record can later compare flagged and unflagged
  holdings.
* Formations from December 2026 use the corrected flag.

### 2026-11-08: forms dated before their own period ends raise no flag

30 results forms (22 companies) claim a period that ends after the day they
were announced: a typo in the year (ISMQ, "the period to 2026-09-30",
announced 2026-06-17, was flagged "profit fell 47%"). The trap flags in
`trader.value` now ignore them, as `trader.filed_earnings` already did. The
rules' text (a flag from the company's latest results) is unchanged; the
code now matches it. The November formation is not changed; v2's selection
of 2026-11-04 is unchanged by it.

### 2026-11-08: the T-bill benchmark is the T-bill yield again

The rules name "T-bills at the CBE/IMF yield". The IMF monthly series OMIE
holds ends in August 2025, and the code then fell back to the owner's CBE
deposit rate (20%), five points under the 3-month auction yield (25.0% on
2026-11-03): every "excess over T-bills" would have been flattered. The
benchmark now uses the weekly 3-month auction yields
(`egx_data/reference/tbill_91d.csv`, from CBE's results), the deposit rate
only where no auction is held. No mark had been written yet in either
ledger, so nothing recorded changes. The scoreboard flags the series when
its latest auction is more than 14 days old (it is updated by hand: CBE's
site refuses automated reads).
