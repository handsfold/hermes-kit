#!/usr/bin/env python3
"""Retire du kit les fournisseurs et routeurs propres a l'installation d'origine.

Appele par apres-import.sh, rejouable (sans effet si deja fait). Le motif des noms
est assemble ici pour que ce fichier ne les cite pas en clair.
Usage : generaliser.py [racine]   (defaut : racine du depot)
"""

import re
import sys
from pathlib import Path

A, B, C = "pyr" + "it", "refu" + "seless", "gemini" + "web"
# Outils de bilan lies a ces fournisseurs : hors kit
BILANS = [f"claude/outils/{B}-bilan.py", f"claude/outils/{A}-bilan.py"]
# Remplacements de texte (ordre = priorite). Un nom de fournisseur devient un nom neutre :
# le code reste le meme, la branche ne s'active que si l'utilisateur configure ce fournisseur.
TEXTE = [
    (f"api.{B}.com", "api.tiers.invalid"),
    (f"routeur-{A}", "routeur-duel"),
    (B.upper(), "TIERS"),
    (B.capitalize(), "Tiers"),
    (B, "tiers"),
    (A.upper(), "DUEL"),
    (A.capitalize(), "Duel"),
    (A, "duel"),
    ("PyR" + "IT", "duel"),
]
DOSSIERS = [
    "hermes/patches",
    "hermes/scripts",
    "hermes/skills",
    "hermes/plugins",
    "pixelgarde",
    "claude",
    "contexte/bin",
    "contexte/methodes",
    "install/services",
    "install/poser.py",
    "install/install.sh",
]
SUFFIXES = {".py", ".patch", ".md", ".html", ".sh", ".yaml", ".yml", ".json", ".txt"}
# fournisseur local de l'auteur dans la liste de /order
D = "chatgpt" + "-proxy"


def texte(racine: Path) -> None:
    for d in DOSSIERS:
        dossier = racine / d
        if not dossier.is_dir():
            continue
        for f in dossier.rglob("*"):
            # scripts sans extension (pixel-garde, integrer...) traites aussi
            if not f.is_file() or (f.suffix and f.suffix not in SUFFIXES):
                continue
            try:
                s = f.read_text()
            except UnicodeDecodeError:
                continue
            n = s.replace(f', "{D}"', "")
            for a, b in TEXTE:
                n = n.replace(a, b)
            if n != s:
                f.write_text(n)


def menus(racine: Path) -> None:
    """Sous-menu Telegram des modeles de duel : propre a l'auteur, retire."""
    d = racine / "hermes/plugins/telegram-menus"
    if not d.is_dir():
        return
    m = d / "menu.py"
    if m.exists():
        s = m.read_text()
        s = re.sub(rf"\n  menu:{A}[^\n]*|\n  menu:m:<i>[^\n]*", "", s)
        s = re.sub(r"# Un tap = /model.*?\n\]\n\n", "", s, flags=re.S)
        s = re.sub(rf"def texte_{A}\(\).*?\n\n\n", "", s, flags=re.S)
        s = re.sub(rf"def clavier_{A}\(\).*?\n\n\n", "", s, flags=re.S)
        s = re.sub(rf"        InlineKeyboardButton\(t\(\"btn_{A}\"\)[^\n]*\n", "", s)
        m.write_text(s)
    h = d / "handlers.py"
    if h.exists():
        s = h.read_text()
        s = re.sub(rf"    elif reste == \"{A}\":\n[^\n]*\n", "", s)
        motif_m = r"    elif reste\.startswith\(\"m:\"\):.*?return\n(?=    elif)"
        s = re.sub(motif_m, "", s, flags=re.S)
        h.write_text(s)
    lg = d / "langue.py"
    if lg.exists():
        s = lg.read_text()
        s = re.sub(rf"    \"(btn_{A}|{A}_[a-z_]+)\":[^\n]*\n", "", s)
        lg.write_text(s)
    t = d / "tests/test_langue.py"
    if t.exists():
        s = t.read_text()
        s = re.sub(r"    for cle, _m in tm\.MODELES_[A-Z]+:\n[^\n]*\n", "", s)
        t.write_text(s)
    y = d / "plugin.yaml"
    if y.exists():
        y.write_text(y.read_text().replace("effort, PyR" + "IT, Bench", "effort, Bench"))


def principal(racine: Path) -> None:
    for b in BILANS:
        (racine / b).unlink(missing_ok=True)
    o = racine / "claude/outils/OUTILS.md"
    if o.exists():
        o.write_text(re.sub(rf"^\| `({A}|{B})-bilan\.py[^\n]*\n", "", o.read_text(), flags=re.M))
    menus(racine)
    texte(racine)


if __name__ == "__main__":
    principal(Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parents[1])
