"""Score de risque explicable : inhérent -> contrôles -> notoriété -> planchers."""
from datetime import date

from . import referentiel as R


MODELE_DEFAUT = {"poids": R.POIDS, "seuils": R.SEUILS}


def bande(score: float, seuils: dict = R.SEUILS) -> str:
    return next((k for k in ("critique", "eleve", "modere") if score >= seuils[k]), "faible")


def _age_annees(d: str | None, aujourdhui: date) -> float:
    return (aujourdhui - date.fromisoformat(d)).days / 365.25 if d else 0


def notoriete(mentions: list[dict], aujourdhui: date) -> int:
    """Cumul probabiliste : plusieurs mentions s'additionnent sans jamais dépasser 100."""
    reste = 1.0
    for m in mentions:
        if m["statut"] == "ecartee":
            continue
        p = R.GRAVITES[m["gravite"]][1] / 100
        if m["statut"] == "a_verifier":
            p *= 0.6
        if _age_annees(m["date_fait"], aujourdhui) > 3:
            p *= 0.5
        reste *= 1 - p
    return round(100 * (1 - reste))


def controles(reponses: dict[str, dict], niveau: str) -> int:
    """Maîtrise de 0 à 100. Une question sans réponse compte comme une absence de contrôle."""
    points = total = 0.0
    for qid, _, _, poids, _ in R.questions_pour(niveau):
        rep = reponses.get(qid, {}).get("reponse")
        if rep == "na":
            continue
        total += poids
        points += poids * {"oui": 1, "partiel": 0.5}.get(rep, 0)
    return round(100 * points / total) if total else 0


def evaluer(tiers: dict, personnes: list[dict], reponses: dict, mentions: list[dict],
            hits: list[dict], notes_pays: dict[str, int], operations: list[dict] = (),
            modele: dict = MODELE_DEFAUT, aujourdhui: date | None = None) -> dict:
    aujourdhui = aujourdhui or date.today()
    poids, seuils = modele["poids"], modele["seuils"]
    confirmes = [h for h in hits if h["statut"] == "confirme"]
    ppe = any(p["ppe"] for p in personnes) or any(h["categorie"] == "ppe" for h in confirmes)

    codes = {tiers["pays"], *tiers["pays_operation"], *(p["pays"] for p in personnes if p["pays"])}
    pays_max = max(sorted(codes), key=lambda c: notes_pays.get(c, R.NOTE_PAYS_DEFAUT))
    note_pays = notes_pays.get(pays_max, R.NOTE_PAYS_DEFAUT)

    beneficiaires = any(p["role"] in ("beneficiaire", "les_deux") for p in personnes)
    if tiers["type"] in ("personne", "public"):
        structure = (R.STRUCTURES[tiers["structure"]][1], R.STRUCTURES[tiers["structure"]][0])
    elif not beneficiaires:
        structure = (100, "Aucun bénéficiaire effectif identifié")
    else:
        structure = (R.STRUCTURES[tiers["structure"]][1], R.STRUCTURES[tiers["structure"]][0])

    expo = R.EXPOSITION_PUBLIQUE[tiers["exposition_publique"]]
    valeurs = {
        "pays": ("Exposition géographique", note_pays,
                 {"pays": pays_max, "evalue": pays_max in notes_pays}),
        "public": ("Exposition publique et PPE", 100 if ppe else expo[1],
                   "Personne politiquement exposée identifiée" if ppe else expo[0]),
        "relation": ("Nature de la relation", R.RELATIONS[tiers["relation"]][1], R.RELATIONS[tiers["relation"]][0]),
        "secteur": ("Secteur d'activité", R.SECTEURS[tiers["secteur"]][1], R.SECTEURS[tiers["secteur"]][0]),
        "structure": ("Transparence de la structure", *structure),
        "enjeu": ("Sensibilité de la relation", R.ENJEUX[tiers["enjeu"]][1], R.ENJEUX[tiers["enjeu"]][0]),
    }
    facteurs = [{"cle": k, "libelle": l, "note": n, "poids": poids[k], "points": round(n * poids[k] / 100, 1),
                 "detail": d} for k, (l, n, d) in valeurs.items()]
    inherent = round(sum(n * poids[k] for k, (_, n, _) in valeurs.items()) / 100)

    planchers = []
    if any(h["categorie"] == "sanction" for h in confirmes):
        planchers.append((100, "Correspondance confirmée avec une liste de sanctions"))
    if note_pays >= 100:
        planchers.append((seuils["critique"], "Pays classé au risque maximal"))
    if any(m["statut"] == "confirmee" and m["gravite"] == "critique" and _age_annees(m["date_fait"], aujourdhui) <= 3
           for m in mentions):
        planchers.append((seuils["critique"], "Mention critique confirmée de moins de trois ans"))
    if ppe:
        planchers.append((seuils["eleve"], "Personne politiquement exposée"))
    if any(o["statut"] == "suspecte" for o in operations):
        planchers.append((seuils["eleve"], "Opération financière qualifiée de suspecte"))
    plancher = max((p[0] for p in planchers), default=0)

    # Le niveau de vigilance dépend du risque AVANT contrôles : de bonnes réponses ne l'abaissent pas.
    niveau = {"faible": "simplifiee", "modere": "standard"}.get(bande(max(inherent, plancher), seuils), "renforcee")
    ctrl = controles(reponses, niveau)
    residuel = round(inherent * (1 - R.REDUCTION_MAX_CONTROLES * ctrl / 100))
    noto = notoriete(mentions, aujourdhui)
    calcule = round(residuel + (100 - residuel) * noto / 100 * R.POIDS_NOTORIETE)
    score = max(calcule, plancher)
    return {"score": score, "bande": bande(score, seuils), "niveau": niveau, "inherent": inherent, "controles": ctrl,
            "residuel": residuel, "notoriete": noto, "facteurs": facteurs,
            "planchers": [{"score": s, "motif": m} for s, m in planchers]}
