// Interface Veritas : rendu par gabarits échappés, routage par ancre, aucune dépendance.
class Brut { constructor(s) { this.s = s; } toString() { return this.s; } }
const ech = v => String(v).replace(/[&<>"']/g, c => `&#${c.charCodeAt(0)};`);
const val = v => v == null || v === false ? "" : v instanceof Brut ? v.s : Array.isArray(v) ? v.map(val).join("") : ech(v);
const h = (t, ...v) => new Brut(t.reduce((a, s, i) => a + val(v[i - 1]) + s));
const $ = (s, r = document) => r.querySelector(s);
const ic = n => h`<svg class="ic" aria-hidden="true"><use href="/static/icones.svg#${n}"/></svg>`;

let S = null;   // session : utilisateur, référentiel, compteurs
let R = null;   // référentiel
let page = {};  // données de la page affichée, pour les actions

/* ---------- appels ---------- */
async function api(methode, url, corps, brut) {
  const o = { method: methode, headers: { "x-veritas": "1" } };
  if (brut) { o.body = corps; o.headers["content-type"] = "application/octet-stream"; }
  else if (corps !== undefined) { o.body = JSON.stringify(corps); o.headers["content-type"] = "application/json"; }
  let r;
  try { r = await fetch("/api" + url, o); } catch { throw new Error("Le serveur ne répond pas. Vérifiez votre connexion."); }
  const d = await r.json().catch(() => ({}));
  if (r.ok) return d;
  if (r.status === 401 && S) { S = null; entree("Session expirée. Reconnectez-vous."); }
  const nom = { nom: "nom", pays: "pays", email: "adresse", mdp: "mot de passe", url: "lien", note: "note", naissance: "date de naissance", date_fait: "date", echeance: "échéance", devise: "devise", montant: "montant", nouveau: "nouveau mot de passe" };
  const regle = e => /^(string_too_short|missing)$/.test(e.type) ? "à compléter ou trop court" : e.type === "value_error" ? e.msg.replace("Value error, ", "") : "valeur invalide";
  throw new Error(typeof d.detail === "string" ? d.detail : Array.isArray(d.detail)
    ? d.detail.map(e => { const c = e.loc.at(-1); return `Champ « ${nom[c] || c} » : ${regle(e)}`; }).join(". ") + "." : `Erreur ${r.status}.`);
}
let minuterie;
function annoncer(t) { const a = $("#annonce"); a.textContent = t; a.classList.add("vu"); clearTimeout(minuterie); minuterie = setTimeout(() => a.classList.remove("vu"), 4000); }

/* ---------- mise en forme ---------- */
const nomsPays = new Intl.DisplayNames("fr", { type: "region" });
const pays = c => c ? nomsPays.of(c) : "Non précisé";
const jour = d => d ? new Date(d.length === 10 ? d + "T00:00" : d).toLocaleDateString("fr-FR") : "";
const heure = d => new Date(d).toLocaleString("fr-FR", { dateStyle: "short", timeStyle: "short" });
const nb = n => n == null ? "n. d." : n.toLocaleString("fr-FR");
const risque = b => h`<span class="r ${b}">${R.bandes[b]}</span>`;
const teinteN = { 1: "bleu", 2: "modere", 3: "eleve", 4: "critique" };
const niveau = n => h`<span class="r ${teinteN[n]}">${n} · ${R.niveaux_alerte[n]}</span>`;
const teinteS = { actif: "faible", approuve: "faible", refuse: "critique", suspendu: "eleve", evaluation: "bleu", en_cours: "bleu", en_validation: "modere", approuve_conditions: "modere", nouveau: "eleve", en_revue: "modere", cloture: "", suspecte: "critique", a_examiner: "modere", justifiee: "faible", confirme: "critique", confirmee: "eleve", a_traiter: "modere", a_verifier: "modere" };
const etat = (dico, s) => h`<span class="r ${teinteS[s] || ""}">${R[dico][s]}</span>`;
const bande = s => { const m = page.seuils || { modere: 30, eleve: 60, critique: 80 }; return s >= m.critique ? "critique" : s >= m.eleve ? "eleve" : s >= m.modere ? "modere" : "faible"; };
const barre = (v, k = "") => h`<div class="barre ${k}"><i style="width:${Math.max(0, Math.min(100, v))}%"></i></div>`;
const vide = t => h`<p class="vide">${t}</p>`;
const table = (cols, lignes, rien) => lignes.length ? h`<div class="defile"><table><thead><tr>${cols.map(c => c[0] === "#" ? h`<th class="num">${c.slice(1)}</th>` : h`<th>${c}</th>`)}</tr></thead><tbody>${lignes}</tbody></table></div>` : vide(rien);
const lienTiers = (id, nom, o = "synthese") => h`<a href="#/tiers/${id}/${o}">${nom}</a>`;
const lienSur = u => /^https?:\/\//.test(u || "") ? h`<a href="${u}" target="_blank" rel="noopener noreferrer">Ouvrir la source</a>` : "";
const peut = (...r) => r.includes(S.utilisateur.role);
const editeur = () => !peut("lecteur");
const decideur = () => peut("valideur", "direction");
const pilote = () => peut("valideur", "direction", "admin");
const btn = (act, texte, o = {}) => h`<button type="button" class="btn ${o.c || ""}" data-act="${act}" ${o.id != null ? h`data-id="${o.id}"` : ""} ${o.v != null ? h`data-v="${o.v}"` : ""}>${o.i ? ic(o.i) : ""}${texte}</button>`;
const exp = (quoi, t = "Exporter CSV") => h`<a class="btn" href="/api/exports/${quoi}" download>${ic("download")}${t}</a>`;

/* ---------- formulaires ---------- */
const champ = (label, name, o = {}) => h`<label class="${o.large ? "large" : ""}">${label}${o.type === "long"
  ? h`<textarea name="${name}" ${o.requis ? "required" : ""}>${o.v}</textarea>`
  : h`<input name="${name}" type="${o.type || "text"}" value="${o.v ?? ""}" ${o.requis ? "required" : ""} ${new Brut(o.a || "")}>`}</label>`;
const choix = (label, name, opts, o = {}) => h`<label class="${o.large ? "large" : ""} ${o.k || ""}">${label}<select name="${name}" ${o.requis ? "required" : ""} ${o.multiple ? "multiple" : ""}>${o.vide != null ? h`<option value="">${o.vide}</option>` : ""}${(Array.isArray(opts) ? opts : Object.entries(opts)).map(([k, t]) => h`<option value="${k}" ${(o.multiple ? (o.v || []).includes(k) : String(o.v ?? "") === String(k)) ? "selected" : ""}>${t}</option>`)}</select></label>`;
const coche = (label, name, v) => h`<label class="case"><input type="checkbox" name="${name}" ${v ? "checked" : ""}>${label}</label>`;
const listePays = () => R.pays.map(c => [c, pays(c)]).sort((a, b) => a[1].localeCompare(b[1], "fr"));
const lire = f => { const d = {}; for (const e of f.elements) { if (!e.name) continue; d[e.name] = e.type === "checkbox" ? e.checked : e.multiple && e.tagName === "SELECT" ? [...e.selectedOptions].map(o => o.value) : e.type === "file" ? e.files[0] : e.value; } return d; };

function dialogue(titre, corps, valider, bouton = "Enregistrer") {
  const d = document.createElement("dialog");
  d.innerHTML = val(h`<form><h2>${titre}</h2><div class="champs">${corps}</div><p class="erreur" role="alert"></p><footer><button type="button" class="btn" value="non">Annuler</button><button class="btn p">${bouton}</button></footer></form>`);
  document.body.append(d);
  const f = $("form", d), b = $(".btn.p", d);
  d.onclose = () => d.remove();
  $("[value=non]", d).onclick = () => d.close();
  f.onsubmit = async e => {
    e.preventDefault(); b.disabled = true; $(".erreur", d).textContent = "";
    try { await valider(lire(f)); d.close(); await afficher(true); } catch (x) { $(".erreur", d).textContent = x.message; } finally { b.disabled = false; }
  };
  d.showModal();
  return d;
}

/* ---------- entrée ---------- */
async function entree(message = "") {
  document.querySelectorAll("dialog").forEach(d => d.close());
  const { initialise } = await api("GET", "/etat");
  $("#app").innerHTML = val(h`<main class="entree"><div class="carte"><div class="marque"><img class="logo" src="/static/favicon.svg" alt=""><div><b>VERITAS</b><small>Due diligence et risques tiers</small></div></div>
    <form>${initialise ? h`${champ("Adresse e-mail", "email", { type: "email", requis: 1, a: 'autocomplete="username"' })}${champ("Mot de passe", "mdp", { type: "password", requis: 1, a: 'autocomplete="current-password"' })}<div id="code" hidden>${champ("Code de votre application d'authentification", "code", { a: 'inputmode="numeric" autocomplete="one-time-code"' })}</div>`
      : h`<p class="doux">Première utilisation : créez le compte administrateur.</p>${champ("Nom", "nom", { requis: 1 })}${champ("Adresse e-mail", "email", { type: "email", requis: 1 })}${champ("Mot de passe (12 caractères minimum)", "mdp", { type: "password", requis: 1, a: 'minlength="12" autocomplete="new-password"' })}`}
    <button class="btn p">${initialise ? "Se connecter" : "Créer le compte"}</button><p class="erreur" role="alert">${message}</p></form></div></main>`);
  $("form").onsubmit = async e => {
    e.preventDefault();
    try {
      const d = lire(e.target);
      const r = await api("POST", initialise ? "/connexion" : "/initialiser", initialise ? d : { ...d, role: "admin" });
      if (r.code_requis) { $("#code").hidden = false; $("[name=code]").focus(); return; }
      await demarrer();
    } catch (x) { $(".erreur").textContent = x.message; }
  };
}

/* ---------- cadre ---------- */
const MENU = [["Opérations", [["", "Tableau de bord", "layout-dashboard"], ["tiers", "Tiers et entités", "users"], ["dossiers", "Due diligence", "file-search"], ["alertes", "Alertes", "bell"]]],
  ["Intelligence", [["veille", "OSINT et veille", "eye"], ["flux", "Flux financiers", "banknote"], ["cartographie", "Cartographie", "map"]]],
  ["Production", [["actions", "Plan d'action", "list-checks"], ["rapports", "Rapports", "file-text"]]],
  ["Système", [["referentiel", "Référentiel", "book-open"], ["scoring", "Scoring", "gauge"], ["journal", "Journal d'audit", "scroll-text", pilote], ["admin", "Utilisateurs", "shield-check", () => peut("admin")]]]];

function cadre(route) {
  $("#app").innerHTML = val(h`<div class="cadre"><aside class="nav"><div class="marque"><img class="logo" src="/static/favicon.svg" alt=""><div><b>VERITAS</b><small>Risques tiers</small></div></div>
    <nav aria-label="Menu principal">${MENU.map(([t, l]) => h`<p>${t}</p>${l.filter(x => !x[3] || x[3]()).map(([r, n, i]) => h`<a href="#/${r}" ${r === route ? h`aria-current="page"` : ""}>${ic(i)}${n}${r === "alertes" && S.alertes ? h`<span class="cpt">${S.alertes}</span>` : ""}</a>`)}`)}</nav>
    <div class="moi"><a href="#/compte"><span>${S.utilisateur.nom}</span><span class="doux petit">${R.roles[S.utilisateur.role]}</span></a><button class="btn s" data-act="sortir" title="Se déconnecter" aria-label="Se déconnecter">${ic("log-out")}</button></div></aside>
    <div><div class="tete"><button class="btn menu" data-act="menu" aria-label="Menu">${ic("menu")}</button><form id="chercher" role="search">${ic("search")}<input name="q" minlength="2" required placeholder="Rechercher un tiers, une personne, une alerte" aria-label="Rechercher"></form>
    ${S.critiques ? h`<a class="r critique droite" href="#/alertes">${S.critiques} alerte${S.critiques > 1 ? "s" : ""} critique${S.critiques > 1 ? "s" : ""}</a>` : ""}</div><main class="page" id="page"></main></div></div>`);
  $("#chercher").onsubmit = e => { e.preventDefault(); location.hash = "#/recherche/" + encodeURIComponent(e.target.q.value.trim()); };
}
const titre = (t, sous, actions = "") => h`<div class="titre"><div><h1>${t}</h1>${sous ? h`<p>${sous}</p>` : ""}</div><div class="droite sans-impression">${actions}</div></div>`;

/* ---------- pages ---------- */
const P = {};

P[""] = async () => {
  const d = page = await api("GET", "/tableau");
  if (!d.tiers.length) return h`${titre("Tableau de bord")}<section class="carte"><h2>Démarrer</h2><p class="doux">Trois étapes pour traiter votre premier dossier :</p>
    <div class="ligne"><div>1. ${d.listes.length ? "Listes de sanctions chargées" : h`<a href="#/referentiel">Importer une liste de sanctions</a>`}</div></div>
    <div class="ligne"><div>2. <a href="#/referentiel">Vérifier les notes de risque pays</a></div></div>
    <div class="ligne"><div>3. <a href="#/tiers">Enregistrer un tiers</a></div></div></section>`;
  const suivis = d.tiers.filter(t => !["refuse", "sorti"].includes(t.statut));
  const recents = [...d.tiers].sort((a, b) => b.score - a.score).slice(0, 7);
  return h`${titre("Tableau de bord", "", h`<a class="btn" href="#/synthese">${ic("printer")}Rapport de synthèse</a>`)}
  ${avisListes(d.listes)}
  <dl class="chiffres"><div><dt>Tiers suivis</dt><dd>${d.suivis}</dd><small>${d.surveillance} sous surveillance renforcée</small></div>
    <div><dt>Score de risque moyen</dt><dd>${nb(d.score_moyen)}</dd><small>${d.critiques} tiers en risque critique</small></div>
    <div><dt>Alertes ouvertes</dt><dd>${d.alertes_ouvertes}</dd><small>dont ${d.alertes_critiques} de niveau critique</small></div>
    <div><dt>Dossiers en attente</dt><dd>${d.dossiers.en_cours + d.dossiers.en_validation}</dd><small>${d.dossiers.en_validation} à valider</small></div>
    <div><dt>Délai moyen de décision</dt><dd>${d.delai_moyen == null ? "n. d." : nb(d.delai_moyen) + " j"}</dd><small>ouvrés, objectif 5 à 10</small></div>
    <div><dt>Alertes traitées à temps</dt><dd>${d.taux_alertes == null ? "n. d." : d.taux_alertes + " %"}</dd><small>objectif 95 %</small></div></dl>
  <div class="grille"><section class="carte c8"><header><h2>Tiers les plus exposés</h2><a class="droite" href="#/tiers">Voir tout</a></header>${tableTiers(recents)}</section>
    <section class="carte c4"><header><h2>Répartition du portefeuille</h2></header>${Object.keys(R.bandes).reverse().map(b => { const n = suivis.filter(t => t.bande === b).length; return h`<div class="ligne ${b}"><div>${risque(b)}<span class="droite mono">${n}</span></div>${barre(100 * n / (suivis.length || 1))}</div>`; })}</section>
    <section class="carte c7"><header><h2>Alertes à traiter</h2><a class="droite" href="#/alertes">Centre d'alertes</a></header>${d.alertes.length ? d.alertes.map(a => h`<div class="ligne"><div>${niveau(a.niveau)}${lienTiers(a.tiers_id, a.tiers)}<span class="droite doux petit">${jour(a.cree_le)}</span></div><p class="petit">${a.titre}</p></div>`) : vide("Aucune alerte ouverte.")}</section>
    <section class="carte c5">${zones(suivis)}</section></div>`;
};
const avisListes = l => !l.length ? h`<p class="avis eleve">Aucune liste de sanctions n'est chargée : le filtrage est inactif. <a href="#/referentiel">Importer une liste</a></p>`
  : l.some(x => x.demo) ? h`<p class="avis modere">Données de démonstration fictives. Remplacez la liste de test par des listes officielles avant tout usage réel.</p>`
  : l.some(x => Date.now() - new Date(x.importe_le) > 30 * 864e5) ? h`<p class="avis modere">Une liste a plus de 30 jours. <a href="#/referentiel">Mettre à jour</a></p>` : "";
const tableTiers = l => table(["Entité", "Pays", "Relation", "#Score", "Risque", "Statut", "#Alertes"], l.map(t => h`<tr><td>${lienTiers(t.id, t.nom)}<small class="mono">${t.immatriculation}</small></td><td>${pays(t.pays)}</td><td>${R.relations[t.relation]}</td><td class="num">${t.score}</td><td>${risque(t.bande)}</td><td>${etat("statuts_tiers", t.statut)}${t.surveillance ? h`<small>Surveillance renforcée</small>` : ""}</td><td class="num">${t.alertes || ""}</td></tr>`), "Aucun tiers ne correspond.");

let zone = "Afrique", multi = new Set();
function parPays(l) { const g = {}; for (const t of l) (g[t.pays] ??= []).push(t); return Object.entries(g).map(([p, x]) => ({ p, n: x.length, s: Math.round(x.reduce((a, t) => a + t.score, 0) / x.length), a: x.reduce((a, t) => a + t.alertes, 0) })).sort((a, b) => b.s - a.s); }
function zones(tiers) {
  const dans = zone === "Afrique" ? R.afrique : zone === "Monde" ? R.pays : R.zones[zone];
  const l = parPays(tiers.filter(t => dans.includes(t.pays)));
  return h`<header><h2>Distribution géopolitique</h2><button class="btn s droite" data-act="zonesExport">${ic("download")}Exporter</button></header>
    <div class="tags" style="margin-bottom:14px">${["Afrique", ...Object.keys(R.zones), "Monde"].map(z => h`<button class="puce" data-act="zone" data-v="${z}" aria-pressed="${z === zone}">${z}</button>`)}</div>
    ${l.length ? l.slice(0, 8).map(x => h`<div class="ligne ${bande(x.s)}"><div>${pays(x.p)}<span class="doux petit">${x.n} tiers, ${x.a} alerte${x.a > 1 ? "s" : ""}</span><span class="droite mono">${x.s}</span></div>${barre(x.s)}</div>`) : vide("Aucun tiers dans cette zone.")}`;
}

const F = { tiers: { q: "", bande: "", statut: "", relation: "" }, alertes: { tiers: "", niveau: "", statut: "ouvertes" } };
P.tiers = async (id, onglet) => {
  if (id) return fiche(id, onglet || "synthese");
  const d = page = await api("GET", "/tableau");
  const f = F.tiers, q = f.q.toLowerCase();
  const l = d.tiers.filter(t => (!q || [t.nom, t.alias, t.immatriculation, pays(t.pays)].join(" ").toLowerCase().includes(q)) && (!f.bande || t.bande === f.bande) && (!f.statut || t.statut === f.statut) && (!f.relation || t.relation === f.relation));
  return h`${titre("Tiers et entités", `${l.length} sur ${d.tiers.length}`, h`${exp("tiers")}${editeur() ? btn("tiersNouveau", "Nouveau tiers", { c: "p", i: "plus" }) : ""}`)}
  <form class="filtres" data-filtre="tiers"><label class="long">Rechercher<input name="q" value="${f.q}" placeholder="Nom, alias, immatriculation, pays"></label>${choix("Risque", "bande", R.bandes, { vide: "Tous", v: f.bande })}${choix("Statut", "statut", R.statuts_tiers, { vide: "Tous", v: f.statut })}${choix("Relation", "relation", R.relations, { vide: "Toutes", v: f.relation })}</form>
  <section class="carte">${tableTiers(l)}</section>`;
};

const ONGLETS = { synthese: "Synthèse", dossier: "Due diligence", filtrage: "Filtrage", notoriete: "Notoriété", flux: "Flux financiers", suivi: "Alertes et actions", historique: "Historique" };
const ROLES_P = { dirigeant: "Dirigeant", beneficiaire: "Bénéficiaire effectif", les_deux: "Dirigeant et bénéficiaire effectif", actionnaire: "Actionnaire", autre: "Autre" };
async function fiche(id, onglet) {
  const x = page = await api("GET", "/tiers/" + Number(id));
  page.seuils = x.modele.seuils;
  const t = x.tiers, s = x.score, o = x.dossiers.find(d => ["en_cours", "en_validation"].includes(d.statut));
  page.ouvert = o;
  const n = { filtrage: x.hits.filter(y => y.statut === "a_traiter").length, flux: x.operations.filter(y => y.statut === "a_examiner").length, suivi: x.alertes.filter(y => y.statut !== "cloture").length, notoriete: x.mentions.filter(y => y.statut === "a_verifier").length };
  return h`<a href="#/tiers">Tiers et entités</a>
  ${titre(t.nom, h`${R.types[t.type]}${t.forme ? ", " + t.forme : ""} · ${pays(t.pays)} · ${R.relations[t.relation]}`, h`<a class="btn" href="#/rapport/${t.id}">${ic("printer")}Rapport</a>${editeur() && o?.statut !== "en_validation" ? btn("tiersModifier", "Modifier", { i: "pencil" }) : ""}${pilote() && t.statut !== "evaluation" ? btn("statut", "Changer le statut") : ""}`)}
  <nav class="onglets" aria-label="Rubriques">${Object.entries(ONGLETS).map(([k, l]) => h`<a href="#/tiers/${t.id}/${k}" ${k === onglet ? h`aria-current="page"` : ""}>${l}${n[k] ? h` <span class="mono petit">${n[k]}</span>` : ""}</a>`)}</nav>
  ${(O[onglet] || O.synthese)(x, t, s, o)}`;
}
const detailFacteur = f => typeof f.detail === "string" ? f.detail : pays(f.detail.pays) + (f.detail.evalue ? "" : ", pays non évalué (note par défaut)");
const blocScore = s => h`${s.facteurs.map(f => h`<div class="ligne ${bande(f.note)}"><div><b>${f.libelle}</b><span class="doux petit">${detailFacteur(f)}</span><span class="droite mono petit">${f.note} × ${f.poids} %</span></div>${barre(f.note)}</div>`)}
  <dl class="faits" style="margin-top:16px"><div><dt>Risque inhérent</dt><dd class="mono">${s.inherent}</dd></div><div><dt>Maîtrise (questionnaire)</dt><dd class="mono">${s.controles} %</dd></div><div><dt>Risque résiduel</dt><dd class="mono">${s.residuel}</dd></div><div><dt>Risque de notoriété</dt><dd class="mono">${s.notoriete}</dd></div></dl>
  ${s.planchers.length ? h`<div class="avis eleve" style="margin-top:14px">Score relevé au minimum par :<ul>${s.planchers.map(p => h`<li>${p.motif} (${p.score})</li>`)}</ul></div>` : ""}`;
const O = {};
O.synthese = (x, t, s, o) => h`<div class="grille"><section class="carte c4 ${s.bande}"><header><h2>Score global</h2></header><p><span class="score">${s.score}</span> <span class="doux">/ 100</span></p><p style="margin:10px 0">${risque(s.bande)}</p><p>${x.recommandation}</p>
    <dl class="faits" style="margin-top:16px"><div><dt>Statut</dt><dd>${etat("statuts_tiers", t.statut)}${t.surveillance ? h`<br><small class="doux">Surveillance renforcée</small>` : ""}</dd></div><div><dt>Vigilance requise</dt><dd>${R.niveaux[s.niveau]}</dd></div><div><dt>Prochaine revue</dt><dd>${jour(t.prochaine_revue) || "Après décision"}</dd></div></dl>
    ${o ? h`<p style="margin-top:16px"><a class="btn p" href="#/tiers/${t.id}/dossier">${o.statut === "en_validation" ? "Voir le dossier à valider" : "Poursuivre le dossier"}</a></p>` : ""}</section>
  <section class="carte c8"><header><h2>Analyse multicritère</h2><p>Note de chaque facteur, multipliée par son poids.</p></header>${blocScore(s)}</section>
  <section class="carte c12"><header><h2>Dirigeants et bénéficiaires effectifs</h2><span class="droite">${editeur() && o?.statut !== "en_validation" ? btn("personne", "Ajouter une personne", { i: "plus" }) : ""}</span></header>${table(["Nom", "Rôle", "Pays", "Naissance", "#Part", "Exposition politique", ""], x.personnes.map(p => h`<tr><td>${p.nom}</td><td>${ROLES_P[p.role]}</td><td>${pays(p.pays)}</td><td>${jour(p.naissance)}</td><td class="num">${p.part == null ? "" : nb(p.part) + " %"}</td><td>${p.ppe ? h`<span class="r eleve">PPE</span>` : "Non déclarée"}</td><td class="num">${editeur() && o?.statut !== "en_validation" ? h`${btn("personne", "Modifier", { c: "s", id: p.id })} ${btn("personneRetirer", "Retirer", { c: "s d", id: p.id })}` : ""}</td></tr>`), "Aucune personne liée. Sans bénéficiaire effectif identifié, la structure est notée au risque maximal.")}
    ${x.liens.length ? h`<div class="avis modere" style="margin-top:32px">Personnes portant le même nom dans d'autres tiers, à vérifier :<ul>${x.liens.map(l => h`<li>${l.nom} : ${l.tiers.map((y, i) => h`${i ? ", " : ""}${lienTiers(y.tiers_id, y.tiers)}`)}</li>`)}</ul></div>` : ""}</section>
  <section class="carte c12"><header><h2>Identification</h2></header><dl class="faits">${[["Immatriculation", t.immatriculation], ["Autres noms", t.alias], ["Secteur", R.secteurs[t.secteur]], ["Pays d'opération", t.pays_operation.map(pays).join(", ")], ["Structure", R.structures[t.structure]], ["Contact avec des agents publics", R.expositions[t.exposition_publique]], ["Sensibilité de la relation", R.enjeux[t.enjeu]], ["Responsable", t.responsable]].map(([a, b]) => h`<div><dt>${a}</dt><dd>${b || "Non renseigné"}</dd></div>`)}</dl>${t.description ? h`<p style="margin-top:14px">${t.description}</p>` : ""}</section></div>`;

O.dossier = (x, t, s, o) => {
  const passes = x.dossiers.filter(d => d.decide_le);
  const e = x.exigences, edit = o?.statut === "en_cours" && editeur();
  const doms = e ? [...new Set(e.questions.map(q => R.questions[q].domaine))] : [];
  return h`${!o ? h`<section class="carte"><header><h2>Aucun dossier ouvert</h2></header><p class="doux">Ouvrez une réévaluation pour refaire les vérifications.</p>${editeur() ? h`<p style="margin-top:12px">${btn("dossierOuvrir", "Ouvrir une réévaluation", { c: "p" })}</p>` : ""}</section>` : h`
  <section class="carte"><header><h2>Dossier n° ${o.id}</h2>${etat("statuts_dossier", o.statut)}<span class="droite">Vigilance ${R.niveaux[e.niveau].toLowerCase()} · score prévisionnel <b class="mono">${x.score_dossier.score}</b></span><p>Ouvert le ${jour(o.cree_le)} par ${o.cree_par_nom}${o.soumis_le ? `, soumis le ${jour(o.soumis_le)} par ${o.soumis_par_nom}` : ""}</p></header>
    ${o.statut === "en_cours" && o.commentaire ? h`<p class="avis modere" style="margin-bottom:12px">Complément demandé : ${o.commentaire}</p>` : ""}
    ${o.synthese && o.statut === "en_validation" ? h`<p style="margin-bottom:12px"><b>Synthèse de l'analyste :</b> ${o.synthese}</p>` : ""}
    ${e.blocages.length ? h`<div class="avis modere">Reste à faire avant ${o.statut === "en_cours" ? "la soumission" : "l'approbation"} :<ul>${e.blocages.map(b => h`<li>${b}</li>`)}</ul></div>` : h`<p class="avis faible">Toutes les vérifications exigées sont faites.</p>`}
    <p style="margin-top:14px" class="tags">${edit ? btn("soumettre", "Soumettre pour validation", { c: "p" }) : ""}${o.statut === "en_validation" ? decideur() ? btn("decider", "Rendre une décision", { c: "p" }) : h`<span class="doux">En attente d'un valideur ou de la Direction.</span>` : ""}</p></section>
  <section class="carte"><header><h2>Pièces</h2><span class="droite">${edit ? btn("piece", "Déposer une pièce", { i: "upload" }) : ""}</span></header>${table(["Exigence", "État", ""], e.pieces.map(p => { const d = x.documents.find(y => y.piece === p && (!y.expire_le || y.expire_le >= new Date().toISOString().slice(0, 10))); return h`<tr><td>${R.pieces[p]}</td><td>${d ? h`<span class="r faible">Fournie</span>` : o.dispenses[p] ? h`<span class="r modere">Dispensée</span><small>${o.dispenses[p]}</small>` : h`<span class="r eleve">Manquante</span>`}</td><td class="num">${edit && !d ? h`${btn("piece", "Déposer", { c: "s", v: p })} ${pilote() ? btn("dispense", o.dispenses[p] ? "Modifier la dispense" : "Dispenser", { c: "s", v: p }) : ""}` : ""}</td></tr>`; }), "")}</section>
  <section class="carte"><header><h2>Questionnaire</h2><p>Chaque réponse est enregistrée immédiatement. Justifiez les « Non » et « Sans objet ».</p></header>${doms.map(d => h`<h3 style="margin-top:14px">${d}</h3>${e.questions.filter(q => R.questions[q].domaine === d).map(q => { const r = o.reponses[q] || {}; return h`<div class="question" data-q="${q}"><p>${R.questions[q].texte}</p><select aria-label="Réponse" ${edit ? "" : "disabled"}><option value="">À compléter</option>${Object.entries(R.reponses).map(([k, l]) => h`<option value="${k}" ${r.reponse === k ? "selected" : ""}>${l}</option>`)}</select><textarea aria-label="Commentaire" placeholder="Constat, source consultée" ${edit ? "" : "disabled"}>${r.commentaire}</textarea></div>`; })}`)}</section>`}
  <section class="carte"><header><h2>Coffre documentaire</h2><p>Chaque téléchargement est tracé et l'empreinte du fichier est vérifiée.</p></header>${table(["Pièce", "Type", "Sensibilité", "Expire le", "Déposée le", ""], x.documents.map(d => h`<tr><td>${d.accessible ? h`<a href="/api/tiers/${t.id}/documents/${d.id}" download>${d.nom}</a>` : d.nom}<small class="mono">SHA-256 ${d.sha256.slice(0, 16)}…</small></td><td>${R.pieces[d.piece]}</td><td>${R.sensibilites[d.sensibilite]}${d.accessible ? "" : h`<small>Accès restreint</small>`}</td><td>${jour(d.expire_le)}</td><td>${jour(d.cree_le)}</td><td class="num">${pilote() && o?.statut !== "en_validation" ? btn("pieceRetirer", "Supprimer", { c: "s d", id: d.id }) : ""}</td></tr>`), "Aucune pièce déposée.")}</section>
  ${passes.length ? h`<section class="carte"><header><h2>Décisions précédentes</h2></header>${table(["Date", "Décision", "#Score", "Risque", "Décideur", "Motif"], passes.map(d => h`<tr><td>${jour(d.decide_le)}</td><td>${etat("statuts_dossier", d.statut)}</td><td class="num">${d.instantane.score.score}</td><td>${risque(d.instantane.score.bande)}</td><td>${d.decide_par_nom}</td><td>${d.commentaire}</td></tr>`), "")}</section>` : ""}`;
};

const tableHits = (l, avecTiers) => table([...(avecTiers ? ["Tiers"] : []), "Nom filtré", "Entrée de liste", "#Similarité", "État", ""], l.map(y => h`<tr>${avecTiers ? h`<td>${lienTiers(y.tiers_id, y.tiers, "filtrage")}</td>` : ""}<td>${y.sujet}</td><td><b>${y.nom}</b><small>${[y.liste, y.type, y.pays, y.naissance && "né(e) " + y.naissance].filter(Boolean).join(" · ")}</small>${y.motif ? h`<small>${y.motif}</small>` : ""}${y.alias ? h`<small>Alias : ${y.alias.slice(0, 200)}</small>` : ""}</td><td class="num">${Math.round(y.score)} %</td><td>${etat("statuts_hit", y.statut)}<small>${R.categories_liste[y.categorie]}</small>${y.justification ? h`<small>${y.traite_par} : ${y.justification}</small>` : ""}</td><td class="num">${editeur() && y.statut !== "obsolete" ? btn("qualifier", y.statut === "a_traiter" ? "Qualifier" : "Revoir", { c: "s", id: y.id }) : ""}</td></tr>`), "Aucune correspondance.");
O.filtrage = (x, t) => h`<section class="carte"><header><h2>Correspondances avec les listes</h2><span class="droite">${editeur() ? btn("filtrer", "Relancer le filtrage") : ""}</span><p>${t.filtre_le ? `Dernier filtrage : ${heure(t.filtre_le)}. Le tiers, ses alias et ses personnes liées sont filtrés à chaque modification et à chaque import de liste.` : "Filtrage non réalisé : aucune liste n'est chargée."}</p></header>${tableHits(x.hits)}</section>`;

const tableMentions = (l, avecTiers) => table([...(avecTiers ? ["Tiers"] : []), "Fait", "Mention", "Thème", "Gravité", "État", ""], l.map(m => h`<tr>${avecTiers ? h`<td>${lienTiers(m.tiers_id, m.tiers, "notoriete")}</td>` : ""}<td>${jour(m.date_fait)}</td><td><b>${m.titre}</b><small>${m.source} ${lienSur(m.url)}</small>${m.analyse ? h`<small>${m.analyse}</small>` : ""}</td><td>${R.themes[m.theme]}</td><td><span class="r ${{ mineure: "bleu", moderee: "modere", majeure: "eleve", critique: "critique" }[m.gravite]}">${R.gravites[m.gravite]}</span></td><td>${etat("statuts_mention", m.statut)}</td><td class="num">${editeur() && !avecTiers ? btn("mention", "Modifier", { c: "s", id: m.id }) : ""}</td></tr>`), "Aucune mention enregistrée.");
O.notoriete = (x, t, s) => h`<section class="carte"><header><h2>Mentions de presse et contentieux</h2><span class="droite tags">${editeur() ? h`<a class="btn" href="#/veille/${t.id}">${ic("search")}Rechercher en sources ouvertes</a>${btn("mention", "Ajouter une mention", { c: "p", i: "plus" })}` : ""}</span><p>Risque de notoriété : ${s.notoriete} sur 100. Une mention non vérifiée compte pour 60 %, un fait de plus de trois ans pour moitié.</p></header>${tableMentions(x.mentions)}</section>`;

const tableOps = (l, avecTiers) => table([...(avecTiers ? ["Tiers"] : []), "Date", "Contrepartie", "#Montant", "Signaux", "État", ""], l.map(o => h`<tr>${avecTiers ? h`<td>${lienTiers(o.tiers_id, o.tiers, "flux")}</td>` : ""}<td>${jour(o.date)}</td><td>${o.contrepartie}<small>${pays(o.pays)} · ${R.modes_paiement[o.mode]} · ${o.sens}</small>${o.motif ? h`<small>${o.motif}</small>` : ""}</td><td class="num">${nb(o.montant)} ${o.devise}</td><td>${o.signaux.map(z => h`<div>${R.signaux_flux[z]}</div>`)}</td><td>${etat("statuts_operation", o.statut)}${o.avis ? h`<small>${o.avis}</small>` : ""}</td><td class="num">${pilote() && o.statut !== "normale" ? btn("avis", "Rendre un avis", { c: "s", id: o.id }) : ""}</td></tr>`), "Aucune opération enregistrée.");
O.flux = x => h`<section class="carte"><header><h2>Opérations financières</h2><span class="droite tags">${editeur() ? h`${btn("opsImport", "Importer un CSV", { i: "upload" })}${btn("operation", "Ajouter une opération", { c: "p", i: "plus" })}` : ""}</span><p>Les signaux d'alerte aident l'analyste ; ils ne prouvent pas une infraction.</p></header>${tableOps(x.operations)}</section>`;

const tableAlertes = (l, avecTiers) => table(["Niveau", ...(avecTiers ? ["Tiers"] : []), "Alerte", "Statut", "Depuis le", ""], l.map(a => h`<tr><td>${niveau(a.niveau)}</td>${avecTiers ? h`<td>${lienTiers(a.tiers_id, a.tiers)}</td>` : ""}<td>${a.titre}<small>${a.categorie}</small>${a.commentaire ? h`<small>${a.traite_par} : ${a.commentaire}</small>` : ""}</td><td>${etat("statuts_alerte", a.statut)}</td><td>${jour(a.cree_le)}</td><td class="num">${editeur() && a.statut !== "cloture" ? btn("alerte", "Traiter", { c: "s", id: a.id }) : ""}</td></tr>`), "Aucune alerte.");
const tableActions = (l, avecTiers) => table([...(avecTiers ? ["Tiers"] : []), "Action", "Responsable", "Échéance", "État", ""], l.map(a => { const tard = a.statut === "ouverte" && a.echeance < new Date().toISOString().slice(0, 10); return h`<tr>${avecTiers ? h`<td>${lienTiers(a.tiers_id, a.tiers, "suivi")}</td>` : ""}<td>${a.titre}${a.cloture ? h`<small>${a.cloture}</small>` : ""}</td><td>${a.responsable}</td><td>${jour(a.echeance)}</td><td><span class="r ${a.statut === "close" ? "faible" : tard ? "eleve" : "bleu"}">${a.statut === "close" ? "Réalisée" : tard ? "En retard" : "Ouverte"}</span></td><td class="num">${editeur() && a.statut === "ouverte" ? btn("actionClore", "Clore", { c: "s", id: a.id }) : ""}</td></tr>`; }), "Aucune action.");
O.suivi = x => h`<section class="carte"><header><h2>Alertes</h2></header>${tableAlertes(x.alertes)}</section><section class="carte"><header><h2>Plan d'action</h2><span class="droite">${editeur() ? btn("action", "Ajouter une action", { i: "plus" }) : ""}</span></header>${tableActions(x.actions)}</section>`;
const LIB = { nom: "nom", motif: "motif", commentaire: "commentaire", justification: "justification", texte: "", statut: "statut", score: "score", titre: "titre", sujet: "nom filtré", entree: "entrée", liste: "liste", question: "question", reponse: "réponse", synthese: "synthèse", requete: "recherche", sha256: "empreinte", changements: "champs modifiés" };
const detail = d => Object.entries(JSON.parse(d)).filter(([, v]) => v !== "" && v != null).map(([k, v]) => `${LIB[k] ?? k}${LIB[k] === "" ? "" : " : "}${k === "changements" ? Object.keys(v).join(", ") : typeof v === "object" ? JSON.stringify(v) : v === true ? "oui" : v === false ? "non" : v}`).join(" · ").slice(0, 400);
O.historique = x => h`<section class="carte"><header><h2>Historique des interactions et validations</h2><span class="droite">${editeur() ? btn("note", "Ajouter une note", { i: "plus" }) : ""}</span></header>${table(["Date", "Auteur", "Action", "Détail"], x.journal.map(j => h`<tr><td class="mono petit">${heure(j.quand)}</td><td>${j.qui}</td><td>${j.action}</td><td class="petit">${detail(j.detail)}</td></tr>`), "")}</section>
  ${peut("admin") ? h`<section class="carte"><header><h2>Suppression définitive</h2></header><p class="doux">Supprime le dossier, ses pièces et ses alertes. Le journal d'audit conserve la trace des actions.</p><p style="margin-top:12px">${btn("tiersSupprimer", "Supprimer ce tiers", { c: "d", i: "trash-2" })}</p></section>` : ""}`;

P.dossiers = async () => {
  const [d, hits] = await Promise.all([api("GET", "/tableau"), api("GET", "/hits")]);
  page = { ...d, hits };
  const l = d.tiers.filter(t => t.dossier).sort((a, b) => (b.dossier === "en_validation") - (a.dossier === "en_validation") || b.score - a.score);
  return h`${titre("Due diligence", "Dossiers en cours et correspondances de filtrage à qualifier")}
  <section class="carte"><header><h2>Dossiers ouverts</h2></header>${table(["Tiers", "Étape", "#Score", "Risque", "Responsable", ""], l.map(t => h`<tr><td>${lienTiers(t.id, t.nom, "dossier")}</td><td>${etat("statuts_dossier", t.dossier)}</td><td class="num">${t.score}</td><td>${risque(t.bande)}</td><td>${t.responsable}</td><td class="num"><a href="#/tiers/${t.id}/dossier">${t.dossier === "en_validation" && decideur() ? "Valider" : "Ouvrir"}</a></td></tr>`), "Aucun dossier ouvert.")}</section>
  <section class="carte"><header><h2>Filtrage à qualifier</h2></header>${tableHits(hits, true)}</section>`;
};

P.alertes = async () => {
  const l = await api("GET", "/alertes"); page = { alertes: l };
  await compteurs();
  const f = F.alertes, noms = [...new Map(l.map(a => [a.tiers_id, a.tiers]))];
  const v = l.filter(a => (!f.tiers || a.tiers_id === +f.tiers) && (!f.niveau || a.niveau === +f.niveau) && (!f.statut || (f.statut === "ouvertes" ? a.statut !== "cloture" : a.statut === f.statut)));
  return h`${titre("Centre d'alertes", "Les alertes sont recalculées à chaque affichage. Délais de traitement : 1 jour (critique), 3 jours (élevée), 10 jours (modérée), 30 jours (informative).", exp("alertes"))}
  <form class="filtres" data-filtre="alertes">${choix("Tiers", "tiers", noms, { vide: "Tous", v: f.tiers })}${choix("Niveau", "niveau", R.niveaux_alerte, { vide: "Tous", v: f.niveau })}${choix("Statut", "statut", { ouvertes: "Ouvertes", ...R.statuts_alerte }, { vide: "Tous", v: f.statut })}</form><section class="carte">${tableAlertes(v, true)}</section>`;
};

let osint = null;
P.veille = async id => {
  const [d, m] = await Promise.all([api("GET", "/tableau"), api("GET", "/mentions")]);
  const t = d.tiers.find(y => y.id === +id);
  if (osint && osint.id !== (t?.id || null)) osint = null;
  page = { ...d, cible: t };
  return h`${titre("OSINT et veille", "Recherche en sources ouvertes et suivi de la notoriété des tiers")}
  ${editeur() ? h`<section class="carte"><header><h2>${t ? `Recherche pour ${t.nom}` : "Recherche libre"}</h2><p>Le nom saisi est transmis à GDELT, Wikipédia, GLEIF, l'annuaire des entreprises français et Internet Archive. La recherche est tracée au journal.</p></header>
    <form id="osint" class="filtres"><label class="long">Personne, entreprise ou nom de domaine<input name="q" required minlength="2" maxlength="200" value="${osint?.q || t?.nom || ""}"></label><button class="btn p">${ic("search")}Rechercher</button></form>
    ${osint ? osint.r.map(z => h`<h3 style="margin:20px 0 4px">${z.source}</h3>${!z.ok ? h`<p class="doux">Source indisponible pour le moment.</p>` : !z.resultats.length ? h`<p class="doux">Aucun résultat.</p>` : z.resultats.map(y => { const i = osint.plat.indexOf(y); return h`<div class="ligne"><div><b>${y.titre}</b><span class="droite">${t ? btn("osintMention", "Classer en mention", { c: "s", id: i }) : ""}</span></div><p class="petit doux">${jour(y.date)} ${y.extrait} ${lienSur(y.url)}</p></div>`; })}`) : ""}</section>` : ""}
  <section class="carte"><header><h2>Mentions suivies</h2></header>${tableMentions(m, true)}</section>`;
};

P.flux = async () => { page = { operations: await api("GET", "/operations") }; const l = page.operations; return h`${titre("Flux financiers", "Signaux de blanchiment et de financement illicite sur les opérations déclarées. L'ajout se fait depuis la fiche du tiers.")}<section class="carte"><header><h2>Opérations avec signaux</h2></header>${tableOps(l.filter(o => o.statut !== "normale"), true)}</section><section class="carte"><header><h2>Opérations sans signal</h2></header>${tableOps(l.filter(o => o.statut === "normale"), true)}</section>`; };

P.cartographie = async () => {
  const d = page = await api("GET", "/tableau"), l = d.tiers.filter(t => !["refuse", "sorti"].includes(t.statut)), bs = Object.keys(R.bandes);
  const croise = (cle, dico) => table([cle === "secteur" ? "Secteur" : "Relation", ...bs.map(b => "#" + R.bandes[b]), "#Score moyen"], Object.keys(R[dico]).map(k => [k, l.filter(t => t[cle] === k)]).filter(([, g]) => g.length).map(([k, g]) => { const m = Math.round(g.reduce((a, t) => a + t.score, 0) / g.length); return { m, x: h`<tr><td>${R[dico][k]}</td>${bs.map(b => h`<td class="num">${g.filter(t => t.bande === b).length || ""}</td>`)}<td class="num"><span class="r ${bande(m)}">${m}</span></td></tr>` }; }).sort((a, b) => b.m - a.m).map(r => r.x), "Aucun tiers suivi.");
  return h`${titre("Cartographie des risques", `${l.length} tiers suivis`)}<div class="grille"><section class="carte c5">${zones(l)}</section><section class="carte c7"><header><h2>Par secteur</h2></header>${croise("secteur", "secteurs")}</section><section class="carte c7"><header><h2>Par type de relation</h2></header>${croise("relation", "relations")}</section>
  <section class="carte c5"><header><h2>Liens entre tiers</h2><p>Personnes portant le même nom dans plusieurs dossiers. Un homonyme reste possible.</p></header>${d.liens.length ? d.liens.map(x => h`<div class="ligne"><div><b>${x.nom}</b></div><p class="petit">${x.tiers.map((y, i) => h`${i ? ", " : ""}${lienTiers(y.tiers_id, y.tiers)}`)}</p></div>`) : vide("Aucun lien détecté.")}</section></div>`;
};

P.actions = async () => { page = { actions: await api("GET", "/actions") }; return h`${titre("Plan d'action", "Conditions d'approbation et mesures correctives", exp("actions"))}<section class="carte">${tableActions(page.actions, true)}</section>`; };
P.rapports = async () => { const d = page = await api("GET", "/tableau"); return h`${titre("Rapports", "Les rapports s'impriment ou s'enregistrent en PDF depuis le navigateur.")}
  <div class="grille"><section class="carte c6"><header><h2>Synthèse du portefeuille</h2><p>Indicateurs, tiers exposés, alertes et plan d'action, pour la Direction.</p></header><a class="btn p" href="#/synthese">Ouvrir</a></section><section class="carte c6"><header><h2>Registres</h2><p>Fichiers CSV pour tableur.</p></header><div class="tags">${exp("tiers", "Tiers")}${exp("alertes", "Alertes")}${exp("actions", "Actions")}${exp("zones", "Zones africaines")}${pilote() ? exp("journal", "Journal") : ""}</div></section>
  <section class="carte c12"><header><h2>Rapports de due diligence</h2></header>${table(["Tiers", "Statut", "Risque", ""], d.tiers.map(t => h`<tr><td>${t.nom}</td><td>${etat("statuts_tiers", t.statut)}</td><td>${risque(t.bande)}</td><td class="num"><a href="#/rapport/${t.id}">Ouvrir le rapport</a></td></tr>`), "Aucun tiers enregistré.")}</section></div>`; };
const imprimer = () => btn("imprimer", "Imprimer ou enregistrer en PDF", { c: "p", i: "printer" });
P.synthese = async () => {
  const [d, a] = await Promise.all([api("GET", "/tableau"), api("GET", "/actions")]); page = d; const l = d.tiers.filter(t => !["refuse", "sorti"].includes(t.statut));
  return h`${titre("Synthèse du portefeuille de tiers", `Établie le ${jour(new Date().toISOString())} par ${S.utilisateur.nom}. Confidentiel.`, imprimer())}<section class="carte rapport">
  <dl class="faits">${[["Tiers suivis", d.suivis], ["Score moyen", nb(d.score_moyen)], ["Risque critique", d.critiques], ["Surveillance renforcée", d.surveillance], ["Alertes ouvertes", d.alertes_ouvertes], ["Alertes traitées à temps", d.taux_alertes == null ? "n. d." : d.taux_alertes + " %"], ["Délai moyen de décision", d.delai_moyen == null ? "n. d." : nb(d.delai_moyen) + " jours ouvrés"], ["Dossiers en attente", d.dossiers.en_cours + d.dossiers.en_validation], ["Dossiers approuvés", d.dossiers.approuve + d.dossiers.approuve_conditions], ["Dossiers refusés", d.dossiers.refuse], ["Actions ouvertes", d.actions.ouvertes], ["Actions réalisées", d.actions.closes]].map(([x, y]) => h`<div><dt>${x}</dt><dd>${y}</dd></div>`)}</dl>
  <h2>Répartition par niveau de risque</h2>${table(["Niveau", "#Tiers", "Conduite à tenir"], Object.keys(R.bandes).reverse().map(b => h`<tr><td>${risque(b)}</td><td class="num">${l.filter(t => t.bande === b).length}</td><td>${R.recommandations[b]}</td></tr>`), "")}
  <h2>Tiers en risque élevé ou critique</h2>${tableTiers(l.filter(t => ["eleve", "critique"].includes(t.bande)).sort((x, y) => y.score - x.score))}
  <h2>Principales alertes ouvertes</h2>${table(["Niveau", "Tiers", "Alerte"], d.alertes.map(x => h`<tr><td>${niveau(x.niveau)}</td><td>${x.tiers}</td><td>${x.titre}</td></tr>`), "Aucune alerte ouverte.")}
  <h2>Actions ouvertes</h2>${table(["Tiers", "Action", "Responsable", "Échéance"], a.filter(x => x.statut === "ouverte").map(x => h`<tr><td>${x.tiers}</td><td>${x.titre}</td><td>${x.responsable}</td><td>${jour(x.echeance)}</td></tr>`), "Aucune action ouverte.")}</section>`;
};
P.rapport = async id => {
  const x = page = await api("GET", "/tiers/" + Number(id)), t = x.tiers, s = x.score, d = x.dossiers.find(y => y.decide_le), c = d || x.dossiers[0]; page.seuils = x.modele.seuils;
  return h`${titre(`Rapport de due diligence : ${t.nom}`, `Établi le ${jour(new Date().toISOString())} par ${S.utilisateur.nom}. Confidentiel.`, h`<a class="btn" href="#/tiers/${t.id}">Retour à la fiche</a>${imprimer()}`)}<section class="carte rapport">
  <p class="avis ${s.bande}"><b>${risque(s.bande)}, score ${s.score} sur 100.</b> ${x.recommandation}</p>
  ${x.listes_demo ? h`<p class="avis modere" style="margin-top:10px">Ce rapport s'appuie sur une liste de test fictive : il n'a pas de valeur probante.</p>` : ""}
  <h2>Décision</h2>${d ? h`<p>${R.statuts_dossier[d.statut]} le ${jour(d.decide_le)} par ${d.decide_par_nom}, au score de ${d.instantane.score.score}. ${d.commentaire}</p><p class="doux">Synthèse de l'analyste (${d.soumis_par_nom}) : ${d.synthese}</p>` : h`<p>Aucune décision rendue : document de travail.</p>`}
  <h2>Identification</h2><dl class="faits">${[["Type", R.types[t.type]], ["Forme juridique", t.forme], ["Immatriculation", t.immatriculation], ["Pays", pays(t.pays)], ["Pays d'opération", t.pays_operation.map(pays).join(", ")], ["Secteur", R.secteurs[t.secteur]], ["Relation", R.relations[t.relation]], ["Statut", R.statuts_tiers[t.statut]], ["Prochaine revue", jour(t.prochaine_revue)]].map(([a, b]) => h`<div><dt>${a}</dt><dd>${b || "Non renseigné"}</dd></div>`)}</dl>
  <h2>Dirigeants et bénéficiaires effectifs</h2>${table(["Nom", "Rôle", "Pays", "#Part", "PPE"], x.personnes.map(p => h`<tr><td>${p.nom}</td><td>${ROLES_P[p.role]}</td><td>${pays(p.pays)}</td><td class="num">${p.part == null ? "" : nb(p.part) + " %"}</td><td>${p.ppe ? "Oui" : "Non déclarée"}</td></tr>`), "Aucune personne identifiée.")}
  <h2>Analyse du risque actuel</h2>${blocScore(s)}
  <h2>Filtrage</h2><p class="doux">${t.filtre_le ? "Dernier filtrage : " + heure(t.filtre_le) : "Non réalisé"}</p>${table(["Nom filtré", "Entrée", "#Similarité", "Conclusion", "Justification"], x.hits.filter(y => y.statut !== "obsolete").map(y => h`<tr><td>${y.sujet}</td><td>${y.nom}<small>${y.liste}</small></td><td class="num">${Math.round(y.score)} %</td><td>${R.statuts_hit[y.statut]}</td><td>${y.justification}</td></tr>`), "Aucune correspondance.")}
  <h2>Notoriété</h2>${table(["Fait", "Mention", "Gravité", "État", "Analyse"], x.mentions.map(m => h`<tr><td>${jour(m.date_fait)}</td><td>${m.titre}<small>${m.source} ${m.url}</small></td><td>${R.gravites[m.gravite]}</td><td>${R.statuts_mention[m.statut]}</td><td>${m.analyse}</td></tr>`), "Aucune mention enregistrée.")}
  <h2>Flux financiers</h2>${table(["Date", "Contrepartie", "#Montant", "Signaux", "Conclusion"], x.operations.filter(o => o.statut !== "normale").map(o => h`<tr><td>${jour(o.date)}</td><td>${o.contrepartie}</td><td class="num">${nb(o.montant)} ${o.devise}</td><td>${o.signaux.map(z => R.signaux_flux[z]).join(", ")}</td><td>${R.statuts_operation[o.statut]}<small>${o.avis}</small></td></tr>`), `${x.operations.length} opération(s) analysée(s), aucune ne présente de signal retenu.`)}
  <h2>Questionnaire</h2>${table(["Question", "Réponse", "Commentaire"], c ? Object.values(c.reponses).filter(r => R.questions[r.question]).map(r => h`<tr><td>${R.questions[r.question].texte}</td><td>${R.reponses[r.reponse]}</td><td>${r.commentaire}</td></tr>`) : [], "Aucune réponse.")}
  <h2>Pièces</h2>${table(["Pièce", "Fichier", "Déposée le", "Empreinte SHA-256"], x.documents.map(y => h`<tr><td>${R.pieces[y.piece]}</td><td>${y.nom}</td><td>${jour(y.cree_le)}</td><td class="mono petit" style="overflow-wrap:anywhere">${y.sha256}</td></tr>`), "Aucune pièce.")}
  <h2>Plan d'action</h2>${table(["Action", "Responsable", "Échéance", "État"], x.actions.map(a => h`<tr><td>${a.titre}</td><td>${a.responsable}</td><td>${jour(a.echeance)}</td><td>${a.statut === "close" ? "Réalisée" : "Ouverte"}</td></tr>`), "Aucune action.")}</section>`;
};

P.referentiel = async () => { const d = page = await api("GET", "/listes"); return h`${titre("Référentiel", "Listes de filtrage et risque pays")}
  <section class="carte"><header><h2>Listes de filtrage</h2><span class="droite tags">${peut("admin") ? btn("seuil", `Seuil de similarité : ${d.seuil} %`) : ""}${pilote() ? btn("liste", "Importer une liste", { c: "p", i: "upload" }) : ""}</span><p>Formats acceptés : OpenSanctions (targets.simple.csv), OFAC (SDN.CSV, sans les alias publiés à part) ou tout CSV avec une colonne « nom ». Réimporter une liste du même nom la remplace et relance le filtrage de tous les tiers.</p></header>${table(["Liste", "Catégorie", "#Entrées", "Importée le", ""], d.listes.map(l => h`<tr><td>${l.nom}${l.demo ? h`<small>Liste de test fictive</small>` : ""}</td><td>${R.categories_liste[l.categorie]}</td><td class="num">${nb(l.nb)}</td><td>${heure(l.importe_le)}</td><td class="num">${pilote() ? btn("listeSupprimer", "Supprimer", { c: "s d", id: l.id }) : ""}</td></tr>`), "Aucune liste chargée. Le filtrage est inactif et aucun dossier ne peut être soumis.")}</section>
  <section class="carte"><header><h2>Risque pays</h2><span class="droite">${pilote() ? btn("pays", "Noter un pays", { i: "plus" }) : ""}</span><p>Un pays absent de cette table reçoit la note ${R.note_pays_defaut}. Appuyez-vous sur les listes du GAFI, de l'Union européenne ou de Transparency International, et mettez-les à jour.</p></header>${table(["Pays", "#Note", "Source", "Mise à jour", ""], d.pays.map(p => h`<tr><td>${pays(p.code)}</td><td class="num">${p.note}</td><td>${p.source}</td><td>${jour(p.maj_le)}</td><td class="num">${pilote() ? btn("pays", "Modifier", { c: "s", v: p.code }) : ""}</td></tr>`), "")}</section>`; };

const NOMS_POIDS = { pays: "Exposition géographique", public: "Exposition publique et PPE", relation: "Nature de la relation", secteur: "Secteur d'activité", structure: "Transparence de la structure", enjeu: "Sensibilité de la relation" };
P.scoring = async () => { const d = page = await api("GET", "/listes"), m = d.modele, a = pilote() ? "" : "disabled";
  return h`${titre("Modèle de scoring", "Poids des facteurs et seuils de classement. Toute modification recalcule le portefeuille ; les décisions passées gardent leur score d'origine.")}
  <form id="modele" class="grille"><section class="carte c7"><header><h2>Poids des facteurs</h2><b class="droite mono" id="total"></b></header>${Object.entries(m.poids).map(([k, v]) => h`<div class="ligne"><div><label for="p-${k}" style="font-size:13px;color:inherit">${NOMS_POIDS[k]}</label><output class="droite mono">${v} %</output></div><input id="p-${k}" type="range" min="0" max="50" name="${k}" data-g="poids" value="${v}" ${a}></div>`)}</section>
  <section class="carte c5"><header><h2>Seuils de classement</h2></header>${Object.entries(m.seuils).map(([k, v]) => h`<div class="ligne ${k}"><div><label for="s-${k}" style="font-size:13px"><span class="r">${R.bandes[k]} à partir de</span></label><output class="droite mono">${v}</output></div><input id="s-${k}" type="range" min="1" max="100" name="${k}" data-g="seuils" value="${v}" ${a}></div>`)}
  ${pilote() ? h`<p style="margin-top:16px"><button class="btn p">Enregistrer le modèle</button></p><p class="erreur" role="alert"></p>` : ""}</section></form>
  <section class="carte"><header><h2>Méthode de calcul</h2></header><p>1. Le risque inhérent est la somme des notes de chaque facteur multipliées par leur poids.<br>2. Le questionnaire réduit ce risque de 40 % au plus. Une question sans réponse compte comme une absence de contrôle.<br>3. Les mentions négatives augmentent le score, sans jamais dépasser 100.<br>4. Certains faits imposent un minimum : sanction confirmée (100), pays au risque maximal ou mention critique confirmée (seuil critique), PPE ou opération suspecte (seuil élevé).<br>5. Le niveau de vigilance dépend du risque avant contrôles : de bonnes réponses ne réduisent pas les vérifications exigées.</p></section>`; };

const fj = { qui: "", du: "", au: "", q: "" };
P.journal = async () => { const d = page = await api("GET", "/journal?" + new URLSearchParams(fj)); return h`${titre("Journal d'audit", "Créations, modifications, consultations, téléchargements et décisions", exp("journal"))}
  ${d.controle.integre ? h`<p class="avis faible">Journal intègre : ${nb(d.controle.verifiees)} entrées vérifiées par chaînage d'empreintes.</p>` : h`<p class="avis critique">Journal altéré : l'entrée n° ${d.controle.entree} ne correspond plus à son empreinte.</p>`}
  ${d.chiffrement ? "" : h`<p class="avis modere">Les pièces déposées ne sont pas chiffrées sur le disque. Définissez la variable DD_CLE_DOCUMENTS (voir le README).</p>`}
  <form class="filtres" data-filtre="journal">${choix("Utilisateur", "qui", d.auteurs.map(a => [a, a]), { vide: "Tous", v: fj.qui })}<label>Du<input type="date" name="du" value="${fj.du}"></label><label>Au<input type="date" name="au" value="${fj.au}"></label><label class="long">Action<input name="q" value="${fj.q}" placeholder="Suppression, décision, connexion"></label></form>
  <section class="carte">${table(["Date", "Utilisateur", "Action", "Tiers", "Détail"], d.lignes.map(j => h`<tr><td class="mono petit">${heure(j.quand)}</td><td>${j.qui}</td><td>${j.action}</td><td>${j.tiers ? lienTiers(j.tiers_id, j.tiers) : j.tiers_id ? `n° ${j.tiers_id} (supprimé)` : ""}</td><td class="petit">${detail(j.detail)}</td></tr>`), "Aucune entrée.")}</section>`; };

P.admin = async () => { page = { gens: await api("GET", "/utilisateurs") }; return h`${titre("Utilisateurs", "", btn("utilisateur", "Nouvel utilisateur", { c: "p", i: "plus" }))}<section class="carte">${table(["Nom", "Rôle", "Double authentification", "État", ""], page.gens.map(u => h`<tr><td>${u.nom}<small>${u.email}</small></td><td>${R.roles[u.role]}</td><td>${u.totp_actif ? "Active" : "Inactive"}</td><td><span class="r ${u.actif ? "faible" : ""}">${u.actif ? "Actif" : "Désactivé"}</span></td><td class="num">${btn("utilisateur", "Modifier", { c: "s", id: u.id })}</td></tr>`), "")}</section>
  <section class="carte"><header><h2>Droits par rôle</h2></header>${table(["Rôle", "Peut"], [["lecteur", "Consulter les dossiers et exporter les registres."], ["analyste", "Instruire les dossiers, qualifier le filtrage, suivre alertes et actions."], ["valideur", "Rendre les décisions, clôturer les alertes graves, gérer listes, pays et scoring."], ["direction", "Même droits que le valideur, et seule à pouvoir approuver un risque critique."], ["admin", "Gérer les comptes et le référentiel, supprimer un tiers. Ne rend pas de décision."]].map(([r, t]) => h`<tr><td>${R.roles[r]}</td><td>${t}</td></tr>`), "")}</section>`; };
P.compte = async () => { page = {}; return h`${titre("Mon compte", S.utilisateur.email)}<div class="grille"><section class="carte c6"><header><h2>Mot de passe</h2></header>${btn("mdp", "Changer le mot de passe")}</section><section class="carte c6"><header><h2>Double authentification</h2><p>Un code à usage unique est demandé à chaque connexion.</p></header>${S.utilisateur.totp_actif ? h`<span class="r faible">Active</span>` : btn("mfa", "Activer", { c: "p" })}</section></div>`; };
P.recherche = async q => { q = decodeURIComponent(q || ""); if (q.length < 2) return titre("Recherche", "Saisissez au moins deux caractères."); const d = page = await api("GET", "/recherche?q=" + encodeURIComponent(q)); return h`${titre(`Recherche : ${q}`)}${[["tiers", "Tiers et personnes liées", "synthese"], ["alertes", "Alertes", "suivi"], ["mentions", "Mentions", "notoriete"]].map(([k, l, o]) => h`<section class="carte"><header><h2>${l}</h2></header>${d[k].length ? d[k].map(x => h`<div class="ligne"><div>${lienTiers(x.tiers_id, x.titre, o)}<span class="doux petit">${x.detail}</span></div></div>`) : vide("Aucun résultat.")}</section>`)}`; };

/* ---------- actions ---------- */
const formTiers = (t = {}) => h`${champ("Nom ou raison sociale", "nom", { v: t.nom, requis: 1, large: 1 })}${choix("Type", "type", R.types, { v: t.type || "entreprise" })}${champ("Forme juridique", "forme", { v: t.forme })}${champ("Immatriculation (RCCM, NINEA…)", "immatriculation", { v: t.immatriculation })}${champ("Autres noms, séparés par ;", "alias", { v: t.alias })}
  ${choix("Pays d'immatriculation", "pays", listePays(), { v: t.pays || "SN" })}${choix("Relation avec la Structure", "relation", R.relations, { v: t.relation, requis: 1, vide: "Choisir" })}${choix("Secteur", "secteur", R.secteurs, { v: t.secteur, requis: 1, vide: "Choisir" })}${choix("Structure juridique", "structure", R.structures, { v: t.structure, requis: 1, vide: "Choisir" })}${choix("Contact avec des agents publics", "exposition_publique", R.expositions, { v: t.exposition_publique, requis: 1, vide: "Choisir" })}${choix("Sensibilité et enjeu financier", "enjeu", R.enjeux, { v: t.enjeu, requis: 1, vide: "Choisir" })}
  ${choix("Autres pays d'opération (Ctrl ou ⌘ pour en choisir plusieurs)", "pays_operation", listePays(), { v: t.pays_operation, multiple: 1, large: 1 })}${choix("Responsable du dossier", "responsable_id", S.equipe.map(u => [u.id, u.nom]), { v: t.responsable_id ?? S.utilisateur.id, large: 1 })}${champ("Objet de la relation", "description", { v: t.description, type: "long", large: 1 })}`;
const nTiers = d => ({ ...d, responsable_id: d.responsable_id ? +d.responsable_id : null });
const formMention = (m = {}) => h`${champ("Titre", "titre", { v: m.titre, requis: 1, large: 1 })}${champ("Source", "source", { v: m.source, requis: 1 })}${champ("Date des faits ou de publication", "date_fait", { v: m.date_fait, type: "date", requis: 1 })}${champ("Lien", "url", { v: m.url, type: "url", large: 1 })}${choix("Thème", "theme", R.themes, { v: m.theme })}${choix("Gravité", "gravite", R.gravites, { v: m.gravite || "moderee" })}${choix("État", "statut", R.statuts_mention, { v: m.statut || "a_verifier" })}${champ("Analyse", "analyse", { v: m.analyse, type: "long", large: 1 })}`;
const T = () => page.tiers.id;
const motif = (l = "Motif", n = "motif") => champ(l, n, { type: "long", requis: 1, large: 1 });
const envoi = async (url, f) => { if (!f) throw new Error("Choisissez un fichier."); return api("POST", url, f, true); };

const A = {
  menu: () => $(".nav").classList.toggle("ouvert"),
  sortir: async () => { await api("POST", "/deconnexion"); S = null; entree(); },
  imprimer: () => print(),
  zone: (id, v) => { zone = v; afficher(true); },
  zonesExport: () => { const d = dialogue("Exporter plusieurs zones", h`<div class="large tags">${Object.keys(R.zones).map(z => coche(z, z, multi.size ? multi.has(z) : true))}</div>`, async f => { multi = new Set(Object.keys(f).filter(z => f[z])); if (!multi.size) throw new Error("Choisissez au moins une zone."); const a = document.createElement("a"); a.href = "/api/exports/zones?zones=" + [...multi].join(","); a.download = ""; document.body.append(a); a.click(); a.remove(); }, "Exporter en CSV"); return d; },
  tiersNouveau: () => dialogue("Nouveau tiers", formTiers(), async d => { const r = await api("POST", "/tiers", nTiers(d)); location.hash = `#/tiers/${r.id}/synthese`; }, "Créer le tiers"),
  tiersModifier: () => dialogue("Modifier le tiers", formTiers(page.tiers), d => api("PUT", "/tiers/" + T(), nTiers(d))),
  tiersSupprimer: () => dialogue(`Supprimer définitivement ${page.tiers.nom} ?`, motif(), async d => { await api("DELETE", "/tiers/" + T(), d); location.hash = "#/tiers"; }, "Supprimer"),
  statut: () => dialogue("Changer le statut", h`${choix("Statut", "statut", { actif: "Autorisé", suspendu: "Suspendu", sorti: "Relation terminée" }, { v: page.tiers.statut })}<div style="align-self:end">${coche("Surveillance renforcée", "surveillance", page.tiers.surveillance)}</div>${motif()}`, d => api("POST", `/tiers/${T()}/statut`, d)),
  personne: id => { const p = page.personnes.find(y => y.id === +id) || {}; dialogue(id ? "Modifier la personne" : "Ajouter une personne", h`${champ("Nom complet", "nom", { v: p.nom, requis: 1, large: 1 })}${choix("Rôle", "role", ROLES_P, { v: p.role })}${choix("Pays", "pays", listePays(), { v: p.pays, vide: "Non précisé" })}${champ("Date de naissance", "naissance", { v: p.naissance, type: "date" })}${champ("Part détenue (%)", "part", { v: p.part, type: "number", a: 'min="0" max="100" step="any"' })}<div class="large">${coche("Personne politiquement exposée", "ppe", p.ppe)}</div>`, d => api(id ? "PUT" : "POST", `/tiers/${T()}/personnes${id ? "/" + id : ""}`, { ...d, naissance: d.naissance || null, part: d.part === "" ? null : +d.part })); },
  personneRetirer: id => dialogue("Retirer cette personne ?", h`<p class="large">${page.personnes.find(p => p.id === +id).nom} ne sera plus filtrée. Le retrait reste visible au journal.</p>`, () => api("DELETE", `/tiers/${T()}/personnes/${id}`), "Retirer"),
  dossierOuvrir: async () => { await api("POST", `/tiers/${T()}/dossiers`); afficher(true); },
  piece: (id, v) => dialogue("Déposer une pièce", h`${choix("Type de pièce", "piece", R.pieces, { v })}${choix("Sensibilité", "sensibilite", R.sensibilites, { v: v === "identite" ? "confidentiel" : "standard" })}<label class="large">Fichier (20 Mo maximum)<input type="file" name="f" required></label>${champ("Expire le (facultatif)", "expire_le", { type: "date" })}`, d => { const q = new URLSearchParams({ nom: d.f?.name || "", piece: d.piece, sensibilite: d.sensibilite }); if (d.expire_le) q.set("expire_le", d.expire_le); return envoi(`/tiers/${T()}/documents?${q}`, d.f); }, "Déposer"),
  pieceRetirer: id => dialogue("Supprimer cette pièce ?", h`<p class="large">Le fichier sera effacé. Son empreinte reste au journal.</p>`, () => api("DELETE", `/tiers/${T()}/documents/${id}`), "Supprimer"),
  dispense: (id, v) => dialogue("Dispenser de cette pièce", h`<p class="large">${R.pieces[v]}. Laissez vide pour retirer la dispense.</p>${champ("Motif", "motif", { type: "long", large: 1, v: page.ouvert.dispenses[v] })}`, d => api("PUT", `/tiers/${T()}/dispenses/${v}`, d)),
  soumettre: () => dialogue("Soumettre pour validation", h`<p class="large">Le dossier sera verrouillé jusqu'à la décision, prise par une autre personne.</p>${motif("Synthèse et recommandation", "synthese")}`, d => api("POST", `/tiers/${T()}/soumettre`, d), "Soumettre"),
  decider: () => {
    const s = page.score_dossier;
    const d = dialogue("Rendre une décision", h`<p class="large">${risque(s.bande)}, score ${s.score}. ${R.recommandations[s.bande]}</p>${choix("Décision", "decision", { approuve: "Valider la relation", approuve_conditions: "Valider sous conditions", complement: "Demander un complément", refuse: "Refuser la relation" }, {})}<div style="align-self:end">${coche("Surveillance renforcée (revue à 3 mois)", "surveillance")}</div>
      <fieldset class="large" id="cond" hidden style="border:1px solid var(--trait);border-radius:9px"><legend class="petit doux">Une condition par ligne : action ; responsable ; échéance (AAAA-MM-JJ)</legend><textarea name="lignes" aria-label="Conditions" placeholder="Fournir les comptes 2025 ; Direction financière ; 2027-03-31"></textarea></fieldset>${motif("Motif de la décision", "commentaire")}`, async f => {
      const conditions = f.decision !== "approuve_conditions" ? [] : f.lignes.split("\n").filter(l => l.trim()).map(l => { const [titre, responsable, echeance] = l.split(";").map(z => z.trim()); if (!titre || !responsable || !/^\d{4}-\d\d-\d\d$/.test(echeance || "")) throw new Error(`Condition incomplète : « ${l.trim()} ».`); return { titre, responsable, echeance }; });
      await api("POST", `/tiers/${T()}/decision`, { decision: f.decision, commentaire: f.commentaire, surveillance: f.surveillance, conditions });
    }, "Confirmer la décision");
    $("[name=decision]", d).onchange = e => { $("#cond", d).hidden = e.target.value !== "approuve_conditions"; };
  },
  filtrer: async () => { const r = await api("POST", `/tiers/${T()}/filtrer`); annoncer(r.nouvelles ? `${r.nouvelles} nouvelle(s) correspondance(s).` : "Filtrage terminé, rien de nouveau."); afficher(true); },
  qualifier: id => { const y = page.hits.find(z => z.id === +id); dialogue("Qualifier la correspondance", h`<div class="large"><p><b>${y.sujet}</b> et <b>${y.nom}</b> (${Math.round(y.score)} % de similarité)</p><p class="doux petit">${[y.liste, y.pays, y.naissance, y.motif].filter(Boolean).join(" · ")}</p></div>${choix("Conclusion", "statut", { faux_positif: "Faux positif : ce n'est pas la même entité", confirme: "Confirmée : c'est la même entité" }, { large: 1 })}${motif("Justification (date de naissance, pays, identifiant…)", "justification")}`, d => api("PUT", "/hits/" + id, d)); },
  mention: id => { const m = page.mentions.find(y => y.id === +id); dialogue(id ? "Modifier la mention" : "Ajouter une mention", formMention(m), d => api(id ? "PUT" : "POST", `/tiers/${T()}/mentions${id ? "/" + id : ""}`, d)); },
  osintMention: id => { const y = osint.plat[id], t = page.cible; dialogue(`Classer en mention pour ${t.nom}`, formMention({ titre: y.titre.slice(0, 300), source: y.source, url: y.url, date_fait: y.date }), d => api("POST", `/tiers/${t.id}/mentions`, d)); },
  operation: () => dialogue("Ajouter une opération", h`${champ("Date", "date", { type: "date", requis: 1 })}${choix("Sens", "sens", { entrant: "Entrant", sortant: "Sortant" })}${champ("Montant", "montant", { type: "number", requis: 1, a: 'min="0.01" step="any"' })}${champ("Devise", "devise", { v: "XOF", requis: 1, a: 'maxlength="5"' })}${champ("Contrepartie", "contrepartie", { requis: 1 })}${choix("Pays de la contrepartie", "pays", listePays(), { v: page.tiers.pays })}${choix("Mode de paiement", "mode", R.modes_paiement)}<div style="align-self:end">${coche("Justificatif disponible", "justificatif")}</div>${champ("Motif économique", "motif", { type: "long", large: 1 })}`, d => api("POST", `/tiers/${T()}/operations`, { ...d, montant: +d.montant, devise: d.devise.toUpperCase() })),
  opsImport: () => dialogue("Importer des opérations", h`<p class="large">Colonnes attendues : <span class="mono petit">date; sens; montant; devise; contrepartie; pays; mode; motif; justificatif</span>. Dates AAAA-MM-JJ, pays en code à deux lettres, sens « entrant » ou « sortant », mode « virement », « cheque », « mobile », « especes » ou « crypto ».</p><label class="large">Fichier CSV<input type="file" name="f" accept=".csv" required></label>`, async d => { const r = await envoi(`/tiers/${T()}/operations/import`, d.f); annoncer(`${r.nombre} opération(s) importée(s).`); }, "Importer"),
  avis: id => dialogue("Avis de conformité", h`${choix("Conclusion", "statut", { justifiee: "Opération justifiée", suspecte: "Opération suspecte" }, { large: 1 })}${motif("Avis motivé", "avis")}`, d => api("PUT", "/operations/" + id, d)),
  alerte: id => dialogue("Traiter l'alerte", h`<p class="large">${page.alertes.find(a => a.id === +id).titre}</p>${choix("Statut", "statut", { en_revue: "En revue", cloture: "Clôturer" }, { large: 1 })}${motif("Commentaire", "commentaire")}`, d => api("PUT", "/alertes/" + id, d)),
  action: () => dialogue("Ajouter une action", h`${champ("Action", "titre", { requis: 1, large: 1 })}${champ("Responsable", "responsable", { requis: 1 })}${champ("Échéance", "echeance", { type: "date", requis: 1 })}`, d => api("POST", `/tiers/${T()}/actions`, d)),
  actionClore: id => dialogue("Clore l'action", motif("Résultat ou preuve de réalisation", "cloture"), d => api("PUT", "/actions/" + id, d), "Clore"),
  note: () => dialogue("Ajouter une note", motif("Note", "texte"), d => api("POST", `/tiers/${T()}/notes`, d)),
  liste: () => dialogue("Importer une liste", h`${champ("Nom de la liste", "nom", { requis: 1, a: 'minlength="2" placeholder="OpenSanctions, sanctions"' })}${choix("Catégorie", "categorie", R.categories_liste)}<label class="large">Fichier CSV (150 Mo maximum)<input type="file" name="f" accept=".csv" required></label>`, async d => { const r = await envoi("/listes?" + new URLSearchParams({ nom: d.nom, categorie: d.categorie }), d.f); annoncer(`${nb(r.entrees)} entrées importées, ${r.nouvelles} nouvelle(s) correspondance(s).`); }, "Importer"),
  listeSupprimer: id => dialogue("Supprimer cette liste ?", h`<p class="large">Les correspondances non traitées deviendront obsolètes.</p>`, () => api("DELETE", "/listes/" + id), "Supprimer"),
  seuil: () => dialogue("Seuil de similarité", h`<p class="large">Un seuil plus bas détecte plus de variantes, avec plus de faux positifs.</p>${champ("Seuil (70 à 100)", "seuil", { type: "number", v: page.seuil, requis: 1, a: 'min="70" max="100"' })}`, d => api("PUT", "/reglages/seuil", { seuil: +d.seuil })),
  pays: (id, v) => { const p = page.pays.find(y => y.code === v) || {}; dialogue("Noter un pays", h`${choix("Pays", "code", listePays(), { v: v || "SN" })}${champ("Note (0 à 100)", "note", { type: "number", v: p.note, requis: 1, a: 'min="0" max="100"' })}${champ("Source et date", "source", { v: p.source, requis: 1, large: 1 })}`, async d => { await api("PUT", "/pays/" + d.code, { note: +d.note, source: d.source }); await session(); }); },
  utilisateur: id => { const u = page.gens.find(y => y.id === +id); dialogue(u ? u.nom : "Nouvel utilisateur", u ? h`${choix("Rôle", "role", R.roles, { v: u.role })}<div style="align-self:end">${coche("Compte actif", "actif", u.actif)}</div>${champ("Nouveau mot de passe (laisser vide pour le conserver)", "mdp", { type: "password", large: 1, a: 'minlength="12" autocomplete="new-password"' })}` : h`${champ("Nom", "nom", { requis: 1 })}${choix("Rôle", "role", R.roles, { v: "analyste" })}${champ("Adresse e-mail", "email", { type: "email", requis: 1 })}${champ("Mot de passe provisoire (12 caractères)", "mdp", { type: "password", requis: 1, a: 'minlength="12" autocomplete="new-password"' })}`, async d => { await (u ? api("PUT", "/utilisateurs/" + id, { ...d, mdp: d.mdp || null }) : api("POST", "/utilisateurs", d)); await session(); }); },
  mdp: () => dialogue("Changer le mot de passe", h`${champ("Mot de passe actuel", "ancien", { type: "password", requis: 1, large: 1 })}${champ("Nouveau mot de passe (12 caractères minimum)", "nouveau", { type: "password", requis: 1, large: 1, a: 'minlength="12"' })}`, async d => { await api("POST", "/compte/mdp", d); annoncer("Mot de passe modifié."); }),
  mfa: async () => { const r = await api("POST", "/compte/mfa"); dialogue("Activer la double authentification", h`<div class="large"><p>Dans votre application d'authentification, ajoutez un compte avec cette clé, puis saisissez le code affiché.</p><p class="mono" style="overflow-wrap:anywhere;margin-top:10px;user-select:all">${r.secret}</p></div>${champ("Code à 6 chiffres", "code", { requis: 1, a: 'inputmode="numeric" maxlength="7"' })}`, async d => { await api("PUT", "/compte/mfa", d); await session(); }, "Activer"); },
};

/* ---------- événements ---------- */
document.addEventListener("click", async e => {
  const b = e.target.closest("[data-act]");
  if (!b) { if (e.target.closest(".nav a")) $(".nav")?.classList.remove("ouvert"); return; }
  b.disabled = true;
  try { await A[b.dataset.act](b.dataset.id, b.dataset.v); } catch (x) { annoncer(x.message); } finally { b.disabled = false; }
});
document.addEventListener("change", async e => {
  const q = e.target.closest("[data-q]");
  if (q) {
    const reponse = $("select", q).value, commentaire = $("textarea", q).value;
    if (!reponse) return;
    if (["non", "na"].includes(reponse) && commentaire.trim().length < 3) { annoncer("Ajoutez une justification pour enregistrer cette réponse."); $("textarea", q).focus(); return; }
    try { await api("PUT", `/tiers/${T()}/reponses/${q.dataset.q}`, { reponse, commentaire }); annoncer("Réponse enregistrée."); if (e.target.tagName === "SELECT") afficher(true); } catch (x) { annoncer(x.message); }
    return;
  }
  const f = e.target.closest("[data-filtre]");
  if (f) { Object.assign(f.dataset.filtre === "journal" ? fj : F[f.dataset.filtre], lire(f)); afficher(true); }
});
document.addEventListener("input", e => { const f = e.target.closest("#modele"); if (f) { $("output", e.target.closest(".ligne")).value = e.target.value + (e.target.dataset.g === "poids" ? " %" : ""); total(); } });
function total() { const n = [...document.querySelectorAll("[data-g=poids]")].reduce((a, i) => a + +i.value, 0), t = $("#total"); if (t) t.textContent = `Total ${n} %` + (n === 100 ? "" : " (doit être 100 %)"); }
document.addEventListener("submit", async e => {
  if (e.target.dataset.filtre) { e.preventDefault(); return; }
  if (e.target.id === "osint") {
    e.preventDefault(); const b = $("button", e.target), q = e.target.q.value.trim(); b.disabled = true; b.textContent = "Recherche en cours…";
    try { const r = await api("POST", "/osint", { q, tiers_id: page.cible?.id || null }); osint = { q, r, id: page.cible?.id || null, plat: r.flatMap(z => z.resultats.map(y => Object.assign(y, { source: z.source }))) }; } catch (x) { annoncer(x.message); }
    afficher(true);
  }
  if (e.target.id === "modele") {
    e.preventDefault(); const m = { poids: {}, seuils: {} }; e.target.querySelectorAll("[data-g]").forEach(i => { m[i.dataset.g][i.name] = +i.value; });
    try { await api("PUT", "/reglages/modele", m); annoncer("Modèle enregistré, portefeuille recalculé."); afficher(true); } catch (x) { $(".erreur", e.target).textContent = x.message; }
  }
});

/* ---------- démarrage ---------- */
async function session() { S = await api("GET", "/session"); R = S.referentiel; }
async function compteurs() { const s = await api("GET", "/session"); S.alertes = s.alertes; S.critiques = s.critiques; }
let tour = 0;
async function afficher(surPlace) {
  if (!S) return;
  const n = ++tour, [route = "", ...args] = location.hash.replace(/^#\/?/, "").split("/"), haut = scrollY;
  try {
    if (!P[route]) { location.hash = "#/"; return; }
    if (!$("#page")) cadre(route);
    const contenu = await P[route](...args);
    if (n !== tour || !S) return;
    await compteurs();
    if (n !== tour || !S) return;
    cadre({ rapport: "rapports", synthese: "rapports" }[route] || route);
    $("#page").innerHTML = val(contenu);
    total();
    document.title = `${$("#page h1")?.textContent || "Veritas"} · Veritas`;
    scrollTo(0, surPlace === true ? haut : 0);
  } catch (x) { if (S && n === tour) $("#page").innerHTML = val(h`<p class="avis eleve">${x.message}</p><p>${btn("recharger", "Réessayer")}</p>`); }
}
A.recharger = () => afficher();
addEventListener("hashchange", () => afficher());
addEventListener("veritas:session", () => demarrer()); // changement de compte dans la version d'essai (demo-web)
async function demarrer() { try { await session(); } catch { S = null; return entree(); } await afficher(); }
demarrer();
