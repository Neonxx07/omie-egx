# Task 007 — Mubasher statements: capture the page's own API answers (stage 1)

**Owner decision 2026-11-14** (exception to ADR 0046, owner informed that
Mubasher's robots.txt says `Disallow: /` and that the account is at risk): open
Mubasher's financial-statements page in the owner's own logged-in browser profile
and save the JSON the page itself loads from
`/api/v1/tadawuly/companyFinancials/`. No extra API calls, no HTML scraping.

**Fixed limits:** ≥ 30 s between companies; at most 25 companies per run; a blocked page is
logged and skipped. Private use only.

You never run the tool, open a browser, read `egx_data/` or make a request. Tests
use fakes.

## 1. `packages/egx/src/egxdata/mubasher_capture.py` (pure, fully tested)

```python
API_MARK = "/api/v1/tadawuly/companyFinancials/"
PAGE_URL = "https://english.mubasher.info/markets/EGX/stocks/{ticker}/financial-statements"
PACE_SECONDS = 30.0
MAX_PER_RUN = 25
RECENT_DAYS = 80
RAW_DIR = Path("raw") / "mubasher_api"

def should_capture(url: str) -> bool               # API_MARK in the URL path
def stop_reason(status: int | None, final_url: str, page_text: str) -> str | None
    # "http 401/403/429" for those statuses; "sign-in page" if final_url contains
    # "signin", "sign-in" or "login" (case-insensitive); "captcha" if page_text contains
    # "captcha"; "challenge" if it contains "just a moment" or "cf-challenge"; else None.
def endpoint_name(url: str) -> str                   # the path segment right after API_MARK, e.g. "statementsTree"; "unknown" if none
def archive_response(root: Path, ticker: str, url: str, body: bytes, now: datetime) -> Path | None
    # gzip the body unchanged to root/RAW_DIR/TICKER/f"{endpoint}_{sha256[:12]}.json.gz";
    # append one line to root/RAW_DIR/"index.jsonl": {"ticker","url","endpoint","sha256",
    # "bytes","captured_at"}; if the file exists already return None (duplicate, no index line).
def plan(root: Path, tickers: Sequence[str], now: datetime,
         max_per_run: int = MAX_PER_RUN, recent_days: int = RECENT_DAYS) -> list[str]
    # tickers in the given order, skipping any whose last index.jsonl capture is younger
    # than recent_days, at most max_per_run.
def record_stop(root: Path, ticker: str, reason: str, now: datetime) -> None
    # append {"ticker","reason","at"} to root/RAW_DIR/"stops.jsonl"
```

## 2. `tools/omie_mubasher_capture.py` (thin Playwright runner, not unit-tested)

- Profile: `egx_data/mubasher_profile/` via `chromium.launch_persistent_context`.
- `login`: open the profile **headed** at `https://english.mubasher.info/`, print
  "Log in in the window, then close it", wait until the window closes. Never handle
  the password.
- `run [TICKER ...] [--headed]`: tickers default to
  `egx_data/reference/mubasher_tickers.txt` (one per line, `#` comments); apply `plan`.
  Headless unless `--headed`. For each ticker: register a response handler that, for
  `should_capture(url)` and status 200, calls `archive_response`; `goto(PAGE_URL)`;
  wait for load state "networkidle" (timeout 45 s; a timeout is not an error); check
  `stop_reason(main response status, page.url, page text)` — on a reason:
  `record_stop`, print it, close, exit code 2, **no further tickers**. Then
  `time.sleep(PACE_SECONDS)` before the next ticker. A ticker that captured nothing
  is printed as "no API data" (not a stop).
- Print a summary: tickers visited, files saved, duplicates, stop (if any).
- No retries anywhere.

## 3. Tests `packages/egx/tests/test_mubasher_capture.py`

1. `should_capture` true/false; `endpoint_name` for a statementsTree URL with a
   query string, and "unknown".
2. `stop_reason`: each status, a sign-in redirect, "CAPTCHA" text, "Just a moment...",
   and None for a normal 200 page.
3. `archive_response`: gzip decompresses to the exact bytes; index line written;
   second identical body → None and no second index line.
4. `plan`: skips a ticker captured 10 days ago, keeps one captured 100 days ago and
   one never captured, honours `max_per_run`, keeps order.
5. `record_stop` appends a parseable line.

## Acceptance

```
.venv/bin/python -m pytest packages/egx/tests/test_mubasher_capture.py -q
.venv/bin/python -m mypy
```
Never run `tools/omie_mubasher_capture.py`.

## Out of scope

Parsing the JSON (stage 2, after the first real capture), clicking tabs, scheduling.
