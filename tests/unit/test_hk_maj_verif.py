"""hk-maj-verif.py : detection d'une mise a jour, reglage auto, aucun message si rien de neuf."""

import importlib.util
import os
import shutil
import subprocess
import tempfile
from pathlib import Path

import pytest

RACINE = Path(__file__).resolve().parents[2]
SCRIPT = RACINE / "install" / "hk-maj-verif.py"
SCRATCH = Path.home() / ".hermes" / "cache" / "scratch"
GIT_ENV = {
    "GIT_AUTHOR_NAME": "t",
    "GIT_AUTHOR_EMAIL": "t@t.t",
    "GIT_COMMITTER_NAME": "t",
    "GIT_COMMITTER_EMAIL": "t@t.t",
}


def git(cwd, *a):
    r = subprocess.run(
        ["git", "-C", str(cwd), *a], capture_output=True, text=True, env={**os.environ, **GIT_ENV}
    )
    assert r.returncode == 0, r.stderr
    return r.stdout.strip()


@pytest.fixture
def mod(monkeypatch):
    SCRATCH.mkdir(parents=True, exist_ok=True)
    racine = Path(tempfile.mkdtemp(prefix="hk-maj-verif-", dir=SCRATCH))
    home = racine / "home"
    (home / ".config" / "hermes-kit").mkdir(parents=True)
    bare, amont, kit = racine / "o.git", racine / "amont", racine / "kit"
    subprocess.run(["git", "init", "-q", "--bare", "-b", "master", str(bare)], check=True)
    subprocess.run(["git", "clone", "-q", str(bare), str(amont)], check=True, capture_output=True)
    (amont / "a").write_text("1\n")
    git(amont, "add", "-A")
    git(amont, "commit", "-qm", "premier")
    git(amont, "push", "-q", "origin", "master")
    subprocess.run(["git", "clone", "-q", str(bare), str(kit)], check=True, capture_output=True)
    (home / ".config" / "hermes-kit" / "home").write_text(str(kit))
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(home / ".config"))
    monkeypatch.setenv("HERMES_HOME", str(home / ".hermes"))
    monkeypatch.setenv("HK_LANG", "fr")
    monkeypatch.delenv("TELEGRAM_BOT_TOKEN", raising=False)
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: home))
    spec = importlib.util.spec_from_file_location("hk_maj_verif", SCRIPT)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    m.envoyes = []
    m.envoyer = lambda texte, boutons=None: m.envoyes.append((texte, boutons)) or True
    m.amont, m.kit = amont, kit
    m.pousser = lambda titre: (
        (amont / titre).write_text(titre),
        git(amont, "add", "-A"),
        git(amont, "commit", "-qm", titre),
        git(amont, "push", "-q", "origin", "master"),
    )
    yield m
    shutil.rmtree(racine, ignore_errors=True)


def test_rien_de_neuf_aucun_message(mod):
    assert mod.detecter(mod.kit, "master")[0] == 0
    assert mod.verifier() == 0
    assert mod.envoyes == []


def test_detection_et_proposition(mod):
    head = git(mod.kit, "rev-parse", "HEAD")
    mod.pousser("Ajoute la fonction X")
    n, _, titres = mod.detecter(mod.kit, "master")
    assert n == 1 and titres == ["Ajoute la fonction X"]
    assert git(mod.kit, "rev-parse", "HEAD") == head  # le fetch ne touche pas l'arbre
    mod.verifier()
    texte, boutons = mod.envoyes[0]
    assert "Ajoute la fonction X" in texte and "mise à jour" in texte
    assert [b[0] for b in boutons] == ["Mettre à jour", "Plus tard", "Toujours automatiquement"]
    mod.verifier()  # meme version : on ne redemande pas
    assert len(mod.envoyes) == 1


def test_langue_en_th(mod, monkeypatch):
    mod.pousser("x")
    monkeypatch.setenv("HK_LANG", "en")
    mod.verifier()
    assert [b[0] for b in mod.envoyes[0][1]] == ["Update now", "Later", "Always automatically"]
    assert mod.T["b_ok"]["th"]


def test_reglage_auto_on_off(mod, capsys):
    assert mod.auto("voir") == 0 and "off" in capsys.readouterr().out
    mod.auto("on")
    assert mod.lire(mod.FICHIER)["HK_MAJ_AUTO"] == "1"
    mod.auto("off")
    assert mod.lire(mod.FICHIER)["HK_MAJ_AUTO"] == "0"


def test_auto_lance_la_mise_a_jour_sans_proposer(mod):
    mod.lances = []
    mod.lancer_detache = lambda *a: mod.lances.append(a)
    mod.auto("on")
    mod.pousser("y")
    mod.verifier()
    assert mod.lances == [("appliquer",)] and mod.envoyes == []


def test_sans_telegram_terminal_seulement(mod, capsys, monkeypatch):
    spec = importlib.util.spec_from_file_location("hk_maj_verif2", SCRIPT)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    assert m.envoyer("x") is False
    mod.envoyer = m.envoyer
    mod.pousser("z")
    mod.verifier()
    assert "hk update" in capsys.readouterr().out


def test_statut_une_ligne(mod, capsys):
    mod.statut()
    assert capsys.readouterr().out == ""
    mod.pousser("w")
    mod.detecter(mod.kit, "master")
    mod.statut()
    assert "hk update" in capsys.readouterr().out
