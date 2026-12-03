"""D4: every EGX share seen on this laptop, whether it still trades, and the universe by month.

    .venv/bin/python tools/omie_d4_universe.py

No network. Evidence, per ISIN (shares only: ``EGS`` ISINs):

* prices: ``mubasher_daily``, ``daily_prices`` (EGX price-volume-points), ``stock_info_history``,
  ``eod_prices`` (EGX market-watch since 2026-10-07);
* EGX disclosures (``raw/bff/egx/news-search-history``): first and last notice naming the ISIN,
  the company name and Reuters code they print;
* EGX listing notices (``raw/bff/egx/listing-archive``, ``tools/omie_d4_listing_archive.py``):
  a heading that says de-listing / شطب and names the ISIN is a delisting notice.

Status, first match wins:

* ``trading``: a trade in the last 20 market-watch sessions (market-watch or EGX's stock page);
* ``listed_not_trading``: EGX still lists it (in market-watch, or its EGX stock page was captured
  in the last 14 days) without a recent trade: suspended, dormant or thin;
* ``delisted_notice``: an EGX notice says de-listing;
* ``still_listed``: the company still trades under another ISIN of the same issuer (first 7
  characters, e.g. a rename or reissue), or a labelled EGX filing
  (``reference/d4_leaver_reasons.csv``, "not a leaver") shows it moved, e.g. to the SMEs market;
* ``seen_recently``: no listing evidence now, but a price or disclosure in the last 180 days
  (market-watch misses the SMEs market): status unknown, never counted as gone;
* ``gone_no_notice``: last seen over 180 days ago (delisted, merged or renamed; the evidence
  cannot tell).

A security without prices is listed as such, never filled. Writes ``egx_data/silver/universe_d4/{securities,universe_monthly}_<date>.parquet``.
"""

from __future__ import annotations

import glob
import json
import re
import sys
from datetime import date
from pathlib import Path
from typing import Any

import polars as pl

ROOT = Path(__file__).resolve().parent.parent / "egx_data"
ISIN = re.compile(r"EGS[A-Z0-9]{9}")
DELIST = re.compile(r"de-?\s?list|شطب", re.I)
FIELD = re.compile(r"(Company Name|Reuters Code)\s*:\s*([^<]+)")
FIRST_MONTH = date(2010, 1, 1)
RECENT_SESSIONS, PAGE_FRESH_DAYS, SEEN_RECENT_DAYS = 20, 14, 180


def notices(pattern: str) -> list[dict[str, Any]]:
    rows: dict[int, dict[str, Any]] = {}
    for f in glob.glob(str(ROOT / "raw" / "bff" / "egx" / pattern)):
        rows.update({r["code"]: r for r in json.loads(Path(f).read_text()).get("data") or []})
    return list(rows.values())


def disclosure_evidence() -> pl.DataFrame:
    out = []
    for r in notices("news-search-history/*/*.json") + notices("listing-archive/*/*.json"):
        text = r.get("content") or ""
        fields = dict(FIELD.findall(text))
        heading = (r.get("heading") or "") + " " + (r.get("headingArabic") or "")
        for isin in set(ISIN.findall(text)):
            out.append({"isin": isin, "day": date.fromisoformat(r["dateStamp"][:10]),
                        "name": (fields.get("Company Name") or "").strip() or None,
                        "reuters": (fields.get("Reuters Code") or "").strip() or None,
                        "delist": bool(DELIST.search(heading)), "heading": (r.get("heading") or "").strip()})
    if not out:
        return pl.DataFrame(schema={"isin": pl.String})
    df = pl.DataFrame(out).sort("day")
    return df.group_by("isin").agg(
        pl.col("day").min().alias("first_notice"), pl.col("day").max().alias("last_notice"),
        pl.col("name").drop_nulls().last().alias("notice_name"), pl.col("reuters").drop_nulls().last(),
        pl.col("day").filter(pl.col("delist")).min().alias("delist_notice_day"),
        pl.col("heading").filter(pl.col("delist")).first().alias("delist_heading"))


def price_evidence() -> tuple[pl.DataFrame, pl.DataFrame]:
    s = ROOT / "silver"
    days = pl.concat([
        pl.read_parquet(s / "mubasher_daily" / "mubasher_daily.parquet", columns=["isin", "trade_date"]),
        pl.read_parquet(s / "daily_prices" / "daily_prices.parquet", columns=["isin", "trade_date"]),
        pl.read_parquet(s / "stock_info_history" / "stock_info_history.parquet", columns=["isin", "trade_date"]),
        pl.read_parquet(s / "eod_prices" / "eod_prices.parquet", columns=["isin", "session", "traded"])
        .filter(pl.col("traded")).select("isin", pl.col("session").alias("trade_date")),
    ]).drop_nulls().unique()
    summary = days.group_by("isin").agg(pl.col("trade_date").min().alias("first_price"),
                                        pl.col("trade_date").max().alias("last_price"))
    return summary, days


def moved_by_label() -> list[str]:
    """ISINs a labelled EGX filing shows are still listed (moved market); empty without the file."""
    f = ROOT / "reference" / "d4_leaver_reasons.csv"
    if not f.exists():
        return []
    return pl.read_csv(f).filter(pl.col("reason").str.starts_with("not a leaver"))["isin"].to_list()


def status(today: date) -> pl.Expr:
    """The status rule in the module docstring, over traded_recently, listed_now, delist_notice_day,
    still_listed, last_seen."""
    return (pl.when(pl.col("traded_recently")).then(pl.lit("trading"))
            .when(pl.col("listed_now")).then(pl.lit("listed_not_trading"))
            .when(pl.col("delist_notice_day").is_not_null()).then(pl.lit("delisted_notice"))
            .when(pl.col("still_listed")).then(pl.lit("still_listed"))
            .when(pl.col("last_seen") >= today - pl.duration(days=SEEN_RECENT_DAYS)).then(pl.lit("seen_recently"))
            .otherwise(pl.lit("gone_no_notice")).alias("status"))


def main() -> int:
    s = ROOT / "silver"
    prices, days = price_evidence()
    notes = disclosure_evidence()
    eod = pl.read_parquet(s / "eod_prices" / "eod_prices.parquet", columns=["isin", "ticker", "session", "traded"])
    recent = sorted(eod["session"].unique())[-RECENT_SESSIONS:]
    raw_info = pl.read_parquet(s / "stock_info_history" / "stock_info_history.parquet",
                               columns=["isin", "name", "reuters", "listing_date", "trade_date", "captured"]) \
        .with_columns(pl.col("captured").str.slice(0, 10).str.to_date(strict=False).alias("captured_day"))
    newest_page = raw_info["captured_day"].max()
    listed_now = set(eod["isin"]) | set(
        raw_info.filter(pl.col("captured_day") >= newest_page - pl.duration(days=PAGE_FRESH_DAYS))["isin"])
    traded_recently = set(eod.filter(pl.col("session").is_in(recent) & pl.col("traded"))["isin"]) | set(
        raw_info.filter(pl.col("trade_date") >= recent[0])["isin"])
    info = (raw_info.sort("trade_date").group_by("isin")
            .agg(pl.col("name").last(), pl.col("reuters").last().alias("info_reuters"), pl.col("listing_date").min()))
    names = pl.read_parquet(s / "mubasher_daily" / "mubasher_daily.parquet", columns=["isin", "ticker"]).unique("isin")
    sec = (prices.join(notes, on="isin", how="full", coalesce=True)
           .join(info, on="isin", how="left").join(names, on="isin", how="left")
           .filter(pl.col("isin").str.starts_with("EGS")))
    sec = sec.with_columns(
        pl.coalesce("ticker", pl.col("info_reuters").str.split(".").list.first(),
                    pl.col("reuters").str.split(".").list.first()).alias("ticker"),
        pl.coalesce("name", "notice_name").alias("name"),
        pl.min_horizontal("listing_date", "first_price", "first_notice").alias("first_seen"),
        pl.max_horizontal("last_price", "last_notice").alias("last_seen"),
        pl.col("isin").is_in(list(listed_now)).alias("listed_now"),
        pl.col("isin").is_in(list(traded_recently)).alias("traded_recently"),
        pl.col("last_price").is_not_null().alias("has_prices"),
    )
    live_issuers = sec.filter(pl.col("listed_now") | pl.col("traded_recently"))["isin"].str.slice(0, 7)
    sec = sec.with_columns(((pl.col("isin").str.slice(0, 7).is_in(live_issuers.to_list())
                             & ~pl.col("listed_now") & ~pl.col("traded_recently"))
                            | pl.col("isin").is_in(moved_by_label())).alias("still_listed")
    ).with_columns(status(date.today())).select("isin", "ticker", "name", "status", "first_seen", "last_seen", "first_price", "last_price", "has_prices",
             "first_notice", "last_notice", "delist_notice_day", "delist_heading", "listed_now").sort("status", "isin")

    # Universe by month: listed from first_seen; a gone security until the month of its notice, else its last_seen.
    gone_end = pl.coalesce("delist_notice_day", "last_seen")
    months = pl.date_range(FIRST_MONTH, date.today(), "1mo", eager=True).alias("month").to_frame()
    live = sec.with_columns(pl.when(pl.col("status").is_in(["trading", "listed_not_trading", "seen_recently"]))
                            .then(pl.lit(date.today())).otherwise(gone_end).alias("end"))
    priced_months = days.select("isin", pl.col("trade_date").dt.truncate("1mo").alias("month")).unique() \
        .with_columns(pl.lit(True).alias("has_price_in_month"))
    monthly = (months.join(live.select("isin", "status", "first_seen", "end"), how="cross")
               .filter((pl.col("first_seen").dt.truncate("1mo") <= pl.col("month"))
                       & (pl.col("end") >= pl.col("month")))
               .join(priced_months, on=["isin", "month"], how="left")
               .with_columns(pl.col("has_price_in_month").fill_null(False))
               .select("month", "isin", "status", "has_price_in_month").sort("month", "isin"))

    folder = s / "universe_d4"
    folder.mkdir(parents=True, exist_ok=True)
    tag = date.today().isoformat()
    sec.write_parquet(folder / f"securities_{tag}.parquet")
    monthly.write_parquet(folder / f"universe_monthly_{tag}.parquet")
    print(f"{sec.height} share ISINs: " + ", ".join(f"{k} {v}" for k, v in sec["status"].value_counts().sort("status").iter_rows()))
    gone = sec.filter(pl.col("status").is_in(["delisted_notice", "gone_no_notice"]))
    print(f"gone: {gone.height}, of which with any prices on this laptop: {gone['has_prices'].sum()}")
    by_year = monthly.filter(pl.col("month").dt.month() == 1).group_by("month").agg(
        pl.len().alias("listed"), pl.col("has_price_in_month").sum().alias("priced")).sort("month")
    print("January each year: listed shares seen / with a price that month")
    for m, n, p in by_year.iter_rows():
        print(f"  {m.year}: {n} / {p}")
    print(f"written {folder}/securities_{tag}.parquet and universe_monthly_{tag}.parquet")
    return 0


if __name__ == "__main__":
    sys.exit(main())
