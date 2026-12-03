# D4: why the leavers left — batch 1 (2026-11-28)

Owner 2026-11-28: "yes start it today". ESTHMR `search_filings` (kind `delisting`), one
company per search, 15 searches, 17 companies of the day's allowance (OMIE's cap is 20).
Each label rests on the linked EGX notice (egx.com.eg NewsID); facts only, no ESTHMR text kept.
Labels: `egx_data/reference/d4_leaver_reasons.csv` (private data, not committed).

16 most recent leavers (of 76):

| reason | count | companies | what holders got |
|---|---|---|---|
| voluntary delisting | 5 | ACRO, ESRS, IRAX, DCRC, IDHC | a fair-value buyout (IRAX still trades OTC; IDHC stays listed in London) |
| merger | 3 | ODID, EMDE, EMRI (all 2022-11-16) | shares of the merged company |
| mandatory: rule breaches, free float, SMEs | 5 | MKIT, ARPI, TRST, PTCC, GOCO | unknown; the real losses are likely here |
| mandatory: liquidation | 1 | UASG | liquidation proceeds, if any |
| final delisting, reason not in the excerpt | 1 | PACH | unknown |
| not found | 1 | ASHC (EDRs) | unknown |

**What it means:** of 15 leavers with a filing, 8 (voluntary + merger) paid holders a price or
new shares. Treating every leaver as a total loss would overstate survivorship bias; ignoring
them (today) understates it for the 6 mandatory cases. Exit amounts are not yet read (they sit
in the linked PDFs).

**Dates do not match the prices:** several leavers stop in our price data long before their
delisting date (GOCO last priced 2023-01, delisting notice 2025-06; MKIT 2025-11 vs 2026-08).
Suspension or inactive-market periods, not held by Mubasher.

Next batches: the remaining 60 leavers (2013–2021), about 15 a day.

## Batch 2 (2026-11-29)

15 more leavers (2018–2022), same method (EGX filing found through ESTHMR `search_filings`,
labels in the private CSV). About 19 ESTHMR companies used (one broad "Cement" search showed 8).

| Reason | Count | Tickers |
|---|---|---|
| Voluntary (buyout at fair value) | 8 | SMPP (offer EGP 74.50), NBKE, AITG, ESGI, NCGC, ALEX, NCEM, EITP (100% bought by Adeptio) |
| Mandatory | 1 | NCIN |
| Final delisting, reason not in excerpt | 2 | SUCE, TORA (same day, 2021-01-13) |
| Not a leaver | 2 | GETO (moved to the SMEs market, filing to 2024), AIVC (renamed, now CFGH) |
| Not found | 2 | RMTV, Modern Water Proofing (Bitumen) |

**Running total, 31 labelled:** 13 voluntary, 3 merger, 7 mandatory (incl. 1 liquidation),
3 reason unclear, 3 not found, 2 not real leavers. Of the 23 with a clear reason, 16 (70%)
paid holders a price or new shares.

**New D4 gap:** the status rule calls a stock "gone" when it moves to the SMEs market or is
renamed to a new ISIN. Those are still listed; their prices should be joined, not dropped.

Remaining: 45 leavers (2013–2019).

**Fixed 2026-11-29:** new status `still_listed` in `tools/omie_d4_universe.py`, after
`delisted_notice`: another ISIN of the same issuer (first 7 characters) still trades, or a
labelled EGX filing says "not a leaver". It moved 4 ISINs out of "gone": Al Arafa (→ CFGH),
El Arabia (→ AIHC), Real Estate Egyptian Consortium (→ AREH), Genial Tours (SMEs market).
No other status changed because of the rule.

**Buyout prices (2026-11-29, from EGX filing text via ESTHMR, no PDFs stored):** SMPP 74.50,
NBKE 20.03, NCGC 50.00, ALEX 6.00, EITP 6.32, AITG 28.50 (offer; delisting price not confirmed).
Still to read: ACRO, ESRS, IRAX, DCRC, IDHC, ESGI, NCEM (EGX budget used today; PDFs will be
read in memory, never saved).

**PDF reader (2026-12-01):** `tools/omie_d4_buyout_pdf.py` fetches an EGX bulletin PDF into
memory (Scrapling; plain urllib is refused), OCRs it (Arabic + English, scans have no text
layer) and prints the price lines. Nothing is written to disk. ESGI: fair value EGP 4.77
(Baker Tilly); the buy price floor reads ~1.71 by OCR, to be checked. The NewsDetails page
does not serve its PDF link to a plain fetch, so the other 6 need their PDF links from ESTHMR
(`document` field) first.
