"""Credential resolution and leak prevention.

The leak tests matter more than the resolution tests: a wrong resolution
order is an inconvenience, a leaked API key in a log or a traceback is a
disclosed secret.
"""

import pytest

from core.credentials import (
    REDACTED,
    CredentialNotFound,
    Secret,
    redact,
    resolve_secret,
)

KEY = "sk-live-abcdef1234567890"


class FakeKeyring:
    def __init__(self, stored: dict[tuple[str, str], str] | None = None, broken: bool = False) -> None:
        self.stored = stored or {}
        self.broken = broken

    def get_password(self, service: str, name: str) -> str | None:
        if self.broken:
            raise RuntimeError("keyring backend is locked")
        return self.stored.get((service, name))

    def set_password(self, service: str, name: str, value: str) -> None:
        if self.broken:
            raise RuntimeError("keyring backend is locked")
        self.stored[(service, name)] = value


# ---- resolution order --------------------------------------------------


def test_keyring_is_preferred_over_environment() -> None:
    """The OS holds the secret at rest; the environment is the fallback."""
    keyring = FakeKeyring({("omie", "EODHD_API_KEY"): "from-keyring"})

    secret = resolve_secret(
        "EODHD_API_KEY",
        environ={"EODHD_API_KEY": "from-env"},
        keyring_module=keyring,
    )

    assert secret.reveal() == "from-keyring"


def test_environment_is_used_when_keyring_has_nothing() -> None:
    secret = resolve_secret(
        "EODHD_API_KEY",
        environ={"EODHD_API_KEY": "from-env"},
        keyring_module=FakeKeyring(),
    )

    assert secret.reveal() == "from-env"


def test_a_broken_keyring_falls_through_rather_than_failing() -> None:
    """A locked or misconfigured backend must not block acquisition."""
    secret = resolve_secret(
        "EODHD_API_KEY",
        environ={"EODHD_API_KEY": "from-env"},
        keyring_module=FakeKeyring(broken=True),
    )

    assert secret.reveal() == "from-env"


def test_prompt_is_used_last_and_can_store_to_keyring() -> None:
    keyring = FakeKeyring()

    secret = resolve_secret(
        "EODHD_API_KEY",
        environ={},
        keyring_module=keyring,
        prompt_fn=lambda _: KEY,
        confirm_fn=lambda _: "y",
        is_interactive=True,
    )

    assert secret.reveal() == KEY
    assert keyring.stored[("omie", "EODHD_API_KEY")] == KEY


def test_declining_to_store_still_returns_the_key() -> None:
    keyring = FakeKeyring()

    secret = resolve_secret(
        "EODHD_API_KEY",
        environ={},
        keyring_module=keyring,
        prompt_fn=lambda _: KEY,
        confirm_fn=lambda _: "n",
        is_interactive=True,
    )

    assert secret.reveal() == KEY
    assert keyring.stored == {}


def test_non_interactive_with_no_credential_raises_rather_than_defaulting() -> None:
    """There is no default and no hardcoded fallback -- the failure must be
    loud, not an empty key producing a confusing 401 later."""
    with pytest.raises(CredentialNotFound) as excinfo:
        resolve_secret(
            "EODHD_API_KEY",
            environ={},
            keyring_module=FakeKeyring(),
            is_interactive=False,
        )

    message = str(excinfo.value)
    assert "EODHD_API_KEY" in message
    assert "keyring" in message.lower()


def test_empty_environment_value_is_not_treated_as_a_credential() -> None:
    with pytest.raises(CredentialNotFound):
        resolve_secret(
            "EODHD_API_KEY",
            environ={"EODHD_API_KEY": ""},
            keyring_module=FakeKeyring(),
            is_interactive=False,
        )


# ---- leak prevention ---------------------------------------------------


def test_secret_never_prints_its_value() -> None:
    secret = Secret(KEY)

    assert KEY not in repr(secret)
    assert KEY not in str(secret)
    assert KEY not in f"{secret}"
    assert KEY not in "{}".format(secret)  # noqa: UP032 -- exercising __format__
    assert REDACTED in repr(secret)


def test_secret_does_not_leak_through_an_f_string_in_an_exception() -> None:
    """The realistic accident: someone writes f"failed with {key}"."""
    secret = Secret(KEY)

    error = RuntimeError(f"request failed with {secret}")

    assert KEY not in str(error)


def test_redact_scrubs_the_value_from_arbitrary_text() -> None:
    """Vendor APIs that take the key as a query parameter put it into
    response.url, which lands verbatim in raise_for_status messages."""
    url = f"https://eodhd.com/api/eod/COMI.EGX?api_token={KEY}&fmt=json"

    scrubbed = redact(f"404 Client Error for url: {url}", Secret(KEY))

    assert KEY not in scrubbed
    assert REDACTED in scrubbed
    assert "COMI.EGX" in scrubbed, "redaction should not destroy the diagnostic context"


def test_redact_accepts_a_plain_string_and_tolerates_none() -> None:
    assert KEY not in redact(f"token={KEY}", KEY)
    assert redact("no secret here", None) == "no secret here"


def test_empty_secret_is_refused() -> None:
    """An empty Secret would redact nothing and mask a resolution failure."""
    with pytest.raises(ValueError):
        Secret("")
