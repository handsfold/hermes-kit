#!/usr/bin/env python3
"""Dépôt principal : une seule session à la fois (plan chantier robuste 2026-12-03, point 4).

PreToolUse Edit|Write|MultiEdit, dépôts de Projets/business et Projets/perso.
Pour Bash, la même vérification s'applique aux chemins écrits par la commande (redirection > et >>, tee, sed -i, mv, cp, rm).
- Copie de travail secondaire (worktree) : toujours libre.
- Dépôt principal : chaque écriture est notée (session, heure) dans un registre.
  Si une AUTRE session y a écrit depuis moins de 20 min, l'écriture est refusée :
  (04/12) sauf si son processus `claude` est mort (PID + heure de démarrage) ou si elle a fini
  (SessionEnd, SubagentStop) : la fin libère le dépôt tout de suite.
  il faut passer par un worktree isolé.
  Sous claude-proxy (un `claude -p` par tour) : l'entrée porte aussi PROXY_TOUR ; elle n'est morte
  que si le `claude` est mort ET qu'aucun processus ne garde ce tour dans son environnement
  (enfants lancés par le tour, hors navigateurs et démons partagés).
  Échappatoire : `touch <gitdir>/petite-correction` (valable 15 min), seulement pour un fichier
  que l'autre session n'a pas modifié, jamais pour une action sur le dépôt entier (git checkout...).
- Au-delà de 10 fichiers non commités : rappel non bloquant.
Toute erreur interne laisse passer (sortie 0, rien sur stdout).
"""
import fcntl
import json
import os
import re
import shlex
import subprocess
import sys
import time

RACINES = [os.path.expanduser(f"~/Bureau/Projets/{u}/") for u in ("business", "perso")]
REGISTRE = os.environ.get("DEPOT_REGISTRE", os.path.expanduser("~/.claude/depots-sessions.json"))
SEUIL = 10
FENETRE = 20 * 60  # une session est "active" sur un dépôt 20 min après sa dernière écriture
ECHAPPATOIRE = 15 * 60
JOURNAL = os.environ.get("DEPOT_JOURNAL", os.path.expanduser("~/.claude/depots-journal.log"))
PROXY = "claude-proxy/server.js"
REDIRECTION = re.compile(r"^\d*&?>>?(.*)$")


def git(cwd, *a):
    r = subprocess.run(["git", "-C", cwd, *a], capture_output=True, text=True, timeout=0.5)
    return r.stdout if r.returncode == 0 else ""


def ident(pid):
    """[pid, heure de démarrage] : un PID réutilisé n'a pas la même heure (04/12)."""
    try:
        champs = open(f"/proc/{pid}/stat").read().rsplit(")", 1)[1].split()
        return [int(pid), champs[19]], int(champs[1]), open(f"/proc/{pid}/comm").read().strip()
    except (OSError, ValueError, IndexError):
        return None, 0, ""


def _pere_claude():
    p = os.getppid()
    while p > 1:
        _, p2, comm = ident(p)
        if comm == "claude":
            return p2
        p = p2
    return 0


def proprio(e=None):
    """Identité du processus `claude` qui porte la session, sinon None (Hermes gateway : vivant plus
    longtemps que ses sessions, sa vie ne prouve rien ; l'entrée garde alors la fenêtre de 20 min).
    Sous claude-proxy avec PROXY_TOUR : [pid, début, tour], le tour survit au `claude -p` (04/12)."""
    # Hermes natif : garde-claude.py fournit [pid, début] du processus Hermes ; on_session_end libère (04/12)
    hp = (e or {}).get("hermes_proc")
    if isinstance(hp, list) and len(hp) == 2:
        return [int(hp[0]), str(hp[1])]
    p = os.getppid()
    while p > 1:
        i, p2, comm = ident(p)
        if comm == "claude":
            # proxy : un `claude -p` par tour, sa mort seule n'est pas la fin ; on suit le tour (04/12)
            if PROXY in _cmdline(p2):
                return i + [os.environ["PROXY_TOUR"]] if "PROXY_TOUR" in os.environ else None
            return i
        p = p2
    return None


def _cmdline(pid):
    try:
        return open(f"/proc/{pid}/cmdline", "rb").read().decode(errors="replace")
    except OSError:
        return ""


def mort(i):
    """Vrai seulement sur preuve : /proc absent, zombie, ou PID repris par un autre processus.
    Entrée du proxy [pid, début, tour] : il faut en plus qu'aucun processus ne porte encore ce tour."""
    if not i:
        return False
    try:
        champs = open(f"/proc/{i[0]}/stat").read().rsplit(")", 1)[1].split()
    except FileNotFoundError:
        champs = None
    except OSError:
        return False  # lecture refusée : rien de prouvé, la protection reste
    if champs and champs[0] not in "ZX" and champs[19] == i[1]:
        return False
    return len(i) <= 2 or not _porteur_vivant(f"PROXY_TOUR={i[2]}".encode())


IGNORES = re.compile(r"chrome|chromium|opencli/dist/src/daemon|--chrome-native-host|claude-mem")
SHELLS = {"bash", "sh", "dash", "zsh", "fish"}


def _au_repos(pid):
    """tmux, ou shell interactif sans script (-bash, bash -i) : il attend, il ne travaille pas.
    Ce qu'il lance porte le tour à son tour et compte (04/12, verrou du tour 0ae2581f)."""
    argv = _cmdline(pid).split("\0")
    nom = os.path.basename(argv[0]).lstrip("-")
    return nom.startswith("tmux") or (nom in SHELLS and all(a.startswith("-") and a != "-c" for a in argv[1:] if a))


def _porteur_vivant(cle, exclu=None):
    """Un processus (hors moi, `exclu`, navigateurs et démons partagés qui héritent l'environnement)
    porte-t-il `cle` (b"PROXY_TOUR=..." ou b"HERMES_SESSION_ID=...") dans son environnement ?"""
    moi, p = {os.getpid(), exclu}, os.getppid()
    while p > 1:  # mes ancêtres (relais garde-claude.py) héritent la clé sans travailler pour le tour
        moi.add(p); p = ident(p)[1]
    for pid in filter(str.isdigit, os.listdir("/proc")):
        if int(pid) in moi:
            continue
        try:
            if cle not in open(f"/proc/{pid}/environ", "rb").read().split(b"\0"):
                continue
        except OSError:
            continue  # environ illisible ou processus disparu : ignoré
        if not IGNORES.search(_cmdline(pid)) and not _au_repos(pid):
            return True
    return False


def purger(reg, now):
    """Enlève les entrées échues (20 min) et celles d'une session dont le processus est mort (04/12)."""
    proc = reg.pop("#proc", {})
    morts = {s for s, i in proc.items() if mort(i)}
    proc = {s: i for s, i in proc.items() if s not in morts}
    garde = lambda s, t: now - t < FENETRE and s not in morts
    fich = {c: v for c, v in reg.pop("#fichiers", {}).items() if garde(v[0], v[1])}
    reg = {d: {s: t for s, t in ss.items() if garde(s, t)} for d, ss in reg.items()}
    return reg, fich, proc


def ecrire(reg, fich, proc):
    reg = {d: ss for d, ss in reg.items() if ss}
    if fich:
        reg["#fichiers"] = fich
    vus = {s for ss in reg.values() for s in ss} | {v[0] for v in fich.values()}
    proc = {s: i for s, i in proc.items() if s in vus}
    if proc:
        reg["#proc"] = proc
    tmp = REGISTRE + ".tmp"
    json.dump(reg, open(tmp, "w"))
    os.replace(tmp, REGISTRE)


def charger():
    try:
        return json.load(open(REGISTRE))
    except (OSError, ValueError):
        return {}


def liberer(e):
    """SessionEnd : toute la session ; SubagentStop : ce sous-agent. Libère ses dépôts tout de suite."""
    sid = str(e.get("session_id", "?"))
    if e.get("hook_event_name") == "SessionEnd" and not e.get("hermes_proc") and PROXY in _cmdline(_pere_claude()):
        return  # fin d'un tour du proxy, pas de la session : des enfants du tour peuvent encore écrire
    hp = e.get("hermes_proc")
    if e.get("hook_event_name") == "SessionEnd" and hp and \
            _porteur_vivant(f"HERMES_SESSION_ID={sid.removeprefix('hermes:')}".encode(), int(hp[0])):
        journaliser(f"fin-tour-hermes retenue session={sid} enfant actif")
        return  # un processus de fond du tour Hermes vit encore : fenêtre de 20 min ou mort du gateway
    fin = (lambda s: s.rsplit(":", 1)[0] == sid) if e.get("hook_event_name") == "SessionEnd" else \
          (lambda s: s == f"{sid}:{e.get('agent_id', '')}")
    with open(REGISTRE + ".lock", "w") as verrou:
        fcntl.flock(verrou, fcntl.LOCK_EX)
        reg, fich, proc = purger(charger(), time.time())
        reg = {d: {s: t for s, t in ss.items() if not fin(s)} for d, ss in reg.items()}
        fich = {c: v for c, v in fich.items() if not fin(v[0])}
        ecrire(reg, fich, proc)


def noter(depot, moi, chemin, libre=False, e=None):
    """Note l'écriture de `moi` et rend l'autre session qui bloque (ou None).
    Sans échappatoire : toute autre session active sur le dépôt bloque.
    Avec échappatoire : seule bloque l'autre session qui a écrit CE fichier (03/12) ;
    la petite correction n'inscrit pas `moi` sur le dépôt, pour ne pas bloquer l'autre."""
    now = time.time()
    with open(REGISTRE + ".lock", "w") as verrou:
        fcntl.flock(verrou, fcntl.LOCK_EX)
        reg, fich, proc = purger(charger(), now)
        autres = [s for s, t in reg.get(depot, {}).items() if s != moi]
        tenu = fich.get(chemin, [moi])[0]
        bloque = (tenu if tenu != moi else None) if libre else (autres[0] if autres else None)
        if not bloque:
            fich[chemin] = [moi, now]
            if not libre:
                reg.setdefault(depot, {})[moi] = now
            i = proprio(e)
            if i:
                proc[moi] = i
            else:
                proc.pop(moi, None)  # sans identité prouvable : fenêtre de 20 min
        ecrire(reg, fich, proc)
    return bloque


def journaliser(msg):
    with open(JOURNAL, "a") as f:
        f.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')} {msg}\n")


def verifier(chemin, e):
    """Rend le JSON à imprimer (refus, ou rappel non bloquant) pour une écriture dans `chemin`, sinon None."""
    chemin = os.path.realpath(chemin)
    if not chemin.startswith(tuple(os.path.realpath(r) + "/" for r in RACINES)):
        return None
    d = os.path.dirname(chemin)
    while d != "/" and not os.path.isdir(d):
        d = os.path.dirname(d)
    rep = git(d, "rev-parse", "--absolute-git-dir", "--git-common-dir").split("\n")
    if len(rep) < 2:  # dossier sans git : rien à protéger
        return None
    gd, cd = rep[:2]
    cd = os.path.realpath(os.path.join(d, cd))
    if os.path.realpath(gd) != cd:  # worktree secondaire
        return None
    moi = f"{e.get('session_id', '?')}:{e.get('agent_id', '')}"
    esc = os.path.join(gd, "petite-correction")
    if chemin == os.path.realpath(esc):  # créer l'échappatoire ne doit pas être refusé par elle-même
        return None
    # .motif = action sur le dépôt entier (git checkout, python -c...) : jamais couverte par l'échappatoire
    libre = (os.path.exists(esc) and time.time() - os.path.getmtime(esc) < ECHAPPATOIRE
             and not chemin.endswith("/.motif"))
    autre = noter(cd, moi, chemin, libre, e)
    if libre:
        journaliser(f"petite-correction session={moi} chemin={chemin}" + (f" REFUS tenu par {autre}" if autre else ""))
    if autre:
        racine = os.path.dirname(cd)
        msg = (f"Écriture refusée : une autre session ({autre.split(":")[0][:8]}) écrit dans le dépôt principal "
               f"{racine} depuis moins de 20 min et vit encore. Travaille dans un worktree isolé : reprends celui de ta tâche s'il existe (`git worktree list`), "
               "sinon `git worktree add` ; retire-le en fin de tâche (`git worktree remove`, la branche reste). "
               + (f"La petite correction ne couvre pas ce fichier : l'autre session l'a modifié."
                  if libre else
                  f"Petite correction d'un fichier que l'autre session n'a pas touché : `touch {esc}` puis réessaie."))
        return json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse",
                           "permissionDecision": "deny", "permissionDecisionReason": msg}})
    n = len([l for l in git(d, "status", "--porcelain").splitlines() if l.strip()])
    if n > SEUIL:
        msg = (f"le dépôt principal a {n} fichiers non commités : ne commiter que les tiens ; "
               f"`~/Bureau/Projets/contexte/bin/ranger-depots --appliquer --depot {os.path.dirname(cd)}` range ce qui dort. "
               f"Pas de nouveau worktree pour une petite retouche.")
        return json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "additionalContext": msg}})
    return None


def chemins_bash(commande, cwd):
    """Chemins écrits par une commande Bash : redirections, tee, sed -i, mv, cp, rm."""
    # shortcut: parse précis des cas simples ; le reste passe par ECRITURE + depots_cibles.
    commande = re.sub(r"(?<![\s\d&>])(&?>>?)", r" \1", commande)  # redirection collée : x>f, x&>f
    commande = re.sub(r"(>>?)(?=[^\s>&])", r"\1 ", commande)
    segments, vars_ = [], {}
    for brut in decouper(commande):  # retour ligne compris (03/12 : `cd /tmp\\n...`)
        try:
            segments.append(shlex.split(brut))
        except ValueError:
            segments.append(brut.split())
    chemins = []
    for seg in segments:
        args, i = [], 0
        while i < len(seg):
            m = REDIRECTION.match(seg[i])
            if m:
                cible = m.group(1)
                if not cible and i + 1 < len(seg):
                    i += 1
                    cible = seg[i]
                cible = cible.rstrip(")`")
                cible = _dev(cible)
                if cible and not cible.startswith("&") and cible != "/dev/null" and (cwd or os.path.isabs(cible)):
                    chemins.append(os.path.join(cwd or "/", cible))
            else:
                args.append(seg[i])
            i += 1
        while args and re.match(r"^\w+=", args[0]):  # VAR=x commande
            nom, val = args.pop(0).split("=", 1)
            if not args:
                vars_[nom] = _dev(val)
        if not args:
            continue
        cmd, reste = os.path.basename(args[0]), args[1:]
        if cmd == "cd":  # shortcut: cd suivi dans la commande, pas de pushd ni de sous-shell
            cwd = suivre_cd(cwd, reste[-1] if reste else None)
        elif cwd is None:  # dossier inconnu : seuls les chemins absolus restent suivis
            chemins += [_dev(a) for a in reste if os.path.isabs(_dev(a))]
        elif cmd in ("tee", "mv", "cp", "rm", "touch"):
            pos = [a for a in reste if not a.startswith("-")]
            chemins += [os.path.join(cwd, _dev(a)) for a in (pos[-1:] if cmd == "cp" else pos)]
        elif cmd == "sed" and any(a == "--in-place" or re.match(r"^-[a-zA-Z]*i", a) for a in reste):
            positionnels, script_donne, k = [], False, 0
            while k < len(reste):
                a = reste[k]
                if a in ("-e", "-f", "--expression", "--file"):
                    script_donne = True
                    k += 1
                elif a.startswith(("--expression=", "--file=")):
                    script_donne = True
                elif not a.startswith("-"):
                    positionnels.append(a)
                k += 1
            chemins += [os.path.join(cwd, _dev(a)) for a in (positionnels if script_donne else positionnels[1:])]
    # 28/12 : `S=/tmp/x; … > $S/f` réservait le dépôt courant et refusait les autres sessions.
    # Variable posée dans la commande : résolue ; inconnue : on ne sait pas où, on ne réserve rien.
    nets = []
    for c in chemins:
        while (m := re.search(r"\$(?:\{(\w+)\}|(\w+))", c)) and (m[1] or m[2]) in vars_ and "$" not in vars_[m[1] or m[2]]:
            c = c[:m.start()] + vars_[m[1] or m[2]] + c[m.end():]
            c = re.sub(r"^.*?/(?=/)", "", c)  # cwd + chemin absolu : le chemin absolu gagne
        if not re.search(r"[$`]", c):
            nets.append(c)
    return nets


ECRITURE = re.compile(r"""
    \b(?:tee|truncate|install)\b
  | \bdd\b[^;|]*\bof=
  | \bxargs\b[^;|]*\b(?:rm|mv|cp|tee)\b
  | \bfind\b[^;|]*(?:-delete|-exec(?:dir)?\s+(?:rm|mv))
  | \bln\s+-\w*f
  | \bperl\s+-\w*i
  # seul le code passe a -c compte, pas un texte plus loin (message de commit, 03/12)
  | \bpython\S*\s+-c\s*(?:"[^"]*|'[^']*)(?:open\([^)]*['"][wax+]|write_text|write_bytes|\.write\(|os\.(?:remove|unlink|rename)|shutil\.)
  # 03/12 : changer de branche (checkout -b, switch) déplace aussi la session voisine
  | \bgit\s+(?:-[Cc]\s+\S+\s+)*(?:checkout|switch|restore|reset\s+--hard|clean|merge|pull|rebase|cherry-pick|revert|am|apply|rm|mv|stash(?!\s+(?:list|show)))(?![\w-])
  | \beval\s+["']?[^"';&|]*(?:\$\(|`)
""", re.X | re.S)

# 03/12 : add -A, add ., commit -a prennent aussi les fichiers de la session voisine ; un chemin nommé reste libre.
# Lu sur la commande sans le texte entre guillemets : `commit -m 'fix -a'` reste libre.
GIT_LARGE = re.compile(r"\bgit\s+(?:-[Cc]\s+\S+\s+)*(?:add\b[^;&|\n]*?\s(?:-\w*[Au]\w*|--all|--update|\.|\*|:/)(?=\s|$)"
                       r"|commit\b[^;&|\n]*?\s(?:-\w*a\w*|--all)(?=\s|$))")


# texte envoyé à un shell ou un interpréteur (curl | bash, | env python3) : contenu inconnu, compté comme écriture
# 29/12 : un tiers des refus étaient faux : `PY=…/bin/python`, `grep -E 'js|sh|css'`, `python3 -V` n'écrivent rien.
INTERPRETE = re.compile(r"""
    (?:^|[|;&\n(])\s*\(?\s*(?:(?:sudo|env|nice|xargs|ssh\s+\S+)\s+(?:-\S+\s+)*)*(?:[^\s=]*/)?
    (?:(?:ba|z|da|k)?sh|python[\d.]*|perl|ruby|node)(?:\s+-(?!V\b)\w+)*\s*(?:-\s*)?\)?\s*(?=$|[;&|\n)]|<<<)
""", re.X)


def interprete(texte):
    """Envoi à un interpréteur, hors texte cité. Au moindre doute sur les guillemets, on regarde tout."""
    if re.search(r"\$\(|`|<<", texte):  # du code peut vivre entre guillemets, ou une apostrophe dans un heredoc
        return INTERPRETE.search(texte)
    # lu ligne par ligne ET d'un bloc : une apostrophe de commentaire ne doit pas cacher la ligne suivante
    return any(INTERPRETE.search(re.sub(m, "''", texte, flags=re.S)) for m in (
        r"""\\.|'[^'\n]*'|"(?:[^"\\\n]|\\.)*\"""", r"""\\.|'[^']*'|"(?:[^"\\]|\\.)*\""""))


def ecrit(texte):
    return (ECRITURE.search(texte) or interprete(texte)
            or GIT_LARGE.search(re.sub(r"'[^']*'|\"[^\"]*\"", "''", texte)))


def scripts_lances(commande, cwd):
    """Contenu des scripts shell lancés (bash x.sh, source, ., ./x.sh, bash < x.sh), pour les analyser aussi."""
    # shortcut: chemin lu depuis le dossier de départ, sans suivre les cd ; 1 niveau ; scripts Python non lus
    out = []
    for brut in decouper(commande):
        try:
            t = shlex.split(brut)
        except ValueError:
            continue
        while t and re.match(r"^\w+=", t[0]):
            t.pop(0)
        if not t:
            continue
        if t[0].endswith((".sh", ".bash")):
            cands = t[:1]
        elif os.path.basename(t[0]) in ("source", ".", "bash", "sh", "zsh", "dash", "ksh"):
            cands = [a for a in t[1:] if not a.startswith("-") and a != "<"][:1]
        else:
            cands = []
        for c in cands:
            f = os.path.join(cwd or "/", _dev(c))
            try:
                if os.path.getsize(f) < 200_000:
                    out.append(open(f, errors="replace").read())
            except OSError:
                pass
    return out


def _dev(chemin):
    """~ et $HOME/$VAR developpes, comme le ferait le shell."""
    return os.path.expandvars(os.path.expanduser(chemin))


def decouper(commande):
    """Segments d'une commande, coupés sur && || ; | et retour ligne hors guillemets."""
    out, seg, q, i = [], "", "", 0
    while i < len(commande):
        c = commande[i]
        if q:
            q = "" if c == q else q
        elif c in "'\"":
            q = c
        elif commande.startswith(("&&", "||"), i) or c in ";|\n":
            out.append(seg)
            seg = ""
            i += 2 if commande.startswith(("&&", "||"), i) else 1
            continue
        seg += c
        i += 1
    return out + [seg]


def suivre_cd(cwd, cible):
    """Dossier après `cd cible` ; None si inconnu (variable, sous-shell, cd -)."""
    cible = _dev((cible or "~").strip("'\""))
    if re.search(r"[$`]", cible) or cible == "-":
        return None  # shortcut: dossier calculé au lancement, ses écritures relatives ne sont pas suivies
    cible = _dev(cible)
    return cible if os.path.isabs(cible) else (os.path.join(cwd, cible) if cwd else None)


# corps d'un heredoc, ligne d'en-tete gardee : `cat > f <<E` reste une ecriture
HEREDOC = re.compile(r"(<<-?\s*['\"]?(\w+)['\"]?[^\n]*)\n.*?\n\s*\2\s*(?=\n|$)", re.S)


SOUS_SHELL = re.compile(r"""(?:\b(?:(?:ba|z|da)?sh\s+(?:-\w+\s+)*-\w*c|eval|(?:ba|z|da)?sh\s*<<<)\s*"""
                        r"""|\b(?:echo|printf)\s+(?=['"][^|]*\|\s*(?:(?:sudo|env)\s+)*(?:\S*/)?(?:ba|z|da)?sh\s*(?:$|[;&|\n)])))"""
                        r"""(?:'([^']*)'|"((?:[^"\\]|\\.)*)")(?:\s*\|\s*(?:(?:sudo|env)\s+)*(?:\S*/)?(?:ba|z|da)?sh\b)?""")


def _code(m):
    code = m.group(1) if m.group(1) is not None else re.sub(r"\\(.)", r"\1", m.group(2))
    # eval d'un texte calculé ($(...) ou `...`) : gardé tel quel, ECRITURE le refuse
    return m.group(0) if m.group(0).startswith("eval") and re.search(r"\$\(|`", code) else code


def deplier(commande):
    """`bash -c 'code'` devient `code` (03/12 : le code entre guillemets échappait au garde-fou)."""
    for _ in range(3):  # shortcut: 3 niveaux d'imbrication au plus
        neuf = SOUS_SHELL.sub(_code, commande)
        if neuf == commande:
            break
        commande = neuf
    return commande


def depots_cibles(commande, cwd):
    """Dossiers visés par les segments qui écrivent : dossier courant suivi au fil des `cd`,
    chemins absolus ou ~ et `git -C` (03/12 : un `cd` au milieu de la commande compte)."""
    cibles = []
    for seg in decouper(commande):
        m = re.match(r"\s*cd(?:\s+(?:--\s+)?(\S+))?\s*$", seg)
        if m:
            cwd = suivre_cd(cwd, m.group(1))
            continue
        if not ecrit(seg):
            continue
        if cwd:
            cibles.append(cwd)
        for m in re.finditer(r"""(?:^|[\s='"(])(~?/[^\s'"|;&)<>]*)""", seg):
            cibles.append(_dev(m.group(1)))
        for m in re.finditer(r"\bgit\s+-C\s+(\S+)", seg):
            d = suivre_cd(cwd, m.group(1))
            if d:
                cibles.append(d)
    return [c.rstrip("/") + "/.motif" for c in cibles]


def main():
    try:
        e = json.load(sys.stdin)
        if e.get("hook_event_name") in ("SessionEnd", "SubagentStop"):
            return liberer(e)
        ti = e.get("tool_input", {})
        if e.get("tool_name") == "Bash":
            cmd, cwd = ti.get("command", ""), e.get("cwd") or os.getcwd()
            cmd = HEREDOC.sub(r"\1", cmd)  # le corps d'un heredoc est du texte, pas des commandes (03/12)
            cmd += "".join("\n" + HEREDOC.sub(r"\1", c) for c in scripts_lances(cmd, cwd))
            cmd = deplier(cmd)
            cibles = chemins_bash(cmd, cwd)
            if ecrit(cmd):  # shortcut: faux positifs possibles (ex. grep ">" dans un dépôt tenu)
                cibles += depots_cibles(cmd, cwd)
            sorties = [verifier(c, e) for c in cibles]
            sorties = [s for s in sorties if s]
            refus = [s for s in sorties if '"deny"' in s]
            sortie = (refus or sorties or [None])[0]
        else:
            sortie = verifier(ti.get("file_path", ""), e)
        if sortie:
            print(sortie)
    except Exception as x:
        try:
            journaliser(f"erreur {type(x).__name__}: {x}")
        except Exception:
            pass


main()
