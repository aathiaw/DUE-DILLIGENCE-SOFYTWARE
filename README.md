# Veritas : due diligence et risques tiers

Application web pour instruire les dossiers de due diligence, filtrer les tiers contre des listes de sanctions, noter leur risque, suivre leur notoriété et tracer chaque décision. Elle reprend l'identité et le cahier des charges du projet Lovable « Trust Sentinel ».

## Essayer avec des données fictives

```bash
pip install -r requirements.txt
```

```bash
DD_DATA_DIR=./data-demo python -m app.demo
```

```bash
DD_DATA_DIR=./data-demo uvicorn app.main:app --port 8000
```

La deuxième commande affiche les comptes et leur mot de passe. Ouvrez ensuite http://localhost:8000.

## Version d'essai dans le navigateur

`demo-web/` construit une page statique qui exécute l'application réelle dans le navigateur, sans serveur, avec des données fictives. Elle sert à la découverte : pas de PostgreSQL, de recherche OSINT ni de chiffrement, et chaque visiteur a sa propre copie des données.

```bash
python demo-web/construire.py ./essai
```

## Installer sur un serveur

Il faut un serveur Linux avec [Docker](https://docs.docker.com/engine/install/), les ports 80 et 443 libres et, pour un accès depuis Internet, un nom de domaine qui pointe vers ce serveur.

```bash
git clone https://github.com/aathiaw/DUE-DILLIGENCE-SOFYTWARE.git veritas && cd veritas
```

```bash
sudo ./installer.sh
```

Le script demande l'adresse du site et le type d'accès, génère les mots de passe et la clé de chiffrement, puis crée le compte administrateur avant d'ouvrir le site. Il installe PostgreSQL, l'application et un proxy HTTPS.

- **Accès par Internet :** le certificat HTTPS est obtenu et renouvelé automatiquement.
- **Réseau interne :** le serveur crée son propre certificat. Pour éviter l'avertissement du navigateur, installez ce certificat racine sur les postes :

```bash
sudo docker compose exec -T proxy cat /data/caddy/pki/authorities/local/root.crt > veritas-racine.crt
```

Copiez le fichier `.env` en lieu sûr, hors du serveur. Il contient la clé des pièces déposées.

### Premiers réglages

1. Dans **Référentiel**, importez au moins une liste de sanctions et notez les pays où vous travaillez.
2. Dans **Utilisateurs**, créez un analyste et un valideur : une même personne ne peut pas instruire et valider un dossier.
3. Dans **Mon compte**, activez la double authentification.

### Sauvegarder et restaurer

```bash
sudo ./sauvegarder.sh
```

La sauvegarde contient la base et les pièces chiffrées, dans `sauvegardes/`. Celles de plus de 30 jours sont supprimées. Copiez-les aussi sur une autre machine. Pour une sauvegarde chaque nuit à 2 h, ajoutez cette ligne avec `sudo crontab -e`, en adaptant le chemin :

```
0 2 * * * /opt/veritas/sauvegarder.sh >> /var/log/veritas-sauvegarde.log 2>&1
```

La restauration remplace toutes les données actuelles, après confirmation :

```bash
sudo ./restaurer.sh sauvegardes/veritas-AAAAMMJJ-HHMMSS
```

### Mettre à jour

Faites une sauvegarde, puis :

```bash
git pull && sudo ./installer.sh
```

## Sans Docker

L'application utilise PostgreSQL dès que `DATABASE_URL` est défini, et crée ses tables au premier démarrage. Sans cette variable, elle utilise un fichier SQLite local. Les données d'un fichier SQLite ne sont pas transférées vers PostgreSQL.

```bash
DATABASE_URL="postgresql://utilisateur:motdepasse@serveur:5432/veritas?sslmode=require" uvicorn app.main:app --port 8000
```

Créez le compte administrateur avec `python -m app.admin` avant d'exposer l'application : sinon, la première personne à ouvrir la page peut le créer.

| Variable | Rôle |
|---|---|
| `DATABASE_URL` | Adresse de la base PostgreSQL. Absente : fichier SQLite dans `DD_DATA_DIR`. |
| `DD_CONNEXIONS` | Nombre maximal de connexions à PostgreSQL (10 par défaut). |
| `DD_DATA_DIR` | Dossier des pièces déposées et du fichier SQLite (`./data` par défaut). À sauvegarder. |
| `DD_HTTPS=1` | Cookie de session réservé au HTTPS. À activer derrière un proxy HTTPS ; la connexion échoue en HTTP simple. |
| `DD_CLE_DOCUMENTS` | Clé de chiffrement des pièces. Sans elle, les pièces sont stockées en clair. Sa perte rend les pièces illisibles. |

Pour créer une clé :

```bash
python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
```

## Listes de filtrage

- OpenSanctions, fichier `targets.simple.csv` (usage commercial soumis à licence).
- OFAC, fichier `SDN.CSV`. Les alias sont publiés dans un fichier séparé, non lu : préférez OpenSanctions pour les couvrir.
- Tout CSV avec une colonne `nom` et, au choix, `alias`, `naissance`, `pays`, `motif`.

Les listes ne se mettent pas à jour seules. Une alerte s'affiche au-delà de 30 jours. Le filtrage d'un tiers contre 180 000 noms prend environ 0,1 seconde ; un import refiltre tous les tiers.

## Règles de décision

- Six facteurs pondérés donnent le risque inhérent. Le questionnaire le réduit de 40 % au plus, les mentions négatives l'augmentent. La page **Scoring** montre les poids, les seuils et la méthode.
- Le valideur ne peut être ni l'auteur ni l'émetteur du dossier. Seule la Direction approuve un risque critique. Une sanction confirmée bloque l'approbation.
- Le journal est chaîné par empreintes, ce qui révèle une modification isolée. Il ne protège pas d'une personne qui réécrirait toute la base : exportez-le régulièrement.

Les poids, seuils, questions et délais d'alerte sont des propositions à faire valider par votre responsable conformité. Seuls trois pays sont notés d'origine, à vérifier sur les listes du GAFI ; les autres reçoivent 50, « non évalué ».

## Limites

- La recherche OSINT envoie le nom saisi à GDELT, Wikipédia, GLEIF, l'annuaire des entreprises français et Internet Archive.
- Non inclus : synthèse par IA, cybersécurité, investigations et forensic, veille des réseaux sociaux, OCR et biométrie, SSO, téléchargement automatique des listes, cloisonnement par unité.
- Prévu pour un seul processus d'application : le blocage après cinq échecs de connexion est compté en mémoire.

## Tests

```bash
pip install -r requirements-dev.txt && pytest
```

Pour les exécuter aussi sur PostgreSQL, indiquez une base de test. Chaque test y crée puis supprime son propre schéma :

```bash
DD_TEST_POSTGRES=postgresql://postgres@localhost:5432/veritas_test pytest
```
