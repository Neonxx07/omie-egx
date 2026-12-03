# omie-eventstudy

Event study engine — Phase 4b.

AR → CAR → CAAR against a market model, with Dimson (1979) or
Scholes-Williams (1977) thin-trading beta corrections. Non-parametric tests
(Corrado rank, generalized sign) are **primary**; the t-test is reported for
comparison because thin trading breaks its normality assumption.

Deliberately venue- and event-agnostic: the trading-day grid comes from the
benchmark's own observed bars (so holidays are handled without a calendar
rule), the benchmark is a parameter, and `Event` carries an optional entity
plus a metadata channel — so macro events, which move the local index and
need an external benchmark, can use this engine later without a rewrite
(`docs/design/v2-scope.md` §3).

**Never forward-fills.** A day the security did not trade produces no
observation at all.
