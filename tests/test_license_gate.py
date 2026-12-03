"""The licence gate must fail closed.

A gate that cannot be shown to reject things is decoration. These tests hold
the packages fixed and vary only the reported licence, so each one isolates a
single way the previous denylist let something through.
"""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))

from license_gate import (  # noqa: E402
    ALLOWED_LICENSES,
    FORBIDDEN_SUBSTRINGS,
    VERIFIED_UNKNOWN,
    Package,
    check_allowlist_integrity,
    evaluate,
    split_expression,
)


def package(license: str, name: str = "somepkg") -> Package:
    return Package(name=name, version="1.0.0", license=license)


# ---- the two ways the denylist failed open ----------------------------


def test_unknown_metadata_fails_rather_than_passing() -> None:
    """The concrete hole. `pip-licenses --fail-on="GPL;AGPL"` PASSED a package
    reporting UNKNOWN, because UNKNOWN is not the string GPL. The gate
    reported success on terms it had not established."""
    verdict = evaluate(package("UNKNOWN"))

    assert verdict.allowed is False
    assert "UNKNOWN" in verdict.reason


@pytest.mark.parametrize("spelling", [
    "GPL-3.0-only",
    "GNU General Public License v3 (GPLv3)",
    "GPLv3+",
    "AGPL-3.0",
    "LGPL-2.1-or-later",
    "GNU Lesser General Public License v3",
])
def test_every_copyleft_spelling_is_rejected(spelling: str) -> None:
    """The second hole: the denylist enumerated `GPL v3` and `AGPL v3`, and
    none of these strings is either of those. An allowlist does not need to
    predict the spelling."""
    assert evaluate(package(spelling)).allowed is False


def test_an_unrecognised_permissive_licence_also_fails() -> None:
    """Fail-closed cuts both ways, and that is the intended cost. A genuinely
    fine licence nobody has listed yet fails the build until somebody adds
    it. Noisy and safe beats quiet and unvetted."""
    assert evaluate(package("Some-New-Permissive-1.0")).allowed is False


# ---- peewee, explicitly ------------------------------------------------


def test_peewee_is_allowlisted_by_name_with_recorded_evidence() -> None:
    """peewee is MIT, verified from its repository LICENSE, but ships no
    metadata. It passes because somebody looked and wrote down what they
    found — not because UNKNOWN is tolerated."""
    verdict = evaluate(package("UNKNOWN", name="peewee"))

    assert verdict.allowed is True
    assert "MIT" in verdict.reason
    justification = VERIFIED_UNKNOWN["peewee"]
    assert "LICENSE" in justification, "the evidence, not just the conclusion"
    assert "yfinance" in justification, "how it arrives here"


def test_the_peewee_exception_does_not_generalise_to_other_packages() -> None:
    """A named exception must stay named. If UNKNOWN started passing for
    anything once peewee was listed, the gate would be back to fail-open."""
    assert evaluate(package("UNKNOWN", name="peewee")).allowed is True
    assert evaluate(package("UNKNOWN", name="something-else")).allowed is False


def test_a_verified_package_is_still_judged_on_a_real_licence_string() -> None:
    """Being in VERIFIED_UNKNOWN excuses missing metadata, not a copyleft
    licence that is actually reported."""
    assert evaluate(package("GPL-3.0-only", name="peewee")).allowed is False


# ---- compound expressions ---------------------------------------------


def test_compound_expressions_require_every_component() -> None:
    """numpy reports five licences in one string. All of them must be
    allowlisted, or the package is not cleared."""
    assert evaluate(package("BSD-3-Clause AND 0BSD AND MIT AND Zlib AND CC0-1.0")).allowed
    assert evaluate(package("MIT AND GPL-3.0-only")).allowed is False


def test_an_or_expression_is_treated_strictly() -> None:
    """"Either licence applies" would mean choosing one and recording the
    choice where the gate cannot see it. Requiring both is stricter than
    necessary and cannot be wrong."""
    assert evaluate(package("Apache-2.0 OR BSD-2-Clause")).allowed is True
    assert evaluate(package("MIT OR GPL-3.0-only")).allowed is False


def test_expression_splitting_handles_the_real_separators() -> None:
    assert split_expression("Apache Software License; BSD License") == [
        "apache software license",
        "bsd license",
    ]
    assert split_expression("Apache-2.0 OR BSD-2-Clause") == ["apache-2.0", "bsd-2-clause"]


def test_licence_matching_ignores_case_and_spacing() -> None:
    assert evaluate(package("  mit   LICENSE ")).allowed is True


# ---- the allowlist guards itself --------------------------------------


def test_the_allowlist_contains_no_copyleft_entry() -> None:
    """Without this, a future edit could add "lgpl" to the allowlist and
    every other test here would still pass."""
    assert check_allowlist_integrity() == []
    for entry in ALLOWED_LICENSES:
        for forbidden in FORBIDDEN_SUBSTRINGS:
            assert forbidden not in entry, f"{entry!r} contains {forbidden!r}"


def test_mpl_is_allowed_deliberately_and_gpl_is_not() -> None:
    """MPL-2.0 is file-level copyleft and does not reach code that imports it;
    hypothesis and certifi are both MPL-2.0. The GPL family does reach it."""
    assert evaluate(package("MPL-2.0")).allowed is True
    assert evaluate(package("GPL-2.0")).allowed is False


# ---- non-SPDX metadata (ADR 0035) -------------------------------------


def test_a_comma_separated_expression_is_split() -> None:
    """Missing until pypdfium2 arrived declaring a comma-separated list. The
    gate failed closed -- the right direction -- but for the wrong reason."""
    assert split_expression("BSD-3-Clause, Apache-2.0") == ["bsd-3-clause", "apache-2.0"]
    assert evaluate(package("BSD-3-Clause, Apache-2.0")).allowed is True


def test_pypdfium2_is_cleared_by_name_with_recorded_evidence() -> None:
    from license_gate import VERIFIED_NONSTANDARD

    verdict = evaluate(
        package("BSD-3-Clause, Apache-2.0, dependency licenses", name="pypdfium2")
    )

    assert verdict.allowed is True
    justification = VERIFIED_NONSTANDARD["pypdfium2"]
    assert "PDFium" in justification, "the evidence, not just the conclusion"
    assert "pdfplumber" in justification, "how it arrives here"


def test_the_nonstandard_exception_does_not_generalise() -> None:
    assert evaluate(package("Weird-Nonsense, dependency licenses")).allowed is False


def test_no_named_exception_can_clear_a_copyleft_string() -> None:
    """The guarantee that makes named exceptions safe: the forbidden-term
    check runs first and no entry can bypass it."""
    assert evaluate(package("BSD-3-Clause, GPL-3.0-only", name="pypdfium2")).allowed is False
    assert evaluate(package("UNKNOWN, LGPL-2.1", name="peewee")).allowed is False


def test_tld_passes_only_with_its_exact_elected_expression() -> None:
    expression = "MPL-1.1 OR GPL-2.0-only OR LGPL-2.1-or-later"
    assert evaluate(Package("tld", "0.13.2", expression)).allowed
    assert not evaluate(Package("tld", "0.14", "GPL-2.0-only")).allowed, "a changed expression fails again"
    assert not evaluate(Package("other", "1", expression)).allowed, "the election is per package"


def test_grouping_brackets_are_not_part_of_a_licence_name() -> None:
    assert split_expression("MPL-2.0 AND (Apache-2.0 OR MIT)") == ["mpl-2.0", "apache-2.0", "mit"]


def test_brackets_inside_a_licence_name_are_kept() -> None:
    assert split_expression("Mozilla Public License 2.0 (MPL 2.0)") == ["mozilla public license 2.0 (mpl 2.0)"]
