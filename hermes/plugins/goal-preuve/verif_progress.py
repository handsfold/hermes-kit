#!/usr/bin/env python3
"""Gate des /goal (plugin goal-preuve) : bibliotheque standard seule.

Usage : verif_progress.py <PROGRESS.md> [--rapport]

Echoue (code 1) si :
  - le fichier manque (affiche le format attendu) ;
  - une case `- [ ]` reste ouverte sous ## Reste (les liste) ;
  - la section ## Preuve n'a aucune commande `$ ...`, une commande triviale
    (true, echo, exit 0) ou une commande qui echoue (montre sa sortie).
--rapport : lance toutes les preuves et imprime toutes les sorties, sans s'arreter.
"""
from __future__ import annotations

import os
import re
import subprocess
import sys
from pathlib import Path

FORMAT = """Format attendu de {chemin} :

# Objectif
<l'objectif en une phrase>

## Reste
- [ ] premiere tache concrete
- [x] tache finie

## Preuve
$ <commande qui prouve que c'est fait, code 0 = OK (tests, curl, grep du resultat...)>

Dossier: <chemin absolu du travail>
"""

TRIVIALES = re.compile(r"^\s*(true|:|exit\s+0|echo\b.*|printf\b.*|test\s+1\b.*|\[\s*1\s*\].*)\s*$")
CASE_OUVERTE = re.compile(r"^\s*[-*]\s*\[ \]\s*(.*)$")
TITRE = re.compile(r"^\s*#{1,6}\s+(.*)$")
DOSSIER = re.compile(r"^\s*Dossier\s*:\s*(.+?)\s*$", re.IGNORECASE)
TIMEOUT_PREUVE = 180


def lire(texte: str) -> tuple[list[str], list[str], str | None]:
    """(cases ouvertes, commandes de preuve, dossier)."""
    ouvertes, preuves, dossier, section = [], [], None, ""
    for ligne in texte.splitlines():
        m = TITRE.match(ligne)
        if m:
            section = m.group(1).strip().lower()
            continue
        m = DOSSIER.match(ligne)
        if m:
            dossier = m.group(1).strip().strip("`")
            continue
        m = CASE_OUVERTE.match(ligne)
        if m:
            ouvertes.append(m.group(1).strip() or "(case vide)")
            continue
        if section.startswith("preuve"):
            brut = ligne.strip().lstrip("-*").strip().strip("`").strip()
            if brut.startswith("$ "):
                preuves.append(brut[2:].strip())
    return ouvertes, preuves, dossier


def lancer(cmd: str, cwd: str) -> tuple[int, str]:
    try:
        # Une preuve est une commande shell locale, comme la gate native /goal.
        p = subprocess.run(  # noqa: S602 -- PROGRESS.md contient des preuves shell explicites
                           cmd, shell=True, cwd=cwd, capture_output=True, text=True,
                           encoding="utf-8", errors="replace", timeout=TIMEOUT_PREUVE, check=False)
        return p.returncode, ((p.stdout or "") + (p.stderr or ""))[-1200:]
    except subprocess.TimeoutExpired:
        return -1, f"[delai de {TIMEOUT_PREUVE} s depasse]"
    except (OSError, subprocess.SubprocessError) as exc:
        return -1, f"[impossible de lancer : {exc}]"


def main(argv: list[str]) -> int:
    if not argv:
        print(__doc__)
        return 2
    chemin = Path(argv[0]).expanduser()
    rapport = "--rapport" in argv[1:]
    if not chemin.is_file():
        print(f"PROGRESS.md absent. Cree-le maintenant.\n\n{FORMAT.format(chemin=chemin)}")
        return 1
    ouvertes, preuves, dossier = lire(chemin.read_text(encoding="utf-8", errors="replace"))
    cwd = str(Path(dossier).expanduser()) if dossier else str(chemin.parent)
    if not Path(cwd).is_dir():
        print(f"Dossier introuvable : {cwd}. Corrige la ligne Dossier: de {chemin}.")
        return 1
    if ouvertes and not rapport:
        print(f"{len(ouvertes)} tache(s) encore ouverte(s) dans {chemin} :")
        for t in ouvertes:
            print(f"- [ ] {t}")
        print("\nFais la suivante, puis coche-la [x]. Ne coche que ce qui est vraiment fait.")
        return 1
    if not preuves:
        print(f"Aucune commande de preuve sous ## Preuve dans {chemin}.\n"
              "Ajoute au moins une ligne `$ commande` qui echoue si le travail n'est pas fait.\n\n"
              + FORMAT.format(chemin=chemin))
        return 1
    triviales = [c for c in preuves if TRIVIALES.match(c)]
    if triviales:
        print("Preuve refusee, elle passe toujours : " + " | ".join(triviales)
              + "\nRemplace-la par une commande qui verifie le resultat reel.")
        return 1
    code_final = 0
    for cmd in preuves:
        code, sortie = lancer(cmd, cwd)
        if rapport:
            print(f"$ {cmd}\n[code {code}]\n{sortie.strip()}\n")
        elif code != 0:
            print(f"Preuve en echec (code {code}) dans {cwd} :\n$ {cmd}\n{sortie.strip()}\n\n"
                  "Corrige le travail (pas la preuve), puis recommence.")
            return 1
        code_final = code_final or (1 if code else 0)
    if rapport and ouvertes:
        print("Cases ouvertes : " + " | ".join(ouvertes))
        code_final = 1
    if not rapport:
        print(f"OK : {len(preuves)} preuve(s) passee(s), aucune tache ouverte.")
    return code_final


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
