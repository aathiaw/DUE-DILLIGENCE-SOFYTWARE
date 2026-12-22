"""Remplit une base vide avec un portefeuille FICTIF : python -m app.demo"""
import secrets
from datetime import date, timedelta

from fastapi import Response

from . import base, filtrage, main as m
from . import referentiel as R

AUJ = date.today()
j = lambda n: (AUJ + timedelta(days=n)).isoformat()
LISTE = "id,name,aliases,birth_date,countries,sanctions,schema\nFX-1,Viktor Zamelnik,V. Zamelnik,1968,xx,Programme fictif A,Person\n" \
        "FX-2,Orlam Shipping FZE,Orlam Maritime,,xx,Programme fictif B,Company\nFX-3,Moussa Diarrassoubakar,,1975,xx,Programme fictif A,Person\n"


def executer(mdp: str | None = None):
    base.initialiser()
    with base.lecture() as c:
        if c.execute("SELECT 1 FROM utilisateurs").fetchone():
            raise SystemExit("La base n'est pas vide : la démonstration n'a pas été chargée.")
    mdp, gens = mdp or secrets.token_urlsafe(12), {}
    m.initialiser(m.UtilisateurIn(email="admin@demo.example", nom="Admin Démo", role="admin", mdp=mdp), Response())
    for role, nom in (("admin", "Admin Démo"), ("analyste", "Analyste Démo"), ("valideur", "Valideur Démo"), ("direction", "Direction Démo"), ("lecteur", "Lecteur Démo")):
        email = f"{role}@demo.example"
        with base.ecriture() as c:
            uid = 1 if role == "admin" else m._creer_utilisateur(c, m.UtilisateurIn(email=email, nom=nom, role=role, mdp=mdp))
        gens[role] = {"id": uid, "email": email, "nom": nom, "role": role}
    an, va, di = gens["analyste"], gens["valideur"], gens["direction"]
    with base.ecriture() as c:
        filtrage.enregistrer_liste(c, "Liste de test (fictive)", "sanction", True, filtrage.lire_liste(LISTE.encode()), base.maintenant())

    def tiers(nom, pays, secteur, relation, expo, enjeu, structure, personnes, **k):
        tid = m.creer_tiers(m.TiersIn(nom=nom, type=k.pop("type", "entreprise"), pays=pays, secteur=secteur, relation=relation,
                                      exposition_publique=expo, enjeu=enjeu, structure=structure, **k), an)["id"]
        for n, role, p, part, ppe in personnes:
            m.ajouter_personne(tid, m.PersonneIn(nom=n, role=role, pays=p, part=part, ppe=ppe), an)
        return tid

    def instruire(tid, partiel=()):
        with base.lecture() as c:
            x = m._ctx(c, tid)
        n = x["score_dossier"]["niveau"]
        for q in R.questions_pour(n):
            m.repondre(tid, q[0], m.ReponseIn(reponse="partiel" if q[0] in partiel else "oui", commentaire="Exemple de constat fictif"), an)
        for p in R.pieces_pour(n, x["tiers"]["type"]):
            m.deposer(tid, an, b"Document de demonstration", f"{p[0]}-demo.txt", p[0], "confidentiel" if p[0] == "identite" else "standard", j(20) if p[0] == "registre" else None)
        m.soumettre(tid, an, "Vérifications réalisées sur données fictives. Avis favorable de l'analyste.")

    a = tiers("Teranga Démo Logistique SA", "SN", "transport", "fournisseur", "indirecte", "modere", "simple", [("Awa Exemplaire", "les_deux", "SN", 100, False)], immatriculation="SN-DEMO-001")
    instruire(a, ("dat2",))
    m.decider(a, m.DecisionIn(decision="approuve", commentaire="Dossier complet, risque maîtrisé."), va)
    b = tiers("Lagune Conseil Démo SARL", "CI", "services", "representant", "directe", "significatif", "groupe",
              [("Koffi Modèle", "les_deux", "CI", 60, True), ("Awa Exemplaire", "actionnaire", "SN", 40, False)], immatriculation="CI-DEMO-114")
    instruire(b, ("abc3", "abc4", "rse2"))
    m.decider(b, m.DecisionIn(decision="approuve_conditions", commentaire="Exposition politique encadrée par des conditions.", surveillance=True, conditions=[
        m.ActionIn(titre="Signer l'avenant anticorruption", responsable="Direction juridique", echeance=j(30)),
        m.ActionIn(titre="Former le représentant aux règles cadeaux", responsable="Conformité", echeance=j(60))]), di)
    m.ajouter_mention(b, m.MentionIn(titre="Article fictif : soupçon de favoritisme dans un appel d'offres", source="Presse de démonstration", date_fait=j(-12), theme="corruption", gravite="majeure", statut="a_verifier"), an)
    o = tiers("Orlam Shiping Démo", "AE", "transport", "partenaire", "aucune", "majeur", "opaque", [("Viktor Zamelnic", "beneficiaire", "AE", 100, False)], alias="Orlam Shipping", immatriculation="AE-DEMO-872")
    for d, mt, cp, p, mode, mo, ju in ((-30, 4_800_000, "Orlam Shiping Démo", "AE", "virement", "Facture de fret", True), (-9, 9_500_000, "Compte tiers inconnu", "KP", "especes", "", False)):
        m.ajouter_operation(o, m.OperationIn(date=j(d), sens="sortant", montant=mt, devise="XOF", contrepartie=cp, pays=p, mode=mode, motif=mo, justificatif=ju), an)
    s = tiers("Sahel Énergie Démo", "ML", "energie", "investisseur", "indirecte", "majeur", "groupe", [("Fanta Fictive", "les_deux", "ML", 80, False)], immatriculation="ML-DEMO-330")
    instruire(s, ("gov3", "aml1"))
    tiers("Atlas Négoce Démo", "MA", "negoce", "intermediaire", "aucune", "significatif", "simple", [], immatriculation="MA-DEMO-051")
    tiers("Kivu Agro Démo", "CD", "agro", "fournisseur", "aucune", "faible", "simple", [("Jean Échantillon", "les_deux", "CD", 100, False)])
    tiers("Fondation Horizon Démo", "SN", "autre", "organisation", "indirecte", "faible", "simple", [("Ndeye Spécimen", "dirigeant", "SN", None, False)], type="association")
    print("Démonstration chargée (données fictives).\nComptes : " + ", ".join(g["email"] for g in gens.values()) + f"\nMot de passe commun : {mdp}")


if __name__ == "__main__":
    executer()
