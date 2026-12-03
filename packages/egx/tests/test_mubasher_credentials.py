"""Mubasher credential handling: stored, found, forgotten — never leaked.

Every test injects a fake keyring. Nothing here touches the real OS keyring,
reads the real environment, or needs a Mubasher account, so CI never has to
hold a credential — which is the requirement that makes the rest of the
provider work possible.
"""

from __future__ import annotations

import pytest

from core.credentials import KEYRING_SERVICE, CredentialNotFound, Secret
from egxdata import mubasher_credentials as creds

USER = "operator@example.com"
PASS = "a-password-that-must-never-be-printed"


class FakeKeyring:
    """The subset of the keyring API this module uses."""

    def __init__(self, initial: dict[tuple[str, str], str] | None = None) -> None:
        self.store: dict[tuple[str, str], str] = dict(initial or {})
        self.deleted: list[str] = []

    def get_password(self, service: str, name: str) -> str | None:
        return self.store.get((service, name))

    def set_password(self, service: str, name: str, value: str) -> None:
        self.store[(service, name)] = value

    def delete_password(self, service: str, name: str) -> None:
        del self.store[(service, name)]
        self.deleted.append(name)


class BrokenKeyring(FakeKeyring):
    """A locked or misconfigured keyring raises rather than returning None."""

    def get_password(self, service: str, name: str) -> str | None:
        raise RuntimeError("keyring is locked")


# --------------------------------------------------------------------- store


def test_store_writes_both_under_the_project_service() -> None:
    kr = FakeKeyring()
    creds.store(USER, PASS, keyring_module=kr)
    assert kr.store[(KEYRING_SERVICE, creds.USERNAME_KEY)] == USER
    assert kr.store[(KEYRING_SERVICE, creds.PASSWORD_KEY)] == PASS


def test_store_uses_the_existing_service_name_not_a_new_one() -> None:
    """No second secrets system: the same keyring service as every other
    credential in the project."""
    kr = FakeKeyring()
    creds.store(USER, PASS, keyring_module=kr)
    assert {service for service, _ in kr.store} == {KEYRING_SERVICE}
    assert KEYRING_SERVICE == "omie"


def test_store_strips_whitespace_from_the_username_only() -> None:
    kr = FakeKeyring()
    creds.store("  " + USER + "  ", " " + PASS + " ", keyring_module=kr)
    assert kr.store[(KEYRING_SERVICE, creds.USERNAME_KEY)] == USER
    # A password may legitimately begin or end with a space.
    assert kr.store[(KEYRING_SERVICE, creds.PASSWORD_KEY)] == " " + PASS + " "


@pytest.mark.parametrize("username,password", [("", PASS), ("   ", PASS), (USER, "")])
def test_store_refuses_empty_input(username: str, password: str) -> None:
    kr = FakeKeyring()
    with pytest.raises(ValueError):
        creds.store(username, password, keyring_module=kr)
    assert kr.store == {}


def test_store_without_a_backend_raises_rather_than_falling_back_to_a_file(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The failure mode that must never appear: silently writing a password
    somewhere less protected because the keyring was unavailable.

    ``keyring_module=None`` means "auto-detect", which on a developer machine
    finds the real keyring — so the no-backend case is forced here.
    """
    monkeypatch.setattr(creds, "_keyring", lambda module=None: None)
    with pytest.raises(CredentialNotFound) as caught:
        creds.store(USER, PASS)
    assert "cannot be stored" in str(caught.value)


# ---------------------------------------------------------------------- load


def test_load_prefers_the_keyring() -> None:
    kr = FakeKeyring(
        {
            (KEYRING_SERVICE, creds.USERNAME_KEY): USER,
            (KEYRING_SERVICE, creds.PASSWORD_KEY): PASS,
        }
    )
    username, password = creds.load(keyring_module=kr, environ={creds.USERNAME_KEY: "other"})
    assert isinstance(username, Secret) and isinstance(password, Secret)
    assert username.reveal() == USER
    assert password.reveal() == PASS


def test_load_falls_back_to_the_environment() -> None:
    username, password = creds.load(
        keyring_module=FakeKeyring(),
        environ={creds.USERNAME_KEY: USER, creds.PASSWORD_KEY: PASS},
    )
    assert username.reveal() == USER
    assert password.reveal() == PASS


def test_load_survives_a_locked_keyring_by_using_the_environment() -> None:
    username, password = creds.load(
        keyring_module=BrokenKeyring(),
        environ={creds.USERNAME_KEY: USER, creds.PASSWORD_KEY: PASS},
    )
    assert username.reveal() == USER


def test_load_raises_when_absent_and_names_the_command() -> None:
    with pytest.raises(CredentialNotFound) as caught:
        creds.load(keyring_module=FakeKeyring(), environ={})
    message = str(caught.value)
    assert "omie-data mubasher login" in message
    assert "never read from a file" in message


def test_load_never_prompts() -> None:
    """A browser run is unattended. A hanging password prompt is worse than a
    clean failure, so ``load`` must not have a prompting path at all."""
    import inspect

    source = inspect.getsource(creds.load)
    # Strip the docstring: it *describes* not prompting, so it naturally
    # contains the word. Only executable lines are of interest.
    body = source.split('"""')[-1]
    for forbidden in ("input(", "getpass", "getpass("):
        assert forbidden not in body, f"load() must not call {forbidden}"


def test_a_missing_password_is_not_papered_over_by_a_present_username() -> None:
    with pytest.raises(CredentialNotFound) as caught:
        creds.load(keyring_module=FakeKeyring(), environ={creds.USERNAME_KEY: USER})
    assert creds.PASSWORD_KEY in str(caught.value)


# -------------------------------------------------------------------- status


def test_status_reports_location_and_never_the_value() -> None:
    kr = FakeKeyring(
        {
            (KEYRING_SERVICE, creds.USERNAME_KEY): USER,
            (KEYRING_SERVICE, creds.PASSWORD_KEY): PASS,
        }
    )
    rows = creds.status(keyring_module=kr, environ={})
    rendered = " ".join(row.describe() for row in rows)
    assert USER not in rendered
    assert PASS not in rendered
    assert rendered.count("keyring") == 2
    assert all(row.found for row in rows)


def test_status_distinguishes_keyring_from_environment_from_absent() -> None:
    kr = FakeKeyring({(KEYRING_SERVICE, creds.USERNAME_KEY): USER})
    rows = {row.key: row for row in creds.status(keyring_module=kr, environ={})}
    assert rows[creds.USERNAME_KEY].source == "keyring"
    assert rows[creds.PASSWORD_KEY].source == "absent"

    rows = {
        row.key: row
        for row in creds.status(keyring_module=kr, environ={creds.PASSWORD_KEY: PASS})
    }
    assert rows[creds.PASSWORD_KEY].source == "environment"


def test_status_does_not_raise_on_a_locked_keyring() -> None:
    rows = creds.status(keyring_module=BrokenKeyring(), environ={})
    assert all(row.source == "absent" for row in rows)


# -------------------------------------------------------------------- forget


def test_forget_removes_both_and_reports_what_it_removed() -> None:
    kr = FakeKeyring(
        {
            (KEYRING_SERVICE, creds.USERNAME_KEY): USER,
            (KEYRING_SERVICE, creds.PASSWORD_KEY): PASS,
        }
    )
    removed = creds.forget(keyring_module=kr)
    assert set(removed) == {creds.USERNAME_KEY, creds.PASSWORD_KEY}
    assert kr.store == {}


def test_forget_is_idempotent() -> None:
    kr = FakeKeyring()
    assert creds.forget(keyring_module=kr) == []


# ------------------------------------------------------------ prompt flow


def test_prompt_and_store_requires_matching_passwords() -> None:
    kr = FakeKeyring()
    answers = iter([PASS, "a-different-password"])
    with pytest.raises(ValueError, match="do not match"):
        creds.prompt_and_store(
            keyring_module=kr,
            input_fn=lambda _: USER,
            getpass_fn=lambda _: next(answers),
        )
    assert kr.store == {}, "nothing may be stored when the confirmation fails"


def test_prompt_and_store_writes_both_on_success() -> None:
    kr = FakeKeyring()
    rows = creds.prompt_and_store(
        keyring_module=kr,
        input_fn=lambda _: USER,
        getpass_fn=lambda _: PASS,
    )
    assert kr.store[(KEYRING_SERVICE, creds.PASSWORD_KEY)] == PASS
    assert all(row.found for row in rows)
    rendered = " ".join(row.describe() for row in rows)
    assert PASS not in rendered


def test_prompt_and_store_refuses_an_empty_entry() -> None:
    kr = FakeKeyring()
    with pytest.raises(ValueError):
        creds.prompt_and_store(
            keyring_module=kr, input_fn=lambda _: "", getpass_fn=lambda _: PASS
        )
    assert kr.store == {}


def test_password_is_read_with_a_hidden_prompt_not_input() -> None:
    """The password must come from ``getpass_fn``; using ``input`` would echo
    it to the terminal and into the scrollback."""
    seen: list[str] = []
    creds.prompt_and_store(
        keyring_module=FakeKeyring(),
        input_fn=lambda prompt: (seen.append("input"), USER)[1],
        getpass_fn=lambda prompt: (seen.append("getpass"), PASS)[1],
    )
    assert seen == ["input", "getpass", "getpass"], "password and confirmation must be hidden"
