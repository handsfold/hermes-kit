#!/usr/bin/env python3
"""Regression : rafale de >50 mails de meme date, faux Graph (pages, ordre instable) et faux Telegram."""
import importlib.machinery, importlib.util, os, random, sys, tempfile, urllib.parse
from pathlib import Path

sys.argv = ["x"]
ici = Path(__file__).parent
ld = importlib.machinery.SourceFileLoader("sms", str(ici / "sms-ancien-tel"))
sms = importlib.util.module_from_spec(importlib.util.spec_from_loader("sms", ld))
ld.exec_module(sms)
tmp = Path(tempfile.mkdtemp())
sms.ETAT, sms.JOURNAL = tmp / "etat.json", tmp / "j.log"
sms.PLAFOND = 1000

MAILS = [{"id": f"id{i:03d}", "receivedDateTime": "2026-11-28T07:57:03Z", "from": {"emailAddress": {"address": "a@b"}},
          "body": {"content": f"sms numero {i}"}} for i in range(120)]
envoyes = []


def faux_graph(chemin):
    q = urllib.parse.parse_qs(urllib.parse.urlparse(chemin).query)
    skip = int(q.get("skip", ["0"])[0])
    ordre = sorted(MAILS, key=lambda m: (m["receivedDateTime"], random.random()))  # egalite : ordre instable
    page = ordre[skip:skip + 50]
    r = {"value": page}
    if skip + 50 < len(ordre) and "skip" not in q:
        # une pagination fidele figerait l'ordre ; ici on fige a la 1re page
        r["@odata.nextLink"] = "https://graph.microsoft.com/v1.0" + chemin + f"&skip={skip + 50}"
    return r


sms.graph = faux_graph
sms.poster = lambda texte, silencieux=True: envoyes.append(texte) or len(envoyes)
sms.ENV_BOT = tmp / "bot.env"
sms.ENV_BOT.write_text("ENTREPRISE_A_BOT_TOKEN=faux\n")


def faux_telegram(url, data=None, timeout=None):  # ancien code : pas de poster(), il appelle urlopen
    assert "api.telegram.org" in url
    texte = urllib.parse.parse_qs(data.decode())["text"][0]
    envoyes.append(texte)
    return __import__("io").BytesIO(('{"result":{"message_id":%d}}' % len(envoyes)).encode())


sms.urllib.request.urlopen = faux_telegram
random.seed(1)
e = {"depuis": "2026-11-28T07:00:00Z", "ids": []}
for _ in range(8):
    e = sms.passage(e, "f")
nb = len(envoyes)
assert len(set(envoyes)) == nb, f"doublons : {nb} envois, {len(set(envoyes))} distincts"
assert nb == 120, f"rafale incomplete ({nb}/120)"
n0 = len(envoyes)
e = sms.passage(sms.json.loads(sms.ETAT.read_text()), "f")  # relancement depuis l'etat disque
assert len(envoyes) == n0, "renvoi apres relancement"

# plafond : 20/h, puis un seul resume
envoyes.clear()
sms.PLAFOND = 20
e = {"depuis": "2026-11-28T07:00:00Z", "ids": []}
for _ in range(3):
    e = sms.passage(e, "f")
assert len(envoyes) == 21 and "held back" in envoyes[-1], len(envoyes)
print("OK")
