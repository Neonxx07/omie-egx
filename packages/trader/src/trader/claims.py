"""External claims, scored live: a third party's daily model reading against what the market then did.

ESTHMR's crash-warning research publishes a daily reading of the EGX 30 on
a 0–1 scale and a warning state, with an 18-year in-sample record (early
warnings before 15 of 17 crashes). It has **no out-of-sample record**: the
model's research ended on 2026-09-09. This module gives it one, on OMIE's
own EGX 30 closes, with the same definition the research states:

* a **crash** is the EGX 30 at least 18% below a high within 60 sessions;
* a reading is scored once 60 sessions have passed: did a crash begin in
  the window the claim describes (the fall reaching 18% within 60 sessions
  of the reading's day)?
* the **base rate** is how often that happened from any session since
  2008 (11.5% on OMIE's series, 2026-11-07), the bar a warning must beat;
* a warning counts as an *episode* (consecutive warned sessions), so one
  stretch of alarm is one trial, as the research itself counts them.

Readings arrive through the acquisition layer (``news.mcp_intel``,
``crash_warning`` events). ESTHMR data never enters OMIE's own predictions
(ADR 0048 §5, ADR 0053 §4); scoring someone else's claim is the opposite of
using it. Chance is also measured: random alarm episodes with the same
occupancy early-warn about 22% of crashes (``docs/research/esthmr_audit_2026-11.md``).
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date

import numpy as np

__all__ = ["CRASH", "HORIZON", "ClaimScore", "base_rate", "crash_within", "score_crash_claims"]

CRASH = 0.18
HORIZON = 60


@dataclass(frozen=True)
class ClaimScore:
    episodes: int                  # warning episodes whose 60-session window has passed
    hits: int                      # of those, followed by a crash
    open_episodes: int             # still inside their window
    quiet_sessions: int            # scored sessions with no warning
    quiet_crashes: int             # of those, followed by a crash (missed)
    base: float                    # a crash within 60 sessions of any session, historically
    latest: str                    # the newest reading, as text

    @property
    def precision(self) -> float | None:
        return self.hits / self.episodes if self.episodes else None


def crash_within(close: Sequence[float], k: int, horizon: int = HORIZON, crash: float = CRASH) -> bool | None:
    """From session ``k``: does the index fall ``crash`` below a high within ``horizon`` sessions? None if open."""
    if k + horizon >= len(close):
        return None
    window = np.asarray(close[k:k + horizon + 1], dtype=float)
    peak = np.maximum.accumulate(window)
    return bool((window / peak - 1 <= -crash).any())


def base_rate(close: Sequence[float], *, since: int = 0, horizon: int = HORIZON, crash: float = CRASH) -> float:
    flags = [crash_within(close, k, horizon, crash) for k in range(since, len(close) - horizon)]
    done = [f for f in flags if f is not None]
    return sum(done) / len(done) if done else 0.0


def score_crash_claims(readings: Sequence[tuple[date, float, bool]], days: Sequence[date], close: Sequence[float],
                       *, base: float | None = None) -> ClaimScore:
    """``readings``: (session, score, warning) as ESTHMR published them; ``days``/``close``: OMIE's EGX 30."""
    index = {d: k for k, d in enumerate(days)}
    rs = sorted(readings)
    base = base_rate(close) if base is None else base
    episodes = hits = open_eps = quiet = quiet_crashes = 0
    in_episode = False
    episode_outcome: bool | None = None
    for d, _, warning in rs:
        k = index.get(d)
        outcome = crash_within(close, k) if k is not None else None
        if warning:
            if not in_episode:
                in_episode, episode_outcome = True, outcome
            elif episode_outcome is not None and outcome is not None:
                episode_outcome = episode_outcome or outcome
            elif outcome is None:
                episode_outcome = None
        else:
            if in_episode:
                if episode_outcome is None:
                    open_eps += 1
                else:
                    episodes += 1
                    hits += episode_outcome
                in_episode = False
            if outcome is not None:
                quiet += 1
                quiet_crashes += outcome
    if in_episode:
        if episode_outcome is None:
            open_eps += 1
        else:
            episodes += 1
            hits += episode_outcome
    last = rs[-1] if rs else None
    latest = f"{last[0]}: {last[1]:.2f}, {'warning on' if last[2] else 'no warning'}" if last else "none"
    return ClaimScore(episodes, hits, open_eps, quiet, quiet_crashes, base, latest)
