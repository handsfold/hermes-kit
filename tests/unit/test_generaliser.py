"""generaliser.py : les fournisseurs de l'auteur disparaissent, le code reste valide."""

import importlib.util
from pathlib import Path

RACINE = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("generaliser", RACINE / "outils" / "generaliser.py")
g = importlib.util.module_from_spec(spec)
spec.loader.exec_module(g)

NOMS = (g.A, g.B, g.C, g.D, "chatgpt-ar" + "no")


def test_manifest_chantier_portable_apres_generalisation(tmp_path):
    sources = (
        "chantier",
        "integrer",
        "nettoyer-worktrees",
        "inventaire-worktrees",
        "travail-oublie",
    )
    manifeste = (RACINE / "MANIFESTE.txt").read_text()
    lignes = [ligne for ligne in manifeste.splitlines() if not ligne.lstrip().startswith("#")]
    for nom in sources:
        assert any(ligne.endswith(f"->  contexte/bin/{nom}") for ligne in lignes)
    for nom in ("integrer", "nettoyer-worktrees", "travail-oublie"):
        for extension in ("service", "timer"):
            assert any(
                ligne.endswith(f"->  install/services/{nom}.{extension}") for ligne in lignes
            )
    (tmp_path / "contexte/bin").mkdir(parents=True)
    (tmp_path / "install/services").mkdir(parents=True)
    for nom in ("integrer", "nettoyer-worktrees", "travail-oublie"):
        for extension in ("service", "timer"):
            fichier = RACINE / "install/services" / f"{nom}.{extension}"
            (tmp_path / "install/services" / fichier.name).write_bytes(fichier.read_bytes())
    for nom in sources:
        (tmp_path / "contexte/bin" / nom).write_bytes((RACINE / "contexte/bin" / nom).read_bytes())
    g.texte(tmp_path)
    for fichier in [
        *tmp_path.rglob("*.service"),
        *tmp_path.rglob("*.timer"),
        *tmp_path.rglob("chantier"),
        *tmp_path.rglob("integrer"),
        *tmp_path.rglob("nettoyer-worktrees"),
        *tmp_path.rglob("inventaire-worktrees"),
        *tmp_path.rglob("travail-oublie"),
    ]:
        contenu = fichier.read_text()
        assert "/home/" not in contenu and "Bureau/Projets/business/" not in contenu


def test_texte_et_menus(tmp_path):
    (tmp_path / "hermes/scripts").mkdir(parents=True)
    f = tmp_path / "hermes/scripts/x.py"
    f.write_text(f'P = {{"{g.B}", "{g.D}", "routeur-{g.A}"}}\nURL = "https://api.{g.B}.com/v1"\n')
    d = tmp_path / "hermes/plugins/telegram-menus"
    d.mkdir(parents=True)
    (d / "handlers.py").write_text(
        f'    elif reste == "{g.A}":\n        x = 1\n    elif reste == "effort":\n        y = 2\n'
    )
    g.principal(tmp_path)
    s = f.read_text() + (d / "handlers.py").read_text()
    assert not any(n in s.lower() for n in NOMS)
    assert "tiers" in s and "effort" in s
    g.principal(tmp_path)  # rejouable
    assert f.read_text() + (d / "handlers.py").read_text() == s
    compile(f.read_text().replace('{"tiers", "routeur-duel"}', "{1}"), "x", "exec")
