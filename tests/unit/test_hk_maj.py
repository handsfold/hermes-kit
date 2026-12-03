"""hk-maj.sh : mise a jour du clone du kit sans perte (depots jetables, faux claude)."""

import os
import shutil
import subprocess
import tempfile
from pathlib import Path

import pytest

RACINE = Path(__file__).resolve().parents[2]
SCRIPT = RACINE / "install" / "hk-maj.sh"
SCRATCH = Path.home() / ".hermes" / "cache" / "scratch"
BASE = [f"l{i}" for i in range(1, 8)]


def git(cwd, *a, env=None):
    r = subprocess.run(["git", "-C", str(cwd), *a], capture_output=True, text=True, env=env)
    assert r.returncode == 0, r.stderr
    return r.stdout.strip()


class Monde:
    def __init__(self, racine: Path):
        self.r = racine
        self.home = racine / "home"
        self.home.mkdir()
        self.env = {
            **os.environ,
            "HOME": str(self.home),
            "XDG_CONFIG_HOME": str(self.home / ".config"),
            "GIT_AUTHOR_NAME": "t",
            "GIT_AUTHOR_EMAIL": "t@t.t",
            "GIT_COMMITTER_NAME": "t",
            "GIT_COMMITTER_EMAIL": "t@t.t",
            "HK_LANG": "en",
        }
        self.env.pop("HK_SAUVEGARDES_MAJ", None)
        self.bare, self.amont, self.kit = racine / "o.git", racine / "amont", racine / "kit"
        subprocess.run(["git", "init", "-q", "--bare", "-b", "master", str(self.bare)], check=True)
        subprocess.run(
            ["git", "clone", "-q", str(self.bare), str(self.amont)],
            check=True,
            capture_output=True,
            env=self.env,
        )
        self.ecrire("a.txt", "\n".join(BASE) + "\n")
        self.ecrire("b.txt", "b\n")
        self.valider("c1")
        self.pousser()
        subprocess.run(
            ["git", "clone", "-q", str(self.bare), str(self.kit)],
            check=True,
            capture_output=True,
            env=self.env,
        )

    def ecrire(self, f, txt, ou=None):
        p = (ou or self.amont) / f
        p.write_text(txt)

    def valider(self, msg):
        git(self.amont, "add", "-A", env=self.env)
        git(self.amont, "commit", "-qm", msg, env=self.env)

    def pousser(self, force=False):
        git(self.amont, "push", "-q", *(["-f"] if force else []), "origin", "master", env=self.env)

    def reecrire(self, a_txt):
        """Historique reecrit : c1 refait (autre hash) + un commit qui change a.txt."""
        git(self.amont, "reset", "-q", "--hard", "HEAD~0", env=self.env)
        git(
            self.amont,
            "commit",
            "-q",
            "--amend",
            "--allow-empty",
            "--reset-author",
            "-m",
            "c1 reecrit",
            env=self.env,
        )
        self.ecrire("a.txt", a_txt)
        self.valider("c2")
        self.pousser(force=True)

    def maj(self, *args, claude=None):
        bin_ = self.r / "bin"
        bin_.mkdir(exist_ok=True)
        if claude is not None:
            f = bin_ / "claude"
            f.write_text(claude)
            f.chmod(0o755)
        env = {**self.env, "PATH": f"{bin_}:{os.environ['PATH']}"}
        return subprocess.run(
            ["bash", str(SCRIPT), str(self.kit), "master", *args],
            capture_output=True,
            text=True,
            env=env,
        )

    def sauvegardes(self):
        return sorted((self.home / ".config/hermes-kit/sauvegardes-maj").glob("*"))

    def lire(self, f):
        return (self.kit / f).read_text()


CLAUDE_OK = """#!/bin/sh
[ "$1" = auth ] && { echo '{"loggedIn": true}'; exit 0; }
for f in $(grep -rlE '^(<<<<<<<|=======|>>>>>>>)' --exclude-dir=.git .); do
  sed -i -E '/^(<<<<<<<|=======|>>>>>>>)/d' "$f"
done
"""
CLAUDE_DECONNECTE = "#!/bin/sh\nexit 1\n"


@pytest.fixture
def monde():
    SCRATCH.mkdir(parents=True, exist_ok=True)
    d = Path(tempfile.mkdtemp(dir=SCRATCH, prefix="hk-maj-"))
    try:
        yield Monde(d)
    finally:
        shutil.rmtree(d, ignore_errors=True)


def ligne3(x):
    return "\n".join(BASE[:2] + [x] + BASE[3:]) + "\n"


def test_avance_rapide(monde):
    monde.ecrire("b.txt", "b2\n")
    monde.valider("c2")
    monde.pousser()
    r = monde.maj()
    assert r.returncode == 0, r.stderr
    assert monde.lire("b.txt") == "b2\n"
    assert len(monde.sauvegardes()) == 1  # la sauvegarde precede toujours


def test_historique_reecrit_sans_modif(monde):
    monde.reecrire(ligne3("amont"))
    r = monde.maj()
    assert r.returncode == 0, r.stderr
    assert monde.lire("a.txt") == ligne3("amont")
    assert git(monde.kit, "rev-parse", "HEAD") == git(monde.kit, "rev-parse", "origin/master")
    assert git(monde.kit, "status", "--porcelain") == ""


def test_historique_reecrit_modif_locale_gardee(monde):
    (monde.kit / "b.txt").write_text("b local\n")
    (monde.kit / "perso.txt").write_text("a moi\n")  # non suivi
    monde.reecrire(ligne3("amont"))
    r = monde.maj()
    assert r.returncode == 0, r.stderr
    assert monde.lire("a.txt") == ligne3("amont")  # nouveau kit
    assert monde.lire("b.txt") == "b local\n"  # modif conservee
    assert monde.lire("perso.txt") == "a moi\n"  # fichier non suivi conserve
    assert git(monde.kit, "rev-parse", "HEAD") == git(monde.kit, "rev-parse", "origin/master")


def test_conflit_resolu_par_claude(monde):
    (monde.kit / "a.txt").write_text(ligne3("utilisateur"))
    monde.reecrire(ligne3("amont"))
    r = monde.maj(claude=CLAUDE_OK)
    assert r.returncode == 0, r.stderr
    a = monde.lire("a.txt")
    assert "<<<<<<<" not in a and "amont" in a and "utilisateur" in a


def test_conflit_sans_claude_rien_perdu(monde):
    (monde.kit / "a.txt").write_text(ligne3("utilisateur"))
    monde.reecrire(ligne3("amont"))
    r = monde.maj(claude=CLAUDE_DECONNECTE)
    assert r.returncode == 0, r.stderr
    assert monde.lire("a.txt") == ligne3("amont")  # nouvelle version gardee, sans marqueur
    d = monde.sauvegardes()[0]
    assert "utilisateur" in (d / "non-appliques/a.txt.patch").read_text()
    assert "utilisateur" in (d / "conflits/a.txt").read_text()
    sortie = subprocess.run(
        ["tar", "-xOf", str(d / "fichiers.tar"), "a.txt"], capture_output=True, text=True
    )
    assert sortie.stdout == ligne3("utilisateur")
    assert "a.txt" in r.stdout


def test_annuler_restaure(monde):
    (monde.kit / "b.txt").write_text("b local\n")
    (monde.kit / "perso.txt").write_text("a moi\n")
    avant = git(monde.kit, "rev-parse", "HEAD")
    monde.reecrire(ligne3("amont"))
    assert monde.maj().returncode == 0
    assert git(monde.kit, "rev-parse", "HEAD") != avant
    r = monde.maj("--annuler")
    assert r.returncode == 0, r.stderr
    assert git(monde.kit, "rev-parse", "HEAD") == avant
    assert monde.lire("a.txt") == "\n".join(BASE) + "\n"
    assert monde.lire("b.txt") == "b local\n"
    assert monde.lire("perso.txt") == "a moi\n"
