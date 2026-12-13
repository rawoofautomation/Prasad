# BookMyShow Dolby Cinema monitor

The monitor checks the Allu Cinemas Kokapet Hyderabad booking pages for
December 14, 17, 18, 19, and 20, 2026. It opens a fresh Chrome session for each
date, checks the rendered page text for `DOLBY CINEMA` without regard to case,
then closes that session. When found, it sends a Telegram message containing
the date and URL. It retries unmatched dates every minute and exits after all
five dates have matched and their Telegram messages have been sent. If
BookMyShow returns an access-block page, the monitor reports that the page could
not be verified rather than treating it as a genuine zero match.

## Run locally on Windows

Install Python 3 and Google Chrome, then run:

```powershell
py -m pip install -r requirements.txt
$env:TELEGRAM_BOT_TOKEN = "your-bot-token"
$env:TELEGRAM_CHAT_ID = "your-chat-id"
py -u bookmyshow_pcx_monitor.py --require-telegram
```

Keep the bot token out of source control. Create a Telegram bot with
@BotFather, then send it a message before using the bot's chat ID.

## Run in Jenkins

The included `Jenkinsfile` runs on an Ubuntu VM agent labeled `linux-vm` and
checks each date once per build. It uses Xvfb, so no interactive desktop
session is needed. Install Java, Python 3, `python3-venv`, Google Chrome, and
`xvfb` on the VM.

In Jenkins Credentials, add two **Secret text** credentials with these IDs:

- `bms-telegram-bot-token`
- `bms-telegram-chat-id`

Create a Pipeline job from this repository and run it once to load the
Jenkinsfile and activate its one-minute schedule. Each build checks all five
pages once and exits. Matching dates send a Telegram message on each build.

The pipeline creates a project-local `.venv` and installs pinned dependencies
from `requirements.txt`. `webdriver-manager` downloads a compatible
ChromeDriver; the VM agent needs network access to download it. Selenium Grid
is not required for this single-browser monitor.

## Run in GitHub Actions

The workflow in `.github/workflows/pcx-monitor.yml` starts on pushes to `main`
or when manually started from the Actions tab. It checks each unmatched date
every minute and sends one Telegram message per date after a successful match.
Add these repository **Actions secrets** under Settings → Secrets and variables
→ Actions:

- `TELEGRAM_BOT_TOKEN`
- `TELEGRAM_CHAT_ID`

The workflow runs headless on a GitHub-hosted Ubuntu runner. GitHub-hosted jobs
have a six-hour maximum runtime; if all dates have not matched by then, start
the workflow again manually.
