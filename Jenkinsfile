pipeline {
    agent {
        label 'linux-vm'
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
                sh 'python3 --version'
                sh 'if [ ! -x ".venv/bin/python" ]; then python3 -m venv .venv; fi'
                sh '".venv/bin/python" -m pip install -r requirements.txt'
            }
        }

        stage('Monitor BookMyShow') {
            steps {
                withCredentials([
                    string(credentialsId: 'bms-telegram-bot-token', variable: 'TELEGRAM_BOT_TOKEN'),
                    string(credentialsId: 'bms-telegram-chat-id', variable: 'TELEGRAM_CHAT_ID')
                ]) {
                    sh 'xvfb-run -a ".venv/bin/python" -u bookmyshow_pcx_monitor.py --once --require-telegram --no-desktop-alerts'
                }
            }
        }
    }
}
