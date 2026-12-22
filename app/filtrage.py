"""Filtrage nominatif contre les listes importées (sanctions, PPE, listes internes)."""
import csv
import io
import os
import re
import threading
import unicodedata

from rapidfuzz import fuzz, process

from . import sgbd

SEUIL_DEFAUT = 85
_TRANSLIT = str.maketrans({"ø": "o", "ł": "l", "đ": "d", "æ": "ae", "œ": "oe", "ı": "i", "ð": "d", "þ": "th"})
_FORMES = set("sa sarl sas sasu suarl eurl sci ltd limited llc llp inc plc corp corporation co company gmbh ag bv nv "
              "spa srl oao ooo pjsc jsc".split())


def normaliser(nom: str) -> str:
    s = unicodedata.normalize("NFKD", nom.casefold().translate(_TRANSLIT))
    s = "".join(ch for ch in s if not unicodedata.combining(ch))
    s = re.sub(r"\b(\w)\.(?=\w\b)", r"\1", s)  # S.A.R.L. -> sarl
    mots = re.findall(r"\w+", s)
    return " ".join([m for m in mots if m not in _FORMES] or mots)


class ErreurListe(ValueError):
    pass


_COLONNES = {
    "ref": ("id", "ref", "reference"), "nom": ("name", "nom"), "alias": ("aliases", "alias"),
    "pays": ("countries", "country", "pays"), "naissance": ("birth_date", "date_naissance", "naissance"),
    "motif": ("sanctions", "programme", "program", "motif", "sanction"), "type": ("schema", "type"),
}


def lire_liste(contenu: bytes) -> list[dict]:
    """Lit un CSV OpenSanctions (targets.simple.csv), OFAC (SDN.CSV) ou libre (colonne « nom » obligatoire)."""
    try:
        texte = contenu.decode("utf-8-sig")
    except UnicodeDecodeError:
        texte = contenu.decode("latin-1")
    texte = texte.replace("\x00", "").replace("\x1a", "")
    if not texte.strip():
        raise ErreurListe("Le fichier est vide.")
    csv.field_size_limit(10_000_000)
    try:
        for sep in (",", ";", "\t"):
            entete = [c.strip().lower() for c in next(csv.reader(io.StringIO(texte), delimiter=sep), [])]
            if "name" in entete or "nom" in entete:
                index = {k: next((entete.index(c) for c in noms if c in entete), None) for k, noms in _COLONNES.items()}
                lignes = csv.reader(io.StringIO(texte), delimiter=sep)
                next(lignes)
                val = lambda l, k: l[index[k]].strip() if index[k] is not None and index[k] < len(l) else ""
                entrees = [{k: val(l, k) for k in _COLONNES} for l in lignes if l]
                break
        else:
            lignes = [l for l in csv.reader(io.StringIO(texte)) if l]
            if len(lignes[0]) == 12 and lignes[0][0].strip().isdigit():
                net = lambda v: "" if v.strip() == "-0-" else v.strip()
                entrees = []
                for l in lignes:
                    if len(l) < 12:
                        continue
                    naiss = re.search(r"DOB ([^;.]+)", l[11])
                    entrees.append({"ref": net(l[0]), "nom": net(l[1]), "alias": "", "pays": "", "type": net(l[2]),
                                    "naissance": naiss.group(1) if naiss else "", "motif": net(l[3])})
            else:
                raise ErreurListe("Format non reconnu : une colonne « nom » ou « name » est nécessaire.")
    except csv.Error as e:
        raise ErreurListe(f"CSV illisible : {e}") from e
    resultat, vus = [], set()
    for e in entrees:
        if not e["nom"]:
            continue
        # Sans identifiant dans le fichier, la clé dérive du contenu : elle reste stable d'un import à l'autre.
        ref = e["ref"] or normaliser(e["nom"]) + "|" + e["naissance"]
        if ref in vus:
            continue
        vus.add(ref)
        e["ref"] = ref
        e["alias"] = [a.strip() for a in re.split(r"[;|]", e["alias"]) if a.strip()]
        resultat.append(e)
    if not resultat:
        raise ErreurListe("Aucune entrée exploitable dans le fichier.")
    return resultat


class Index:
    """Index en mémoire de tous les noms, reconstruit quand les listes changent."""

    def __init__(self):
        self._verrou = threading.Lock()
        self._version = None
        self._noms: list[str] = []
        self._ids: list[int] = []

    def _charger(self, c):
        version = (sgbd.url_postgres() or os.environ.get("DD_DATA_DIR"),
                   *c.execute("SELECT COALESCE(MAX(id),0), COUNT(*) FROM listes").fetchone())
        with self._verrou:
            if version != self._version:
                lignes = c.execute("SELECT entree_id, norme FROM liste_noms").fetchall()
                self._ids = [l[0] for l in lignes]
                self._noms = [l[1] for l in lignes]
                self._version = version
            return self._noms, self._ids

    def chercher(self, c, nom: str, seuil: int, morale: bool) -> dict[int, float]:
        """Renvoie {entree_id: score}."""
        noms, ids = self._charger(c)
        requete = normaliser(nom)
        mots = set(requete.split())
        trouves: dict[int, float] = {}

        def garder(i, score):
            if score >= seuil:
                trouves[ids[i]] = max(trouves.get(ids[i], 0), round(score, 1))

        for _, score, i in process.extract(requete, noms, scorer=fuzz.token_sort_ratio, score_cutoff=seuil, limit=100):
            garder(i, score)
        # Noms inclus l'un dans l'autre : « Jean Dupont » / « Jean Pierre Dupont »
        for cand, score, i in process.extract(requete, noms, scorer=fuzz.token_set_ratio, score_cutoff=seuil, limit=300):
            autres = set(cand.split())
            if len(mots & autres) >= 2:
                garder(i, score * 0.95)
            elif morale and len(autres) == 1 and len(cand) >= 5 and cand in mots:
                garder(i, 90)
        return dict(sorted(trouves.items(), key=lambda kv: -kv[1])[:50])


index = Index()


def enregistrer_liste(c, nom: str, categorie: str, demo: bool, entrees: list[dict], horodatage: str) -> int:
    """Remplace la liste du même nom."""
    c.execute("DELETE FROM listes WHERE nom=?", (nom,))
    lid = c.execute("INSERT INTO listes(nom,categorie,demo,nb,importe_le) VALUES(?,?,?,?,?)",
                    (nom, categorie, demo, len(entrees), horodatage)).lastrowid
    # Insertion groupée : une liste officielle compte des dizaines de milliers d'entrées.
    premier = c.execute("SELECT COALESCE(MAX(id),0)+1 FROM liste_entrees").fetchone()[0]
    c.executemany("INSERT INTO liste_entrees(id,liste_id,ref,nom,alias,pays,naissance,motif,type) VALUES(?,?,?,?,?,?,?,?,?)",
                  [(i, lid, e["ref"], e["nom"], "; ".join(e["alias"])[:2000], e["pays"], e["naissance"], e["motif"][:1000], e["type"])
                   for i, e in enumerate(entrees, premier)])
    c.executemany("INSERT INTO liste_noms(entree_id,norme) VALUES(?,?)",
                  [(i, n) for i, e in enumerate(entrees, premier)
                   for n in sorted({n for n in map(normaliser, [e["nom"], *e["alias"]]) if len(n) >= 3})])
    return lid


def filtrer_tiers(c, tiers_id: int, horodatage: str) -> dict:
    """Filtre le tiers et ses personnes liées. Les décisions déjà prises sont conservées."""
    if not c.execute("SELECT 1 FROM listes").fetchone():
        c.execute("UPDATE tiers SET filtre_le=NULL WHERE id=?", (tiers_id,))
        return {"execute": False, "nouvelles": 0}
    reglage = c.execute("SELECT valeur FROM reglages WHERE cle='seuil'").fetchone()
    seuil = int(reglage[0]) if reglage else SEUIL_DEFAUT
    t = c.execute("SELECT nom, alias, type FROM tiers WHERE id=?", (tiers_id,)).fetchone()
    sujets = [(n.strip(), t["type"] != "personne") for n in [t["nom"], *t["alias"].split(";")] if n.strip()]
    sujets += [(p["nom"], False) for p in c.execute("SELECT nom FROM personnes WHERE tiers_id=?", (tiers_id,))]
    actuels, nouvelles = set(), 0
    for nom, morale in dict(sujets).items():
        for eid, score in index.chercher(c, nom, seuil, morale).items():
            e = c.execute("SELECT e.*, l.nom AS liste, l.categorie FROM liste_entrees e JOIN listes l ON l.id=e.liste_id "
                          "WHERE e.id=?", (eid,)).fetchone()
            cle = (nom, e["liste"], e["ref"])
            actuels.add(cle)
            ancien = c.execute("SELECT id, statut FROM hits WHERE tiers_id=? AND sujet=? AND liste=? AND ref=?",
                               (tiers_id, *cle)).fetchone()
            champs = (score, e["categorie"], e["nom"], e["alias"], e["pays"], e["naissance"], e["motif"], e["type"])
            if ancien:
                c.execute("UPDATE hits SET score=?,categorie=?,nom=?,alias=?,pays=?,naissance=?,motif=?,type=?,"
                          "statut=CASE statut WHEN 'obsolete' THEN 'a_traiter' ELSE statut END WHERE id=?",
                          (*champs, ancien["id"]))
                nouvelles += ancien["statut"] == "obsolete"
            else:
                c.execute("INSERT INTO hits(tiers_id,sujet,liste,ref,score,categorie,nom,alias,pays,naissance,motif,type,cree_le) "
                          "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)", (tiers_id, *cle, *champs, horodatage))
                nouvelles += 1
    for h in c.execute("SELECT id, sujet, liste, ref FROM hits WHERE tiers_id=? AND statut='a_traiter'", (tiers_id,)).fetchall():
        if (h["sujet"], h["liste"], h["ref"]) not in actuels:
            c.execute("UPDATE hits SET statut='obsolete' WHERE id=?", (h["id"],))
    c.execute("UPDATE tiers SET filtre_le=? WHERE id=?", (horodatage, tiers_id))
    return {"execute": True, "nouvelles": nouvelles}
