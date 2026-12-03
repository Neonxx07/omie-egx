"""Validating an ingested EGX 30 series against independently published levels.

A benchmark is the one series in an event study that every result is measured
against, so an error in it is not one bad number — it biases every abnormal
return computed from it, in the same direction, invisibly. It therefore does
not get the trust the price adapters get.

The check is deliberately *external*. Comparing the series to itself, or to
another EODHD endpoint, would prove only that the vendor is self-consistent.
The anchors are published EGX 30 year-end closes, and the vendor had no part
in producing them.

**Where the anchors live.** Index levels are market data, and EGX's terms do
not permit redistributing them (ADR 0026), so the repository does not carry
them. The operator keeps them in a private local file that is never
committed:

* ``$OMIE_EGX30_ANCHORS_FILE`` if set — an explicit configuration, so a
  missing or malformed file there is an error, not a quiet fallback;
* otherwise ``egx_data/reference/egx30_year_end_anchors.json`` relative to
  the working directory (``egx_data/`` is gitignored), and if that file does
  not exist the anchors are **not configured**.

The file is a JSON object::

    {"source": "<where the levels were published, and when they were read>",
     "year_end_closes": {"2016": <level>, "2023": <level>}}

Choose two years far enough apart to catch a scale error, a currency mix-up
or a wrong-index substitution — years where the level roughly doubles — so a
series that matched one by coincidence would not match the other.

**Not configured is its own, explicit state.** With no anchors there are no
checks, ``BenchmarkValidation.anchor_status`` is ``"not_configured"`` and
``is_validated`` is False. It is never reported as a pass.

**The anchors sit outside our window on purpose.** The free tier serves 243
sessions (2025-08-24 to 2026-08-20); the anchors are years well before that.
So the check cannot pass today, and this module reports ``PENDING`` rather
than ``PASSED`` — a distinction that matters more than it looks. An
unrunnable check reported as a passing one is worse than no check, because it
launders an assumption into an assurance.

Nothing here needs editing when the history extends. ``validate_benchmark``
decides per anchor whether the data covers it, so the day a paid tier
backfills the anchor years the comparison starts running on its own.
"""

import json
import os
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import date
from enum import Enum
from pathlib import Path

from core.domain import Bar

#: Environment variable naming the private anchor file. Setting it is an
#: explicit configuration: the file must then exist and parse.
ANCHORS_ENV_VAR = "OMIE_EGX30_ANCHORS_FILE"

#: Where the anchors are looked for when the environment names no file.
#: Under ``egx_data/``, which is gitignored, because the levels are market
#: data the repository may not redistribute.
DEFAULT_ANCHORS_PATH = Path("egx_data/reference/egx30_year_end_anchors.json")

ANCHORS_CONFIGURED = "configured"
ANCHORS_NOT_CONFIGURED = "not_configured"

#: Index levels are published to two decimals and vendors round differently.
#: Tight enough that a wrong index or a scale error cannot slip through --
#: EGX 30 and EGX 70 differ by far more than this.
DEFAULT_TOLERANCE = 0.001


class AnchorConfigError(ValueError):
    """An explicitly configured anchor file is missing or malformed.

    Raised rather than treated as "not configured": an operator who pointed
    at a file meant the check to run, and a typo must not quietly switch it
    off."""


@dataclass(frozen=True)
class AnchorSet:
    """Year-end levels to validate against, and where they came from."""

    closes: Mapping[int, float] = field(default_factory=dict)
    origin: str = "not configured"

    @property
    def configured(self) -> bool:
        return bool(self.closes)

    @property
    def status(self) -> str:
        return ANCHORS_CONFIGURED if self.configured else ANCHORS_NOT_CONFIGURED


def _parse_anchor_file(path: Path) -> AnchorSet:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError as error:
        raise AnchorConfigError(f"anchor file {path} does not exist") from error
    except (OSError, json.JSONDecodeError) as error:
        raise AnchorConfigError(f"anchor file {path} could not be read: {error}") from error

    raw = payload.get("year_end_closes") if isinstance(payload, dict) else None
    if not isinstance(raw, dict) or not raw:
        raise AnchorConfigError(
            f"anchor file {path} must be an object with a non-empty 'year_end_closes' mapping"
        )
    closes: dict[int, float] = {}
    for year, level in raw.items():
        try:
            parsed_year, parsed_level = int(year), float(level)
        except (TypeError, ValueError) as error:
            raise AnchorConfigError(
                f"anchor file {path}: {year!r}: {level!r} is not a year and a level"
            ) from error
        if parsed_level <= 0:
            raise AnchorConfigError(f"anchor file {path}: level for {year} must be positive")
        closes[parsed_year] = parsed_level
    source = payload.get("source") or "no source recorded"
    return AnchorSet(closes=closes, origin=f"{path} ({source})")


def load_anchors(
    environ: Mapping[str, str] | None = None,
    default_path: Path = DEFAULT_ANCHORS_PATH,
) -> AnchorSet:
    """The operator's private year-end anchors, or an unconfigured set.

    ``$OMIE_EGX30_ANCHORS_FILE`` wins and must be valid. Otherwise
    ``default_path`` is read if it exists; if it does not, the result is an
    empty, explicitly *not configured* set — never a silent pass.
    """
    env = os.environ if environ is None else environ
    explicit = env.get(ANCHORS_ENV_VAR)
    if explicit:
        return _parse_anchor_file(Path(explicit))
    if default_path.is_file():
        return _parse_anchor_file(default_path)
    return AnchorSet(
        origin=(
            f"not configured: set {ANCHORS_ENV_VAR} or create {default_path} "
            "with published year-end levels"
        )
    )


class ValidationStatus(Enum):
    PASSED = "passed"
    """The ingested level matches the published one within tolerance."""

    FAILED = "failed"
    """The data covers the anchor and disagrees with it. The series is not
    the index it claims to be, or is not on the same scale."""

    PENDING = "pending"
    """The ingested window does not reach the anchor, so the check has not
    run.

    Never collapsed into ``PASSED``. The whole value of an anchor is that it
    was checked, and a series carrying an unrun check must not read as a
    validated one."""


@dataclass(frozen=True)
class AnchorCheck:
    year: int
    published_close: float
    observed_close: float | None
    observed_date: date | None
    relative_error: float | None
    status: ValidationStatus
    note: str = ""

    def summary(self) -> dict[str, object]:
        return {
            "year": self.year,
            "published_close": self.published_close,
            "observed_close": self.observed_close,
            "observed_date": self.observed_date.isoformat() if self.observed_date else None,
            "relative_error": self.relative_error,
            "status": self.status.value,
            "note": self.note,
        }


@dataclass(frozen=True)
class BenchmarkValidation:
    symbol: str
    checks: list[AnchorCheck]
    sessions_ingested: int
    first_session: date | None
    last_session: date | None
    anchor_status: str = ANCHORS_CONFIGURED
    """``"configured"`` or ``"not_configured"``. Not configured means no
    anchors were available at all, so ``checks`` is empty."""
    anchor_origin: str = ""

    @property
    def is_validated(self) -> bool:
        """True only if at least one anchor was actually compared and every
        compared anchor passed.

        An all-``PENDING`` validation is **not** validated, and neither is
        one with no anchors configured. Returning True for "nothing was
        checked and nothing failed" is precisely the laundering this module
        exists to prevent.
        """
        compared = [c for c in self.checks if c.status is not ValidationStatus.PENDING]
        return bool(compared) and all(
            c.status is ValidationStatus.PASSED for c in compared
        )

    @property
    def pending(self) -> list[AnchorCheck]:
        return [c for c in self.checks if c.status is ValidationStatus.PENDING]

    @property
    def failed(self) -> list[AnchorCheck]:
        return [c for c in self.checks if c.status is ValidationStatus.FAILED]

    def summary(self) -> dict[str, object]:
        return {
            "symbol": self.symbol,
            "sessions_ingested": self.sessions_ingested,
            "first_session": self.first_session.isoformat() if self.first_session else None,
            "last_session": self.last_session.isoformat() if self.last_session else None,
            "is_validated": self.is_validated,
            "anchor_status": self.anchor_status,
            "anchor_origin": self.anchor_origin,
            "checks": [c.summary() for c in self.checks],
            "policy": (
                "anchors are externally published levels kept outside the repository; "
                "unconfigured anchors and pending checks are not passes, and the "
                "comparison starts running by itself if the history extends"
            ),
        }


def validate_benchmark(
    symbol: str,
    bars: list[Bar],
    anchors: Mapping[int, float] | AnchorSet | None = None,
    tolerance: float = DEFAULT_TOLERANCE,
) -> BenchmarkValidation:
    """Compare ``bars`` against published year-end levels.

    ``anchors=None`` loads the operator's private anchors with
    :func:`load_anchors`. If none are configured the result carries no
    checks and ``anchor_status == "not_configured"``, and is not validated.

    An anchor is compared when the ingested data contains a session in that
    year *at or after* which no later session of the same year exists — the
    year's final session. Requiring the year's last session specifically,
    rather than any session in the year, is what makes the comparison
    meaningful: a year-end close is only a year-end close.

    A year present but incomplete yields ``PENDING``, not ``FAILED``. The
    data being short is not the index being wrong.
    """
    checks: list[AnchorCheck] = []
    if anchors is None:
        anchor_set = load_anchors()
    elif isinstance(anchors, AnchorSet):
        anchor_set = anchors
    else:
        anchor_set = AnchorSet(closes=dict(anchors), origin="supplied by the caller")
    targets = anchor_set.closes

    ordered = sorted(bars, key=lambda bar: bar.effective_date)
    days = [bar.effective_date for bar in ordered]

    for year in sorted(targets):
        published = targets[year]
        in_year = [bar for bar in ordered if bar.effective_date.year == year]

        if not in_year:
            checks.append(
                AnchorCheck(
                    year=year,
                    published_close=published,
                    observed_close=None,
                    observed_date=None,
                    relative_error=None,
                    status=ValidationStatus.PENDING,
                    note=(
                        f"the ingested window holds no {year} sessions, so the published "
                        f"year-end close of {published:,.2f} cannot be checked"
                    ),
                )
            )
            continue

        last = in_year[-1]
        # Only the year's genuine final session can be compared to a year-end
        # close. If the data stops mid-year, the last row we hold is not it.
        later_exists = any(day > last.effective_date for day in days)
        reaches_year_end = later_exists or last.effective_date.month == 12

        if not reaches_year_end:
            checks.append(
                AnchorCheck(
                    year=year,
                    published_close=published,
                    observed_close=None,
                    observed_date=None,
                    relative_error=None,
                    status=ValidationStatus.PENDING,
                    note=(
                        f"the ingested window ends at {last.effective_date.isoformat()}, "
                        f"inside {year}, so no year-end close is available to compare"
                    ),
                )
            )
            continue

        error = abs(last.close - published) / published
        passed = error <= tolerance
        checks.append(
            AnchorCheck(
                year=year,
                published_close=published,
                observed_close=last.close,
                observed_date=last.effective_date,
                relative_error=error,
                status=ValidationStatus.PASSED if passed else ValidationStatus.FAILED,
                note=(
                    f"{last.effective_date.isoformat()} close {last.close:,.2f} vs published "
                    f"{published:,.2f} ({error:.4%} apart, tolerance {tolerance:.2%})"
                ),
            )
        )

    return BenchmarkValidation(
        symbol=symbol,
        checks=checks,
        sessions_ingested=len(ordered),
        first_session=days[0] if days else None,
        last_session=days[-1] if days else None,
        anchor_status=anchor_set.status,
        anchor_origin=anchor_set.origin,
    )
