#!/usr/bin/env python3
"""Dépôt principal : une seule session à la fois (plan chantier robuste 2026-12-03, point 4).

PreToolUse Edit|Write|MultiEdit, dépôts de Projets/business et Projets/perso.
Pour Bash, la même vérification s'applique aux chemins écrits par la commande (redirection > et >>, tee, sed -i, mv, cp, rm).
- Copie de travail secondaire (worktree) : toujours libre.
- Dépôt principal : chaque écriture est notée (session, heure) dans un registre.
  Si une AUTRE session y a écrit depuis moins de 20 min, l'écriture est refusée :
  il faut passer par `chantier lancer` (worktree isolé).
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
REDIRECTION = re.compile(r"^\d*&?>>?(.*)$")


def git(cwd, *a):
    r = subprocess.run(["git", "-C", cwd, *a], capture_output=True, text=True, timeout=0.5)
    return r.stdout if r.returncode == 0 else ""


def noter(depot, moi, chemin, libre=False):
    """Note l'écriture de `moi` et rend l'autre session qui bloque (ou None).
    Sans échappatoire : toute autre session active sur le dépôt bloque.
    Avec échappatoire : seule bloque l'autre session qui a écrit CE fichier (03/12) ;
    la petite correction n'inscrit pas `moi` sur le dépôt, pour ne pas bloquer l'autre."""
    now = time.time()
    with open(REGISTRE + ".lock", "w") as verrou:
        fcntl.flock(verrou, fcntl.LOCK_EX)
        try:
            reg = json.load(open(REGISTRE))
        except (OSError, ValueError):
            reg = {}
        fich = {c: v for c, v in reg.pop("#fichiers", {}).items() if now - v[1] < FENETRE}
        reg = {d: {s: t for s, t in ss.items() if now - t < FENETRE} for d, ss in reg.items()}
        autres = [s for s, t in reg.get(depot, {}).items() if s != moi]
        tenu = fich.get(chemin, [moi])[0]
        bloque = (tenu if tenu != moi else None) if libre else (autres[0] if autres else None)
        if not bloque:
            fich[chemin] = [moi, now]
            if not libre:
                reg.setdefault(depot, {})[moi] = now
        reg = {d: ss for d, ss in reg.items() if ss}
        if fich:
            reg["#fichiers"] = fich
        tmp = REGISTRE + ".tmp"
        json.dump(reg, open(tmp, "w"))
        os.replace(tmp, REGISTRE)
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
    gd, cd = git(d, "rev-parse", "--absolute-git-dir", "--git-common-dir").split("\n")[:2]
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
    autre = noter(cd, moi, chemin, libre)
    if libre:
        journaliser(f"petite-correction session={moi} chemin={chemin}" + (f" REFUS tenu par {autre}" if autre else ""))
    if autre:
        racine = os.path.dirname(cd)
        msg = (f"Écriture refusée : une autre session ({autre.split(":")[0][:8]}) écrit dans le dépôt principal "
               f"{racine} depuis moins de 20 min. Lance le travail dans un worktree isolé : "
               f"`~/Bureau/Projets/contexte/bin/chantier lancer \"<objectif>\" --zone <dossier>`. "
               + (f"La petite correction ne couvre pas ce fichier : l'autre session l'a modifié."
                  if libre else
                  f"Petite correction d'un fichier que l'autre session n'a pas touché : `touch {esc}` puis réessaie."))
        return json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse",
                           "permissionDecision": "deny", "permissionDecisionReason": msg}})
    n = len([l for l in git(d, "status", "--porcelain").splitlines() if l.strip()])
    if n > SEUIL:
        msg = (f"travail long : passer par `chantier lancer` (worktree), "
               f"le dépôt principal a {n} fichiers non commités")
        return json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "additionalContext": msg}})
    return None


def chemins_bash(commande, cwd):
    """Chemins écrits par une commande Bash : redirections, tee, sed -i, mv, cp, rm."""
    # shortcut: parse précis des cas simples ; le reste passe par ECRITURE + depots_cibles.
    commande = re.sub(r"(?<![\s\d&>])(&?>>?)", r" \1", commande)  # redirection collée : x>f, x&>f
    commande = re.sub(r"(>>?)(?=[^\s>&])", r"\1 ", commande)
    segments = []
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
            args.pop(0)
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
    return chemins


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
  # texte envoyé à un shell ou un interpréteur (curl | bash, | env python3) : contenu inconnu, compté comme écriture
  | (?:^|[|;&\n(])\s*\(?\s*(?:(?:sudo|env|nice|xargs|ssh\s+\S+)\s+(?:-\S+\s+)*)*(?:\S*/)?
    (?:(?:ba|z|da|k)?sh|python[\d.]*|perl|ruby|node)(?:\s+-\w+)*\s*(?:-\s*)?\)?\s*(?=$|[;&|\n)]|<<<)
  | \beval\s+["']?[^"';&|]*(?:\$\(|`)
""", re.X | re.S)

# 03/12 : add -A, add ., commit -a prennent aussi les fichiers de la session voisine ; un chemin nommé reste libre.
# Lu sur la commande sans le texte entre guillemets : `commit -m 'fix -a'` reste libre.
GIT_LARGE = re.compile(r"\bgit\s+(?:-[Cc]\s+\S+\s+)*(?:add\b[^;&|\n]*?\s(?:-\w*[Au]\w*|--all|--update|\.|\*|:/)(?=\s|$)"
                       r"|commit\b[^;&|\n]*?\s(?:-\w*a\w*|--all)(?=\s|$))")


def ecrit(texte):
    return ECRITURE.search(texte) or GIT_LARGE.search(re.sub(r"'[^']*'|\"[^\"]*\"", "''", texte))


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
