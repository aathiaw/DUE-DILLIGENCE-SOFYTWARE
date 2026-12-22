"""Garanties attendues de la base, quel que soit le moteur."""
from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi.testclient import TestClient

from app import base, main, metier, sgbd


@pytest.fixture
def db(tmp_path, monkeypatch):
    monkeypatch.setenv("DD_DATA_DIR", str(tmp_path))
    base.initialiser()


def _tiers(c, nom="Été 100 % SA"):
    return c.execute("INSERT INTO tiers(nom,alias,type,forme,immatriculation,pays,pays_operation,secteur,relation,exposition_publique,enjeu,structure,"
                     "description,statut_le,cree_le) VALUES(?,'','entreprise','','','SN','[]','tech','client','aucune','faible','simple','',?,?)",
                     (nom, base.maintenant(), base.maintenant())).lastrowid


def test_transaction_annulee_en_cas_d_erreur(db):
    with pytest.raises(ZeroDivisionError), base.ecriture() as c:
        _tiers(c)
        1 / 0
    with base.lecture() as c:
        assert c.execute("SELECT COUNT(*) FROM tiers").fetchone()[0] == 0


def test_ecritures_simultanees_gardent_le_journal_integre(db):
    def ecrire(i):
        with base.ecriture() as c:
            base.journaliser(c, "u", f"action {i}")
    with ThreadPoolExecutor(12) as p:
        list(p.map(ecrire, range(60)))
    with base.lecture() as c:
        assert base.verifier_journal(c) == {"integre": True, "verifiees": 60}


def test_initialisation_repetable_et_simultanee(db):
    with ThreadPoolExecutor(4) as p:
        list(p.map(lambda _: base.initialiser(), range(8)))
    with base.lecture() as c:
        assert c.execute("SELECT COUNT(*) FROM notes_pays").fetchone()[0] == 3


def test_nombre_de_requetes_independant_du_nombre_de_tiers(db):
    class Compteur:
        def __init__(self, c):
            self.c, self.n = c, 0

        def execute(self, *a):
            self.n += 1
            return self.c.execute(*a)
    mesures = []
    for ajout in (2, 20):
        with base.ecriture() as c:
            for i in range(ajout):
                _tiers(c, f"T{ajout}-{i}")
            metier.actualiser_tout(c)  # crée les alertes
            k = Compteur(c)
            assert metier.tableau(k, metier.actualiser_tout(k))["suivis"] >= ajout
            mesures.append(k.n)
    assert mesures[0] == mesures[1]


def test_email_unique_sans_tenir_compte_de_la_casse_et_recherche(db):
    c = TestClient(main.app, headers={"x-veritas": "1"})
    mdp = "motdepasse-long"
    assert c.post("/api/initialiser", json={"email": "Admin@X.sn", "nom": "A\0dmin", "role": "admin", "mdp": mdp}).status_code == 200
    assert c.post("/api/connexion", json={"email": "ADMIN@x.sn", "mdp": mdp}).status_code == 200
    assert c.post("/api/utilisateurs", json={"email": "admin@x.SN", "nom": "Bis", "role": "lecteur", "mdp": mdp}).status_code in (409, 422)
    assert c.post("/api/connexion", json={"email": "x\0y@x.sn", "mdp": "z"}).status_code == 401
    assert c.get("/api/journal").json()["controle"]["integre"]
    with base.ecriture() as b:
        _tiers(b)
    assert len(c.get("/api/recherche?q=sa").json()["tiers"]) == 1
    assert len(c.get("/api/recherche?q=100 %25").json()["tiers"]) == 1
    assert c.get("/api/recherche?q=10_ %25").json()["tiers"] == []
    assert len(c.get("/api/journal?q=connexion").json()["lignes"]) >= 1


def test_base_injoignable_donne_un_message_clair(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "postgresql://u:secret@127.0.0.1:1/x")
    monkeypatch.setattr(sgbd, "ATTENTE", 1)
    r = TestClient(main.app).get("/api/etat")
    assert r.status_code == 503 and "secret" not in r.text
    sgbd.fermer()
