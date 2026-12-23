#!/usr/bin/env python3
"""Refuse tout envoi externe (mail, LINE) que USER n'a pas ordonne.

Regle ferme de USER (CLAUDE.md global) : montrer le brouillon, le destinataire
et l'adresse d'envoi, puis attendre son ordre. Nee le 2026-09-24 : 3 demandes
de devis parties de `adresse@example.com`, la mauvaise adresse, et une piece
partie chez WorldFirst sur un « oui » ambigu. Un envoi ne se reprend pas.

Pourquoi un hook (2026-10-05) : la regle ne vivait que dans le texte, plus un
garde-fou dans `gmail.py`. Les autres voies d'envoi (himalaya, Resend, LINE,
smtplib) n'avaient rien. Regle 10 du guide Anthropic des skills : une regle
absolue va dans un hook.

Laissez-passer : prefixer la commande de `ENVOI_AUTORISE_PAR_VJ=1 `, la
convention deja en place dans `entreprise-a-gmail/gmail.py`. A ne poser que sur un
ordre ecrit de USER pour CE message.

Autorisations permanentes (USER 22/12) : adresse, @domaine ou projet (dossier),
demandees une seule fois puis memorisees.
  envois autoriser x@y.z | @y.z | projet:/chemin    envois retirer ...    envois liste

Limite connue : un clic « Envoyer » dans un navigateur (opencli) n'est pas vu.
"""
import json
import os
import re
import sys

ENVOI = re.compile(
    r"""(
        gmail\.py\s+(envoyer|envoyer_brouillon)\b
      | \bhimalaya\b.*\b(message|template)\s+send\b
      | api\.resend\.com/emails
      | api\.line\.me/v2/bot/message/(push|multicast|broadcast|reply|narrowcast)
      | notify-api\.line\.me
      | \b(users\.messages|users\.drafts|drafts)\.send\b
      | \bgws\b.*\bgmail\b.*\bsend\b
      | \b(sendmail|msmtp|ssmtp)\s
      | smtplib\.SMTP
      | \bswaks\b
    )""",
    re.X | re.I,
)
# Lire ou chercher dans un fichier qui parle d'envoi n'est pas envoyer.
LECTURE = re.compile(r"^\s*(grep|rg|ugrep|cat|less|head|tail|sed\s+-n|supertool|git\s+(log|diff|show|grep))\b")

MOTIF = """Refus : envoi vers un destinataire pas encore autorise.

Montre a USER le brouillon, le destinataire et l'adresse d'envoi, et demande :
« une fois » ou « toujours » (pour cette adresse, ce domaine ou ce projet) ?
- toujours : `envois autoriser adresse@x.com` (ou @x.com, ou projet:/chemin),
  puis relance la commande. Ce ne sera plus redemande.
- une fois : relance prefixee de ENVOI_AUTORISE_PAR_VJ=1"""

LISTE = os.path.expanduser("~/.claude/hooks/config/envois-autorises.json")
ADRESSE = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
EXPEDITEUR = re.compile(r"""(--from[= ]|"from"\s*:\s*|\s-f\s)\s*["']?[^"',}\n]*?@[\w.-]+>?["']?""", re.I)


def liste():
    try:
        with open(LISTE) as f:
            return json.load(f)
    except (OSError, ValueError):
        return []  # illisible : rien d'autorise


def permis(cmd, cwd=""):
    """Projet autorise, ou TOUS les destinataires de la commande autorises."""
    ok = [x.lower() for x in liste()]
    lieux = [cwd] + re.findall(r"^\s*cd\s+([^\s;&|]+)", cmd)
    lieux = [os.path.realpath(os.path.expanduser(p)) for p in lieux if p]
    for x in liste():
        if x.startswith("projet:"):
            racine = os.path.realpath(os.path.expanduser(x[7:]))
            if any(p == racine or p.startswith(racine + os.sep) for p in lieux):
                return True
    dest = [d.lower() for d in ADRESSE.findall(EXPEDITEUR.sub(" ", cmd))]
    return bool(dest) and all(d in ok or "@" + d.split("@")[1] in ok for d in dest)


def gerer(args):
    l = liste()
    if args[0] in ("autoriser", "retirer") and len(args) > 1:
        for x in args[1:]:
            if not (x.startswith("projet:") or "@" in x):
                sys.exit("attendu : adresse, @domaine ou projet:/chemin : " + x)
            l = [y for y in l if y != x] + ([x] if args[0] == "autoriser" else [])
        os.makedirs(os.path.dirname(LISTE), exist_ok=True)
        with open(LISTE, "w") as f:
            json.dump(l, f, indent=1)
    elif args[0] != "liste":
        sys.exit("usage : envois liste | autoriser X | retirer X")
    print("\n".join(l) or "(aucune autorisation)")
    return 0


def main():
    try:
        data = json.load(sys.stdin)
    except Exception:
        return 0
    cmd = (data.get("tool_input") or {}).get("command") or ""
    if not cmd or "ENVOI_AUTORISE_PAR_VJ=1" in cmd or LECTURE.search(cmd):
        return 0
    if not ENVOI.search(cmd) or permis(cmd, data.get("cwd") or ""):
        return 0
    print(json.dumps({"hookSpecificOutput": {
        "hookEventName": "PreToolUse",
        "permissionDecision": "deny",
        "permissionDecisionReason": MOTIF,
    }}))
    return 0


if __name__ == "__main__":
    sys.exit(gerer(sys.argv[1:]) if sys.argv[1:] else main())
