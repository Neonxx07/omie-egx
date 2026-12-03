"""Dependency licence gate: allowlist, fail-closed.

``docs/BRIEF.md`` §11 requires the build to fail on copyleft dependencies.
The original gate did that with ``pip-licenses --fail-on="GPL;AGPL;..."`` — a
**denylist**, and denylists on this particular problem fail open in two ways
that both matter:

1. **An unrecognised licence passes.** ``peewee`` ships no licence metadata
   at all, so ``pip-licenses`` reports ``UNKNOWN`` and a GPL-name denylist
   waves it through. The gate reported success on a package whose terms it
   had not established.
2. **A spelling the denylist does not enumerate passes.** ``GPL-3.0-only``,
   ``GNU General Public License v3``, ``GPLv3+`` are all the same licence and
   none of them is the string ``GPL v3``.

So this is an allowlist. Every distinct licence identifier must be named here
to be accepted, and anything else — including ``UNKNOWN`` — fails the build.
The failure mode is now "a new permissive dependency needs a one-line
addition", which is noisy but safe, rather than "an unvetted licence ships
silently", which is quiet and not.

## What this gate does not check

It reads **distribution metadata**. That is the right scope, and it has a
consequence worth stating plainly: a package whose code is permissively
licensed may ship or download **model weights under a different, restrictive
licence**, and this gate will pass it.

The live example is ``surya-ocr``: code Apache-2.0, weights under a Modified
AI Pubs Open RAIL-M licence that is "free for research, personal use, and
startups under $5M funding/revenue". Run through ``evaluate`` it returns
PASS, correctly, because Apache-2.0 is what the distribution declares.

So "the licence gate passed" means *the declared licence is allowlisted* --
not *this dependency is unencumbered*. For anything that carries model
weights, the weights must be checked by hand. No mechanism is offered here
because those licences live on model hubs in no standard metadata field, and
a check that cannot be relied on is worse than an absence somebody knows
about. See ``docs/research/2026-08-26-arabic-and-document-tooling.md`` §3.

Run: ``uv run python tools/license_gate.py``
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
from dataclasses import dataclass

#: Licence identifiers accepted for a dependency of an Apache-2.0 project.
#:
#: Permissive and weak-copyleft only. Every entry is a licence that imposes no
#: obligation on this project's own source. Spellings are listed exhaustively
#: rather than normalised by pattern, because a regex broad enough to catch
#: every permissive spelling is also broad enough to catch ``LGPL`` by
#: accident — and a gate that fails open is the thing being replaced.
ALLOWED_LICENSES: frozenset[str] = frozenset(
    {
        # MIT and variants
        "mit",
        "mit license",
        "mit-0",
        "mit-cmu",
        "expat",
        # BSD and variants
        "bsd",
        "bsd license",
        "0bsd",
        "bsd-2-clause",
        "bsd-3-clause",
        "2-clause bsd license",
        "3-clause bsd license",
        "bsd-2-clause license",
        "bsd-3-clause license",
        # Apache
        "apache-2.0",
        "apache 2.0",
        "apache license 2.0",
        "apache software license",
        "apache-2.0 license",
        # Python / PSF
        "psf-2.0",
        "python software foundation license",
        # Other permissive
        "isc",
        "isc license",
        # University of Illinois/NCSA: BSD-style, OSI-approved. Added by owner
        # decision 2026-10-30 (ADR 0051) for `arch` (SPA/StepM/bootstrap, GARCH).
        "ncsa",
        "university of illinois/ncsa open source license",
        "zlib",
        "cc0-1.0",
        "unlicense",
        "public domain",
        # Weak, file-level copyleft. Imposes obligations on modifications to
        # the dependency's own files, not on code that merely imports it, so
        # it does not reach this project's source. `hypothesis` and `certifi`
        # are both MPL-2.0 and both are used unmodified.
        "mpl-2.0",
        "mozilla public license 2.0 (mpl 2.0)",
        "mozilla public license 2.0",
    }
)

#: Packages whose licence is established by inspection rather than by
#: metadata, with the evidence recorded.
#:
#: This is the *only* way an ``UNKNOWN`` package gets through, and it costs a
#: deliberate edit plus a citation. The point is that somebody had to go and
#: look — which is exactly what the denylist let everyone skip.
VERIFIED_UNKNOWN: dict[str, str] = {
    "peewee": (
        "MIT. Verified from the LICENSE file in the upstream repository "
        "(github.com/coleifer/peewee); the distribution ships no licence "
        "metadata, so pip-licenses reports UNKNOWN. Reaches this project as a "
        "transitive dependency of yfinance."
    ),
}

#: Packages whose metadata is a real statement but not a parseable licence
#: expression, resolved by inspection.
#:
#: Separate from ``VERIFIED_UNKNOWN`` because the situation differs: there the
#: package says nothing, here it says something the parser cannot read. Both
#: require a named package and written evidence, and neither can rescue a
#: package whose reported string contains a forbidden term — the copyleft
#: guard below runs regardless.
VERIFIED_NONSTANDARD: dict[str, str] = {
    "pypdfium2": (
        "Declares 'BSD-3-Clause, Apache-2.0, dependency licenses' on PyPI. The two "
        "named licences are both allowlisted; the trailing phrase is a pointer to the "
        "bundled PDFium third-party notices, not a licence identifier. PDFium itself "
        "is BSD-3-Clause. Reaches this project as a transitive dependency of "
        "pdfplumber (MIT), used to parse EGX report PDFs."
    ),
}

#: Packages offered under a choice of licences ("A OR B"), where the project
#: elects one permissive alternative. Keyed by package name; the value is the
#: exact reported expression (so a changed expression fails again) and the
#: elected licence with the evidence. Owner decision 2026-11-17 (ADR 0056).
ELECTED_ALTERNATIVE: dict[str, tuple[str, str]] = {
    "tld": (
        "MPL-1.1 OR GPL-2.0-only OR LGPL-2.1-or-later",
        "MPL-1.1 elected: file-level copyleft on tld's own files, which are used "
        "unmodified, as with MPL-2.0 above. Reaches this project as a dependency "
        "of scrapling (BSD-3-Clause).",
    ),
}

#: Licences that must never be allowlisted, checked as a guard on the
#: allowlist itself. Without this, a future edit could quietly add "lgpl" to
#: ALLOWED_LICENSES and nothing would object.
FORBIDDEN_SUBSTRINGS: tuple[str, ...] = ("gpl", "sspl", "commons clause", "proprietary")


@dataclass(frozen=True)
class Package:
    name: str
    version: str
    license: str


@dataclass(frozen=True)
class Verdict:
    package: Package
    allowed: bool
    reason: str


def normalize(value: str) -> str:
    return re.sub(r"\s+", " ", value).strip().lower()


def split_expression(expression: str) -> list[str]:
    """Break a compound licence expression into its component identifiers.

    ``pip-licenses`` emits several shapes: ``"Apache-2.0 OR BSD-2-Clause"``,
    ``"BSD-3-Clause AND 0BSD AND MIT AND Zlib AND CC0-1.0"``, and semicolon-
    or comma-separated lists. Every component must be allowed — including the
    alternatives in an ``OR``.

    Commas were missing here until ``pypdfium2`` arrived declaring
    ``"BSD-3-Clause, Apache-2.0, dependency licenses"``: the whole string was
    treated as one unrecognised token. The gate failed closed, which is the
    correct direction to be wrong in, but it failed for the wrong reason.

    Being strict about ``OR`` is deliberate. "One of these is acceptable"
    would require choosing which licence we are relying on, and recording
    that choice somewhere the gate cannot see. Requiring both is stricter
    than necessary and cannot be wrong.
    """
    # Brackets around an OR/AND group are grouping; brackets in a name such as
    # "Mozilla Public License 2.0 (MPL 2.0)" are part of the name.
    expression = re.sub(r"\(([^()]*\s(?:OR|AND)\s[^()]*)\)", r" \1 ", expression,
                        flags=re.IGNORECASE)
    parts = re.split(r"\s+OR\s+|\s+AND\s+|;|,|/", expression, flags=re.IGNORECASE)
    return [normalize(part) for part in parts if normalize(part)]


def check_allowlist_integrity() -> list[str]:
    """Guard the allowlist against itself."""
    problems = []
    for entry in ALLOWED_LICENSES:
        for forbidden in FORBIDDEN_SUBSTRINGS:
            if forbidden in entry:
                problems.append(
                    f"ALLOWED_LICENSES contains {entry!r}, which matches the forbidden "
                    f"substring {forbidden!r}"
                )
    return problems


def evaluate(package: Package) -> Verdict:
    raw = normalize(package.license)

    if raw in {"unknown", "", "none"}:
        justification = VERIFIED_UNKNOWN.get(package.name.lower())
        if justification:
            return Verdict(package, True, f"UNKNOWN metadata, verified: {justification}")
        return Verdict(
            package,
            False,
            "licence metadata is UNKNOWN and the package is not in VERIFIED_UNKNOWN. "
            "Establish the licence from the upstream repository, then record it there "
            "with its evidence. It is not passed by default.",
        )

    elected = ELECTED_ALTERNATIVE.get(package.name.lower())
    if elected is not None and normalize(elected[0]) == raw:
        return Verdict(package, True, "alternative elected: " + elected[1])

    for forbidden in FORBIDDEN_SUBSTRINGS:
        if forbidden in raw:
            return Verdict(
                package,
                False,
                f"reported licence contains the forbidden term {forbidden!r}; no named "
                "exception can clear this",
            )

    components = split_expression(package.license)
    disallowed = [c for c in components if c not in ALLOWED_LICENSES]
    if disallowed and package.name.lower() in VERIFIED_NONSTANDARD:
        return Verdict(
            package,
            True,
            "non-SPDX metadata, verified: " + VERIFIED_NONSTANDARD[package.name.lower()],
        )
    if disallowed:
        return Verdict(
            package,
            False,
            f"licence component(s) not in the allowlist: {', '.join(sorted(disallowed))}",
        )
    return Verdict(package, True, f"allowed: {', '.join(components)}")


def collect() -> list[Package]:
    raw = subprocess.run(
        [sys.executable, "-m", "piplicenses", "--format=json"],
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    return [
        Package(name=row["Name"], version=row["Version"], license=row["License"])
        for row in json.loads(raw)
    ]


def main() -> int:
    integrity = check_allowlist_integrity()
    if integrity:
        print("LICENCE GATE FAILED — the allowlist itself is unsafe:\n")
        for problem in integrity:
            print(f"  - {problem}")
        return 1

    packages = collect()
    verdicts = [evaluate(package) for package in packages]
    rejected = [v for v in verdicts if not v.allowed]

    print(f"Licence gate: {len(packages)} packages, allowlist mode, fail-closed.")

    verified = [v for v in verdicts if "verified" in v.reason]
    for verdict in verified:
        print(f"  NOTE  {verdict.package.name} {verdict.package.version}: {verdict.reason}")

    if rejected:
        print(f"\nFAILED — {len(rejected)} package(s) not permitted:\n")
        for verdict in rejected:
            print(f"  - {verdict.package.name} {verdict.package.version}")
            print(f"      reported licence: {verdict.package.license!r}")
            print(f"      {verdict.reason}")
        return 1

    print(f"\nPASSED — every package resolves to an allowlisted licence.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
