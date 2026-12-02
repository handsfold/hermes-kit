#!/usr/bin/env python3
"""hk-sinfano : connecte un compte Sinfano au kit sans copier de cle (RFC 8628, `gh auth login`).

  hk-sinfano.py            ecrit la cle dans ~/.hermes/.env (600), declare le fournisseur
  hk-sinfano.py --stdout   affiche la cle sur stdout, messages sur stderr (utilise par install.sh)
Codes de sortie : 0 connecte, 1 passe ou delai depasse, 2 erreur reseau.
Entree : SINFANO_URL (test), HK_LANG (fr, th, sinon en), HERMES_HOME, HK_HOME.
"""

import json
import os
import re
import select
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

URL = os.environ.get("SINFANO_URL", "https://sinfano.com").rstrip("/")
HA = Path(os.environ.get("HERMES_HOME", Path.home() / ".hermes"))
LANG = os.environ.get("HK_LANG", "en")
LANG = LANG if LANG in ("fr", "th") else "en"
# (en, fr, th) : l'anglais sert de repli
T = {
    "open": (
        'Open this link, log in, then click "Connect this kit"',
        "Ouvre ce lien, connecte-toi, puis clique « Connecter ce kit »",
        'เปิดลิงก์นี้ เข้าสู่ระบบ แล้วกดปุ่ม "Connect this kit"',
    ),
    "code": ("Code to check on the page", "Code à vérifier sur la page", "รหัสที่ต้องตรงกับในหน้าเว็บ"),
    "wait": (
        "Waiting for you to approve (Enter to skip)...",
        "En attente de ta validation (Entrée pour passer)...",
        "รอคุณกดยืนยัน (กด Enter เพื่อข้าม)...",
    ),
    "ok": ("Sinfano connected", "Sinfano connecté", "เชื่อมต่อ Sinfano แล้ว"),
    "skip": (
        "Sinfano skipped: run `hk sinfano` later",
        "Sinfano passé : relance avec `hk sinfano`",
        "ข้าม Sinfano: ทำภายหลังด้วย `hk sinfano`",
    ),
    "late": (
        "Timed out: run `hk sinfano` again",
        "Délai dépassé : relance avec `hk sinfano`",
        "หมดเวลา: รัน `hk sinfano` อีกครั้ง",
    ),
    "net": ("Sinfano unreachable", "Sinfano injoignable", "เชื่อมต่อ Sinfano ไม่ได้"),
    "model": (
        "Sinfano now shows in /model",
        "Sinfano apparaît dans /model",
        "Sinfano จะแสดงใน /model",
    ),
}


def say(k: str, *suite: str) -> None:
    print(" ".join((T[k][{"en": 0, "fr": 1, "th": 2}[LANG]], *suite)), file=sys.stderr)


def post(chemin: str, corps: dict | None = None) -> tuple[int, dict]:
    req = urllib.request.Request(  # noqa: S310
        URL + chemin,
        json.dumps(corps or {}).encode(),
        {
            "content-type": "application/json",
            "user-agent": "hermes-kit",
        },  # Cloudflare refuse Python-urllib
    )
    try:
        with urllib.request.urlopen(req, timeout=20) as r:  # noqa: S310
            return r.status, json.load(r)
    except urllib.error.HTTPError as e:
        try:
            return e.code, json.load(e)
        except ValueError:
            return e.code, {}


def ouvrir(lien: str) -> None:
    for outil in ("xdg-open", "open"):
        if shutil.which(outil):
            subprocess.Popen(  # noqa: S603
                [outil, lien], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
            )
            return


def entree(delai: float) -> bool:
    """Vrai si Entree est pressee dans `delai` s (terminal seulement)."""
    try:
        f = open("/dev/tty") if not sys.stdin.isatty() else sys.stdin  # noqa: SIM115
    except OSError:
        time.sleep(delai)
        return False
    if select.select([f], [], [], delai)[0]:
        f.readline()
        return True
    return False


def connecter(delai_max: float) -> str | None:
    try:
        st, d = post("/v1/device/code")
        if st != 200:
            raise OSError(st)
    except (OSError, ValueError):
        say("net")
        sys.exit(2)
    lien = d["verification_uri_complete"]
    say("open", "\n  " + lien)
    say("code", ": " + d["user_code"])
    ouvrir(lien)
    say("wait")
    fin = time.time() + min(d["expires_in"], delai_max)
    pas = d["interval"]
    while time.time() < fin:
        if entree(pas):
            say("skip")
            return None
        try:
            st, r = post("/v1/device/token", {"device_code": d["device_code"]})
        except (OSError, ValueError):
            continue
        if r.get("access_token"):
            return r["access_token"]
        if r.get("error") == "slow_down":
            pas += 5
        elif r.get("error") not in (None, "authorization_pending"):
            break
    say("late")
    return None


def ecrire_env(cle: str) -> None:
    f = HA / ".env"
    HA.mkdir(parents=True, exist_ok=True)
    lignes = f.read_text(encoding="utf-8").splitlines() if f.exists() else []
    lignes = [li for li in lignes if not li.startswith("SINFANO_API_KEY=")]
    lignes.append(f"SINFANO_API_KEY={cle}")
    tmp = f.with_name(".env.hk-sinfano")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as o:
        o.write("\n".join(lignes) + "\n")
    os.replace(tmp, f)


def bloc_exemple() -> str:
    etat = Path.home() / ".config/hermes-kit/home"
    kit = Path(os.environ.get("HK_HOME") or (etat.read_text().strip() if etat.exists() else ""))
    for src in (
        kit / "hermes/config.exemple.yaml",
        Path(__file__).resolve().parent.parent / "hermes/config.exemple.yaml",
    ):
        if src.is_file():
            m = re.search(r"(?m)^  sinfano:\n(?:(?:    .*)?\n)*", src.read_text(encoding="utf-8"))
            if m:
                return m.group(0)
    return ""


def declarer() -> None:
    """Ajoute le bloc providers.sinfano a config.yaml s'il manque (texte : commentaires gardes)."""
    f = HA / "config.yaml"
    if not f.is_file() or re.search(r"(?m)^  sinfano:", f.read_text(encoding="utf-8")):
        return
    bloc = bloc_exemple()
    texte = f.read_text(encoding="utf-8")
    if not bloc:
        return
    if re.search(r"(?m)^providers:[ \t]*\{\}[ \t]*$", texte):
        texte = re.sub(
            r"(?m)^providers:[ \t]*\{\}[ \t]*$", "providers:\n" + bloc.rstrip("\n"), texte, count=1
        )
    elif re.search(r"(?m)^providers:[ \t]*$", texte):
        texte = re.sub(r"(?m)^providers:[ \t]*\n", lambda m: m.group(0) + bloc, texte, count=1)
    else:
        texte = texte.rstrip("\n") + "\nproviders:\n" + bloc
    f.write_text(texte, encoding="utf-8")


def main(argv: list[str]) -> int:
    delai = float(os.environ.get("HK_SINFANO_DELAI", "600"))
    cle = connecter(delai)
    if not cle:
        return 1
    if "--stdout" in argv:
        print(cle)
    else:
        ecrire_env(cle)
        declarer()
        say("ok")
        say("model")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
