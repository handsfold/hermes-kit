#!/usr/bin/env python3
"""Consommation reelle d'Hermes en tokens, appel par appel, par topic, cron et skill.

Source : ~/.hermes/proxy-usage.jsonl, ecrit par claude-proxy a chaque appel du
CLI (evenement `result` : `usage` reel, pas d'estimation). Les tokens sont
ceux de l'appel seul, verifies le 2026-10-03 contre le journal du CLI.
Aucun dollar ici : USER suit son quota en tokens (decision du 2026-10-03).
Les crons sont nommes en croisant l'heure de l'appel avec
~/.hermes/cron/executions.db et ~/.hermes/cron/jobs.json.

Usage : conso-hermes.py [jours] [--topic N] | [jours] --gestes
  jours      periode analysee (defaut 7)
  --topic N  detail des 15 appels les plus lourds d'un topic
  --gestes   facon de travailler, lue dans les state.db : appels groupes,
             grosses sorties, skills rechargees, poids des topics Telegram
"""
import json
import sqlite3
import sys
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path

H = Path.home() / ".hermes"
JOURNAL = H / "proxy-usage.jsonl"
NOMS = H / "qg-noms.json"
JOBS = H / "cron" / "jobs.json"
EXECS = H / "cron" / "executions.db"

POSTES = ("cache_lu", "cache_ecrit", "entree", "sortie")
# Au-dela de cette part de cache ecrit, l'appel a reconstruit son contexte :
# cache expire, prompt systeme change ou session neuve.
SEUIL_FROID = 0.5


def lire_args():
    jours, topic = 7, None
    a = sys.argv[1:]
    i = 0
    while i < len(a):
        if a[i] == "--topic" and i + 1 < len(a):
            topic = a[i + 1]
            i += 2
        elif a[i].isdigit():
            jours = int(a[i])
            i += 1
        else:
            sys.exit(__doc__)
    return jours, topic


def quand(ts):
    return datetime.fromisoformat(ts.replace("Z", "+00:00"))


def charger(jours):
    if not JOURNAL.exists():
        sys.exit(f"Aucun journal : {JOURNAL} (proxy pas encore relance avec l'enregistrement ?)")
    debut = datetime.now(timezone.utc) - timedelta(days=jours)
    lignes = []
    for brut in JOURNAL.read_text(encoding="utf-8").splitlines():
        try:
            l = json.loads(brut)
        except ValueError:
            continue
        if quand(l["ts"]) >= debut:
            lignes.append(l)
    return lignes


def noms_topics():
    try:
        return json.loads(NOMS.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def fenetres_cron():
    """[(debut, fin, nom du job, skills)] des executions de cron connues."""
    try:
        d = json.loads(JOBS.read_text(encoding="utf-8"))
        jobs = {j["id"]: j for j in (d["jobs"] if isinstance(d, dict) else d)}
    except (OSError, ValueError, KeyError):
        jobs = {}
    if not EXECS.exists():
        return []
    con = sqlite3.connect(f"file:{EXECS}?mode=ro", uri=True)
    out = []
    for job_id, deb, fin in con.execute(
            "select job_id, started_at, finished_at from executions where started_at is not null"):
        j = jobs.get(job_id, {})
        skills = list(j.get("skills") or []) + ([j["skill"]] if j.get("skill") else [])
        fin_dt = quand(fin) if fin else datetime.now(timezone.utc)
        out.append((quand(deb), fin_dt, j.get("name") or job_id, skills))
    con.close()
    return out


def nommer_cron(l, fenetres):
    t = quand(l["ts"])
    cands = [f for f in fenetres if f[0] - timedelta(seconds=5) <= t <= f[1] + timedelta(seconds=5)]
    if len(cands) == 1:
        return cands[0][2], cands[0][3]
    if cands:
        return "cron ambigu (" + ", ".join(sorted({c[2] for c in cands})) + ")", []
    return "cron inconnu", []



def contexte(l):
    return l["entree"] + l["cache_lu"] + l["cache_ecrit"]


def total(l):
    return contexte(l) + l["sortie"]


def froid(l):
    c = contexte(l)
    return c > 0 and l["cache_ecrit"] / c > SEUIL_FROID


class Cumul:
    def __init__(self):
        self.n = 0
        # Un run du CLI enchaine plusieurs appels API : ses tokens sont la somme
        # de tous. Le contexte moyen se divise donc par les tours, pas par les runs.
        self.tours = 0
        self.tok = defaultdict(float)
        self.froids = 0
        self.tok_froid = 0.0
        self.sys = set()

    @property
    def total(self):
        return sum(self.tok[p] for p in POSTES)

    def ajoute(self, l, part=1.0):
        self.n += 1
        self.tours += (l.get("tours_cli") or 1) * part
        for p in POSTES:
            self.tok[p] += l[p] * part
        if froid(l):
            self.froids += 1
            self.tok_froid += total(l) * part
        if l.get("sys_tout"):
            self.sys.add(l["sys_tout"])


def k(n):
    n = int(n)
    if n >= 1_000_000:
        return f"{n / 1e6:,.1f}M".replace(",", " ").replace(".", ",")
    return f"{n / 1000:,.0f}k".replace(",", " ") if n >= 1000 else str(n)


def tableau(titre, cumuls, tout, limite=15, colonne="Nom"):
    print(f"\n## {titre}\n")
    print(f"{colonne:<30} {'appels':>6} {'tokens':>8} {'part':>6} {'ctx/tour':>8} "
          f"{'ecrit':>7} {'sortie':>7} {'froids':>6}")
    for nom, c in sorted(cumuls.items(), key=lambda x: -x[1].total)[:limite]:
        ctx = (c.tok["entree"] + c.tok["cache_lu"] + c.tok["cache_ecrit"]) / max(c.tours, 1)
        part = 100 * c.total / tout if tout else 0
        print(f"{str(nom)[:30]:<30} {c.n:>6} {k(c.total):>8} {part:>5.1f}% {k(ctx):>8} "
              f"{k(c.tok['cache_ecrit']):>7} {k(c.tok['sortie']):>7} {c.froids:>6}")
    reste = len(cumuls) - limite
    if reste > 0:
        print(f"... et {reste} autres")


def gestes(jours):
    debut = datetime.now().timestamp() - jours * 86400
    tours = seuls = appels = volume = gros = vol_gros = relus = 0
    tg = [0, 0, 0]
    for base in (H / "state.db", H / "profiles" / "taches" / "state.db"):
        db = sqlite3.connect(f"file:{base}?mode=ro", uri=True)
        vues, ids = set(), set()
        for sid, brut in db.execute(
                "select session_id, tool_calls from messages where role='assistant' "
                "and tool_calls like '[{%' and timestamp>? order by id", (debut,)):
            # La compaction recopie des messages : un identifiant deja vu ne compte pas.
            lot = [a for a in json.loads(brut) if a.get("id") not in ids]
            if not lot:
                continue
            ids.update(a["id"] for a in lot if a.get("id"))
            tours += 1
            seuls += len(lot) == 1
            for a in lot:
                f = a.get("function") or {}
                if f.get("name") == "skill_view":
                    cle = (sid, f.get("arguments"))
                    relus += cle in vues
                    vues.add(cle)
        n, v, g, vg = db.execute(
            "select count(*), total(length(content)), total(length(content)>10000), "
            "total(case when length(content)>10000 then length(content) end) "
            "from (select content from messages where role='tool' and timestamp>? "
            "group by coalesce(tool_call_id, id))", (debut,)).fetchone()
        appels, volume, gros, vol_gros = appels + n, volume + v, gros + g, vol_gros + vg
        for i, x in enumerate(db.execute(
                "select total(api_call_count), total(input_tokens), total(cache_read_tokens) from sessions "
                "where source='telegram' and coalesce(last_activity_at,started_at)>?", (debut,)).fetchone()):
            tg[i] += x
        db.close()
    print(f"# Gestes d'Hermes · {jours} j\n")
    print(f"Tours lancant un seul outil : {100 * seuls / max(tours, 1):.1f} % ({seuls} sur {tours})")
    print(f"Sortie moyenne par appel    : {volume / max(appels, 1):.0f} caracteres ({appels} appels)")
    print(f"Sorties > 10 000 caracteres : {gros:.0f}, soit {100 * vol_gros / max(volume, 1):.1f} % du volume")
    print(f"Skills rechargees           : {relus} (meme skill, meme session)")
    # Les compteurs de session sont cumules depuis son ouverture, pas bornes a la periode.
    print(f"Telegram, contexte par appel : {k((tg[1] + tg[2]) / max(tg[0], 1))} tokens "
          f"({k(tg[1] + tg[2])} sur {tg[0]:.0f} appels)")


def main():
    if "--gestes" in sys.argv:
        sys.argv.remove("--gestes")
        return gestes(lire_args()[0])
    jours, topic_detail = lire_args()
    lignes = charger(jours)
    if not lignes:
        sys.exit(f"Aucun appel sur {jours} j dans {JOURNAL}.")
    noms = noms_topics()
    fen = fenetres_cron()

    tot = Cumul()
    par_source, par_topic, par_cron = defaultdict(Cumul), defaultdict(Cumul), defaultdict(Cumul)
    par_skill, par_modele = defaultdict(Cumul), defaultdict(Cumul)
    outils = defaultdict(int)
    par_jour = defaultdict(Cumul)
    # Appels sans topic : ce qui tourne sans geste de USER (timers, auxiliaires).
    par_appelant = defaultdict(Cumul)
    erreurs = defaultdict(int)

    for l in lignes:
        tot.ajoute(l)
        if not l.get("topic"):
            cle = f"{l['source']}:{l.get('appelant') or 'sans nom'}"
            par_appelant[cle].ajoute(l)
            if l.get("statut") == "erreur":
                erreurs[cle] += 1
        par_source[l["source"]].ajoute(l)
        par_modele[f"{l.get('modele') or 'defaut'}/{l.get('effort') or 'defaut'}"].ajoute(l)
        par_jour[l["ts"][:10]].ajoute(l)
        for o, n in (l.get("outils") or {}).items():
            outils[o] += n
        skills = dict(l.get("skills") or {})
        if l["source"] == "cron":
            nom, sk = nommer_cron(l, fen)
            par_cron[nom].ajoute(l)
            for s in sk:
                skills.setdefault(s, 1)
        elif l.get("topic"):
            par_topic[f"{noms.get(l['topic'], '?')} ({l['topic']})"].ajoute(l)
        # Un appel qui charge 2 skills compte pour moitie dans chacune.
        for s in skills:
            par_skill[s].ajoute(l, 1 / len(skills))

    debut = min(l["ts"] for l in lignes)[:16].replace("T", " ")
    print(f"# Consommation reelle d'Hermes en tokens · {jours} j · {len(lignes)} appels depuis {debut} UTC\n")
    print(f"Total : {k(tot.total)} tokens  ·  moyenne {k(tot.total / len(lignes))} par run, {k(tot.total / max(tot.tours, 1))} par tour API")

    print("\nRepartition :")
    for p in POSTES:
        print(f"  {p:<12} {k(tot.tok[p]):>8}  {100 * tot.tok[p] / (tot.total or 1):>5.1f}%")
    print(f"\nAppels a cache froid (> {int(SEUIL_FROID * 100)} % du contexte reecrit) : "
          f"{tot.froids} sur {tot.n}, {k(tot.tok_froid)} tokens")

    tableau("Par source", par_source, tot.total, colonne="Source")
    tableau("Par topic", par_topic, tot.total, colonne="Topic")
    if par_appelant:
        tableau("Par appelant, hors topic (tourne sans geste de USER)", par_appelant, tot.total,
                limite=30, colonne="Appelant")
        if erreurs:
            print("\n  Appels en erreur : " + "  ·  ".join(
                f"{a} {n}" for a, n in sorted(erreurs.items(), key=lambda x: -x[1])[:12]))
    if par_cron:
        tableau("Par cron", par_cron, tot.total, colonne="Cron")
    if par_skill:
        tableau("Par skill (appels qui l'ont chargee)", par_skill, tot.total, colonne="Skill")
    tableau("Par modele / effort", par_modele, tot.total, colonne="Modele")

    print("\n## Outils les plus appeles\n")
    print("  " + "  ·  ".join(f"{o} {n}" for o, n in sorted(outils.items(), key=lambda x: -x[1])[:12]))

    print("\n## Par jour\n")
    for j in sorted(par_jour):
        c = par_jour[j]
        print(f"  {j}  {k(c.total):>8} tokens  {c.n:>5} appels  sortie {k(c.tok['sortie'])}")

    instables = [(n, len(c.sys)) for n, c in par_topic.items() if len(c.sys) > max(3, c.n // 2)]
    if instables:
        print("\n## Prompt systeme instable (casse le cache a chaque tour)\n")
        for n, v in sorted(instables, key=lambda x: -x[1]):
            print(f"  {n} : {v} versions differentes")

    if topic_detail:
        print(f"\n## Topic {topic_detail} : les 15 appels les plus lourds\n")
        sel = [l for l in lignes if l.get("topic") == topic_detail]
        for l in sorted(sel, key=lambda x: -total(x))[:15]:
            print(f"  {l['ts'][5:16]} {k(total(l)):>7} ctx {k(contexte(l)):>6} "
                  f"ecrit {k(l['cache_ecrit']):>5} sortie {k(l['sortie']):>5} "
                  f"{'froid ' if froid(l) else ''}{l.get('modele', '')} {l.get('effort', '')}")


if __name__ == "__main__":
    main()
