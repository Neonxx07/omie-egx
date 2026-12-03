"""Open Mubasher in a real browser with your credentials already typed in.

    omie-mubasher-signin                  # fill, submit, hold the window open
    omie-mubasher-signin --fill-only      # fill only; you click Sign In
    omie-mubasher-signin --then-discover COMI AIFI TMGH

Credentials come from the OS keyring (``omie-data mubasher login`` puts them
there). They are typed into Mubasher's own login form, which is ordinary use
of your own account.

**What this will not do.** If an OTP appears, the window stays open and you
finish it by hand. It does not store cookies, storage state or a browser profile: the context is
ephemeral, so when the window closes the session is gone. That is why
``--then-discover`` exists — collection has to happen in the same process as
the login, because nothing is persisted between runs.

**Why it types instead of setting values.** The login page is Angular SSG.
The server-rendered markup is replaced when the app hydrates, so anything
written before that is discarded; ``fill()`` does not raise the events the
reactive form listens for; and a Material floating-label overlay swallows a
direct click on the input. So: wait for hydration, focus the control, send
real keystrokes, and confirm the form validated before touching the button.
"""

from __future__ import annotations

import argparse
import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
_REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_REPO / "packages" / "egx" / "src"))
sys.path.insert(0, str(_REPO / "packages" / "core" / "src"))

from core.credentials import CredentialNotFound, Secret, redact  # noqa: E402
from egxdata import mubasher_credentials as creds  # noqa: E402

LOGIN_URL = "https://community-en.mubasher.info/login?country=eg"
HOME_URL = "https://english.mubasher.info"

EMAIL = 'input[formcontrolname="email"]'
PASSWORD = 'input[formcontrolname="password"]'
SUBMIT = 'button[type="submit"]'

_CHALLENGE = ("captcha", "recaptcha", "hcaptcha", "turnstile", "cf-challenge")
_OTP = (
    'input[formcontrolname="otp"]',
    'input[formcontrolname="code"]',
    'input[name="otp"]',
    'input[autocomplete="one-time-code"]',
)


async def _type_into(page, selector: str, secret: Secret, attempts: int = 6) -> bool:
    """Type a secret into a hydrating Angular control. Returns whether it stuck."""
    expected = len(secret.reveal())
    for _ in range(attempts):
        await asyncio.sleep(3)
        try:
            await page.locator(selector).focus()
            await page.locator(selector).press_sequentially(secret.reveal(), delay=25)
        except Exception:  # noqa: BLE001 - pre-hydration DOM churn; try again
            continue
        try:
            if len(await page.input_value(selector)) == expected:
                return True
            await page.fill(selector, "")
        except Exception:  # noqa: BLE001
            continue
    return False


async def run(args: argparse.Namespace) -> int:
    from playwright.async_api import async_playwright

    try:
        username, password = creds.load()
    except CredentialNotFound as error:
        print(f"\n  {error}\n", file=sys.stderr)
        return 2

    async with async_playwright() as pw:
        browser = await pw.chromium.launch(headless=args.headless)
        context = await browser.new_context()  # ephemeral: nothing written to disk
        page = await context.new_page()

        print(f"  opening {LOGIN_URL}")
        await page.goto(LOGIN_URL, wait_until="domcontentloaded", timeout=90_000)
        try:
            await page.wait_for_selector(EMAIL, timeout=45_000)
        except Exception:
            print("  the login form never appeared. Stopping.", file=sys.stderr)
            await browser.close()
            return 3

        body = (await page.content()).lower()
        if [m for m in _CHALLENGE if m in body]:
            print("  a bot challenge is on the login page — finish it in the window.")
            if not args.headless and sys.stdin.isatty():
                input("  press Enter once you have... ")

        print("  typing your username ...")
        if not await _type_into(page, EMAIL, username):
            print("  the email field never accepted input. Stopping.", file=sys.stderr)
            await browser.close()
            return 4
        print("  typing your password ...")
        if not await _type_into(page, PASSWORD, password):
            print("  the password field never accepted input. Stopping.", file=sys.stderr)
            await browser.close()
            return 4

        await page.locator(PASSWORD).blur()
        await asyncio.sleep(1)
        email_ok = "ng-valid" in (await page.get_attribute(EMAIL, "class") or "")
        pw_ok = "ng-valid" in (await page.get_attribute(PASSWORD, "class") or "")
        print(f"  form validated: email={email_ok} password={pw_ok}")

        if args.fill_only:
            print("\n  Both fields are filled. Click 'Sign In' in the window yourself.")
        elif not (email_ok and pw_ok):
            print("  refusing to submit an invalid form — nothing was sent.", file=sys.stderr)
        else:
            print("  clicking Sign In ...")
            await page.click(SUBMIT)
            await asyncio.sleep(8)

            content = (await page.content()).lower()
            if [m for m in _CHALLENGE if m in content]:
                print("  a challenge appeared after submit — finish it in the window.")
            for selector in _OTP:
                if await page.locator(selector).count():
                    print("  Mubasher is asking for an OTP — enter it in the window.")
                    break

        if not args.headless and sys.stdin.isatty():
            input("\n  Press Enter here when you are signed in (or to give up)... ")

        signed_in = await page.locator(PASSWORD).count() == 0
        print(f"\n  password field still present: {not signed_in}")
        print(f"  current url: {page.url}")
        print(f"  => {'SIGNED IN' if signed_in else 'NOT signed in'}")

        if signed_in and args.then_discover:
            import discover as discovery  # same directory

            out = Path(args.out)
            out.mkdir(parents=True, exist_ok=True)
            print(f"\n  collecting {', '.join(args.then_discover)} in this session ...")
            for symbol in args.then_discover:
                print(f"    {symbol} ...", flush=True)
                try:
                    record = await discovery.discover_company(
                        context, symbol, out, args.pause
                    )
                    print(
                        f"      http={record['http_status']} "
                        f"embedded={record['embedded_object_present']} "
                        f"periods={len(record['period_labels'])} "
                        f"lines={len(record['line_labels'])}"
                    )
                except Exception as error:  # noqa: BLE001
                    text = redact(redact(f"{type(error).__name__}: {error}", password), username)
                    print(f"      FAILED: {text}")
                await asyncio.sleep(args.pause * 2)
            print(f"\n  artifacts -> {out}")

        await browser.close()
    return 0 if signed_in else 1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="omie-mubasher-signin", description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--fill-only", action="store_true",
                        help="fill the form but do not click Sign In; you click it")
    parser.add_argument("--headless", action="store_true",
                        help="no visible window (you cannot complete an OTP this way)")
    parser.add_argument("--then-discover", nargs="*", metavar="SYMBOL",
                        help="after signing in, collect these companies in the same session")
    parser.add_argument("--out", default="egx_recording/mubasher_signed_in")
    parser.add_argument("--pause", type=float, default=2.5,
                        help="seconds between actions; keep it civil")
    args = parser.parse_args(argv)
    return asyncio.run(run(args))


if __name__ == "__main__":
    raise SystemExit(main())
