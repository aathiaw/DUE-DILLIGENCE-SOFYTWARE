"""Construit la version d'essai qui tourne dans le navigateur : python demo-web/construire.py <dossier de sortie>

Prérequis : npm et pip avec accès à leurs registres. Le résultat est un site statique.
"""
import base64
import json
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

ICI, RACINE = Path(__file__).parent, Path(__file__).parent.parent
PYODIDE = "314.0.8"
PAQUETS = ["fastapi==0.168.4", "starlette==1.11.2", "pydantic==2.14.4", "pydantic_core==2.50.5", "anyio==4.16.0", "idna==3.22",
           "annotated-doc==0.0.7", "annotated-types==0.8.0", "typing_extensions==4.16.0", "typing-inspection==0.4.5", "opentelemetry-api==1.46.2"]
RAPIDFUZZ = "rapidfuzz==4.0.1"


def ecrire(chemin: Path, fichiers: dict[str, bytes]):
    """Un tableau JSON lisible, un fichier Python par ligne. L'hébergeur de la page n'accepte pas les archives."""
    textes = []
    for n, b in fichiers.items():
        try:
            textes.append(json.dumps([n, b.decode()], ensure_ascii=False))
        except UnicodeDecodeError:
            textes.append(json.dumps([n, base64.b64encode(b).decode(), "base64"]))
    chemin.write_text("[\n" + ",\n".join(textes) + "\n]\n")


def construire(sortie: Path):
    if sortie.exists() and any(sortie.iterdir()):
        sys.exit(f"{sortie} n'est pas vide.")
    moteur = sortie / "moteur"
    moteur.mkdir(parents=True)
    with tempfile.TemporaryDirectory() as t:
        t = Path(t)
        subprocess.run(["npm", "pack", f"pyodide@{PYODIDE}", "--silent"], cwd=t, check=True, stdout=subprocess.DEVNULL)
        shutil.unpack_archive(next(t.glob("*.tgz")), t / "npm")
        for f in ("pyodide.mjs", "pyodide.asm.mjs", "pyodide.asm.wasm", "pyodide-lock.json"):
            shutil.copy(t / "npm/package" / f, moteur)
        with zipfile.ZipFile(t / "npm/package/python_stdlib.zip") as z:
            ecrire(moteur / "python.json", {n: z.read(n) for n in z.namelist() if not n.endswith("/")})
        roues = t / "roues"
        fichiers = {}
        pip = [sys.executable, "-m", "pip", "download", "-q", "--no-deps", "--only-binary=:all:", "-d", str(roues)]
        subprocess.run([*pip, "--python-version", "3.14", "--implementation", "cp", "--abi", "cp314", "--abi", "none",
                        "--platform", "pyemscripten_2026_0_wasm32", "--platform", "any", *PAQUETS], check=True)
        subprocess.run([*pip, RAPIDFUZZ], check=True)  # seule la partie Python est gardée
        for r in sorted(roues.glob("*.whl")):
            with zipfile.ZipFile(r) as w:
                for n in w.namelist():
                    if n.endswith((".py", "METADATA", "entry_points.txt")):
                        fichiers[n] = w.read(n)
                    elif n.endswith(".so") and "pydantic_core" in n:  # un module WebAssembly
                        (moteur / "pydantic_core.wasm").write_bytes(w.read(n))
                        fichiers["pydantic_core/.module"] = Path(n).name.encode()
        for f in sorted((RACINE / "app").glob("*.py")):
            fichiers[f"app/{f.name}"] = f.read_bytes()
        fichiers["static/.vide"] = b""  # dossier attendu par l'application ; la page sert ses propres fichiers
        fichiers["demarrage.py"] = (ICI / "demarrage.py").read_bytes()
        ecrire(moteur / "application.json", fichiers)

    css = (RACINE / "static/style.css").read_text()
    css = re.sub(r"url\((fonts/[\w-]+\.woff2)\)", lambda m: "url(data:font/woff2;base64," + base64.b64encode((RACINE / "static" / m[1]).read_bytes()).decode() + ")", css)
    (sortie / "style.css").write_text(css)
    logo = base64.b64encode((RACINE / "static/favicon.svg").read_bytes()).decode()
    js = (RACINE / "static/app.js").read_text().replace("/static/icones.svg#", "#").replace("/static/favicon.svg", "data:image/svg+xml;base64," + logo)
    assert "/static/" not in js
    (sortie / "app.js").write_text(js)
    shutil.copy(ICI / "essai.js", sortie)
    icones = (RACINE / "static/icones.svg").read_text().replace("<svg ", '<svg hidden style="display:none" ', 1)
    (sortie / "index.html").write_text((ICI / "index.html").read_text().replace("<!--ICONES-->", icones))


if __name__ == "__main__":
    construire(Path(sys.argv[1]))
