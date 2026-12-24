#!/usr/bin/env bash
# Installe quiz-local sur un VPS Debian ou Ubuntu.
#
#   sudo bash quiz-local/installer-vps.sh mon-domaine.exemple.fr
#
# - Copie l'application dans /opt/quiz-local et crée le service systemd « quiz-local ».
# - Si les ports 80 et 443 sont libres et que Caddy n'est pas déjà installé :
#   installe Caddy et sert le quiz en HTTPS sur le domaine.
# - Sinon : ne touche à aucun service existant et sert le quiz en HTTP sur le port 8000.
#
# Réglages facultatifs :  QUIZ_PORT=8000   QUIZ_MODE=auto|http|https
# Le script peut être relancé sans risque : le code animateur et les questions
# déjà installés sont conservés.
set -euo pipefail

DOMAINE="${1:-}"
PORT="${QUIZ_PORT:-8000}"
MODE="${QUIZ_MODE:-auto}"
DEST=/opt/quiz-local
CONF=/etc/quiz-local
FICHIER_ENV="$CONF/quiz-local.env"
UNITE=/etc/systemd/system/quiz-local.service
CADDYFILE=/etc/caddy/Caddyfile
MARQUE="# géré par quiz-local"
SRC="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

dire()    { printf '\n==> %s\n' "$*"; }
echouer() { printf '\nERREUR : %s\n' "$*" >&2; exit 1; }

port_occupe() { ss -Hltn "sport = :$1" 2>/dev/null | grep -q .; }

# Interroge une adresse et réussit si /api/infos répond (sans dépendre de curl).
repond() {
  python3 - "$1" <<'PY' >/dev/null 2>&1
import json, sys, urllib.request
with urllib.request.urlopen(sys.argv[1] + "/api/infos", timeout=5) as r:
    assert json.load(r)["nom"] == "quiz-local"
PY
}

attendre() {  # attendre <adresse> <secondes>
  local i
  for ((i = 0; i < $2; i += 2)); do
    repond "$1" && return 0
    sleep 2
  done
  return 1
}

# ---------------------------------------------------------------- vérifications
[ "$(id -u)" -eq 0 ] || echouer "lance ce script avec sudo."
[ -n "$DOMAINE" ] || echouer "indique le domaine : sudo bash installer-vps.sh mon-domaine.exemple.fr"
[[ "$DOMAINE" =~ ^[A-Za-z0-9]([A-Za-z0-9.-]*[A-Za-z0-9])?$ ]] || echouer "domaine invalide : $DOMAINE"
[[ "$PORT" =~ ^[0-9]+$ ]] || echouer "QUIZ_PORT doit être un nombre."
case "$MODE" in auto|http|https) ;; *) echouer "QUIZ_MODE doit valoir auto, http ou https." ;; esac
command -v systemctl >/dev/null || echouer "systemd est introuvable sur cette machine."
command -v ss >/dev/null || echouer "la commande « ss » (paquet iproute2) est introuvable."
[ -f "$SRC/serveur.py" ] && [ -d "$SRC/web" ] || echouer "serveur.py et web/ doivent être à côté de ce script."

if ! command -v python3 >/dev/null; then
  dire "Installation de Python 3"
  apt-get update -qq
  DEBIAN_FRONTEND=noninteractive apt-get install -y -qq python3
fi

# Une installation précédente occupe peut-être le port : on l'arrête pour vérifier.
systemctl stop quiz-local 2>/dev/null || true
if port_occupe "$PORT"; then
  ss -Hltnp "sport = :$PORT" >&2 || true
  echouer "le port $PORT est déjà utilisé par un autre programme (relance avec QUIZ_PORT=8001 par exemple)."
fi

# ---------------------------------------------------------------- HTTP ou HTTPS
CADDY_A_NOUS=non
grep -qF "$MARQUE" "$CADDYFILE" 2>/dev/null && CADDY_A_NOUS=oui

if [ "$MODE" = auto ]; then
  if [ "$CADDY_A_NOUS" = oui ]; then
    MODE=https
  elif port_occupe 80 || port_occupe 443; then
    MODE=http
    dire "Les ports 80/443 sont déjà utilisés : rien n'est modifié de ce côté, le quiz sera servi en HTTP sur le port $PORT."
  elif command -v caddy >/dev/null; then
    MODE=http
    dire "Caddy est déjà installé avec sa propre configuration : je n'y touche pas, le quiz sera servi en HTTP sur le port $PORT."
  else
    MODE=https
  fi
elif [ "$MODE" = https ] && [ "$CADDY_A_NOUS" = non ]; then
  if port_occupe 80 || port_occupe 443 || command -v caddy >/dev/null; then
    echouer "HTTPS demandé, mais les ports 80/443 sont pris ou Caddy est déjà configuré pour autre chose."
  fi
fi

if [ "$MODE" = https ]; then
  ECOUTE=127.0.0.1
  ADRESSE="https://$DOMAINE"
else
  ECOUTE='*'
  ADRESSE="http://$DOMAINE:$PORT"
fi

# ---------------------------------------------------------------- application
dire "Copie de l'application dans $DEST"
install -d -m 755 "$DEST" "$DEST/web"
install -m 644 "$SRC/serveur.py" "$DEST/serveur.py"
install -m 644 "$SRC"/web/* "$DEST/web/"
if [ -f "$DEST/questions.json" ]; then
  echo "    questions.json déjà présent : conservé."
else
  install -m 644 "$SRC/questions.json" "$DEST/questions.json"
fi

CODE=""
if [ -f "$FICHIER_ENV" ]; then
  CODE="$(sed -n 's/^QUIZ_CODE_ANIMATEUR=//p' "$FICHIER_ENV" | head -n 1)"
fi
if [ -z "$CODE" ]; then
  CODE="$(python3 -c 'import secrets; print("".join(secrets.choice("ABCDEFGHJKMNPQRSTUVWXYZ23456789") for _ in range(8)))')"
fi

install -d -m 755 "$CONF"
umask 077
cat >"$FICHIER_ENV" <<EOF
QUIZ_HOTE=$ECOUTE
QUIZ_PORT=$PORT
QUIZ_CODE_ANIMATEUR=$CODE
QUIZ_ADRESSE_PUBLIQUE=$ADRESSE
EOF
umask 022
chmod 600 "$FICHIER_ENV"

dire "Création du service systemd quiz-local"
cat >"$UNITE" <<EOF
[Unit]
Description=quiz-local (quiz multijoueur)
After=network-online.target
Wants=network-online.target

[Service]
EnvironmentFile=$FICHIER_ENV
ExecStart=/usr/bin/env python3 $DEST/serveur.py
Restart=on-failure
RestartSec=3
DynamicUser=yes
NoNewPrivileges=yes
ProtectSystem=strict
ProtectHome=yes
PrivateTmp=yes
PrivateDevices=yes

[Install]
WantedBy=multi-user.target
EOF
systemctl daemon-reload
systemctl enable quiz-local >/dev/null 2>&1
systemctl restart quiz-local

if ! attendre "http://127.0.0.1:$PORT" 20; then
  journalctl -u quiz-local -n 30 --no-pager >&2 || true
  echouer "le service quiz-local ne répond pas (journal ci-dessus)."
fi
echo "    Le service répond sur le port $PORT."

# ---------------------------------------------------------------- HTTPS (Caddy)
if [ "$MODE" = https ]; then
  if ! command -v caddy >/dev/null; then
    dire "Installation de Caddy"
    apt-get update -qq
    if ! DEBIAN_FRONTEND=noninteractive apt-get install -y -qq caddy; then
      echouer "impossible d'installer Caddy. Le quiz tourne mais n'est pas joignable de l'extérieur.
Pour le servir en HTTP : sudo QUIZ_MODE=http bash $SRC/installer-vps.sh $DOMAINE"
    fi
  fi
  dire "Configuration de Caddy pour $DOMAINE"
  if [ -f "$CADDYFILE" ] && [ "$CADDY_A_NOUS" = non ]; then
    cp -p "$CADDYFILE" "$CADDYFILE.avant-quiz-local"
  fi
  install -d -m 755 /etc/caddy
  cat >"$CADDYFILE" <<EOF
$MARQUE (relancer installer-vps.sh plutôt que modifier ce fichier)
$DOMAINE {
	encode gzip
	reverse_proxy 127.0.0.1:$PORT
}
EOF
  systemctl enable caddy >/dev/null 2>&1 || true
  systemctl restart caddy || true

  echo "    Attente du certificat HTTPS (jusqu'à 90 s)…"
  if ! attendre "https://$DOMAINE" 90; then
    printf '\n--- 40 dernières lignes du journal de Caddy ---\n' >&2
    journalctl -u caddy -n 40 --no-pager >&2 || true
    echouer "le HTTPS ne répond pas sur https://$DOMAINE (journal de Caddy ci-dessus).
Rien d'autre n'a été modifié. Causes fréquentes : le domaine ne pointe pas vers ce
serveur, ou les ports 80/443 sont fermés par un pare-feu.
Pour passer en HTTP sur le port $PORT : sudo bash $SRC/desinstaller-vps.sh
puis : sudo QUIZ_MODE=http bash $SRC/installer-vps.sh $DOMAINE"
  fi
fi

# ---------------------------------------------------------------- pare-feu (HTTP)
if [ "$MODE" = http ]; then
  if command -v ufw >/dev/null && ufw status 2>/dev/null | grep -q '^Status: active'; then
    dire "Pare-feu ufw actif : ouverture du port $PORT/tcp"
    ufw allow "$PORT/tcp" >/dev/null
  elif { command -v nft >/dev/null && nft list ruleset 2>/dev/null | grep -q 'policy drop'; } ||
       { command -v iptables >/dev/null && iptables -S INPUT 2>/dev/null | grep -q -- '-P INPUT DROP'; }; then
    printf '\nATTENTION : un pare-feu filtre les connexions entrantes et je ne le modifie pas.\n'
    printf 'Ouvre le port %s/tcp toi-même si le quiz est injoignable de l'"'"'extérieur.\n' "$PORT"
  fi
fi

# ---------------------------------------------------------------- résumé
cat <<EOF

============================================================
 quiz-local est installé.

   Joueurs        : $ADRESSE/
   Animateur      : $ADRESSE/animateur
   Code animateur : $CODE

 Service  : systemctl status quiz-local
 Journal  : journalctl -u quiz-local -e
 Questions: $DEST/questions.json  (puis « Nouvelle partie » côté animateur)
============================================================
EOF
