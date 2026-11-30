#!/usr/bin/env python3
"""L'etat du bouclier Claude, en une commande (2026-11-08).

  claude-bouclier.py [jours]     refus, replis Opus, mots filtrees, lecons, config

Centralise tout ce qui protege le compte Claude depuis le ban du 2026-11-08 :
fichier de config des mots, filtre du proxy, lecons injectees, journaux.
"""
import collections
import glob
import json
import os
import re
import subprocess
import sys
import time
import calendar

LOG_SENSIBLES = os.path.expanduser("~/.hermes/logs/sensibles.log")
DISPATCH = os.path.expanduser("~/.hermes/qg-dispatch.log")
LECONS = os.path.expanduser("~/.claude/lecons-refus.md")
CONFIG = os.path.expanduser("~/.config/claude-proxy/mots-sensibles.json")
PROJETS = os.path.expanduser("~/.claude/projects")


def horodatage(texte):
    """Epoch d'un debut de ligne : « 2026-11-08 16:48:41 » (local) ou ISO « ...Z » (UTC)."""
    m = re.match(r"(\d{4}-\d{2}-\d{2})[ T](\d{2}:\d{2}:\d{2})(\S*)", texte or "")
    if not m:
        return None
    st = time.strptime(m.group(1) + " " + m.group(2), "%Y-%m-%d %H:%M:%S")
    return calendar.timegm(st) if m.group(3).endswith("Z") else time.mktime(st)


assert horodatage("2026-11-25T03:42:17.084Z n=1") == 1795578137
assert horodatage("pas de date") is None


def vrai_refus(d):
    """Vrai refus = alerte « demande non traitee, passe a un autre modele » (USER, 2026-11-25).

    Signaux structurels seulement : stop_reason refusal de l'API, message d'erreur API
    (safeguards flagged / unable to respond / /model), ou marque REFUS_MODELE du proxy.
    Un « je ne peux pas » ecrit par Claude dans sa reponse ne compte pas.
    """
    if d.get("type") != "assistant":
        return False
    m = d.get("message") or {}
    if m.get("stop_reason") == "refusal":
        return True
    c = m.get("content")
    txt = c if isinstance(c, str) else " ".join(
        x.get("text", "") for x in c if isinstance(x, dict)) if isinstance(c, list) else ""
    if txt.startswith("REFUS_MODELE"):
        return True
    return bool(d.get("isApiErrorMessage")) and bool(
        re.search(r"safeguards flagged|unable to respond|/model", txt))


assert vrai_refus({"type": "assistant", "message": {"stop_reason": "refusal", "content": []}})
assert vrai_refus({"type": "assistant", "isApiErrorMessage": True,
                   "message": {"content": [{"type": "text", "text": "API Error: Opus 4.8's safeguards flagged this message."}]}})
assert not vrai_refus({"type": "assistant", "message": {"stop_reason": "end_turn",
                       "content": [{"type": "text", "text": "Je ne peux pas t'aider : I can't help with that."}]}})
assert not vrai_refus({"type": "user", "message": {"stop_reason": "refusal"}})


def refus_transcripts(jours):
    """(total, par jour, sessions touchees) depuis les transcripts Claude."""
    limite = time.time() - jours * 86400
    par_jour, sessions, vus = collections.Counter(), set(), set()
    for f in glob.glob(os.path.join(PROJETS, "*", "*.jsonl")):
        if os.path.getmtime(f) < limite:
            continue
        try:
            for l in open(f, errors="ignore"):
                if '"refusal"' not in l and '"isApiErrorMessage":true' not in l and "REFUS_MODELE" not in l:
                    continue
                try:
                    d = json.loads(l)
                except Exception:
                    continue
                if not vrai_refus(d):
                    continue
                # Une requete est recopiee dans les sessions reprises : compter une fois.
                cle = d.get("requestId") or (d.get("message") or {}).get("id") or d.get("uuid")
                t = horodatage(d.get("timestamp", ""))
                if cle in vus or not t or t < limite:
                    continue
                vus.add(cle)
                par_jour[time.strftime("%Y-%m-%d", time.localtime(t))] += 1
                sessions.add(f)
        except OSError:
            continue
    return sum(par_jour.values()), par_jour, len(sessions)


def compte_journal(chemin, motif, jours):
    limite = time.time() - jours * 86400
    n = 0
    try:
        for l in open(chemin, errors="ignore"):
            # Date de la ligne, pas mtime du fichier (alerte fausse du 2026-11-25).
            t = horodatage(l[:24])
            if t and t >= limite and motif.search(l):
                n += 1
    except OSError:
        pass
    return n


def main():
    jours = int(sys.argv[1]) if len(sys.argv) > 1 and sys.argv[1].isdigit() else 1
    maintenant = time.strftime("%Y-%m-%d %H:%M")
    print(f"BOUCLIER CLAUDE · {maintenant} · fenetre {jours} j\n")

    try:
        n_mots = len(json.load(open(CONFIG)).get("mots", []))
        print(f"Config mots sensibles : {CONFIG} ({n_mots} mots, relu a chaud, 30 s)")
    except Exception as e:
        print(f"Config : ILLEISIBLE ({e})")

    n_filtre = compte_journal(LOG_SENSIBLES, re.compile(r"n=\d+"), jours)
    print(f"Filtre du proxy : {n_filtre} mots reformules sur {jours} j")

    total, par_jour, sessions = refus_transcripts(jours)
    print(f"Vrais refus (alerte API, autre modele propose) : {total} ({sessions} sessions)")
    for j in sorted(par_jour):
        print(f"  {j} : {par_jour[j]}")

    n_repli = compte_journal(DISPATCH, re.compile(r"repli opus"), jours)
    n_refus_topic = compte_journal(DISPATCH, re.compile(r"refus detecte"), jours)
    print(f"Replis Opus 4.8 : {n_repli} · refus attrapes avant repli : {n_refus_topic}")

    try:
        n_lecons = len([l for l in open(LECONS) if l.startswith("- ")])
        print(f"Lecons injectees a Claude : {n_lecons} ({LECONS})")
    except OSError:
        print("Lecons : fichier absent (aucune lecons en core)")

    seuil = 30
    if total > seuil:
        print(f"\nANOMALIE : {total} refus > seuil {seuil} sur {jours} j : regarder refus-apprendre.py")
    return 0


if __name__ == "__main__":
    sys.exit(main())
