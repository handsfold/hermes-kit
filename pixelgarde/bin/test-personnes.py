#!/usr/bin/env python3
"""Identite de la personne pour le panneau Ecrire (2026-12-02) : jamais deux
personnes dans le meme dossier, jamais une carte muette sur un ecran illisible."""
import json, os, subprocess, sys, tempfile

ICI = os.path.dirname(os.path.abspath(__file__))
os.environ["PERSONNES_DIR"] = tempfile.mkdtemp()
sys.path.insert(0, ICI)
import personnes as P  # noqa: E402

L = "Je suis a Lyon ce week-end avec des amis"
a = {"id": "alice", "comptes": [{"appli": "Tinder", "nom": "Alice"}], "messages": [
    {"c": "D", "t": "Hello toi, bien ou bien ?", "app": "Tinder"},
    {"c": "D", "t": "On se voit quand du coup ?", "app": "Tinder"},
    {"c": "G", "t": L, "app": "Tinder"}]}
accroches = [("D", "Hello toi, bien ou bien ?"), ("D", "On se voit quand du coup ?")]
assert P.identifier([a], "Tinder", "Bea", accroches) == (None, ""), "accroche de USER partagee"
assert P.identifier([a], "Tinder", "", accroches) == (None, ""), "messages de USER seuls"
assert P.identifier([a], "Tinder", "", [("G", L)])[1] == "messages", "message de l'autre"
assert P.identifier([a], "Tinder", "Bea", [("G", L)]) == (None, ""), "nom neuf lisible"
assert P.identifier([a], "Tinder", "Alice", [])[1] == "titre"
assert P.nom_contact("Tinder | x") == "" and P.nom_contact("Marie-Ch…") == "" and P.nom_contact("Bea") == "Bea"


def carte(texte):
    f = os.path.join(os.environ["PERSONNES_DIR"], "e.txt")
    open(f, "w", encoding="utf-8").write(texte)
    return json.loads(subprocess.check_output([sys.executable, os.path.join(ICI, "personnes.py"), "carte", f, "c1"]))


assert carte("")["inconnu"] == "écran vide"
assert carte("Appli au premier plan : com.tinder\n[G] {10-60} Discussions\n")["inconnu"] == "nom absent"
assert carte("Appli au premier plan : com.android.chrome\n[G] {10-60} Bea\n")["inconnu"] == "pas une messagerie"
assert carte("Appli au premier plan : com.tinder\n[G] {10-60} Bea\n")["pid"] == "bea"
print("test-personnes : ok")
