# BookMyShow PCX monitor

This Python script opens the Dune: Part Three Hyderabad booking page for
December 16, 2026 in a fresh Chrome session, reads visible text as soon as the
DOM is interactive, and closes the session after checking. It counts exact
occurrences of `PCX Screen` and sends a Telegram message with the booking URL
only when the count is at least 3. Jenkins schedules an independent one-shot
check each minute; a matching result sends a Telegram message on every matching
build.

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

The included `Jenkinsfile` runs on Jenkins' built-in node and uses headless
Chrome, so no browser window or Windows popup appears. Jenkins itself must have
Python 3 and Google Chrome installed and accessible to the Windows account
running the Jenkins service. Add the Python install directory to the Windows
**system** `PATH`, then restart the Jenkins service so `python` is available to
builds. Telegram is used for alerts. Because your Jenkins controller is at
`localhost:8080`, this still runs on your laptop; the laptop must remain awake
and connected.

In Jenkins Credentials, add two **Secret text** credentials with these IDs:

- `bms-telegram-bot-token`
- `bms-telegram-chat-id`

Create a Pipeline job from this repository and run it once to load the
Jenkinsfile and activate its one-minute schedule. Each build checks the page
once and exits. If a check takes longer than one minute, the next build waits
in Jenkins' queue because concurrent builds are disabled. The `pcx-windows-agent`
node is not used by this pipeline.

The pipeline creates a project-local `.venv` and installs pinned dependencies
from `requirements.txt`. `webdriver-manager` downloads a compatible
ChromeDriver; the built-in node needs network access to download it.

## Run in GitHub Actions

The workflow in `.github/workflows/pcx-monitor.yml` checks the page every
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
on each passing run. When the page has fewer than the required matches, its
screenshot is uploaded to the run as the `pcx-monitor-screenshots` artifact for
7 days. Create the workflow on the repository's default branch to enable its
schedule.
