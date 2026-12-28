#!/usr/bin/env python3
"""Quota hebdomadaire de chaque abonnement IA de USER, pour le widget Creeper.

  quotas_abos.py releve    mesure les comptes et ajoute un point (minuterie, 10 min)
  quotas_abos.py vue       JSON lu par le widget (relais, GET /quotas), sans réseau

Chaque compte a sa propre série : les mélanger fausse la courbe. Aucun jeton ni
adresse ne sort d'ici. Les jetons sont lus, jamais renouvelés (un renouvellement
déconnecterait l'outil qui s'en sert).
"""
import json
import os
import sys
import time
import urllib.request
from datetime import datetime
from pathlib import Path

H = Path.home()
ETAT = H / ".local/state/creeper/quotas-abos.json"
HISTO = H / ".hermes/quota-historique.jsonl"
SEMAINE = 7 * 86400
COMPTES = [("claude-second", "Claude", "Second"), ("chatgpt-second", "ChatGPT", "Second"),
           ("claude-moi", "Claude", "Moi")]


def _json(p):
    return json.loads(Path(p).read_text(encoding="utf-8"))


def _get(url, entetes):
    req = urllib.request.Request(url, headers={"User-Agent": "codex-cli"})
    for k, v in entetes.items():
        req.add_unredirected_header(k, v)
    with urllib.request.urlopen(req, timeout=15) as r:
        return json.load(r)


def _ts(iso):
    # L'API recalcule l'heure à la milliseconde : arrondi à 5 min pour une clé stable.
    return round(datetime.fromisoformat(iso).timestamp() / 300) * 300 if iso else None


def claude_second():
    """Relevé que le proxy écrit à chaque tour : le jeton d'Second n'ouvre pas l'API de quota."""
    q = _json(H / ".config/claude-proxy/comptes-quota.json")["ami"]
    return {"t": int(q["le"] / 1000), "pct": q["j7"] * 100, "raz": q["j7_reset"],
            "h5": None if q.get("h5") is None else q["h5"] * 100, "h5_raz": None}


def claude_moi():
    jeton = _json(H / ".claude/.credentials.json")["claudeAiOauth"]["accessToken"]
    u = _get("https://api.anthropic.com/api/oauth/usage",
             {"Authorization": "Bearer " + jeton, "anthropic-beta": "oauth-2025-04-20"})
    s, h = u["seven_day"], u.get("five_hour") or {}
    return {"t": int(time.time()), "pct": s["utilization"], "raz": _ts(s["resets_at"]),
            "h5": h.get("utilization"), "h5_raz": _ts(h.get("resets_at"))}


def chatgpt_second():
    (f,) = (H / ".local/share/cliproxyapi-bis/auth").glob("*.json")
    a = _json(f)
    r = _get("https://chatgpt.com/backend-api/wham/usage",
             {"Authorization": "Bearer " + a["access_token"], "ChatGPT-Account-ID": a["account_id"]})["rate_limit"]
    f = {w["limit_window_seconds"]: w for w in (r.get("primary_window"), r.get("secondary_window")) if w}
    s, h = f[SEMAINE], f.get(18000) or {}
    return {"t": int(time.time()), "pct": s["used_percent"], "raz": round(s["reset_at"] / 300) * 300,
            "h5": h.get("used_percent"), "h5_raz": h.get("reset_at")}


LECTEURS = {"claude-second": claude_second, "claude-moi": claude_moi, "chatgpt-second": chatgpt_second}


def amorcer(raz):
    """Points déjà relevés par le veilleur d'Hermes. Il alterne deux comptes : l'heure
    de remise à zéro, propre à chacun, dit auquel appartient chaque point."""
    points = []
    try:
        for ligne in HISTO.open(encoding="utf-8"):
            try:
                d = json.loads(ligne)
                if d.get("p7") is not None and _ts(d.get("r7")) == raz:
                    points.append([int(d["t"]), d["p7"]])
            except (ValueError, KeyError, TypeError):
                continue
    except OSError:
        pass
    return points


def ajouter(compte, m):
    """Ajoute la mesure ; une nouvelle semaine repart d'une courbe vide."""
    if compte.get("raz") != m["raz"]:
        compte["points"] = []
    pts = compte.setdefault("points", [])
    if not pts or m["t"] > pts[-1][0]:
        # Un palier ne garde que ses deux bouts.
        if len(pts) > 1 and pts[-1][1] == pts[-2][1] == m["pct"]:
            pts.pop()
        pts.append([m["t"], m["pct"]])
    compte.update(raz=m["raz"], h5=m["h5"], h5_raz=m["h5_raz"], t=m["t"], erreur=None)


def releve():
    try:
        etat = _json(ETAT)
    except (OSError, ValueError):
        etat = {}
    for ident, _, _ in COMPTES:
        c = etat.setdefault(ident, {})
        try:
            m = LECTEURS[ident]()
            if not c.get("points") and ident.startswith("claude"):
                for t, p in amorcer(m["raz"]):
                    ajouter(c, {**m, "t": t, "pct": p})
            ajouter(c, m)
        except Exception as e:  # réseau, jeton expiré : la dernière mesure reste, datée
            c["erreur"] = type(e).__name__
            print(ident, type(e).__name__, file=sys.stderr)
    ETAT.parent.mkdir(parents=True, exist_ok=True)
    tmp = ETAT.with_suffix(".tmp")
    tmp.write_text(json.dumps(etat))
    tmp.chmod(0o600)
    os.replace(tmp, ETAT)


def estimer(points, raz, maintenant):
    """Fin de semaine au rythme moyen depuis la remise à zéro, et marge par jour."""
    pct, debut = points[-1][1], raz - SEMAINE
    ecoule, restant = maintenant - debut, raz - maintenant
    sortie = {"par_jour": round((100 - pct) / max(restant / 86400, 1), 1), "fin": None, "plein": None}
    if ecoule >= 6 * 3600:          # avant 6 h, la moyenne ne veut rien dire
        rythme = pct / ecoule
        sortie["fin"] = round(pct + rythme * restant)
        if pct < 100 and sortie["fin"] > 100:
            sortie["plein"] = int(maintenant + (100 - pct) / rythme)
    return sortie


def vue(maintenant=None, etat=None):
    maintenant = int(maintenant or time.time())
    if etat is None:
        try:
            etat = _json(ETAT)
        except (OSError, ValueError):
            etat = {}
    comptes = []
    for ident, service, qui in COMPTES:
        c = etat.get(ident) or {}
        o = {"id": ident, "service": service, "qui": qui, "mesure": c.get("t")}
        if c.get("points") and c.get("raz"):
            raz, points = c["raz"], c["points"]
            if raz <= maintenant:   # semaine finie depuis la dernière mesure : quota rendu
                o.update(pct=0, raz=None, courbe=[], fin=None, plein=None, par_jour=None)
            else:
                o.update(pct=round(points[-1][1]), raz=raz, debut=raz - SEMAINE, courbe=points,
                         **estimer(points, raz, maintenant))
            # Une fenêtre de 5 h mesurée il y a plus de 5 h est forcément rendue.
            h5 = c.get("h5")
            rendu = maintenant - c["t"] > 5 * 3600 or (c.get("h5_raz") or maintenant + 1) <= maintenant
            o["h5"] = None if h5 is None else 0 if rendu else round(h5)
        comptes.append(o)
    return {"t": maintenant, "comptes": comptes}


if __name__ == "__main__":
    if sys.argv[1:] == ["releve"]:
        releve()
    elif sys.argv[1:] == ["vue"]:
        print(json.dumps(vue(), ensure_ascii=False))
    else:
        sys.exit(__doc__)
