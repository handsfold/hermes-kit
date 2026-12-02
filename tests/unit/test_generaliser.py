"""generaliser.py : les fournisseurs de l'auteur disparaissent, le code reste valide."""

import importlib.util
from pathlib import Path

RACINE = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("generaliser", RACINE / "outils" / "generaliser.py")
g = importlib.util.module_from_spec(spec)
spec.loader.exec_module(g)

NOMS = (g.A, g.B, g.C, g.D, "chatgpt-ar" + "no")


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
