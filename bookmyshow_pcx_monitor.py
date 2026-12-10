# Save as: bookmyshow_pcx_monitor.py
# Install on Windows: py -m pip install selenium webdriver-manager

import argparse
import ctypes
import json
import os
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

from selenium import webdriver
from selenium.common.exceptions import TimeoutException, WebDriverException
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.chrome.service import Service
from webdriver_manager.chrome import ChromeDriverManager


PCX_PHRASE = "PCX Screen"
MATCH_THRESHOLD = 1

# Jenkins continuously checks at this interval. GitHub Actions uses its
# scheduled one-shot workflow, which runs no more often than every 5 minutes.
REFRESH_INTERVAL_SECONDS = 180

ALARM_DURATION_SECONDS = 30
TELEGRAM_API_TIMEOUT_SECONDS = 15
PAGE_LOAD_TIMEOUT_SECONDS = 15

PAGES = (
    (
        "Saturday, December 19, 2026",
        "https://in.bookmyshow.com/movies/hyderabad/avengers-doomsday/"
        "buytickets/ET00526287/20261219?etCodes=*&language=english"
        "&refEventCode=ET00526287",
    ),
    (
        "Sunday, December 20, 2026",
        "https://in.bookmyshow.com/movies/hyderabad/avengers-doomsday/"
        "buytickets/ET00526287/20261220?etCodes=*&language=english"
        "&refEventCode=ET00526287",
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


def capture_failure_screenshot(driver, date_label):
    """Save a screenshot for a page that did not meet the match threshold."""
    filename = date_label.lower().replace(",", "").replace(" ", "_")
    screenshot_path = Path("artifacts") / f"pcx_{filename}.png"
    try:
        screenshot_path.parent.mkdir(parents=True, exist_ok=True)
        if driver.save_screenshot(str(screenshot_path)):
            print(f"{date_label}: screenshot saved to {screenshot_path.as_posix()}")
        else:
            print(f"{date_label}: Chrome did not save the failure screenshot.")
    except (OSError, WebDriverException) as error:
        print(f"{date_label}: could not save failure screenshot ({error}).")


def check_page(date_label, url, headless, chrome_binary):
    """Open one date in a fresh Chrome session and read text after DOM readiness."""
    driver = None
    try:
        options = Options()
        options.page_load_strategy = "eager"
        if chrome_binary:
            options.binary_location = chrome_binary
        if sys.platform != "win32":
            options.add_argument("--no-sandbox")
            options.add_argument("--disable-dev-shm-usage")
        if headless:
            options.add_argument("--headless=new")
        else:
            options.add_argument("--start-maximized")

        driver = webdriver.Chrome(
            service=Service(
                os.environ.get("CHROMEDRIVER_BINARY")
                or ChromeDriverManager().install()
            ),
            options=options,
        )
        driver.set_page_load_timeout(PAGE_LOAD_TIMEOUT_SECONDS)
        print(f"Opening {date_label} in a new Chrome session...")
        try:
            driver.get(url)
        except TimeoutException:
            print(f"{date_label}: DOM load timed out; reading any available page text.")

        page_text = driver.execute_script(
            "return document.body ? document.body.innerText : '';"
        )
        count = page_text.count(PCX_PHRASE)
        print(f"{date_label}: PCX Screen count = {count}")
        if count < MATCH_THRESHOLD:
            print(f"{date_label}: below the alert threshold; capturing screenshot.")
            capture_failure_screenshot(driver, date_label)

        prompt = describe_page_prompts(page_text)
        if prompt:
            print(
                f"  Note: a possible {prompt} prompt is visible. "
                "Monitoring will continue; dismiss it in Chrome if needed."
            )

        return count
    except (WebDriverException, OSError, RuntimeError) as error:
        print(f"{date_label}: check failed; will retry next cycle ({error}).")
        if driver is not None:
            capture_failure_screenshot(driver, date_label)
        else:
            print(f"{date_label}: Chrome did not start; no screenshot is available.")
        return None
    finally:
        if driver is not None:
            try:
                driver.quit()
            except WebDriverException as error:
                print(f"{date_label}: Chrome session could not be closed cleanly ({error}).")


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
        user32.MessageBoxW(None, message, "BookMyShow PCX Screen alert", flags)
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


def send_telegram_alerts(messages):
    """Send each matching date as a separate Telegram message."""
    for message in messages:
        send_telegram_alert(message)


def start_alert(
    date_labels,
    desktop_alerts=True,
    wait_for_telegram=False,
):
    """Start the alarm and popup once for the newly matching date or dates."""
    urls_by_date = dict(PAGES)
    date_list = "\n".join(f"- {date_label}" for date_label in date_labels)
    desktop_message = (
        f'The exact text "{PCX_PHRASE}" appeared {MATCH_THRESHOLD} or more times on:\n\n'
        f"{date_list}\n\n"
        "Both Chrome sessions have been closed."
    )
    telegram_messages = [
        (
            f'The exact text "{PCX_PHRASE}" was detected on {date_label} '
            f"({MATCH_THRESHOLD} or more occurrences).\n\n"
            f"Booking URL:\n{urls_by_date[date_label]}"
        )
        for date_label in date_labels
    ]

    print(f"ALERT: {PCX_PHRASE} threshold reached for: {', '.join(date_labels)}")
    if desktop_alerts:
        threading.Thread(target=play_alarm, daemon=True).start()
        threading.Thread(
            target=show_alert_popup,
            args=(desktop_message,),
            daemon=True,
        ).start()

    if wait_for_telegram:
        telegram_failed = False
        for message in telegram_messages:
            if not send_telegram_alert(message):
                telegram_failed = True
        if telegram_failed:
            raise RuntimeError("Telegram notification failed.")
    else:
        threading.Thread(
            target=send_telegram_alerts,
            args=(telegram_messages,),
            daemon=True,
        ).start()


def main():
    parser = argparse.ArgumentParser(description="Monitor BookMyShow for PCX Screen.")
    parser.add_argument("--once", action="store_true", help="check both pages once and exit")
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
        print(f"Starting {chrome_mode} Chrome sessions with eager page loading...")

        alerted_dates = set()
        if not os.environ.get("TELEGRAM_BOT_TOKEN") or not os.environ.get("TELEGRAM_CHAT_ID"):
            print(
                "Telegram alerts are not configured. Set TELEGRAM_BOT_TOKEN and "
                "TELEGRAM_CHAT_ID before running to enable them."
            )
        if args.once:
            print("Checking both pages once.")
        else:
            print(
                f"Monitoring both pages every {REFRESH_INTERVAL_SECONDS} seconds. "
                "Press Ctrl+C to stop."
            )

        while True:
            cycle_started = time.monotonic()
            counts = {}

            for date_label, url in PAGES:
                counts[date_label] = check_page(
                    date_label,
                    url,
                    headless=args.headless,
                    chrome_binary=chrome_binary,
                )

            newly_alerted_dates = [
                date_label
                for date_label, count in counts.items()
                if count is not None
                and count >= MATCH_THRESHOLD
                and date_label not in alerted_dates
            ]
            if newly_alerted_dates:
                alerted_dates.update(newly_alerted_dates)
                start_alert(
                    newly_alerted_dates,
                    desktop_alerts=not args.no_desktop_alerts,
                    wait_for_telegram=args.once,
                )

            if args.once:
                failed_dates = [
                    (date_label, count)
                    for date_label, count in counts.items()
                    if count is None or count < MATCH_THRESHOLD
                ]
                if failed_dates:
                    for date_label, count in failed_dates:
                        if count is None:
                            print(f"Assertion failed: {date_label} could not be checked.")
                        else:
                            print(
                                f"Assertion failed: {date_label} had {count} "
                                f'"{PCX_PHRASE}" matches; expected at least '
                                f"{MATCH_THRESHOLD}."
                            )
                    return 1
                return 0

            remaining_seconds = REFRESH_INTERVAL_SECONDS - (
                time.monotonic() - cycle_started
            )
            if remaining_seconds > 0:
                time.sleep(remaining_seconds)

    except KeyboardInterrupt:
        print("\nCtrl+C received. Closing Chrome safely...")
        return 0
    except (WebDriverException, OSError, RuntimeError) as error:
        print(f"Could not start or continue monitoring: {error}")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
