"""The undervaluation screen: which EGX stocks are cheap on their earnings, and why to doubt it.

OMIE's main purpose is finding undervalued stocks. The evidence for Egypt
points at earnings yield: profit relative to price, ``ni_me``, held at
t = 4.6 in both halves of Jensen-Kelly-Pedersen's Egypt data, 1997-2025
(``docs/research/atlas/batch0_jkp_egypt.md``). So the screen ranks by
**earnings yield = 1 / P/E**, from EGX's own daily ``stock-info`` (P/E,
dividend yield, market cap, value traded), and shows beside each stock:

* its **cheapness within its own sector**, since a bank and a pharma
  company are never priced alike: P/E against the sector's median and the
  stock's percentile among sector peers;
* its **dividend yield**, as supporting evidence;
* **value-trap flags**, each a reason to look before trusting the cheapness:
  * a P/E below ``SUSPICIOUSLY_CHEAP`` (often a one-off gain);
  * a recent net loss or a profit fall in EGX's own results announcements;
  * a steep recent price fall;
  * a stale price;
  * a recent corporate-action quarantine.

What it is not:
* A loss-maker has no P/E and is never called cheap.
* EGX does not state the earnings period behind its P/E (unverified,
  ``docs/research/financial-data/README.md``).
* P/E ignores debt, cash and growth.
* The academic evidence is long-short and gross of costs.

This is a research list, ranked by rule, never a recommendation (ADR 0048).
No ESTHMR input.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, timedelta
from pathlib import Path
from statistics import median

__all__ = ["DORMANT_DAYS", "MIN_VALUE_TRADED", "SUSPICIOUSLY_CHEAP", "ValueRow", "value_screen"]

MIN_VALUE_TRADED = 1_000_000.0       # EGP, median daily value traded: a stock that can be bought
SUSPICIOUSLY_CHEAP = 3.0             # P/E below this is more often a one-off gain than a bargain
STALE_DAYS = 10                      # last trade older than this, vs the newest trade date held: flagged
DORMANT_DAYS = 30                    # older than this: suspended or untraded, not a stock that can be bought
STEEP_FALL = -0.25                   # price change over the snapshot history held
MIN_SECTOR_PEERS = 4                 # fewer priced peers and the sector comparison is not made


@dataclass(frozen=True)
class ValueRow:
    isin: str
    ticker: str
    sector: str
    trade_date: date
    close: float
    pe: float
    earnings_yield: float
    dividend_yield: float | None
    market_cap: float | None
    median_value_traded: float
    sector_median_pe: float | None
    sector_percentile: float | None   # 1.0 = the cheapest of its sector by earnings yield
    market_percentile: float          # 1.0 = the cheapest of the screened market
    flags: tuple[str, ...] = field(default=())
    notes: tuple[str, ...] = field(default=())   # screen v2: EGX's P/E and how the filed earnings were built


def _pct_rank(values: list[float], x: float) -> float:
    """Share of values at or below x: with earnings yield, higher = cheaper."""
    return sum(v <= x for v in values) / len(values)


def value_screen(root: Path, *, min_value_traded: float = MIN_VALUE_TRADED,
                 quarantined_since: dict[str, date] | None = None) -> list[ValueRow]:
    """Every liquid, profitable security ranked by earnings yield, cheapest first."""
    import polars as pl

    path = root / "silver" / "stock_info_history" / "stock_info_history.parquet"
    if not path.exists():
        return []
    hist = pl.read_parquet(path).sort(["isin", "trade_date"])
    if hist.is_empty():
        return []
    newest: date = hist["trade_date"].max()  # type: ignore[assignment]
    stats = hist.group_by("isin").agg(
        pl.col("value_traded").median().alias("median_value_traded"),
        pl.col("close").first().alias("first_close"),
        pl.col("trade_date").first().alias("first_date"))
    latest = hist.group_by("isin").last().join(stats, on="isin")

    results = _results_flags(root)
    rows: list[dict[str, object]] = []
    for r in latest.iter_rows(named=True):
        pe = r["pe"]
        if pe is None or pe <= 0 or (r["median_value_traded"] or 0) < min_value_traded:
            continue
        if (newest - r["trade_date"]).days > DORMANT_DAYS:
            continue
        rows.append(r)

    by_sector: dict[str, list[float]] = {}
    for r in rows:
        by_sector.setdefault(str(r["sector"] or "unknown"), []).append(1 / float(r["pe"]))  # type: ignore[arg-type]
    everyone = [1 / float(r["pe"]) for r in rows]  # type: ignore[arg-type]

    out = []
    for r in rows:
        pe = float(r["pe"])  # type: ignore[arg-type]
        ey = 1 / pe
        sector = str(r["sector"] or "unknown")
        peers = by_sector[sector]
        flags = []
        if pe < SUSPICIOUSLY_CHEAP:
            flags.append(f"P/E {pe:.1f} is suspiciously low: check for a one-off gain")
        if (newest - r["trade_date"]).days > STALE_DAYS:  # type: ignore[operator]
            flags.append(f"last traded {r['trade_date']}: the price may be stale")
        first, close = r["first_close"], r["close"]
        if first and close and close / first - 1 <= STEEP_FALL:  # type: ignore[operator]
            flags.append(f"price {close / first - 1:+.0%} since {r['first_date']}: find out why")  # type: ignore[operator]
        if quarantined_since and str(r["isin"]) in quarantined_since:
            flags.append(f"corporate action or unexplained jump on {quarantined_since[str(r['isin'])]}")
        flags += results.get(str(r["isin"]), [])
        out.append(ValueRow(
            isin=str(r["isin"]), ticker=str(r["reuters"] or r["isin"]).replace(".CA", ""), sector=sector,
            trade_date=r["trade_date"], close=float(close), pe=pe, earnings_yield=ey,  # type: ignore[arg-type]
            dividend_yield=float(r["dividend_yield"]) if r["dividend_yield"] else None,  # type: ignore[arg-type]
            market_cap=float(r["market_cap"]) if r["market_cap"] else None,  # type: ignore[arg-type]
            median_value_traded=float(r["median_value_traded"]),  # type: ignore[arg-type]
            sector_median_pe=median(1 / x for x in peers) if len(peers) >= MIN_SECTOR_PEERS else None,
            sector_percentile=_pct_rank(peers, ey) if len(peers) >= MIN_SECTOR_PEERS else None,
            market_percentile=_pct_rank(everyone, ey), flags=tuple(flags)))
    return sorted(out, key=lambda x: -x.earnings_yield)


def _results_flags(root: Path, as_of: date | None = None) -> dict[str, list[str]]:
    """Value-trap evidence from EGX's own results announcements: a loss, or profit below last year's.

    Judged on each company's latest reported period, on the group (consolidated) figure where both are filed.
    With ``as_of`` (screen v2), only announcements made by that day count and the 200-day window ends there;
    without it, as v1 always ran: the window ends today.
    """
    import polars as pl

    path = root / "silver" / "statement_announcements" / "statement_announcements.parquet"
    if not path.exists():
        return {}
    ann = pl.read_parquet(path)
    if ann.is_empty() or "net_profit" not in ann.columns:
        return {}
    if "period_end" in ann.columns:
        # A form whose period ends after its own announcement is a typo in the year (30 such forms, e.g. ISMQ
        # "the period to 2026-09-30" announced 2026-06-17); it is never results. Corrected 2026-11-08.
        ann = ann.filter(pl.col("period_end").is_null()
                         | (pl.col("period_end").cast(pl.Utf8) <= pl.col("announced_at").cast(pl.Utf8).str.slice(0, 10)))
    if as_of is not None:
        ann = ann.filter(pl.col("announced_at").cast(pl.Utf8).str.slice(0, 10) <= as_of.isoformat())
    out: dict[str, list[str]] = {}
    cutoff = ((as_of or date.today()) - timedelta(days=200)).isoformat()
    # The latest period each company reported, and within it the group (consolidated) figure when it filed
    # both: a parent-only form filed minutes later must not replace the group's (MASR, 2026-08-23: group
    # -20%, parent alone +623%). Corrected 2026-11-07; see docs/research/paper_portfolio_rules.md.
    recent = (ann.filter(pl.col("net_profit").is_not_null() & pl.col("isin").is_not_null()
                         & (pl.col("announced_at").cast(pl.Utf8) >= cutoff))
              .with_columns((pl.col("scope") == "consolidated").fill_null(False).alias("_group")
                            if "scope" in ann.columns else pl.lit(False).alias("_group"),
                            pl.col("period_end").fill_null("") if "period_end" in ann.columns
                            else pl.lit("").alias("period_end"))
              .sort(["isin", "period_end", "_group", "announced_at"]).group_by("isin").last())
    for a in recent.iter_rows(named=True):
        now, before = a["net_profit"], a["comparative_net_profit"]
        period = f"period to {a['period_end']}" if a["period_end"] else "latest results"
        if now < 0:
            out[a["isin"]] = [f"net loss in the {period} (EGX announcement {str(a['announced_at'])[:10]})"]
        elif before is not None and before > 0 and now < before:
            out[a["isin"]] = [f"profit fell {now / before - 1:+.0%} in the {period} vs a year earlier "
                              f"(EGX announcement {str(a['announced_at'])[:10]})"]
    for isin, flags in _history_flags(ann).items():
        out.setdefault(isin, []).extend(flags)
    return out


def _history_flags(ann: object) -> dict[str, list[str]]:
    """Traps only a multi-year record shows: a profit after losses, or a profit far above its usual.

    Annual (12-month) results only, consolidated where both are filed, one
    figure per year-end (the latest announcement of it). The archive goes back
    to 2010 (``warehouse.results_history``).
    """
    import polars as pl

    frame = ann if isinstance(ann, pl.DataFrame) else pl.DataFrame()
    if frame.is_empty() or "period_start" not in frame.columns:
        return {}
    annual = (frame.filter(pl.col("net_profit").is_not_null() & pl.col("period_start").is_not_null()
                           & pl.col("period_end").is_not_null())
              .with_columns(pl.col("period_start").str.to_date(), pl.col("period_end").str.to_date())
              .filter(((pl.col("period_end") - pl.col("period_start")).dt.total_days() >= 360)
                      & ((pl.col("period_end") - pl.col("period_start")).dt.total_days() <= 370))
              .with_columns((pl.col("scope") == "consolidated").alias("_cons"))
              .sort(["isin", "period_end", "_cons", "announced_at"])
              .group_by(["isin", "period_end"]).last()
              .sort(["isin", "period_end"]))
    out: dict[str, list[str]] = {}
    for (isin,), g in annual.group_by(["isin"]):
        profits = g["net_profit"].to_list()
        years = [d.year for d in g["period_end"].to_list()]
        if len(profits) < 3 or profits[-1] <= 0:
            continue
        before = profits[-5:-1]
        losses = sum(p < 0 for p in before)
        flags = []
        if losses >= 2:
            flags.append(f"profitable in {years[-1]} after losses in {losses} of the {len(before)} years before: "
                         "the P/E may rest on one good year")
        positive = sorted(p for p in before if p > 0)
        if len(positive) >= 2 and profits[-1] > 3 * positive[len(positive) // 2]:
            flags.append(f"{years[-1]} profit is {profits[-1] / positive[len(positive) // 2]:.1f}x its usual level: "
                         "check for a one-off gain")
        if flags:
            out[str(isin)] = flags
    return out
