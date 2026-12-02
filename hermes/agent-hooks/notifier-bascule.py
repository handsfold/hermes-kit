#!/usr/bin/env python3
"""Hook post_llm_call : dit dans le chat quand Hermes a bascule de modele.

Demande de USER (2026-11-22) : « ça aurait dû me dire quand ça bascule dans le
chat ». Hermes ecrit une ligne stable dans agent.log :
  Fallback activated: <modele_demande> → <modele_servi> (<provider>)
Ce hook la relit pour la session du tour et l'envoie en message court dans le
meme topic (ou la meme discussion privee). Une seule fois par tour.
"""
import json
import os
import re
import sys
import time
import urllib.parse
import urllib.request

HERMES = os.path.expanduser("~/.hermes")
JOURNAL = os.path.join(HERMES, "logs", "agent.log")
SESSIONS = os.path.join(HERMES, "sessions", "sessions.json")
ETAT = os.path.join(HERMES, "cache", "bascule-notifiee.json")
MOTIF = re.compile(r"Fallback activated: (.+?) → (.+?) \((\w[\w.-]*)\)")


def trace(msg):
    try:
        with open(os.path.join(HERMES, "qg-file.log"), "a") as f:
            f.write("{} BASCULE {}\n".format(time.strftime("%F %T"), msg))
    except Exception:
        pass


def token():
    for ligne in open(os.path.join(HERMES, ".env"), encoding="utf-8"):
        if ligne.startswith("TELEGRAM_BOT_TOKEN="):
            return ligne.split("=", 1)[1].strip().strip("\"'")
    return ""


def cible(sid):
    """chat_id et thread_id de la session, via sessions.json puis la cle."""
    try:
        d = json.load(open(SESSIONS))
    except Exception:
        d = {}
    for v in (d or {}).values():
        if not isinstance(v, dict) or v.get("session_id") != sid:
            continue
        o = v.get("origin") or {}
        return str(o.get("chat_id") or ""), str(o.get("thread_id") or "")
    if "telegram" in (sid or ""):
        parts = sid.split(":")
        if "telegram" in parts:
            reste = parts[parts.index("telegram") + 1:]
            if reste and reste[0] in ("group", "dm", "channel"):
                reste = reste[1:]
            if len(reste) >= 2:
                return reste[0], reste[1]
    return "", ""


def envoyer(token_bot, chat, thread, texte):
    data = {"chat_id": chat, "text": texte, "disable_notification": "true"}
    if thread and thread not in ("", "None", "0"):
        data["message_thread_id"] = thread
    req = urllib.request.Request(
        "https://api.telegram.org/bot{}/sendMessage".format(token_bot),
        data=urllib.parse.urlencode(data).encode(),
        headers={"Content-Type": "application/x-www-form-urlencoded"})
    with urllib.request.urlopen(req, timeout=15) as r:
        return r.status


def main():
    try:
        p = json.load(sys.stdin)
    except Exception:
        return 0
    sid = p.get("session_id") or ""
    if not sid:
        return 0
    # Une ligne recente (15 min) qui concerne cette session.
    try:
        lignes = open(JOURNAL, encoding="utf-8", errors="replace").readlines()[-4000:]
    except Exception:
        return 0
    trouve = None
    for ligne in reversed(lignes):
        if "[" + sid + "]" not in ligne or "Fallback activated" not in ligne:
            continue
        m = MOTIF.search(ligne)
        if m:
            trouve = (m.group(1), m.group(2), m.group(3), ligne[:19])
            break
    if not trouve:
        return 0
    dem, servi, fournisseur, horodatage = trouve
    if horodatage[:13] != time.strftime("%Y-%m-%d %H"):
        return 0
    try:
        etat = json.load(open(ETAT))
    except Exception:
        etat = {}
    cle = sid + "|" + horodatage
    if etat.get(sid) == horodatage:
        return 0
    chat, thread = cible(sid)
    if not chat:
        trace("pas de chat pour {}".format(sid))
        return 0
    texte = ("Bascule de modele : {} a renvoye une erreur, la reponse vient de "
             "{} ({}).").format(dem, servi, fournisseur)
    try:
        envoyer(token(), chat, thread, texte)
        etat[sid] = horodatage
        open(ETAT, "w").write(json.dumps(etat))
        trace("notifie {} -> {}".format(sid, servi))
    except Exception as e:
        trace("envoi echoue {} : {!r}".format(sid, e))
    return 0


if __name__ == "__main__":
    sys.exit(main())
