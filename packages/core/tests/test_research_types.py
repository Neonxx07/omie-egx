

# ---- the reason/alternatives rule (ADR 0034) --------------------------


def test_the_four_reasons_partition_what_would_unblock_a_section() -> None:
    """The rule that keeps data and method from entangling again. Each reason
    answers one question -- what would unblock this? -- and the four answers
    are code, data, nothing obtainable, and nothing-because-it-is-not-a-gap."""
    from core.research import UnavailableReason

    assert {r.value for r in UnavailableReason} == {
        "not_applicable",
        "engine_not_built",
        "data_unavailable",
        "methodologically_blocked",
    }


def test_rejected_alternatives_default_to_empty_rather_than_none() -> None:
    """Most sections have no closed doors to report, and a renderer should not
    have to distinguish "none" from "not set"."""
    from core.research import Unavailable, UnavailableReason

    section = Unavailable(
        reason=UnavailableReason.ENGINE_NOT_BUILT, explanation="x", blocked_by="y"
    )

    assert section.rejected_alternatives == ()


def test_a_rejected_alternative_requires_all_three_parts() -> None:
    """Name, reason and evidence are each load-bearing: recognise the idea,
    learn why it fails, check the claim."""
    import pytest

    from core.research import RejectedAlternative

    with pytest.raises(TypeError):
        RejectedAlternative(name="x", why_rejected="y")  # type: ignore[call-arg]

    alternative = RejectedAlternative(name="x", why_rejected="y", evidence="z")
    assert (alternative.name, alternative.why_rejected, alternative.evidence) == ("x", "y", "z")
