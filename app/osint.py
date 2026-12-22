"""Recherche en sources ouvertes, par API publiques et gratuites, sans clé.

Le nom recherché est transmis à ces services : l'interface en avertit l'analyste.
"""
import json
import re
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor

TAILLE_MAX = 3_000_000


def _json(url: str):
    req = urllib.request.Request(url, headers={"User-Agent": "Veritas-DD/1.0", "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=12) as r:
        return json.loads(r.read(TAILLE_MAX))


def _q(params: dict) -> str:
    return urllib.parse.urlencode(params)


def _presse(q):
    d = _json("https://api.gdeltproject.org/api/v2/doc/doc?" + _q({
        "query": f'"{q}"', "mode": "artlist", "format": "json", "maxrecords": 25, "sort": "datedesc", "timespan": "12months"}))
    res = []
    for a in d.get("articles", []):
        j = a.get("seendate", "")
        res.append({"titre": a.get("title", ""), "extrait": f"{a.get('domain', '')} · {a.get('language', '')}", "url": a.get("url", ""),
                    "date": f"{j[:4]}-{j[4:6]}-{j[6:8]}" if re.match(r"\d{8}", j) else ""})
    return res


def _wikipedia(q):
    d = _json("https://fr.wikipedia.org/w/api.php?" + _q({
        "action": "query", "list": "search", "srsearch": q, "srlimit": 5, "format": "json"}))
    return [{"titre": r["title"], "extrait": re.sub(r"<[^>]+>|&\w+;", "", r.get("snippet", "")), "date": "",
             "url": "https://fr.wikipedia.org/wiki/" + urllib.parse.quote(r["title"].replace(" ", "_"))}
            for r in d.get("query", {}).get("search", [])]


def _gleif(q):
    d = _json("https://api.gleif.org/api/v1/lei-records?" + _q({"filter[entity.legalName]": q, "page[size]": 5}))
    res = []
    for r in d.get("data", []):
        e = r["attributes"]["entity"]
        res.append({"titre": e["legalName"]["name"], "date": "", "url": "https://search.gleif.org/#/record/" + r["id"],
                    "extrait": f"LEI {r['id']} · {e.get('jurisdiction') or '?'} · statut {e.get('status') or '?'}"})
    return res


def _annuaire_fr(q):
    d = _json("https://recherche-entreprises.api.gouv.fr/search?" + _q({"q": q, "per_page": 5}))
    return [{"titre": r.get("nom_complet") or "", "date": "",
             "extrait": f"SIREN {r['siren']} · " + ("en activité" if r.get("etat_administratif") == "A" else "cessée"),
             "url": "https://annuaire-entreprises.data.gouv.fr/entreprise/" + r["siren"]} for r in d.get("results", [])]


def _archives(q):
    if not re.fullmatch(r"[\w-]+(\.[\w-]+)+", q):
        return []
    lignes = _json("https://web.archive.org/cdx/search/cdx?" + _q({
        "url": q, "limit": 5, "output": "json", "fl": "timestamp,original,statuscode", "collapse": "timestamp:4"}))
    return [{"titre": f"Archive du site, {t[:4]}", "extrait": o, "date": f"{t[:4]}-{t[4:6]}-{t[6:8]}",
             "url": f"https://web.archive.org/web/{t}/{o}"} for t, o, _ in lignes[1:]]


SOURCES = {
    "presse": ("Presse internationale (GDELT, 12 mois)", _presse),
    "wikipedia": ("Wikipédia", _wikipedia),
    "gleif": ("Registre mondial LEI (GLEIF)", _gleif),
    "france": ("Annuaire des entreprises (France)", _annuaire_fr),
    "archives": ("Archives web (nom de domaine)", _archives),
}


def rechercher(q: str) -> list[dict]:
    def une(cle):
        libelle, f = SOURCES[cle]
        try:
            return {"source": libelle, "ok": True, "resultats": [r for r in f(q) if r["url"].startswith(("https://", "http://"))]}
        except Exception as e:  # une source en panne ne doit pas masquer les autres
            return {"source": libelle, "ok": False, "erreur": type(e).__name__, "resultats": []}
    with ThreadPoolExecutor(len(SOURCES)) as pool:
        return list(pool.map(une, SOURCES))
