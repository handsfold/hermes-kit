#!/usr/bin/env python3
"""Stop : sous le proxy Hermes, refuse une reponse finale trop longue pour USER.

Cause (USER, 03/12) : la regle « 8 lignes, 1 000 caracteres » du config.yaml
etait depassee sans consequence ; USER ne lit pas les messages longs.
La longueur s'adapte au besoin (CLAUDE.md, « Réponses à USER ») ; ce hook n'arrete que les pavés.
Limite : 25 lignes et 2 000 caracteres, hors blocs de code et lignes MEDIA:.
Exception : USER a demande un rapport, des details, un bilan, une liste...
Une fois par tour (stop_hook_active) : jamais de boucle.
"""
import json
import os
import re
import sys

LIGNES_MAX, CARACTERES_MAX = 25, 2000
DEMANDE_LONGUE = re.compile(
    r"\b(?:rapports?|d[ée]tail\w*|topos?|bilans?|expliqu\w*|listes?|compar\w*|version longue"
    r"|en entier|compl[eè]te?s?|propositions?|tout me dire)\b", re.I)
# message automatique (retour de hook, notification) : pas une demande de USER
AUTOMATIQUE = re.compile(r"Stop hook feedback|<task-notification>|^\s*\[SYSTEM", re.I)


def tour(transcript):
    """(dernier texte de l'agent, dernier message texte de USER)."""
    try:
        lignes = open(transcript, encoding="utf-8", errors="replace").readlines()
    except OSError:
        return "", ""
    texte = ""
    for l in reversed(lignes):
        try:
            e = json.loads(l)
        except ValueError:
            continue
        contenu = (e.get("message") or {}).get("content")
        if e.get("type") == "user":
            if e.get("isCompactSummary"):  # resume de compaction : pas une demande de USER, plein de « détails »
                continue
            if isinstance(contenu, str):
                if not AUTOMATIQUE.search(contenu):
                    return texte, contenu
                continue
            morceaux = [c.get("text", "") for c in contenu or [] if isinstance(c, dict) and c.get("type") == "text"]
            if morceaux and not AUTOMATIQUE.search(morceaux[0]):
                return texte, "\n".join(morceaux)
        elif e.get("type") == "assistant" and isinstance(contenu, list) and not texte:
            texte = next((c.get("text", "") for c in reversed(contenu) if c.get("type") == "text"), "")
    return texte, ""


def mesure(texte):
    sans_code = re.sub(r"```.*?```", "", texte, flags=re.S)
    utiles = [l for l in sans_code.splitlines() if l.strip() and not l.strip().startswith("MEDIA:")]
    return len(utiles), sum(len(l) for l in utiles)


def main():
    if not (os.environ.get("HERMES_TOPIC_DIR") or os.environ.get("CLAUDE_TIMEOUT_MS")):
        return 0
    try:
        d = json.load(sys.stdin)
    except Exception:
        return 0
    if d.get("stop_hook_active"):
        return 0
    texte, demande = tour(d.get("transcript_path", ""))
    texte = d.get("last_assistant_message") or texte
    if DEMANDE_LONGUE.search(demande or ""):
        return 0
    n, c = mesure(texte or "")
    if n <= LIGNES_MAX and c <= CARACTERES_MAX:
        return 0
    sys.stderr.write(
        "Reponse trop longue pour USER. Reecris-la sans parler de sa longueur.\n"
        "Garde la conclusion, ce qui aide a comprendre ou decider, les risques et le geste de USER "
        "(ligne « Prochaine étape : »). Retire methode, etapes et repetitions : "
        "USER ecrit « détails » s'il les veut. Au plus 1 ligne « Idée : ». "
        "Test « et alors ? » : garde une ligne seulement si USER agirait autrement sans elle.\n")
    return 2


if __name__ == "__main__":
    sys.exit(main())
