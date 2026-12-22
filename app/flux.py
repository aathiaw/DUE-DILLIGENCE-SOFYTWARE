"""Analyse des opérations financières : signaux d'alerte LCB-FT explicables."""
import csv
import io
import json
import statistics
from datetime import date

from rapidfuzz import fuzz

from . import referentiel as R
from .filtrage import normaliser


def analyser(op: dict, autres: list[dict], tiers: dict, personnes: list[dict], notes_pays: dict, seuil_pays: int) -> list[str]:
    signaux = []
    if notes_pays.get(op["pays"], 0) >= seuil_pays:
        signaux.append("pays")
    if op["pays"] not in {tiers["pays"], *tiers["pays_operation"], *(p["pays"] for p in personnes)}:
        signaux.append("pays_inconnu")
    if len(op["motif"].strip()) < 5 or not op["justificatif"]:
        signaux.append("justification")
    if op["mode"] in ("especes", "crypto"):
        signaux.append("mode")
    connus = [tiers["nom"], *tiers["alias"].split(";"), *(p["nom"] for p in personnes)]
    cible = normaliser(op["contrepartie"])
    if not any(n.strip() and fuzz.token_sort_ratio(cible, normaliser(n)) >= 85 for n in connus):
        signaux.append("contrepartie")
    memes = [a for a in autres if a["devise"] == op["devise"]]
    if len(memes) >= 5 and op["montant"] > 3 * statistics.median(a["montant"] for a in memes):
        signaux.append("montant")
    jour = date.fromisoformat(op["date"])
    proches = [a for a in memes if abs((date.fromisoformat(a["date"]) - jour).days) <= 7 and a["sens"] == op["sens"]
               and abs(a["montant"] - op["montant"]) <= 0.1 * op["montant"]]
    if len(proches) >= 2:
        signaux.append("fraction")
    return signaux


def reanalyser(c, tiers: dict, ops: list[dict], personnes: list[dict], notes_pays: dict, seuil_pays: int) -> bool:
    """Recalcule tous les signaux du tiers et indique si l'un d'eux a changé. Les avis déjà rendus ne sont pas remis en cause."""
    change = False
    for o in ops:
        signaux = analyser(o, [a for a in ops if a["id"] != o["id"]], tiers, personnes, notes_pays, seuil_pays)
        points = min(100, sum(R.SIGNAUX_FLUX[s][1] for s in signaux))
        statut = o["statut"]
        if statut in ("normale", "a_examiner"):
            statut = "a_examiner" if points >= R.SEUIL_SIGNAL_FLUX else "normale"
        if (signaux, points, statut) != (o["signaux"], o["points"], o["statut"]):
            c.execute("UPDATE operations SET signaux=?, points=?, statut=? WHERE id=?", (json.dumps(signaux), points, statut, o["id"]))
            change = True
    return change


COLONNES = ["date", "sens", "montant", "devise", "contrepartie", "pays", "mode", "motif", "justificatif"]


def lire_csv(contenu: bytes) -> list[dict]:
    try:
        texte = contenu.decode("utf-8-sig")
    except UnicodeDecodeError:
        texte = contenu.decode("latin-1")
    premiere = texte.split("\n", 1)[0]
    lecteur = csv.DictReader(io.StringIO(texte), delimiter=";" if premiere.count(";") > premiere.count(",") else ",")
    lecteur.fieldnames = [(f or "").strip().lower() for f in lecteur.fieldnames or []]
    manque = [k for k in COLONNES if k not in lecteur.fieldnames]
    if manque:
        raise ValueError("Colonnes manquantes : " + ", ".join(manque))
    lignes = []
    for l in lecteur:
        d = {k: (l[k] or "").strip() for k in COLONNES}
        d["montant"] = d["montant"].replace(" ", "").replace("\u00a0", "").replace("\u202f", "").replace(",", ".")
        d["justificatif"] = d["justificatif"].lower() in ("1", "oui", "true", "vrai", "x")
        d["pays"], d["devise"], d["sens"], d["mode"] = d["pays"].upper(), d["devise"].upper(), d["sens"].lower(), d["mode"].lower()
        lignes.append(d)
    return lignes
