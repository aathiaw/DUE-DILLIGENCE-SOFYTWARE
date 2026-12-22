import json

import pytest
from fastapi.testclient import TestClient

from app import base, main, osint
from app import referentiel as R

H = {"x-veritas": "1"}
MDP = "motdepasse-long"
T = {"nom": "Alpha Négoce SARL", "type": "entreprise", "pays": "SN", "secteur": "tech", "relation": "client",
     "exposition_publique": "aucune", "enjeu": "faible", "structure": "simple"}


def client():
    return TestClient(main.app, headers=H)


@pytest.fixture
def eq(tmp_path, monkeypatch):
    """Un client connecté par rôle."""
    monkeypatch.setenv("DD_DATA_DIR", str(tmp_path))
    main._echecs.clear()
    base.initialiser()
    a = client()
    assert a.post("/api/initialiser", json={"email": "admin@x.sn", "nom": "Admin", "role": "lecteur", "mdp": MDP}).status_code == 200
    e = {"admin": a}
    for r in ("analyste", "valideur", "direction", "lecteur"):
        assert a.post("/api/utilisateurs", json={"email": f"{r}@x.sn", "nom": r, "role": r, "mdp": MDP}).status_code == 200
        e[r] = client()
        assert e[r].post("/api/connexion", json={"email": f"{r}@x.sn", "mdp": MDP}).status_code == 200
    return e


def liste(c, csv=b"id,name\n1,Fictif Ivan Petrov\n", cat="sanction"):
    return c.post(f"/api/listes?nom=Test-{cat}&categorie={cat}", content=csv, headers={"content-type": "application/octet-stream"})


def complet(e, **k):
    an = e["analyste"]
    tid = an.post("/api/tiers", json=T | k).json()["id"]
    assert an.post(f"/api/tiers/{tid}/personnes", json={"nom": "Awa Exemple", "role": "les_deux", "pays": "SN", "part": 100}).status_code == 200
    for q in an.get(f"/api/tiers/{tid}").json()["exigences"]["questions"]:
        assert an.put(f"/api/tiers/{tid}/reponses/{q}", json={"reponse": "oui"}).status_code == 200
    for p in an.get(f"/api/tiers/{tid}").json()["exigences"]["pieces"]:
        r = an.post(f"/api/tiers/{tid}/documents?nom=é.pdf&piece={p}", content=b"x", headers={"content-type": "application/octet-stream"})
        assert r.status_code == 200, r.text
    return tid


def test_acces(eq):
    assert client().get("/api/tableau").status_code == 401
    assert eq["lecteur"].post("/api/tiers", json=T).status_code == 403
    assert eq["analyste"].get("/api/utilisateurs").status_code == 403
    assert TestClient(main.app).post("/api/connexion", json={"email": "a", "mdp": "b"}).status_code == 403  # CSRF
    assert eq["admin"].post("/api/initialiser", json={"email": "b@x.sn", "nom": "B", "role": "admin", "mdp": MDP}).status_code == 409
    r = client()
    codes = [r.post("/api/connexion", json={"email": "admin@x.sn", "mdp": "faux"}).status_code for _ in range(6)]
    assert codes == [401] * 5 + [429]


def test_parcours_complet(eq):
    tid = complet(eq)
    an, va = eq["analyste"], eq["valideur"]
    r = an.post(f"/api/tiers/{tid}/soumettre", json={"synthese": "Rien à signaler"})
    assert r.status_code == 409 and "liste de sanctions" in r.json()["detail"]
    assert liste(va).json() == {"entrees": 1, "nouvelles": 0}
    assert an.post(f"/api/tiers/{tid}/soumettre", json={"synthese": "Rien à signaler"}).status_code == 200
    assert an.put(f"/api/tiers/{tid}", json=T | {"nom": "Autre"}).status_code == 409
    assert an.post(f"/api/tiers/{tid}/decision", json={"decision": "approuve", "commentaire": "Conforme"}).status_code == 403
    assert va.post(f"/api/tiers/{tid}/decision", json={"decision": "approuve_conditions", "commentaire": "Conforme"}).status_code == 422
    assert va.post(f"/api/tiers/{tid}/decision", json={"decision": "approuve", "commentaire": "Conforme"}).status_code == 200
    x = an.get(f"/api/tiers/{tid}").json()
    assert x["tiers"]["statut"] == "actif" and x["tiers"]["prochaine_revue"] and x["alertes"] == []
    # Un changement d'actionnariat et une nouvelle liste déclenchent des alertes
    an.post(f"/api/tiers/{tid}/personnes", json={"nom": "Ivan Petrov Fictif", "role": "actionnaire", "pays": "SN"})
    titres = {a["categorie"]: a["niveau"] for a in an.get("/api/alertes").json()}
    assert titres == {"Filtrage": 4, "Suivi": 2}
    h = an.get("/api/hits").json()[0]
    assert an.put(f"/api/hits/{h['id']}", json={"statut": "confirme", "justification": "Même identité"}).status_code == 200
    assert an.get(f"/api/tiers/{tid}").json()["score"]["score"] == 100
    assert an.put(f"/api/hits/{h['id']}", json={"statut": "faux_positif", "justification": "Erreur"}).status_code == 403
    assert va.post(f"/api/tiers/{tid}/statut", json={"statut": "suspendu", "motif": "Sanction"}).status_code == 200
    assert va.post(f"/api/tiers/{tid}/statut", json={"statut": "actif", "motif": "Essai"}).status_code == 409
    j = va.get("/api/journal").json()
    assert j["controle"]["integre"] and len(j["lignes"]) > 10


def test_auteur_ne_decide_pas(eq):
    liste(eq["valideur"])
    e = eq | {"analyste": eq["valideur"]}
    tid = complet(e)
    assert eq["analyste"].post(f"/api/tiers/{tid}/soumettre", json={"synthese": "Complet"}).status_code == 200
    r = eq["valideur"].post(f"/api/tiers/{tid}/decision", json={"decision": "approuve", "commentaire": "Conforme"})
    assert r.status_code == 403 and "autre personne" in r.json()["detail"]


def test_risque_critique_reserve_direction(eq):
    liste(eq["valideur"])
    assert eq["valideur"].put("/api/pays/SN", json={"note": 100, "source": "Test"}).status_code == 200
    tid = complet(eq)
    assert eq["analyste"].post(f"/api/tiers/{tid}/soumettre", json={"synthese": "Complet"}).status_code == 200
    d = {"decision": "approuve", "commentaire": "Exception motivée", "surveillance": True}
    assert eq["valideur"].post(f"/api/tiers/{tid}/decision", json=d).status_code == 403
    assert eq["direction"].post(f"/api/tiers/{tid}/decision", json=d).status_code == 200


def test_flux(eq):
    tid = complet(eq)
    c = "date;sens;montant;devise;contrepartie;pays;mode;motif;justificatif\n"
    r = lambda t: eq["analyste"].post(f"/api/tiers/{tid}/operations/import", content=t.encode(), headers={"content-type": "application/octet-stream"})
    assert "Ligne 2" in r(c + "2024-01-01;entrant;abc;XOF;Alpha;SN;virement;x;oui\n").json()["detail"]
    assert r(c + "2024-01-01;entrant;1 000,50;XOF;Alpha Négoce;SN;virement;Facture 12;oui\n2024-01-05;sortant;5000;XOF;Inconnu Ltd;KP;especes;;non\n").json() == {"nombre": 2}
    ops = eq["analyste"].get("/api/operations").json()
    assert ops[0]["statut"] == "a_examiner" and "pays" in ops[0]["signaux"] and ops[1]["signaux"] == []
    assert eq["analyste"].put(f"/api/operations/{ops[0]['id']}", json={"statut": "suspecte", "avis": "Sans contrat"}).status_code == 403
    assert eq["valideur"].put(f"/api/operations/{ops[0]['id']}", json={"statut": "suspecte", "avis": "Sans contrat"}).status_code == 200
    assert eq["analyste"].get(f"/api/tiers/{tid}").json()["score"]["score"] >= 60


def test_documents(eq, monkeypatch, tmp_path):
    from cryptography.fernet import Fernet
    monkeypatch.setenv("DD_CLE_DOCUMENTS", Fernet.generate_key().decode())
    tid = eq["admin"].post("/api/tiers", json=T).json()["id"]
    eq["admin"].post(f"/api/tiers/{tid}/documents?nom=a.txt&piece=autre&sensibilite=confidentiel", content=b"secret", headers={"content-type": "application/octet-stream"})
    d = eq["analyste"].get(f"/api/tiers/{tid}").json()["documents"][0]
    assert d["accessible"] is False and "fichier" not in d
    assert eq["analyste"].get(f"/api/tiers/{tid}/documents/{d['id']}").status_code == 403
    assert eq["valideur"].get(f"/api/tiers/{tid}/documents/{d['id']}").content == b"secret"
    f = next((tmp_path / "documents").iterdir())
    assert b"secret" not in f.read_bytes()
    f.write_bytes(b"altere")
    assert eq["valideur"].get(f"/api/tiers/{tid}/documents/{d['id']}").status_code == 500


def test_alerte_auto_et_droits(eq):
    an = eq["analyste"]
    tid = an.post("/api/tiers", json=T).json()["id"]
    m = {"titre": "Enquête", "source": "Presse", "date_fait": "2026-01-01", "theme": "corruption", "gravite": "majeure", "statut": "a_verifier"}
    assert an.post(f"/api/tiers/{tid}/mentions", json=m | {"url": "javascript:alert(1)"}).status_code == 422
    assert an.post(f"/api/tiers/{tid}/mentions", json=m).status_code == 200
    x = an.get(f"/api/tiers/{tid}").json()
    a = x["alertes"][0]
    assert a["niveau"] == 3 and an.put(f"/api/alertes/{a['id']}", json={"statut": "cloture", "commentaire": "Vu en comité"}).status_code == 403
    an.put(f"/api/tiers/{tid}/mentions/{x['mentions'][0]['id']}", json=m | {"statut": "ecartee", "analyse": "Homonyme"})
    assert an.get("/api/alertes").json()[0]["statut"] == "cloture"


def test_modele_et_exports(eq):
    eq["analyste"].post("/api/tiers", json=T | {"nom": "=cmd()"})
    m = {"poids": dict(R.POIDS), "seuils": dict(R.SEUILS)}
    assert eq["valideur"].put("/api/reglages/modele", json=m | {"poids": R.POIDS | {"pays": 50}}).status_code == 422
    assert eq["valideur"].put("/api/reglages/modele", json=m | {"seuils": {"modere": 2, "eleve": 3, "critique": 4}}).status_code == 200
    assert eq["lecteur"].get("/api/tableau").json()["critiques"] == 1
    assert "'=cmd()" in eq["lecteur"].get("/api/exports/tiers").text
    assert "UEMOA;SN;1" in eq["lecteur"].get("/api/exports/zones?zones=UEMOA").text
    assert eq["lecteur"].get("/api/exports/journal").status_code == 403


def test_mfa(eq):
    a = eq["lecteur"]
    s = a.post("/api/compte/mfa").json()["secret"]
    import time
    pas = int(time.time() // 30)
    assert a.put("/api/compte/mfa", json={"code": base.totp_code(s, pas)}).status_code == 200
    n = client()
    i = {"email": "lecteur@x.sn", "mdp": MDP}
    assert n.post("/api/connexion", json=i).json() == {"code_requis": True}
    assert n.post("/api/connexion", json=i | {"code": base.totp_code(s, pas)}).status_code == 401  # code déjà utilisé
    assert n.post("/api/connexion", json=i | {"code": base.totp_code(s, pas + 1)}).status_code == 200


def test_totp_rfc6238():
    import base64
    s = base64.b32encode(b"12345678901234567890").decode()
    assert base.totp_code(s, 59 // 30) == "287082"


def test_osint_tolere_les_pannes(eq, monkeypatch):
    def faux(url):
        if "wikipedia" in url:
            return {"query": {"search": [{"title": "Al Pha", "snippet": "<b>x</b>"}]}}
        if "gdelt" in url:
            return {"articles": [{"title": "A", "url": "javascript:x", "seendate": "20260102T0"}, {"title": "B", "url": "https://b", "seendate": "20260102T0"}]}
        raise OSError
    monkeypatch.setattr(osint, "_json", faux)
    r = {x["source"].split()[0]: x for x in eq["analyste"].post("/api/osint", json={"q": "Alpha"}).json()}
    assert [a["titre"] for a in r["Presse"]["resultats"]] == ["B"] and r["Presse"]["resultats"][0]["date"] == "2026-01-02"
    assert r["Wikipédia"]["resultats"][0]["extrait"] == "x" and not r["Registre"]["ok"]


def test_suppression(eq):
    tid = complet(eq)
    assert eq["valideur"].request("DELETE", f"/api/tiers/{tid}", json={"motif": "RGPD"}).status_code == 403
    assert eq["admin"].request("DELETE", f"/api/tiers/{tid}", json={"motif": "RGPD"}).status_code == 200
    assert not list((base.dossier_donnees() / "documents").iterdir())
