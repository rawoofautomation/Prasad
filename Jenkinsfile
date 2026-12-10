pipeline {
    agent {
        label 'built-in'
    }

    options {
        timestamps()
        disableConcurrentBuilds()
    }

    triggers {
        cron('H/1 * * * *')
    }

    stages {
        stage('Prepare Python environment') {
            steps {
                bat 'python --version'
                bat 'if not exist ".venv\\Scripts\\python.exe" python -m venv .venv'
                bat '".venv\\Scripts\\python.exe" -m pip install -r requirements.txt'
            }
        }

        stage('Monitor BookMyShow') {
            steps {
                withCredentials([
                    string(credentialsId: 'bms-telegram-bot-token', variable: 'TELEGRAM_BOT_TOKEN'),
                    string(credentialsId: 'bms-telegram-chat-id', variable: 'TELEGRAM_CHAT_ID')
                ]) {
                    bat '".venv\\Scripts\\python.exe" -u bookmyshow_pcx_monitor.py --once --headless --require-telegram --no-desktop-alerts'
                }
            }
        }
    }
}
