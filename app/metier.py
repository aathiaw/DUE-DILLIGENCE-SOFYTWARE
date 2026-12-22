"""Règles de gestion partagées : contexte d'un tiers, blocages, alertes, synthèse du portefeuille."""
import hashlib
import json
from datetime import date, datetime, timedelta

from . import flux, scoring
from . import referentiel as R
from .base import maintenant
from .filtrage import normaliser

OUVERTS = ("en_cours", "en_validation")


def lignes(c, sql, *p) -> list[dict]:
    return [dict(r) for r in c.execute(sql, p)]


def modele(c) -> dict:
    r = c.execute("SELECT valeur FROM reglages WHERE cle='modele'").fetchone()
    return json.loads(r[0]) if r else scoring.MODELE_DEFAUT


def notes_pays(c) -> dict[str, int]:
    return dict(c.execute("SELECT code, note FROM notes_pays").fetchall())


def ajouter_mois(d: date, n: int) -> date:
    m = d.month - 1 + n
    an, mois = d.year + m // 12, m % 12 + 1
    fin = (date(an + mois // 12, mois % 12 + 1, 1) - timedelta(days=1)).day
    return date(an, mois, min(d.day, fin))


def jours_ouvres(debut: str, fin: str) -> int:
    d, f = date.fromisoformat(debut[:10]), date.fromisoformat(fin[:10])
    return sum((d + timedelta(days=i + 1)).weekday() < 5 for i in range((f - d).days))


_TABLES = {
    "tiers": "SELECT t.*, t.id AS cle_tiers, u.nom AS responsable FROM tiers t LEFT JOIN utilisateurs u ON u.id=t.responsable_id {} ORDER BY t.id",
    "personnes": "SELECT t.*, t.tiers_id AS cle_tiers FROM personnes t {} ORDER BY t.id",
    "documents": "SELECT t.*, t.tiers_id AS cle_tiers FROM documents t {} ORDER BY t.id DESC",
    "mentions": "SELECT t.*, t.tiers_id AS cle_tiers FROM mentions t {} ORDER BY t.date_fait DESC, t.id DESC",
    "operations": "SELECT t.*, t.tiers_id AS cle_tiers FROM operations t {} ORDER BY t.date DESC, t.id DESC",
    "actions": "SELECT t.*, t.tiers_id AS cle_tiers FROM actions t {} ORDER BY t.statut DESC, t.echeance, t.id",
    "hits": "SELECT t.*, t.tiers_id AS cle_tiers FROM hits t {} ORDER BY t.score DESC, t.id",
    "alertes": "SELECT t.*, t.tiers_id AS cle_tiers FROM alertes t {}",
    "dossiers": "SELECT t.*, t.tiers_id AS cle_tiers, a.nom AS cree_par_nom, s.nom AS soumis_par_nom, v.nom AS decide_par_nom "
                "FROM dossiers t JOIN utilisateurs a ON a.id=t.cree_par LEFT JOIN utilisateurs s ON s.id=t.soumis_par "
                "LEFT JOIN utilisateurs v ON v.id=t.decide_par {} ORDER BY t.id DESC",
    "reponses": "SELECT t.dossier_id, t.dossier_id AS cle_tiers, t.question, t.reponse, t.commentaire FROM reponses t JOIN dossiers d ON d.id=t.dossier_id {}",
    "dispenses": "SELECT t.dossier_id, t.dossier_id AS cle_tiers, t.piece, t.motif FROM dispenses t JOIN dossiers d ON d.id=t.dossier_id {}",
}


def charger(c, tid: int | None = None) -> dict[str, dict[int, list[dict]]]:
    """Lit un tiers, ou tous, avec un nombre fixe de requêtes. Lignes groupées par tiers (par dossier pour les réponses et dispenses)."""
    res = {}
    for table, sql in _TABLES.items():
        cle = {"tiers": "t.id", "reponses": "d.tiers_id", "dispenses": "d.tiers_id"}.get(table, "t.tiers_id")
        groupes = res[table] = {}
        for l in lignes(c, sql.format("" if tid is None else f"WHERE {cle}=?"), *([] if tid is None else [tid])):
            groupes.setdefault(l.pop("cle_tiers"), []).append(l)
    return res


def contexte(c, tid: int, m: dict | None = None, np: dict | None = None, donnees: dict | None = None) -> dict | None:
    donnees = donnees or charger(c, tid)
    if tid not in donnees["tiers"]:
        return None
    t = dict(donnees["tiers"][tid][0])
    t["pays_operation"] = json.loads(t["pays_operation"])
    ctx = {"tiers": t}
    for table in ("personnes", "documents", "mentions", "actions", "hits"):
        ctx[table] = donnees[table].get(tid, [])
    ctx["operations"] = [o | {"signaux": json.loads(o["signaux"])} for o in donnees["operations"].get(tid, [])]
    ctx["dossiers"] = [d | {
        "instantane": json.loads(d["instantane"]) if d["instantane"] else None,
        "reponses": {x["question"]: {k: x[k] for k in ("question", "reponse", "commentaire")} for x in donnees["reponses"].get(d["id"], [])},
        "dispenses": {x["piece"]: x["motif"] for x in donnees["dispenses"].get(d["id"], [])},
    } for d in donnees["dossiers"].get(tid, [])]
    ctx["ouvert"] = next((d for d in ctx["dossiers"] if d["statut"] in OUVERTS), None)
    ctx["decide"] = next((d for d in ctx["dossiers"] if d["decide_le"]), None)
    m, np = m or modele(c), np if np is not None else notes_pays(c)
    ctx["modele"], ctx["notes_pays"] = m, np
    # Pendant une réévaluation, le score affiché reste celui du dernier dossier décidé.
    ctx["score"] = evaluer(ctx, ctx["decide"] or ctx["ouvert"])
    ctx["score_dossier"] = evaluer(ctx, ctx["ouvert"]) if ctx["ouvert"] else None
    return ctx


def evaluer(ctx, dossier) -> dict:
    return scoring.evaluer(ctx["tiers"], ctx["personnes"], dossier["reponses"] if dossier else {}, ctx["mentions"], ctx["hits"],
                           ctx["notes_pays"], ctx["operations"], ctx["modele"])


def valide(doc: dict) -> bool:
    return not doc["expire_le"] or doc["expire_le"] >= date.today().isoformat()


def blocages(ctx) -> list[str]:
    """Ce qui empêche de soumettre ou d'approuver le dossier ouvert."""
    d, t, res = ctx["ouvert"], ctx["tiers"], []
    niveau = ctx["score_dossier"]["niveau"]
    manque = [q for q in R.questions_pour(niveau) if q[0] not in d["reponses"]]
    if manque:
        res.append(f"{len(manque)} question(s) sans réponse")
    presentes = {x["piece"] for x in ctx["documents"] if valide(x)}
    for pid, libelle, *_ in R.pieces_pour(niveau, t["type"]):
        if pid not in presentes and pid not in d["dispenses"]:
            res.append(f"Pièce manquante ou expirée : {libelle}")
    if not t["filtre_le"]:
        res.append("Filtrage non réalisé : aucune liste de sanctions n'est chargée")
    n = sum(h["statut"] == "a_traiter" for h in ctx["hits"])
    if n:
        res.append(f"{n} correspondance(s) de filtrage à qualifier")
    n = sum(o["statut"] == "a_examiner" for o in ctx["operations"])
    if n:
        res.append(f"{n} opération(s) financière(s) à examiner")
    return res


def sanctionne(ctx) -> bool:
    return any(h["statut"] == "confirme" and h["categorie"] == "sanction" for h in ctx["hits"])


def signature_personnes(personnes) -> str:
    cle = sorted((p["nom"], p["role"], p["part"] or 0, p["ppe"]) for p in personnes)
    return hashlib.sha256(json.dumps(cle).encode()).hexdigest()[:12]


def _alertes_attendues(ctx) -> dict[str, tuple]:
    """{clé: (niveau, catégorie, titre)} pour la situation actuelle du tiers."""
    t, jour = ctx["tiers"], date.today()
    a, auj, bientot = {}, jour.isoformat(), (jour + timedelta(days=30)).isoformat()
    if t["statut"] in ("sorti", "refuse"):
        if ajouter_mois(date.fromisoformat(t["statut_le"][:10]), 12 * R.CONSERVATION_ANNEES) <= jour:
            a["conservation"] = (1, "Conservation", "Durée de conservation échue : dossier à supprimer")
        return a
    for h in ctx["hits"]:
        lib = f"{h['sujet']} / {h['nom']} ({h['liste']}, {h['score']:.0f} %)"
        if h["statut"] == "a_traiter":
            a[f"hit:{h['id']}"] = ({"sanction": 4, "ppe": 3}.get(h["categorie"], 2), "Filtrage", "Correspondance à qualifier : " + lib)
        elif h["statut"] == "confirme" and h["categorie"] == "sanction":
            a[f"sanction:{h['id']}"] = (4, "Filtrage", "Sanction confirmée : " + lib)
    for m in ctx["mentions"]:
        if m["statut"] != "ecartee":
            a[f"mention:{m['id']}"] = ({"mineure": 1, "moderee": 2, "majeure": 3, "critique": 4}[m["gravite"]], "Notoriété", m["titre"])
    for o in ctx["operations"]:
        montant = f"{o['montant']:,.0f}".replace(",", " ")
        lib = f"{montant} {o['devise']} du {o['date']}, {o['contrepartie']}"
        if o["statut"] == "a_examiner":
            a[f"op:{o['id']}"] = (3 if o["points"] >= 70 else 2, "Flux financiers", "Opération à examiner : " + lib)
        elif o["statut"] == "suspecte":
            a[f"suspecte:{o['id']}"] = (4, "Flux financiers", "Opération suspecte : " + lib)
    valides = {d["piece"] for d in ctx["documents"] if valide(d)}
    vues = set()
    for d in ctx["documents"]:  # du plus récent au plus ancien
        if d["expire_le"] and d["piece"] not in vues:
            lib = R.public()["pieces"].get(d["piece"], d["piece"])
            if d["expire_le"] < auj and d["piece"] not in valides:
                a[f"doc:{d['id']}"] = (2, "Documentation", f"Pièce expirée : {lib}")
            elif auj <= d["expire_le"] <= bientot:
                a[f"doc30:{d['id']}"] = (1, "Documentation", f"Pièce expirant le {d['expire_le']} : {lib}")
        vues.add(d["piece"])
    for x in ctx["actions"]:
        if x["statut"] == "ouverte" and x["echeance"] < auj:
            a[f"action:{x['id']}"] = (2, "Plan d'action", f"Action en retard : {x['titre']}")
    if t["prochaine_revue"]:
        if t["prochaine_revue"] < auj:
            a[f"revue:{t['prochaine_revue']}"] = (3, "Suivi", "Réévaluation périodique en retard")
        elif t["prochaine_revue"] <= bientot:
            a[f"revue30:{t['prochaine_revue']}"] = (1, "Suivi", f"Réévaluation à faire avant le {t['prochaine_revue']}")
    d = ctx["decide"]
    if d and d["statut"] != "refuse":
        ordre, b = list(R.BANDES), ctx["score"]["bande"]
        if ordre.index(b) > ordre.index(d["instantane"]["score"]["bande"]):
            a[f"risque:{d['id']}:{b}"] = (4 if b == "critique" else 3, "Suivi", f"Risque passé à « {R.BANDES[b]} » depuis la décision")
        sig = signature_personnes(ctx["personnes"])
        if sig != signature_personnes(d["instantane"]["personnes"]):
            a[f"structure:{d['id']}:{sig}"] = (2, "Suivi", "Dirigeants ou actionnariat modifiés depuis la décision")
    if ctx["ouvert"] and jours_ouvres(ctx["ouvert"]["cree_le"], auj) > 10:
        a[f"delai:{ctx['ouvert']['id']}"] = (2, "Suivi", "Dossier ouvert depuis plus de 10 jours ouvrés")
    return a


def actualiser(c, tid: int, m=None, np=None, donnees=None) -> dict:
    """Recalcule les signaux de flux et synchronise le registre des alertes du tiers."""
    m, np = m or modele(c), np if np is not None else notes_pays(c)
    donnees = donnees or charger(c, tid)
    ctx = contexte(c, tid, m, np, donnees)
    if flux.reanalyser(c, ctx["tiers"], ctx["operations"], ctx["personnes"], np, m["seuils"]["eleve"]):
        ctx = contexte(c, tid, m, np)
    attendues, quand = _alertes_attendues(ctx), maintenant()
    existantes = {x["cle"]: x for x in donnees["alertes"].get(tid, [])}
    for cle, (niveau, cat, titre) in attendues.items():
        e = existantes.get(cle)
        if not e:
            c.execute("INSERT INTO alertes(tiers_id,cle,niveau,categorie,titre,cree_le) VALUES(?,?,?,?,?,?)",
                      (tid, cle, niveau, cat, titre, quand))
        elif e["auto"] and e["statut"] == "cloture":
            c.execute("UPDATE alertes SET statut='nouveau',auto=0,commentaire='',traite_le=NULL,traite_par=NULL,cree_le=?,niveau=?,titre=? "
                      "WHERE id=?", (quand, niveau, titre, e["id"]))
        elif (e["niveau"], e["titre"]) != (niveau, titre):
            c.execute("UPDATE alertes SET niveau=?, titre=? WHERE id=?", (niveau, titre, e["id"]))
    for cle, e in existantes.items():
        if cle not in attendues and e["statut"] != "cloture":
            c.execute("UPDATE alertes SET statut='cloture',auto=1,traite_le=?,traite_par='système',"
                      "commentaire='Situation résolue' WHERE id=?", (quand, e["id"]))
    return ctx


def actualiser_tout(c) -> list[dict]:
    m, np, donnees = modele(c), notes_pays(c), charger(c)
    ordre = sorted(donnees["tiers"], key=lambda i: normaliser(donnees["tiers"][i][0]["nom"]))
    return [actualiser(c, i, m, np, donnees) for i in ordre]


def resume(ctx, alertes: int = 0) -> dict:
    t, s = ctx["tiers"], ctx["score"]
    return {k: t[k] for k in ("id", "nom", "alias", "type", "immatriculation", "pays", "secteur", "relation", "statut", "surveillance",
                              "responsable", "prochaine_revue")} | {
        "score": s["score"], "bande": s["bande"], "inherent": s["inherent"], "notoriete": s["notoriete"],
        "dossier": ctx["ouvert"]["statut"] if ctx["ouvert"] else None, "alertes": alertes}


def nb_alertes(c) -> dict[int, int]:
    return dict(c.execute("SELECT tiers_id, COUNT(*) FROM alertes WHERE statut!='cloture' GROUP BY tiers_id").fetchall())


def tableau(c, ctxs: list[dict]) -> dict:
    nb = nb_alertes(c)
    suivis = [x for x in ctxs if x["tiers"]["statut"] not in ("refuse", "sorti")]
    alertes = lignes(c, "SELECT a.*, t.nom AS tiers FROM alertes a JOIN tiers t ON t.id=a.tiers_id ORDER BY niveau DESC, a.id DESC")
    ouvertes = [a for a in alertes if a["statut"] != "cloture"]

    def dans_delai(a):
        fin = datetime.fromisoformat(a["traite_le"]) if a["traite_le"] else datetime.fromisoformat(maintenant())
        return fin - datetime.fromisoformat(a["cree_le"]) <= timedelta(days=R.DELAIS_ALERTE[a["niveau"]])
    echues = [a for a in alertes if a["statut"] == "cloture" or not dans_delai(a)]  # une alerte ouverte dans les temps ne compte pas
    decides = [d for x in ctxs for d in x["dossiers"] if d["decide_le"]]
    delais = [jours_ouvres(d["cree_le"], d["decide_le"]) for d in decides]
    actions = [a for x in ctxs for a in x["actions"]]
    return {
        "tiers": [resume(x, nb.get(x["tiers"]["id"], 0)) for x in ctxs],
        "suivis": len(suivis),
        "score_moyen": round(sum(x["score"]["score"] for x in suivis) / len(suivis), 1) if suivis else None,
        "critiques": sum(x["score"]["bande"] == "critique" for x in suivis),
        "surveillance": sum(bool(x["tiers"]["surveillance"]) for x in suivis),
        "alertes_ouvertes": len(ouvertes), "alertes_critiques": sum(a["niveau"] == 4 for a in ouvertes),
        "alertes": ouvertes[:8],
        "taux_alertes": round(100 * sum(map(dans_delai, echues)) / len(echues)) if echues else None,
        "delai_moyen": round(sum(delais) / len(delais), 1) if delais else None,
        "dossiers": {s: sum(d["statut"] == s for x in ctxs for d in x["dossiers"]) for s in R.STATUTS_DOSSIER},
        "actions": {"ouvertes": sum(a["statut"] == "ouverte" for a in actions), "closes": sum(a["statut"] == "close" for a in actions)},
        "listes": lignes(c, "SELECT nom, categorie, demo, nb, importe_le FROM listes ORDER BY nom"),
        "seuils": modele(c)["seuils"],
    }
