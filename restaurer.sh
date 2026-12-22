#!/usr/bin/env bash
# Remplace toutes les données actuelles par celles d'une sauvegarde. Usage : ./restaurer.sh sauvegardes/veritas-AAAAMMJJ-HHMMSS
set -euo pipefail
src="$(cd "${1:?Indiquez le dossier de la sauvegarde}" && pwd)"
cd "$(dirname "$0")"
[ -s "$src/base.dump" ] && [ -s "$src/pieces.tar.gz" ] || { echo "Erreur : sauvegarde incomplète." >&2; exit 1; }
tar -tzf "$src/pieces.tar.gz" > /dev/null

echo "Toutes les données actuelles de Veritas seront remplacées par : $src"
read -rp "Tapez RESTAURER pour continuer : " ok
[ "$ok" = "RESTAURER" ] || { echo "Abandon, rien n'a changé."; exit 1; }

docker compose up -d --wait base
docker compose stop proxy application
docker compose exec -T base pg_restore -U veritas -d veritas --clean --if-exists --no-owner --single-transaction --exit-on-error < "$src/base.dump"
docker compose run --rm -T --no-deps application sh -c 'rm -rf /data/documents && tar -C /data -xzf -' < "$src/pieces.tar.gz"
docker compose up -d --wait
echo "Restauration terminée."
