"""Keeps the public Streamlit Community Cloud demo awake, run on a schedule
by .github/workflows/keep-awake.yml.

Why a real browser and not curl: Community Cloud counts a visit only when a
browser opens the app's live websocket session inside its iframe. A plain
HTTP GET downloads the static shell (or, once the app is asleep, the static
"this app has gone to sleep" page) and never counts as traffic, so a curl
ping neither prevents sleep nor reverses it.

This opens the page in headless Chromium, clicks the wake-up button if the
app is asleep, and waits until the app has actually rendered. If it never
renders, the script exits non-zero, so the workflow run fails and GitHub
emails the repo owner instead of failing silently.

    python scripts/keep_awake.py https://controlroom.streamlit.app/
    python scripts/keep_awake.py https://controlroom.streamlit.app/ msedge   # use an installed browser locally
"""
import sys

from playwright.sync_api import TimeoutError as PWTimeout
from playwright.sync_api import sync_playwright

READY_TEXT = "Your accounts today"   # rendered by app.py once the app is up
WAKE_BUTTON = "get this app back up"  # Community Cloud's sleep page button (substring)


def app_rendered(page):
    for frame in page.frames:
        try:
            if frame.get_by_text(READY_TEXT).count():
                return True
        except Exception:
            continue
    return False


def main(url):
    with sync_playwright() as p:
        browser = p.chromium.launch(channel=sys.argv[2]) if len(sys.argv) > 2 else p.chromium.launch()
        page = browser.new_page()
        page.goto(url, wait_until="domcontentloaded", timeout=60_000)

        # Give it up to 5 minutes: a cold boot reinstalls dependencies.
        woke = False
        for _ in range(60):
            if app_rendered(page):
                break
            button = page.get_by_role("button", name=WAKE_BUTTON)
            if not woke and button.count():
                print("App was asleep: clicking the wake-up button")
                button.first.click()
                woke = True
            page.wait_for_timeout(5_000)
        else:
            browser.close()
            print("App did not render within 5 minutes")
            return 1

        page.wait_for_timeout(10_000)  # hold the session open briefly so it registers as a visit
        browser.close()
        print("App is up" + (" (was asleep, now woken)" if woke else ""))
        return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main(sys.argv[1] if len(sys.argv) > 1 else "https://controlroom.streamlit.app/"))
    except PWTimeout as exc:
        print(f"Timed out loading the page: {exc}")
        raise SystemExit(1)
