"""EGX intelligence through ESTHMR's MCP server: plan the calls worth making, record what they return.

ESTHMR's tools answer one question at a time within a daily allowance (300
requests, 40 different companies) and its terms forbid bulk reproduction. So
this layer never harvests: it **plans** a small number of calls from what
OMIE already knows (today's unexplained movers, holdings, the value list,
the paper portfolio), the agent makes them, and it **records** structured
event records: what was found, where, when, and a link to the original
(an EGX filing, an outlet's article). It keeps no copy of ESTHMR's
responses, only the events extracted from them and a hash of each response.

Each event keeps three things apart:

* ``evidence``: what the source states (headline, filing title, figures as
  given), with ``source``, ``url``, ``published`` and ``retrieved``;
* ``extracted``: structured fields read from it by code (tickers, kind,
  side, shares, dates);
* ``interpretation``: empty until an analyst (the agent) adds one through
  :func:`annotate`, labelled as interpretation and never as fact.

``relevance`` is a transparent score of how useful an event is for research
(company link, event kind, source, novelty, link to an OMIE anomaly), never a
probability that a price rises. The audit behind the design is in
``docs/research/esthmr_mcp_capabilities.md`` (ADR 0053).
"""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Iterable, Sequence
from dataclasses import asdict, dataclass, field
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

__all__ = ["ALLOWANCE_COMPANIES", "ALLOWANCE_REQUESTS", "Event", "IntelStore", "PlannedCall", "TOOLS", "annotate",
           "normalise", "plan", "rescore", "score"]

ALLOWANCE_REQUESTS = 300
ALLOWANCE_COMPANIES = 40
#: OMIE's own share of the day's allowance; the rest stays free for the owner's own questions.
OMIE_SHARE = 0.5

#: Tools used, from the 2026-11-07 audit: what one call costs and how often it is worth making.
TOOLS: dict[str, dict[str, Any]] = {
    "what_moved": {"layer": 1, "cadence_days": 1, "company": False, "why": "every big mover with the filings and "
                   "news beside it; the latest session only, so missed days are lost"},
    "insider_activity": {"layer": 1, "cadence_days": 1, "company": False, "why": "every company with insider "
                         "trades in the window, roles and net shares"},
    "upcoming_events": {"layer": 1, "cadence_days": 1, "company": False, "why": "ex-dates, splits, assemblies, "
                        "rate decisions ahead: corporate-action calendar"},
    "rates_and_macro": {"layer": 1, "cadence_days": 1, "company": False, "why": "CBE corridor, FX, gold, oil, "
                        "world indices with how unusual each move is"},
    "market_news": {"layer": 1, "cadence_days": 1, "company": False, "why": "outlet headlines; most are not about "
                    "listed companies, so one page a day"},
    "crash_warning": {"layer": 1, "cadence_days": 1, "company": False, "why": "ESTHMR's daily EGX 30 stress reading: "
                      "recorded to give its model the out-of-sample record it lacks (trader.claims)"},
    "company_filings": {"layer": 2, "cadence_days": 7, "company": True, "why": "one company's filings since a date, "
                        "with kind and EGX link"},
    "search_filings": {"layer": 2, "cadence_days": 0, "company": False, "why": "keyword search of filings since "
                       "2010 (archive) plus the recent feed; for a theme or history"},
    "insider_activity_company": {"layer": 2, "cadence_days": 7, "company": True, "why": "one company's insider "
                                 "trades with names where its form gives them"},
}

_KIND_WEIGHT = {"results": 3, "dividend": 3, "capital_change": 3, "capital_increase": 3, "capital_decrease": 3,
                "bonus_shares": 3, "split": 3, "rights_issue": 3, "mna": 3, "acquisition": 3, "debt": 3,
                "funding": 2, "contract": 2, "insider": 2, "litigation": 3, "regulator": 2, "halt": 3,
                "management_change": 2, "move": 2, "macro_rate": 3, "macro": 1, "calendar": 0, "news": 1,
                "model_reading": 0,
                "statement": 2, "other": 0}
_SOURCE_WEIGHT = {"EGX filing": 3, "EGX bulletin": 3, "CBE": 3, "ESTHMR": 2, "outlet": 1}
_NOISE = re.compile(r"\b(prices? today|poultry|vegetable|fruit|meat|egg|fish prices|feed prices|weather)\b", re.I)
_TICKER = re.compile(r"\(([A-Z0-9]{2,6})\.CA\)")


@dataclass
class Event:
    id: str
    kind: str
    published: str | None
    retrieved: str
    source: str                      # "EGX filing", "outlet: Al Borsa", "ESTHMR", ...
    url: str | None
    tickers: list[str]
    title: str
    evidence: dict[str, Any]
    extracted: dict[str, Any] = field(default_factory=dict)
    via: str = ""                    # the MCP tool and arguments that found it
    relevance: float = 0.0
    factors: dict[str, float] = field(default_factory=dict)
    interpretation: list[dict[str, str]] = field(default_factory=list)


@dataclass(frozen=True)
class PlannedCall:
    tool: str
    args: dict[str, Any]
    reason: str
    priority: int                    # lower first
    key: str                         # what it answers, for checkpoints and yield statistics
    company: str | None = None


def _id(*parts: object) -> str:
    return hashlib.sha256("|".join(str(p) for p in parts).encode()).hexdigest()[:16]


def _tickers(text: str, known: set[str]) -> list[str]:
    found = {t for t in _TICKER.findall(text) if t in known}
    return sorted(found)


def normalise(tool: str, args: dict[str, Any], response: dict[str, Any], *, known: set[str],
              retrieved: str | None = None) -> list[Event]:
    """One MCP response → events. Fields not in the response are left out, never guessed."""
    now = retrieved or datetime.now(timezone.utc).isoformat(timespec="seconds")
    via = f"{tool} {json.dumps(args, sort_keys=True, ensure_ascii=False)}"
    out: list[Event] = []
    if tool == "what_moved":
        session = response.get("session")
        for side in ("rose", "fell"):
            for r in response.get(side, []):
                ev = {"change_pct": r.get("change"), "close": r.get("close"), "volume_vs_usual": r.get("volumeVsUsual"),
                      "traded_value": r.get("tradedValue"), "filings": r.get("filings", []),
                      "news_count": r.get("newsCount", 0)}
                out.append(Event(_id("move", r.get("ticker"), session), "move", session, now, "ESTHMR", None,
                                 [r["ticker"]] if r.get("ticker") else [],
                                 f"{r.get('ticker')} {r.get('change'):+.2f}% on {session}", ev,
                                 {"side": side, "sector": r.get("sector"),
                                  "on_record": bool(r.get("filings") or r.get("newsCount"))}, via))
        for f in response.get("flows", []):
            out.append(Event(_id("flow", f.get("group"), session), "macro", session, now, "ESTHMR", None, [],
                             f"{f.get('group')} net EGP {f.get('net', 0):,.0f} in listed shares on {session}",
                             {"net_egp": f.get("net")}, {"group": f.get("group")}, via))
    elif tool == "market_news":
        for it in response.get("items", []):
            title = str(it.get("headline", ""))
            out.append(Event(_id("news", it.get("link") or title), str(it.get("event") or "news"),
                             it.get("published"), now, f"outlet: {it.get('outlet')}", it.get("link"),
                             sorted(set(it.get("companies", []) or []) | set(_tickers(title, known))), title,
                             {"headline": title, "translated": it.get("translated")},
                             {"event_tag": it.get("event")}, via))
    elif tool in ("search_filings", "company_filings"):
        rows = list(response.get("filings", [])) + list(response.get("recent", []))
        for r in rows:
            title = str(r.get("heading") or r.get("title") or "")
            ticker = r.get("ticker") or (args.get("company") if tool == "company_filings" else None)
            tickers = sorted({ticker} | set(_tickers(title, known))) if ticker else _tickers(title, known)
            kind = str(r.get("kind") or r.get("kindName") or "other").lower().replace(" ", "_")
            out.append(Event(_id("filing", r.get("url") or title), kind, r.get("date"), now, "EGX filing",
                             r.get("url"), tickers, title,
                             {"heading": title, "heading_ar": r.get("headingAr"), "quote": r.get("quote")},
                             {"kind": kind}, via))
    elif tool == "insider_activity":
        for r in response.get("rows", []):
            out.append(Event(_id("insider", r.get("ticker"), r.get("latest"), r.get("netShares")), "insider",
                             r.get("latest"), now, "EGX bulletin", None, [r["ticker"]] if r.get("ticker") else [],
                             f"{r.get('ticker')}: insiders {r.get('bought')} bought, {r.get('sold')} sold, net "
                             f"{r.get('netShares'):+,} shares (to {r.get('latest')})",
                             {"bought": r.get("bought"), "sold": r.get("sold"), "net_shares": r.get("netShares"),
                              "roles": r.get("roles")}, {"window_days": response.get("days")}, via))
    elif tool == "upcoming_events":
        for r in response.get("events", []):
            label = str(r.get("kind") or "")
            kind = ("split" if "split" in str(r.get("title", "")).lower() else
                    "dividend" if "dividend" in label else "calendar")
            out.append(Event(_id("calendar", r.get("ticker"), r.get("date"), r.get("kind")), kind, r.get("date"),
                             now, "EGX filing", None, [r["ticker"]] if r.get("ticker") else [],
                             f"{r.get('date')} {r.get('ticker')}: {r.get('label')} ({r.get('title')})",
                             {"label": r.get("label"), "title": r.get("title")},
                             {"event_kind": r.get("kind"), "event_date": r.get("date"), "future": True}, via))
        for b in response.get("banks", []):
            out.append(Event(_id("calendar", b.get("bank"), b.get("date")), "macro_rate", b.get("date"), now,
                             "ESTHMR", None, [], f"{b.get('date')}: {b.get('label')}", {"label": b.get("label")},
                             {"event_date": b.get("date"), "future": True}, via))
    elif tool == "rates_and_macro":
        for r in response.get("egypt", []):
            out.append(Event(_id("rate", r.get("id"), r.get("date"), r.get("percent")), "macro_rate", r.get("date"),
                             now, "CBE", None, [], f"{r.get('name')} {r.get('percent')}% (from {r.get('date')})",
                             {"percent": r.get("percent")}, {"series": r.get("id")}, via))
        for m in response.get("moves", []):
            week = m.get("week") or {}
            if (week.get("largerThanPct") or 0) >= 90:      # only unusual moves are events
                out.append(Event(_id("macro", m.get("id"), m.get("date")), "macro", m.get("date"), now, "ESTHMR",
                                 None, [], f"{m.get('name')} {week.get('changePct'):+.2f}% this week, larger than "
                                 f"{week.get('largerThanPct'):.0f}% of its weeks in two years",
                                 {"week": week}, {"series": m.get("id")}, via))
    elif tool == "crash_warning":
        for r in response.get("sessions", []):
            out.append(Event(_id("crash_reading", r.get("date")), "model_reading", r.get("date"), now, "ESTHMR", None,
                             [], f"ESTHMR crash-warning reading {r.get('score'):.2f} on {r.get('date')}: "
                             f"{'warning on' if r.get('warning') else 'no warning'}",
                             {"score": r.get("score"), "warning": bool(r.get("warning")), "egx30": None},
                             {"model": "esthmr_crash_warning", "research_end": response.get("researchEnd")}, via))
        if response.get("date") and not any(e.published == response.get("date") for e in out):
            out.append(Event(_id("crash_reading", response.get("date")), "model_reading", response.get("date"), now,
                             "ESTHMR", None, [], f"ESTHMR crash-warning reading {response.get('score'):.2f} on "
                             f"{response.get('date')}: {'warning on' if response.get('warning') else 'no warning'}",
                             {"score": response.get("score"), "warning": bool(response.get("warning")),
                              "egx30": response.get("egx30")}, {"model": "esthmr_crash_warning"}, via))
    else:
        raise ValueError(f"no normaliser for {tool}: record only tools in the audit")
    return out


def score(e: Event, *, focus: set[str], movers: set[str], seen: bool) -> Event:
    """A transparent research-relevance score; each factor kept so the number can be argued with."""
    f: dict[str, float] = {}
    f["company_link"] = 3.0 if e.tickers else 0.0
    f["focus"] = 2.0 if set(e.tickers) & focus else 0.0
    f["anomaly"] = 2.0 if set(e.tickers) & movers else 0.0
    f["kind"] = float(_KIND_WEIGHT.get(e.kind, 1))
    src = e.source.split(":")[0]
    f["source"] = float(_SOURCE_WEIGHT.get(src, 1))
    f["novelty"] = -3.0 if seen else 1.0
    if _NOISE.search(e.title) and not e.tickers:
        f["noise"] = -5.0
    if e.kind == "insider" and not (set(e.tickers) & (focus | movers)) \
            and abs(e.evidence.get("net_shares") or 0) < SMALL_INSIDER_SHARES:
        f["small_trade"] = -3.0
    if e.kind in ("news",) and not e.tickers and not re.search(r"egypt|egx|cbe|central bank|pound|مصر", e.title, re.I):
        f["unrelated"] = -3.0
    e.factors, e.relevance = f, sum(f.values())
    return e


class IntelStore:
    """Events, the call log and the checkpoints, under ``egx_data/intel/`` (private)."""

    def __init__(self, root: Path) -> None:
        self.dir = root / "intel"
        self.events_path = self.dir / "events.jsonl"
        self.calls_path = self.dir / "calls.jsonl"

    def events(self) -> dict[str, dict[str, Any]]:
        if not self.events_path.exists():
            return {}
        out: dict[str, dict[str, Any]] = {}
        for line in self.events_path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                e = json.loads(line)
                out[e["id"]] = e                                   # the latest version of an event wins
        return out

    def calls(self) -> list[dict[str, Any]]:
        if not self.calls_path.exists():
            return []
        return [json.loads(x) for x in self.calls_path.read_text(encoding="utf-8").splitlines() if x.strip()]

    def _append(self, path: Path, rows: Iterable[dict[str, Any]]) -> None:
        self.dir.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as fh:
            for r in rows:
                fh.write(json.dumps(r, ensure_ascii=False, sort_keys=True) + "\n")
        path.chmod(0o600)

    def record(self, call: PlannedCall | dict[str, Any], response: dict[str, Any] | None, *, known: set[str],
               focus: set[str], movers: set[str], status: str = "ok", latency_ms: float | None = None,
               now: str | None = None) -> dict[str, Any]:
        """Log one MCP call and keep its new events; returns the call's yield line."""
        c = asdict(call) if isinstance(call, PlannedCall) else dict(call)
        now = now or datetime.now(timezone.utc).isoformat(timespec="seconds")
        old = self.events()
        new: list[Event] = []
        found = 0
        if response is not None and status == "ok":
            for e in normalise(c["tool"], c["args"], response, known=known, retrieved=now):
                found += 1
                score(e, focus=focus, movers=movers, seen=e.id in old)
                if e.id not in old:
                    new.append(e)
                    old[e.id] = asdict(e)
        self._append(self.events_path, (asdict(e) for e in new))
        line = {"called_at": now, "tool": c["tool"], "args": c["args"], "key": c.get("key", c["tool"]),
                "company": c.get("company"), "status": status, "latency_ms": latency_ms,
                "response_sha256": hashlib.sha256(json.dumps(response, sort_keys=True).encode()).hexdigest()
                if response is not None else None,
                "items": found, "new": len(new), "useful": sum(1 for e in new if e.relevance >= USEFUL),
                "company_linked": sum(1 for e in new if e.tickers),
                "anomaly_linked": sum(1 for e in new if set(e.tickers) & movers)}
        self._append(self.calls_path, [line])
        return line

    def today(self, day: date) -> tuple[int, set[str]]:
        """Requests and different companies OMIE has used on ``day`` (its own share only)."""
        rows = [c for c in self.calls() if str(c["called_at"])[:10] == day.isoformat()]
        return len(rows), {str(c["company"]) for c in rows if c.get("company")}

    def last_called(self, key: str) -> str | None:
        stamps = [c["called_at"] for c in self.calls() if c.get("key") == key and c.get("status") == "ok"]
        return max(stamps) if stamps else None

    def yields(self) -> dict[str, dict[str, float]]:
        """Per tool: calls, new events, useful events (scored as they stand now) and useful per call."""
        out: dict[str, dict[str, float]] = {}
        for c in self.calls():
            k = str(c["tool"])
            s = out.setdefault(k, {"calls": 0, "items": 0, "new": 0, "useful": 0, "anomaly_linked": 0})
            s["calls"] += 1
            s["items"] += c.get("items") or 0
            s["new"] += c.get("new") or 0
        for e in self.events().values():
            s = out.setdefault(str(e["via"]).split(" ")[0],
                               {"calls": 0, "items": 0, "new": 0, "useful": 0, "anomaly_linked": 0})
            s["useful"] += e["relevance"] >= USEFUL
            s["anomaly_linked"] += bool(e.get("factors", {}).get("anomaly"))
        for s in out.values():
            s["useful_per_call"] = s["useful"] / s["calls"] if s["calls"] else 0.0
        return out


USEFUL = 7.0                          # relevance at or above this is a research-useful event
SMALL_INSIDER_SHARES = 100_000        # a net insider trade below this, in a stock OMIE does not follow, is minor


def rescore(store: IntelStore, *, focus: set[str]) -> int:
    """Re-apply the current scoring to every stored event (after a scoring change), keeping each event's
    link to the anomalies of the day it was retrieved. Returns how many changed."""
    changed = []
    for e in store.events().values():
        movers = set(e["tickers"]) if e.get("factors", {}).get("anomaly") else set()
        ev = Event(**{k: v for k, v in e.items()})
        old = e["relevance"]
        score(ev, focus=focus, movers=movers, seen=False)
        if ev.relevance != old:
            changed.append(asdict(ev))
    store._append(store.events_path, changed)
    return len(changed)


def annotate(store: IntelStore, event_id: str, text: str, *, author: str = "omie-agent",
             confidence: str = "hypothesis") -> None:
    """Add an interpretation to an event: appended, labelled, never replacing its evidence."""
    events = store.events()
    if event_id not in events:
        raise KeyError(event_id)
    if confidence not in ("hypothesis", "evidence-supported"):
        raise ValueError("an interpretation is a hypothesis or evidence-supported, never a fact")
    e = events[event_id]
    e["interpretation"] = [*e.get("interpretation", []), {"by": author, "confidence": confidence, "text": text,
                                                           "at": datetime.now(timezone.utc).isoformat(timespec="seconds")}]
    store._append(store.events_path, [e])


def plan(store: IntelStore, *, day: date, focus: Sequence[str], unexplained: Sequence[str],
         share: float = OMIE_SHARE, max_calls: int | None = None) -> list[PlannedCall]:
    """Today's calls, most valuable first, within OMIE's share of the allowance.

    Layer 1 (market-wide) runs on its cadence; layer 2 investigates companies
    OMIE flagged: unexplained movers first (``trader.intel`` found nothing),
    then the focus list (holdings, paper portfolio, value list), each at most
    once a week. Optional calls are ordered by their measured useful-per-call.
    """
    used, companies = store.today(day)
    room = int(ALLOWANCE_REQUESTS * share) - used
    company_room = int(ALLOWANCE_COMPANIES * share) - len(companies)
    yields = store.yields()
    out: list[PlannedCall] = []

    def due(key: str, cadence: int) -> bool:
        last = store.last_called(key)
        return last is None or (day - date.fromisoformat(last[:10])).days >= cadence

    layer1 = [("what_moved", {"count": 15}, "every big mover with what was on the record", 0),
              ("insider_activity", {"days": 7, "limit": 50}, "insider trades this week, market-wide", 1),
              ("upcoming_events", {}, "corporate-action and rate calendar", 1),
              ("rates_and_macro", {}, "rates, FX, commodities and unusual moves", 1),
              ("crash_warning", {}, "ESTHMR's stress reading, for its live record", 1),
              ("market_news", {"days": 1, "limit": 50}, "one page of headlines", 3)]
    for tool, args, why, prio in layer1:
        if due(tool, TOOLS[tool]["cadence_days"]):
            out.append(PlannedCall(tool, {**args, "language": "en"}, why, prio, tool))
    since = (day - timedelta(days=14)).isoformat()
    for ticker in dict.fromkeys([*unexplained, *focus]):             # ordered, no repeats
        key = f"company_filings:{ticker}"
        if ticker not in unexplained and not due(key, TOOLS["company_filings"]["cadence_days"]):
            continue
        prio = 2 if ticker in unexplained else 4
        out.append(PlannedCall("company_filings", {"company": ticker, "since": since, "limit": 20, "language": "en"},
                               "unexplained move: what did it file?" if ticker in unexplained else
                               "weekly check of a followed company", prio, key, company=ticker))

    def rank(c: PlannedCall) -> tuple[int, float]:
        return (c.priority, -yields.get(c.key.split(":")[0], {}).get("useful_per_call", 1.0))

    chosen: list[PlannedCall] = []
    taken: set[str] = set(companies)
    for c in sorted(out, key=rank):
        if len(chosen) >= room or (max_calls is not None and len(chosen) >= max_calls):
            break
        if c.company and c.company not in taken:
            if len(taken) - len(companies) >= company_room:
                continue
            taken.add(c.company)
        chosen.append(c)
    return chosen
