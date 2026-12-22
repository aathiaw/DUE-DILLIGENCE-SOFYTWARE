"""Schéma, transactions, mots de passe et journal d'audit chaîné."""
import base64
import hashlib
import hmac
import json
import os
import secrets
import sqlite3
import time
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

from . import referentiel as R
from . import sgbd

SCHEMA = """
CREATE TABLE IF NOT EXISTS utilisateurs(
  id INTEGER PRIMARY KEY, email TEXT NOT NULL UNIQUE COLLATE NOCASE, nom TEXT NOT NULL, role TEXT NOT NULL,
  mdp TEXT NOT NULL, totp TEXT, totp_actif INTEGER NOT NULL DEFAULT 0, totp_pas INTEGER NOT NULL DEFAULT 0, actif INTEGER NOT NULL DEFAULT 1, cree_le TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS sessions(
  jeton TEXT PRIMARY KEY, utilisateur_id INTEGER NOT NULL REFERENCES utilisateurs ON DELETE CASCADE,
  cree_le TEXT NOT NULL, expire_le TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS tiers(
  id INTEGER PRIMARY KEY, nom TEXT NOT NULL, alias TEXT NOT NULL, type TEXT NOT NULL, forme TEXT NOT NULL,
  immatriculation TEXT NOT NULL,
  pays TEXT NOT NULL, pays_operation TEXT NOT NULL, secteur TEXT NOT NULL, relation TEXT NOT NULL,
  exposition_publique TEXT NOT NULL, enjeu TEXT NOT NULL, structure TEXT NOT NULL, description TEXT NOT NULL,
  statut TEXT NOT NULL DEFAULT 'evaluation', statut_le TEXT NOT NULL,
  surveillance INTEGER NOT NULL DEFAULT 0, responsable_id INTEGER REFERENCES utilisateurs,
  cree_le TEXT NOT NULL, filtre_le TEXT, prochaine_revue TEXT);
CREATE TABLE IF NOT EXISTS personnes(
  id INTEGER PRIMARY KEY, tiers_id INTEGER NOT NULL REFERENCES tiers ON DELETE CASCADE, nom TEXT NOT NULL,
  role TEXT NOT NULL, pays TEXT NOT NULL, naissance TEXT, part REAL, ppe INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS dossiers(
  id INTEGER PRIMARY KEY, tiers_id INTEGER NOT NULL REFERENCES tiers ON DELETE CASCADE, statut TEXT NOT NULL,
  cree_le TEXT NOT NULL, cree_par INTEGER NOT NULL REFERENCES utilisateurs, soumis_le TEXT,
  soumis_par INTEGER REFERENCES utilisateurs, synthese TEXT NOT NULL DEFAULT '', decide_le TEXT,
  decide_par INTEGER REFERENCES utilisateurs, commentaire TEXT NOT NULL DEFAULT '', instantane TEXT);
CREATE UNIQUE INDEX IF NOT EXISTS un_dossier_ouvert ON dossiers(tiers_id) WHERE statut IN ('en_cours','en_validation');
CREATE TABLE IF NOT EXISTS reponses(
  dossier_id INTEGER NOT NULL REFERENCES dossiers ON DELETE CASCADE, question TEXT NOT NULL, reponse TEXT NOT NULL,
  commentaire TEXT NOT NULL, PRIMARY KEY(dossier_id, question));
CREATE TABLE IF NOT EXISTS dispenses(
  dossier_id INTEGER NOT NULL REFERENCES dossiers ON DELETE CASCADE, piece TEXT NOT NULL, motif TEXT NOT NULL,
  PRIMARY KEY(dossier_id, piece));
CREATE TABLE IF NOT EXISTS documents(
  id INTEGER PRIMARY KEY, tiers_id INTEGER NOT NULL REFERENCES tiers ON DELETE CASCADE, piece TEXT NOT NULL,
  nom TEXT NOT NULL, fichier TEXT NOT NULL, sensibilite TEXT NOT NULL, chiffre INTEGER NOT NULL,
  taille INTEGER NOT NULL, sha256 TEXT NOT NULL, expire_le TEXT,
  cree_le TEXT NOT NULL, cree_par INTEGER NOT NULL REFERENCES utilisateurs);
CREATE TABLE IF NOT EXISTS mentions(
  id INTEGER PRIMARY KEY, tiers_id INTEGER NOT NULL REFERENCES tiers ON DELETE CASCADE, titre TEXT NOT NULL,
  source TEXT NOT NULL, url TEXT NOT NULL, date_fait TEXT NOT NULL, theme TEXT NOT NULL, gravite TEXT NOT NULL,
  statut TEXT NOT NULL, analyse TEXT NOT NULL, cree_le TEXT NOT NULL, cree_par INTEGER NOT NULL REFERENCES utilisateurs);
CREATE TABLE IF NOT EXISTS actions(
  id INTEGER PRIMARY KEY, tiers_id INTEGER NOT NULL REFERENCES tiers ON DELETE CASCADE,
  dossier_id INTEGER REFERENCES dossiers ON DELETE CASCADE, titre TEXT NOT NULL, responsable TEXT NOT NULL,
  echeance TEXT NOT NULL, statut TEXT NOT NULL DEFAULT 'ouverte', cloture TEXT NOT NULL DEFAULT '', cree_le TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS operations(
  id INTEGER PRIMARY KEY, tiers_id INTEGER NOT NULL REFERENCES tiers ON DELETE CASCADE, date TEXT NOT NULL,
  sens TEXT NOT NULL, montant REAL NOT NULL, devise TEXT NOT NULL, contrepartie TEXT NOT NULL, pays TEXT NOT NULL,
  mode TEXT NOT NULL, motif TEXT NOT NULL, justificatif INTEGER NOT NULL, signaux TEXT NOT NULL DEFAULT '[]',
  points INTEGER NOT NULL DEFAULT 0, statut TEXT NOT NULL DEFAULT 'normale', avis TEXT NOT NULL DEFAULT '', cree_le TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS alertes(
  id INTEGER PRIMARY KEY, tiers_id INTEGER NOT NULL REFERENCES tiers ON DELETE CASCADE, cle TEXT NOT NULL,
  niveau INTEGER NOT NULL, categorie TEXT NOT NULL, titre TEXT NOT NULL, statut TEXT NOT NULL DEFAULT 'nouveau',
  commentaire TEXT NOT NULL DEFAULT '', auto INTEGER NOT NULL DEFAULT 0, cree_le TEXT NOT NULL, traite_par TEXT, traite_le TEXT,
  UNIQUE(tiers_id, cle));
CREATE TABLE IF NOT EXISTS listes(
  id INTEGER PRIMARY KEY AUTOINCREMENT, nom TEXT NOT NULL UNIQUE, categorie TEXT NOT NULL, demo INTEGER NOT NULL,
  nb INTEGER NOT NULL, importe_le TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS liste_entrees(
  id INTEGER PRIMARY KEY, liste_id INTEGER NOT NULL REFERENCES listes ON DELETE CASCADE, ref TEXT NOT NULL,
  nom TEXT NOT NULL, alias TEXT NOT NULL, pays TEXT NOT NULL, naissance TEXT NOT NULL, motif TEXT NOT NULL, type TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS liste_noms(entree_id INTEGER NOT NULL REFERENCES liste_entrees ON DELETE CASCADE, norme TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS hits(
  id INTEGER PRIMARY KEY, tiers_id INTEGER NOT NULL REFERENCES tiers ON DELETE CASCADE, sujet TEXT NOT NULL,
  liste TEXT NOT NULL, ref TEXT NOT NULL, score REAL NOT NULL, categorie TEXT NOT NULL, nom TEXT NOT NULL, alias TEXT NOT NULL,
  pays TEXT NOT NULL, naissance TEXT NOT NULL, motif TEXT NOT NULL, type TEXT NOT NULL,
  statut TEXT NOT NULL DEFAULT 'a_traiter', justification TEXT NOT NULL DEFAULT '', traite_par TEXT, traite_le TEXT,
  cree_le TEXT NOT NULL, UNIQUE(tiers_id, sujet, liste, ref));
CREATE TABLE IF NOT EXISTS notes_pays(code TEXT PRIMARY KEY, note INTEGER NOT NULL, source TEXT NOT NULL, maj_le TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS reglages(cle TEXT PRIMARY KEY, valeur TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS audit(
  id INTEGER PRIMARY KEY AUTOINCREMENT, quand TEXT NOT NULL, qui TEXT NOT NULL, action TEXT NOT NULL, tiers_id INTEGER,
  detail TEXT NOT NULL, precedent TEXT NOT NULL, empreinte TEXT NOT NULL);
CREATE UNIQUE INDEX IF NOT EXISTS u_email ON utilisateurs(lower(email));
CREATE INDEX IF NOT EXISTS i_personnes ON personnes(tiers_id);
CREATE INDEX IF NOT EXISTS i_dossiers ON dossiers(tiers_id);
CREATE INDEX IF NOT EXISTS i_documents ON documents(tiers_id);
CREATE INDEX IF NOT EXISTS i_mentions ON mentions(tiers_id);
CREATE INDEX IF NOT EXISTS i_actions ON actions(tiers_id);
CREATE INDEX IF NOT EXISTS i_operations ON operations(tiers_id);
CREATE INDEX IF NOT EXISTS i_audit ON audit(tiers_id);
CREATE INDEX IF NOT EXISTS i_entrees ON liste_entrees(liste_id);
CREATE INDEX IF NOT EXISTS i_noms ON liste_noms(entree_id);
"""


def maintenant() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def dossier_donnees() -> Path:
    d = Path(os.environ.get("DD_DATA_DIR", "data"))
    (d / "documents").mkdir(parents=True, exist_ok=True)
    return d


def _connexion() -> sqlite3.Connection:
    c = sqlite3.connect(dossier_donnees() / "due_diligence.db", isolation_level=None, timeout=30, check_same_thread=False)
    c.row_factory = sqlite3.Row
    c.execute("PRAGMA foreign_keys=ON")
    return c


def initialiser():
    url = sgbd.url_postgres()
    if url:
        with sgbd.groupe(url).connection() as pg:
            pg.execute("SELECT pg_advisory_xact_lock(%s)", (sgbd.VERROU,))
            pg.execute(sgbd.schema_postgres(SCHEMA))
            _valeurs_initiales(sgbd.Connexion(pg))
        return
    c = _connexion()
    c.execute("PRAGMA journal_mode=WAL")
    c.executescript(SCHEMA)
    _valeurs_initiales(c)
    c.close()


def _valeurs_initiales(c):
    if not c.execute("SELECT 1 FROM reglages WHERE cle='initialise'").fetchone():
        c.executemany("INSERT INTO notes_pays VALUES(?,?,?,?)",
                      [(k, v, "GAFI, appel à l'action (valeur initiale à vérifier)", maintenant())
                       for k, v in R.PAYS_INITIAUX.items()])
        c.execute("INSERT INTO reglages VALUES('initialise','1')")


@contextmanager
def lecture():
    url = sgbd.url_postgres()
    if url:
        with sgbd.groupe(url).connection() as pg:
            yield sgbd.Connexion(pg)
        return
    c = _connexion()
    try:
        yield c
    finally:
        c.close()


@contextmanager
def ecriture():
    """Transaction exclusive : tout est enregistré, journal compris, ou rien."""
    url = sgbd.url_postgres()
    if url:
        with sgbd.groupe(url).connection() as pg:  # valide en sortie, annule en cas d'erreur
            pg.execute("SELECT pg_advisory_xact_lock(%s)", (sgbd.VERROU,))
            yield sgbd.Connexion(pg)
        return
    c = _connexion()
    try:
        c.execute("BEGIN IMMEDIATE")
        yield c
        c.execute("COMMIT")
    except BaseException:
        if c.in_transaction:
            c.execute("ROLLBACK")
        raise
    finally:
        c.close()


def hacher_mdp(mdp: str) -> str:
    sel = secrets.token_bytes(16)
    return sel.hex() + ":" + hashlib.scrypt(mdp.encode(), salt=sel, n=2**15, r=8, p=1, maxmem=2**26).hex()


def verifier_mdp(mdp: str, stocke: str) -> bool:
    sel, attendu = stocke.split(":")
    h = hashlib.scrypt(mdp.encode(), salt=bytes.fromhex(sel), n=2**15, r=8, p=1, maxmem=2**26)
    return hmac.compare_digest(h.hex(), attendu)


def _empreinte(*parties) -> str:
    return hashlib.sha256(json.dumps(parties, ensure_ascii=False).encode()).hexdigest()


def journaliser(c, qui: str, action: str, tiers_id: int | None = None, **detail):
    der = c.execute("SELECT empreinte FROM audit ORDER BY id DESC LIMIT 1").fetchone()
    precedent = der[0] if der else ""
    qui = qui.replace("\0", "")
    quand, texte = maintenant(), json.dumps(detail, ensure_ascii=False, sort_keys=True)
    c.execute("INSERT INTO audit(quand,qui,action,tiers_id,detail,precedent,empreinte) VALUES(?,?,?,?,?,?,?)",
              (quand, qui, action, tiers_id, texte, precedent, _empreinte(precedent, quand, qui, action, tiers_id, texte)))


def verifier_journal(c) -> dict:
    precedent, n = "", 0
    for l in c.execute("SELECT * FROM audit ORDER BY id"):
        if l["precedent"] != precedent or l["empreinte"] != _empreinte(
                precedent, l["quand"], l["qui"], l["action"], l["tiers_id"], l["detail"]):
            return {"integre": False, "entree": l["id"], "verifiees": n}
        precedent, n = l["empreinte"], n + 1
    return {"integre": True, "verifiees": n}


def nouveau_totp() -> str:
    return base64.b32encode(secrets.token_bytes(20)).decode()


def totp_code(secret: str, pas: int) -> str:
    h = hmac.new(base64.b32decode(secret), pas.to_bytes(8, "big"), hashlib.sha1).digest()
    i = h[-1] & 15
    return f"{(int.from_bytes(h[i:i + 4], 'big') & 0x7FFFFFFF) % 1_000_000:06d}"


def verifier_totp(secret: str, code: str, dernier_pas: int) -> int | None:
    """Renvoie le pas de temps accepté (à mémoriser pour empêcher la réutilisation du code), sinon None."""
    pas = int(time.time() // 30)
    for p in (pas - 1, pas, pas + 1):
        if p > dernier_pas and hmac.compare_digest(totp_code(secret, p), code):
            return p
    return None
