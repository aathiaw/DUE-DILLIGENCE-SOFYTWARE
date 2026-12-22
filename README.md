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

## Démarrer pour un usage réel

1. Lancez `uvicorn app.main:app --port 8000` sur une base vide, puis créez le compte administrateur dans le navigateur. Faites-le avant d'exposer l'application : la première personne à ouvrir la page crée ce compte.
2. Dans **Référentiel**, importez au moins une liste de sanctions et notez les pays où vous travaillez.
3. Dans **Utilisateurs**, créez un analyste et un valideur : une même personne ne peut pas instruire et valider un dossier.

Avec Docker :

```bash
docker build -t veritas . && docker run -p 8000:8000 -v veritas:/data -e DD_HTTPS=1 -e DD_CLE_DOCUMENTS="..." veritas
```

| Variable | Rôle |
|---|---|
| `DD_DATA_DIR` | Dossier de la base SQLite et des données (`./data` par défaut). À sauvegarder. |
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
- SQLite convient à une instance unique.

## Tests

```bash
pip install -r requirements-dev.txt && pytest
```
