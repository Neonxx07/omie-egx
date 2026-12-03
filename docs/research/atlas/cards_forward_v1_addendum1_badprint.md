# Forward journal: addendum 1, bad-print rule v2 (registered 2026-11-22)

Owner decision 2026-11-22 ("register the v2 rule"). Registered **before any outcome**: the
forward journal (`egx_data/journal/cards_forward.jsonl`) has 0 signals, 0 entries and 0
marks on this date (live since the 2026-11-17 session). Everything else in
`cards_forward_v1_prereg.md` is unchanged.

## Why

D2 (`docs/research/d2_prints_2026-11-22.md`) checked the 166 reversals that §4's rule
treats as bad prints: 113 were real prices (EGX or TradingView shows the same move), 36
bad, 17 unresolved. §4 would therefore replace a real close about two times in three,
erasing real moves from marks (lowest/highest close, rise_hit, fall_hit).

## The rule (replaces §4 for every mark written from 2026-11-22 on)

A close that moves ≥ 10% from the previous close and is back within 3% of it at the next
session (unchanged pattern) is replaced by the previous close **only when**:

1. D2's latest verdict file names it a bad print with usable evidence: verdict
   `corrected` and grade A (EGX), or grade B (TradingView) with independent support
   (a move beyond 20%, or one of ten or more suspects that day); or
2. D2 does not name it real (verdict `confirmed`) and its move exceeds **20%** (EGX's
   widest normal daily limit): a new suspect, an unresolved one, or a TradingView-only
   correction.

Otherwise the close is kept. A mark still waits for session h + 1. The D2 file used is
recorded on every mark (`d2_file`, `d2_sha256`); a later D2 run is new data, not a new rule.

## Versioning

Signal events carry `version: cards_forward_v1.1`. `rules_sha256` changes on this date
because this addendum and `card_journal.py` are rule files; that change is this
registration. The v1 rule (`card_journal.clean_closes`) is kept in the code for history.
