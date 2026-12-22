"""Référentiels métier : listes de valeurs, pondérations, questionnaire, pièces.

C'est le fichier à adapter pour aligner l'application sur votre politique interne.
Toutes les notes de risque vont de 0 (aucun risque) à 100 (risque maximal).
"""

ROLES = {
    "admin": "Administrateur",
    "direction": "Direction",
    "valideur": "Valideur conformité",
    "analyste": "Analyste",
    "lecteur": "Lecteur",
}

TYPES_TIERS = {"entreprise": "Entreprise", "association": "Association / ONG",
               "public": "Entité publique", "personne": "Personne physique"}

RELATIONS = {  # libellé, note
    "client": ("Client", 30),
    "fournisseur": ("Fournisseur", 40),
    "prestataire": ("Prestataire", 40),
    "organisation": ("Organisation partenaire", 45),
    "partenaire": ("Partenaire commercial", 50),
    "reseau": ("Membre stratégique du réseau", 55),
    "investisseur": ("Investisseur", 65),
    "beneficiaire": ("Bénéficiaire de don / mécénat", 65),
    "representant": ("Représentant, mandataire ou consultant", 80),
    "intermediaire": ("Intermédiaire / apporteur d'affaires", 90),
}

SECTEURS = {
    "tech": ("Technologies et télécoms", 25),
    "services": ("Services aux entreprises", 30),
    "agro": ("Agriculture et agroalimentaire", 35),
    "industrie": ("Industrie manufacturière", 35),
    "transport": ("Transport et logistique", 50),
    "sante": ("Santé et pharmacie", 55),
    "finance": ("Banque, assurance, services financiers", 55),
    "immobilier": ("Immobilier", 65),
    "energie": ("Énergie", 65),
    "btp": ("BTP et infrastructures", 75),
    "extractif": ("Mines, pétrole et gaz", 80),
    "negoce": ("Négoce de matières et métaux précieux", 85),
    "crypto": ("Actifs numériques, jeux d'argent", 85),
    "defense": ("Défense et armement", 90),
    "autre": ("Autre", 45),
}

EXPOSITION_PUBLIQUE = {
    "aucune": ("Aucune", 0),
    "indirecte": ("Indirecte (marchés publics, autorisations)", 50),
    "directe": ("Directe (agit auprès d'agents publics)", 85),
}

ENJEUX = {
    "faible": ("Faible", 10),
    "modere": ("Modéré", 35),
    "significatif": ("Significatif", 65),
    "majeur": ("Majeur", 90),
}

STRUCTURES = {
    "simple": ("Simple et transparente", 10),
    "groupe": ("Groupe à plusieurs niveaux", 45),
    "opaque": ("Complexe ou opaque (trust, prête-nom, offshore)", 95),
}

# Pondération par défaut des facteurs de risque inhérent (total = 100), modifiable dans l'application
POIDS = {"pays": 25, "public": 20, "relation": 15, "secteur": 15, "structure": 15, "enjeu": 10}
# Seuils par défaut : passage à modéré, élevé, critique. Modifiables dans l'application
SEUILS = {"modere": 30, "eleve": 60, "critique": 80}

# Réduction maximale du risque inhérent apportée par des contrôles parfaits
REDUCTION_MAX_CONTROLES = 0.40
# Part maximale de la marge restante que la notoriété peut consommer
POIDS_NOTORIETE = 0.60

NOTE_PAYS_DEFAUT = 50
# Pays faisant l'objet d'un « appel à l'action » du GAFI. À vérifier et à compléter
# par l'administrateur : ces listes sont révisées plusieurs fois par an.
PAYS_INITIAUX = {"KP": 100, "IR": 100, "MM": 100}

BANDES = {"faible": "Faible", "modere": "Modéré", "eleve": "Élevé", "critique": "Critique"}
VALIDITE_MOIS = {"faible": 36, "modere": 24, "eleve": 12, "critique": 6}
VALIDITE_SURVEILLANCE = 3  # mois, pour un tiers sous surveillance renforcée
RECOMMANDATIONS = {
    "faible": "Relation possible sans restriction majeure.",
    "modere": "Relation possible avec mesures de vigilance.",
    "eleve": "Relation soumise à validation renforcée.",
    "critique": "Relation déconseillée ou nécessitant une décision exceptionnelle de la Direction.",
}

NIVEAUX = {"simplifiee": "Simplifiée", "standard": "Standard", "renforcee": "Renforcée"}
RANG_NIVEAU = {"simplifiee": 1, "standard": 2, "renforcee": 3}

# id, domaine, question, poids, niveau à partir duquel la question est posée
QUESTIONS = [
    ("gov1", "Gouvernance", "L'existence légale du tiers a-t-elle été vérifiée dans un registre officiel ?", 3, 1),
    ("gov2", "Gouvernance", "L'identité des dirigeants et des bénéficiaires effectifs a-t-elle été vérifiée ?", 3, 1),
    ("gov3", "Gouvernance", "Les comptes des deux derniers exercices sont-ils disponibles et cohérents avec l'activité ?", 2, 2),
    ("gov4", "Gouvernance", "La compétence et les moyens du tiers sont-ils cohérents avec la prestation prévue ?", 2, 1),
    ("abc1", "Anticorruption", "Le tiers dispose-t-il d'un code de conduite ou d'une politique anticorruption ?", 3, 2),
    ("abc2", "Anticorruption", "La rémunération prévue est-elle justifiée et conforme aux prix du marché ?", 3, 1),
    ("abc3", "Anticorruption", "Le tiers encadre-t-il cadeaux, invitations et conflits d'intérêts ?", 2, 2),
    ("abc4", "Anticorruption", "Le tiers dispose-t-il d'un dispositif d'alerte accessible et protecteur ?", 2, 3),
    ("aml1", "LCB-FT et sanctions", "L'origine des fonds et les circuits de paiement sont-ils identifiés et cohérents ?", 3, 2),
    ("aml2", "LCB-FT et sanctions", "Le tiers filtre-t-il ses propres contreparties contre les listes de sanctions ?", 2, 3),
    ("aml3", "LCB-FT et sanctions", "Le compte bancaire est-il au nom du tiers, dans son pays d'établissement ou d'activité ?", 3, 1),
    ("dat1", "Données et cybersécurité", "Le tiers respecte-t-il la réglementation applicable aux données personnelles ?", 2, 2),
    ("dat2", "Données et cybersécurité", "Le tiers dispose-t-il de mesures de sécurité et d'un plan de continuité ?", 2, 2),
    ("rse1", "Droits humains et environnement", "Le tiers s'engage-t-il contre le travail forcé et le travail des enfants ?", 2, 2),
    ("rse2", "Droits humains et environnement", "Le tiers maîtrise-t-il ses impacts environnementaux et sociaux significatifs ?", 2, 3),
    ("rep1", "Notoriété", "Une recherche de presse et de contentieux a-t-elle été menée et documentée ?", 3, 1),
    ("rep2", "Notoriété", "Les références commerciales ont-elles été contactées et sont-elles favorables ?", 2, 3),
    ("ctr1", "Encadrement contractuel", "Le contrat prévoit-il des clauses de conformité, d'audit et de résiliation ?", 3, 2),
]
REPONSES = {"oui": "Oui", "partiel": "Partiellement", "non": "Non", "na": "Sans objet"}

# id, libellé, niveau à partir duquel la pièce est exigée, types de tiers (None = tous)
_MORALE = ["entreprise", "association", "public"]
PIECES = [
    ("registre", "Extrait de registre ou acte de création", 1, _MORALE),
    ("identite", "Pièce d'identité (personne ou représentant légal)", 1, None),
    ("be", "Déclaration des bénéficiaires effectifs", 1, ["entreprise", "association"]),
    ("statuts", "Statuts à jour", 2, ["entreprise", "association"]),
    ("comptes", "États financiers", 2, ["entreprise", "association"]),
    ("engagement", "Engagement de conformité signé", 2, None),
    ("fonds", "Justificatif d'origine des fonds", 3, None),
    ("enquete", "Rapport d'enquête ou de réputation externe", 3, None),
]
PIECES_LIBRES = {"autre": "Autre pièce"}

THEMES_NOTORIETE = {
    "corruption": "Corruption et fraude", "blanchiment": "Blanchiment et financement illicite",
    "sanctions": "Sanctions et embargos", "contentieux": "Contentieux et condamnations",
    "social": "Droits humains et social", "environnement": "Environnement",
    "cyber": "Données et cybersécurité", "financier": "Difficultés financières",
    "gouvernance": "Gouvernance et dirigeants", "autre": "Autre",
}
GRAVITES = {"mineure": ("Mineure", 15), "moderee": ("Modérée", 35),
            "majeure": ("Majeure", 65), "critique": ("Critique", 90)}
STATUTS_MENTION = {"a_verifier": "À vérifier", "confirmee": "Confirmée", "ecartee": "Écartée"}

STATUTS_TIERS = {"evaluation": "En évaluation", "actif": "Autorisé", "refuse": "Refusé",
                 "suspendu": "Suspendu", "sorti": "Relation terminée"}
STATUTS_DOSSIER = {"en_cours": "En cours", "en_validation": "En validation", "approuve": "Approuvé",
                   "approuve_conditions": "Approuvé sous conditions", "refuse": "Refusé"}
CATEGORIES_LISTE = {"sanction": "Sanctions", "ppe": "Personnes politiquement exposées", "autre": "Liste interne / autre"}
STATUTS_HIT = {"a_traiter": "À traiter", "confirme": "Confirmée", "faux_positif": "Faux positif", "obsolete": "Obsolète"}

NIVEAUX_ALERTE = {4: "Critique", 3: "Élevée", 2: "Modérée", 1: "Informative"}
DELAIS_ALERTE = {4: 1, 3: 3, 2: 10, 1: 30}  # jours pour traiter une alerte
STATUTS_ALERTE = {"nouveau": "Nouveau", "en_revue": "En revue", "cloture": "Clôturée"}
SENSIBILITES = {"standard": "Standard", "confidentiel": "Confidentiel"}
CONSERVATION_ANNEES = 5  # après la fin de la relation ; à aligner sur vos obligations légales

MODES_PAIEMENT = {"virement": "Virement", "cheque": "Chèque", "mobile": "Mobile money", "especes": "Espèces", "crypto": "Actif numérique"}
STATUTS_OPERATION = {"a_examiner": "À examiner", "normale": "Sans signal", "justifiee": "Justifiée", "suspecte": "Suspecte"}
SIGNAUX_FLUX = {  # libellé, points
    "pays": ("Contrepartie dans une juridiction à risque", 40),
    "pays_inconnu": ("Pays de contrepartie étranger au profil du tiers", 15),
    "justification": ("Pas de justification économique ou de pièce", 25),
    "mode": ("Mode de paiement à faible traçabilité", 30),
    "contrepartie": ("Contrepartie différente du tiers et de ses personnes liées", 20),
    "montant": ("Montant atypique (plus de 3 fois la médiane)", 25),
    "fraction": ("Opérations similaires répétées sur 7 jours", 30),
}
SEUIL_SIGNAL_FLUX = 40

ZONES = {
    "UEMOA": "BJ BF CI GW ML NE SN TG", "CEDEAO": "BJ CV CI GM GH GN GW LR NG SN SL TG", "AES": "BF ML NE",
    "CEMAC": "CM CF TD CG GQ GA", "EAC": "BI CD KE RW SO SS TZ UG",
    "SADC": "AO BW KM CD SZ LS MG MW MU MZ NA SC ZA TZ ZM ZW", "Maghreb": "DZ LY MA MR TN",
}
ZONES = {k: v.split() for k, v in ZONES.items()}
_AUTRES_AFRIQUE = "DJ EG ER ET SD ST EH".split()
AFRIQUE = sorted({p for z in ZONES.values() for p in z} | set(_AUTRES_AFRIQUE))

PAYS = ("AD AE AF AG AI AL AM AO AQ AR AS AT AU AW AX AZ BA BB BD BE BF BG BH BI BJ BL BM BN BO BQ BR BS BT BV BW BY BZ "
        "CA CC CD CF CG CH CI CK CL CM CN CO CR CU CV CW CX CY CZ DE DJ DK DM DO DZ EC EE EG EH ER ES ET FI FJ FK FM FO FR "
        "GA GB GD GE GF GG GH GI GL GM GN GP GQ GR GS GT GU GW GY HK HM HN HR HT HU ID IE IL IM IN IO IQ IR IS IT JE JM JO JP "
        "KE KG KH KI KM KN KP KR KW KY KZ LA LB LC LI LK LR LS LT LU LV LY MA MC MD ME MF MG MH MK ML MM MN MO MP MQ MR MS MT MU "
        "MV MW MX MY MZ NA NC NE NF NG NI NL NO NP NR NU NZ OM PA PE PF PG PH PK PL PM PN PR PS PT PW PY QA RE RO RS RU RW "
        "SA SB SC SD SE SG SH SI SJ SK SL SM SN SO SR SS ST SV SX SY SZ TC TD TF TG TH TJ TK TL TM TN TO TR TT TV TW TZ "
        "UA UG UM US UY UZ VA VC VE VG VI VN VU WF WS XK YE YT ZA ZM ZW").split()


def questions_pour(niveau: str) -> list[tuple]:
    return [q for q in QUESTIONS if q[4] <= RANG_NIVEAU[niveau]]


def pieces_pour(niveau: str, type_tiers: str) -> list[tuple]:
    return [p for p in PIECES if p[2] <= RANG_NIVEAU[niveau] and (p[3] is None or type_tiers in p[3])]


def public() -> dict:
    """Vue du référentiel exposée à l'interface."""
    lib = lambda d: {k: v[0] for k, v in d.items()}
    return {
        "roles": ROLES, "types": TYPES_TIERS, "relations": lib(RELATIONS), "secteurs": lib(SECTEURS),
        "expositions": lib(EXPOSITION_PUBLIQUE), "enjeux": lib(ENJEUX), "structures": lib(STRUCTURES),
        "niveaux": NIVEAUX, "reponses": REPONSES, "themes": THEMES_NOTORIETE, "gravites": lib(GRAVITES),
        "statuts_mention": STATUTS_MENTION, "statuts_tiers": STATUTS_TIERS, "statuts_dossier": STATUTS_DOSSIER,
        "categories_liste": CATEGORIES_LISTE, "statuts_hit": STATUTS_HIT, "pays": PAYS,
        "note_pays_defaut": NOTE_PAYS_DEFAUT,
        "bandes": BANDES, "recommandations": RECOMMANDATIONS,
        "niveaux_alerte": NIVEAUX_ALERTE, "statuts_alerte": STATUTS_ALERTE, "sensibilites": SENSIBILITES,
        "modes_paiement": MODES_PAIEMENT, "statuts_operation": STATUTS_OPERATION, "signaux_flux": lib(SIGNAUX_FLUX),
        "zones": ZONES, "afrique": AFRIQUE,
        "pieces": {**{p[0]: p[1] for p in PIECES}, **PIECES_LIBRES},
        "questions": {q[0]: {"domaine": q[1], "texte": q[2]} for q in QUESTIONS},
    }
