# Research Ethics

Required by [`docs/BRIEF.md`](docs/BRIEF.md) §8. Not optional, and not
aspirational — where a rule below is enforced by code or tests, the
enforcement point is named so the claim can be checked rather than trusted.

OMIE is a research instrument. It measures divergence between independently
estimated quantities and reports evidence. It does not advise, and the
constraints here exist to keep that true as the system grows.

---

## 1. Information flow, never accusation

The most dangerous thing this project could build is a machine that appears
to identify insider trading. It will not be built.

Any analysis of abnormal activity before an announcement is **measurement of
information flow**, never an allegation about conduct. Unusual trading has
many innocent explanations: a correct guess, a correlated macro move, a
liquidity event, index rebalancing, a large holder's unrelated portfolio
decision, or plain chance in a market with few names and thin volume.

Binding rules:

- **Naming shapes use.** Any such output is called
  `information_flow_anomaly_score`. It is never called
  `insider_trading_score`, `suspicion_score`, or any name implying
  wrongdoing. A reviewer should reject a PR that introduces one.
- **Never name an individual.** Not directors, not executives, not brokers,
  not account holders. The unit of analysis is a *security*, never a person.
- **Never attribute intent.** The system has no access to intent and no
  competence to infer it.
- **Frame relative to the security's own history.** The publishable claim is
  "this is unusual relative to this security's own history", not "this is
  suspicious".
- **A high score is a research lead, not a finding.** It marks something
  worth a human looking at, and the interface must say so.

This framing is not a disclaimer bolted onto the output. It determines what
the output *is*.

## 2. Recommendations only as evidenced signals

**Amended 2026-10-27 by [ADR 0048](docs/adr/0048-recommendations-and-signals-are-in-scope.md)
(owner decision).** OMIE may emit BUY / SELL recommendations and trade plans,
but only from the `trader` product, and only as **signals that carry their
own evidence**: how often the same setup fired and worked before, the base
rate it must beat, the data it was computed from, and its live paper track
record. Below a minimum sample the output is "insufficient evidence". No
order is ever executed; ESTHMR data is never a signal input; publishing
signals to others waits for legal advice (ADR 0048 §6).

**Research outputs remain neutral** — this rule, as originally written,
still governs them. The research system never emits `BUY`, `SELL`, `HOLD`,
a price target, or any equivalent (`docs/BRIEF.md` §5). The strongest
permitted phrasing there is directional and conditional:

> "Potentially undervalued — here is why, here is the evidence, and here is
> what could prove us wrong."

*Enforced:* `core.interpretation.find_verdict_language` matches forbidden
verdict vocabulary on word boundaries;
`packages/core/tests/test_interpretation.py` asserts no reading in any
branch contains it, and `tests/test_ui_page.py` asserts the same against
what the page actually rendered.

## 3. Honesty about how much evidence there is

Statistical weakness must be structurally impossible to hide.

- **`n_observations` is required on every `Evidence`,** so a result built on
  12 observations is distinguishable from one built on 400 without the
  reader having to ask.
- **An uncertainty interval is required, never optional.**
- **If an interval spans zero, the system says the evidence is
  inconclusive** — in those words — regardless of how large the central
  estimate looks. A confident-looking point estimate with an interval
  through zero is the single most misleading thing this system could
  display.
- **Known limitations travel with the number.** The gold model records that
  its coefficients are not structurally interpretable and that its intervals
  are a lower bound on true uncertainty (ADR 0023); these surface in the UI's
  risk list, not only in a docstring.
- **Every research run is logged** to an immutable experiment log, so that
  repeated looks at the same data can eventually be corrected for. Runs are
  logged through a chokepoint rather than by convention (ADR 0019).

*Enforced:* `core.types.Evidence` requires `uncertainty` and
`n_observations`; `core.interpretation.read_divergence` implements the
crosses-zero rule; `gold.adapters.base.run_valuation` logs every
computation.

## 4. Point-in-time honesty

Presenting a result that used information unavailable at the time it claims
to describe is a form of dishonesty even when unintentional, because it
manufactures a track record that never existed.

Every read is `asof`-parameterised and filtered on `knowledge_date`, and
`tests/leakage/` exists specifically to attack that guarantee with
property-based tests and planted future information. Any new table gets
leakage coverage **in the same change that adds it**, not a phase later —
a lapse that has already happened once (ADR 0020) and should not recur.

## 5. Constraints on AI use

Per `docs/BRIEF.md` §7, and treated as a hard invariant:

- **No number produced by an LLM may enter a valuation, an event study, a
  divergence score, or any computed output. Ever.**
- LLMs do exactly two jobs: structured extraction from documents (validated
  against the source, rejected on mismatch — not warned about), and
  explanation of numbers computed deterministically elsewhere.
- The explanation layer reads `Evidence` objects only. It never sees raw
  data, so it structurally cannot invent numbers.
- **No multi-agent debate.** Several models reading the same numbers produce
  consensus theatre, and a reader takes five agreements as corroboration
  when it is one prior counted five times.
- LLMs are preferred for the live pipeline over historical analysis: a model
  with a recent cutoff already knows how past periods resolved.

*Status:* no LLM is used anywhere in the system today.

## 6. Data ethics

- **Ship code that acquires data. Never ship data.** Users supply their own
  credentials and run acquisition locally. Derived research statistics are
  original analysis and are publishable; raw and vendor data are not.
- **Committed fixtures are synthetic and labelled as such**, so nobody can
  mistake them for market data (`fixtures/README.md`).
- **Never scrape behind authentication.** Rate-limit conservatively, use a
  descriptive User-Agent, and honour `robots.txt`.
- **Read the terms before building on a source**, in Arabic and English
  where both exist, and record findings in `docs/data-sources/` — including
  when the position is *unclear*, which is a finding.

## 7. Uses this project does not serve

Stated plainly so that a contributor can recognise a request that does not
belong here:

- Producing evidence for an enforcement action, or anything presented as
  such.
- Surveillance or profiling of identifiable individuals.
- Marketing a signal, a score, or a track record as a basis for investment
  decisions.
- Any public deployment issuing valuations into Egypt without prior legal
  review — this may constitute investment advice under FRA rules
  (`docs/BRIEF.md` §11) and is not a question for engineers to answer alone.

**No profitability claim is made or implied.** The statistical safeguards
above exist because the base rate of false discovery in this field is very
high.

## 8. Raising a concern

If you believe the system violates something here — or that a rule here is
wrong — open an issue describing the specific behaviour and the rule it
touches. A rule that turns out to be unworkable should be changed
deliberately and in the open, not quietly ignored; see
[`GOVERNANCE.md`](GOVERNANCE.md) for who decides.
