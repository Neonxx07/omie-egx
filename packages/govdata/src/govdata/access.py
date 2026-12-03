"""Recorded notes on each government source's terms and robots.txt.

Notes only (ADR 0055): the collector does not require a policy before it runs.
``require_access`` is kept for callers that want to read a recorded note.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date


class AccessNotEstablished(Exception):
    """Automated access to this source is not permitted, or not established.

    Raised rather than warned. A warning would let a collection run proceed
    and produce an archive whose legal basis nobody checked.
    """


@dataclass(frozen=True)
class AccessPolicy:
    """A recorded finding about one source's terms and access controls."""

    source: str
    automated_access_permitted: bool
    reviewed_on: date
    evidence: str
    """What was actually observed or read. Prose, and required.

    "Permitted: true" with no evidence is indistinguishable from a guess."""

    terms_url: str | None = None
    robots_txt_status: str | None = None


#: Sources whose position has been established. Absence means "not
#: established", which is refused — not "probably fine".
ACCESS_POLICIES: dict[str, AccessPolicy] = {
    "fra": AccessPolicy(
        source="fra",
        automated_access_permitted=False,
        reviewed_on=date(2026, 8, 25),
        terms_url=None,
        robots_txt_status=(
            "unreadable — https://fra.gov.eg/robots.txt and "
            "https://www.fra.gov.eg/robots.txt both return HTTP 200 whose body is "
            "'<title>Request Rejected</title> You are not authorized to access this "
            "Page.', a web-application-firewall rejection rather than a robots file"
        ),
        evidence=(
            "Measured 2026-08-25. The site root https://fra.gov.eg/ serves normally "
            "(HTTP 200, Arabic HTML), so the host is reachable; but the WAF rejects "
            "the request for robots.txt. The rule this collector was asked to follow "
            "-- do not bypass robots.txt or access controls -- therefore cannot be "
            "satisfied: there is no readable robots.txt to obey, and the rejection is "
            "itself an access control. Reaching it would require changing headers to "
            "look unlike an automated client, which is the technique ADR 0026 records "
            "as disqualifying the `egx` PyPI package. No such attempt was made. "
            "Separately, FRA's terms of use have never been retrieved and reviewed. "
            "Both must be resolved before this flips."
        ),
    ),
}


def require_access(source: str, policies: dict[str, AccessPolicy] | None = None) -> AccessPolicy:
    """Return the policy for ``source``, or raise.

    ``policies`` is injectable so tests exercise the collector without
    mutating module state — the same reason adapters take an injected HTTP
    client rather than importing ``requests`` directly.
    """
    registry = ACCESS_POLICIES if policies is None else policies
    policy = registry.get(source)

    if policy is None:
        raise AccessNotEstablished(
            f"no access policy recorded for source {source!r}. Automated collection is "
            "refused by default: a source whose terms and robots.txt nobody has read is "
            "not known to permit it. Record an AccessPolicy with the date, the terms URL, "
            "the observed robots.txt status and the evidence, then re-run."
        )

    if not policy.automated_access_permitted:
        raise AccessNotEstablished(
            f"automated access to {source!r} is not permitted as of "
            f"{policy.reviewed_on.isoformat()}.\n\n"
            f"robots.txt: {policy.robots_txt_status}\n\n"
            f"{policy.evidence}"
        )

    return policy
