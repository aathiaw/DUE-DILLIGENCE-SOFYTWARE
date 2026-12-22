"""Crée le compte administrateur sur une base vide : python -m app.admin"""
import getpass
import sys

from pydantic import ValidationError

from . import base, main as m


def existe() -> bool:
    base.initialiser()
    with base.lecture() as c:
        return bool(c.execute("SELECT 1 FROM utilisateurs").fetchone())


def executer():
    if existe():
        print("Un compte existe déjà : rien à créer.")
        return
    while True:
        nom, email = input("Nom de l'administrateur : ").strip(), input("Adresse e-mail : ").strip()
        mdp = getpass.getpass("Mot de passe (12 caractères minimum, non affiché) : ")
        if mdp != getpass.getpass("Confirmez le mot de passe : "):
            print("Les deux mots de passe diffèrent. Recommencez.\n")
            continue
        try:
            d = m.UtilisateurIn(nom=nom, email=email, role="admin", mdp=mdp)
        except ValidationError as e:
            print("À corriger : " + ", ".join(sorted({str(x["loc"][0]) for x in e.errors()})) + "\n")
            continue
        with base.ecriture() as c:
            if c.execute("SELECT 1 FROM utilisateurs").fetchone():
                sys.exit("Un compte vient d'être créé par ailleurs : arrêt.")
            m._creer_utilisateur(c, d)
            m.journaliser(c, d.email, "Initialisation de l'application")
        print("Compte administrateur créé.")
        return


if __name__ == "__main__":
    try:
        executer()
    except (EOFError, KeyboardInterrupt):
        sys.exit("\nCréation interrompue.")
