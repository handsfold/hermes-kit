#!/usr/bin/env python3
"""hk-maj-verif : propose les mises a jour du kit, et les applique si l'utilisateur l'a choisi.

Lance une fois par jour par un cron Hermes (script sans agent, 04h30 = heure calme).
  verifier : fetch leger (seul refs/remotes/origin/<branche> bouge, jamais l'arbre de travail).
             Du neuf : message Telegram (resume + boutons Mettre a jour / Plus tard / Toujours
             automatiquement), une seule fois par version. Avec HK_MAJ_AUTO=1 : applique tout seul.
  appliquer: sauvegarde + mise a jour (hk update), puis message de resultat. La relance du gateway
             est la relance douce (hermes-relance, via HK_RELANCE_DOUCE=1 dans install.sh).
  auto on|off|voir : le reglage HK_MAJ_AUTO, dans ~/.config/hermes-kit/maj.
  statut   : une ligne si une mise a jour existe (hk status).
  msg <cle>: texte localise (utilise par le plugin maj-bouton).
Sans Telegram configure : tout reste dans le terminal.
"""

import json
import os
import shutil
import subprocess
import sys
import urllib.parse
import urllib.request
from pathlib import Path

HOME = Path.home()
ETAT = Path(os.environ.get("XDG_CONFIG_HOME") or HOME / ".config") / "hermes-kit"
FICHIER = ETAT / "maj"
HA = Path(os.environ.get("HERMES_HOME") or HOME / ".hermes")

T = {
    "propose": {
        "en": "A kit update is available ({n} change(s)):\n{titres}",
        "fr": "Une mise à jour du kit est disponible ({n} changement(s)) :\n{titres}",
        "th": "มีอัปเดตของ kit ({n} รายการ):\n{titres}",
    },
    "b_ok": {"en": "Update now", "fr": "Mettre à jour", "th": "อัปเดตเลย"},
    "b_plus": {"en": "Later", "fr": "Plus tard", "th": "ไว้ทีหลัง"},
    "b_auto": {"en": "Always automatically", "fr": "Toujours automatiquement", "th": "อัตโนมัติเสมอ"},
    "m_ok": {
        "en": "Choice: update now.",
        "fr": "Choix : mise à jour maintenant.",
        "th": "เลือก: อัปเดตเลย",
    },
    "m_plus": {
        "en": "Choice: later. I will not ask again for this version.",
        "fr": "Choix : plus tard. Je ne redemande pas pour cette version.",
        "th": "เลือก: ไว้ทีหลัง จะไม่ถามซ้ำสำหรับเวอร์ชันนี้",
    },
    "m_auto": {
        "en": "Choice: always automatically (undo: hk maj-auto off). Updating now.",
        "fr": "Choix : toujours automatiquement (retour : hk maj-auto off). Mise à jour en cours.",
        "th": "เลือก: อัตโนมัติเสมอ (ยกเลิก: hk maj-auto off) กำลังอัปเดต",
    },
    "fait": {
        "en": "Kit updated. The gateway restarts softly, after the running turns.",
        "fr": "Kit mis à jour. Le gateway se relance doucement, après les tours en cours.",
        "th": "อัปเดต kit แล้ว gateway จะรีสตาร์ตอย่างนุ่มนวลหลังจบงานที่ทำอยู่",
    },
    "echec": {
        "en": "Update cancelled, nothing lost. Backup: {sauv} (undo: hk update --annuler)",
        "fr": "Mise à jour annulée, rien de perdu. Sauvegarde : {sauv} (hk update --annuler)",
        "th": "ยกเลิกการอัปเดต ไม่มีอะไรหาย สำรองไว้ที่ {sauv} (ย้อนกลับ: hk update --annuler)",
    },
    "statut": {
        "en": "Kit update available ({n} change(s)): hk update",
        "fr": "Mise à jour du kit disponible ({n} changement(s)) : hk update",
        "th": "มีอัปเดตของ kit ({n} รายการ): hk update",
    },
}


def lang() -> str:
    code = os.environ.get("HK_LANG") or lire(ETAT / "reponses").get("HK_LANG", "")
    return code[:2] if code[:2] in ("en", "fr", "th") else "en"


def tr(cle: str, **kw) -> str:
    return T[cle][lang()].format(**kw)


def lire(f: Path) -> dict:
    d = {}
    try:
        for ligne in f.read_text(encoding="utf-8").splitlines():
            if "=" in ligne:
                k, v = ligne.split("=", 1)
                d[k.strip()] = v.strip().strip("'\"")
    except OSError:
        pass
    return d


def ecrire(cle: str, val: str) -> None:
    d = lire(FICHIER)
    d[cle] = val
    ETAT.mkdir(parents=True, exist_ok=True)
    FICHIER.write_text("".join(f"{k}={v}\n" for k, v in d.items()), encoding="utf-8")


def clone() -> Path:
    try:
        return Path((ETAT / "home").read_text(encoding="utf-8").strip())
    except OSError:
        return HOME / ".hermes-kit"


def git(c: Path, *a: str) -> str:
    r = subprocess.run(["git", "-C", str(c), *a], capture_output=True, text=True)
    return r.stdout.strip() if r.returncode == 0 else ""


def detecter(c: Path, br: str, fetch: bool = True):
    """(n, nouveau_hash, titres) ; n == 0 : rien de neuf. Le fetch ne touche que origin/<br>."""
    if fetch:
        subprocess.run(
            [
                "git",
                "-C",
                str(c),
                "fetch",
                "-q",
                "origin",
                f"+refs/heads/{br}:refs/remotes/origin/{br}",
            ],
            capture_output=True,
            timeout=120,
        )
    nouveau = git(c, "rev-parse", "-q", "--verify", f"refs/remotes/origin/{br}")
    if not nouveau or git(c, "rev-parse", "HEAD^{tree}") == git(
        c, "rev-parse", f"{nouveau}^{{tree}}"
    ):
        return 0, nouveau, []
    # Rien de neuf si l'amont est deja dans notre historique (nous sommes en avance).
    if (
        subprocess.run(
            ["git", "-C", str(c), "merge-base", "--is-ancestor", nouveau, "HEAD"]
        ).returncode
        == 0
    ):
        return 0, nouveau, []
    titres = git(c, "log", "--format=%s", "-n", "8", f"HEAD..{nouveau}").splitlines()
    n = int(git(c, "rev-list", "--count", f"HEAD..{nouveau}") or 0)
    return n, nouveau, titres


def branche(c: Path) -> str:
    return (
        os.environ.get("HK_BRANCH") or git(c, "symbolic-ref", "--short", "-q", "HEAD") or "master"
    )


def telegram():
    e = {**lire(HA / ".env"), **{k: os.environ[k] for k in os.environ if k.startswith("TELEGRAM_")}}
    return (
        e.get("TELEGRAM_BOT_TOKEN", ""),
        e.get("TELEGRAM_HOME_CHANNEL", ""),
        e.get("TELEGRAM_HOME_CHANNEL_THREAD_ID", ""),
    )


def envoyer(texte: str, boutons=None) -> bool:
    """False sans Telegram configure : l'appelant ecrit alors dans le terminal."""
    jeton, chat, fil = telegram()
    if not jeton or not chat:
        return False
    data = {"chat_id": chat, "text": texte, "disable_notification": "true"}
    if fil and fil not in ("0", "None"):
        data["message_thread_id"] = fil
    if boutons:
        data["reply_markup"] = json.dumps(
            {"inline_keyboard": [[{"text": t, "callback_data": d} for t, d in boutons]]}
        )
    try:
        urllib.request.urlopen(
            urllib.request.Request(
                f"https://api.telegram.org/bot{jeton}/sendMessage",
                data=urllib.parse.urlencode(data).encode(),
            ),
            timeout=15,
        ).read()
        return True
    except Exception as e:  # noqa: BLE001
        print(f"telegram: {e}", file=sys.stderr)
        return False


def lancer_detache(*args: str) -> None:
    """Hors du cgroup du gateway : la relance douce ne doit pas tuer la mise a jour en cours."""
    cmd = [sys.executable, str(Path(__file__).resolve()), *args]
    if shutil.which("systemd-run"):
        r = subprocess.run(
            ["systemd-run", "--user", "--quiet", "--collect", *cmd], capture_output=True
        )
        if r.returncode == 0:
            return
    subprocess.Popen(
        cmd, start_new_session=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
    )


def appliquer() -> int:
    hk = shutil.which("hk") or str(HOME / ".local/bin/hk")
    env = {**os.environ, "HK_RELANCE_DOUCE": "1"}
    r = subprocess.run(
        [hk, "update"], env=env, capture_output=True, text=True, stdin=subprocess.DEVNULL
    )
    sauv = ETAT / "sauvegardes-maj"
    dernier = (
        max((p for p in sauv.glob("*") if p.is_dir()), default=None, key=lambda p: p.name)
        if sauv.exists()
        else None
    )
    texte = tr("fait") if r.returncode == 0 else tr("echec", sauv=dernier or sauv)
    if not envoyer(texte):
        print(texte)
    if r.returncode == 0:
        ecrire("HK_MAJ_PROPOSE", "")
    return r.returncode


def verifier() -> int:
    c = clone()
    if not (c / ".git").is_dir():
        print("kit sans depot git : mise a jour manuelle (hk update)")
        return 0
    n, nouveau, titres = detecter(c, branche(c))
    if n == 0:
        return 0
    ecrire("HK_MAJ_DISPONIBLE", str(n))
    etat = lire(FICHIER)
    if etat.get("HK_MAJ_AUTO") == "1":
        lancer_detache("appliquer")
        return 0
    if etat.get("HK_MAJ_PROPOSE") == nouveau:
        return 0
    texte = tr("propose", n=n, titres="\n".join(f"- {t}" for t in titres))
    if envoyer(
        texte,
        [(tr("b_ok"), "hkmaj:ok"), (tr("b_plus"), "hkmaj:plus"), (tr("b_auto"), "hkmaj:auto")],
    ):
        ecrire("HK_MAJ_PROPOSE", nouveau)
    else:
        print(texte + "\n-> hk update")
    return 0


def statut() -> int:
    c = clone()
    if (c / ".git").is_dir():
        n, _, _ = detecter(c, branche(c), fetch=False)
        if n:
            print(tr("statut", n=n))
    return 0


def auto(v: str) -> int:
    if v in ("on", "off"):
        ecrire("HK_MAJ_AUTO", "1" if v == "on" else "0")
    print("maj-auto: " + ("on" if lire(FICHIER).get("HK_MAJ_AUTO") == "1" else "off"))
    return 0


def main(a: list[str]) -> int:
    cmd = a[0] if a else "verifier"
    if cmd == "verifier":
        return verifier()
    if cmd == "appliquer":
        return appliquer()
    if cmd == "lancer":
        lancer_detache("appliquer")
        return 0
    if cmd == "auto":
        return auto(a[1] if len(a) > 1 else "voir")
    if cmd == "statut":
        return statut()
    if cmd == "msg" and len(a) > 1 and a[1] in ("ok", "plus", "auto"):
        print(tr("m_" + a[1]))
        return 0
    print(
        "usage: hk-maj-verif.py verifier|appliquer|lancer|auto on|off|voir|statut|msg ok|plus|auto"
    )
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
