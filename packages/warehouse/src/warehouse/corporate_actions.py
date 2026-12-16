"""Corporate actions, corroborated against EGX's own raw prices.

ADR 0045 decided that an action is two separately-sourced facts — a date and
a factor — and that neither is inferred from prices. Until EGX's own filing
documents are reachable, both come from Yahoo's split feed
(`data-sources/yahoo.md`: in use for corporate actions, terms not satisfied,
never committed or displayed). This module **checks** each one against the
primary series rather than trusting it:

* **Identity.** Yahoo's ``TICKER.CA`` must be the security behind the ISIN.
  The check is on prices, not names: after the latest action, Yahoo's close
  and EGX's raw close must agree on recent sessions. Alpha Vantage once
  resolved COMI to a Canadian REIT; a ticker is not an identity.
* **Each split/bonus.** On the ex-session, EGX's raw price must step down by
  roughly the factor: ``prev_close / ex_close`` near ``factor``. The genuine
  move that day contaminates it (ADR 0045 measured up to 2.9%), so the
  tolerance is wide. An action that fails is **stored and not applied**:
  wrong history is worse than visibly unadjusted history.

**Actions Yahoo does not carry** — rights issues, capital reductions, reverse
splits — are handled in two general ways (2026-10-18), never by inferring a
factor from the price:

* **Documented actions.** A private, sourced ledger
  (``reference/documented_corporate_actions.csv`` under the warehouse root,
  gitignored: it is drawn from EGX disclosures). A rights issue with a known
  ratio and subscription price is applied with the standard theoretical
  ex-rights factor (``rights_factor``); one without them is *date only*.
* **Discontinuity screen.** Any session whose raw close moves by more than
  ``DISCONTINUITY_THRESHOLD`` (log) from the previous session, with no
  applied action in between, is a *suspected unrecorded action or data
  break*. Its size is never used as a factor.

Both date-only actions and unexplained discontinuities go to
``gold/corporate_action_quarantine``: return-based studies exclude any
window that contains one, on event and placebo dates alike.

Dividends are recorded **by date only**. Yahoo restates historical dividend
amounts for later splits — and its own split adjustment has defects
(ADR 0032, ADR 0045) — so an amount applied to EGX's raw price could be
wrong by the cumulative split factor. The ex-dividend date is still worth
having: a leakage test must not mistake a dividend drop for a pre-announcement
fall.
"""

from __future__ import annotations

import time
import uuid
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any, Callable

from warehouse.layout import Warehouse

__all__ = [
    "DISCONTINUITY_THRESHOLD",
    "DOCUMENTED_KINDS",
    "EODHD_SOURCE",
    "ActionCheck",
    "Discontinuity",
    "DocumentedAction",
    "documented_actions_path",
    "load_documented_actions",
    "rights_factor",
    "screen_discontinuities",
    "IDENTITY_TOLERANCE",
    "SPLIT_TOLERANCE",
    "build_adjusted_prices",
    "eodhd_actions_path",
    "check_identity",
    "check_split",
    "collect_corporate_actions",
    "collect_eodhd_actions",
]

SOURCE_NAME = "Yahoo Finance splits/dividends via yfinance (corroborated, ADR 0045)"

#: |prev/ex - factor| / factor. ADR 0045's four COMI events diverged by 0.2%,
#: 0.5%, 1.6% and 2.9% because the day's genuine move contaminates the step.
SPLIT_TOLERANCE = 0.06

#: A documented action and a calendar event this close together are one action.
SAME_ACTION_DAYS = 5

#: Median |Yahoo/EGX - 1| over recent sessions for the ticker to count as the
#: same security.
IDENTITY_TOLERANCE = 0.01

#: Sessions compared for identity. Recent ones, after any action, where
#: Yahoo's split-adjusted close should equal EGX's raw close.
IDENTITY_SESSIONS = 20


#: |log(close_t / close_t-1)| above which an unexplained move is quarantined.
#: Calibrated 2026-10-18 on 143,668 raw daily returns of 43 securities: the
#: 99.9th percentile of |r| was 0.23; 134 returns exceeded 0.25, of which 55
#: fell on a recorded split or bonus.
DISCONTINUITY_THRESHOLD = 0.25

#: Kinds a documented action may have, and how each is applied.
DOCUMENTED_KINDS = ("rights_issue", "split_or_bonus", "reverse_split", "capital_reduction", "other")


@dataclass(frozen=True)
class DocumentedAction:
    """One action from an issuer's own disclosure. ``factor`` follows this
    module's convention: raw prices *before* ``ex_date`` are divided by it."""

    isin: str
    kind: str
    ex_date: date
    source_ref: str
    factor: float | None = None
    new_per_old: float | None = None        # rights issues: new shares per old share
    subscription_price: float | None = None  # rights issues, in the trading currency


@dataclass(frozen=True)
class Discontinuity:
    isin: str
    session: date
    previous_session: date
    log_return: float


def rights_factor(cum_close: float, subscription_price: float, new_per_old: float) -> float:
    """Cum-rights close ÷ theoretical ex-rights price (TERP).

    ``TERP = (P + r·S) / (1 + r)`` for ``r`` new shares per old at price ``S``.
    A factor > 1 scales pre-ex prices down onto the post-ex basis, exactly as
    a bonus issue does. Raises if the inputs cannot describe a rights issue.
    """
    if cum_close <= 0 or subscription_price < 0 or new_per_old <= 0:
        raise ValueError("cum close and ratio must be positive, price non-negative")
    terp = (cum_close + new_per_old * subscription_price) / (1 + new_per_old)
    return cum_close / terp


def documented_actions_path(warehouse: Warehouse) -> Path:
    return warehouse.root / "reference" / "documented_corporate_actions.csv"


def load_documented_actions(path: Path) -> list[DocumentedAction]:
    """Read the documented ledger. Missing file → no actions (stated, not
    assumed away: callers record that the ledger was absent)."""
    import csv

    if not path.exists():
        return []
    out: list[DocumentedAction] = []
    with path.open(newline="", encoding="utf-8") as handle:
        for line, row in enumerate(csv.DictReader(handle), start=2):
            kind = (row.get("kind") or "").strip()
            if kind not in DOCUMENTED_KINDS:
                raise ValueError(f"{path}:{line}: unknown kind {kind!r}")
            if not (row.get("source_ref") or "").strip():
                raise ValueError(f"{path}:{line}: every documented action needs a source_ref")

            def number(key: str) -> float | None:
                text = (row.get(key) or "").strip()
                return float(text) if text else None
            out.append(DocumentedAction(
                isin=row["isin"].strip().upper(), kind=kind,
                ex_date=date.fromisoformat(row["ex_date"].strip()),
                source_ref=row["source_ref"].strip(), factor=number("factor"),
                new_per_old=number("new_per_old"),
                subscription_price=number("subscription_price")))
    return out


def screen_discontinuities(isin: str, raw: dict[date, float], explained: list[date],
                           threshold: float = DISCONTINUITY_THRESHOLD) -> list[Discontinuity]:
    """Sessions whose move exceeds ``threshold`` with no action in
    (previous session, session]. ``explained`` holds ex-dates of actions that
    are applied or documented."""
    import math

    days = sorted(d for d in raw if raw[d] and raw[d] > 0)
    out: list[Discontinuity] = []
    for prev, day in zip(days, days[1:]):
        r = math.log(raw[day] / raw[prev])
        if abs(r) > threshold and not any(prev < e <= day for e in explained):
            out.append(Discontinuity(isin, day, prev, r))
    return out


@dataclass(frozen=True)
class ActionCheck:
    status: str              # consistent | inconsistent | not_traded | outside_history
    implied_factor: float | None = None
    checked_session: date | None = None


def check_split(raw: dict[date, float], ex_date: date, factor: float) -> ActionCheck:
    """Does EGX's raw series step down by ``factor`` on the ex-session?"""
    days = sorted(raw)
    if not days or ex_date < days[0]:
        return ActionCheck("outside_history")
    later = [d for d in days if d >= ex_date]
    earlier = [d for d in days if d < ex_date]
    if not later or not earlier:
        return ActionCheck("outside_history")
    ex_session = later[0]
    if (ex_session - ex_date).days > 10:
        return ActionCheck("not_traded", checked_session=ex_session)
    implied = raw[earlier[-1]] / raw[ex_session]
    ok = abs(implied - factor) / factor <= SPLIT_TOLERANCE
    return ActionCheck("consistent" if ok else "inconsistent", implied, ex_session)


def check_identity(raw: dict[date, float], yahoo_close: dict[date, float]) -> tuple[bool, float | None, int]:
    """``(same_security, median_divergence, sessions_compared)``."""
    common = sorted(set(raw) & set(yahoo_close))[-IDENTITY_SESSIONS:]
    if len(common) < 5:
        return False, None, len(common)
    divergences = sorted(abs(yahoo_close[d] / raw[d] - 1) for d in common if raw[d])
    median = divergences[len(divergences) // 2]
    return median <= IDENTITY_TOLERANCE, median, len(common)


YahooLoader = Callable[[str], tuple[dict[date, float], list[tuple[date, float]], list[date]]]


def yahoo_loader(ticker: str) -> tuple[dict[date, float], list[tuple[date, float]], list[date]]:
    """``(close_by_date, splits, dividend_dates)`` for ``TICKER.CA``."""
    import warnings

    import yfinance as yf  # type: ignore[import-untyped]

    warnings.filterwarnings("ignore")
    handle = yf.Ticker(f"{ticker}.CA")
    history = handle.history(period="max", auto_adjust=False)
    close = {i.date(): float(row["Close"]) for i, row in history.iterrows()}
    splits = [(i.date(), float(v)) for i, v in handle.splits.items() if float(v) > 0]
    dividends = [i.date() for i in handle.dividends.index]
    return close, splits, dividends


def collect_corporate_actions(
    warehouse: Warehouse,
    securities: list[tuple[str, str]],
    *,
    load: YahooLoader = yahoo_loader,
    pause: float = 1.0,
    run_id: str | None = None,
    on_progress: Callable[[int, dict[str, Any]], None] | None = None,
) -> dict[str, Any]:
    """``securities`` is ``[(isin, ticker)]``; raw prices come from silver.

    Writes ``silver/corporate_actions/corporate_actions.parquet``: one row per
    action, with what the check found. Nothing is applied here.
    """
    import polars as pl

    from warehouse.manifest import DatasetManifest, now_iso

    run_id = run_id or uuid.uuid4().hex[:12]
    prices = pl.read_parquet(warehouse.silver_daily_prices())
    rows: list[dict[str, Any]] = []
    per_security: list[dict[str, Any]] = []

    for position, (isin, ticker) in enumerate(securities, start=1):
        raw = {r["trade_date"]: r["close"] for r in
               prices.filter(pl.col("isin") == isin).select(["trade_date", "close"]).iter_rows(named=True)}
        record: dict[str, Any] = {"isin": isin, "ticker": ticker, "raw_sessions": len(raw)}
        try:
            close, splits, dividends = load(ticker)
        except Exception as error:  # noqa: BLE001 - one dead ticker must not end the run
            record.update(status="unreachable", detail=f"{type(error).__name__}: {error}"[:200])
            per_security.append(record)
            if on_progress:
                on_progress(position, record)
            continue

        same, divergence, compared = check_identity(raw, close)
        record.update(identity_divergence=divergence, identity_sessions=compared)
        if not same:
            record.update(status="identity_unconfirmed",
                          detail=f"Yahoo {ticker}.CA does not match EGX's prices for {isin}")
        else:
            record.update(status="ok", splits=len(splits), dividends=len(dividends))
            for ex_date, factor in splits:
                check = check_split(raw, ex_date, factor)
                rows.append({
                    "isin": isin, "ticker": ticker, "kind": "split_or_bonus",
                    "ex_date": ex_date, "factor": factor,
                    "egx_implied_factor": check.implied_factor,
                    "check_status": check.status, "checked_session": check.checked_session,
                    "apply": check.status in ("consistent", "outside_history"),
                    "source": SOURCE_NAME, "ingestion_run_id": run_id,
                })
            for ex_date in dividends:
                rows.append({
                    "isin": isin, "ticker": ticker, "kind": "cash_dividend",
                    "ex_date": ex_date, "factor": None, "egx_implied_factor": None,
                    "check_status": "date_only", "checked_session": None, "apply": False,
                    "source": SOURCE_NAME, "ingestion_run_id": run_id,
                })
        per_security.append(record)
        if on_progress:
            on_progress(position, record)
        time.sleep(pause)

    schema = {
        "isin": pl.Utf8, "ticker": pl.Utf8, "kind": pl.Utf8, "ex_date": pl.Date,
        "factor": pl.Float64, "egx_implied_factor": pl.Float64, "check_status": pl.Utf8,
        "checked_session": pl.Date, "apply": pl.Boolean, "source": pl.Utf8,
        "ingestion_run_id": pl.Utf8,
    }
    frame = pl.DataFrame(rows, schema=schema).sort(["isin", "ex_date", "kind"])
    target = warehouse.silver / "corporate_actions" / "corporate_actions.parquet"
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_suffix(".parquet.tmp")
    frame.write_parquet(temporary)
    temporary.replace(target)

    split_rows = frame.filter(pl.col("kind") == "split_or_bonus")
    counts = {s: int((split_rows["check_status"] == s).sum()) for s in
              ("consistent", "inconsistent", "not_traded", "outside_history")}
    unconfirmed = [r["isin"] for r in per_security if r.get("status") == "identity_unconfirmed"]
    DatasetManifest(
        dataset="corporate_actions", source=SOURCE_NAME, layer="silver", path=str(target),
        rows=frame.height, validated=True, ingestion_run_id=run_id, collected_at=now_iso(),
        columns=tuple(frame.columns),
        notes=(
            "Dates and factors from Yahoo, each split checked against EGX's raw "
            f"price step (tolerance {SPLIT_TOLERANCE:.0%}): {counts}.",
            "apply=True only where the step is consistent, or the action predates "
            "EGX's series. An inconsistent action is kept and NOT applied.",
            "Dividends are dates only: Yahoo restates amounts for later splits, so "
            "amounts are not applied to EGX raw prices.",
            f"Identity unconfirmed (Yahoo ticker did not match EGX prices): {unconfirmed or 'none'}.",
            "Yahoo terms not satisfied (data-sources/yahoo.md): never commit or display.",
        ),
    ).write(warehouse.manifests)
    return {"actions": frame.height, "split_checks": counts, "securities": per_security,
            "path": str(target)}


EODHD_SOURCE = "EODHD /api/splits (owner's subscription; checked against EGX's raw step)"

SplitLoader = Callable[[str], list[tuple[date, float]]]


def eodhd_actions_path(warehouse: Warehouse) -> Path:
    return warehouse.silver / "corporate_actions" / "eodhd_actions.parquet"


def collect_eodhd_actions(
    warehouse: Warehouse,
    securities: list[tuple[str, str]],
    *,
    load: SplitLoader,
    run_id: str | None = None,
) -> dict[str, Any]:
    """A second action calendar for securities Yahoo does not cover.

    ``securities`` is ``[(isin, ticker)]``; ``load(ticker)`` is EODHD's split
    calendar. Each event is checked against EGX's raw step exactly as
    Yahoo's are, and applied only when consistent: EODHD's calendar carried
    an artifact in 23% of audited events (``docs/audits/2026-08-24-split-
    artifacts.md``). A security whose calendar is empty gets one
    ``none_listed`` row, so it counts as checked rather than unknown. A symbol EODHD does not hold
    (the loader's error has ``not_found``) gets one ``not_covered`` row: not asked again, never checked.
    Merged into the file: rows for the securities fetched are replaced.
    """
    import polars as pl

    run_id = run_id or uuid.uuid4().hex[:12]
    prices = pl.read_parquet(warehouse.silver_daily_prices())
    rows: list[dict[str, Any]] = []
    fetched: list[str] = []
    failed: dict[str, str] = {}
    not_covered: list[str] = []
    for isin, ticker in securities:
        try:
            splits = load(ticker)
        except Exception as error:  # noqa: BLE001 - one dead ticker must not end the run
            if getattr(error, "not_found", False):
                # EODHD holds no such symbol: recorded once so it is not asked again each night;
                # it stays unchecked (build_adjusted_prices ignores not_covered rows)
                not_covered.append(isin)
                rows.append({"isin": isin, "ticker": ticker, "kind": "not_covered", "ex_date": None,
                             "factor": None, "egx_implied_factor": None, "check_status": "not_covered",
                             "checked_session": None, "apply": False,
                             "source": EODHD_SOURCE, "ingestion_run_id": run_id})
            else:
                failed[isin] = f"{type(error).__name__}"
            continue
        fetched.append(isin)
        raw = {r["trade_date"]: r["close"] for r in
               prices.filter(pl.col("isin") == isin).select(["trade_date", "close"]).iter_rows(named=True)}
        for ex_date, factor in splits:
            check = check_split(raw, ex_date, factor)
            rows.append({"isin": isin, "ticker": ticker, "kind": "split_or_bonus", "ex_date": ex_date,
                         "factor": factor, "egx_implied_factor": check.implied_factor,
                         "check_status": check.status, "checked_session": check.checked_session,
                         "apply": check.status in ("consistent", "outside_history"),
                         "source": EODHD_SOURCE, "ingestion_run_id": run_id})
        if not splits:
            rows.append({"isin": isin, "ticker": ticker, "kind": "none_listed", "ex_date": None,
                         "factor": None, "egx_implied_factor": None, "check_status": "date_only",
                         "checked_session": None, "apply": False,
                         "source": EODHD_SOURCE, "ingestion_run_id": run_id})
    schema = {
        "isin": pl.Utf8, "ticker": pl.Utf8, "kind": pl.Utf8, "ex_date": pl.Date,
        "factor": pl.Float64, "egx_implied_factor": pl.Float64, "check_status": pl.Utf8,
        "checked_session": pl.Date, "apply": pl.Boolean, "source": pl.Utf8,
        "ingestion_run_id": pl.Utf8,
    }
    frame = pl.DataFrame(rows, schema=schema)
    target = eodhd_actions_path(warehouse)
    if target.exists():
        frame = pl.concat([pl.read_parquet(target).filter(~pl.col("isin").is_in(fetched + not_covered)), frame])
    frame = frame.sort(["isin", "ex_date"], nulls_last=True)
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_suffix(".parquet.tmp")
    frame.write_parquet(temporary)
    temporary.replace(target)
    events = frame.filter((pl.col("kind") == "split_or_bonus") & pl.col("isin").is_in(fetched))
    return {"fetched": fetched, "failed": failed, "not_covered": not_covered,
            "consistent": int((events["check_status"] == "consistent").sum()),
            "inconsistent": int((events["check_status"] == "inconsistent").sum())}


def build_adjusted_prices(warehouse: Warehouse) -> dict[str, Any]:
    """``gold/adjusted_prices``: raw ÷ the cumulative factor of later actions,
    and ``gold/corporate_action_quarantine``.

    Applied: Yahoo actions marked ``apply``, and documented actions whose
    factor is known (given, or a rights issue's TERP factor from the raw
    cum-rights close). A security whose identity was not confirmed has no
    Yahoo rows, so it comes out flagged ``actions_checked = False``, never
    silently treated as action-free.

    Quarantined: documented actions without a factor, and every discontinuity
    the screen finds that no applied or documented action explains.
    """
    import polars as pl

    from warehouse.manifest import DatasetManifest, now_iso

    prices = pl.read_parquet(warehouse.silver_daily_prices())
    actions_path = warehouse.silver / "corporate_actions" / "corporate_actions.parquet"
    actions = pl.read_parquet(actions_path)
    # EODHD's calendar counts only where Yahoo has none: Yahoo stays first.
    if eodhd_actions_path(warehouse).exists():
        second = pl.read_parquet(eodhd_actions_path(warehouse)).filter(pl.col("kind") != "not_covered")
        actions = pl.concat([actions, second.filter(~pl.col("isin").is_in(actions["isin"].unique()))])
    checked = set(actions["isin"].unique().to_list())
    applied = actions.filter((pl.col("kind") == "split_or_bonus") & pl.col("apply"))

    by_isin: dict[str, list[tuple[date, float]]] = {}
    for r in applied.iter_rows(named=True):
        by_isin.setdefault(r["isin"], []).append((r["ex_date"], r["factor"]))

    raw_by_isin: dict[str, dict[date, float]] = {}
    for r in prices.select(["isin", "trade_date", "close"]).iter_rows(named=True):
        raw_by_isin.setdefault(r["isin"], {})[r["trade_date"]] = r["close"]

    ledger_path = documented_actions_path(warehouse)
    documented = load_documented_actions(ledger_path)
    # A documented action replaces a calendar's event for the same action: EODHD
    # files rights issues as splits (KRDI 2026-04-08, 1.68), and applying both
    # would adjust the history twice.
    for action in documented:
        by_isin[action.isin] = [(d, f) for d, f in by_isin.get(action.isin, [])
                                if abs((d - action.ex_date).days) > SAME_ACTION_DAYS]
    quarantine: list[dict[str, Any]] = []
    applied_documented = 0
    for action in documented:
        raw = raw_by_isin.get(action.isin, {})
        before = [d for d in sorted(raw) if d < action.ex_date]
        after = [d for d in sorted(raw) if d >= action.ex_date]
        if not after:
            # Announced, not yet traded ex: today's prices are still cum, so
            # adjusting them now would split one regime in two. It applies on
            # the first rebuild after the ex-session is in the data.
            continue
        factor = action.factor
        if (factor is None and action.kind == "rights_issue" and before
                and action.new_per_old and action.subscription_price is not None):
            factor = rights_factor(raw[before[-1]], action.subscription_price, action.new_per_old)
        if factor is not None:
            by_isin.setdefault(action.isin, []).append((action.ex_date, factor))
            applied_documented += 1
        elif after:
            quarantine.append({
                "isin": action.isin, "session": after[0], "kind": f"documented_{action.kind}",
                "reason": "documented action without a factor (date only)",
                "source_ref": action.source_ref, "log_return": None})

    documented_dates: dict[str, list[date]] = {}
    for action in documented:
        documented_dates.setdefault(action.isin, []).append(action.ex_date)
    for isin, raw in raw_by_isin.items():
        explained = [d for d, _ in by_isin.get(isin, [])] + documented_dates.get(isin, [])
        for gap in screen_discontinuities(isin, raw, explained):
            quarantine.append({
                "isin": isin, "session": gap.session, "kind": "unexplained_discontinuity",
                "reason": (f"|log return| {abs(gap.log_return):.3f} > {DISCONTINUITY_THRESHOLD} "
                           f"since {gap.previous_session}, no action recorded"),
                "source_ref": "screen", "log_return": gap.log_return})

    factors: list[float] = []
    for r in prices.select(["isin", "trade_date"]).iter_rows(named=True):
        f = 1.0
        for ex_date, factor in by_isin.get(r["isin"], []):
            if ex_date > r["trade_date"]:
                f *= factor
        factors.append(f)

    adjusted = prices.with_columns(
        pl.Series("adjustment_factor", factors),
    ).with_columns(
        (pl.col("close") / pl.col("adjustment_factor")).alias("close"),
        (pl.col("volume") * pl.col("adjustment_factor")).alias("volume"),
        pl.lit("adjusted").alias("price_basis"),
        pl.col("isin").is_in(list(checked)).alias("actions_checked"),
    )
    target = warehouse.gold / "adjusted_prices" / "adjusted_prices.parquet"
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_suffix(".parquet.tmp")
    adjusted.write_parquet(temporary)
    temporary.replace(target)

    q_schema = {"isin": pl.Utf8, "session": pl.Date, "kind": pl.Utf8, "reason": pl.Utf8,
                "source_ref": pl.Utf8, "log_return": pl.Float64}
    q_frame = pl.DataFrame(quarantine, schema=q_schema).sort(["isin", "session"])
    q_target = warehouse.gold / "corporate_action_quarantine" / "quarantine.parquet"
    q_target.parent.mkdir(parents=True, exist_ok=True)
    q_frame.write_parquet(q_target.with_suffix(".parquet.tmp"))
    q_target.with_suffix(".parquet.tmp").replace(q_target)
    DatasetManifest(
        dataset="corporate_action_quarantine", source="derived: screen + documented ledger",
        layer="gold", path=str(q_target), rows=q_frame.height, validated=True,
        ingestion_run_id="derived", collected_at=now_iso(), columns=tuple(q_frame.columns),
        notes=(
            f"Documented ledger: {ledger_path if ledger_path.exists() else 'ABSENT'} "
            f"({len(documented)} actions, {applied_documented} applied with a factor).",
            f"Screen: unexplained |log return| > {DISCONTINUITY_THRESHOLD} quarantined; "
            "never converted into a factor.",
            "Studies must exclude any window containing a quarantined session, on event "
            "and placebo dates alike.",
        ),
    ).write(warehouse.manifests)

    DatasetManifest(
        dataset="adjusted_prices", source="derived: silver_daily_prices + corporate_actions",
        layer="gold", path=str(target), rows=adjusted.height, validated=True,
        ingestion_run_id="derived", collected_at=now_iso(), columns=tuple(adjusted.columns),
        notes=(
            "close = raw close / product of later factors: Yahoo split-or-bonus marked "
            "apply, and documented actions with a known factor (rights issues via TERP). "
            "Volume scaled by the same factor.",
            "Splits and bonus issues only; dividends are NOT reinvested (amounts "
            "unreliable, see corporate_actions).",
            "actions_checked=False means no action set exists for that security: "
            "its series is raw, not known to be action-free.",
        ),
    ).write(warehouse.manifests)
    return {"rows": adjusted.height, "securities_with_actions_checked": len(checked),
            "documented_actions": len(documented), "documented_applied": applied_documented,
            "quarantined": q_frame.height, "path": str(target), "quarantine_path": str(q_target)}
