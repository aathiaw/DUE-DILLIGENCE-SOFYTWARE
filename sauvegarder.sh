#!/usr/bin/env bash
# Sauvegarde la base et les pièces. Usage : ./sauvegarder.sh [dossier]   (JOURS=30 : durée de conservation)
set -euo pipefail
umask 077
cd "$(dirname "$0")"

racine="${1:-./sauvegardes}"
jours="${JOURS:-30}"
nom="veritas-$(date -u +%Y%m%d-%H%M%S)"
mkdir -p "$racine"
tmp="$racine/.en-cours-$nom"
mkdir "$tmp"
trap 'rm -rf "$tmp"' EXIT

docker compose exec -T base pg_dump -U veritas -Fc veritas > "$tmp/base.dump"
docker compose exec -T application tar -C /data -czf - documents > "$tmp/pieces.tar.gz"
# Une sauvegarde illisible doit échouer maintenant, pas le jour de la restauration.
docker compose exec -T base pg_restore --list < "$tmp/base.dump" > /dev/null
tar -tzf "$tmp/pieces.tar.gz" > /dev/null

mv "$tmp" "$racine/$nom"
find "$racine" -mindepth 1 -maxdepth 1 -type d -name 'veritas-????????-??????' -mtime "+$jours" -exec rm -rf {} +
echo "Sauvegarde terminée : $racine/$nom"
