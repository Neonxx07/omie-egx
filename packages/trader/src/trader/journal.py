"""The prediction journal: OMIE writes down what it expects *before* the outcome
exists, scores it when the outcome arrives, and lets the live record overrule
the backtest (ADR 0049). Every Eye run does all three; there is no switch to
turn it off.

The rules, each enforced here and tested:

1. **Written before the outcome.** A prediction carries the data date it was
   computed from and the time it was written; it is computed from the latest
   session OMIE holds, and only a session *after* that date can score it.
2. **Append-only and tamper-evident.** One JSON line per event; each line
   holds the SHA-256 of the line before it. :meth:`Journal.verify` recomputes
   the chain on every run and the brief reports a break before anything else.
3. **Scored once, never deleted.** An outcome is a later line naming the
   prediction; a prediction already scored is never scored again.
4. **Independent trials.** While a family (e.g. ``signal:breakout_20d``) has an
   open prediction on a subject, a repeat firing is not a new trial — the same
   rule the backtest uses (``trader.engine``).
5. **Everything is recorded,** actionable or not, so the record keeps its
   losers and can show whether "actionable" really beats "no edge".
6. **Void, not guessed:** a window with a quarantined session (corporate
   action) or a gap of more than ``MAX_GAP_DAYS`` between held sessions is
   recorded as void, with the reason.
7. **The live record governs** (:func:`govern`): a family whose live hit rate
   is significantly above its base rate (≥ ``MIN_OCCURRENCES`` scored,
   Benjamini–Hochberg q ≤ ``FDR`` across families) makes its signals
   actionable; one whose live record is significantly below what the backtest
   claimed demotes them, whatever the backtest says.

No ESTHMR data may be an input (ADR 0048 §5); a prediction naming it is refused.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable, Iterable, Sequence
from dataclasses import asdict, dataclass, replace
from datetime import date, datetime, timezone
from pathlib import Path

import numpy as np

from trader.data import Series
from trader.forecast import BAND, FALL, Calibration, forecast
from trader.regime import WINDOWS, _average
from trader.scan import ScanResult
from trader.signals import (
    FDR, FORBIDDEN_INPUTS, MIN_OCCURRENCES, Array, benjamini_hochberg, binomial_upper_tail, wilson_interval,
)

__all__ = ["FORECAST_FAMILIES", "JOURNAL_FILE", "FamilyRecord", "Journal", "Outcome", "Prediction",
           "forecast_predictions", "govern", "regime_predictions", "series_lookup", "signal_predictions"]

JOURNAL_FILE = Path("journal") / "journal.jsonl"
MAX_GAP_DAYS = 10
REGIME_HORIZON = 20
GENESIS = "0" * 64
#: Families that claim a range or a probability, not a direction (trader.forecast).
FORECAST_FAMILIES = ("range", "tail")


@dataclass(frozen=True)
class Prediction:
    family: str                  # "signal:<setup>" | "regime:<N>d"
    subject: str                 # ticker, or "EGX30"
    isin: str
    data_date: date              # the session it was computed from
    horizon: int                 # sessions ahead it is judged
    direction: int               # +1: the subject beats the hurdle; −1: it falls short of it
    entry: float                 # the data date's close
    hurdle_annual: float         # 0 for a stock signal; the cash rate for the trend rule
    p: float                     # the probability OMIE claims for a hit
    base: float                  # the same outcome on any day (the null)
    status: str                  # what OMIE called it when written
    claim: str
    inputs: tuple[str, ...]
    lower: float | None = None   # a range claim: the exit lands in [lower, upper] (trader.forecast)
    upper: float | None = None

    @property
    def id(self) -> str:
        return hashlib.sha256(f"{self.family}|{self.subject}|{self.data_date}".encode()).hexdigest()[:16]

    def __post_init__(self) -> None:
        bad = [i for i in self.inputs if any(f in i.lower() for f in FORBIDDEN_INPUTS)]
        if bad:
            raise ValueError(f"forbidden prediction input(s) {bad}: ESTHMR data may not drive predictions")


@dataclass(frozen=True)
class Outcome:
    id: str
    family: str
    subject: str
    outcome_date: date | None
    exit: float | None
    result: float | None         # the move beyond the hurdle, signed in the prediction's direction
    hit: bool | None
    void: str = ""               # why it could not be scored honestly


@dataclass(frozen=True)
class FamilyRecord:
    family: str
    scored: int
    wins: int
    void: int
    open: int
    claimed: float               # mean probability OMIE claimed
    base: float                  # mean base rate
    brier: float | None          # of the claimed probabilities
    brier_base: float | None     # of the base rates: the bar to beat
    q_value: float = 1.0
    verdict: str = "learning"    # learning | live edge | no live edge | contradicted

    @property
    def hit_rate(self) -> float | None:
        return self.wins / self.scored if self.scored else None

    @property
    def skill(self) -> float | None:
        """1 − Brier/Brier(base): above 0, the claims beat simply quoting the base rate."""
        if self.brier is None or not self.brier_base:
            return None
        return 1 - self.brier / self.brier_base


def _encode(value: object) -> object:
    return value.isoformat() if isinstance(value, date) else value


class Journal:
    def __init__(self, path: Path, *, clock: Callable[[], datetime] = lambda: datetime.now(timezone.utc)) -> None:
        self.path, self.clock = path, clock

    def lines(self) -> list[dict[str, object]]:
        if not self.path.exists():
            return []
        return [json.loads(x) for x in self.path.read_text(encoding="utf-8").splitlines() if x.strip()]

    def verify(self) -> list[str]:
        """Every break in the chain, as text; empty means the journal is intact."""
        problems, prev = [], GENESIS
        for n, line in enumerate(self.lines(), 1):
            body = {k: v for k, v in line.items() if k != "hash"}
            if line.get("prev") != prev:
                problems.append(f"line {n}: does not follow line {n - 1} (a line was removed, added or reordered)")
            if _digest(body) != line.get("hash"):
                problems.append(f"line {n}: contents changed after it was written")
            prev = str(line.get("hash"))
        return problems

    def _append(self, events: list[dict[str, object]]) -> None:
        if not events:
            return
        existing = self.lines()
        prev = str(existing[-1]["hash"]) if existing else GENESIS
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open("a", encoding="utf-8") as f:
            for e in events:
                body = {**e, "prev": prev, "seq": len(existing) + 1}
                body["hash"] = prev = _digest(body)
                existing.append(body)
                f.write(json.dumps(body, ensure_ascii=False, sort_keys=True) + "\n")
        self.path.chmod(0o600)

    def predictions(self) -> dict[str, dict[str, object]]:
        return {str(x["id"]): x for x in self.lines() if x["event"] == "prediction"}

    def outcomes(self) -> dict[str, dict[str, object]]:
        return {str(x["id"]): x for x in self.lines() if x["event"] == "outcome"}

    def record(self, predictions: Iterable[Prediction]) -> list[Prediction]:
        """Append the new trials; returns those written (repeats and open overlaps are skipped)."""
        now = self.clock()
        known, done = self.predictions(), self.outcomes()
        open_on = {(str(x["family"]), str(x["subject"])) for i, x in known.items() if i not in done}
        written: list[Prediction] = []
        for p in predictions:
            if p.data_date > now.date():
                raise ValueError(f"{p.family} {p.subject}: data date {p.data_date} is after the time of writing")
            if p.id in known or (p.family, p.subject) in open_on:
                continue
            open_on.add((p.family, p.subject))
            written.append(p)
        self._append([{"event": "prediction", "id": p.id, "written_at": now.isoformat(timespec="seconds"),
                       **{k: _encode(v) for k, v in asdict(p).items()}} for p in written])
        return written

    def score(self, series: Callable[[str, str], tuple[list[date], Array, set[int]] | None],
              risk_free: Callable[[date], float]) -> list[Outcome]:
        """Score every open prediction whose horizon has passed in the data now held.

        ``series(isin, subject)`` returns (dates, closes, quarantined indexes) or None.
        """
        done = self.outcomes()
        out: list[Outcome] = []
        for pid, p in self.predictions().items():
            if pid in done:
                continue
            got = series(str(p["isin"]), str(p["subject"]))
            if got is None:
                continue
            dates, close, quarantined = got
            o = _score_one(p, dates, close, quarantined, risk_free)
            if o is not None:
                out.append(o)
        now = self.clock().isoformat(timespec="seconds")
        self._append([{"event": "outcome", "scored_at": now, **{k: _encode(v) for k, v in asdict(o).items()}}
                      for o in out])
        return out

    def families(self) -> dict[str, FamilyRecord]:
        preds, done = self.predictions(), self.outcomes()
        groups: dict[str, list[tuple[dict[str, object], dict[str, object] | None]]] = {}
        for pid, p in preds.items():
            groups.setdefault(str(p["family"]), []).append((p, done.get(pid)))
        records: dict[str, FamilyRecord] = {}
        for fam, rows in groups.items():
            scored = [(p, o) for p, o in rows if o is not None and o.get("hit") is not None]
            wins = sum(bool(o["hit"]) for _, o in scored)
            claimed = [float(p["p"]) for p, _ in scored]  # type: ignore[arg-type]
            base = [float(p["base"]) for p, _ in scored]  # type: ignore[arg-type]
            hits = [1.0 if o["hit"] else 0.0 for _, o in scored]
            records[fam] = FamilyRecord(
                fam, len(scored), wins, sum(1 for _, o in rows if o is not None and o.get("hit") is None),
                sum(1 for _, o in rows if o is None),
                float(np.mean(claimed)) if claimed else 0.0, float(np.mean(base)) if base else 0.0,
                float(np.mean([(c - h) ** 2 for c, h in zip(claimed, hits)])) if hits else None,
                float(np.mean([(b - h) ** 2 for b, h in zip(base, hits)])) if hits else None)
        return _verdicts(records)


def _digest(body: dict[str, object]) -> str:
    return hashlib.sha256(json.dumps(body, ensure_ascii=False, sort_keys=True).encode()).hexdigest()


def _score_one(p: dict[str, object], dates: list[date], close: Array, quarantined: set[int],
               risk_free: Callable[[date], float]) -> Outcome | None:
    pid, fam, subject = str(p["id"]), str(p["family"]), str(p["subject"])
    day, horizon = date.fromisoformat(str(p["data_date"])), int(p["horizon"])  # type: ignore[call-overload]
    if day not in dates:
        return Outcome(pid, fam, subject, None, None, None, None, "the data date is no longer in the series")
    k = dates.index(day)
    if k + horizon >= len(close):
        return None                                              # still open
    window = dates[k:k + horizon + 1]
    if any(k <= q <= k + horizon for q in quarantined):
        return Outcome(pid, fam, subject, window[-1], None, None, None, "a corporate action inside the window")
    gap = max((b - a).days for a, b in zip(window, window[1:]))
    if gap > MAX_GAP_DAYS:
        return Outcome(pid, fam, subject, window[-1], None, None, None, f"a {gap}-day gap in the data held")
    exit_ = float(close[k + horizon])
    if p.get("lower") is not None and p.get("upper") is not None:
        inside = float(p["lower"]) <= exit_ <= float(p["upper"])  # type: ignore[arg-type]
        return Outcome(pid, fam, subject, window[-1], exit_, exit_ / float(p["entry"]) - 1, inside)  # type: ignore[arg-type]
    hurdle = (1 + float(p["hurdle_annual"])) ** ((window[-1] - day).days / 365) - 1  # type: ignore[arg-type]
    result = int(p["direction"]) * (exit_ / float(p["entry"]) - 1 - hurdle)  # type: ignore[call-overload, arg-type]
    return Outcome(pid, fam, subject, window[-1], exit_, result, result > 0)


def _forecast_verdict(fam: str, r: FamilyRecord) -> str:
    """A range or tail forecast is judged on calibration and skill, not on beating a base rate."""
    if fam.startswith("range"):
        low, high = wilson_interval(r.wins, r.scored)
        return "too wide" if low > r.claimed else "too narrow" if high < r.claimed else "calibrated"
    return "skill" if r.skill is not None and r.skill > 0 else "no skill"


def _verdicts(records: dict[str, FamilyRecord]) -> dict[str, FamilyRecord]:
    forecasts = {f: r for f, r in records.items() if f.startswith(FORECAST_FAMILIES)}
    records = {f: r for f, r in records.items() if f not in forecasts}
    ready = [f for f, r in records.items() if r.scored >= MIN_OCCURRENCES]
    qs = dict(zip(ready, benjamini_hochberg([binomial_upper_tail(records[f].wins, records[f].scored,
                                                                  records[f].base) for f in ready])))
    out = {}
    for fam, r in records.items():
        if fam not in qs:
            out[fam] = r
            continue
        rate = r.wins / r.scored
        if rate > r.base and qs[fam] <= FDR:
            verdict = "live edge"
        elif wilson_interval(r.wins, r.scored)[1] < r.claimed:
            verdict = "contradicted"
        else:
            verdict = "no live edge"
        out[fam] = replace(r, q_value=qs[fam], verdict=verdict)
    for fam, r in forecasts.items():
        out[fam] = replace(r, verdict=_forecast_verdict(fam, r)) if r.scored >= MIN_OCCURRENCES else r
    return out


def govern(signals: Sequence[ScanResult], families: dict[str, FamilyRecord]) -> list[ScanResult]:
    """Attach each signal's live record to its evidence; :attr:`Signal.status` then obeys it."""
    out = []
    for r in signals:
        live = families.get(f"signal:{r.signal.setup}")
        if live is None:
            out.append(r)
            continue
        e = replace(r.signal.evidence, live_scored=live.scored, live_wins=live.wins, live_verdict=live.verdict)
        out.append(replace(r, signal=replace(r.signal, evidence=e)))
    return out


def signal_predictions(signals: Sequence[ScanResult]) -> list[Prediction]:
    out = []
    for r in signals:
        s, e = r.signal, r.signal.evidence
        base = e.base_rate if e.base_rate is not None else 0.5
        claimed = e.hit_rate if e.hit_rate is not None and e.occurrences >= MIN_OCCURRENCES else base
        out.append(Prediction(
            f"signal:{s.setup}", s.ticker, s.isin, s.as_of, e.horizon, s.direction.sign,
            float(s.plan.entry) if s.plan else float("nan"), 0.0, float(claimed), float(base), s.status.value,
            f"{s.direction.value} {s.ticker}: the close {e.horizon} sessions after {s.as_of} "
            f"{'above' if s.direction.sign > 0 else 'below'} today's", s.inputs))
    return [p for p in out if np.isfinite(p.entry)]


def regime_predictions(dates: list[date], close: Array, risk_free: Callable[[date], float],
                       horizon: int = REGIME_HORIZON) -> list[Prediction]:
    """One prediction per trend-rule window: the side the rule holds beats the other over ``horizon``."""
    k, out = len(close) - 1, []
    edge = np.full(len(close), np.nan)                       # the index's move beyond cash, per day
    for j in range(len(close) - horizon):
        days = (dates[j + horizon] - dates[j]).days
        edge[j] = close[j + horizon] / close[j] - 1 - ((1 + risk_free(dates[j])) ** (days / 365) - 1)
    for w in WINDOWS:
        avg = _average(close, w)
        if not np.isfinite(avg[k]):
            continue
        inside = bool(close[k] > avg[k])
        sign = 1 if inside else -1
        past = [j for j in range(len(close) - horizon) if np.isfinite(avg[j]) and np.isfinite(edge[j])]
        same = [j for j in past if (close[j] > avg[j]) == inside]
        if not same:
            continue
        p = float(np.mean([sign * edge[j] > 0 for j in same]))
        base = float(np.mean([sign * edge[j] > 0 for j in past]))
        side = "EGX 30 beats cash" if inside else "cash beats EGX 30"
        out.append(Prediction(f"regime:{w}d", "EGX30", "CASE30", dates[k], horizon, sign, float(close[k]),
                              risk_free(dates[k]), p, base, "in the market" if inside else "cash",
                              f"{w}-day rule: over the {horizon} sessions after {dates[k]}, {side}",
                              ("EGX BFF CASE30 history", "EGX daily index captures", "IMF/CBE T-bill yield")))
    return out


def series_lookup(market: Sequence[Series], index: tuple[list[date], Array]
                  ) -> Callable[[str, str], tuple[list[date], Array, set[int]] | None]:
    by_isin = {s.isin: s for s in market}

    def get(isin: str, subject: str) -> tuple[list[date], Array, set[int]] | None:
        if isin == "CASE30":
            return index[0], index[1], set()
        s = by_isin.get(isin)
        return None if s is None else (s.dates, s.close, s.quarantined)
    return get



def forecast_predictions(market: Sequence[Series], calibrations: dict[int, Calibration]) -> list[Prediction]:
    """Each security's range forecasts and its 20-session tail probability (trader.forecast).

    ``range80:h<N>``: the close N sessions on lies inside the band, claimed at
    80%. ``tail10:h20``: the close 20 sessions on is at least 10% lower, at the
    probability the calibration gives this stock's volatility; its base is the
    same event's frequency across all stocks, the bar the claim must beat.
    """
    out = []
    for s in market:
        for h, cal in sorted(calibrations.items()):
            f = forecast(s.dates, s.close, s.quarantined, cal)
            if f is None:
                continue
            inputs = (*s.inputs, f"OMIE range calibration {cal.period[0]}..{cal.period[1]} (frozen)")
            out.append(Prediction(
                f"range80:h{h}", s.ticker, s.isin, f.data_date, h, 1, f.close, 0.0, BAND, BAND, "forecast",
                f"{s.ticker}: the close {h} sessions after {f.data_date} between {f.lower:.2f} and {f.upper:.2f}",
                inputs, lower=f.lower, upper=f.upper))
            if h == 20:
                out.append(Prediction(
                    "tail10:h20", s.ticker, s.isin, f.data_date, h, -1, f.close, 0.0, f.fall_probability,
                    f.fall_base, "forecast",
                    f"{s.ticker}: P(close 20 sessions after {f.data_date} at least 10% lower) = {f.fall_probability:.0%}",
                    inputs, lower=0.0, upper=f.close * (1 - FALL)))
    return out
