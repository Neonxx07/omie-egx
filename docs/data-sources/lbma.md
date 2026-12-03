# LBMA (London Bullion Market Association) gold reference price

**Used for:** the LBMA gold AM/PM fix reference price — `docs/BRIEF.md` §3.

**Confidence in this integration: UNVERIFIED.** Per `docs/BRIEF.md` §3's
posture toward unverified sources ("Verify before designing around it...
Do not build on it until verified" — the same caution the brief itself
applies to `egxapi.com`), this is flagged explicitly rather than presented
as confirmed.

## Endpoint (default, unconfirmed)

`LbmaAdapter` defaults to `https://prices.lbma.org.uk/json/gold_am.json` /
`gold_pm.json` — a JSON feed commonly referenced by public gold-price
tooling as of this writing. **This has not been independently verified
against LBMA's own terms of use, redistribution rights, or long-term URL
stability for this project.** Before relying on this in anything beyond
local, non-redistributed development use:

- [ ] Confirm the endpoint is current and stable by checking
      lbma.org.uk directly.
- [ ] Read LBMA's terms of use for this data (redistribution,
      commercial use, attribution requirements).
- [ ] Confirm whether a login/API agreement is actually required — if so,
      `LbmaAdapter`'s `base_url`/auth handling needs to change before use.

## Assumed shape

`[{"d": "YYYY-MM-DD", "v": [usd, gbp, eur]}, ...]`. `LbmaAdapter` uses
index 0 (USD) only. A `null` in the USD slot means no fix was published
that day (skipped, not coerced to `0.0`).

## Knowledge date

The AM fix is set ~10:30 London time, the PM fix ~15:00 — `LbmaAdapter`
uses these as `MacroObservation.knowledge_date`, treated as naive UTC by
convention rather than true DST-aware London local time (the same
simplification `docs/adr/0013` makes for EGX timestamps). Good enough to
fix the day-level ambiguity Phase 1 identified; not precise to the minute.

## License / redistribution

**Unconfirmed — do not redistribute raw LBMA price data from this project
until verified.** Only derived statistics (e.g. a divergence estimate that
happens to reference a gold price on a given day) are intended for
publication, consistent with `docs/BRIEF.md` §3's general rule.
