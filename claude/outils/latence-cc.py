#!/usr/bin/env python3
"""Latence Claude Code : ou part le temps des tours lents (modele, outils, sous-agents, attentes Bash).

Fusion de 4 scripts de ~/.hermes/cache/scratch : lenteur_cc.py, cause_lenteur.py,
cause_lenteur2.py et boucles_top.py. Calculs repris tels quels.

Sources lues (fichiers modifies dans la fenetre, evenements horodates dans la fenetre) :
  ~/.claude/projects/*/*.jsonl                 transcripts du parent (tours, outils, Agent, Bash)
  ~/.claude/projects/*/*/subagents/*.jsonl     transcripts des sous-agents (modele reel, outils)

Sections : 1) tours de 5 min ou plus  2) temps par outil  3) sous-agents par type et mode
4) modele reel des sous-agents  5) boucles d'attente Bash  6) commandes Bash les plus longues.

Usage :
  python3 ~/.claude/outils/latence-cc.py                 # 7 derniers jours
  python3 ~/.claude/outils/latence-cc.py --jours 3 --top 15
  python3 ~/.claude/outils/latence-cc.py --json
"""
import argparse
import collections
import glob
import subprocess
import json
import os
import re
import statistics as st
import time
from datetime import datetime

BOUCLE = ("kill -0", "until ", "while ", "sleep ", "pgrep")
TRIVIALES = ("ls", "cat", "grep", "head", "echo", "wc", "sed -n")


def ts(e):
    try:
        return datetime.fromisoformat(e["timestamp"].replace("Z", "+00:00")).timestamp()
    except Exception:
        return None


def med(x):
    return round(st.median(x), 1) if x else None


def p90(x):
    return round(sorted(x)[int(.9 * len(x))], 1) if x else None


def norm(cmd):
    """Commande Bash normalisee : espaces fusionnes, nombres en N, 120 caracteres."""
    return re.sub(r"\d+", "N", re.sub(r"\s+", " ", cmd))[:120]


def est_boucle(cmd):
    # Le corps d'un heredoc (script Python colle) n'est pas une attente Bash.
    # Attente = boucle while/until, kill -0, ou sleep de 10 s ou plus ; un "sleep 3" apres un restart ne compte pas.
    c = cmd.split("<<")[0]
    return bool(re.search(r"\b(while|until)\b[^\n]*\bdo\b|kill -0|\bsleep\s+[1-9]\d", c))


def mot_tete(cmd):
    m = cmd.split()
    if not m:
        return "?"
    w = m[0]
    if w == "cd" and len(m) > 3 and m[2] in ("&&", ";"):
        w = m[3]
    elif w == "timeout" and len(m) > 2:
        w = m[2]
    elif w == "env" and len(m) > 2:
        w = m[1]
    return w


def _auto_test():
    assert norm("sleep  30\n&& kill -0 1234") == "sleep N && kill -N N"
    assert norm("x" * 200) == "x" * 120
    assert norm("until pgrep -f job; do sleep 5; done") == "until pgrep -f job; do sleep N; done"
    assert med([]) is None and med([3, 1, 2]) == 2 and med([1, 2, 3, 4]) == 2.5 and med([0.14]) == 0.1
    assert p90(list(range(10))) == 9 and p90([]) is None
    assert est_boucle("while true; do x; done") and not est_boucle("ls -la")
    assert not est_boucle("python3 - <<'EOF'\nwhile x: pass\nEOF")
    assert not est_boucle("systemctl restart x; sleep 3; pytest -q") and est_boucle("sleep 30")
    assert not est_boucle("pg" + "rep -af x | head")
    assert mot_tete("cd /x && npm test") == "npm" and mot_tete("timeout 60 pytest") == "pytest" and mot_tete("") == "?"


def lignes(f):
    for l in open(f, errors="ignore"):
        try:
            yield json.loads(l)
        except Exception:
            continue


def nouveau_tour(t):
    return dict(t0=t, t1=t, llm=0, outil=0, appels=set(), agents=0,
                am=collections.Counter(), um=collections.Counter(), outils=collections.Counter())


def lire_parent(lim):
    tours, bash = [], []  # bash : (duree, commande complete, fond)
    ag = collections.defaultdict(list)
    oc, ocn = collections.Counter(), collections.Counter()
    for f in sorted({os.path.realpath(x) for x in glob.glob(os.path.expanduser("~/.claude/projects/*/*.jsonl"))}):  # liens symboliques : sinon chaque session compte 2 fois
        if os.path.getmtime(f) < lim:
            continue
        cur = None; prev = None; pend = {}
        for e in lignes(f):
            t = ts(e)
            if not t or t < lim:
                continue
            msg = e.get("message") or {}
            c = msg.get("content")
            blocs = c if isinstance(c, list) else []
            typ = e.get("type")
            # Tours (lenteur_cc) : un message user sans tool_result ouvre un tour.
            if typ in ("user", "assistant"):
                if typ == "user" and not any(isinstance(b, dict) and b.get("type") == "tool_result" for b in blocs):
                    if cur:
                        tours.append(cur)
                    cur = nouveau_tour(t); prev = t
                    continue
                if cur:
                    d = max(0, min(t - prev, 1800)); prev = t; cur["t1"] = t
                    if typ == "assistant":
                        cur["llm"] += d; cur["appels"].add(msg.get("id"))
                        uses = [b for b in blocs if isinstance(b, dict) and b.get("type") == "tool_use"]
                        for b in uses:
                            if b["name"] in ("Agent", "Task"):
                                cur["agents"] += 1; cur["am"][msg.get("id")] += 1
                        # Claude Code ecrit un bloc par ligne : le parallelisme se compte par message.id.
                        cur["um"][msg.get("id")] += len(uses)
                    else:
                        cur["outil"] += d
                        for b in blocs:
                            if isinstance(b, dict) and b.get("type") == "tool_result":
                                cur["outils"][pend.get(b.get("tool_use_id"), (0, "?", {}))[1]] += d
            # Appels d'outils (cause_lenteur, cause_lenteur2, boucles_top) : tool_use -> tool_result.
            for b in blocs:
                if not isinstance(b, dict):
                    continue
                if b.get("type") == "tool_use":
                    pend[b["id"]] = (t, b["name"], b.get("input") or {})
                elif b.get("type") == "tool_result" and b.get("tool_use_id") in pend:
                    t0, n, inp = pend.pop(b["tool_use_id"]); d = t - t0
                    oc[n] += d; ocn[n] += 1
                    if n in ("Agent", "Task"):
                        k = (inp.get("subagent_type") or "general-purpose", "fond" if inp.get("run_in_background") else "attente")
                        ag[k].append(d)
                    elif n == "Bash":
                        bash.append((d, inp.get("command") or "", bool(inp.get("run_in_background"))))
        if cur:
            tours.append(cur)
    return tours, ag, oc, ocn, bash


def lire_sous_agents(lim):
    mod = collections.Counter(); sa = []
    oc, ocn = collections.Counter(), collections.Counter()
    for f in sorted({os.path.realpath(x) for x in glob.glob(os.path.expanduser("~/.claude/projects/*/*/subagents/*.jsonl"))}):  # liens symboliques : sinon chaque session compte 2 fois
        if os.path.getmtime(f) < lim:
            continue
        tl = []; n = 0; prev = None; llm = 0; out = 0; m = None; pend = {}
        for e in lignes(f):
            t = ts(e)
            if not t:
                continue
            # Modele reel et repartition (cause_lenteur) : tout le transcript.
            if prev is not None:
                d = min(max(0, t - prev), 900)
                if e.get("type") == "assistant":
                    llm += d
                else:
                    out += d
            prev = t
            if e.get("type") == "assistant":
                m = (e.get("message") or {}).get("model") or m
                n += 1
            tl.append(t)
            # Temps outils (cause_lenteur2) : evenements dans la fenetre, Bash eclate par commande.
            c = (e.get("message") or {}).get("content")
            if t < lim or not isinstance(c, list):
                continue
            for b in c:
                if not isinstance(b, dict):
                    continue
                if b.get("type") == "tool_use":
                    nom = b["name"]
                    if nom == "Bash":
                        nom = "Bash:" + ((b.get("input") or {}).get("command", "").split() or ["?"])[0][:14]
                    pend[b["id"]] = (t, nom)
                elif b.get("type") == "tool_result" and b.get("tool_use_id") in pend:
                    t0, nom = pend.pop(b["tool_use_id"])
                    oc[nom] += t - t0; ocn[nom] += 1
        if tl and m:
            mod[m] += 1; sa.append(dict(m=m, duree=tl[-1] - tl[0], n=n, llm=llm, out=out))
    return mod, sa, oc, ocn


def reglages(lim):
    """Preuve que les reglages du 03/12 servent : gardes leves, directive dans chaque tour du proxy."""
    h = os.path.expanduser("~/.claude/hooks/")
    gardes = {g: "garde levee" in open(h + g).read() for g in ("agent-fond-guard.py", "fond-orphelin.py", "fond-sans-pouls.py")}
    j = subprocess.run(["journalctl", "--user", "-u", "claude-proxy", "--since", f"@{int(lim)}", "-o", "cat", "--no-pager"],
                       capture_output=True, text=True).stdout
    return {"gardes_leves": gardes, "tours_proxy": j.count("[sys] len="),
            "directive_oui": j.count("[directive] oui"), "directive_sans_outils": j.count("[directive] non")}


def mesurer(jours, top):
    lim = time.time() - jours * 86400
    tours, ag, poc, pocn, bash = lire_parent(lim)
    mod, sa, soc, socn = lire_sous_agents(lim)
    r = {"jours": jours, "reglages": reglages(lim)}

    # 1) Tours lents
    for t in tours:
        t["duree"] = t["t1"] - t["t0"]; t["n"] = len(t["appels"])
    L = [t for t in tours if 300 <= t["duree"] < 4 * 3600]
    a = sum(t["llm"] for t in L); o = sum(t["outil"] for t in L)
    D = [t["duree"] / 60 for t in L]; N = [t["n"] for t in L]
    A = [t for t in L if t["agents"]]
    toc = collections.Counter()
    for t in L:
        toc.update(t["outils"])
    r["tours"] = dict(
        total=len(tours), lents=len(L), mediane_min=med(D), p90_min=p90(D),
        part_modele=round(100 * a / (a + o)) if a + o else None,
        part_outils=round(100 * o / (a + o)) if a + o else None,
        appels_modele_mediane=med(N), appels_modele_p90=p90(N),
        s_par_appel_mediane=med([t["llm"] / t["n"] for t in L if t["n"]]),
        part_outils_paralleles=round(100 * sum(1 for t in L if max(t["um"].values(), default=0) > 1) / len(L)) if L else None,
        part_avec_sous_agent=round(100 * len(A) / len(L)) if L else None,
        avec_sous_agents=len(A),
        sous_agents_ensemble=sum(1 for t in A if max(t["am"].values()) >= 2),
        sous_agents_en_serie=sum(1 for t in A if t["agents"] >= 2 and max(t["am"].values()) < 2),
        temps_outils_min=[(k, round(v / 60)) for k, v in toc.most_common(top)],
    )

    # 2) Temps par outil
    r["outils"] = dict(
        parent=[(k, pocn[k], round(v / 60)) for k, v in poc.most_common(top)],
        sous_agents=[(k, socn[k], round(v / 60)) for k, v in soc.most_common(top)],
    )

    # 3) Sous-agents par type et mode
    r["sous_agents"] = [
        dict(type=k[0], mode=k[1], n=len(v), mediane_s=med(v), p90_s=p90(v), total_min=round(sum(v) / 60))
        for k, v in sorted(ag.items(), key=lambda kv: -sum(kv[1]))[:top]]

    # 4) Modele reel des sous-agents
    r["modeles"] = []
    for m, c in mod.most_common(top):
        x = [s for s in sa if s["m"] == m]
        lm = sum(s["llm"] for s in x); om = sum(s["out"] for s in x)
        r["modeles"].append(dict(modele=m, n=c, duree_mediane_s=med([s["duree"] for s in x]),
                                 blocs_mediane=med([s["n"] for s in x]), part_modele=round(100 * lm / max(1, lm + om))))

    # 5) Boucles d'attente Bash
    tot_bash = sum(d for d, _, _ in bash)
    bc = [(d, c) for d, c, _ in bash if est_boucle(c)]
    cd, cn = collections.Counter(), collections.Counter()
    for d, c in bc:
        cd[norm(c)] += d; cn[norm(c)] += 1
    tb = sum(d for d, _ in bc)
    r["boucles"] = dict(
        n=len(bc), minutes=round(tb / 60), part_bash=round(100 * tb / tot_bash) if tot_bash else None,
        confier_pgrep_min=round(sum(d for d, c in bc if "confier" in c or "pgrep" in c) / 60),
        arretees_590s=sum(1 for d, _ in bc if d >= 590),
        top=[dict(commande=k, n=cn[k], minutes=round(v / 60, 1)) for k, v in cd.most_common(top)],
    )

    # 6) Bash : vue d'ensemble et plus longues
    Db = [d for d, _, _ in bash]
    court = [d for d, c, _ in bash if c.split("\n")[0].startswith(TRIVIALES)]
    par, nb = collections.Counter(), collections.Counter()
    for d, c, _ in bash:
        w = mot_tete(c.split("\n")[0]); par[w] += d; nb[w] += 1
    r["bash"] = dict(
        appels=len(Db), mediane_s=med(Db), p90_s=p90(Db), total_min=round(tot_bash / 60),
        triviales_n=len(court), triviales_mediane_s=med(court),
        par_commande=[(k, nb[k], round(v / 60)) for k, v in par.most_common(top)],
        plus_longues=[dict(minutes=round(d / 60, 1), fond=b, commande=c.split("\n")[0][:100])
                      for d, c, b in sorted(bash, key=lambda x: -x[0])[:top]],
    )
    return r


def afficher(r):
    t = r["tours"]
    g = r["reglages"]
    print("== 0) Reglages en place ==")
    print("gardes leves : " + ", ".join(f"{k} {'oui' if v else 'NON'}" for k, v in g["gardes_leves"].items()))
    print(f"tours proxy {g['tours_proxy']} | directive oui {g['directive_oui']} | sans outils {g['directive_sans_outils']}")
    print()
    print(f"== 1) Tours Claude Code de 5 min ou plus ({r['jours']} j) ==")
    print(f"tours {t['total']} | lents {t['lents']} | mediane {t['mediane_min']} min | p90 {t['p90_min']} min")
    print(f"modele {t['part_modele']} % / outils {t['part_outils']} %")
    print(f"appels modele par tour lent : mediane {t['appels_modele_mediane']}, p90 {t['appels_modele_p90']} ; s par appel (mediane) {t['s_par_appel_mediane']}")
    print(f"tours avec outils en parallele {t['part_outils_paralleles']} % ; avec sous-agent {t['part_avec_sous_agent']} %")
    print(f"tours lents avec sous-agents {t['avec_sous_agents']} | dont >=2 lances ensemble {t['sous_agents_ensemble']} | dont >=2 l'un apres l'autre {t['sous_agents_en_serie']}")
    print("temps outils dans les tours lents (min) :", ", ".join(f"{k} {v}" for k, v in t["temps_outils_min"]))

    print("\n== 2) Temps par outil (n, min) ==")
    print("parent      :", ", ".join(f"{k} {n}/{m}" for k, n, m in r["outils"]["parent"]))
    print("sous-agents :", ", ".join(f"{k} {n}/{m}" for k, n, m in r["outils"]["sous_agents"]))

    print("\n== 3) Sous-agents lances par le parent ==")
    for s in r["sous_agents"]:
        print(f"{s['type']:<28} {s['mode']:<8} n={s['n']:<4} mediane {s['mediane_s']} s  p90 {s['p90_s']} s  total {s['total_min']} min")

    print("\n== 4) Modele reel des sous-agents ==")
    for m in r["modeles"]:
        print(f"{m['modele']:<26} n={m['n']:<4} duree mediane {m['duree_mediane_s']} s  blocs assistant mediane {m['blocs_mediane']}  modele {m['part_modele']} %")

    b = r["boucles"]
    print("\n== 5) Boucles d'attente Bash (sleep, until, while, kill -0, pgrep) ==")
    print(f"{b['n']} boucles, {b['minutes']} min, {b['part_bash']} % du temps Bash ; dont confier/pgrep {b['confier_pgrep_min']} min ; arretees a 590 s ou plus : {b['arretees_590s']}")
    for x in b["top"]:
        print(f"  {x['minutes']:>6} min  n={x['n']:<3} {x['commande']}")

    s = r["bash"]
    print("\n== 6) Commandes Bash ==")
    print(f"appels {s['appels']} | mediane {s['mediane_s']} s | p90 {s['p90_s']} s | total {s['total_min']} min")
    print(f"commandes triviales (ls/cat/grep...) : n {s['triviales_n']}, mediane {s['triviales_mediane_s']} s (cout fixe hooks + rtk)")
    print("temps par commande (n, min) :", ", ".join(f"{k} {n}/{m}" for k, n, m in s["par_commande"]))
    print("plus longues :")
    for x in s["plus_longues"]:
        print(f"  {x['minutes']} min {'(fond) ' if x['fond'] else ''}{x['commande']}")


def main():
    _auto_test()
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("--jours", type=float, default=7)
    p.add_argument("--json", action="store_true")
    p.add_argument("--top", type=int, default=10)
    a = p.parse_args()
    r = mesurer(a.jours, a.top)
    if a.json:
        print(json.dumps(r, ensure_ascii=False, indent=1))
    else:
        afficher(r)


if __name__ == "__main__":
    main()
