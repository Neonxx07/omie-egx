# C7 v1 result: F5 veto on the value portfolio — INCONCLUSIVE (2026-11-28)

Preregistration: `c7_f5_veto_prereg.md` (committed 6c6da84 before the count). Run:
`tools/omie_c7_veto.py` (7 s), months in `egx_data/research/c7/veto_v1.parquet`; tests
`tests/test_c7_veto.py` and `test_veto_blocks_a_new_buy_but_never_sells_a_held_stock`. One run.

| | months | months changed | veto − plain, net per month |
|---|---|---|---|
| 2019–2021 (direction) | 36 | 11 | −0.80% |
| 2022–2023 (validation) | 24 | 0 | 0.00% |
| 2024→ (holdout) | 33 | 6 | −0.02% |
| validation + holdout | 57 | 6 | −0.01% (90% lower bound −0.04%) |

**Vetoed buys 2019-01 → 2026-10: 4** (20 needed). **RESULT: INCONCLUSIVE** (rule 1). The
veto is not used. Where it acted, it did not help (the replacement stocks did worse,
mostly in 2019–2021).

Why so few: F5 needs an expensive or unscored stock with a volume spike; the value
portfolio buys cheap stocks. The two almost never meet. More "changed" months than vetoes:
one blocked buy changes the following months too (band, sector cap).

Rule 16 (stop) was not tested: no rise type passes, so no winners to set a stop from.
C7 is closed for v1; it reopens only if a type reaches the card rules' 60% or a rise type passes.
