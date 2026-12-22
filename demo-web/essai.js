// Version d'essai : exécute l'application Python dans la page et lui transmet les appels « /api ».
import { loadPyodide } from "./moteur/pyodide.mjs";

const MDP = "essai-veritas-2026";
const etape = (t, v) => { document.getElementById("etape").textContent = t; document.getElementById("avance").value = v; };
const barre = document.getElementById("essai");
let py, appeler, jeton = "";
let file = Promise.resolve();

async function octets(nom, debut, fin, texte) {
  const r = await fetch(new URL("./moteur/" + nom, import.meta.url));
  if (!r.ok) throw new Error(`${nom} : ${r.status}`);
  const morceaux = [], lecteur = r.body.getReader();
  let n = 0;
  for (;;) { const { done, value } = await lecteur.read(); if (done) break; morceaux.push(value); n += value.length; etape(`${texte} (${(n / 1e6).toFixed(1)} Mo)`, fin - (fin - debut) / (1 + n / 2e6)); }
  return new Uint8Array(await new Blob(morceaux).arrayBuffer());
}
async function fichiers(nom, ...p) {
  const enc = new TextEncoder();
  return JSON.parse(new TextDecoder().decode(await octets(nom, ...p))).map(([n, t, b64]) => [n, b64 ? Uint8Array.from(atob(t), c => c.charCodeAt(0)) : enc.encode(t)]);
}

// Python attend sa bibliothèque standard sous forme de zip : on l'assemble ici, sans compression.
function zip(liste) {
  const table = Uint32Array.from({ length: 256 }, (_, i) => { for (let k = 0; k < 8; k++) i = i & 1 ? 0xEDB88320 ^ (i >>> 1) : i >>> 1; return i; });
  const crc = d => { let c = ~0; for (const x of d) c = table[(c ^ x) & 255] ^ (c >>> 8); return ~c >>> 0; };
  const morceaux = [], index = [];
  let pos = 0;
  for (const [n, d] of liste) {
    const nom = new TextEncoder().encode(n), commun = new DataView(new ArrayBuffer(26));
    commun.setUint16(0, 20, true); commun.setUint16(2, 0x800, true); commun.setUint16(8, 0x21, true);
    commun.setUint32(10, crc(d), true); commun.setUint32(14, d.length, true); commun.setUint32(18, d.length, true); commun.setUint16(22, nom.length, true);
    const c = new Uint8Array(commun.buffer), fin = new DataView(new ArrayBuffer(14));
    fin.setUint32(10, pos, true);
    morceaux.push(Uint8Array.of(80, 75, 3, 4), c, nom, d);
    index.push(Uint8Array.of(80, 75, 1, 2, 20, 0), c, new Uint8Array(fin.buffer), nom);
    pos += 30 + nom.length + d.length;
  }
  const taille = index.reduce((a, x) => a + x.length, 0), f = new DataView(new ArrayBuffer(22));
  f.setUint32(0, 0x06054B50, true); f.setUint16(8, liste.length, true); f.setUint16(10, liste.length, true); f.setUint32(12, taille, true); f.setUint32(16, pos, true);
  return new Blob([...morceaux, ...index, f]);
}
const enregistrer = vers => new Promise(ok => { try { py.FS.syncfs(!vers, e => ok(!e)); } catch { ok(false); } });

// Une requête à la fois : SQLite et l'application partagent un seul fil d'exécution.
function api(methode, url, entetes = {}, corps = new Uint8Array()) {
  const suite = file.then(async () => {
    const r = await appeler(methode, url, Object.entries({ ...entetes, ...(jeton && { cookie: "veritas=" + jeton }) }), corps);
    const [statut, tetes, contenu] = r.toJs({ create_proxies: false }); r.destroy();
    for (const [k, v] of tetes) if (k === "set-cookie") { const m = /^veritas="?([^";]*)/.exec(v); if (m) jeton = m[1]; }
    if (methode !== "GET") await enregistrer(true);
    return new Response(new Uint8Array(contenu), { status: statut, headers: tetes.filter(([k]) => k !== "set-cookie") });
  });
  file = suite.catch(() => {});
  return suite;
}

const natif = window.fetch.bind(window);
window.fetch = async (url, o = {}) => {
  if (typeof url !== "string" || !url.startsWith("/api")) return natif(url, o);
  const corps = o.body == null ? new Uint8Array() : typeof o.body === "string" ? new TextEncoder().encode(o.body) : new Uint8Array(await o.body.arrayBuffer());
  return api(o.method || "GET", url, o.headers, corps);
};

function informer(t) { const a = document.getElementById("annonce"); a.textContent = t; a.classList.add("vu"); setTimeout(() => a.classList.remove("vu"), 5000); }
window.print = () => informer("L'impression est désactivée dans la page d'essai. Dans l'application installée, ce bouton ouvre l'impression ou l'enregistrement en PDF.");

// Exports et pièces : le lien est servi par l'application locale, puis proposé en téléchargement.
document.addEventListener("click", async e => {
  const a = e.target.closest?.('a[href^="/api/"]');
  if (!a) return;
  e.preventDefault();
  const r = await api("GET", a.getAttribute("href"));
  if (!r.ok) { informer((await r.json()).detail); return; }
  const d = r.headers.get("content-disposition") || "", nom = decodeURIComponent((/filename\*=UTF-8''(.+)/.exec(d) || /filename="(.+)"/.exec(d) || [, "veritas"])[1]), data = await r.blob();
  try {
    if (window.claude?.use) {
      const t = await window.claude.use("downloads");
      if (!t) { informer("Le téléchargement n'est pas disponible dans cette vue."); return; }
      await t.save({ filename: nom, data });
    } else { const l = document.createElement("a"); l.href = URL.createObjectURL(data); l.download = nom; l.click(); }
  } catch { informer("Téléchargement annulé."); }
}, true);

async function changerDeCompte(role) {
  const r = await api("POST", "/api/connexion", { "x-veritas": "1", "content-type": "application/json" }, new TextEncoder().encode(JSON.stringify({ email: `${role}@demo.example`, mdp: MDP })));
  const d = await r.json();
  if (!r.ok || d.code_requis) { jeton = ""; informer(d.code_requis ? "Ce compte demande un code : saisissez-le sur la page de connexion." : "Le mot de passe de ce compte a été changé : connectez-vous avec le nouveau."); }
}

async function lancer() {
  const base = zip(await fichiers("python.json", 0, 25, "Chargement de Python"));
  const application = await fichiers("application.json", 25, 40, "Chargement de l'application");
  const module = await octets("pydantic_core.wasm", 40, 55, "Chargement des composants");
  etape("Démarrage du moteur", 60);
  const adresse = URL.createObjectURL(base);
  py = await loadPyodide({ indexURL: new URL("./moteur/", import.meta.url).href, stdLibURL: adresse });
  URL.revokeObjectURL(adresse);
  etape("Préparation de la base de données", 80);
  for (const [n, d] of application) {
    const chemin = "/application/" + n;
    py.FS.mkdirTree(chemin.slice(0, chemin.lastIndexOf("/")));
    if (n === "pydantic_core/.module") py.FS.writeFile("/application/pydantic_core/" + new TextDecoder().decode(d), module);
    else py.FS.writeFile(chemin, d);
  }
  py.FS.mkdirTree("/donnees");
  try { py.FS.mount(py.FS.filesystems.IDBFS, {}, "/donnees"); await enregistrer(false); } catch { /* sans stockage local : les données durent le temps de la page */ }
  py.runPython('import sys; sys.path.insert(0, "/application")');
  const demarrage = py.pyimport("demarrage");
  demarrage.preparer();
  appeler = demarrage.appeler;
  await enregistrer(true);
  etape("Ouverture", 98);
  const choix = document.getElementById("compte");
  try { choix.value = localStorage.getItem("veritas-role") || "analyste"; } catch { /* rôle par défaut */ }
  if (!choix.value) choix.value = "analyste";
  await changerDeCompte(choix.value);
  choix.onchange = async () => { try { localStorage.setItem("veritas-role", choix.value); } catch { /* non mémorisé */ } await changerDeCompte(choix.value); location.hash = "#/"; dispatchEvent(new Event("veritas:session")); };
  const raz = document.getElementById("raz");
  raz.onclick = async () => {
    if (!raz.dataset.sur) { raz.dataset.sur = "1"; raz.textContent = "Confirmer : tout effacer"; setTimeout(() => { delete raz.dataset.sur; raz.textContent = "Réinitialiser"; }, 4000); return; }
    raz.disabled = true;
    await file;
    py.runPython('import os, shutil\nfor n in os.listdir("/donnees"):\n    p = "/donnees/" + n\n    shutil.rmtree(p) if os.path.isdir(p) else os.remove(p)');
    await enregistrer(true);
    demarrage.preparer(); await enregistrer(true);
    await changerDeCompte(choix.value);
    location.hash = "#/"; dispatchEvent(new Event("veritas:session"));
    raz.disabled = false; delete raz.dataset.sur; raz.textContent = "Réinitialiser"; informer("Données d'essai remises à zéro.");
  };
  barre.hidden = false;
  await import("./app.js");
}
lancer().catch(e => { console.error(e); etape("Le chargement a échoué. Rechargez la page, de préférence avec un navigateur récent.", 0); });
