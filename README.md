# BookMyShow PCX monitor

This Python script opens each BookMyShow booking page in its own Chrome session,
reads the visible text as soon as the DOM is interactive (without waiting for
all page resources), and closes that session before checking the next date. It
counts exact occurrences of `PCX Screen` and, after checking both dates, sends
one Telegram message per matching date with that date's booking URL if its
count is at least 1. During continuous Jenkins monitoring, each matching date
is alerted on every check cycle, every 180 seconds; change
`REFRESH_INTERVAL_SECONDS` in `bookmyshow_pcx_monitor.py` to adjust it.

## Run locally on Windows

Install Python 3 and Google Chrome, then run:

```powershell
py -m pip install -r requirements.txt
$env:TELEGRAM_BOT_TOKEN = "your-bot-token"
$env:TELEGRAM_CHAT_ID = "your-chat-id"
py -u bookmyshow_pcx_monitor.py
```

Keep the bot token out of source control. Create a Telegram bot with
@BotFather, then send it a message before using the bot's chat ID.

## Run in Jenkins

Use the included `Jenkinsfile` with a Windows agent labeled
`windows-interactive`. That agent must have Python 3 and Google Chrome installed,
and the Jenkins agent process must run in a logged-in desktop session so Chrome
is visible. The Jenkins pipeline disables the Windows popup and beep; Telegram
is used for alerts. A Windows service running in Session 0 generally cannot
display Chrome on the desktop.

In Jenkins Credentials, add two **Secret text** credentials with these IDs:

- `bms-telegram-bot-token`
- `bms-telegram-chat-id`

Create a Pipeline job from this repository and run it. The monitor is
intentionally continuous, so its build remains active until stopped. The
monitor itself checks every 3 minutes; do not schedule another Jenkins build
every 3 minutes. Aborting the Jenkins build stops the monitor.

The pipeline creates a project-local `.venv` and installs pinned dependencies
from `requirements.txt`. `webdriver-manager` downloads a compatible
ChromeDriver; the agent needs network access to download it.

## Run in GitHub Actions

The workflow in `.github/workflows/pcx-monitor.yml` checks both dates every
5 minutes on a GitHub-hosted Ubuntu runner. Chrome runs without headless mode
inside a virtual X display (`xvfb-run`); its window is not shown on your local
desktop. To display Chrome on a physical desktop, use the Jenkins setup above
or a self-hosted Windows runner. Scheduled Actions runs may be delayed, and
GitHub does not schedule workflows more often than every 5 minutes.

Add these repository **Actions secrets** under Settings → Secrets and variables
→ Actions:

- `TELEGRAM_BOT_TOKEN`
- `TELEGRAM_CHAT_ID`

Also add the repository **Actions variable** `PCX_MONITOR_ENABLED` with value
`true` to enable scheduled and manual checks. Until enabled, the workflow job is
skipped.

Actions uses a virtual display and sends Telegram messages only; it cannot
display the browser on your local desktop or play the local Windows beep. Each
scheduled run is a separate check, so a passing condition sends another message
on each passing run. When a date has fewer than the required matches, its page
screenshot is uploaded to the run as the `pcx-monitor-screenshots` artifact for
7 days. Create the workflow on the repository's default branch to enable its
schedule.
