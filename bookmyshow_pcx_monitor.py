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

# Jenkins continuously checks at this interval. GitHub Actions uses its
# scheduled one-shot workflow, which runs no more often than every 5 minutes.
REFRESH_INTERVAL_SECONDS = 180

# Give BookMyShow's dynamically loaded content time to appear after each load.
PAGE_LOAD_WAIT_SECONDS = 10

ALARM_DURATION_SECONDS = 30
TELEGRAM_API_TIMEOUT_SECONDS = 15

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


def check_page(driver, date_label, window_handle):
    """Refresh one tab, wait for dynamic content, and count exact phrase matches."""
    try:
        driver.switch_to.window(window_handle)
    except WebDriverException as error:
        print(f"{date_label}: could not switch to its tab; will retry next cycle ({error}).")
        return None

    try:
        driver.refresh()
    except TimeoutException:
        print(f"{date_label}: refresh timed out; trying to read the page anyway.")
    except WebDriverException as error:
        print(f"{date_label}: refresh failed; will retry next cycle ({error}).")
        return None

    time.sleep(PAGE_LOAD_WAIT_SECONDS)

    try:
        page_text = driver.execute_script(
            "return document.body ? document.body.innerText : '';"
        )
    except WebDriverException as error:
        print(f"{date_label}: could not read page text; will retry next cycle ({error}).")
        return None

    count = page_text.count(PCX_PHRASE)
    print(f"{date_label}: PCX Screen count = {count}")

    prompt = describe_page_prompts(page_text)
    if prompt:
        print(
            f"  Note: a possible {prompt} prompt is visible. "
            "Monitoring will continue; dismiss it in Chrome if needed."
        )

    return count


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


def bring_chrome_to_front(driver, window_handle):
    """Best-effort attempt to foreground and maximize the matching Chrome window."""
    try:
        driver.switch_to.window(window_handle)
        driver.maximize_window()
    except WebDriverException as error:
        print(f"Could not focus the matching Chrome tab: {error}")
        return

    if sys.platform != "win32":
        return

    user32 = ctypes.windll.user32
    user32.IsWindowVisible.argtypes = [wintypes.HWND]
    user32.IsWindowVisible.restype = wintypes.BOOL
    user32.GetWindowTextLengthW.argtypes = [wintypes.HWND]
    user32.GetWindowTextLengthW.restype = ctypes.c_int
    user32.GetWindowTextW.argtypes = [
        wintypes.HWND,
        wintypes.LPWSTR,
        ctypes.c_int,
    ]
    user32.GetWindowTextW.restype = ctypes.c_int
    user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
    user32.ShowWindow.restype = wintypes.BOOL
    user32.SetForegroundWindow.argtypes = [wintypes.HWND]
    user32.SetForegroundWindow.restype = wintypes.BOOL
    callback_type = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    user32.EnumWindows.argtypes = [callback_type, wintypes.LPARAM]
    user32.EnumWindows.restype = wintypes.BOOL
    foregrounded = [False]

    def enum_window_callback(hwnd, _lparam):
        if not user32.IsWindowVisible(hwnd):
            return True

        title_length = user32.GetWindowTextLengthW(hwnd)
        if title_length == 0:
            return True

        title = ctypes.create_unicode_buffer(title_length + 1)
        user32.GetWindowTextW(hwnd, title, title_length + 1)
        if "chrome" not in title.value.lower():
            return True

        user32.ShowWindow(hwnd, 9)
        foregrounded[0] = bool(user32.SetForegroundWindow(hwnd))
        return not foregrounded[0]

    callback = callback_type(enum_window_callback)
    user32.EnumWindows(callback, 0)
    if not foregrounded[0]:
        print("Chrome is still open, but Windows did not allow it to be brought to the foreground.")


def start_alert(
    driver,
    date_labels,
    page_handles,
    desktop_alerts=True,
    wait_for_telegram=False,
):
    """Start the alarm and popup once for the newly matching date or dates."""
    date_list = "\n".join(f"- {date_label}" for date_label in date_labels)
    message = (
        f'The exact text "{PCX_PHRASE}" appeared 2 or more times on:\n\n'
        f"{date_list}\n\n"
        "The matching Chrome page will remain open."
    )

    print(f"ALERT: {PCX_PHRASE} threshold reached for: {', '.join(date_labels)}")
    if desktop_alerts:
        bring_chrome_to_front(driver, page_handles[date_labels[0]])
        threading.Thread(target=play_alarm, daemon=True).start()
        threading.Thread(target=show_alert_popup, args=(message,), daemon=True).start()

    if wait_for_telegram:
        if not send_telegram_alert(message):
            raise RuntimeError("Telegram notification failed.")
    else:
        threading.Thread(target=send_telegram_alert, args=(message,), daemon=True).start()


def main():
    parser = argparse.ArgumentParser(description="Monitor BookMyShow for PCX Screen.")
    parser.add_argument("--once", action="store_true", help="check both pages once and exit")
    parser.add_argument("--headless", action="store_true", help="run Chrome without a visible window")
    parser.add_argument(
        "--no-desktop-alerts",
        action="store_true",
        help="disable Windows beep, popup, and foregrounding",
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

    driver = None
    try:
        options = Options()
        chrome_binary = os.environ.get("CHROME_BINARY")
        if chrome_binary:
            options.binary_location = chrome_binary
        if args.headless:
            options.add_argument("--headless=new")
            options.add_argument("--no-sandbox")
            options.add_argument("--disable-dev-shm-usage")
        else:
            options.add_argument("--start-maximized")

        chrome_mode = "headless" if args.headless else "visible"
        print(f"Starting {chrome_mode} Google Chrome...")
        driver = webdriver.Chrome(
            service=Service(ChromeDriverManager().install()),
            options=options,
        )
        driver.set_page_load_timeout(45)

        page_handles = {}
        for page_index, (date_label, url) in enumerate(PAGES):
            if page_index > 0:
                driver.switch_to.new_window("tab")

            page_handles[date_label] = driver.current_window_handle
            print(f"Opening {date_label}...")
            try:
                driver.get(url)
            except TimeoutException:
                print(f"{date_label}: initial page load timed out; monitoring will continue.")
            except WebDriverException as error:
                print(f"{date_label}: could not finish opening the page ({error}).")

            time.sleep(PAGE_LOAD_WAIT_SECONDS)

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

            for date_label, _url in PAGES:
                counts[date_label] = check_page(
                    driver,
                    date_label,
                    page_handles[date_label],
                )

            newly_alerted_dates = [
                date_label
                for date_label, count in counts.items()
                if count is not None
                and count >= 2
                and date_label not in alerted_dates
            ]
            if newly_alerted_dates:
                alerted_dates.update(newly_alerted_dates)
                start_alert(
                    driver,
                    newly_alerted_dates,
                    page_handles,
                    desktop_alerts=not args.no_desktop_alerts,
                    wait_for_telegram=args.once,
                )

            if args.once:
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
    finally:
        if driver is not None:
            try:
                driver.quit()
            except WebDriverException as error:
                print(f"Chrome could not be closed cleanly: {error}")


if __name__ == "__main__":
    raise SystemExit(main())
