"""API de l'application Veritas. Les règles de gestion sont dans metier.py, scoring.py, filtrage.py et flux.py."""
import csv
import hashlib
import io
import json
import logging
import os
import re
import secrets
import time
from contextlib import asynccontextmanager
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Annotated, Literal
from urllib.parse import quote

from cryptography.fernet import Fernet, InvalidToken
from fastapi import Body, Depends, FastAPI, HTTPException, Query, Request, Response
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import AfterValidator, BaseModel, ConfigDict, Field, ValidationError, field_validator

from . import base, filtrage, flux, metier, osint, scoring, sgbd
from . import referentiel as R
from .base import ecriture, journaliser, lecture, maintenant

DOC_MAX, LISTE_MAX = 20_000_000, 150_000_000
INACTIVITE, DUREE_MAX = timedelta(minutes=30), timedelta(hours=12)
STATIC = Path(__file__).resolve().parent.parent / "static"


@asynccontextmanager
async def cycle(_):
    base.initialiser()
    yield
    sgbd.fermer()


app = FastAPI(title="Veritas : due diligence", lifespan=cycle, docs_url=None, redoc_url=None, openapi_url=None)


@app.middleware("http")
async def protections(request: Request, suivant):
    if request.method not in ("GET", "HEAD"):
        # En-tête impossible à poser depuis un autre site : complète SameSite=Strict contre le CSRF.
        if request.headers.get("x-veritas") != "1":
            return JSONResponse({"detail": "Requête refusée."}, 403)
        taille = request.headers.get("content-length", "0" if "transfer-encoding" not in request.headers else "x")
        if not taille.isdigit():
            return JSONResponse({"detail": "Taille de la requête requise."}, 411)
        limite = LISTE_MAX if request.url.path == "/api/listes" else DOC_MAX
        if int(taille) > limite:
            return JSONResponse({"detail": f"Fichier trop volumineux ({limite // 1_000_000} Mo maximum)."}, 413)
    r = await suivant(request)
    r.headers["X-Content-Type-Options"] = "nosniff"
    r.headers["X-Frame-Options"] = "DENY"
    r.headers["Referrer-Policy"] = "no-referrer"
    r.headers["Content-Security-Policy"] = ("default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; "
                                            "object-src 'none'; base-uri 'none'; form-action 'self'; frame-ancestors 'none'")
    r.headers["Cache-Control"] = "no-store" if request.url.path.startswith("/api") else "no-cache"
    return r


# ---------------------------------------------------------------- validation

def _parmi(valeurs):
    def verifier(v):
        if v not in valeurs:
            raise ValueError("valeur non reconnue")
        return v
    return AfterValidator(verifier)


def _jour(v: str) -> str:
    try:
        return date.fromisoformat(v).isoformat()
    except ValueError:
        raise ValueError("date invalide") from None


def _jour_passe(v: str) -> str:
    if _jour(v) > date.today().isoformat():
        raise ValueError("la date est dans le futur")
    return _jour(v)


Texte = Annotated[str, Field(min_length=1, max_length=300)]
Long = Annotated[str, Field(max_length=5000)]
Motif = Annotated[str, Field(min_length=3, max_length=5000)]
Pays = Annotated[str, _parmi(set(R.PAYS))]
Jour, JourPasse = Annotated[str, AfterValidator(_jour)], Annotated[str, AfterValidator(_jour_passe)]


class Modele(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")


class TiersIn(Modele):
    nom: Texte
    alias: Annotated[str, Field(max_length=1000)] = ""
    type: Annotated[str, _parmi(R.TYPES_TIERS)]
    forme: Annotated[str, Field(max_length=100)] = ""
    immatriculation: Annotated[str, Field(max_length=100)] = ""
    pays: Pays
    pays_operation: Annotated[list[Pays], Field(max_length=60)] = []
    secteur: Annotated[str, _parmi(R.SECTEURS)]
    relation: Annotated[str, _parmi(R.RELATIONS)]
    exposition_publique: Annotated[str, _parmi(R.EXPOSITION_PUBLIQUE)]
    enjeu: Annotated[str, _parmi(R.ENJEUX)]
    structure: Annotated[str, _parmi(R.STRUCTURES)]
    description: Long = ""
    responsable_id: int | None = None


class PersonneIn(Modele):
    nom: Texte
    role: Literal["dirigeant", "beneficiaire", "les_deux", "actionnaire", "autre"]
    pays: Annotated[str, _parmi({"", *R.PAYS})] = ""
    naissance: JourPasse | None = None
    part: Annotated[float, Field(ge=0, le=100)] | None = None
    ppe: bool = False


class ReponseIn(Modele):
    reponse: Annotated[str, _parmi(R.REPONSES)]
    commentaire: Long = ""


class MentionIn(Modele):
    titre: Texte
    source: Texte
    url: Annotated[str, Field(max_length=2000, pattern=r"^(https?://\S+)?$")] = ""
    date_fait: JourPasse
    theme: Annotated[str, _parmi(R.THEMES_NOTORIETE)]
    gravite: Annotated[str, _parmi(R.GRAVITES)]
    statut: Annotated[str, _parmi(R.STATUTS_MENTION)]
    analyse: Long = ""


class OperationIn(Modele):
    date: JourPasse
    sens: Literal["entrant", "sortant"]
    montant: Annotated[float, Field(gt=0, lt=1e15)]
    devise: Annotated[str, Field(pattern=r"^[A-Z]{3,5}$")]
    contrepartie: Texte
    pays: Pays
    mode: Annotated[str, _parmi(R.MODES_PAIEMENT)]
    motif: Annotated[str, Field(max_length=1000)] = ""
    justificatif: bool = False


class ActionIn(Modele):
    titre: Texte
    responsable: Texte
    echeance: Jour


class DecisionIn(Modele):
    decision: Literal["approuve", "approuve_conditions", "refuse", "complement"]
    commentaire: Motif
    surveillance: bool = False
    conditions: Annotated[list[ActionIn], Field(max_length=30)] = []


class UtilisateurIn(Modele):
    email: Annotated[str, Field(max_length=200, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")]
    nom: Texte
    role: Annotated[str, _parmi(R.ROLES)]
    mdp: Annotated[str, Field(min_length=12, max_length=200)]


class ModeleRisque(Modele):
    poids: dict[str, Annotated[int, Field(ge=0, le=50)]]
    seuils: dict[str, Annotated[int, Field(ge=1, le=100)]]

    @field_validator("poids")
    @classmethod
    def _poids(cls, v):
        if set(v) != set(R.POIDS) or sum(v.values()) != 100:
            raise ValueError("le total des poids doit être égal à 100")
        return v

    @field_validator("seuils")
    @classmethod
    def _seuils(cls, v):
        if set(v) != set(R.SEUILS) or not v["modere"] < v["eleve"] < v["critique"]:
            raise ValueError("les seuils doivent être croissants")
        return v


# ---------------------------------------------------------------- comptes

def _hache(jeton: str) -> str:
    return hashlib.sha256(jeton.encode()).hexdigest()


def _iso(d: datetime) -> str:
    return d.strftime("%Y-%m-%dT%H:%M:%SZ")


def utilisateur(request: Request) -> dict:
    jeton = _hache(request.cookies.get("veritas", ""))
    with lecture() as c:
        r = c.execute("SELECT u.id, u.email, u.nom, u.role, u.totp_actif, s.cree_le AS debut, s.expire_le FROM sessions s "
                      "JOIN utilisateurs u ON u.id=s.utilisateur_id WHERE s.jeton=? AND s.expire_le>? AND u.actif=1",
                      (jeton, maintenant())).fetchone()
        if not r:
            raise HTTPException(401, "Session expirée. Reconnectez-vous.")
        u, t = dict(r), datetime.now(timezone.utc)
        fin = _iso(min(t + INACTIVITE, datetime.fromisoformat(u["debut"]) + DUREE_MAX))
        if fin[:16] > u["expire_le"][:16]:  # au plus une écriture par minute
            c.execute("UPDATE sessions SET expire_le=? WHERE jeton=?", (fin, jeton))
    return u


def exiger(*roles):
    def verifier(u: Annotated[dict, Depends(utilisateur)]) -> dict:
        if u["role"] not in roles:
            raise HTTPException(403, "Votre rôle ne permet pas cette action.")
        return u
    return verifier


Tous = Annotated[dict, Depends(utilisateur)]
Editeur = Annotated[dict, Depends(exiger("analyste", "valideur", "direction", "admin"))]
Decideur = Annotated[dict, Depends(exiger("valideur", "direction"))]
Pilote = Annotated[dict, Depends(exiger("valideur", "direction", "admin"))]
Admin = Annotated[dict, Depends(exiger("admin"))]

_echecs: dict[tuple, list[float]] = {}
_LEURRE = base.hacher_mdp(secrets.token_hex(8))


def _ouvrir_session(c, reponse: Response, uid: int):
    c.execute("DELETE FROM sessions WHERE expire_le<?", (maintenant(),))
    jeton, t = secrets.token_urlsafe(32), datetime.now(timezone.utc)
    c.execute("INSERT INTO sessions(jeton,utilisateur_id,cree_le,expire_le) VALUES(?,?,?,?)", (_hache(jeton), uid, _iso(t), _iso(t + INACTIVITE)))
    reponse.set_cookie("veritas", jeton, httponly=True, samesite="strict", secure=os.environ.get("DD_HTTPS") == "1", path="/")


@app.exception_handler(sgbd.psycopg.OperationalError)
@app.exception_handler(sgbd.PoolTimeout)
async def base_absente(_, e):
    logging.getLogger("uvicorn.error").error("Base de données injoignable : %s", type(e).__name__)
    return JSONResponse({"detail": "La base de données ne répond pas. Réessayez dans un instant."}, 503)


@app.get("/api/etat")
def etat():
    with lecture() as c:
        return {"initialise": bool(c.execute("SELECT 1 FROM utilisateurs").fetchone())}


@app.post("/api/initialiser")
def initialiser(d: UtilisateurIn, reponse: Response):
    with ecriture() as c:
        if c.execute("SELECT 1 FROM utilisateurs").fetchone():
            raise HTTPException(409, "L'application est déjà initialisée.")
        uid = _creer_utilisateur(c, d.model_copy(update={"role": "admin"}))
        journaliser(c, d.email, "Initialisation de l'application")
        _ouvrir_session(c, reponse, uid)
    return {"ok": True}


@app.post("/api/connexion")
def connexion(request: Request, reponse: Response, email: Annotated[str, Body(max_length=200)], mdp: Annotated[str, Body(max_length=200)],
              code: Annotated[str, Body(max_length=10)] = ""):
    cle, t = (request.client.host if request.client else "", email.strip().lower()), time.time()
    if len(_echecs) > 10_000:
        _echecs.clear()
    recents = [x for x in _echecs.get(cle, []) if t - x < 300]
    if len(recents) >= 5:
        raise HTTPException(429, "Trop de tentatives. Réessayez dans 5 minutes.")
    with ecriture() as c:
        u = c.execute("SELECT * FROM utilisateurs WHERE lower(email)=lower(?) AND actif=1", (email.strip(),)).fetchone()
        bon = base.verifier_mdp(mdp, u["mdp"] if u else _LEURRE) and u is not None
        if bon and u["totp_actif"]:
            if not code:
                return {"code_requis": True}
            pas = base.verifier_totp(u["totp"], code.strip().replace(" ", ""), u["totp_pas"])
            bon = pas is not None
            if bon:
                c.execute("UPDATE utilisateurs SET totp_pas=? WHERE id=?", (pas, u["id"]))
        journaliser(c, email.strip(), "Connexion" if bon else "Échec de connexion", ip=cle[0])
        if bon:
            _ouvrir_session(c, reponse, u["id"])
    if not bon:
        _echecs[cle] = [*recents, t]
        raise HTTPException(401, "Adresse, mot de passe ou code incorrect.")
    _echecs.pop(cle, None)
    return {"ok": True}


@app.post("/api/deconnexion")
def deconnexion(request: Request, reponse: Response):
    with ecriture() as c:
        c.execute("DELETE FROM sessions WHERE jeton=?", (_hache(request.cookies.get("veritas", "")),))
    reponse.delete_cookie("veritas", path="/")
    return {"ok": True}


@app.get("/api/session")
def session(u: Tous):
    with lecture() as c:
        n, crit = c.execute("SELECT COUNT(*), COALESCE(SUM(CASE WHEN niveau=4 THEN 1 ELSE 0 END),0) FROM alertes WHERE statut!='cloture'").fetchone()
        gens = metier.lignes(c, "SELECT id, nom, role FROM utilisateurs WHERE actif=1 ORDER BY nom")
        ref = R.public()
        ref["notes_pays"] = metier.notes_pays(c)
    return {"utilisateur": {k: u[k] for k in ("id", "nom", "email", "role", "totp_actif")}, "referentiel": ref,
            "alertes": n, "critiques": crit, "equipe": gens}


@app.post("/api/compte/mdp")
def changer_mdp(u: Tous, ancien: Annotated[str, Body(max_length=200)], nouveau: Annotated[str, Body(min_length=12, max_length=200)], request: Request):
    with ecriture() as c:
        if not base.verifier_mdp(ancien, c.execute("SELECT mdp FROM utilisateurs WHERE id=?", (u["id"],)).fetchone()[0]):
            raise HTTPException(400, "Le mot de passe actuel est incorrect.")
        c.execute("UPDATE utilisateurs SET mdp=? WHERE id=?", (base.hacher_mdp(nouveau), u["id"]))
        c.execute("DELETE FROM sessions WHERE utilisateur_id=? AND jeton!=?", (u["id"], _hache(request.cookies.get("veritas", ""))))
        journaliser(c, u["email"], "Changement de mot de passe")
    return {"ok": True}


@app.post("/api/compte/mfa")
def preparer_mfa(u: Tous):
    if u["totp_actif"]:
        raise HTTPException(409, "La double authentification est déjà active.")
    s = base.nouveau_totp()
    with ecriture() as c:
        c.execute("UPDATE utilisateurs SET totp=? WHERE id=?", (s, u["id"]))
    return {"secret": s, "uri": f"otpauth://totp/Veritas:{quote(u['email'])}?secret={s}&issuer=Veritas"}


@app.put("/api/compte/mfa")
def activer_mfa(u: Tous, code: Annotated[str, Body(embed=True, max_length=10)]):
    with ecriture() as c:
        r = c.execute("SELECT totp, totp_actif, totp_pas FROM utilisateurs WHERE id=?", (u["id"],)).fetchone()
        pas = base.verifier_totp(r["totp"], code.replace(" ", ""), r["totp_pas"]) if r["totp"] and not r["totp_actif"] else None
        if pas is None:
            raise HTTPException(400, "Code incorrect.")
        c.execute("UPDATE utilisateurs SET totp_actif=1, totp_pas=? WHERE id=?", (pas, u["id"]))
        journaliser(c, u["email"], "Double authentification activée")
    return {"ok": True}


def _creer_utilisateur(c, d: UtilisateurIn) -> int:
    if c.execute("SELECT 1 FROM utilisateurs WHERE lower(email)=lower(?)", (d.email,)).fetchone():
        raise HTTPException(409, "Cette adresse est déjà utilisée.")
    return c.execute("INSERT INTO utilisateurs(email,nom,role,mdp,cree_le) VALUES(?,?,?,?,?)",
                     (d.email, d.nom, d.role, base.hacher_mdp(d.mdp), maintenant())).lastrowid


@app.get("/api/utilisateurs")
def utilisateurs(_: Admin):
    with lecture() as c:
        return metier.lignes(c, "SELECT id, email, nom, role, actif, totp_actif, cree_le FROM utilisateurs ORDER BY nom")


@app.post("/api/utilisateurs")
def creer_utilisateur(d: UtilisateurIn, u: Admin):
    with ecriture() as c:
        uid = _creer_utilisateur(c, d)
        journaliser(c, u["email"], "Création d'un utilisateur", email=d.email, role=d.role)
    return {"id": uid}


@app.put("/api/utilisateurs/{uid}")
def modifier_utilisateur(uid: int, u: Admin, role: Annotated[str, Body(), _parmi(R.ROLES)], actif: Annotated[bool, Body()],
                         mdp: Annotated[str | None, Body(min_length=12, max_length=200)] = None):
    with ecriture() as c:
        r = c.execute("SELECT * FROM utilisateurs WHERE id=?", (uid,)).fetchone()
        if not r:
            raise HTTPException(404, "Utilisateur introuvable.")
        c.execute("UPDATE utilisateurs SET role=?, actif=? WHERE id=?", (role, actif, uid))
        if not c.execute("SELECT 1 FROM utilisateurs WHERE role='admin' AND actif=1").fetchone():
            raise HTTPException(409, "Il doit rester au moins un administrateur actif.")
        if mdp:  # la réinitialisation retire aussi la double authentification (téléphone perdu)
            c.execute("UPDATE utilisateurs SET mdp=?, totp=NULL, totp_actif=0 WHERE id=?", (base.hacher_mdp(mdp), uid))
        if mdp or not actif or role != r["role"]:
            c.execute("DELETE FROM sessions WHERE utilisateur_id=?", (uid,))
        journaliser(c, u["email"], "Modification d'un utilisateur", email=r["email"], role=role, actif=actif, mdp_reinitialise=bool(mdp))
    return {"ok": True}


# ---------------------------------------------------------------- tiers

def _ctx(c, tid: int) -> dict:
    x = metier.contexte(c, tid)
    if not x:
        raise HTTPException(404, "Tiers introuvable.")
    return x


def _modifiable(x: dict):
    if x["ouvert"] and x["ouvert"]["statut"] == "en_validation":
        raise HTTPException(409, "Le dossier est en cours de validation : il n'est plus modifiable.")


def _valeurs_tiers(c, d: TiersIn) -> dict:
    if d.responsable_id and not c.execute("SELECT 1 FROM utilisateurs WHERE id=? AND actif=1", (d.responsable_id,)).fetchone():
        raise HTTPException(422, "Responsable inconnu.")
    return d.model_dump() | {"pays_operation": json.dumps(sorted(set(d.pays_operation)))}


@app.post("/api/tiers")
def creer_tiers(d: TiersIn, u: Editeur):
    with ecriture() as c:
        cible = filtrage.normaliser(d.nom)
        for r in c.execute("SELECT nom, immatriculation FROM tiers WHERE pays=?", (d.pays,)):
            if filtrage.normaliser(r["nom"]) == cible or (d.immatriculation and r["immatriculation"].casefold() == d.immatriculation.casefold()):
                raise HTTPException(409, f"Ce tiers existe déjà : {r['nom']}.")
        v = _valeurs_tiers(c, d) | {"cree_le": maintenant(), "statut_le": maintenant()}
        v["responsable_id"] = v["responsable_id"] or u["id"]
        tid = c.execute(f"INSERT INTO tiers({','.join(v)}) VALUES({','.join('?' * len(v))})", tuple(v.values())).lastrowid
        c.execute("INSERT INTO dossiers(tiers_id,statut,cree_le,cree_par) VALUES(?,?,?,?)", (tid, "en_cours", maintenant(), u["id"]))
        journaliser(c, u["email"], "Création du tiers", tid, nom=d.nom)
        filtrage.filtrer_tiers(c, tid, maintenant())
        metier.actualiser(c, tid)
    return {"id": tid}


@app.get("/api/tiers/{tid}")
def lire_tiers(tid: int, u: Tous):
    with ecriture() as c:
        x = _ctx(c, tid)
        limite = _iso(datetime.now(timezone.utc) - timedelta(hours=1))
        if not c.execute("SELECT 1 FROM audit WHERE tiers_id=? AND qui=? AND action='Consultation' AND quand>?", (tid, u["email"], limite)).fetchone():
            journaliser(c, u["email"], "Consultation", tid)
        x["alertes"] = metier.lignes(c, "SELECT * FROM alertes WHERE tiers_id=? ORDER BY statut='cloture', niveau DESC, id DESC", tid)
        x["journal"] = metier.lignes(c, "SELECT id, quand, qui, action, detail FROM audit WHERE tiers_id=? ORDER BY id DESC LIMIT 300", tid)
        x["liens"] = _liens(c, tid)
        x["listes_demo"] = bool(c.execute("SELECT 1 FROM listes WHERE demo=1").fetchone())
    x["documents"] = [{k: v for k, v in d.items() if k not in ("fichier", "chiffre")} | {"accessible": _peut_lire(u, d, x["tiers"])} for d in x["documents"]]
    if x["ouvert"]:
        n = x["score_dossier"]["niveau"]
        x["exigences"] = {"niveau": n, "questions": [q[0] for q in R.questions_pour(n)],
                          "pieces": [p[0] for p in R.pieces_pour(n, x["tiers"]["type"])], "blocages": metier.blocages(x)}
    for d in x["dossiers"]:
        if d["instantane"]:
            d["instantane"] = {"score": d["instantane"]["score"], "listes": d["instantane"]["listes"]}
    x["recommandation"] = R.RECOMMANDATIONS[x["score"]["bande"]]
    del x["notes_pays"], x["ouvert"], x["decide"]
    return x


@app.put("/api/tiers/{tid}")
def modifier_tiers(tid: int, d: TiersIn, u: Editeur):
    with ecriture() as c:
        x = _ctx(c, tid)
        _modifiable(x)
        v = _valeurs_tiers(c, d)
        avant = x["tiers"] | {"pays_operation": json.dumps(x["tiers"]["pays_operation"])}
        change = {k: [avant[k], n] for k, n in v.items() if avant[k] != n}
        if change:
            c.execute(f"UPDATE tiers SET {','.join(k + '=?' for k in v)} WHERE id=?", (*v.values(), tid))
            journaliser(c, u["email"], "Modification du tiers", tid, changements=change)
            filtrage.filtrer_tiers(c, tid, maintenant())
            metier.actualiser(c, tid)
    return {"ok": True}


@app.delete("/api/tiers/{tid}")
def supprimer_tiers(tid: int, u: Admin, motif: Annotated[Motif, Body(embed=True)]):
    with ecriture() as c:
        x = _ctx(c, tid)
        c.execute("DELETE FROM tiers WHERE id=?", (tid,))
        journaliser(c, u["email"], "Suppression du tiers", tid, motif=motif)
    for d in x["documents"]:
        (base.dossier_donnees() / "documents" / d["fichier"]).unlink(missing_ok=True)
    return {"ok": True}


@app.post("/api/tiers/{tid}/statut")
def changer_statut(tid: int, u: Pilote, statut: Annotated[Literal["actif", "suspendu", "sorti"], Body()], motif: Annotated[Motif, Body()],
                   surveillance: Annotated[bool, Body()] = False):
    with ecriture() as c:
        x = _ctx(c, tid)
        d = x["decide"]
        if statut == "actif" and (not d or d["statut"] == "refuse" or metier.sanctionne(x)):
            raise HTTPException(409, "Seul un tiers approuvé et non sanctionné peut être autorisé.")
        if statut == "sorti" and x["ouvert"]:
            raise HTTPException(409, "Terminez d'abord le dossier en cours.")
        revue = x["tiers"]["prochaine_revue"]
        if surveillance and statut == "actif":
            revue = min(revue or "9999", metier.ajouter_mois(date.today(), R.VALIDITE_SURVEILLANCE).isoformat())
        c.execute("UPDATE tiers SET statut=?, statut_le=?, surveillance=?, prochaine_revue=? WHERE id=?",
                  (statut, maintenant(), surveillance, None if statut == "sorti" else revue, tid))
        journaliser(c, u["email"], "Changement de statut", tid, statut=statut, surveillance=surveillance, motif=motif)
        metier.actualiser(c, tid)
    return {"ok": True}


@app.post("/api/tiers/{tid}/notes")
def ajouter_note(tid: int, u: Editeur, texte: Annotated[Motif, Body(embed=True)]):
    with ecriture() as c:
        _ctx(c, tid)
        journaliser(c, u["email"], "Note", tid, texte=texte)
    return {"ok": True}


def _personne(c, tid, d: PersonneIn, u, pid=None):
    _modifiable(_ctx(c, tid))
    v = d.model_dump()
    if pid is None:
        c.execute(f"INSERT INTO personnes(tiers_id,{','.join(v)}) VALUES(?{',?' * len(v)})", (tid, *v.values()))
    elif not c.execute(f"UPDATE personnes SET {','.join(k + '=?' for k in v)} WHERE id=? AND tiers_id=?", (*v.values(), pid, tid)).rowcount:
        raise HTTPException(404, "Personne introuvable.")
    journaliser(c, u["email"], "Ajout d'une personne liée" if pid is None else "Modification d'une personne liée", tid, **v)
    filtrage.filtrer_tiers(c, tid, maintenant())
    metier.actualiser(c, tid)
    return {"ok": True}


@app.post("/api/tiers/{tid}/personnes")
def ajouter_personne(tid: int, d: PersonneIn, u: Editeur):
    with ecriture() as c:
        return _personne(c, tid, d, u)


@app.put("/api/tiers/{tid}/personnes/{pid}")
def modifier_personne(tid: int, pid: int, d: PersonneIn, u: Editeur):
    with ecriture() as c:
        return _personne(c, tid, d, u, pid)


@app.delete("/api/tiers/{tid}/personnes/{pid}")
def retirer_personne(tid: int, pid: int, u: Editeur):
    with ecriture() as c:
        _modifiable(_ctx(c, tid))
        r = c.execute("SELECT nom FROM personnes WHERE id=? AND tiers_id=?", (pid, tid)).fetchone()
        if not r:
            raise HTTPException(404, "Personne introuvable.")
        c.execute("DELETE FROM personnes WHERE id=?", (pid,))
        journaliser(c, u["email"], "Retrait d'une personne liée", tid, nom=r["nom"])
        filtrage.filtrer_tiers(c, tid, maintenant())
        metier.actualiser(c, tid)
    return {"ok": True}


def _liens(c, tid: int | None = None) -> list[dict]:
    """Personnes portant le même nom dans plusieurs tiers : liens possibles à vérifier."""
    groupes: dict[str, list] = {}
    for p in metier.lignes(c, "SELECT p.nom, p.role, p.naissance, t.id AS tiers_id, t.nom AS tiers FROM personnes p JOIN tiers t ON t.id=p.tiers_id"):
        groupes.setdefault(filtrage.normaliser(p["nom"]), []).append(p)
    res = []
    for g in groupes.values():
        ids = {p["tiers_id"] for p in g}
        if len(ids) > 1 and (tid is None or tid in ids):
            res.append({"nom": g[0]["nom"], "tiers": [p for p in g if p["tiers_id"] != tid]})
    return res


# ---------------------------------------------------------------- dossier de due diligence

@app.post("/api/tiers/{tid}/dossiers")
def ouvrir_dossier(tid: int, u: Editeur):
    with ecriture() as c:
        x = _ctx(c, tid)
        if x["ouvert"]:
            raise HTTPException(409, "Un dossier est déjà ouvert pour ce tiers.")
        c.execute("INSERT INTO dossiers(tiers_id,statut,cree_le,cree_par) VALUES(?,?,?,?)", (tid, "en_cours", maintenant(), u["id"]))
        if x["tiers"]["statut"] in ("refuse", "sorti"):
            c.execute("UPDATE tiers SET statut='evaluation', statut_le=? WHERE id=?", (maintenant(), tid))
        journaliser(c, u["email"], "Ouverture d'une réévaluation", tid)
        filtrage.filtrer_tiers(c, tid, maintenant())
        metier.actualiser(c, tid)
    return {"ok": True}


def _dossier_editable(c, tid) -> dict:
    x = _ctx(c, tid)
    if not x["ouvert"]:
        raise HTTPException(409, "Aucun dossier n'est ouvert.")
    _modifiable(x)
    return x


@app.put("/api/tiers/{tid}/reponses/{qid}")
def repondre(tid: int, qid: Annotated[str, _parmi({q[0] for q in R.QUESTIONS})], d: ReponseIn, u: Editeur):
    with ecriture() as c:
        x = _dossier_editable(c, tid)
        if d.reponse in ("na", "non") and len(d.commentaire) < 3:
            raise HTTPException(422, "Justifiez les réponses « Non » et « Sans objet ».")
        c.execute("INSERT INTO reponses VALUES(?,?,?,?) ON CONFLICT(dossier_id,question) DO UPDATE SET reponse=excluded.reponse, commentaire=excluded.commentaire",
                  (x["ouvert"]["id"], qid, d.reponse, d.commentaire))
        journaliser(c, u["email"], "Réponse au questionnaire", tid, question=qid, **d.model_dump())
        metier.actualiser(c, tid)
    return {"ok": True}


@app.put("/api/tiers/{tid}/dispenses/{piece}")
def dispenser(tid: int, piece: Annotated[str, _parmi({p[0] for p in R.PIECES})], u: Pilote, motif: Annotated[str, Body(embed=True, max_length=5000)]):
    with ecriture() as c:
        did = _dossier_editable(c, tid)["ouvert"]["id"]
        c.execute("DELETE FROM dispenses WHERE dossier_id=? AND piece=?", (did, piece))
        if motif.strip():
            c.execute("INSERT INTO dispenses VALUES(?,?,?)", (did, piece, motif.strip()))
        journaliser(c, u["email"], "Dispense de pièce" if motif.strip() else "Retrait d'une dispense", tid, piece=piece, motif=motif)
    return {"ok": True}


@app.post("/api/tiers/{tid}/soumettre")
def soumettre(tid: int, u: Editeur, synthese: Annotated[Motif, Body(embed=True)]):
    with ecriture() as c:
        x = _dossier_editable(c, tid)
        b = metier.blocages(x)
        if b:
            raise HTTPException(409, "Dossier incomplet. " + " ; ".join(b) + ".")
        c.execute("UPDATE dossiers SET statut='en_validation', soumis_le=?, soumis_par=?, synthese=? WHERE id=?",
                  (maintenant(), u["id"], synthese, x["ouvert"]["id"]))
        journaliser(c, u["email"], "Soumission pour validation", tid, score=x["score_dossier"]["score"], synthese=synthese)
    return {"ok": True}


@app.post("/api/tiers/{tid}/decision")
def decider(tid: int, d: DecisionIn, u: Decideur):
    with ecriture() as c:
        x = _ctx(c, tid)
        o = x["ouvert"]
        if not o or o["statut"] != "en_validation":
            raise HTTPException(409, "Aucun dossier n'est en attente de validation.")
        if u["id"] in (o["soumis_par"], o["cree_par"]):
            raise HTTPException(403, "La décision doit être prise par une autre personne que l'auteur du dossier.")
        if d.decision == "complement":
            c.execute("UPDATE dossiers SET statut='en_cours', commentaire=? WHERE id=?", (d.commentaire, o["id"]))
            journaliser(c, u["email"], "Demande de complément", tid, commentaire=d.commentaire)
            return {"ok": True}
        s = x["score_dossier"]
        if d.decision != "refuse":
            if metier.sanctionne(x):
                raise HTTPException(409, "Une sanction est confirmée : ce tiers ne peut pas être approuvé.")
            b = metier.blocages(x)
            if b:
                raise HTTPException(409, "La situation a changé depuis la soumission. " + " ; ".join(b) + ".")
            if s["bande"] == "critique" and u["role"] != "direction":
                raise HTTPException(403, "Un risque critique relève d'une décision exceptionnelle de la Direction.")
        if d.decision == "approuve_conditions" and not d.conditions:
            raise HTTPException(422, "Indiquez au moins une condition.")
        surveillance = d.surveillance and d.decision != "refuse"
        mois = R.VALIDITE_SURVEILLANCE if surveillance else R.VALIDITE_MOIS[s["bande"]]
        revue = None if d.decision == "refuse" else metier.ajouter_mois(date.today(), mois).isoformat()
        instantane = {k: x[k] for k in ("tiers", "personnes", "documents", "mentions", "operations", "hits", "modele")} | {
            "score": s, "reponses": o["reponses"], "dispenses": o["dispenses"],
            "listes": metier.lignes(c, "SELECT nom, categorie, demo, nb, importe_le FROM listes")}
        c.execute("UPDATE dossiers SET statut=?, decide_le=?, decide_par=?, commentaire=?, instantane=? WHERE id=?",
                  (d.decision, maintenant(), u["id"], d.commentaire, json.dumps(instantane, ensure_ascii=False), o["id"]))
        c.execute("UPDATE tiers SET statut=?, statut_le=?, surveillance=?, prochaine_revue=? WHERE id=?",
                  ("refuse" if d.decision == "refuse" else "actif", maintenant(), surveillance, revue, tid))
        if d.decision == "approuve_conditions":
            for a in d.conditions:
                c.execute("INSERT INTO actions(tiers_id,dossier_id,titre,responsable,echeance,cree_le) VALUES(?,?,?,?,?,?)",
                          (tid, o["id"], a.titre, a.responsable, a.echeance, maintenant()))
        journaliser(c, u["email"], "Décision : " + R.STATUTS_DOSSIER[d.decision], tid, score=s["score"], bande=s["bande"],
                    surveillance=surveillance, commentaire=d.commentaire)
        metier.actualiser(c, tid)
    return {"ok": True}


# ---------------------------------------------------------------- documents

def _coffre() -> Fernet | None:
    cle = os.environ.get("DD_CLE_DOCUMENTS")
    return Fernet(cle) if cle else None


def _peut_lire(u, doc, tiers) -> bool:
    return doc["sensibilite"] == "standard" or u["role"] in ("admin", "valideur", "direction") or u["id"] in (doc["cree_par"], tiers["responsable_id"])


@app.post("/api/tiers/{tid}/documents")
def deposer(tid: int, u: Editeur, contenu: Annotated[bytes, Body(media_type="application/octet-stream")], nom: Annotated[str, Query(min_length=1, max_length=200)],
            piece: Annotated[str, _parmi({**{p[0]: 1 for p in R.PIECES}, **R.PIECES_LIBRES})],
            sensibilite: Annotated[str, _parmi(R.SENSIBILITES)] = "standard", expire_le: Jour | None = None):
    if not contenu:
        raise HTTPException(422, "Le fichier est vide.")
    coffre, fichier = _coffre(), secrets.token_hex(16)
    chemin = base.dossier_donnees() / "documents" / fichier
    empreinte = hashlib.sha256(contenu).hexdigest()
    try:
        with ecriture() as c:
            _modifiable(_ctx(c, tid))
            chemin.write_bytes(coffre.encrypt(contenu) if coffre else contenu)
            c.execute("INSERT INTO documents(tiers_id,piece,nom,fichier,sensibilite,chiffre,taille,sha256,expire_le,cree_le,cree_par) "
                      "VALUES(?,?,?,?,?,?,?,?,?,?,?)", (tid, piece, re.sub(r"[\x00-\x1f/\\]", "_", nom), fichier, sensibilite, bool(coffre),
                                                      len(contenu), empreinte, expire_le, maintenant(), u["id"]))
            journaliser(c, u["email"], "Dépôt d'une pièce", tid, piece=piece, nom=nom, sha256=empreinte)
            metier.actualiser(c, tid)
    except BaseException:
        chemin.unlink(missing_ok=True)
        raise
    return {"ok": True}


def _document(c, tid, did) -> dict:
    r = c.execute("SELECT * FROM documents WHERE id=? AND tiers_id=?", (did, tid)).fetchone()
    if not r:
        raise HTTPException(404, "Pièce introuvable.")
    return dict(r)


@app.get("/api/tiers/{tid}/documents/{did}")
def telecharger(tid: int, did: int, u: Tous):
    with ecriture() as c:
        d, x = _document(c, tid, did), _ctx(c, tid)
        if not _peut_lire(u, d, x["tiers"]):
            raise HTTPException(403, "Cette pièce confidentielle ne vous est pas accessible.")
        try:
            brut = (base.dossier_donnees() / "documents" / d["fichier"]).read_bytes()
            if d["chiffre"]:
                coffre = _coffre()
                if not coffre:
                    raise HTTPException(500, "La clé de chiffrement des documents n'est pas configurée.")
                brut = coffre.decrypt(brut)
        except (FileNotFoundError, InvalidToken):
            raise HTTPException(500, "Pièce illisible : fichier absent ou clé de chiffrement différente.") from None
        integre = hashlib.sha256(brut).hexdigest() == d["sha256"]
        journaliser(c, u["email"], "Téléchargement d'une pièce", tid, nom=d["nom"], integre=integre)
    if not integre:
        raise HTTPException(500, "L'empreinte de la pièce ne correspond plus : le fichier a été altéré.")
    return Response(brut, media_type="application/octet-stream", headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(d['nom'])}"})


@app.delete("/api/tiers/{tid}/documents/{did}")
def retirer_document(tid: int, did: int, u: Pilote):
    with ecriture() as c:
        _modifiable(_ctx(c, tid))
        d = _document(c, tid, did)
        c.execute("DELETE FROM documents WHERE id=?", (did,))
        journaliser(c, u["email"], "Suppression d'une pièce", tid, nom=d["nom"], sha256=d["sha256"])
        metier.actualiser(c, tid)
    (base.dossier_donnees() / "documents" / d["fichier"]).unlink(missing_ok=True)
    return {"ok": True}


# ---------------------------------------------------------------- filtrage, notoriété, flux, actions, alertes

@app.post("/api/tiers/{tid}/filtrer")
def filtrer(tid: int, u: Editeur):
    with ecriture() as c:
        _ctx(c, tid)
        r = filtrage.filtrer_tiers(c, tid, maintenant())
        if not r["execute"]:
            raise HTTPException(409, "Aucune liste n'est chargée. Importez-en une dans Référentiel.")
        journaliser(c, u["email"], "Filtrage", tid, nouvelles=r["nouvelles"])
        metier.actualiser(c, tid)
    return r


@app.get("/api/hits")
def file_filtrage(_: Tous):
    with lecture() as c:
        return metier.lignes(c, "SELECT h.*, t.nom AS tiers FROM hits h JOIN tiers t ON t.id=h.tiers_id WHERE h.statut='a_traiter' ORDER BY h.score DESC LIMIT 500")


@app.put("/api/hits/{hid}")
def qualifier(hid: int, u: Editeur, statut: Annotated[Literal["confirme", "faux_positif"], Body()], justification: Annotated[Motif, Body()]):
    with ecriture() as c:
        h = c.execute("SELECT * FROM hits WHERE id=?", (hid,)).fetchone()
        if not h:
            raise HTTPException(404, "Correspondance introuvable.")
        if h["statut"] == "confirme" and statut == "faux_positif" and u["role"] not in ("valideur", "direction"):
            raise HTTPException(403, "Seul un valideur peut lever une correspondance confirmée.")
        c.execute("UPDATE hits SET statut=?, justification=?, traite_par=?, traite_le=? WHERE id=?", (statut, justification, u["nom"], maintenant(), hid))
        journaliser(c, u["email"], "Qualification : " + R.STATUTS_HIT[statut], h["tiers_id"], sujet=h["sujet"], liste=h["liste"], entree=h["nom"], justification=justification)
        metier.actualiser(c, h["tiers_id"])
    return {"ok": True}


@app.post("/api/tiers/{tid}/mentions")
def ajouter_mention(tid: int, d: MentionIn, u: Editeur):
    with ecriture() as c:
        _ctx(c, tid)
        v = d.model_dump() | {"cree_le": maintenant(), "cree_par": u["id"]}
        c.execute(f"INSERT INTO mentions(tiers_id,{','.join(v)}) VALUES(?{',?' * len(v)})", (tid, *v.values()))
        journaliser(c, u["email"], "Ajout d'une mention de notoriété", tid, **d.model_dump())
        metier.actualiser(c, tid)
    return {"ok": True}


@app.put("/api/tiers/{tid}/mentions/{mid}")
def modifier_mention(tid: int, mid: int, d: MentionIn, u: Editeur):
    with ecriture() as c:
        v = d.model_dump()
        if d.statut == "ecartee" and len(d.analyse) < 3:
            raise HTTPException(422, "Expliquez pourquoi la mention est écartée.")
        if not c.execute(f"UPDATE mentions SET {','.join(k + '=?' for k in v)} WHERE id=? AND tiers_id=?", (*v.values(), mid, tid)).rowcount:
            raise HTTPException(404, "Mention introuvable.")
        journaliser(c, u["email"], "Modification d'une mention de notoriété", tid, **v)
        metier.actualiser(c, tid)
    return {"ok": True}


@app.get("/api/mentions")
def toutes_mentions(_: Tous):
    with lecture() as c:
        return metier.lignes(c, "SELECT m.*, t.nom AS tiers FROM mentions m JOIN tiers t ON t.id=m.tiers_id ORDER BY m.date_fait DESC LIMIT 500")


@app.post("/api/osint")
def recherche_osint(u: Editeur, q: Annotated[str, Body(min_length=2, max_length=200)], tiers_id: Annotated[int | None, Body()] = None):
    with ecriture() as c:
        if tiers_id:
            _ctx(c, tiers_id)
        journaliser(c, u["email"], "Recherche OSINT", tiers_id, requete=q)
    return osint.rechercher(q.strip())


def _inserer_operation(c, tid, d: OperationIn):
    v = d.model_dump() | {"cree_le": maintenant()}
    c.execute(f"INSERT INTO operations(tiers_id,{','.join(v)}) VALUES(?{',?' * len(v)})", (tid, *v.values()))


@app.post("/api/tiers/{tid}/operations")
def ajouter_operation(tid: int, d: OperationIn, u: Editeur):
    with ecriture() as c:
        _ctx(c, tid)
        _inserer_operation(c, tid, d)
        journaliser(c, u["email"], "Ajout d'une opération", tid, **d.model_dump())
        metier.actualiser(c, tid)
    return {"ok": True}


@app.post("/api/tiers/{tid}/operations/import")
def importer_operations(tid: int, u: Editeur, contenu: Annotated[bytes, Body(media_type="application/octet-stream")]):
    try:
        lignes = flux.lire_csv(contenu)
    except (ValueError, csv.Error) as e:
        raise HTTPException(422, str(e)) from None
    if not 0 < len(lignes) <= 5000:
        raise HTTPException(422, "Le fichier doit contenir entre 1 et 5 000 opérations.")
    ops = []
    for i, l in enumerate(lignes, 2):
        try:
            ops.append(OperationIn(**l))
        except ValidationError as e:
            raise HTTPException(422, f"Ligne {i}, colonne « {e.errors()[0]['loc'][0]} » : valeur invalide. Rien n'a été importé.") from None
    with ecriture() as c:
        _ctx(c, tid)
        for o in ops:
            _inserer_operation(c, tid, o)
        journaliser(c, u["email"], "Import d'opérations", tid, nombre=len(ops))
        metier.actualiser(c, tid)
    return {"nombre": len(ops)}


@app.put("/api/operations/{oid}")
def avis_operation(oid: int, u: Pilote, statut: Annotated[Literal["justifiee", "suspecte"], Body()], avis: Annotated[Motif, Body()]):
    with ecriture() as c:
        o = c.execute("SELECT * FROM operations WHERE id=?", (oid,)).fetchone()
        if not o:
            raise HTTPException(404, "Opération introuvable.")
        c.execute("UPDATE operations SET statut=?, avis=? WHERE id=?", (statut, avis, oid))
        journaliser(c, u["email"], "Avis sur une opération : " + R.STATUTS_OPERATION[statut], o["tiers_id"], montant=o["montant"], devise=o["devise"], date=o["date"], avis=avis)
        metier.actualiser(c, o["tiers_id"])
    return {"ok": True}


@app.get("/api/operations")
def toutes_operations(_: Tous):
    with lecture() as c:
        ops = metier.lignes(c, "SELECT o.*, t.nom AS tiers FROM operations o JOIN tiers t ON t.id=o.tiers_id ORDER BY o.statut='a_examiner' DESC, o.points DESC, o.date DESC LIMIT 1000")
    return [o | {"signaux": json.loads(o["signaux"])} for o in ops]


@app.post("/api/tiers/{tid}/actions")
def ajouter_action(tid: int, d: ActionIn, u: Editeur):
    with ecriture() as c:
        _ctx(c, tid)
        c.execute("INSERT INTO actions(tiers_id,titre,responsable,echeance,cree_le) VALUES(?,?,?,?,?)", (tid, d.titre, d.responsable, d.echeance, maintenant()))
        journaliser(c, u["email"], "Ajout d'une action", tid, **d.model_dump())
        metier.actualiser(c, tid)
    return {"ok": True}


@app.put("/api/actions/{aid}")
def clore_action(aid: int, u: Editeur, cloture: Annotated[Motif, Body(embed=True)]):
    with ecriture() as c:
        a = c.execute("SELECT * FROM actions WHERE id=? AND statut='ouverte'", (aid,)).fetchone()
        if not a:
            raise HTTPException(404, "Action introuvable ou déjà close.")
        c.execute("UPDATE actions SET statut='close', cloture=? WHERE id=?", (cloture, aid))
        journaliser(c, u["email"], "Clôture d'une action", a["tiers_id"], titre=a["titre"], cloture=cloture)
        metier.actualiser(c, a["tiers_id"])
    return {"ok": True}


@app.get("/api/actions")
def toutes_actions(_: Tous):
    with lecture() as c:
        return metier.lignes(c, "SELECT a.*, t.nom AS tiers FROM actions a JOIN tiers t ON t.id=a.tiers_id ORDER BY a.statut DESC, a.echeance LIMIT 1000")


_ALERTES = "SELECT a.*, t.nom AS tiers FROM alertes a JOIN tiers t ON t.id=a.tiers_id ORDER BY a.statut='cloture', a.niveau DESC, a.id DESC"


@app.get("/api/alertes")
def alertes(_: Tous):
    with ecriture() as c:
        metier.actualiser_tout(c)
        return metier.lignes(c, _ALERTES + " LIMIT 2000")


@app.put("/api/alertes/{aid}")
def traiter_alerte(aid: int, u: Editeur, statut: Annotated[Literal["en_revue", "cloture"], Body()], commentaire: Annotated[Motif, Body()]):
    with ecriture() as c:
        a = c.execute("SELECT * FROM alertes WHERE id=?", (aid,)).fetchone()
        if not a:
            raise HTTPException(404, "Alerte introuvable.")
        if statut == "cloture" and a["niveau"] >= 3 and u["role"] not in ("valideur", "direction"):
            raise HTTPException(403, "Une alerte élevée ou critique est clôturée par un valideur ou la Direction.")
        c.execute("UPDATE alertes SET statut=?, commentaire=?, auto=0, traite_par=?, traite_le=? WHERE id=?",
                  (statut, commentaire, u["nom"], maintenant() if statut == "cloture" else None, aid))
        journaliser(c, u["email"], "Alerte : " + R.STATUTS_ALERTE[statut], a["tiers_id"], titre=a["titre"], commentaire=commentaire)
    return {"ok": True}


# ---------------------------------------------------------------- pilotage

@app.get("/api/tableau")
def tableau(_: Tous):
    with ecriture() as c:
        return metier.tableau(c, metier.actualiser_tout(c)) | {"liens": _liens(c)}


@app.get("/api/recherche")
def recherche(_: Tous, q: Annotated[str, Query(min_length=2, max_length=100)]):
    m = "%" + re.sub(r"([\\%_])", r"\\\1", q) + "%"
    with lecture() as c:
        return {
            "tiers": metier.lignes(c, "SELECT DISTINCT t.id AS tiers_id, t.nom AS titre, t.immatriculation AS detail FROM tiers t LEFT JOIN personnes p ON p.tiers_id=t.id "
                                   "WHERE t.nom LIKE ? ESCAPE '\\' OR t.alias LIKE ? ESCAPE '\\' OR t.immatriculation LIKE ? ESCAPE '\\' OR p.nom LIKE ? ESCAPE '\\' LIMIT 50", m, m, m, m),
            "alertes": metier.lignes(c, "SELECT a.tiers_id, a.titre, t.nom AS detail FROM alertes a JOIN tiers t ON t.id=a.tiers_id WHERE a.titre LIKE ? ESCAPE '\\' LIMIT 50", m),
            "mentions": metier.lignes(c, "SELECT m.tiers_id, m.titre, t.nom AS detail FROM mentions m JOIN tiers t ON t.id=m.tiers_id WHERE m.titre LIKE ? ESCAPE '\\' OR m.analyse LIKE ? ESCAPE '\\' LIMIT 50", m, m),
        }


@app.get("/api/listes")
def listes(_: Tous):
    with lecture() as c:
        r = c.execute("SELECT valeur FROM reglages WHERE cle='seuil'").fetchone()
        return {"listes": metier.lignes(c, "SELECT * FROM listes ORDER BY nom"), "seuil": int(r[0]) if r else filtrage.SEUIL_DEFAUT,
                "pays": metier.lignes(c, "SELECT * FROM notes_pays ORDER BY note DESC, code"), "modele": metier.modele(c)}


def _refiltrer(c) -> int:
    n = sum(filtrage.filtrer_tiers(c, r[0], maintenant())["nouvelles"] for r in c.execute("SELECT id FROM tiers WHERE statut NOT IN ('sorti')").fetchall())
    metier.actualiser_tout(c)
    return n


@app.post("/api/listes")
def importer_liste(u: Pilote, contenu: Annotated[bytes, Body(media_type="application/octet-stream")], nom: Annotated[str, Query(min_length=2, max_length=100)],
                   categorie: Annotated[str, _parmi(R.CATEGORIES_LISTE)]):
    try:
        entrees = filtrage.lire_liste(contenu)
    except filtrage.ErreurListe as e:
        raise HTTPException(422, str(e)) from None
    with ecriture() as c:
        filtrage.enregistrer_liste(c, nom.strip(), categorie, False, entrees, maintenant())
        n = _refiltrer(c)
        journaliser(c, u["email"], "Import d'une liste", nom=nom, entrees=len(entrees), nouvelles_correspondances=n)
    return {"entrees": len(entrees), "nouvelles": n}


@app.delete("/api/listes/{lid}")
def supprimer_liste(lid: int, u: Pilote):
    with ecriture() as c:
        r = c.execute("SELECT nom FROM listes WHERE id=?", (lid,)).fetchone()
        if not r:
            raise HTTPException(404, "Liste introuvable.")
        c.execute("DELETE FROM listes WHERE id=?", (lid,))
        _refiltrer(c)
        journaliser(c, u["email"], "Suppression d'une liste", nom=r["nom"])
    return {"ok": True}


@app.put("/api/reglages/seuil")
def regler_seuil(u: Admin, seuil: Annotated[int, Body(embed=True, ge=70, le=100)]):
    with ecriture() as c:
        c.execute("INSERT INTO reglages VALUES('seuil',?) ON CONFLICT(cle) DO UPDATE SET valeur=excluded.valeur", (str(seuil),))
        n = _refiltrer(c)
        journaliser(c, u["email"], "Réglage du seuil de filtrage", seuil=seuil)
    return {"nouvelles": n}


@app.put("/api/reglages/modele")
def regler_modele(d: ModeleRisque, u: Pilote):
    with ecriture() as c:
        c.execute("INSERT INTO reglages VALUES('modele',?) ON CONFLICT(cle) DO UPDATE SET valeur=excluded.valeur", (d.model_dump_json(),))
        journaliser(c, u["email"], "Modification du modèle de scoring", **d.model_dump())
        metier.actualiser_tout(c)
    return {"ok": True}


@app.put("/api/pays/{code}")
def noter_pays(code: Pays, u: Pilote, note: Annotated[int, Body(ge=0, le=100)], source: Annotated[Motif, Body()]):
    with ecriture() as c:
        c.execute("INSERT INTO notes_pays VALUES(?,?,?,?) ON CONFLICT(code) DO UPDATE SET note=excluded.note, source=excluded.source, maj_le=excluded.maj_le",
                  (code, note, source, maintenant()))
        journaliser(c, u["email"], "Note de risque pays", pays=code, note=note, source=source)
        metier.actualiser_tout(c)
    return {"ok": True}


@app.get("/api/journal")
def journal(_: Pilote, qui: str = "", du: str = "", au: str = "", q: str = ""):
    with lecture() as c:
        l = metier.lignes(c, "SELECT a.id, a.quand, a.qui, a.action, a.tiers_id, a.detail, t.nom AS tiers FROM audit a LEFT JOIN tiers t ON t.id=a.tiers_id "
                          "WHERE (?='' OR a.qui=?) AND (?='' OR a.quand>=?) AND (?='' OR substr(a.quand,1,10)<=?) AND (?='' OR instr(lower(a.action),lower(?))>0) "
                          "ORDER BY a.id DESC LIMIT 1000", qui, qui, du, du, au, au, q, q)
        return {"lignes": l, "auteurs": [r[0] for r in c.execute("SELECT DISTINCT qui FROM audit ORDER BY qui")],
                "controle": base.verifier_journal(c), "chiffrement": _coffre() is not None}


def _csv(nom: str, entete: list[str], lignes) -> Response:
    f = io.StringIO()
    w = csv.writer(f, delimiter=";")
    w.writerow(entete)
    for l in lignes:  # neutralise les formules qu'un tableur exécuterait
        w.writerow(["'" + v if isinstance(v, str) and v[:1] in "=+-@\t\r" and v else v for v in l])
    return Response("\ufeff" + f.getvalue(), media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="veritas-{nom}-{date.today()}.csv"'})


@app.get("/api/exports/{quoi}")
def exporter(quoi: Literal["tiers", "alertes", "actions", "journal", "zones"], u: Tous, zones: str = ""):
    if quoi == "journal" and u["role"] not in ("admin", "valideur", "direction"):
        raise HTTPException(403, "Votre rôle ne permet pas cette action.")
    with ecriture() as c:
        journaliser(c, u["email"], "Export", contenu=quoi)
        if quoi == "alertes":
            return _csv(quoi, ["Niveau", "Catégorie", "Tiers", "Alerte", "Statut", "Créée le", "Traitée par", "Traitée le", "Commentaire"],
                        [(a["niveau"], a["categorie"], a["tiers"], a["titre"], R.STATUTS_ALERTE[a["statut"]], a["cree_le"], a["traite_par"], a["traite_le"], a["commentaire"])
                         for a in metier.lignes(c, _ALERTES)])
        if quoi == "actions":
            return _csv(quoi, ["Tiers", "Action", "Responsable", "Échéance", "Statut", "Clôture"],
                        c.execute("SELECT t.nom, a.titre, a.responsable, a.echeance, a.statut, a.cloture FROM actions a JOIN tiers t ON t.id=a.tiers_id ORDER BY a.echeance").fetchall())
        if quoi == "journal":
            return _csv(quoi, ["N°", "Date (UTC)", "Auteur", "Action", "Tiers n°", "Détail", "Empreinte"],
                        c.execute("SELECT id, quand, qui, action, tiers_id, detail, empreinte FROM audit ORDER BY id").fetchall())
        ctxs = metier.actualiser_tout(c)
        nb = metier.nb_alertes(c)
        res = [metier.resume(x, nb.get(x["tiers"]["id"], 0)) for x in ctxs]
    if quoi == "tiers":
        return _csv(quoi, ["Nom", "Type", "Immatriculation", "Pays", "Secteur", "Relation", "Statut", "Score", "Risque", "Surveillance renforcée", "Alertes ouvertes", "Prochaine revue", "Responsable"],
                    [(t["nom"], R.TYPES_TIERS[t["type"]], t["immatriculation"], t["pays"], R.SECTEURS[t["secteur"]][0], R.RELATIONS[t["relation"]][0], R.STATUTS_TIERS[t["statut"]], t["score"],
                      R.BANDES[t["bande"]], "oui" if t["surveillance"] else "non", t["alertes"], t["prochaine_revue"], t["responsable"]) for t in res])
    lignes = []
    for z in [z for z in zones.split(",") if z in R.ZONES] or list(R.ZONES):
        for p in R.ZONES[z]:
            g = [t for t in res if t["pays"] == p and t["statut"] not in ("refuse", "sorti")]
            if g:
                lignes.append((z, p, len(g), round(sum(t["score"] for t in g) / len(g)), sum(t["alertes"] for t in g)))
    return _csv(quoi, ["Zone", "Pays", "Tiers suivis", "Score moyen", "Alertes ouvertes"], lignes)


app.mount("/static", StaticFiles(directory=STATIC), name="static")


@app.get("/")
def accueil():
    return FileResponse(STATIC / "index.html")
