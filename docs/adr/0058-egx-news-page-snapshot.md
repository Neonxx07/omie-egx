# 58. EGX.news: keep what the public homepage receives, never decrypt

Date: 2026-11-17

## Status

Accepted by the repository owner (2026-11-17; owner's own `capture_egx.py`, adapted as
`tools/omie_egxnews_capture.py`). Owner decision under ADR 0055; the risk is the owner's.

## Context

EGX.news (terms of August 2026, §4) forbids extracting data with bots "without explicit
permission" and bypassing "encryption controls". Its market API
(`server.egx.news/api/market/home`) answers encrypted (`iv` + `ciphertext`). The homepage
also embeds a plain Next.js `initialData` snapshot: indices with day/week/month/YTD
changes, market breadth, volume/value/trades, investor flows, news and recommendations.

## Decision

1. Keep the page's own `initialData` snapshot and any readable JSON the public homepage
   receives, unchanged, in `egx_data/raw/egxnews/YYYY-MM-DD/capture.ndjson`. Private.
2. **Never decrypt.** Encrypted answers are counted, not stored. No sign-in, nothing
   submitted, no session token stored, no paid endpoint called.
3. Bounded: headless, one page, ≤ 600 s, low priority, browser closed in `finally`. Run on
   demand; not scheduled.
4. Not an input to any registered result (ADR 0054). Check before trusting: on
   2026-11-17 its EGX30 (51,599.69, −1.15%) matched EGX's own close of the 16th, but its
   written news contained invented figures (EGX30 "28,450", COMI "above EGP 300").
