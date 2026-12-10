#!/usr/bin/env bash
#
# Fabrique l'archive de livraison, seulement si tous les tests passent.
#
#     bash build.sh                 -> dist/taskflow-vX.Y.tar.gz
#     bash build.sh /chemin/sortie  -> /chemin/sortie/taskflow-vX.Y.tar.gz
#     PYTHON=/chemin/python bash build.sh
#
# Etapes, chacune bloquante :
#   1. version lue en tete de CHANGELOG.md (c'est elle que taskflow-update.sh
#      compare au nom de l'archive) ;
#   2. test_correctifs.py lance dans une copie propre (aucune trace de test
#      ne finit dans l'archive) : un seul echec et rien n'est fabrique ;
#   3. archive creee sans .venv, caches, base, .env ni pieces jointes ;
#   4. archive relue : extraction, syntaxe de install.sh et du script de
#      mise a jour, version du journal identique a celle du nom.
#
set -euo pipefail

ICI="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SORTIE="$(mkdir -p "${1:-$ICI/dist}" && cd "${1:-$ICI/dist}" && pwd)"
PYTHON="${PYTHON:-$ICI/.venv/bin/python}"
[ -x "$PYTHON" ] || PYTHON="$(command -v python3)"

die() { echo "Echec : $*" >&2; exit 1; }

VERSION="$(grep -m1 -oE '^## \[[0-9.]+\]' "$ICI/CHANGELOG.md" | tr -d '#[] ')" || true
[ -n "$VERSION" ] || die "aucune version en tete de CHANGELOG.md"
NOM="taskflow-v$VERSION.tar.gz"
echo "==> version $VERSION"

TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT

# Copie propre : ce qui part dans l'archive, et rien d'autre.
#   --exclude  laisse de cote le motif (dossiers d'execution et secrets)
tar -C "$(dirname "$ICI")" \
    --exclude='.venv' --exclude='__pycache__' --exclude='*.pyc' \
    --exclude='uploads' --exclude='data' --exclude='dist' --exclude='docs' \
    --exclude='*.db' --exclude='*.db-*' --exclude='.env' \
    -cf - "$(basename "$ICI")" | tar -C "$TMP" -xf -
SRC="$TMP/$(basename "$ICI")"
[ "$(basename "$ICI")" = taskflow ] || mv "$SRC" "$TMP/taskflow"
SRC="$TMP/taskflow"

echo "==> tests ($PYTHON)"
mkdir "$TMP/essai" && cp -r "$SRC" "$TMP/essai/"
if ! (cd "$TMP/essai/taskflow" && "$PYTHON" test_correctifs.py > "$TMP/tests.log" 2>&1); then
  grep -E "ECHEC|Traceback|Error" "$TMP/tests.log" | head -20 >&2 || true
  tail -3 "$TMP/tests.log" >&2
  die "des tests echouent : archive NON fabriquee (journal complet : relancer test_correctifs.py)"
fi
tail -2 "$TMP/tests.log" | head -1

echo "==> archive"
tar -C "$TMP" -czf "$SORTIE/$NOM" taskflow

echo "==> relecture"
mkdir "$TMP/relu"
tar -xzf "$SORTIE/$NOM" -C "$TMP/relu"
bash -n "$TMP/relu/taskflow/install.sh" || die "install.sh : erreur de syntaxe"
bash -n "$TMP/relu/taskflow/taskflow-update.sh" || die "taskflow-update.sh : erreur de syntaxe"
INTERNE="$(grep -m1 -oE '^## \[[0-9.]+\]' "$TMP/relu/taskflow/CHANGELOG.md" | tr -d '#[] ')"
[ "$INTERNE" = "$VERSION" ] || die "version du journal ($INTERNE) differente du nom ($VERSION)"
! tar -tzf "$SORTIE/$NOM" | grep -qE '(^|/)(\.env|\.venv/|__pycache__/|.*\.db)$' || die "fichier interdit dans l'archive"

# Empreinte publiee avec la release : le bouton « Mettre a jour » la compare
# a l'archive telechargee avant de l'installer.
#   sha256sum ecrit « empreinte  nom » ; on garde la meme forme.
(cd "$SORTIE" && sha256sum "$NOM" > "$NOM.sha256")

echo
echo "Archive prete : $SORTIE/$NOM ($(du -h "$SORTIE/$NOM" | cut -f1))"
echo "sha256 : $(cut -d' ' -f1 "$SORTIE/$NOM.sha256")"
echo
echo "Publier la release (depuis le dossier du depot, apres git push) :"
echo "  gh release create v$VERSION \"$SORTIE/$NOM\" \"$SORTIE/$NOM.sha256\" --title v$VERSION --notes \"...\""
