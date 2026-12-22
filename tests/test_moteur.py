import pytest

from app import base, filtrage, scoring

T = {"type": "entreprise", "pays": "SN", "pays_operation": [], "secteur": "tech", "relation": "client",
     "exposition_publique": "aucune", "enjeu": "faible", "structure": "simple"}
BE = {"nom": "Awa Exemple", "role": "beneficiaire", "pays": "SN", "ppe": 0}


def ev(t=T, p=(BE,), rep=None, m=(), h=(), notes=None):
    return scoring.evaluer(t, list(p), rep or {}, list(m), list(h), notes if notes is not None else {"SN": 20})


def test_score_de_base_et_controles():
    sans = ev()
    avec = ev(rep={q[0]: {"reponse": "oui"} for q in scoring.R.QUESTIONS})
    assert sans["bande"] == "faible" and sans["controles"] == 0
    assert avec["controles"] == 100 and avec["score"] < sans["score"] and avec["niveau"] == sans["niveau"]


def test_planchers():
    assert ev(h=[{"statut": "confirme", "categorie": "sanction"}])["score"] == 100
    assert ev(h=[{"statut": "a_traiter", "categorie": "sanction"}])["score"] < 100
    assert ev(p=[{**BE, "ppe": 1}])["niveau"] == "renforcee"
    assert ev(notes={"SN": 100})["bande"] == "critique"


def test_beneficiaire_absent_augmente_le_risque():
    assert ev(p=[])["inherent"] > ev()["inherent"]


def test_notoriete():
    m = {"statut": "confirmee", "gravite": "majeure", "date_fait": scoring.date.today().isoformat()}
    assert ev(m=[m])["score"] > ev()["score"]
    assert ev(m=[{**m, "statut": "ecartee"}])["score"] == ev()["score"]


def test_normalisation():
    assert filtrage.normaliser("Société Générique S.A.R.L.") == "societe generique"
    assert filtrage.normaliser("ØRSTED Łódź") == "orsted lodz"


def test_formats_de_listes():
    os_ = b'"id","schema","name","aliases","birth_date","countries","sanctions"\n"x1","Person","Ivan Fictif","I. Fictif;Vanya Fictif","1970","ru","Prog"\n'
    assert filtrage.lire_liste(os_)[0]["alias"] == ["I. Fictif", "Vanya Fictif"]
    ofac = b'36,"FICTIF, Ivan","individual","PROG",-0- ,-0- ,-0- ,-0- ,-0- ,-0- ,-0- ,"DOB 01 Jan 1970; POB X."\r\n\x1a'
    assert filtrage.lire_liste(ofac)[0]["naissance"] == "01 Jan 1970"
    assert filtrage.lire_liste("nom;pays\nÉtoile;SN\n".encode("latin-1"))[0]["nom"] == "Étoile"
    with pytest.raises(filtrage.ErreurListe):
        filtrage.lire_liste(b"a,b\n1,2\n")


@pytest.fixture
def db(tmp_path, monkeypatch):
    monkeypatch.setenv("DD_DATA_DIR", str(tmp_path))
    base.initialiser()


def test_filtrage_conserve_les_decisions(db):
    with base.ecriture() as c:
        c.execute("INSERT INTO tiers(nom,alias,type,forme,immatriculation,pays,pays_operation,secteur,relation,exposition_publique,"
                  "enjeu,structure,description,statut_le,cree_le) VALUES('Jean Dupont','','personne','','','SN','[]','tech','client',"
                  "'aucune','faible','simple','','x','x')")
        assert not filtrage.filtrer_tiers(c, 1, "t")["execute"]
        liste = filtrage.lire_liste(b"id,name\n1,Dupont Jean Pierre\n2,Marie Autre\n")
        filtrage.enregistrer_liste(c, "L", "sanction", False, liste, "t")
        assert filtrage.filtrer_tiers(c, 1, "t")["nouvelles"] == 1
        c.execute("UPDATE hits SET statut='faux_positif'")
        filtrage.enregistrer_liste(c, "L", "sanction", False, liste, "t2")
        assert filtrage.filtrer_tiers(c, 1, "t2")["nouvelles"] == 0
        assert [h["statut"] for h in c.execute("SELECT * FROM hits")] == ["faux_positif"]


def test_journal_detecte_une_alteration(db):
    with base.ecriture() as c:
        base.journaliser(c, "a", "x", 1, k="v")
        base.journaliser(c, "a", "y")
        assert base.verifier_journal(c) == {"integre": True, "verifiees": 2}
        c.execute("UPDATE audit SET detail='{}' WHERE id=1")
        assert not base.verifier_journal(c)["integre"]


def test_mot_de_passe():
    h = base.hacher_mdp("secret-long")
    assert base.verifier_mdp("secret-long", h) and not base.verifier_mdp("autre", h)
