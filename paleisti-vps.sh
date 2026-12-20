#!/usr/bin/env bash
set -euo pipefail

export AGENT="agent-musuelektrenai-botas"
export TZ="Europe/Vilnius"
export GIT_SSH_COMMAND="ssh -i /root/.ssh/id_ed25519_me_github -o StrictHostKeyChecking=accept-new -o IdentitiesOnly=yes"

DIR="/opt/musuelektrenai-botas"
cd "$DIR"

# Užraktas, kad du cron paleidimai niekada nesikirstų
exec 9>"$DIR/.lock"
if ! flock -n 9; then
  exit 0
fi

# Pasirenkamas .env (GEMINI_API_KEY, TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID)
if [ -f "$DIR/.env" ]; then
  set -a
  # shellcheck disable=SC1091
  . "$DIR/.env"
  set +a
fi

git pull --rebase --autostash origin main >/dev/null 2>&1 || true

python3 -m botas.rinkti --isvestis pasiulymai --busena duomenys/matyti.json

for p in pasiulymai duomenys/matyti.json socialiniai-ruosiniai; do
  if [ -e "$p" ]; then
    git add "$p"
  fi
done

if ! git diff --cached --quiet; then
  git commit -m "Nauji Elektrėnų pasiūlymai iš VPS ($(date +%Y-%m-%d_%H:%M))" >/dev/null
  git push origin main >/dev/null
fi
