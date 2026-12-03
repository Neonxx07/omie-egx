import asyncio
import hashlib
import re
from pathlib import Path
from urllib.parse import urljoin, urlparse

from playwright.async_api import (
    BrowserContext,
    Page,
    Response,
    async_playwright,
)


BASE_URL = "https://english.mubasher.info"
START_URL = f"{BASE_URL}/"

# Persistent profile dedicated to this crawler.
# DO NOT use your normal Brave profile here.
PROFILE_DIR = Path(".mubasher_chromium_profile")

OUTPUT_DIR = Path("egx_recording/mubasher_discovery")
HTML_DIR = OUTPUT_DIR / "html"
SNIPPET_DIR = OUTPUT_DIR / "snippets"

MAX_PAGES = 40

PDF_RE = re.compile(
    r'https?://[^"\'>\s]+?\.pdf(?:\?[^"\'>\s]*)?',
    re.IGNORECASE,
)

FINANCIAL_MARKERS = (
    "FinancialStatementController",
    "financialStatement",
    "statement.periods",
    "Balance Sheet",
    "Income Statement",
    "Cash Flow",
)

SKIP_EXTENSIONS = (
    ".jpg",
    ".jpeg",
    ".png",
    ".gif",
    ".svg",
    ".webp",
    ".css",
    ".js",
    ".woff",
    ".woff2",
    ".ttf",
    ".ico",
    ".mp4",
    ".mp3",
    ".zip",
)

# Routes that are useful for discovering actual Mubasher functionality.
INTERESTING_TERMS = (
    "/markets/",
    "/analysis-tools/",
    "/countries/",
    "/news/",
    "/research/",
    "/learning-center/",
    "/ipos/",
    "/community/",
    "/commodities/",
    "/newsletters/",
)


def normalize_url(url: str) -> str | None:
    """Normalize URLs and reject things outside Mubasher."""
    if not url:
        return None

    url = url.strip()

    if url.startswith("//"):
        url = "https:" + url

    if url.startswith("/"):
        url = urljoin(BASE_URL, url)

    parsed = urlparse(url)

    if parsed.scheme not in ("http", "https"):
        return None

    host = parsed.netloc.lower()

    if not (
        host == "mubasher.info"
        or host.endswith(".mubasher.info")
    ):
        return None

    path = parsed.path

    if any(path.lower().endswith(ext) for ext in SKIP_EXTENSIONS):
        return None

    # Remove fragments.
    normalized = parsed._replace(fragment="").geturl()

    return normalized


def safe_filename(url: str) -> str:
    """Create a filesystem-safe deterministic filename."""
    parsed = urlparse(url)

    path = parsed.path.strip("/")

    if not path:
        path = "home"

    path = re.sub(r"[^A-Za-z0-9._-]+", "_", path)

    if parsed.query:
        query = re.sub(r"[^A-Za-z0-9._-]+", "_", parsed.query)
        path += "_" + query[:100]

    digest = hashlib.sha1(url.encode("utf-8")).hexdigest()[:12]

    return f"{path[:180]}_{digest}"


def interesting(url: str) -> bool:
    """Decide whether a discovered link is worth crawling."""
    parsed = urlparse(url)
    text = (parsed.path + "?" + parsed.query).lower()

    return any(term in text for term in INTERESTING_TERMS)


async def extract_links(page: Page) -> list[str]:
    """Extract links safely from the current page."""
    try:
        hrefs = await page.locator("a[href]").evaluate_all(
            """
            elements => elements
                .map(a => a.href)
                .filter(Boolean)
            """
        )
    except Exception as exc:
        print(f"    LINK ERROR: {exc}")
        return []

    results = []

    for href in hrefs:
        normalized = normalize_url(href)

        if normalized:
            results.append(normalized)

    return sorted(set(results))


async def save_html(url: str, html: str) -> None:
    HTML_DIR.mkdir(parents=True, exist_ok=True)

    filename = safe_filename(url) + ".html"

    path = HTML_DIR / filename

    path.write_text(
        html,
        encoding="utf-8",
        errors="ignore",
    )


async def save_financial_snippet(url: str, html: str) -> None:
    """Save the area around FinancialStatementController."""
    if not any(marker in html for marker in FINANCIAL_MARKERS):
        return

    SNIPPET_DIR.mkdir(parents=True, exist_ok=True)

    marker_positions = []

    for marker in FINANCIAL_MARKERS:
        position = html.find(marker)

        if position >= 0:
            marker_positions.append(position)

    if not marker_positions:
        return

    position = min(marker_positions)

    start = max(0, position - 20_000)
    end = min(len(html), position + 120_000)

    snippet = html[start:end]

    filename = safe_filename(url) + ".txt"

    path = SNIPPET_DIR / filename

    path.write_text(
        snippet,
        encoding="utf-8",
        errors="ignore",
    )

    print(
        f"    FINANCIAL DATA FOUND -> {path}"
    )


async def get_page_content_safely(page: Page) -> str | None:
    """
    page.content() can fail while Angular/redirects are still changing
    the document. Retry several times.
    """

    for attempt in range(1, 6):
        try:
            return await page.content()

        except Exception as exc:
            print(
                f"    CONTENT RETRY {attempt}/5: "
                f"{type(exc).__name__}: {exc}"
            )

            await page.wait_for_timeout(2000)

    print("    FAILED TO READ PAGE CONTENT")

    return None


async def crawl(
    page: Page,
    url: str,
) -> list[str]:

    print("\n" + "=" * 80)
    print(f"OPENING {url}")
    print("=" * 80)

    try:
        response = await page.goto(
            url,
            wait_until="domcontentloaded",
            timeout=60_000,
        )

    except Exception as exc:
        print(
            f"    NAVIGATION ERROR: "
            f"{type(exc).__name__}: {exc}"
        )

        # The page may still be navigating.
        try:
            await page.wait_for_timeout(5000)
        except Exception:
            pass

    # Give Angular/client-side redirects time to settle.
    await page.wait_for_timeout(4000)

    html = await get_page_content_safely(page)

    if html is None:
        return []

    final_url = page.url

    try:
        title = await page.title()
    except Exception:
        title = ""

    status = None

    if response is not None:
        try:
            status = response.status
        except Exception:
            pass

    lower_html = html.lower()

    financial = any(
        marker.lower() in lower_html
        for marker in FINANCIAL_MARKERS
    )

    login = (
        title.lower().strip() == "sign in"
        or "sign in" in lower_html
        and len(html) < 50_000
        or "/login" in final_url.lower()
    )

    api_hits = sorted(
        set(
            re.findall(
                r'https?://[^"\'>\s]+|/api/[^"\'>\s]+',
                html,
                flags=re.IGNORECASE,
            )
        )
    )

    pdfs = sorted(
        set(
            PDF_RE.findall(html)
        )
    )

    print(f"STATUS : {status}")
    print(f"FINAL  : {final_url}")
    print(f"TITLE  : {title}")
    print(f"HTML   : {len(html):,} bytes")
    print(f"LOGIN  : {login}")
    print(f"FIN    : {financial}")
    print(f"PDFS   : {len(pdfs)}")
    print(f"API    : {len(api_hits)}")

    if financial:
        print("    *** FINANCIAL STATEMENT DATA DETECTED ***")

    if pdfs:
        print("    PDFS:")

        for pdf in pdfs[:20]:
            print(f"      {pdf}")

    if api_hits:
        print("    POSSIBLE API REFERENCES:")

        for hit in api_hits[:30]:
            print(f"      {hit}")

    await save_html(final_url, html)

    await save_financial_snippet(
        final_url,
        html,
    )

    links = await extract_links(page)

    interesting_links = [
        link
        for link in links
        if interesting(link)
    ]

    print(f"LINKS : {len(links)}")
    print(
        f"INTERESTING LINKS : "
        f"{len(interesting_links)}"
    )

    for link in interesting_links[:30]:
        print(f"    -> {link}")

    return interesting_links


async def main():

    OUTPUT_DIR.mkdir(
        parents=True,
        exist_ok=True,
    )

    print()
    print("=" * 80)
    print("MUBASHER DISCOVERY CRAWLER")
    print("=" * 80)
    print()
    print("A separate persistent Chromium profile will be used:")
    print(f"    {PROFILE_DIR.resolve()}")
    print()
    print("This is NOT your normal Brave profile.")
    print()

    async with async_playwright() as playwright:

        print("Launching Chromium...")

        context: BrowserContext = (
            await playwright.chromium.launch_persistent_context(
                str(PROFILE_DIR.resolve()),
                headless=False,
                viewport={
                    "width": 1440,
                    "height": 900,
                },
                args=[
                    "--disable-blink-features=AutomationControlled",
                ],
            )
        )

        pages = context.pages

        if pages:
            page = pages[0]
        else:
            page = await context.new_page()

        print()
        print("Opening Mubasher...")
        print()

        try:
            await page.goto(
                START_URL,
                wait_until="domcontentloaded",
                timeout=60_000,
            )
        except Exception as exc:
            print(
                f"Initial navigation warning: {exc}"
            )

        await page.wait_for_timeout(5000)

        print()
        print("=" * 80)
        print("BROWSER READY")
        print("=" * 80)
        print()
        print("Chromium is now open.")
        print()
        print("1. Log into Mubasher if necessary.")
        print("2. Complete any Google/login steps.")
        print("3. Make sure Mubasher is fully loaded.")
        print("4. You can browse around manually if you want.")
        print()
        print("When you are ready, return to THIS TERMINAL.")
        print()

        input(
            ">>> PRESS ENTER TO START CRAWLING <<< "
        )

        print()
        print("=" * 80)
        print("STARTING CRAWL")
        print("=" * 80)
        print()

        # Seed URLs.
        queue = [
            f"{BASE_URL}/markets/EGX",
            f"{BASE_URL}/markets/EGX/stocks/COMI",
            f"{BASE_URL}/markets/EGX/stocks/COMI/financial-statements",
            f"{BASE_URL}/markets/EGX/stocks/COMI/profile",
            f"{BASE_URL}/markets/EGX/stocks/COMI/news",
            f"{BASE_URL}/markets/EGX/stocks/COMI/announcements",
            f"{BASE_URL}/markets/EGX/stocks/COMI/fair-values",
            f"{BASE_URL}/markets/EGX/stocks/COMI/corporate-actions",
            f"{BASE_URL}/markets/EGX/stocks/COMI/earning-announcements",
            f"{BASE_URL}/markets/EGX/stocks/COMI/news-reports",
            f"{BASE_URL}/markets/EGX/stocks/COMI/insider-trades",
            f"{BASE_URL}/markets/EGX/stocks/COMI/volume-statistics",
            f"{BASE_URL}/markets/EGX/stocks/COMI/ratios",
            f"{BASE_URL}/markets/EGX/stocks/COMI/support-and-resistance",
            f"{BASE_URL}/news/rss",
        ]

        visited: set[str] = set()

        # Keep crawling until MAX_PAGES or the queue is empty.
        while queue and len(visited) < MAX_PAGES:

            url = queue.pop(0)

            if url in visited:
                continue

            visited.add(url)

            try:
                new_links = await crawl(
                    page,
                    url,
                )

                for link in new_links:

                    if link in visited:
                        continue

                    if link in queue:
                        continue

                    queue.append(link)

            except Exception as exc:
                print()
                print(
                    f"CRAWL ERROR: "
                    f"{type(exc).__name__}: {exc}"
                )
                print(
                    "Continuing with next URL..."
                )

                # Give the browser a chance to settle
                # before the next navigation.
                await page.wait_for_timeout(3000)

        print()
        print("=" * 80)
        print("CRAWL FINISHED")
        print("=" * 80)
        print()
        print(f"Pages visited : {len(visited)}")
        print(f"Queue left    : {len(queue)}")
        print()
        print("Output:")
        print(f"    {OUTPUT_DIR.resolve()}")
        print()

        print("Visited URLs:")
        for url in sorted(visited):
            print(f"    {url}")

        print()
        print(
            "Chromium will remain open for inspection."
        )
        print(
            "Press ENTER to close it."
        )

        input()

        await context.close()


if __name__ == "__main__":
    asyncio.run(main())