#!/usr/bin/env python3
"""Hook pre_llm_call : au PREMIER tour d'une session, rappelle que le topic a un passe.

Pourquoi il existe. Le 2026-09-06, USER ouvre un topic et demande « Tout a fini ? ».
L'agent, session neuve, repond « la session a ete remise a zero ce soir, donc non,
je ne sais pas de quoi tu parles ». USER enchaine : « Pourquoi ca se remet a zero a
chaque fois et pourquoi tu n'as pas le contexte des topics precedents ? ». La regle
« session_search d'abord, jamais je-ne-sais-pas a sec » etait pourtant ecrite noir
sur blanc dans contexte/INDEX.md. Une fiche lue a la demande ne protege pas un
reflexe de premier tour : il faut l'injecter au moment exact ou il se declenche.

Ce que fait le hook. Il ne parle QUE si deux conditions sont reunies :
  1. c'est le premier tour de cette session (aucune ligne dans qg.db.topics) ;
  2. le meme fil Telegram (chat_id, thread_id) a deja porte d'autres sessions.
Sinon il se tait, et ne coute rien. Un topic reellement neuf ne declenche rien :
l'agent n'est pas invite a chercher un passe qui n'existe pas.

Contrat : stdin = JSON du gateway, stdout = {"context": "..."} ou rien.
Ne doit JAMAIS lever ni ralentir : en cas de doute il se tait.
"""
import json
import os
import re
import sqlite3
import sys
import time

DB = os.path.expanduser("~/.hermes/qg.db")
SESSIONS = os.path.expanduser("~/.hermes/sessions/sessions.json")
MAX_SESSIONS = 3
COUPE = 200


def origine(sid):
    """session_id -> (chat_id, thread_id). Meme source que qg-collecter.py."""
    try:
        with open(SESSIONS) as f:
            d = json.load(f)
    except Exception:
        return None
    for v in (d or {}).values():
        # Depuis la mise a jour du 2026-09-18, le gateway ecrit une cle
        # "_README" dont la valeur est une chaine. Sans ce filtre, v.get()
        # levait AttributeError et le hook mourait sans rien deposer : aucun
        # rapport de topic n'est remonte au QG du 18/09 au 01/10.
        if not isinstance(v, dict):
            continue
        if v.get("session_id") != sid:
            continue
        o = v.get("origin") or {}
        cid = str(o.get("chat_id") or "")
        tid = "" if o.get("thread_id") is None else str(o.get("thread_id"))
        return (cid, tid) if cid else None
    return None


def age(ts):
    if not ts:
        return "date inconnue"
    d = max(0.0, time.time() - float(ts))
    if d < 3600:
        return f"il y a {int(d // 60)} min"
    if d < 86400:
        return f"il y a {int(d // 3600)} h"
    return f"il y a {int(d // 86400)} j"


BRUIT = re.compile(r"\[(?:Note|System note|Your active task list|IMPORTANT)[^\]]*\]\s*|\[Vin\]\s*")


def court(t):
    """Retire les bandeaux techniques : ils occupent la place sans rien dire du fil."""
    t = " ".join(BRUIT.sub("", t or "").split())
    return t[:COUPE] + ("..." if len(t) > COUPE else "")


def bloc(sid):
    c = sqlite3.connect(f"file:{DB}?mode=ro", uri=True, timeout=1.5)
    try:
        # Condition 1 : premier tour. qg-collecter.py ecrit la ligne APRES le tour,
        # donc son absence est la signature fiable d'une session qui commence.
        vu = c.execute(
            "SELECT tours FROM topics WHERE session_id = ?", (sid,)
        ).fetchone()
        if vu and (vu[0] or 0) > 0:
            return None

        org = origine(sid)
        if not org:
            return None
        cid, tid = org

        # Condition 2 : ce fil a un passe, porte par d'autres sessions.
        lignes = c.execute(
            "SELECT nom_infere, derniere_activite, tours, dernier_message, "
            "derniere_reponse FROM topics WHERE chat_id = ? AND thread_id = ? "
            "AND session_id != ? AND tours > 0 "
            "ORDER BY derniere_activite DESC LIMIT ?",
            (cid, tid, sid, MAX_SESSIONS),
        ).fetchall()
    finally:
        c.close()

    if not lignes:
        return None

    nom = next((l[0] for l in lignes if l[0]), None)
    total = sum((l[2] or 0) for l in lignes)
    titre = f"« {nom} »" if nom else f"thread {tid or 'principal'}"

    corps = [
        f"Tu ouvres une session NEUVE, mais pas un sujet neuf. Le fil {titre} porte "
        f"deja {len(lignes)} session(s) anterieure(s) et {total} tours au total. "
        "Ce que tu ne vois pas ici a bien eu lieu.",
        "",
        "Dernieres traces connues de ce fil :",
    ]
    for nm, act, tours, msg, rep in lignes:
        corps.append(f"- {age(act)}, {tours or 0} tours - USER : {court(msg) or '(?)'}")
        if rep:
            corps.append(f"  toi : {court(rep)}")
    corps += [
        "",
        "Donc : si USER suppose du contexte anterieur (« tout a fini ? », « on en est "
        "ou ? », « tu as deploye ? »), appelle `session_search` AVANT de repondre, et "
        "verifie l'etat reel sur la machine. Ne reponds jamais « je ne sais pas de quoi "
        "tu parles » ni « la session a ete remise a zero » : c'est faux, et c'est "
        "exactement ce que USER t'a reproche le 2026-09-06.",
    ]
    return "<fil-de-ce-topic>\n" + "\n".join(corps) + "\n</fil-de-ce-topic>"


def main():
    try:
        p = json.loads(sys.stdin.read() or "{}")
    except Exception:
        return 0
    sid = (p.get("session_id") or "").strip()
    if not sid:
        return 0
    try:
        b = bloc(sid)
    except Exception:
        return 0
    if b:
        print(json.dumps({"context": b}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception:
        sys.exit(0)
