"""Credential resolution for data vendors.

`docs/BRIEF.md` §3: "Users supply their own credentials and run acquisition
locally." This is how they supply them.

Resolution order, first hit wins:

1. **OS keyring** — Windows Credential Manager, macOS Keychain, or Secret
   Service on Linux. Preferred, because the operating system holds the
   secret at rest and unlocks it with the user's login. This is the only
   option here that provides real at-rest protection.
2. **Environment variable** — for CI and containers, where no keyring exists.
3. **Interactive prompt** — hidden input via ``getpass``, offering to store
   the entered key in the keyring so it is asked for once.

There is **no default and no hardcoded fallback**. A missing credential
raises; it never silently degrades to an empty string that produces a
confusing 401 later.

### On encrypted .env files

Do not add one. Encrypting a local ``.env`` requires the decryption secret
to live on the same machine as the ciphertext, which is ceremony rather than
protection — an attacker with the file has the key. The OS keyring exists
precisely to solve this, backed by the user's login credentials and, on
macOS and Windows, hardware-backed storage. ``.env`` is gitignored as a
backstop against accidents, not endorsed as a mechanism.

### Leak prevention

Secrets are wrapped in ``Secret``, whose ``repr`` and ``str`` are redacted,
so a stray log line, traceback frame or debugger print cannot expose the
value. ``redact`` scrubs a secret out of text before it is raised or logged
— vendor APIs that take the key as a query parameter would otherwise leak it
through exception messages and ``response.url``.
"""

import getpass
import os
import sys
from typing import Any, Callable, Mapping

KEYRING_SERVICE = "omie"

REDACTED = "***REDACTED***"


class CredentialNotFound(Exception):
    """Raised when a credential cannot be resolved from any source.

    The message names the credential and how to supply it, and never
    contains a value.
    """


class Secret:
    """A string that refuses to print itself.

    Not a dataclass on purpose: a dataclass would generate a ``repr``
    exposing the field, and ``dataclasses.asdict`` would happily serialise it
    into a log or the experiment log.
    """

    __slots__ = ("_value",)

    def __init__(self, value: str) -> None:
        if not value:
            raise ValueError("refusing to construct an empty Secret")
        self._value = value

    def reveal(self) -> str:
        """The only way to read the value. Deliberately noisy at call sites,
        so that every place a secret escapes is greppable."""
        return self._value

    def __repr__(self) -> str:
        return f"Secret({REDACTED})"

    def __str__(self) -> str:
        return REDACTED

    def __format__(self, spec: str) -> str:
        return REDACTED

    def __eq__(self, other: object) -> bool:
        return isinstance(other, Secret) and self._value == other._value

    def __hash__(self) -> int:
        return hash(self._value)


def redact(text: str, secret: Secret | str | None) -> str:
    """Replace every occurrence of ``secret`` in ``text``.

    Used before raising or logging anything derived from a request that
    carried a credential — vendor APIs taking the key as a query parameter
    put it into ``response.url``, which lands in ``raise_for_status``
    messages verbatim.
    """
    if secret is None:
        return text
    value = secret.reveal() if isinstance(secret, Secret) else secret
    if not value:
        return text
    return text.replace(value, REDACTED)


def _from_keyring(name: str, keyring_module: Any) -> Secret | None:
    try:
        stored = keyring_module.get_password(KEYRING_SERVICE, name)
    except Exception:
        # A locked, misconfigured or absent backend is not an error: fall
        # through to the next source rather than blocking acquisition.
        return None
    return Secret(stored) if stored else None


def _store_in_keyring(name: str, secret: Secret, keyring_module: Any) -> bool:
    try:
        keyring_module.set_password(KEYRING_SERVICE, name, secret.reveal())
        return True
    except Exception:
        return False


def resolve_secret(
    name: str,
    *,
    allow_prompt: bool = True,
    environ: Mapping[str, str] | None = None,
    keyring_module: Any | None = None,
    prompt_fn: Callable[[str], str] | None = None,
    confirm_fn: Callable[[str], str] | None = None,
    is_interactive: bool | None = None,
) -> Secret:
    """Resolve ``name`` (e.g. ``EODHD_API_KEY``) from keyring, environment,
    then an interactive prompt.

    Every collaborator is injectable so the resolution order can be tested
    without a real keyring, a real environment, or a terminal.
    """
    if keyring_module is None:
        try:
            import keyring as keyring_module_import

            keyring_module = keyring_module_import
        except ImportError:
            keyring_module = None

    # 1. OS keyring
    if keyring_module is not None:
        found = _from_keyring(name, keyring_module)
        if found is not None:
            return found

    # 2. Environment
    env = os.environ if environ is None else environ
    from_env = env.get(name)
    if from_env:
        return Secret(from_env)

    # 3. Interactive prompt
    interactive = sys.stdin.isatty() if is_interactive is None else is_interactive
    if allow_prompt and interactive:
        prompt = prompt_fn or getpass.getpass
        entered = prompt(f"{name} (input hidden): ").strip()
        if entered:
            secret = Secret(entered)
            if keyring_module is not None:
                confirm = confirm_fn or input
                answer = confirm(f"Store {name} in your OS keyring for next time? [y/N] ").strip().lower()
                if answer.startswith("y"):
                    _store_in_keyring(name, secret, keyring_module)
            return secret

    raise CredentialNotFound(
        f"{name} is not set. Supply it in one of these ways, in order of preference:\n"
        f"  1. OS keyring:  python -c \"import keyring; keyring.set_password('{KEYRING_SERVICE}', "
        f"'{name}', '<your key>')\"\n"
        f"  2. Environment: export {name}=<your key>\n"
        f"  3. Run interactively and enter it when prompted.\n"
        "No key is stored in this repository, and there is no default."
    )
