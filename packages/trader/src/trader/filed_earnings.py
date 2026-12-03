"""Earnings as filed: trailing-twelve-month net profit from EGX results forms, in EGP, with its basis stated.

Why this exists (audit of 2026-11-07, ``docs/research/esthmr_audit_2026-11.md``):

* **EGX's P/E does not say which year it uses, and it is not the same year
  for every company.** LCSW's P/E of 3.1 rested on FY2024 profit (EGP 979m)
  while FY2025 (EGP 356m) had been filed eight months earlier: 7.9 on the
  filed year. The screen ranked LCSW first on a stale figure.
* **ESTHMR's P/E uses the newest filed annual EPS**, consistent but stale by
  up to a year: ELKA 4.7 on FY2025 against 2.7 on the last twelve months.
* **Some companies file in US dollars** (Valmore, VLMR). ESTHMR shows "no
  published figure"; a naive sum gives a P/E of 157. The form states its
  currency, so it is converted at the CBE rate OMIE holds.

Corrected the same day, before any rule was built on it (verification of
the 2027 roadmap):

* **Fiscal years that do not start in January were dropped.** 41 of 255
  filers never file a form starting 1 January; 42 close their year in June
  (EAST, EGAL, EGCH, MPCI, NIPH and 29 other liquid stocks). Each company's
  fiscal year is now read from its own twelve-month forms.
* **30 forms claim a period that ends after their own announcement** (a
  typo in the year: MOED announced 2023-01-16 "the quarter to 2023-09-30").
  They are never used.
* **Bases were mixed** (a group year plus a parent-only half-year), and the
  scope a form states is not always there: MEGM's 2026 forms state none,
  but their comparatives are the group figures filed a year earlier. EAST's
  group form for the half to 2025-12-31 reads 6.05 million against 6.05
  billion on its own form: a unit slip.
* **Restatements are normal** (LCSW restated H1 2025 from 148m to 190m;
  EGBE from 915m to 1,674m), so the latest form's own comparative, the
  company's current figure on the same basis, is preferred to the form
  filed a year earlier.

Rules:

* A form counts from its announcement: with ``as_of``, only forms announced
  on or before that day are seen (point in time).
* Year-to-date forms start on the company's fiscal-year start (the first day
  of its latest twelve-month form, else its most common period start).
  Stand-alone quarter forms are not used.
* The twelve months end at the latest period the company filed. They are
  built on one basis: the group's (consolidated) forms first; a form that
  states no scope takes the basis whose figure a year earlier its own
  comparative repeats. A company that has filed a group year is judged on
  the group only: its own-company accounts never stand for it.
* TTM = the latest fiscal year + this year's YTD − the same YTD a year
  earlier, from the latest form's own comparative, else from the form filed
  then. Figures for related periods ``UNIT_SLIP`` times apart are in
  different units: nothing is built.
* When the newest period cannot be built on that basis (a group's half-year
  not yet held, only its own), the twelve months end at the latest period
  that can, if it is at most ``LAG_DAYS`` older; ``ytd_end`` says which.
* Forms in US dollars are converted at the CBE rate in force on ``as_of``
  (today when not given), so the P/E compares like with like.

Nothing is estimated: a company without the pieces gets ``None`` and the reason.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path
from typing import Any

__all__ = ["FiledEarnings", "PE_DISAGREEMENT", "STALE_DAYS", "UNIT_SLIP", "filed_earnings", "pe_check"]

PE_DISAGREEMENT = 0.5           # EGX's P/E differs from the filed-TTM P/E by more than this share: say so
STALE_DAYS = 400                # a latest form older than this cannot stand for the last twelve months
UNIT_SLIP = 500.0               # figures for related periods this far apart are in different units
MATCH = 0.02                    # a comparative within 2% of a form filed a year earlier repeats that form
_USD = ("us dollar", "usd", "dollar", "$")
_EGP = ("egyptian pound", "egp", "")
LAG_DAYS = 100                  # when the newest period cannot be built, the group's one a quarter older may be
_DAY_SLACK = 3                  # period ends a few days apart (29 vs 28 February) are the same period


@dataclass(frozen=True)
class FiledEarnings:
    isin: str
    ttm_egp: float | None          # trailing twelve months, EGP
    fy_egp: float | None           # latest fiscal year, EGP
    fy_end: date | None
    ytd_end: date | None           # end of the latest period used (or held, when nothing could be built)
    basis: str                     # how TTM was built, or why it could not be
    currency: str                  # the form's currency
    fx: float | None               # EGP per unit of that currency used, None for EGP
    scope: str = ""                # "group", "company" (its own forms) or "unstated" (no scope on the forms)


def _fx(root: Path, currency: str, on: date) -> float | None:
    if currency.lower().strip() in _EGP:
        return 1.0
    if currency.lower().strip() not in _USD:
        return None
    import duckdb

    store = root.parent / "omie_egx.duckdb"
    if not store.exists():
        return None
    with duckdb.connect(str(store), read_only=True) as con:
        row = con.execute("select value from macro_observations where series_id = 'EGP_PER_USD' and "
                          "effective_date <= ? order by effective_date desc limit 1", [on.isoformat()]).fetchone()
    return float(row[0]) if row else None


def _currency(r: dict[str, Any]) -> str:
    c = str(r.get("currency") or "").lower().strip()
    return "EGP" if c in _EGP else "USD" if c in _USD else c


def _year_back(d: date) -> date:
    try:
        return d.replace(year=d.year - 1)
    except ValueError:                      # 29 February
        return d.replace(year=d.year - 1, day=28)


def _twelve_months(r: dict[str, Any]) -> bool:
    days: int = (r["period_end"] - r["period_start"]).days
    return 360 <= days <= 370


def _fy_label(end: date) -> str:
    return f"FY{end.year}" if end.month == 12 else f"FY{end.year - 1}/{end.year % 100:02d}"


def _forms(root: Path, as_of: date | None) -> list[dict[str, Any]]:
    """Usable forms, oldest period first: dated, with a period that had ended when announced."""
    import polars as pl

    path = root / "silver" / "statement_announcements" / "statement_announcements.parquet"
    if not path.exists():
        return []
    ann = pl.read_parquet(path)
    if ann.is_empty() or "period_start" not in ann.columns or "net_profit" not in ann.columns:
        return []
    for col in ("comparative_net_profit", "scope", "currency"):
        if col not in ann.columns:
            ann = ann.with_columns(pl.lit(None).alias(col))
    forms = (ann.filter(pl.col("net_profit").is_not_null() & pl.col("period_start").is_not_null()
                        & pl.col("period_end").is_not_null() & pl.col("isin").is_not_null()
                        & pl.col("announced_at").is_not_null())
             .with_columns(pl.col("period_start").cast(pl.Utf8).str.to_date(strict=False),
                           pl.col("period_end").cast(pl.Utf8).str.to_date(strict=False),
                           pl.col("announced_at").cast(pl.Utf8).str.slice(0, 10).str.to_date(strict=False)
                           .alias("_day"))
             .filter(pl.col("period_start").is_not_null() & pl.col("period_end").is_not_null()
                     & pl.col("_day").is_not_null() & (pl.col("period_start") < pl.col("period_end"))
                     & (pl.col("period_end") <= pl.col("_day"))))
    if as_of is not None:
        forms = forms.filter(pl.col("_day") <= as_of)
    return forms.sort(["isin", "period_end", "announced_at"]).select(
        "isin", "announced_at", "period_start", "period_end", "net_profit", "comparative_net_profit", "scope",
        "currency").to_dicts()


def _fiscal_start(rows: list[dict[str, Any]]) -> tuple[int, int]:
    twelve = [r for r in rows if _twelve_months(r)]
    if twelve:
        s = twelve[-1]["period_start"]
        return s.month, s.day
    return Counter((r["period_start"].month, r["period_start"].day) for r in rows).most_common(1)[0][0]


def _scope(r: dict[str, Any]) -> str | None:
    s = r.get("scope")
    return s if s in ("consolidated", "standalone") else None


def _apart(a: float, b: float) -> bool:
    a, b = abs(a), abs(b)
    return a > 0 and b > 0 and max(a, b) / min(a, b) >= UNIT_SLIP


Index = dict[tuple[str | None, date, date], dict[str, Any]]


def _pick(index: Index, start: date, end: date, scopes: tuple[str | None, ...]) -> dict[str, Any] | None:
    for scope in scopes:
        for (sc, st, en), r in index.items():
            if sc == scope and st == start and abs((en - end).days) <= _DAY_SLACK:
                return r
    return None


def _basis(latest: dict[str, Any], index: Index) -> str:
    """group, own or unstated: what the form says, else what its own comparative repeats."""
    scope = _scope(latest)
    if scope is not None:
        return "group" if scope == "consolidated" else "own"
    comparative = latest.get("comparative_net_profit")
    if comparative is not None:
        start, end = _year_back(latest["period_start"]), _year_back(latest["period_end"])
        hits = [basis for basis, sc in (("group", "consolidated"), ("own", "standalone"))
                if (p := _pick(index, start, end, (sc,))) is not None
                and abs(float(p["net_profit"]) - float(comparative)) <= MATCH * max(abs(float(comparative)), 1.0)]
        if len(hits) == 1:
            return hits[0]
    return "unstated"


def _scopes(basis: str, group_reporter: bool) -> tuple[str | None, ...]:
    if basis == "group":
        return ("consolidated", None)
    if basis == "own":
        return ("standalone", None)
    return (None, "consolidated" if group_reporter else "standalone")


@dataclass(frozen=True)
class _Chain:
    ttm: float | None
    basis: str
    latest: dict[str, Any]
    fy: dict[str, Any] | None


def _build(latest: dict[str, Any], index: Index, basis: str, group_reporter: bool) -> _Chain:
    start, end = latest["period_start"], latest["period_end"]
    if _twelve_months(latest):
        return _Chain(float(latest["net_profit"]), f"{_fy_label(end)} as filed", latest, latest)
    scopes = _scopes(basis, group_reporter)
    year_start = _year_back(start)
    prior_year = _pick(index, year_start, start - timedelta(days=1), scopes)
    if prior_year is None or not _twelve_months(prior_year):
        return _Chain(None, f"no {_fy_label(start - timedelta(days=1))} form on the same basis held to build "
                            "twelve months", latest, None)
    earlier = _pick(index, year_start, _year_back(end), scopes)
    comparative = latest.get("comparative_net_profit")
    if comparative is not None and earlier is not None and _apart(float(comparative), float(earlier["net_profit"])):
        return _Chain(None, f"the form to {end} gives {float(comparative):,.0f} for the same period a year earlier, "
                            f"the form filed then {float(earlier['net_profit']):,.0f}: the forms disagree by a unit",
                      latest, prior_year)
    if comparative is not None:
        year_ago, how, used = float(comparative), "the form's own comparative", [latest, prior_year]
    elif earlier is not None:
        year_ago, how, used = float(earlier["net_profit"]), "same period a year earlier", [latest, prior_year, earlier]
    else:
        return _Chain(None, f"no figure held for the period a year before {end}", latest, prior_year)
    if len({_currency(r) for r in used}) > 1:
        return _Chain(None, "the forms are filed in different currencies", latest, prior_year)
    if _apart(float(prior_year["net_profit"]), year_ago):
        return _Chain(None, f"the {_fy_label(prior_year['period_end'])} figure and the year-earlier figure in the "
                            f"form to {end} are {UNIT_SLIP:.0f}+ times apart: the forms disagree by a unit",
                      latest, prior_year)
    ttm = float(prior_year["net_profit"]) + float(latest["net_profit"]) - year_ago
    return _Chain(ttm, f"{_fy_label(prior_year['period_end'])} + YTD to {end} − {how}", latest, prior_year)


_ORDER = {"consolidated": 0, None: 1, "standalone": 2}
_SCOPE_NAME = {"group": "group", "own": "company", "unstated": "unstated"}


def filed_earnings(root: Path, *, as_of: date | None = None) -> dict[str, FiledEarnings]:
    """Every company with results forms: its filed TTM and FY net profit in EGP, as known on ``as_of``."""
    on = as_of or date.today()
    by_isin: dict[str, list[dict[str, Any]]] = {}
    for r in _forms(root, as_of):
        by_isin.setdefault(str(r["isin"]), []).append(r)
    out: dict[str, FiledEarnings] = {}
    for isin, rows in by_isin.items():
        month, day = _fiscal_start(rows)
        ytd = [r for r in rows if (r["period_start"].month, r["period_start"].day) == (month, day)]
        if not ytd:
            continue
        index: Index = {}
        for r in ytd:                                   # oldest announcement first: the latest one wins
            index[(_scope(r), r["period_start"], r["period_end"])] = r
        group_reporter = any(_scope(r) == "consolidated" and _twelve_months(r) for r in ytd)
        ends = sorted({r["period_end"] for r in ytd}, reverse=True)
        tried: list[tuple[_Chain, str]] = []
        for latest_end in (e for e in ends if (ends[0] - e).days <= LAG_DAYS):
            for latest in sorted((r for (_, _, en), r in index.items() if en == latest_end),
                                 key=lambda r: _ORDER[_scope(r)]):
                basis = _basis(latest, index)
                if basis == "own" and group_reporter and not _twelve_months(latest):
                    tried.append((_Chain(None, f"only the company's own form is held for the period to {latest_end}; "
                                               "it files group accounts, and its own do not stand for the group",
                                         latest, None), basis))
                    continue
                tried.append((_build(latest, index, basis, group_reporter), basis))
                if tried[-1][0].ttm is not None:
                    break
            if tried and tried[-1][0].ttm is not None:
                break
        chain, basis = next(((c, b) for c, b in tried if c.ttm is not None), tried[0])
        scope = _SCOPE_NAME[basis]
        currency = str(chain.latest.get("currency") or "")
        fx = _fx(root, currency, on)
        fy = chain.fy
        if fx is None:
            out[isin] = FiledEarnings(isin, None, None, fy["period_end"] if fy else None,
                                      chain.latest["period_end"], f"no EGP rate for forms filed in {currency}",
                                      currency, None, scope)
            continue
        out[isin] = FiledEarnings(
            isin, chain.ttm * fx if chain.ttm is not None else None,
            float(fy["net_profit"]) * fx if fy else None, fy["period_end"] if fy else None,
            chain.latest["period_end"], chain.basis, currency or "Egyptian Pound", None if fx == 1.0 else fx, scope)
    return out


def pe_check(market_cap: float | None, egx_pe: float | None, e: FiledEarnings | None, *,
             as_of: date | None = None) -> tuple[float | None, str | None]:
    """(P/E on filed TTM earnings, a warning when EGX's P/E disagrees with it or TTM is a loss)."""
    if e is None or market_cap is None or not market_cap:
        return None, None
    if e.ttm_egp is None or e.ytd_end is None:
        return None, None
    if ((as_of or date.today()) - e.ytd_end).days > STALE_DAYS:
        return None, f"latest readable results form ends {e.ytd_end}: too old to judge the last twelve months"
    if e.ttm_egp <= 0:
        return None, f"filed twelve-month profit is a loss ({e.basis}); EGX's P/E {egx_pe} rests on an older year"
    ttm_pe = market_cap / e.ttm_egp
    if egx_pe and abs(egx_pe / ttm_pe - 1) > PE_DISAGREEMENT:
        return ttm_pe, (f"EGX P/E {egx_pe:.1f} vs {ttm_pe:.1f} on filed twelve-month earnings ({e.basis}): "
                        "EGX's figure rests on a different year")
    return ttm_pe, None
