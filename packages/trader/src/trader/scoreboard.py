"""The monthly scoreboard (ROADMAP_2027 §5): one page that says whether OMIE is making money.

Its first question is the plan's only question: **after all costs, did the
strategy beat Egyptian T-bills, in EGP and in US dollars?** Everything else
on the page (prediction verdicts, evidence coverage, data, spend, what
failed) explains or protects that number.

Pure functions over records already written elsewhere (paper ledgers, the
prediction journal, the intelligence store); ``tools/omie_scoreboard.py``
reads them and saves the page. Nothing here estimates a missing figure:
an item that is not measured says so.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import date
from typing import Any

__all__ = ["PortfolioScore", "Scoreboard", "portfolio_score", "render"]

MIN_PERIODS_FOR_EVIDENCE = 12     # monthly periods before a record says anything (as the paper assessment)


@dataclass(frozen=True)
class PortfolioScore:
    name: str
    status: str                         # "running", or why there is no record yet
    start: str | None = None
    end: str | None = None
    portfolio: float | None = None      # return after costs and dividend tax, EGP
    tbill: float | None = None
    egx30: float | None = None
    egx70: float | None = None
    portfolio_usd: float | None = None
    tbill_usd: float | None = None
    max_drawdown: float | None = None
    costs_egp: float = 0.0
    dividends_egp: float = 0.0
    periods: tuple[dict[str, Any], ...] = ()
    problems: tuple[str, ...] = ()

    @property
    def excess(self) -> float | None:
        return None if self.portfolio is None or self.tbill is None else self.portfolio - self.tbill

    @property
    def excess_usd(self) -> float | None:
        return None if self.portfolio_usd is None or self.tbill_usd is None else self.portfolio_usd - self.tbill_usd


def _ret(a: float | None, b: float | None) -> float | None:
    return b / a - 1 if a and b else None


def portfolio_score(name: str, lines: Sequence[dict[str, Any]], *, until: date,
                    usd_rate: Callable[[str], float | None], problems: Sequence[str] = (),
                    status: str = "running") -> PortfolioScore:
    """The record from a paper ledger's lines, up to ``until`` (inclusive)."""
    marks = [e for e in lines if e["event"] == "mark" and str(e["session"]) <= until.isoformat()]
    first = next((m for m in marks if m.get("rebalance")), None)
    if first is None:
        return PortfolioScore(name, status if status != "running" else "formed, not yet invested",
                              problems=tuple(problems))
    marks = marks[marks.index(first):]
    last = marks[-1]
    peak, drawdown = 0.0, 0.0
    for m in marks:
        peak = max(peak, float(m["value"]))
        drawdown = min(drawdown, float(m["value"]) / peak - 1)
    a, b = usd_rate(str(first["session"])), usd_rate(str(last["session"]))
    portfolio = float(last["value"]) / float(first["value"]) - 1
    tbill = float(last["tbill"]) / float(first["tbill"]) - 1
    fx = a / b if a and b else None                 # EGP per USD at the start / at the end
    in_range = [e for e in lines if first["session"] <= str(e.get("session", "")) <= str(last["session"])]
    return PortfolioScore(
        name, status, str(first["session"]), str(last["session"]), portfolio, tbill,
        _ret(first.get("egx30"), last.get("egx30")), _ret(first.get("egx70"), last.get("egx70")),
        (1 + portfolio) * fx - 1 if fx else None, (1 + tbill) * fx - 1 if fx else None, drawdown,
        sum(float(e["cost"]) for e in in_range if e["event"] == "trade"),
        sum(float(e["net"]) for e in in_range if e["event"] == "dividend"),
        tuple(e for e in lines if e["event"] == "period_close" and str(e["to"]) <= until.isoformat()),
        tuple(problems))


@dataclass
class Scoreboard:
    month: str
    written: date
    portfolios: list[PortfolioScore]
    families: list[tuple[str, int, int, str, float | None]] = field(default_factory=list)  # name, scored, open,
    #                                                                                       verdict, Brier skill
    coverage: dict[str, int] = field(default_factory=dict)     # strongest evidence tier -> big moves
    data: list[tuple[str, str]] = field(default_factory=list)  # what, how much
    intel: dict[str, dict[str, float]] = field(default_factory=dict)
    spend: list[tuple[str, str]] = field(default_factory=list)
    risks: list[str] = field(default_factory=list)


def _pct(x: float | None) -> str:
    return "n/a" if x is None else f"{x:+.1%}"


def render(s: Scoreboard) -> str:
    out = [f"# OMIE scoreboard, {s.month}", "",
           f"Written {s.written}. The question: did the strategy beat Egyptian T-bills after all costs, in EGP and "
           "in US dollars, on a record written before the outcome? Paper records, not recommendations.", "",
           "## 1. Money", "",
           "| portfolio | since | to | after costs | T-bills | **excess** | in USD | T-bills USD | **excess USD** "
           "| EGX 30 | EGX 70 | max drawdown |",
           "|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for p in s.portfolios:
        if p.start is None:
            out.append(f"| {p.name} | {p.status} |||||||||||")
            continue
        out.append(f"| {p.name} | {p.start} | {p.end} | {_pct(p.portfolio)} | {_pct(p.tbill)} | **{_pct(p.excess)}** "
                   f"| {_pct(p.portfolio_usd)} | {_pct(p.tbill_usd)} | **{_pct(p.excess_usd)}** | {_pct(p.egx30)} "
                   f"| {_pct(p.egx70)} | {_pct(p.max_drawdown)} |")
    out.append("")
    for p in s.portfolios:
        if p.start is None:
            continue
        n = len(p.periods)
        out.append(f"* **{p.name}**: costs paid EGP {p.costs_egp:,.0f}, dividends EGP {p.dividends_egp:,.0f} net of "
                   f"tax; closed monthly periods {n} of the {MIN_PERIODS_FOR_EVIDENCE} needed before the record "
                   "says anything" + ("." if n < MIN_PERIODS_FOR_EVIDENCE else ": enough to read."))
        for q in p.periods:
            excess = None if q.get("portfolio") is None or q.get("tbill") is None else q["portfolio"] - q["tbill"]
            out.append(f"  * {q['from']} → {q['to']}: {_pct(q.get('portfolio'))} vs T-bills {_pct(q.get('tbill'))} "
                       f"(excess {_pct(excess)}), EGX 30 {_pct(q.get('egx30'))}")
    if len(s.portfolios) >= 2 and all(p.start for p in s.portfolios[:2]):
        a, b = s.portfolios[:2]
        if a.portfolio is not None and b.portfolio is not None and a.start == b.start:
            out.append(f"* **{b.name} − {a.name}** over the same sessions: {_pct(b.portfolio - a.portfolio)}")
    out += ["", "Benchmarks are price indices (no dividends) and gross T-bill yields; portfolios are after broker "
            "costs and the 10% dividend tax. USD at the CBE rate on the first and last day.", "",
            "## 2. Predictions (journal, ADR 0049)", ""]
    if s.families:
        out += ["| family | scored | open | verdict | Brier skill |", "|---|---|---|---|---|"]
        out += [f"| {f} | {n} | {o} | {v} | {'n/a' if k is None else f'{k:+.2f}'} |" for f, n, o, v, k in s.families]
    else:
        out.append("No journal entries.")
    total = sum(s.coverage.values())
    out += ["", "## 3. Big moves explained (the agent, `trader.intel`)", ""]
    out.append("Not measured this month." if not total else
               f"{total} of the month's biggest liquid moves; strongest evidence: "
               + ", ".join(f"{k} {v} ({v / total:.0%})" for k, v in sorted(s.coverage.items(), key=lambda x: -x[1]))
               + ". The share with direct evidence is the coverage metric to raise, with licensed sources only.")
    out += ["", "## 4. Data", ""] + [f"* {w}: {v}" for w, v in s.data]
    out += ["", "## 5. Intelligence per request (ESTHMR, ADR 0053)", ""]
    if s.intel:
        out += ["| tool | calls | useful events | useful per call |", "|---|---|---|---|"]
        out += [f"| {t} | {v['calls']:.0f} | {v['useful']:.0f} | {v['useful_per_call']:.1f} |"
                for t, v in sorted(s.intel.items(), key=lambda kv: -kv[1]["useful_per_call"]) if v["calls"]]
    else:
        out.append("No acquisition calls recorded.")
    out += ["", "## 6. Spend", ""] + ([f"* {w}: {v}" for w, v in s.spend] or
                                       ["Not recorded: add lines to `egx_data/reference/spend.json`."])
    out += ["", "## 7. Failures and unresolved risks", ""] + ([f"* {r}" for r in s.risks] or ["None recorded."])
    return "\n".join(out) + "\n"
