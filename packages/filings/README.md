# omie-filings

Deterministic interpretation of the text in Egyptian financial filings:
Arabic-Indic numerals, unit scales, and reporting periods.

No AI, no network, no guessing. Every component returns a value **and** a
confidence, and returns uncertainty rather than a plausible answer when the
source is ambiguous.

Sits between `pdf_reader` (bytes to text) and `core.domain.ExtractedFact`.
See `docs/architecture/filing-intelligence.md`.
