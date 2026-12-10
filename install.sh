#!/usr/bin/env bash
#
# Installation de Taskflow sur un conteneur LXC Debian/Ubuntu.
# A lancer en root depuis le dossier decompresse :
#
#     bash install.sh
#
set -euo pipefail

APP_DIR="/opt/taskflow"
APP_USER="taskflow"
SERVICE="taskflow"
PORT="8000"

# --- couleurs de sortie (desactivees si la sortie n'est pas un terminal) ---
if [ -t 1 ]; then B="\033[1m"; G="\033[32m"; Y="\033[33m"; R="\033[31m"; N="\033[0m";
else B=""; G=""; Y=""; R=""; N=""; fi

step()  { echo -e "\n${B}==> $*${N}"; }
ok()    { echo -e "    ${G}ok${N} $*"; }
warn()  { echo -e "    ${Y}!${N}  $*"; }
die()   { echo -e "\n${R}Echec :${N} $*" >&2; exit 1; }

[ "$(id -u)" -eq 0 ] || die "lance ce script en root (ou avec sudo)."

SRC_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
[ -f "$SRC_DIR/requirements.txt" ] || die "lance le script depuis le dossier decompresse."

# ---------------------------------------------------------------- 1. paquets
step "Installation des paquets systeme"
export DEBIAN_FRONTEND=noninteractive
apt-get update -qq
apt-get install -y -qq python3 python3-venv python3-pip sqlite3 ca-certificates
ok "python3 $(python3 -V | cut -d' ' -f2), sqlite3, pip"

# ---------------------------------------------------------------- 2. fuseau
step "Fuseau horaire"
CURRENT_TZ="$(timedatectl show -p Timezone --value 2>/dev/null || echo inconnu)"
if { [ "$CURRENT_TZ" = "UTC" ] || [ "$CURRENT_TZ" = "Etc/UTC" ]; } && [ -n "${TASKFLOW_NONINTERACTIVE:-}" ]; then
  # Lance depuis le bouton « Mettre a jour » : personne pour repondre, et
  # changer le fuseau sans le demander deplacerait tous les rappels.
  warn "le conteneur est en UTC : fuseau laisse tel quel (installation automatique)."
elif [ "$CURRENT_TZ" = "UTC" ] || [ "$CURRENT_TZ" = "Etc/UTC" ]; then
  warn "le conteneur est en UTC."
  echo    "    Les echeances sont stockees en heure locale du serveur :"
  echo    "    laisser UTC decalerait tous tes rappels."
  read -rp "    Fuseau a appliquer (ex. Europe/Paris, vide = rester en UTC) : " TZ_INPUT || true
  if [ -n "${TZ_INPUT:-}" ]; then
    timedatectl set-timezone "$TZ_INPUT"
    ok "fuseau : $(timedatectl show -p Timezone --value)"
  else
    warn "fuseau laisse en UTC"
  fi
else
  ok "fuseau deja regle : $CURRENT_TZ"
fi

# ---------------------------------------------------------------- 3. compte
step "Compte de service"
if id "$APP_USER" >/dev/null 2>&1; then
  ok "l'utilisateur $APP_USER existe deja"
else
  adduser --system --group --home "$APP_DIR" --no-create-home "$APP_USER"
  ok "utilisateur $APP_USER cree (sans shell de connexion)"
fi

# ---------------------------------------------------------------- 4. fichiers
step "Copie des fichiers vers $APP_DIR"
mkdir -p "$APP_DIR"

# Donnees ecrites par le service (base SQLite + WAL, pieces jointes). Elles
# vivent dans data/, le SEUL endroit que l'utilisateur taskflow peut ecrire :
# tout le reste (code, .venv, scripts, .env) appartient a root, pour que le
# service, meme compromis, ne puisse pas modifier ce que root execute lors
# d'une mise a jour.
mkdir -p "$APP_DIR/data"
# Migration depuis l'ancienne disposition (base et uploads a la racine).
for f in taskflow.db taskflow.db-wal taskflow.db-shm; do
  [ -f "$APP_DIR/$f" ] && [ ! -e "$APP_DIR/data/$f" ] && mv -f "$APP_DIR/$f" "$APP_DIR/data/$f" || true
done
if [ -d "$APP_DIR/uploads" ] && [ ! -e "$APP_DIR/data/uploads" ]; then
  mv -f "$APP_DIR/uploads" "$APP_DIR/data/uploads"
fi
for b in "$APP_DIR"/taskflow.db.avant-*; do
  [ -e "$b" ] && mv -f "$b" "$APP_DIR/data/" || true
done

# Sauvegarde de la base avant toute mise a jour. Le schema evolue d'une
# version a l'autre (colonnes et tables ajoutees au demarrage) : cette copie
# est le seul retour arriere possible si quelque chose se passe mal.
if [ -f "$APP_DIR/data/taskflow.db" ]; then
  BACKUP="$APP_DIR/data/taskflow.db.avant-$(date +%Y%m%d-%H%M%S)"
  if command -v sqlite3 >/dev/null 2>&1; then
    sqlite3 "$APP_DIR/data/taskflow.db" ".backup '$BACKUP'"
  else
    cp "$APP_DIR/data/taskflow.db" "$BACKUP"
  fi
  ok "base sauvegardee : $BACKUP"

  # On ne garde que les KEEP_BACKUPS plus recentes. Sans ca, chaque
  # deploiement laisse une copie de plus : au bout de trente mises a jour,
  # trente bases completes dormaient dans /opt/taskflow.
  #
  #   ls -1t   liste du plus recent au plus ancien, un par ligne
  #   tail -n +N  saute les N-1 premieres lignes -> ne reste que le surplus
  KEEP_BACKUPS=2
  OLD="$(ls -1t "$APP_DIR"/data/taskflow.db.avant-* 2>/dev/null | tail -n +$((KEEP_BACKUPS + 1)))"
  if [ -n "$OLD" ]; then
    echo "$OLD" | while IFS= read -r file; do rm -f "$file"; done
    ok "$(echo "$OLD" | wc -l) ancienne(s) sauvegarde(s) effacee(s), $KEEP_BACKUPS conservees"
  fi
fi

# Dossier des pieces jointes, dans data/ (voir plus haut).
mkdir -p "$APP_DIR/data/uploads"

if [ "$SRC_DIR" != "$APP_DIR" ]; then
  # On remplace le dossier app/ au lieu de copier par-dessus : sinon
  # « cp -r src/app dest/ » creerait dest/app/app quand dest/app existe deja,
  # et les fichiers supprimes entre deux versions resteraient en place.
  rm -rf "$APP_DIR/app"
  cp -r "$SRC_DIR/app" "$APP_DIR/app"
  cp "$SRC_DIR/requirements.txt" "$SRC_DIR/taskflow.service" "$SRC_DIR/.env.example" "$APP_DIR/"
  # Fichiers d'appoint. Le « || true » n'est pas decoratif : sous `set -e`,
  # une liste « [ -f X ] && cp » qui echoue parce que X n'existe pas fait
  # sortir le script en cours d'installation, avec le service arrete et le
  # dossier app/ deja remplace.
  for extra in reset_password.py delete_account.py feedback.py reapply_deletions.py send_changelog.py README.md CHANGELOG.md RESTAURATION.md test_correctifs.py; do
    [ -f "$SRC_DIR/$extra" ] && cp "$SRC_DIR/$extra" "$APP_DIR/" || true
  done
fi
ok "code deploye"

# ---------------------------------------------------------------- 5. venv
step "Environnement Python isole"
cd "$APP_DIR"
# Reconstruit a neuf a chaque installation. Il appartient a root et tourne en
# root lors des mises a jour : le reconstruire efface tout ce que le service
# aurait pu y glisser, et garantit qu'il reste la propriete de root.
rm -rf .venv
python3 -m venv .venv
.venv/bin/pip install --upgrade pip --quiet
.venv/bin/pip install -r requirements.txt --quiet
ok "$(.venv/bin/pip list 2>/dev/null | wc -l) paquets installes dans $APP_DIR/.venv (root)"

# ---------------------------------------------------------------- 6. config
step "Fichier de configuration"
if [ -f "$APP_DIR/.env" ]; then
  ok ".env existant conserve"
  # Mise a niveau des seules valeurs devenues fausses (v2.4) : la base et les
  # pieces jointes vivent desormais dans data/. Une valeur personnalisee qui
  # pointe ailleurs est laissee telle quelle.
  # Fonction : remplace la ligne CLE=... si elle existe, sinon l'ajoute.
  regle() {
    if grep -q "^$1=" "$APP_DIR/.env"; then
      sed -i "s|^$1=.*|$1=$2|" "$APP_DIR/.env"
    else
      printf '\n%s=%s\n' "$1" "$2" >> "$APP_DIR/.env"
    fi
  }
  DB_ACTUELLE="$(grep -m1 '^DATABASE_URL=' "$APP_DIR/.env" | cut -d= -f2- || true)"
  case "$DB_ACTUELLE" in
    ""|"sqlite:///./taskflow.db"|"sqlite:///taskflow.db"|"sqlite:////opt/taskflow/taskflow.db")
      regle DATABASE_URL "sqlite:///./data/taskflow.db"
      ok "DATABASE_URL -> data/taskflow.db" ;;
  esac
  UP_ACTUEL="$(grep -m1 '^UPLOAD_DIR=' "$APP_DIR/.env" | cut -d= -f2- || true)"
  case "$UP_ACTUEL" in
    ""|"./uploads"|"uploads"|"/opt/taskflow/uploads")
      regle UPLOAD_DIR "./data/uploads"
      ok "UPLOAD_DIR -> data/uploads" ;;
  esac
  # Cle absente ou laissee a sa valeur d'exemple : depuis la v2.4 le service
  # refuse de demarrer avec. On en genere une (les sessions ouvertes sont
  # perdues : chacun se reconnecte une fois).
  CLE="$(grep -m1 '^SECRET_KEY=' "$APP_DIR/.env" | cut -d= -f2- || true)"
  case "$CLE" in
    ""|"remplace-moi"|"change-moi-absolument")
      regle SECRET_KEY "$(python3 -c 'import secrets; print(secrets.token_hex(32))')"
      warn "SECRET_KEY etait vide ou d'exemple : nouvelle cle generee (reconnexion necessaire)" ;;
  esac
else
  cp "$APP_DIR/.env.example" "$APP_DIR/.env"
  SECRET="$(python3 -c 'import secrets; print(secrets.token_hex(32))')"
  # Base et pieces jointes dans data/ (le dossier ecrit par le service).
  sed -i "s|^DATABASE_URL=.*|DATABASE_URL=sqlite:///./data/taskflow.db|" "$APP_DIR/.env"
  sed -i "s|^UPLOAD_DIR=.*|UPLOAD_DIR=./data/uploads|" "$APP_DIR/.env"
  IP="$(hostname -I 2>/dev/null | awk '{print $1}')"
  [ -n "$IP" ] || IP="127.0.0.1"
  sed -i "s|^SECRET_KEY=.*|SECRET_KEY=${SECRET}|" "$APP_DIR/.env"
  ok "cle de session generee (32 octets aleatoires)"

  # BASE_URL n'est remplacee par l'IP locale que si le modele porte encore une
  # adresse d'exemple. Un domaine public deja renseigne dans .env.example est
  # le choix delibere de celui qui prepare l'archive : l'ecraser par une IP
  # privee casserait le flux agenda et les liens des mails.
  CURRENT_URL="$(grep -m1 '^BASE_URL=' "$APP_DIR/.env" | cut -d= -f2-)"
  case "$CURRENT_URL" in
    ""|*192.168.*|*localhost*|*mondomaine*)
      sed -i "s|^BASE_URL=.*|BASE_URL=http://${IP}:${PORT}|" "$APP_DIR/.env"
      ok "BASE_URL detectee : http://${IP}:${PORT}"
      ;;
    *)
      ok "BASE_URL conservee : ${CURRENT_URL}"
      ;;
  esac
fi
# Reglages apparus apres la creation du .env : on ne touche a aucune valeur
# existante, on ajoute seulement les cles absentes, avec la valeur du modele.
for KEY in CHANGELOG_EMAIL; do
  if ! grep -q "^${KEY}=" "$APP_DIR/.env"; then
    LINE="$(grep -m1 "^${KEY}=" "$APP_DIR/.env.example" || true)"
    if [ -n "$LINE" ]; then
      printf '\n%s\n' "$LINE" >> "$APP_DIR/.env"
      ok "reglage ajoute au .env : $LINE"
    fi
  fi
done
# Droits. Regle de base : root execute le code, le service n'ecrit que ses
# donnees. Si le service (compromis) pouvait modifier le code, le .venv ou
# .env, il suffirait de prendre l'application pour prendre le conteneur lors
# de la mise a jour suivante, qui tourne en root.
chown -R root:root "$APP_DIR"                 # tout a root par defaut...
find "$APP_DIR" -type d -exec chmod 755 {} +
find "$APP_DIR" -type f -exec chmod 644 {} +
chmod 755 "$APP_DIR/.venv/bin/"* 2>/dev/null || true
# ...sauf les donnees, que seul le service ecrit.
chown -R "$APP_USER:$APP_USER" "$APP_DIR/data"
chmod 700 "$APP_DIR/data"
# .env : lisible par le service (secrets SMTP, cle), modifiable par root seul.
chown root:"$APP_USER" "$APP_DIR/.env"
chmod 640 "$APP_DIR/.env"
# Le dossier des archives de mise a jour reste a root, et lui seul : ce qui
# s'y trouve est installe EN ROOT par le bouton « Mettre a jour ». Si
# l'application pouvait y ecrire, prendre le controle de l'application
# suffirait a prendre le controle du conteneur.
mkdir -p "$APP_DIR/updates"
chown -R root:root "$APP_DIR/updates"
chmod 755 "$APP_DIR/updates"
ok "droits : code et .venv a root, donnees a $APP_USER, .env lisible par $APP_USER seul"

# Dossiers que le service doit pouvoir ecrire en dehors de data/. Ils sont
# crees ici, AVANT le demarrage : avec ProtectSystem=strict, systemd refuse de
# lancer le service si un dossier de ReadWritePaths n'existe pas.
#   /var/lib/taskflow-update            root, 755 : statut et journal (lus par l'appli)
#   /var/lib/taskflow-update/request    taskflow, 700 : l'appli y depose sa demande
#   /var/lib/taskflow-journal           taskflow, 750 : journal des suppressions
UPD_BASE="/var/lib/taskflow-update"
mkdir -p "$UPD_BASE/request"
chown root:root "$UPD_BASE"; chmod 755 "$UPD_BASE"
chown "$APP_USER:$APP_USER" "$UPD_BASE/request"; chmod 700 "$UPD_BASE/request"
mkdir -p /var/lib/taskflow-journal
chown "$APP_USER:$APP_USER" /var/lib/taskflow-journal; chmod 750 /var/lib/taskflow-journal
# Journal place ailleurs dans .env (par exemple sur un montage de l'hote) :
# son dossier est ajoute aux chemins inscriptibles du service.
JOURNAL="$(grep -m1 '^DELETION_LOG_PATH=' "$APP_DIR/.env" | cut -d= -f2- || true)"
JOURNAL_DIR="$(dirname "${JOURNAL:-/var/lib/taskflow-journal/x}")"
mkdir -p "/etc/systemd/system/${SERVICE}.service.d"
if [ -n "$JOURNAL" ] && [ "$JOURNAL_DIR" != "/var/lib/taskflow-journal" ]; then
  mkdir -p "$JOURNAL_DIR" && chown "$APP_USER:$APP_USER" "$JOURNAL_DIR" || true
  printf '[Service]\nReadWritePaths=-%s\n' "$JOURNAL_DIR" > "/etc/systemd/system/${SERVICE}.service.d/journal.conf"
  ok "journal des suppressions : $JOURNAL_DIR ajoute aux chemins inscriptibles"
else
  rm -f "/etc/systemd/system/${SERVICE}.service.d/journal.conf"
fi

# ---------------------------------------------------------------- 7. service
step "Service systemd"
cp "$APP_DIR/taskflow.service" /etc/systemd/system/

# Adresse d'ecoute. Par defaut 0.0.0.0 : l'application est joignable depuis
# tout le reseau local, ce qu'on veut sur un homelab. Des qu'elle passe
# derriere Cloudflare Tunnel ou un reverse proxy, elle n'a plus aucune raison
# d'etre exposee directement -- le tunnel se connecte en local.
#
# Le drop-in surcharge ExecStart sans toucher au fichier d'unite livre : une
# mise a jour ne l'ecrase donc pas.
DROPIN="/etc/systemd/system/${SERVICE}.service.d"
# Un drop-in cree par une ancienne version remplace ExecStart SANS
# --no-access-log : le journal d'acces revenait alors, avec les jetons du flux
# agenda dans chaque URL. On ajoute l'option si elle manque, sans toucher au
# reste de la ligne (adresse d'ecoute choisie par l'administrateur).
#   grep -q -- X   cherche X sans afficher ; « -- » car X commence par un tiret
#   sed -i '/motif/ s|$| ajout|'   ajoute en fin des seules lignes du motif
if [ -f "$DROPIN/listen.conf" ] && ! grep -q -- '--no-access-log' "$DROPIN/listen.conf"; then
  sed -i '/^ExecStart=\/opt/ s|$| --no-access-log|' "$DROPIN/listen.conf"
  warn "drop-in corrige : --no-access-log ajoute (le journal d'acces etait actif)"
fi
if [ -f "$DROPIN/listen.conf" ]; then
  ok "adresse d'ecoute deja personnalisee ($(grep -o '\-\-host [0-9.]*' "$DROPIN/listen.conf" | head -1))"
else
  mkdir -p "$DROPIN"
  cat > "$DROPIN/listen.conf" <<'DROP'
# Ecoute restreinte a la machine elle-meme.
# Pour revenir a un acces direct depuis le reseau local :
#   rm /etc/systemd/system/taskflow.service.d/listen.conf
#   systemctl daemon-reload && systemctl restart taskflow
[Service]
ExecStart=
ExecStart=/opt/taskflow/.venv/bin/uvicorn app.main:app --host 0.0.0.0 --port 8000 --no-access-log
DROP
  ok "drop-in cree (ecoute inchangee : 0.0.0.0)"
  warn "avant d'exposer le service, remplace 0.0.0.0 par 127.0.0.1 :"
  echo  "      nano $DROPIN/listen.conf"
  echo  "      systemctl daemon-reload && systemctl restart $SERVICE"
fi

systemctl daemon-reload
systemctl enable "$SERVICE" --quiet
systemctl restart "$SERVICE"
sleep 3

if systemctl is-active --quiet "$SERVICE"; then
  ok "service actif, demarrage automatique au boot active"
else
  echo
  journalctl -u "$SERVICE" -n 25 --no-pager
  die "le service n'a pas demarre (logs ci-dessus)."
fi

# ---------------------------------------------------------------- 7b. mises a jour
step "Mise a jour depuis l'interface"
# (dossiers /var/lib/taskflow-update et taskflow-journal : crees avant le
# demarrage du service, plus haut)

# Copie puis renommage : si c'est ce script qui tourne (mise a jour lancee
# depuis le bouton), bash le lit au fil de l'execution. Ecraser le fichier en
# place lui ferait lire la suite dans la nouvelle version, en plein milieu.
install -m 755 -o root -g root "$SRC_DIR/taskflow-update.sh" /usr/local/sbin/.taskflow-update.new
mv -f /usr/local/sbin/.taskflow-update.new /usr/local/sbin/taskflow-update

cat > /etc/systemd/system/taskflow-update.service <<'UNIT'
[Unit]
Description=Taskflow - application d'une mise a jour demandee depuis l'interface
# Unite distincte de taskflow.service : install.sh redemarre l'application,
# ce qui tuerait la mise a jour si elle tournait a l'interieur.
After=network-online.target

[Service]
Type=oneshot
ExecStart=/usr/local/sbin/taskflow-update
TimeoutStartSec=15min
UNIT

cat > /etc/systemd/system/taskflow-update.path <<'UNIT'
[Unit]
Description=Taskflow - surveille les demandes de mise a jour

[Path]
PathExists=/var/lib/taskflow-update/request/pending
Unit=taskflow-update.service

[Install]
WantedBy=multi-user.target
UNIT

systemctl daemon-reload
systemctl enable --now taskflow-update.path --quiet
ok "bouton Mettre a jour actif (archives a deposer dans $APP_DIR/updates/)"

# ---------------------------------------------------------------- 8. controle
step "Verification"
# /healthz lit la vraie base et verifie le planificateur (depuis la 2.6).
# Jusqu'a 30 essais, une seconde d'ecart : le service peut mettre quelques
# secondes a ouvrir la base apres un redemarrage. Un echec ARRETE
# l'installation (code de sortie 1) : avant la 2.6, « curl ... && ok »
# laissait passer une application qui ne repondait pas -- sous set -e, une
# commande qui echoue a gauche d'un && n'arrete pas le script.
# Lancee depuis le bouton, cette sortie en echec declenche le retour
# automatique a la version precedente (taskflow-update.sh).
SANTE="$(python3 - "$PORT" <<'PY'
import json, sys, time, urllib.request, urllib.error
url = f"http://127.0.0.1:{sys.argv[1]}/healthz"
dernier = "pas de reponse"
for _ in range(30):
    try:
        with urllib.request.urlopen(url, timeout=3) as r:
            print("ok"); sys.exit(0)
    except urllib.error.HTTPError as e:
        dernier = f"HTTP {e.code} {e.read()[:200].decode(errors='replace')}"
    except Exception as e:
        dernier = str(e)
    time.sleep(1)
print(dernier)
PY
)" || true
if [ "$SANTE" = "ok" ]; then
  ok "l'application repond et lit sa base (http://127.0.0.1:${PORT}/healthz)"
else
  echo
  journalctl -u "$SERVICE" -n 25 --no-pager || true
  die "l'application ne repond pas correctement : $SANTE"
fi

# ---------------------------------------------------------------- 9. journal
step "Journal des modifications"
# Envoye a CHANGELOG_EMAIL par le SMTP du .env : tout l'historique la
# premiere fois, puis seulement les nouveautes. Un echec n'arrete pas
# l'installation -- le service tourne deja -- et l'envoi sera retente.
cd "$APP_DIR"
# Lance en tant que taskflow, pas en root : send_changelog.py importe le code
# de l'application et lit .env ; rien de tout cela ne doit s'executer en root
# depuis un emplacement que le service pourrait un jour modifier. Son marqueur
# .changelog_sent s'ecrit dans data/, le dossier du service.
if runuser -u "$APP_USER" -- "$APP_DIR/.venv/bin/python" send_changelog.py --state "$APP_DIR/data/.changelog_sent"; then
  ok "journal : ${APP_DIR}/CHANGELOG.md"
else
  warn "journal non envoye (voir le message ci-dessus), il repartira a la prochaine installation"
fi

IP="$(hostname -I 2>/dev/null | awk '{print $1}')"; [ -n "$IP" ] || IP="127.0.0.1"

printf '%b' "

${B}Installation terminee.${N}

  Ouvre  ${B}http://${IP}:${PORT}${N}  et cree ton compte
  (sur une instance neuve, le premier compte s'inscrit librement).

Ensuite :

  1. Declare ce compte administrateur : les personnes suivantes passeront
     par une demande d'acces que tu acceptes (Reglages > A propos)
       nano ${APP_DIR}/.env        -> ADMIN_EMAIL=ton@adresse
       systemctl restart ${SERVICE}
     Autres choix : REGISTRATION_MODE=open (inscription libre) ou closed.

  2. Avant toute exposition publique (Cloudflare Tunnel, reverse proxy)
       nano ${APP_DIR}/.env        -> TRUSTED_PROXIES=ip.de.cloudflared
       nano ${APP_DIR}/.env        -> SECURE_COOKIES=true
       nano /etc/systemd/system/${SERVICE}.service.d/listen.conf   -> 127.0.0.1
       systemctl daemon-reload && systemctl restart ${SERVICE}

  3. Active l'envoi des mails (sinon les rappels vont dans les logs)
       nano ${APP_DIR}/.env        -> SMTP_HOST, SMTP_USER, SMTP_PASSWORD
       systemctl restart ${SERVICE}
       puis page Reglages -> "Envoyer un mail de test"

Mises a jour suivantes (sans ligne de commande sur le serveur) :

  1. Depuis ton PC, depose l'archive dans ${APP_DIR}/updates/ :
       scp taskflow-vX.Y.tar.gz root@${IP}:${APP_DIR}/updates/
  2. Dans Taskflow, avec le compte ADMIN_EMAIL :
       Reglages -> A propos -> Mettre a jour
  Suivi : journalctl -u taskflow-update -f    (ou le journal affiche sur la page)

Commandes utiles :

  journalctl -u ${SERVICE} -f          suivre les logs en direct
  systemctl restart ${SERVICE}         appliquer une modification du .env
  systemctl status ${SERVICE}          etat du service
  sqlite3 ${APP_DIR}/data/taskflow.db ".backup /root/taskflow.db"   sauvegarde
  cd ${APP_DIR} && runuser -u ${APP_USER} -- .venv/bin/python test_correctifs.py   tests
  cd ${APP_DIR} && runuser -u ${APP_USER} -- .venv/bin/python reset_password.py ADRESSE
                                       reinitialiser un mot de passe oublie
  cd ${APP_DIR} && runuser -u ${APP_USER} -- .venv/bin/python delete_account.py ADRESSE
                                       supprimer un compte (sans argument : la liste)
  cd ${APP_DIR} && runuser -u ${APP_USER} -- .venv/bin/python feedback.py
                                       lire les retours des utilisateurs
  cd ${APP_DIR} && runuser -u ${APP_USER} -- .venv/bin/python reapply_deletions.py
                                       apres restauration : rejouer les suppressions
  cd ${APP_DIR} && .venv/bin/python send_changelog.py --dry-run
                                       voir le journal des modifications sans l'envoyer
  cd ${APP_DIR} && .venv/bin/pip install -q pip-audit && .venv/bin/pip-audit -r requirements.txt
                                       verifier les failles connues des dependances

"
