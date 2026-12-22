"""Fait tourner l'application réelle dans le navigateur (Pyodide), pour la version d'essai uniquement.

Le navigateur n'offre ni threads, ni OpenSSL, ni accès réseau aux sources OSINT : ces points sont remplacés ici.
Aucune donnée réelle ne doit être saisie dans cette version.
"""
import hashlib
import os
import sys
import types
from urllib.parse import urlsplit

os.environ.update(DD_DATA_DIR="/donnees", RAPIDFUZZ_IMPLEMENTATION="python")
MDP = "essai-veritas-2026"


def _module(nom, **contenu):
    m = sys.modules[nom] = types.ModuleType(nom)
    m.__dict__.update(contenu)
    return m


# PostgreSQL et le chiffrement ne servent pas ici : l'essai utilise SQLite, sans clé.
_module("psycopg", OperationalError=type("OperationalError", (Exception,), {}))
_module("psycopg_pool", ConnectionPool=object, PoolTimeout=type("PoolTimeout", (Exception,), {}))
_module("cryptography")
_module("cryptography.fernet", Fernet=None, InvalidToken=type("InvalidToken", (Exception,), {}))
# Hachage simplifié, acceptable uniquement pour des comptes fictifs restant dans le navigateur.
hashlib.scrypt = lambda mdp, *, salt, **_: hashlib.sha256(salt + mdp).digest()

import anyio.to_thread  # noqa: E402


async def _sans_thread(f, *a, **_):
    return f(*a)


anyio.to_thread.run_sync = _sans_thread

from app import base, demo, main, osint  # noqa: E402

osint.rechercher = lambda q: [{"source": "Version d'essai", "ok": True, "resultats": [{
    "titre": f"Résultat fictif pour « {q} »", "url": "", "date": base.maintenant()[:10],
    "extrait": "Les sources ouvertes ne sont pas interrogées dans cette version. Ce résultat permet d'essayer le classement en mention."}]}]


def preparer():
    base.initialiser()
    with base.lecture() as c:
        vide = not c.execute("SELECT 1 FROM utilisateurs").fetchone()
    if vide:
        demo.executer(MDP)


async def appeler(methode, url, entetes, corps):
    u, envoi = urlsplit(url), []
    corps = bytes(corps)
    entetes = [(k.lower().encode(), v.encode()) for k, v in entetes] + [(b"content-length", str(len(corps)).encode()), (b"host", b"essai")]
    recu = [{"type": "http.request", "body": corps, "more_body": False}]

    async def lire():
        return recu.pop() if recu else {"type": "http.disconnect"}

    async def ecrire(m):
        envoi.append(m)

    from urllib.parse import unquote
    await main.app({"type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1", "method": methode, "scheme": "http", "path": unquote(u.path),
                    "raw_path": u.path.encode(), "query_string": u.query.encode(), "headers": entetes, "client": ("navigateur", 0),
                    "server": ("essai", 80), "root_path": ""}, lire, ecrire)
    debut = next(m for m in envoi if m["type"] == "http.response.start")
    return debut["status"], [(k.decode("latin-1"), v.decode("latin-1")) for k, v in debut["headers"]], b"".join(m.get("body", b"") for m in envoi if m["type"] == "http.response.body")
