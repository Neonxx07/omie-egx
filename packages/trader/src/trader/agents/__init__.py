"""The agents that write findings: fixed checks over OMIE's own tables, never a model's figure.

``CATALOG`` is the one-line list of every agent, the first thing a contributor or a model
reads (an idea borrowed from Vibe-Trading's tool catalog: list everything in one line
each, open the detail only when needed). A test checks every path named here exists, so
the list cannot drift from the code. How an agent is built: ``docs/design/agents.md``.
"""

from __future__ import annotations

from dataclasses import dataclass

__all__ = ["CATALOG", "AgentEntry"]


@dataclass(frozen=True)
class AgentEntry:
    name: str
    does: str        # one line, plain English
    code: str        # library module (repo-relative)
    runner: str      # what runs it (repo-relative script or skill)
    writes: str      # where its output goes
    runs: str        # "nightly" or "on demand"


CATALOG: tuple[AgentEntry, ...] = (
    AgentEntry("advisor", "Buy / avoid / hold advice on one stock; every buy and avoid is journal-scored "
               "(ADR 0052)", "packages/trader/src/trader/advisor.py", "tools/omie_advise.py",
               "egx_data/journal (prediction journal)", "on demand"),
    AgentEntry("fundamentals", "Fixed checks over annual statements (cash below profit, negative equity, "
               "profit turns, balance-sheet gaps)", "packages/trader/src/trader/agents/fundamentals.py",
               "tools/omie_agent_fundamentals.py", "egx_data/silver/findings", "on demand"),
    AgentEntry("movement", "Each session's 10 biggest moves explained: company disclosure before the close, "
               "market or sector, or nothing held", "packages/trader/src/trader/agents/movement.py",
               "tools/omie_agent_movement.py", "egx_data/silver/findings", "nightly"),
    AgentEntry("macro", "Monthly macro facts (inflation, real T-bill yield, reserves, pound, oil, wheat, gold), "
               "dated by publication", "packages/trader/src/trader/agents/macro.py", "tools/omie_agent_macro.py",
               "egx_data/silver/findings", "nightly"),
    AgentEntry("whale", "Insider and major-shareholder trades from EGX's section-7 bulletins",
               "packages/trader/src/trader/insiders.py", "tools/omie_insiders.py",
               "egx_data/silver/insider_trades", "nightly"),
    AgentEntry("news", "Catches EGX disclosures and RSS news, reads issuer and type",
               "packages/news/src/news/catcher.py", "tools/omie_eye.py",
               "egx_data/news", "nightly"),
    AgentEntry("sharia", "EGX's own Shariah-index flag for a stock on a day (a fact, not a signal)",
               "packages/trader/src/trader/sharia.py", "tools/omie_advise.py",
               "advisor dossier line", "on demand"),
    AgentEntry("cards", "One plain card per stock from counted past cases (roadmap §11a)",
               "packages/trader/src/trader/card.py", "tools/omie_cards.py",
               "egx_data/cards", "nightly"),
)
