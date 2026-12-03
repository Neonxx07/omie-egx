# omie-news

News Catcher (permitted sources → versioned, deduplicated items with
first-seen timestamps and source health) and News Reader (bilingual,
rule-based extraction of ISINs, tickers, organisations, event types, dates
and figures as claims with evidence). Design: `docs/design/news-and-filing-extraction.md`.

No source runs without a recorded access verdict. Stored items live under the
private warehouse root, never in the repository.
