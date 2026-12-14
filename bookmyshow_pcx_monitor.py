import argparse
import ctypes
import json
import os
import re
import sys
import threading
import time
from ctypes import wintypes
from pathlib import Path
from urllib import error, parse, request

if sys.platform == "win32":
    import winsound
else:
    winsound = None

from playwright.sync_api import (
    Error as PlaywrightError,
    TimeoutError as PlaywrightTimeoutError,
    sync_playwright,
)


MATCH_PHRASE = "DOLBY CINEMA"
MATCH_THRESHOLD = 1
ACCESS_BLOCK_INDICATORS = (
    "sorry, you have been blocked",
    "you are unable to access bookmyshow.com",
)

REFRESH_INTERVAL_SECONDS = 60

ALARM_DURATION_SECONDS = 30
TELEGRAM_API_TIMEOUT_SECONDS = 15
PAGE_LOAD_TIMEOUT_SECONDS = 15
PAGE_CONTENT_WAIT_SECONDS = 10

PAGES = (
    (
        "December 14, 2026",
        "https://in.bookmyshow.com/cinemas/hyderabad/allu-cinemas-kokapet/"
        "buytickets/ALUC/20261214",
    ),
    (
        "December 17, 2026",
        "https://in.bookmyshow.com/cinemas/hyderabad/allu-cinemas-kokapet/"
        "buytickets/ALUC/20261217",
    ),
    (
        "December 18, 2026",
        "https://in.bookmyshow.com/cinemas/hyderabad/allu-cinemas-kokapet/"
        "buytickets/ALUC/20261218",
    ),
    (
        "December 19, 2026",
        "https://in.bookmyshow.com/cinemas/hyderabad/allu-cinemas-kokapet/"
        "buytickets/ALUC/20261219",
    ),
    (
        "December 20, 2026",
        "https://in.bookmyshow.com/cinemas/hyderabad/allu-cinemas-kokapet/"
        "buytickets/ALUC/20261220",
    ),
)


def describe_page_prompts(page_text):
    """Return a short hint if common access or consent prompts are visible."""
    lowered_text = page_text.lower()
    prompts = (
        ("location", ("select your city", "choose your location", "allow location")),
        ("login", ("log in", "login", "sign in")),
        ("cookies", ("cookie", "accept all")),
    )
    for prompt_name, indicators in prompts:
        if any(indicator in lowered_text for indicator in indicators):
            return prompt_name
    return None


def capture_failure_screenshot(page, date_label):
    """Save a screenshot for a page that did not meet the match threshold."""
    filename = date_label.lower().replace(":", "").replace(",", "").replace(" ", "_")
    screenshot_path = Path("artifacts") / f"booking_{filename}.png"
    try:
        screenshot_path.parent.mkdir(parents=True, exist_ok=True)
        page.screenshot(path=str(screenshot_path))
        print(f"{date_label}: screenshot saved to {screenshot_path.as_posix()}")
    except (OSError, PlaywrightError) as error:
        print(f"{date_label}: could not save failure screenshot ({error}).")


def check_page(browser, date_label, url):
    """Check one date in an isolated browser context."""
    context = None
    page = None
    try:
        context = browser.new_context()
        page = context.new_page()
        page.set_default_navigation_timeout(PAGE_LOAD_TIMEOUT_SECONDS * 1000)
        matches = page.get_by_text(
            re.compile(r"^\s*dolby\s+cinema\s*$", re.IGNORECASE)
        ).filter(visible=True)
        print(f"Opening {date_label} in a new Chrome context...")
        try:
            page.goto(url, wait_until="domcontentloaded")
        except PlaywrightTimeoutError:
            print(f"{date_label}: DOM load timed out; reading available page content.")

        print(
            f"{date_label}: waiting up to {PAGE_CONTENT_WAIT_SECONDS} seconds "
            "for a match..."
        )
        try:
            matches.first.wait_for(
                state="visible",
                timeout=PAGE_CONTENT_WAIT_SECONDS * 1000,
            )
        except PlaywrightTimeoutError:
            pass

        page_text = page.locator("body").inner_text()
        normalized_page_text = page_text.casefold()
        if any(
            indicator in normalized_page_text
            for indicator in ACCESS_BLOCK_INDICATORS
        ):
            print(
                f"{date_label}: BookMyShow access-block page detected; "
                "the booking page could not be verified."
            )
            capture_failure_screenshot(page, date_label)
            return None

        count = matches.count()
        print(f"{date_label}: {MATCH_PHRASE} count = {count}")
        for index in range(count):
            print(f"Match {index + 1}: {matches.nth(index).inner_text()}")

        if count < MATCH_THRESHOLD:
            print(f"{date_label}: below the alert threshold; capturing screenshot.")
            capture_failure_screenshot(page, date_label)

        prompt = describe_page_prompts(page_text)
        if prompt:
            print(
                f"  Note: a possible {prompt} prompt is visible. "
                "Monitoring will continue; dismiss it in Chrome if needed."
            )

        return count
    except (PlaywrightError, OSError, RuntimeError) as error:
        print(f"{date_label}: check failed; will retry next cycle ({error}).")
        if page is not None:
            capture_failure_screenshot(page, date_label)
        else:
            print(
                f"{date_label}: browser page did not start; "
                "no screenshot is available."
            )
        return None
    finally:
        if context is not None:
            try:
                context.close()
            except PlaywrightError as error:
                print(
                    f"{date_label}: browser context could not be closed cleanly "
                    f"({error})."
                )


def play_alarm():
    """Play alternating Windows beeps for at least 30 seconds."""
    if winsound is None:
        print("Windows audio alarm is unavailable on this platform.")
        return

    try:
        for beep_number in range(ALARM_DURATION_SECONDS):
            frequency = 1000 if beep_number % 2 == 0 else 1500
            winsound.Beep(frequency, 1000)
    except (RuntimeError, OSError) as error:
        print(f"Audio alarm could not be completed: {error}")


def show_alert_popup(message):
    """Display a topmost Windows warning popup without blocking monitoring."""
    try:
        user32 = ctypes.windll.user32
        user32.MessageBoxW.argtypes = [
            wintypes.HWND,
            wintypes.LPCWSTR,
            wintypes.LPCWSTR,
            wintypes.UINT,
        ]
        user32.MessageBoxW.restype = ctypes.c_int
        flags = 0x00000030 | 0x00040000 | 0x00010000
        user32.MessageBoxW(None, message, "BookMyShow cinema alert", flags)
    except (AttributeError, OSError) as error:
        print(f"Could not display the Windows popup: {error}")


def send_telegram_alert(message):
    """Send an alert through the Telegram Bot API using environment credentials."""
    bot_token = os.environ.get("TELEGRAM_BOT_TOKEN")
    chat_id = os.environ.get("TELEGRAM_CHAT_ID")
    if not bot_token or not chat_id:
        print(
            "Telegram alert not sent: set both TELEGRAM_BOT_TOKEN and "
            "TELEGRAM_CHAT_ID environment variables."
        )
        return False

    url = f"https://api.telegram.org/bot{bot_token}/sendMessage"
    payload = parse.urlencode({"chat_id": chat_id, "text": message}).encode("utf-8")
    telegram_request = request.Request(
        url,
        data=payload,
        headers={"Content-Type": "application/x-www-form-urlencoded"},
        method="POST",
    )

    try:
        with request.urlopen(
            telegram_request,
            timeout=TELEGRAM_API_TIMEOUT_SECONDS,
        ) as response:
            result = json.loads(response.read().decode("utf-8"))
        if not isinstance(result, dict):
            raise RuntimeError("Telegram returned a malformed response.")
        if result.get("ok") is not True:
            description = result.get("description", "Telegram returned an unknown error")
            raise RuntimeError(description)
        print("Telegram alert sent.")
        return True
    except error.HTTPError as exception:
        print(f"Telegram alert failed: HTTP {exception.code}.")
        return False
    except (error.URLError, OSError, ValueError, RuntimeError) as exception:
        # Do not print the exception text; request URLs contain the bot token.
        print(f"Telegram alert failed ({type(exception).__name__}).")
        return False


def notify_match(date_label, url, desktop_alerts=True):
    """Notify about a matched date and report whether Telegram accepted it."""
    message = (
        f'{MATCH_PHRASE} detected for {date_label} '
        f"({MATCH_THRESHOLD} or more occurrences).\n\n"
        f"Booking URL:\n{url}"
    )
    print(f"ALERT: {MATCH_PHRASE} threshold reached for {date_label}")
    if not send_telegram_alert(message):
        return False

    if desktop_alerts:
        desktop_message = (
            f'The exact text "{MATCH_PHRASE}" was detected on {date_label}.\n\n'
            "The Chrome session has been closed."
        )
        threading.Thread(target=play_alarm, daemon=True).start()
        threading.Thread(
            target=show_alert_popup,
            args=(desktop_message,),
            daemon=True,
        ).start()
    return True


def main():
    parser = argparse.ArgumentParser(
        description="Monitor BookMyShow cinema booking pages."
    )
    parser.add_argument(
        "--once",
        action="store_true",
        help="check every date once and exit",
    )
    parser.add_argument("--headless", action="store_true", help="run Chrome without a visible window")
    parser.add_argument(
        "--no-desktop-alerts",
        action="store_true",
        help="disable Windows beep and popup",
    )
    parser.add_argument(
        "--require-telegram",
        action="store_true",
        help="exit with an error if Telegram credentials are missing",
    )
    args = parser.parse_args()

    if args.require_telegram and (
        not os.environ.get("TELEGRAM_BOT_TOKEN")
        or not os.environ.get("TELEGRAM_CHAT_ID")
    ):
        print(
            "Telegram credentials are required. Set TELEGRAM_BOT_TOKEN and "
            "TELEGRAM_CHAT_ID."
        )
        return 2

    try:
        chrome_binary = os.environ.get("CHROME_BINARY")
        chrome_mode = "headless" if args.headless else "visible"
        print(f"Starting {chrome_mode} Playwright Chrome browser...")

        if not os.environ.get("TELEGRAM_BOT_TOKEN") or not os.environ.get("TELEGRAM_CHAT_ID"):
            print(
                "Telegram alerts are not configured. Set TELEGRAM_BOT_TOKEN and "
                "TELEGRAM_CHAT_ID before running to enable them."
            )
        if args.once:
            print("Checking each date once.")
        else:
            print(
                f"Monitoring {len(PAGES)} dates every {REFRESH_INTERVAL_SECONDS} "
                "seconds until each is matched and alerted. Press Ctrl+C to stop."
            )

        launch_options = {"headless": args.headless}
        if chrome_binary:
            launch_options["executable_path"] = chrome_binary
        else:
            launch_options["channel"] = "chrome"
        if sys.platform != "win32":
            launch_options["args"] = ["--no-sandbox", "--disable-dev-shm-usage"]
        if not args.headless:
            launch_options.setdefault("args", []).append("--start-maximized")

        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(**launch_options)
            try:
                alerted_dates = set()
                while True:
                    cycle_started = time.monotonic()
                    counts = {}

                    for date_label, url in PAGES:
                        if date_label in alerted_dates:
                            continue
                        counts[date_label] = check_page(browser, date_label, url)

                        count = counts[date_label]
                        if count is not None and count >= MATCH_THRESHOLD:
                            if notify_match(
                                date_label,
                                url,
                                desktop_alerts=not args.no_desktop_alerts,
                            ):
                                alerted_dates.add(date_label)
                            else:
                                print(
                                    f"{date_label}: Telegram notification failed; "
                                    "will retry this date next cycle."
                                )

                    if len(alerted_dates) == len(PAGES):
                        print("All dates matched and Telegram alerts were sent.")
                        return 0

                    if args.once:
                        for date_label, _ in PAGES:
                            if date_label in alerted_dates:
                                continue
                            count = counts[date_label]
                            if count is None:
                                print(f"Assertion failed: {date_label} could not be checked.")
                            elif count < MATCH_THRESHOLD:
                                print(
                                    f"Assertion failed: {date_label} had {count} "
                                    f'"{MATCH_PHRASE}" matches; expected at least '
                                    f"{MATCH_THRESHOLD}."
                                )
                            else:
                                print(
                                    f"Assertion failed: Telegram notification for "
                                    f"{date_label} was not sent."
                                )
                        return 1

                    remaining_seconds = REFRESH_INTERVAL_SECONDS - (
                        time.monotonic() - cycle_started
                    )
                    if remaining_seconds > 0:
                        time.sleep(remaining_seconds)
            finally:
                browser.close()

    except KeyboardInterrupt:
        print("\nCtrl+C received. Closing the browser safely...")
        return 0
    except (PlaywrightError, OSError, RuntimeError) as error:
        print(f"Could not start or continue monitoring: {error}")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
