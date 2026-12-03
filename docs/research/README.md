# Surveyed projects — one register

Every external project evaluated for this repository, with its verified
licence, our gate's verdict, and the actual decision. **Licences re-verified
from `api.github.com` on 2026-08-29**, not transcribed from the individual
surveys.

The point of this file is that nothing here gets re-litigated. If a project
appears below, the question has been asked and answered; reopen it only with
new information, and say what changed.

## Method

1. **Licence from `api.github.com`, never from a README or a comparison
   article.** Twice now a widely cited source has been wrong in a way that
   would have changed a decision: every 2026 comparison consulted said Surya
   and Marker were GPL. Both are Apache-2.0. One API call settles it.
2. **Run the reported licence through our own gate** (`tools/license_gate.py`)
   rather than eyeballing it. The gate is an allowlist and fail-closed.
3. **Verify capability by running it, not by reading about it.**
   `exchange_calendars` advertises "50+ exchanges"; installing it and asking
   for `XCAI` is what turned that into a specific answer about the one
   exchange we need.

## The register

`gate` is `tools/license_gate.py`'s verdict on the reported licence.
`decision` is ours, and the two are not the same question.

| project | licence | gate | decision | why |
|---|---|---|---|---|
| **In use** ||||
| `ranaroussi/yfinance` | Apache-2.0 | PASS | **adopted** | second price source; FX primary on coverage (ADR 0036) |
| **Design adopted, not the code** ||||
| `QuantConnect/Lean` | Apache-2.0 | PASS | design only | factor-file pattern: store the adjustment, not the adjusted price. C#, so the idea travels, not the library |
| **Declined — licence** ||||
| `OpenBB-finance/OpenBB` | **NOASSERTION** | **REJECT** | declined | the obvious first reach, 72k stars. `NOASSERTION` is the `UNKNOWN` case the gate fail-closes on; their own announcement says AGPL. Disqualified twice over |
| `esvhd/pypbo` | **AGPL-3.0** | **REJECT** | oracle only | near-exact overlap with `packages/inference`. Usable offline to cross-check our numbers — that is not distribution |
| `LemaireJean-Baptiste/eventstudy` | **GPL-3.0** | **REJECT** | oracle only | overlaps `packages/eventstudy`; dormant since 2023-12 |
| `MeirKriheli/python-bidi` | **LGPL-3.0** | **REJECT** | declined | the standard Arabic bidi library. Adopting it means amending the gate's wholesale `gpl` rejection — an owner decision, not an exception |
| `linuxscout/pyarabic` | **GPL-3.0** | **REJECT** | declined | Arabic letter manipulation |
| **Declined — scope** ||||
| `TauricResearch/TradingAgents` | Apache-2.0 | PASS | declined | on the brief's out-of-scope list six times over. First well-known project the gate did *not* stop. See the 2026-08-29 survey |
| `docling-project/docling` | MIT | PASS | declined | model-backed document pipeline, against a component that is deterministic by design |
| `Unstructured-IO/unstructured` | Apache-2.0 | PASS | declined | same |
| `datalab-to/marker` | Apache-2.0 | PASS | declined | same; and see the weights caveat below |
| `unionai-oss/pandera` | MIT | PASS | declined | `CompletenessLedger` already enforces the invariant closer to the data (ADR 0034) |
| `camelot-dev/camelot` | MIT | PASS | declined | offers per-table confidence, but the turnover reconciliation is a stronger check — an external fact rather than the extractor grading itself |
| **Verified negatives — checked, does not solve our problem** ||||
| `gerrymanoim/exchange_calendars` | Apache-2.0 | PASS | not adopted | ships 102 calendars; **XCAI is not one of them**. Verified by installing it. Useful as a framework once an authoritative EGX holiday list exists |
| `7ashraf/borsa` | MIT | PASS | not adopted | does **not** scrape `egx.com.eg` — proxies Alpha Vantage, Finnhub, yfinance. Live quotes and a current catalogue only. Confirms the survivorship limit rather than relieving it |
| `microsoft/qlib` | MIT | PASS | not adopted | *consumes* a point-in-time universe; does not supply one |
| `stefan-jansen/zipline-reloaded` | Apache-2.0 | PASS | not adopted | same |
| `mpcabd/python-arabic-reshaper` | MIT | PASS | not adopted | shapes logical text for *rendering*; extraction needs the inverse. NFKC already covers the folding half |
| **Candidates, if the need becomes real** ||||
| `PaddlePaddle/PaddleOCR` | Apache-2.0 | PASS | candidate | accuracy pick in most 2026 comparisons |
| `JaidedAI/EasyOCR` | Apache-2.0 | PASS | candidate | per-word confidence; last push 2025-12 |
| `mindee/doctr` | Apache-2.0 | PASS | candidate | active |
| `mbzuai-oryx/KITAB-Bench` | MIT | PASS | candidate | Arabic OCR benchmark — for *choosing* between the three above, not a dependency |
| `PyICU` (PyPI) | MIT | PASS | candidate | wraps ICU's *reference* bidi implementation; the permissive route if bidi is ever needed |
| `CAMeL-Lab/camel_tools` | MIT | PASS | candidate | Arabic NLP; nothing needs it yet |
| **Gate blind spot** ||||
| `datalab-to/surya` | Apache-2.0 *(code)* | PASS | caution | **weights are Modified AI Pubs Open RAIL-M** — free for research and startups under $5M. The gate reads distribution metadata and passes it, correctly, for the question it answers |

## Two standing cautions

**A licence-gate PASS is not "unencumbered."** The gate reads distribution
metadata. Any package that ships or downloads model weights can carry a
restrictive licence the gate cannot see — `surya` is the live example. This
is recorded in `tools/license_gate.py`'s own docstring so a PASS is not
over-trusted.

**Copyleft libraries are still useful as oracles.** `pypbo` and `eventstudy`
cannot be dependencies, but running one in a throwaway virtualenv to check
whether our numbers agree is not distribution and triggers no obligation.
Given that ADR 0031 caught *our own* specification generating false
significance, an independent implementation disagreeing with us is worth
knowing about. This remains the highest-value cheap action in the register
and has not been done.

## Data-source keys — both registrations resolved 2026-09-20

Both items that were blocked on a free registration are now closed. Neither
is open any more; what changed is recorded here so the answers are not
re-sought.

| | question | answer |
|---|---|---|
| **FRED** | does the gold macro model have real inputs? | **yes — working.** All three required driver series pull live through `FredAdapter` |
| **Alpha Vantage** | is there a third price source for EGX? | **no.** EGX is not covered at all |

### FRED — verified working

`DFII10`, `DTWEXBGS` and `CPIAUCSL` all fetch real observations through our
own adapter, each satisfying the ADR 0034 completeness invariant with **zero
unaccounted rows**:

| series | driver | received | accepted | rejected | latest observed |
|---|---|---|---|---|---|
| `DFII10` | real yield | 3,056 | 2,929 | 127 | 2.61% on 2026-09-17 |
| `DTWEXBGS` | USD index | 3,052 | 2,916 | 136 | 118.21 on 2026-09-11 |
| `CPIAUCSL` | CPI | 140 | 139 | 1 | 334.13 on 2026-08-01 |

Every rejection is FRED's `"."` missing-value sentinel — market holidays on
the daily series, one gap in CPI — each logged with its rule rather than
dropped silently. `knowledge_date` comes from each observation's own
`realtime_start`, so a CPI revision lands as a new row instead of overwriting
the originally published figure.

The fuel is available and the engine is built. The *fuel line* is not
connected: `catalog.py` calls `build_gold_view()` with no store, so the page
still falls through to fixtures.

### Alpha Vantage — a verified negative, with a live aside

EGX is not covered. Probed 2026-09-20 with a registered key:

| probe | result |
|---|---|
| `SYMBOL_SEARCH` "Egypt" | **0 matches** |
| `SYMBOL_SEARCH` "COMI" | 2 matches, both unrelated US funds |
| `TIME_SERIES_DAILY` `COMI.CA` | **not found** |

So: not a third price source. The free tier is also 25 requests/day and
1/second, which would have ruled it out as a bulk historical source even had
coverage existed.

It does carry CIB's **foreign lines**, and two return data: `CBKD.LON`
(London, USD) and `CIBEY` (US OTC, USD), both through 2026-09-18; `CMGGF`
is listed but unprobed. (Vendor prices are not reproduced in this
repository.)

**These are not a substitute for the EGX line** and must never be fed to an
EGX event study as a proxy: different venue, different session hours,
different currency, and a discount that moves independently of the
underlying. The event timing alone would be misaligned.

### The GDR spread — a new lead, not a price source

Cross-checked against the local line on 2026-09-20: COMI.EGX's close of
2026-09-17, converted at that day's USDEGP, gives the local line's value in
USD. Against that, **both** `CIBEY` and `CBKD.LON` trade at a discount, and
`CBKD.LON`'s is the wider of the two. (The prices, the rate and the
discounts are vendor-derived and withheld.)

The implied ratio is about **1:1**, one receipt to one ordinary share —
inferred from a single day's prices, not from CIB's depositary agreement, so
treat it as consistent-with rather than established.

The spread itself is the finding. A foreign line trading near the local line
converted at the *official* rate is evidence the official rate is roughly
transactable; under the 2022–2024 capital controls and parallel FX market it
would have been wide. Both series are already held, so this is computable
now, needs nobody's permission, and touches none of the EGX legal problems.

It is macro research, not the EGX event study, and belongs in a separate lane
so the two are never confused. Not yet costed or scheduled.

## The surveys themselves

| date | scope |
|---|---|
| [2026-08-25](2026-08-25-ecosystem-survey.md) | research tooling — benchmarks, event studies, point-in-time universes, the licence-gate rejections |
| [2026-08-26](2026-08-26-arabic-and-document-tooling.md) | Arabic text, OCR, document extraction; the model-weights blind spot |
| [2026-08-29](2026-08-29-multi-agent-trading-frameworks.md) | multi-agent LLM trading frameworks — a standing category position |
