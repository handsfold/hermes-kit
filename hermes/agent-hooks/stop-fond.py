#!/usr/bin/env python3
"""Hook Hermes `agent_loop_stopped` : /stop coupe AUSSI les taches de fond du topic.

Ne 2026-09-24 : USER tape /stop, le tour s'arrete, mais une boucle de tests et un
collecteur `agent-fond` continuent de bouger la souris. Le proxy tue le groupe
du tour ; ce qui en sort par setsid (outil Bash de Claude Code, agent-fond)
survit.

Tout process lance par un tour herite de HERMES_TOPIC=<thread> (pose par
claude-proxy au spawn). On tue donc chaque process qui porte le topic arrete.
Epargnes : Chrome, le demon opencli, Xvfb (partages entre topics).

Usage manuel : stop-fond.py --topic 10021 [--essai]   (--essai : liste sans tuer)
Journal : ~/.hermes/logs/stop-fond.log
"""
import json, os, re, signal, sys, time

EPARGNES = re.compile(r"chrome|chromium|opencli.*daemon|daemon.*opencli|Xvfb|hermes.*gateway|claude-proxy/server")
JOURNAL = os.path.expanduser("~/.hermes/logs/stop-fond.log")


def topic_du_hook():
    try:
        d = json.load(sys.stdin)
    except Exception:
        return None
    # Désarme la reprise native avant toute fin de tour arrêtée par USER.
    try:
        import subprocess
        from pathlib import Path
        home = Path.home() / '.hermes'
        subprocess.run([str(home / 'hermes-agent/venv/bin/python'),
                        str(home / 'agent-hooks/continuite.py'), '--stop'],
                       input=json.dumps(d), text=True, capture_output=True, timeout=2, check=True)
    except Exception as exc:
        print('pause continuité non confirmée : ' + type(exc).__name__, file=sys.stderr)
    cle = str((d.get("extra") or {}).get("session_key") or d.get("session_key") or d.get("session_id") or "")
    nombres = re.findall(r"-?\d+", cle)
    # cle du type agent:main:telegram:group:-100XXXXXXXXXX:10021 : le thread est le dernier nombre positif
    for n in reversed(nombres):
        if not n.startswith("-"):
            return n
    return None


def cibles(topic):
    moi = os.getpid()
    trouves = []
    for p in os.listdir("/proc"):
        if not p.isdigit() or int(p) == moi:
            continue
        try:
            env = open(f"/proc/{p}/environ", "rb").read().split(b"\0")
            if f"HERMES_TOPIC={topic}".encode() not in env:
                continue
            argv = open(f"/proc/{p}/cmdline", "rb").read().split(b"\0")
            cmd = b" ".join(argv).decode(errors="replace").strip()
            tete = b" ".join(argv[:2]).decode(errors="replace")  # l'executable, pas le prompt
        except OSError:
            continue
        if EPARGNES.search(tete):
            continue
        trouves.append((int(p), cmd[:120]))
    return trouves


def main():
    args = sys.argv[1:]
    topic = args[args.index("--topic") + 1] if "--topic" in args else topic_du_hook()
    essai = "--essai" in args
    if not topic:
        return 0
    liste = cibles(topic)
    if essai:
        for pid, cmd in liste:
            print(pid, cmd)
        return 0
    for pid, _ in liste:
        try:
            os.kill(pid, signal.SIGTERM)
        except OSError:
            pass
    time.sleep(2)
    for pid, _ in liste:
        try:
            os.kill(pid, signal.SIGKILL)
        except OSError:
            pass
    os.makedirs(os.path.dirname(JOURNAL), exist_ok=True)
    with open(JOURNAL, "a") as j:
        j.write(f"{time.strftime('%F %T')} topic {topic} : {len(liste)} process tues\n")
        for pid, cmd in liste:
            j.write(f"  {pid} {cmd}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
