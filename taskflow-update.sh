#!/usr/bin/env bash
#
# Applique une mise a jour demandee depuis Taskflow (Reglages > A propos).
#
# Installe par install.sh dans /usr/local/sbin/taskflow-update et lance par
# systemd (taskflow-update.service), en root, quand la page d'administration
# depose une demande. Ne se lance pas a la main en temps normal ; pour
# forcer : systemctl start taskflow-update.service.
#
# Separation des roles :
#   /opt/taskflow/updates/            archives, ecriture root seulement (scp)
#   /var/lib/taskflow-update/request/ la demande, ecrite par l'application
#   /var/lib/taskflow-update/         statut et journal, ecrits par root
#
# L'application ne peut donc que CHOISIR une archive deja deposee par root.
# Elle ne peut ni en fournir une, ni ecrire la ou ce script ecrit : un lien
# symbolique pose dans un dossier qu'elle controle ferait sinon ecrire root
# n'importe ou sur le disque.
#
# Depuis la 3.9.0, la demande peut aussi etre « github:vX.Y.Z ». C'est alors
# CE script, en root, qui telecharge l'archive de la release (fichier
# taskflow-vX.Y.Z.tar.gz joint a la release) depuis le depot lu dans .env
# (UPDATE_REPO, jeton facultatif UPDATE_GITHUB_TOKEN pour un depot prive),
# verifie son empreinte sha256 quand GitHub ou la release la fournit, la range
# dans updates/, puis suit exactement le meme chemin qu'une archive deposee
# par scp. L'application ne choisit qu'un numero de version : ni l'adresse,
# ni le depot.
#
set -euo pipefail
umask 022

BASE="${TASKFLOW_UPDATE_BASE:-/var/lib/taskflow-update}"
APP="${TASKFLOW_APP_DIR:-/opt/taskflow}"
UPDATES="${TASKFLOW_UPDATES_DIR:-/opt/taskflow/updates}"
INSTALL_CMD="${TASKFLOW_INSTALL_CMD:-bash install.sh}"
KEEP="${TASKFLOW_UPDATES_KEEP:-3}"
GITHUB_API="${TASKFLOW_GITHUB_API:-https://api.github.com}"
REQ="$BASE/request/pending"
STATUS="$BASE/status.json"
LOG="$BASE/update.log"
# taskflow-v3.9.0.tar.gz (taskflow-light-v2.1.1.tar.gz avant la publication
# sur GitHub, toujours accepte), ou l'ancien nom date (avant la v2.1.1),
# accepte pour pouvoir revenir a une archive anterieure.
NOM_VALIDE='^taskflow(-light)?-(v([0-9]+\.[0-9]+(\.[0-9]+)?)|([0-9]{4}\.[0-9]{2}\.[0-9]{2}\.[0-9]+))\.tar\.gz$'

statut() {   # etat archive message
  python3 - "$1" "$2" "$3" "$STATUS" <<'PY'
import json, sys, datetime, os
etat, archive, message, chemin = sys.argv[1:5]
tmp = chemin + ".tmp"
with open(tmp, "w", encoding="utf-8") as f:
    json.dump({"state": etat, "archive": archive, "message": message,
               "at": datetime.datetime.now().isoformat(timespec="seconds")}, f)
os.chmod(tmp, 0o644)
os.replace(tmp, chemin)
PY
}

# Un lien symbolique a la place de la demande : on ne le suit pas, on le
# retire (rm retire le lien, jamais sa cible). Le laisser ferait relancer ce
# service en boucle par systemd, tant que le chemin existe.
if [ -L "$REQ" ]; then
  rm -f "$REQ"
  statut echec "" "Demande refusee (lien symbolique)."
  exit 1
fi
# Une demande ordinaire, dont on ne lit pas plus de 200 octets.
[ -f "$REQ" ] || exit 0
NOM="$(head -c 200 "$REQ" | tr -d '\r\n')"
rm -f "$REQ"

: > "$LOG"
chmod 644 "$LOG"
exec >>"$LOG" 2>&1
echo "=== $(date '+%d/%m/%Y %H:%M:%S') : demande de mise a jour"

if [[ "$NOM" =~ ^github:v([0-9]+\.[0-9]+(\.[0-9]+)?)$ ]]; then
  GH_VERSION="${BASH_REMATCH[1]}"
  # Lu dans .env par root : l'application ne peut pas imposer un autre depot.
  #   grep -m1      premiere ligne qui commence par la cle
  #   cut -d= -f2-  tout ce qui suit le premier « = »
  #   tr -d         guillemets, espaces et retour chariot Windows retires
  REPO="$(grep -m1 '^UPDATE_REPO=' "$APP/.env" 2>/dev/null | cut -d= -f2- | tr -d '\r" ' || true)"
  REPO="${REPO:-THE-MRU-71/taskflow}"
  JETON="$(grep -m1 '^UPDATE_GITHUB_TOKEN=' "$APP/.env" 2>/dev/null | cut -d= -f2- | tr -d '\r" ' || true)"
  NOM="taskflow-v$GH_VERSION.tar.gz"
  if ! [[ "$REPO" =~ ^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$ ]]; then
    statut echec "$NOM" "UPDATE_REPO invalide dans .env (attendu : proprietaire/depot)."
    exit 1
  fi
  statut en_cours "$NOM" "Telechargement de la version $GH_VERSION depuis GitHub ($REPO)."
  echo "--- telechargement de la release v$GH_VERSION depuis $REPO"
  mkdir -p "$UPDATES"
  # Le jeton passe par l'environnement, jamais par la ligne de commande
  # (visible de tous dans la liste des processus).
  if ! GH_JETON="$JETON" python3 - "$GITHUB_API" "$REPO" "v$GH_VERSION" "$NOM" "$UPDATES/.telechargement.tmp" <<'GHPY'
import hashlib, json, os, sys, urllib.error, urllib.parse, urllib.request
api, repo, tag, nom, sortie = sys.argv[1:6]
jeton = os.environ.get("GH_JETON", "")
MAX = 200 * 1024 * 1024

class SansJetonAilleurs(urllib.request.HTTPRedirectHandler):
    # GitHub renvoie le telechargement vers un autre domaine (stockage) :
    # le jeton ne doit jamais l'accompagner hors de l'API.
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        nouvelle = super().redirect_request(req, fp, code, msg, headers, newurl)
        if nouvelle is not None and urllib.parse.urlsplit(newurl).netloc != urllib.parse.urlsplit(req.full_url).netloc:
            nouvelle.remove_header("Authorization")
        return nouvelle

ouvreur = urllib.request.build_opener(SansJetonAilleurs)

def appel(url, accept):
    r = urllib.request.Request(url, headers={"Accept": accept, "User-Agent": "taskflow-update",
                                             "X-GitHub-Api-Version": "2022-11-28"})
    if jeton:
        r.add_header("Authorization", "Bearer " + jeton)
    return ouvreur.open(r, timeout=60)

try:
    with appel(f"{api}/repos/{repo}/releases/tags/{tag}", "application/vnd.github+json") as rep:
        release = json.load(rep)
except urllib.error.HTTPError as e:
    print(f"release {tag} introuvable sur {repo} (HTTP {e.code})"
          + (" : depot prive sans UPDATE_GITHUB_TOKEN ?" if e.code == 404 and not jeton else ""))
    sys.exit(1)
except Exception as e:
    print(f"GitHub injoignable : {e}")
    sys.exit(1)

assets = {a.get("name"): a for a in release.get("assets") or []}
asset = assets.get(nom)
if not asset:
    print(f"la release {tag} n'a pas d'archive {nom} (fichiers : {', '.join(assets) or 'aucun'})")
    sys.exit(1)

attendu = ""
if str(asset.get("digest") or "").startswith("sha256:"):
    attendu = asset["digest"].split(":", 1)[1].strip().lower()
elif nom + ".sha256" in assets:
    with appel(assets[nom + ".sha256"]["url"], "application/octet-stream") as rep:
        attendu = (rep.read(4096).decode("ascii", "replace").split() or [""])[0].strip().lower()

h = hashlib.sha256(); total = 0
try:
    with appel(asset["url"], "application/octet-stream") as rep, open(sortie, "wb") as f:
        while True:
            bloc = rep.read(1024 * 1024)
            if not bloc:
                break
            total += len(bloc)
            if total > MAX:
                print("archive trop grosse (plus de 200 Mo) : refusee")
                sys.exit(1)
            h.update(bloc); f.write(bloc)
except urllib.error.URLError as e:
    print(f"telechargement interrompu : {e}")
    sys.exit(1)
obtenu = h.hexdigest()
print(f"telecharge : {nom} ({total // 1024} Ko), sha256 {obtenu}")
if attendu and attendu != obtenu:
    print(f"empreinte differente de celle publiee ({attendu}) : archive refusee")
    sys.exit(1)
print("empreinte verifiee" if attendu else "aucune empreinte publiee : verification sha256 impossible")
GHPY
  then
    rm -f "$UPDATES/.telechargement.tmp"
    statut echec "$NOM" "Telechargement depuis GitHub impossible : voir le journal."
    exit 1
  fi
  chmod 644 "$UPDATES/.telechargement.tmp"
  mv -f "$UPDATES/.telechargement.tmp" "$UPDATES/$NOM"
fi

if ! [[ "$NOM" =~ $NOM_VALIDE ]]; then
  statut echec "" "Nom d'archive refuse."
  echo "Nom refuse (attendu : taskflow-v3.9.0.tar.gz)"
  exit 1
fi
# Groupes : 1 = « -light », 2 = « vX.Y », 3 = X.Y(.Z), 5 = ancien nom date.
VERSION="${BASH_REMATCH[3]:-${BASH_REMATCH[5]}}"
ARCHIVE="$UPDATES/$NOM"

if [ ! -f "$ARCHIVE" ] || [ -L "$ARCHIVE" ] || [ "$(stat -c %u "$ARCHIVE")" != "0" ]; then
  statut echec "$NOM" "Archive introuvable, ou non deposee par root."
  echo "Archive absente, lien symbolique, ou proprietaire autre que root : $ARCHIVE"
  exit 1
fi

TRAVAIL="$(mktemp -d /tmp/taskflow-update.XXXXXX)"
trap 'rm -rf "$TRAVAIL"' EXIT

# Version en place AVANT la mise a jour : c'est celle a reinstaller si la
# nouvelle echoue (retour automatique, depuis la 2.6).
AVANT="$(grep -m1 -oE '^## \[[0-9.]+\]' "$APP/CHANGELOG.md" 2>/dev/null | tr -d '#[] ')" || AVANT=""
echo "version en place : ${AVANT:-inconnue}"

statut en_cours "$NOM" "Verification de l'archive."
if ! tar -xzf "$ARCHIVE" -C "$TRAVAIL" --no-same-owner --no-same-permissions; then
  statut echec "$NOM" "Archive illisible ou corrompue."
  exit 1
fi
if [ ! -f "$TRAVAIL/taskflow/install.sh" ] || [ ! -f "$TRAVAIL/taskflow/CHANGELOG.md" ]; then
  statut echec "$NOM" "Ce n'est pas une archive Taskflow (install.sh ou CHANGELOG.md absent)."
  exit 1
fi
# La version annoncee par le nom doit etre celle du journal : une archive
# renommee a la main n'installerait pas ce qu'elle pretend.
INTERNE="$(grep -m1 -oE '^## \[[0-9.]+\]' "$TRAVAIL/taskflow/CHANGELOG.md" | tr -d '#[] ')"
if [ "$INTERNE" != "$VERSION" ]; then
  statut echec "$NOM" "Le nom annonce la version $VERSION mais l'archive contient la $INTERNE."
  echo "Version du nom : $VERSION / version du journal : $INTERNE"
  exit 1
fi

statut en_cours "$NOM" "Installation de la version $VERSION."
echo "--- install.sh de la version $VERSION"
cd "$TRAVAIL/taskflow"
if TASKFLOW_NONINTERACTIVE=1 $INSTALL_CMD </dev/null; then
  statut ok "$NOM" "Version $VERSION installee."
  echo "=== termine : version $VERSION installee"
else
  echo "=== ECHEC de l'installation de la version $VERSION"
  # Retour automatique a la version d'avant, si son archive est encore la
  # (les 3 plus recentes sont gardees). install.sh echoue aussi quand
  # l'application ne repond pas correctement apres redemarrage (/healthz) :
  # c'est ce cas, une version qui demarre mal, que ce retour couvre.
  # La base n'est pas restauree : les colonnes ajoutees par la nouvelle
  # version sont ignorees par l'ancienne, et la copie faite par install.sh
  # (data/taskflow.db.avant-*) reste disponible.
  RETOUR="$UPDATES/taskflow-v$AVANT.tar.gz"
  [ -f "$RETOUR" ] || RETOUR="$UPDATES/taskflow-light-v$AVANT.tar.gz"
  if [ -z "$AVANT" ] || [ "$AVANT" = "$VERSION" ]; then
    statut echec "$NOM" "L'installation a echoue (pas de version precedente connue pour un retour automatique) : voir le journal."
    exit 1
  fi
  if [ ! -f "$RETOUR" ] || [ -L "$RETOUR" ] || [ "$(stat -c %u "$RETOUR")" != "0" ]; then
    statut echec "$NOM" "L'installation a echoue, et l'archive de la version $AVANT n'est plus dans updates/ pour un retour automatique : voir le journal."
    echo "archive de retour absente : $RETOUR"
    exit 1
  fi
  statut en_cours "$NOM" "Echec de la version $VERSION : retour automatique a la version $AVANT."
  echo "--- retour automatique : install.sh de la version $AVANT"
  cd /
  mkdir -p "$TRAVAIL/retour"
  if tar -xzf "$RETOUR" -C "$TRAVAIL/retour" --no-same-owner --no-same-permissions \
     && [ -f "$TRAVAIL/retour/taskflow/install.sh" ] \
     && (cd "$TRAVAIL/retour/taskflow" && TASKFLOW_NONINTERACTIVE=1 $INSTALL_CMD </dev/null); then
    statut echec "$NOM" "La version $VERSION a echoue ; retour automatique a la version $AVANT reussi. Voir le journal."
    echo "=== retour a la version $AVANT reussi"
  else
    statut echec "$NOM" "La version $VERSION a echoue, et le retour automatique a la version $AVANT aussi : intervention manuelle necessaire (RESTAURATION.md)."
    echo "=== ECHEC du retour automatique"
  fi
  exit 1
fi

# Menage : les KEEP archives les plus recentes restent, pour pouvoir revenir
# en arriere en redemandant une ancienne version.
ls -1t "$UPDATES"/taskflow-*.tar.gz 2>/dev/null | tail -n +$((KEEP + 1)) | while IFS= read -r f; do
  rm -f -- "$f" && echo "archive ancienne retiree : $(basename "$f")"
done
