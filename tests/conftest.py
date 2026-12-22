"""Chaque test tourne sur une base neuve : SQLite, et PostgreSQL si DD_TEST_POSTGRES donne l'adresse d'un serveur de test."""
import os
import uuid

import psycopg
import pytest

from app import sgbd

PG = os.environ.get("DD_TEST_POSTGRES")


@pytest.fixture(autouse=True, params=["sqlite", "postgres"] if PG else ["sqlite"])
def moteur(request, monkeypatch):
    if request.param == "sqlite":
        monkeypatch.delenv("DATABASE_URL", raising=False)
        yield "sqlite"
        return
    schema = "test_" + uuid.uuid4().hex[:12]
    with psycopg.connect(PG, autocommit=True) as c:
        c.execute(f"CREATE SCHEMA {schema}")
    monkeypatch.setenv("DATABASE_URL", f"{PG}{'&' if '?' in PG else '?'}options=-csearch_path%3D{schema}")
    yield "postgres"
    sgbd.fermer()
    with psycopg.connect(PG, autocommit=True) as c:
        c.execute(f"DROP SCHEMA {schema} CASCADE")
