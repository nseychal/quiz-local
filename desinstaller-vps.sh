#!/usr/bin/env bash
# Retire quiz-local du VPS :  sudo bash quiz-local/desinstaller-vps.sh
# Ne touche qu'à ce que installer-vps.sh a créé. Caddy, s'il a été installé
# pour le quiz, reste installé mais retrouve sa configuration d'origine.
set -euo pipefail

CADDYFILE=/etc/caddy/Caddyfile
MARQUE="# géré par quiz-local"

[ "$(id -u)" -eq 0 ] || { echo "Lance ce script avec sudo." >&2; exit 1; }

systemctl disable --now quiz-local 2>/dev/null || true
rm -f /etc/systemd/system/quiz-local.service
systemctl daemon-reload
rm -rf /opt/quiz-local /etc/quiz-local

if grep -qF "$MARQUE" "$CADDYFILE" 2>/dev/null; then
  if [ -f "$CADDYFILE.avant-quiz-local" ]; then
    mv "$CADDYFILE.avant-quiz-local" "$CADDYFILE"
    systemctl restart caddy 2>/dev/null || true
  else
    rm -f "$CADDYFILE"
    systemctl disable --now caddy 2>/dev/null || true
  fi
  echo "Caddy reste installé (pour le retirer : sudo apt-get remove caddy)."
fi

echo "quiz-local est désinstallé. Si tu avais ouvert le port dans ufw : sudo ufw delete allow 8000/tcp"
