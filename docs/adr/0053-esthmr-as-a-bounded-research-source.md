# 53. ESTHMR as a bounded research source through its MCP

Date: 2026-11-07

## Status

Accepted by the repository owner (2026-11-07 brief: an MCP-powered EGX
intelligence acquisition system). Amends ADR 0048 §5 ("ESTHMR stays a
read-only research aid and never an input") as below. ADR 0050 and 0052
stand.

## Context

ESTHMR's MCP serves EGX filings since 2010, insider trades, a corporate
calendar, macro, news headlines and per-session movers, within a daily
allowance and terms that forbid bulk reproduction. Its audit
(`docs/research/esthmr_mcp_capabilities.md`) found information OMIE lacked
on the first day: filings behind unexplained moves, a reported rate change,
corporate actions due within days.

## Decision

1. **OMIE may acquire from ESTHMR's MCP, within its allowance and terms.**
   The agent makes the calls; code plans them from OMIE's own signals and
   records them (`news.mcp_intel`). OMIE uses at most half the daily
   allowance. No scraping, no use of Claude's stored credentials by OMIE's
   code, no posting, voting or portfolio tools.
2. **Events, not copies.** OMIE stores structured events with the original
   source's link (an EGX filing, an outlet's article), publication and
   retrieval times, and a hash of each response; never the responses.
3. **Evidence, extraction and interpretation stay apart** in every event;
   an interpretation is labelled hypothesis or evidence-supported, never fact.
4. **Use:** events may inform explanations, investigations, the corporate-
   action calendar and research hypotheses. A **scored** input (a journal
   prediction, the paper portfolio, a promoted signal) uses a fact only once
   it is checked against its primary source (the EGX filing, the CBE), never
   on ESTHMR's word alone.
5. **The relevance score measures research usefulness**, not the chance of a
   price move, and is published with its factors.

## Consequences

* OMIE's explanations improve at once (AMES: from "nothing" to a board filing
  on the day of the move).
* The allowance makes ESTHMR a complement to OMIE's own collection, not a
  replacement: price history and full statements still need their own
  sources.
* Whether any ESTHMR-derived event predicts returns is untested and will be
  pre-registered before it is believed.
