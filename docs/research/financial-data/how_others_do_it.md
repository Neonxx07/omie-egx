# How other EGX projects and products get company financial statements (2026-10-30)

**Method:**
* Public pages only; no logins; no requests to egx.com.eg.
* One `esthmr_guide` call.
* Blocked sites left alone.
* **[U]** = unverified (snippet, inference, or no stated source).

## Who gets what, from where

| project / product | type | fundamentals source | method | allowed for OMIE? |
|---|---|---|---|---|
| [EGX-Financial-Data-Platform](https://github.com/Ahmedwael12345/EGX-Financial-Data-Platform) | GitHub | StockAnalysis.com (= S&P Capital IQ) | `curl_cffi` browser impersonation + faked Referer | **no** (scraping, impersonation; StockAnalysis bans bots) |
| [EGX_Financial_Analysis](https://github.com/BadAr-78/EGX_Financial_Analysis), [EGX-Insight](https://github.com/sarahmagdii733-debug/EGX-Insight-Financial-Analytics) | GitHub student projects | StockAnalysis.com | scraping | **no** |
| [investor-egx](https://github.com/labib2002/investor-egx) | GitHub pipeline | TradingView scanner (FactSet), yfinance fallback | unofficial endpoints; Investing.com `tvc*` now 403; keeps a bot-protection bypass tool (`cloudscraper`) | **no** |
| [HORUS](https://github.com/mohamedredasafan1/HORUS) | GitHub terminal | **EODHD API** (own key) | licensed API | **yes** (EODHD personal terms) |
| [egy-finance-radar](https://github.com/Abdelwahab313/egy-finance-radar) (MIT) | GitHub | **hand-curated, dated fundamentals**; warns "yfinance… fundamentals for EGX are often wrong" | manual entry | **yes** (OMIE's owner-entry route) |
| [thndr-mcp](https://github.com/armaaar/thndr-mcp) | GitHub | Thndr's private API | reverse-engineered, user session | **no** |
| Kaggle / Mendeley | datasets | no EGX fundamentals dataset. [Mendeley 7chdr568x7](https://data.mendeley.com/datasets/7chdr568x7/1) (index data) "purchased from EGID", CC BY | purchase | evidence that **EGID sells to individual researchers** |
| **ESTHMR** ([about](https://esthmr.com/about)) | Egyptian app + MCP | "the Egyptian Exchange (prices, disclosures, insiders' bulletins)", filings from 2010; **no EGX/EGID licence stated**; collection method unstated [U] | — | spot checks only, via its MCP (no bulk; never a signal input, ADR 0048) |
| Thndr | broker app | prices from EGID ([Zawya](https://www.zawya.com/en/economy/north-africa/egid-the-backbone-of-the-egyptian-exchange-e990yyts)); fundamentals vendor unnamed [U] | — | not a source |
| EFG Hermes One | broker app | in-house research plus third-party feeds | — | not a source |
| Mubasher / Decypha | vendor | **no source stated** ([FAQ](https://decypha.com/faq/faq.html)); likely in-house entry from EGX filings [U] | — | only via a Decypha licence |
| Arab Finance | news + "Data Bank" | not stated | — | not a source |
| Zawya | LSEG | Refinitiv/Worldscope | licensed | only via an LSEG contract |
| **Yahoo Finance (.CA)** | portal | statements: **Morningstar** ([SLN2310](https://help.yahoo.com/kb/SLN2310.html)); estimates: S&P; prices: ICE | licensed | no (yfinance is unofficial) |
| **Google Finance** | portal | **S&P and Fiscal.ai** ([disclaimer](https://www.google.com/intl/ar/googlefinance/disclaimer/)) | licensed | no |
| Simply Wall St, StockAnalysis, Seeking Alpha | portals | S&P Global MI | licensed | manual spot checks only |
| TradingView | portal | FactSet | licensed | no |
| MarketScreener, Investing.com | portals | vendor unconfirmed [U] | — | no (terms forbid reuse) |
| African Markets | report library | **no Egypt** ([library](https://www.african-markets.com/en/annual-reports)) | — | dead end |

## Academic sources (12 EGX papers, 2003–2025)

| source | papers |
|---|---|
| annual reports / company websites, hand-collected | **9** |
| Refinitiv / Thomson Reuters / Datastream / Worldscope | **6** |
| EGX website / publications | 3 |
| Mubasher.info | 2 |
| Investing.com | 2 |
| EGID | 1 (plus the Mendeley dataset) |
| Capital Market Authority (now FRA) | 1 |
| OCR (Tesseract) on annual reports | 1 |

* None cites Compustat, Orbis, Capital IQ or Bloomberg.
* Caveats repeated in the papers:
  * Refinitiv covers mainly larger firms;
  * samples lose 30–40% of firms to missing reports.
* Papers:
  * [El-Deeb et al. 2023](https://www.emerald.com/jhass/article/5/4/293/223967/Does-audit-quality-moderate-the-impact-of);
  * [Ismail & Obiedallah 2022](https://pmc.ncbi.nlm.nih.gov/articles/PMC9526534/) (reports from firm websites and **EGID**);
  * [Mahboub & Ghanem 2025](https://www.frontiersin.org/journals/sustainability/articles/10.3389/frsus.2025.1566204/full);
  * [Basiony et al. 2025](https://ideas.repec.org/a/spr/futbus/v11y2025i1d10.1186_s43093-025-00460-7.html);
  * [Ahmed, Burton & Dunne 2017](https://ideas.repec.org/a/eme/jaeepp/jaee-04-2015-0024.html);
  * [Özkan](https://hull-repository.worktribe.com/OutputFile/380188);
  * others from search snippets.

## Data programmes

* **No EGX/EGID licensing programme for fintechs or startups found.**
* EGID calls itself "the sole distributor of EGX market data"; other
  vendors take the data from EGID.
* **AUC's Qalaa Financial Services lists EGID as a partner**: "the
  aggregator and authorized distributor of the Egyptian Listed Companies'
  data" ([AUC](https://business.aucegypt.edu/ar/node/856)). Universities get
  data from EGID.
* The FRA FinTech Sandbox (2025) and CORBEH (EGX/FRA, 2023) are for
  licensed fintech businesses, not a private research platform.

## Lessons

1. **Every real supply chain ends in a paid licence or in people reading
   filings.**
   * Global portals resell four vendors: Morningstar, S&P, FactSet, LSEG.
   * Researchers hand-collect, or use Refinitiv through a university.
   * Every open-source EGX fundamentals project either scrapes a licensed
     resale site (often with browser impersonation) or is hand-entered.
   * Only the EODHD-backed and the manual approaches are usable by OMIE.
2. **The cheapest legitimate combination:** EODHD personal ($599.90/yr) for
   breadth, plus dated manual entry from company PDFs for depth and
   verification. Academics show hand-collection works at 50–125 firms.
3. **The route we missed: EGID's researcher channel.** EGID evidently sells
   to individual researchers and partners with AUC.
   * The EGID inquiry should ask for an **individual-researcher /
     non-display licence for Fundamental data, including past annual
     reports**.
   * Ask AUC whether external researchers can use EGID or Refinitiv on site.
4. **Mubasher/Decypha and ESTHMR state no source or licence** for their
   statements. Keep them to spot checks; ask before relying on them.
5. **Dead ends, so nobody re-checks them:**
   * no Kaggle EGX fundamentals;
   * African Markets has no Egypt;
   * Investing.com endpoints are blocked;
   * no EGX/EGID startup programme.

**Unverified:**
* fundamentals vendors for Thndr, Investing.com, MarketScreener, Mubasher
  and Arab Finance;
* ESTHMR's collection and licensing;
* papers 4–10, which come from search snippets.
