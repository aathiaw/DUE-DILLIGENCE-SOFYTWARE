#!/usr/bin/env bash
# Installe ou met à jour Veritas sur ce serveur. Peut être relancé sans risque : les réglages et les données sont conservés.
set -euo pipefail
cd "$(dirname "$0")"

erreur() { echo "Erreur : $*" >&2; exit 1; }
command -v docker >/dev/null || erreur "Docker n'est pas installé. Voir https://docs.docker.com/engine/install/"
docker compose version >/dev/null 2>&1 || erreur "le module « docker compose » est absent."
docker info >/dev/null 2>&1 || erreur "Docker ne répond pas. Lancez ce script avec sudo, ou démarrez Docker."

if [ ! -f .env ]; then
  if docker volume inspect veritas_base >/dev/null 2>&1; then
    erreur "des données Veritas existent, mais le fichier .env manque. Restaurez-le : il contient les clés d'accès."
  fi
  echo "Adresse que les utilisateurs saisiront, sans https:// (exemple : veritas.exemple.sn)"
  read -rp "Adresse : " adresse
  [[ "$adresse" =~ ^[A-Za-z0-9]([A-Za-z0-9.-]*[A-Za-z0-9])?$ ]] || erreur "adresse invalide."
  echo "1. Accessible depuis Internet, avec un nom de domaine qui pointe vers ce serveur"
  echo "2. Réseau interne seulement"
  read -rp "Choix (1 ou 2) : " choix
  case "$choix" in 1) tls="" ;; 2) tls="tls internal" ;; *) erreur "répondez 1 ou 2." ;; esac
  alea() { head -c "$1" /dev/urandom; }
  (umask 077; cat > .env <<FIN
VERITAS_ADRESSE=$adresse
VERITAS_TLS=$tls
POSTGRES_PASSWORD=$(alea 24 | od -An -tx1 | tr -d ' \n')
DD_CLE_DOCUMENTS=$(alea 32 | base64 | tr '+/' '-_')
FIN
  )
  echo "Réglages enregistrés dans .env"
fi

echo "Construction de l'application..."
docker compose build --quiet application
docker compose up -d --wait base application
# Le compte administrateur est créé avant l'ouverture du site : personne ne peut le prendre à votre place.
docker compose exec application python -m app.admin
docker compose up -d --wait proxy

echo
echo "Veritas est démarré : https://$(sed -n 's/^VERITAS_ADRESSE=//p' .env)"
echo "Conservez une copie du fichier .env en lieu sûr, hors de ce serveur : sans lui, les pièces sauvegardées sont illisibles."
