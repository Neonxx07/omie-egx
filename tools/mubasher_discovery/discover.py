"""Controlled Mubasher discovery for a handful of EGX companies.

Answers one question with evidence: **how does the browser obtain a periodic
financial statement, and what does it contain?** It is not a crawler. It
visits one page per company, reads the period selector, changes the selection,
and records what the browser did.

Boundaries, enforced in code rather than in a comment:

* **First-party only.** Requests to hosts outside ``_FIRST_PARTY`` are counted
  and discarded, so advertising and cookie-sync traffic can never be mistaken
  for a data source.
* **Nothing that authenticates anybody is written.** Request and response
  headers are dropped wholesale; only the fields in ``_SAFE_REQUEST_FIELDS``
  survive. There is no cookie, no ``Authorization``, no storage state, and no
  profile directory — the context is ephemeral and discarded on exit.
* **Serial and paced.** One company at a time, with a delay between actions.

Anonymous by default. ``--authenticated`` signs in with the credentials held
in the OS keyring (``omie-data mubasher login`` puts them there); an OTP step
pauses for the operator. ``--manual-login`` opens a window and lets the
operator do the whole login by hand instead. A CAPTCHA or bot challenge at
login is logged and the run goes on without a login.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

sys.path.insert(0, str(Path(__file__).parent))
from extract_statement import NotFound, extract, line_items  # noqa: E402

# The project's own credential store. No second secrets system, and no
# credential is ever read from a file in this repository.
_REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_REPO / "packages" / "egx" / "src"))
sys.path.insert(0, str(_REPO / "packages" / "core" / "src"))
from core.credentials import CredentialNotFound, Secret, redact  # noqa: E402
from egxdata import mubasher_credentials as creds  # noqa: E402

BASE = "https://english.mubasher.info"
LOGIN_URL = "https://community-en.mubasher.info/login?country=eg"

#: The real login form: Angular 17, reactive-forms control names.
_EMAIL_FIELD = 'input[formcontrolname="email"]'
_PASSWORD_FIELD = 'input[formcontrolname="password"]'
_SUBMIT = 'button[type="submit"]'

#: Anything matching these is a challenge page; it is logged as ``blocked``.
_CHALLENGE_MARKERS = (
    "captcha",
    "recaptcha",
    "hcaptcha",
    "turnstile",
    "cf-challenge",
    "are you a robot",
)

#: Hosts whose traffic is data. Everything else is noise and is dropped.
_FIRST_PARTY = (
    "english.mubasher.info",
    "www.mubasher.info",
    "api-community.mubasher.info",
    "resources-community.mubasher.info",
    "community-en.mubasher.info",
    "data.feedgfm.com",
    "static.mubasher.info",
)

#: The only request fields ever written to disk.
_SAFE_REQUEST_FIELDS = ("method", "url", "resource_type", "status", "content_type")

#: Substrings that must never appear in a saved artifact.
_FORBIDDEN = (
    "cookie",
    "authorization",
    "set-cookie",
    "password",
    "otp",
    "access_token",
    "refresh_token",
    "sessionid",
    "jsessionid",
)


def _first_party(url: str) -> bool:
    try:
        host = (urlparse(url).hostname or "").lower()
    except ValueError:
        return False
    return any(host == h or host.endswith("." + h) for h in _FIRST_PARTY)


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def assert_clean(payload: object, where: str) -> None:
    """Refuse to write anything carrying a credential-shaped key.

    A last line of defence, not the first: the capture already drops headers.
    This catches a future edit that stops doing so.
    """
    blob = json.dumps(payload, ensure_ascii=False, default=str).lower()
    for needle in _FORBIDDEN:
        if needle in blob:
            raise RuntimeError(
                f"refusing to write {where}: it contains {needle!r}. "
                "Discovery artifacts never carry credentials or session state."
            )


async def sign_in(page: Any, username: Secret, password: Secret) -> dict:
    """Log in through the ordinary form, then report what happened.

    Types the operator's own credentials into Mubasher's own login form. That
    is normal use of an account. If a CAPTCHA or bot challenge appears, this
    returns ``blocked`` and the run goes on without a login.
    """
    outcome: dict[str, Any] = {"attempted_at": _now()}
    await page.goto(LOGIN_URL, wait_until="domcontentloaded", timeout=90_000)
    try:
        await page.wait_for_selector(_EMAIL_FIELD, timeout=45_000)
    except Exception as error:  # noqa: BLE001
        outcome["result"] = "no_login_form"
        outcome["detail"] = f"{type(error).__name__}"
        return outcome

    body = (await page.content()).lower()
    hit = [m for m in _CHALLENGE_MARKERS if m in body]
    if hit:
        outcome["result"] = "blocked"
        outcome["detail"] = f"challenge present on the login page: {hit}"
        return outcome

    # The login page is Angular SSG: the server-rendered markup is replaced
    # when the app hydrates, and anything typed before that is discarded.
    # ``fill`` also fails to register with the reactive form, and a direct
    # click is intercepted by the Material floating-label overlay — so focus
    # the control and type real keys, retrying until the value sticks.
    typed = False
    for _ in range(6):
        await asyncio.sleep(3)
        await page.locator(_EMAIL_FIELD).focus()
        await page.locator(_EMAIL_FIELD).press_sequentially(username.reveal(), delay=25)
        if len(await page.input_value(_EMAIL_FIELD)) == len(username.reveal()):
            typed = True
            break
        await page.fill(_EMAIL_FIELD, "")
    if not typed:
        outcome["result"] = "form_not_interactive"
        outcome["detail"] = "the email field never accepted input; the page may not have hydrated"
        return outcome

    await page.locator(_PASSWORD_FIELD).focus()
    await page.locator(_PASSWORD_FIELD).press_sequentially(password.reveal(), delay=25)
    await page.locator(_PASSWORD_FIELD).blur()
    await asyncio.sleep(1)

    # Both controls must be valid, or the button does nothing and we would
    # record a "failed login" that never actually reached Mubasher.
    email_class = await page.get_attribute(_EMAIL_FIELD, "class") or ""
    pw_class = await page.get_attribute(_PASSWORD_FIELD, "class") or ""
    outcome["form_valid"] = "ng-valid" in email_class and "ng-valid" in pw_class
    if not outcome["form_valid"]:
        outcome["result"] = "form_invalid"
        outcome["detail"] = "the form did not validate; nothing was submitted"
        return outcome

    await page.click(_SUBMIT)
    await asyncio.sleep(8)

    body = (await page.content()).lower()
    hit = [m for m in _CHALLENGE_MARKERS if m in body]
    if hit:
        outcome["result"] = "blocked"
        outcome["detail"] = f"challenge after submit: {hit}"
        return outcome

    # An OTP step is legitimate and expected; it needs the person, not us.
    otp_field = None
    for selector in ('input[formcontrolname="otp"]', 'input[formcontrolname="code"]',
                     'input[name="otp"]', 'input[autocomplete="one-time-code"]'):
        if await page.locator(selector).count():
            otp_field = selector
            break
    if otp_field:
        outcome["result"] = "otp_required"
        outcome["detail"] = f"an OTP field is present ({otp_field})"
        if sys.stdin.isatty():
            input("  Mubasher is asking for an OTP. Complete it in the window, then press Enter... ")
            outcome["result"] = "otp_completed_by_operator"
        return outcome

    still_on_form = await page.locator(_PASSWORD_FIELD).count() > 0
    outcome["result"] = "rejected" if still_on_form else "signed_in"
    outcome["landed_on"] = page.url
    if still_on_form:
        # Whatever the site says about why. Useful, and never a credential.
        messages = await page.eval_on_selector_all(
            "mat-error, .mat-mdc-form-field-error, .error, [role=alert]",
            "els => els.map(e => e.textContent.trim()).filter(Boolean).slice(0,5)",
        )
        outcome["site_messages"] = messages
    return outcome


async def discover_company(context: Any, symbol: str, out_root: Path, pause: float) -> dict:
    """One company: load, enumerate periods, change each, record the traffic."""
    out = out_root / symbol
    (out / "responses").mkdir(parents=True, exist_ok=True)

    captured: list[dict] = []
    dropped_third_party = 0

    page = await context.new_page()

    def on_response(response: Any) -> None:
        nonlocal dropped_third_party
        url = response.url
        if not _first_party(url):
            dropped_third_party += 1
            return
        captured.append(
            {
                "phase": phase["name"],
                "method": response.request.method,
                "url": url,
                "resource_type": response.request.resource_type,
                "status": response.status,
                "content_type": (response.headers or {}).get("content-type", ""),
                "at": _now(),
            }
        )

    phase = {"name": "initial_load"}
    page.on("response", on_response)

    url = f"{BASE}/markets/EGX/stocks/{symbol}/financial-statements"
    # Not ``networkidle``: the page carries continuous advertising traffic
    # that never settles, so networkidle simply times out.
    response = await page.goto(url, wait_until="domcontentloaded", timeout=90_000)
    try:
        await page.wait_for_selector("select", timeout=30_000)
    except Exception:
        pass
    await asyncio.sleep(pause)

    html = await page.content()
    (out / "page.html").write_text(html, encoding="utf-8")

    # The embedded object, straight from the served HTML.
    try:
        statement = extract(html)
        embedded_error = None
    except NotFound as error:
        statement, embedded_error = None, str(error)

    # What the operator actually sees in the selector.
    options = await page.eval_on_selector_all(
        "select option",
        "els => els.map(e => ({value: e.value, text: e.textContent.trim()}))",
    )

    # The units hint, rendered client-side from the translation bundle. The
    # raw HTML carries only the i18n key, so this is the only place a scale
    # would appear.
    hints = await page.eval_on_selector_all(
        ".global__form-hint",
        "els => els.map(e => e.textContent.trim())",
    )

    # Does changing the period cause a network call? This is the question.
    period_changes: list[dict] = []
    for index, option in enumerate(options):
        phase["name"] = f"select_period_{index}"
        before = len(captured)
        try:
            await page.select_option("select", value=option["value"])
            await asyncio.sleep(pause)
            # A short settle window; long enough for an XHR to appear if one
            # is going to, short enough not to wait on advertising traffic.
            await asyncio.sleep(1.5)
        except Exception as error:  # noqa: BLE001 - a failed click is data
            period_changes.append(
                {"option": option, "error": f"{type(error).__name__}: {error}"}
            )
            continue
        new_requests = captured[before:]
        table_text = await page.eval_on_selector_all(
            "table tbody tr",
            "els => els.slice(0,3).map(e => e.textContent.replace(/\\s+/g,' ').trim())",
        )
        period_changes.append(
            {
                "option": option,
                "requests_triggered": len(new_requests),
                "request_urls": [r["url"] for r in new_requests],
                "first_rows_after_change": table_text,
            }
        )

    await page.close()

    rows = line_items(statement) if statement else []
    record = {
        "symbol": symbol,
        "url": url,
        "http_status": response.status if response else None,
        "content_type": (response.headers or {}).get("content-type") if response else None,
        "retrieved_at": _now(),
        "page_bytes": len(html),
        "embedded_object_present": statement is not None,
        "embedded_object_error": embedded_error,
        "currency": (statement or {}).get("currency"),
        "year_start": (statement or {}).get("yearStart"),
        "period_labels": [p.get("label") for p in (statement or {}).get("periods", [])],
        "years_by_period": {
            p.get("label"): p.get("years") for p in (statement or {}).get("periods", [])
        },
        "sections": sorted(
            {
                s.get("label")
                for p in (statement or {}).get("periods", [])
                for s in p.get("sections", [])
            }
        ),
        "line_labels": sorted(
            {
                r.get("label")
                for p in (statement or {}).get("periods", [])
                for s in p.get("sections", [])
                for r in s.get("records", [])
            }
        ),
        "flattened_rows": len(rows),
        "attachments": {
            p.get("label"): p.get("attachments") or {}
            for p in (statement or {}).get("periods", [])
        },
        "selector_options": options,
        "rendered_hints": hints,
        "period_change_behaviour": period_changes,
        "first_party_requests": captured,
        "third_party_requests_dropped": dropped_third_party,
    }

    assert_clean(record, f"{symbol}/discovery.json")
    (out / "discovery.json").write_text(
        json.dumps(record, ensure_ascii=False, indent=1), encoding="utf-8"
    )
    if statement is not None:
        assert_clean(statement, f"{symbol}/statement.json")
        (out / "statement.json").write_text(
            json.dumps(statement, ensure_ascii=False, indent=1), encoding="utf-8"
        )
        (out / "line_items.json").write_text(
            json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8"
        )
    return record


async def main_async(args: argparse.Namespace) -> int:
    from playwright.async_api import async_playwright

    out_root = Path(args.out)
    out_root.mkdir(parents=True, exist_ok=True)

    async with async_playwright() as pw:
        browser = await pw.chromium.launch(headless=not args.authenticated)
        # Ephemeral context: no persistent profile, nothing written to disk.
        context = await browser.new_context()

        login_outcome: dict | None = None
        if args.authenticated:
            page = await context.new_page()
            if args.manual_login:
                print(
                    "\n  A browser window is open. Log in to Mubasher by hand,\n"
                    "  complete any OTP, then press Enter here to continue.\n"
                    "  Nothing is typed, read or stored by this script.\n"
                )
                await page.goto(BASE, wait_until="domcontentloaded")
                input("  Press Enter once you are logged in... ")
                login_outcome = {"result": "manual", "attempted_at": _now()}
            else:
                try:
                    username, password = creds.load()
                except CredentialNotFound as error:
                    print(f"\n  {error}\n")
                    await browser.close()
                    return 2
                print("  signing in ...", flush=True)
                try:
                    login_outcome = await sign_in(page, username, password)
                except Exception as error:  # noqa: BLE001
                    # redact twice: an error can echo either field back
                    text = redact(redact(f"{type(error).__name__}: {error}", password), username)
                    login_outcome = {"result": "error", "detail": text}
                print(f"  login: {login_outcome.get('result')} "
                      f"{login_outcome.get('detail','')}".rstrip())
                if login_outcome.get("result") == "blocked":
                    print("  login hit a challenge page; going on without a login.")
                elif login_outcome.get("result") in {
                    "no_login_form", "form_not_interactive", "form_invalid",
                }:
                    print("  stopping: this needs a person.")
                    await browser.close()
                    return 3
            await page.close()

        results = []
        for symbol in args.company:
            print(f"  {symbol} ...", flush=True)
            try:
                results.append(await discover_company(context, symbol, out_root, args.pause))
            except Exception as error:  # noqa: BLE001 - one company must not end the run
                print(f"    FAILED: {type(error).__name__}: {error}")
                results.append({"symbol": symbol, "error": f"{type(error).__name__}: {error}"})
            await asyncio.sleep(args.pause)

        await context.close()
        await browser.close()

    manifest = {
        "generated_at": _now(),
        "authenticated": args.authenticated,
        "login": login_outcome,
        "companies": args.company,
        "results": results,
    }
    assert_clean(manifest, "discovery_manifest.json")
    (out_root / "discovery_manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=1), encoding="utf-8"
    )
    print(f"\n  manifest -> {out_root / 'discovery_manifest.json'}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--company", action="append", default=None)
    parser.add_argument("--out", default="egx_recording/mubasher_authenticated")
    parser.add_argument("--pause", type=float, default=2.0)
    parser.add_argument(
        "--authenticated",
        action="store_true",
        help="sign in with the credentials in your OS keyring before collecting",
    )
    parser.add_argument(
        "--manual-login",
        action="store_true",
        help="with --authenticated: open a window and let the operator log in by hand instead",
    )
    args = parser.parse_args(argv)
    if not args.company:
        args.company = ["COMI", "AIFI", "TMGH"]
    return asyncio.run(main_async(args))


if __name__ == "__main__":
    raise SystemExit(main())
