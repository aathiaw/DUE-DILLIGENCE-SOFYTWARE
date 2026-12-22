# Due Diligence : conformité, risques tiers et notoriété

**Travail en cours.** Seul le moteur métier existe : l'interface, l'API et les comptes utilisateurs restent à écrire
(le `Dockerfile` ne démarre donc pas encore).

- `app/referentiel.py` : pondérations, questionnaire, pièces exigées
- `app/scoring.py` : score de risque explicable
- `app/filtrage.py` : filtrage contre les listes de sanctions et de PPE
- `app/base.py` : schéma SQLite et journal d'audit chaîné

```bash
pip install -r requirements-dev.txt && python -m pytest
```
