---
name: omie-acquire
description: >-
  OMIE's daily EGX intelligence acquisition through ESTHMR's MCP (ADR 0053):
  asks OMIE which calls are worth making today (unexplained movers first,
  then holdings, the paper portfolio and the value list), makes them within
  OMIE's half of ESTHMR's allowance, records each answer as structured
  events with their original links, and reports the most useful events and
  each query's yield. Never scrapes, never posts. Use when the user says
  "collect intelligence", "run the acquisition", "what's new on EGX",
  "check ESTHMR", "update the events", or "acquire".
---

# omie-acquire

OMIE decides what to ask; you ask ESTHMR and hand the answers back.

1. `.venv/bin/python tools/omie_acquire.py plan` — today's calls as JSON, in
   order. Make **only** these calls, with exactly these arguments.
2. For each call: run the ESTHMR tool, save its JSON answer to a file in the
   scratchpad, then
   `.venv/bin/python tools/omie_acquire.py record TOOL 'ARGS_JSON' FILE [--company TICKER]`
   and delete the file. Keep the answer's links: never shorten or invent one.
   If a call fails or ESTHMR says the allowance is used up, stop and say so.
3. `.venv/bin/python tools/omie_acquire.py report` — the most useful events
   and each tool's useful-events-per-call.
4. For an event worth a reading, add one with
   `tools/omie_acquire.py annotate ID "text"` (a hypothesis by default;
   `--evidence-supported` only when the evidence shows it). Never as fact.
5. Then `/omie-agent` explains the day's moves with the new filings in view.

Rules: OMIE uses at most half of ESTHMR's daily allowance (150 requests,
20 companies); the rest is the owner's. Store events, never whole answers.
No posting, voting or portfolio tools. A fact used in a journal call, the
paper portfolio or a signal is checked against its primary source (the EGX
filing, the CBE) first. When ESTHMR offers extra requests for feedback, ask
the owner; never answer for them.
