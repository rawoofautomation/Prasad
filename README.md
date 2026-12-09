# BookMyShow PCX monitor

This Python script opens both BookMyShow booking pages in visible Chrome tabs,
counts exact occurrences of `PCX Screen`, and sends one Telegram alert per date
when the count reaches 2. The check repeats every 60 seconds by default; change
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
and the Jenkins agent process must run in a logged-in desktop session so visible
Chrome, the Windows popup, and `winsound` can work. A Windows service running in
Session 0 generally cannot display those desktop alerts.

In Jenkins Credentials, add two **Secret text** credentials with these IDs:

- `bms-telegram-bot-token`
- `bms-telegram-chat-id`

Create a Pipeline job from this repository and run it. The monitor is
intentionally continuous, so its build remains active until stopped. Aborting
the Jenkins build stops the monitor.

The pipeline creates a project-local `.venv` and installs pinned dependencies
from `requirements.txt`. `webdriver-manager` downloads a compatible
ChromeDriver; the agent needs network access to download it.
