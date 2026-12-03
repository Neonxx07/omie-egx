"""Mubasher account credentials, stored in the OS keyring.

**This adds no second secrets system.** It is a thin, Mubasher-shaped face
over ``core.credentials``: the same ``Secret`` wrapper, the same
``KEYRING_SERVICE``, the same keyring → environment → prompt order. The only
thing here that does not already exist is a *writing* path — ``resolve_secret``
can store what it prompted for, but there was no way to set a credential
deliberately, and telling an operator to run a ``python -c "import keyring..."``
one-liner puts their password in shell history.

**What "encrypted" means, precisely.** On macOS these land in the login
Keychain, which is encrypted at rest and unlocked by the user's login session.
That is real protection against someone reading the disk, and no protection at
all against a process running as the same user while the session is unlocked.
It is not a separate passphrase-protected vault, and this module does not
pretend otherwise.

Nothing here ever prints, logs or returns a raw value. ``Secret.reveal()`` is
the only way out, and it is deliberately noisy at call sites.
"""

from __future__ import annotations

import getpass
import os
from dataclasses import dataclass
from typing import Any, Callable

from core.credentials import KEYRING_SERVICE, CredentialNotFound, Secret

USERNAME_KEY = "MUBASHER_USERNAME"
PASSWORD_KEY = "MUBASHER_PASSWORD"


def _keyring(module: Any | None = None) -> Any | None:
    if module is not None:
        return module
    try:
        import keyring as imported

        return imported
    except ImportError:
        return None


@dataclass(frozen=True)
class CredentialSource:
    """Where one credential was found — never what it is."""

    key: str
    found: bool
    source: str
    """``keyring``, ``environment``, or ``absent``."""

    def describe(self) -> str:
        return f"{self.key:<20} {'set' if self.found else 'NOT SET':<8} {self.source}"


def _lookup(key: str, keyring_module: Any | None, environ: dict[str, str]) -> CredentialSource:
    if keyring_module is not None:
        try:
            if keyring_module.get_password(KEYRING_SERVICE, key):
                return CredentialSource(key, True, "keyring")
        except Exception:  # noqa: BLE001 - a locked or absent keyring is not an error
            pass
    if environ.get(key):
        return CredentialSource(key, True, "environment")
    return CredentialSource(key, False, "absent")


def status(
    *,
    keyring_module: Any | None = None,
    environ: dict[str, str] | None = None,
) -> list[CredentialSource]:
    """Which credentials exist and where they came from. Values never leave."""
    km = _keyring(keyring_module)
    env = dict(os.environ if environ is None else environ)
    return [_lookup(USERNAME_KEY, km, env), _lookup(PASSWORD_KEY, km, env)]


def store(
    username: str,
    password: str,
    *,
    keyring_module: Any | None = None,
) -> None:
    """Write both credentials to the OS keyring."""
    km = _keyring(keyring_module)
    if km is None:
        raise CredentialNotFound(
            "no keyring backend is available, so credentials cannot be stored "
            "encrypted. Install the `keyring` package, or set "
            f"{USERNAME_KEY} and {PASSWORD_KEY} in the environment for this "
            "session only."
        )
    if not username.strip() or not password:
        raise ValueError("refusing to store an empty username or password")
    km.set_password(KEYRING_SERVICE, USERNAME_KEY, username.strip())
    km.set_password(KEYRING_SERVICE, PASSWORD_KEY, password)


def forget(*, keyring_module: Any | None = None) -> list[str]:
    """Delete both from the keyring. Returns the keys actually removed."""
    km = _keyring(keyring_module)
    if km is None:
        return []
    removed: list[str] = []
    for key in (USERNAME_KEY, PASSWORD_KEY):
        try:
            if km.get_password(KEYRING_SERVICE, key):
                km.delete_password(KEYRING_SERVICE, key)
                removed.append(key)
        except Exception:  # noqa: BLE001 - already gone is the desired state
            continue
    return removed


def load(
    *,
    keyring_module: Any | None = None,
    environ: dict[str, str] | None = None,
) -> tuple[Secret, Secret]:
    """``(username, password)``, from the keyring or the environment.

    **Never prompts.** A collector runs unattended; a hanging password prompt
    in a browser automation run is worse than a clean failure. Use
    ``omie-data mubasher login`` to set them deliberately.
    """
    km = _keyring(keyring_module)
    env = dict(os.environ if environ is None else environ)

    def one(key: str) -> Secret:
        if km is not None:
            try:
                stored = km.get_password(KEYRING_SERVICE, key)
            except Exception:  # noqa: BLE001
                stored = None
            if stored:
                return Secret(stored)
        from_env = env.get(key)
        if from_env:
            return Secret(from_env)
        raise CredentialNotFound(
            f"{key} is not set. Run `omie-data mubasher login` to store it in "
            "your OS keyring, or export it for this session only. It is never "
            "read from a file in this repository."
        )

    return one(USERNAME_KEY), one(PASSWORD_KEY)


def prompt_and_store(
    *,
    keyring_module: Any | None = None,
    input_fn: Callable[[str], str] | None = None,
    getpass_fn: Callable[[str], str] | None = None,
) -> list[CredentialSource]:
    """Ask for both at a terminal and store them. The password is never echoed."""
    ask = input_fn or input
    hidden = getpass_fn or getpass.getpass

    username = ask("Mubasher username or email: ").strip()
    if not username:
        raise ValueError("no username entered")
    password = hidden("Mubasher password (input hidden): ")
    if not password:
        raise ValueError("no password entered")
    again = hidden("Repeat password: ")
    if password != again:
        raise ValueError("the two passwords do not match; nothing was stored")

    store(username, password, keyring_module=keyring_module)
    # Deliberately drop the locals; the keyring is the only copy from here.
    del password, again
    return status(keyring_module=keyring_module)
