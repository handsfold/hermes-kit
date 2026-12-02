"""L'exporteur de config : un hook n'est exporte que si le kit livre son script."""

import importlib.util
from pathlib import Path

RACINE = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("exporter", RACINE / "outils" / "exporter-config.py")
exporter = importlib.util.module_from_spec(spec)
spec.loader.exec_module(exporter)

CONFIG = """\
hooks:
  pre_llm_call:
  - command: ~/.hermes/agent-hooks/perso.py
    timeout: 5
  - command: ~/.hermes/agent-hooks/livre.py
    timeout: 5
  post_llm_call:
  - command: ~/.hermes/agent-hooks/perso2.py
    timeout: 5
hooks_auto_accept: true
""".splitlines()


def test_hook_absent_retire(tmp_path, monkeypatch):
    (tmp_path / "livre.py").write_text("")
    monkeypatch.setattr(exporter, "KIT_HOOKS", tmp_path)
    assert exporter.filtrer_hooks(CONFIG) == [
        "hooks:",
        "  pre_llm_call:",
        "  - command: ~/.hermes/agent-hooks/livre.py",
        "    timeout: 5",
        "hooks_auto_accept: true",
    ]


def test_aucun_hook_livre(tmp_path, monkeypatch):
    monkeypatch.setattr(exporter, "KIT_HOOKS", tmp_path)
    assert exporter.filtrer_hooks(CONFIG) == ["hooks: {}", "hooks_auto_accept: true"]


def test_modele_du_kit_sans_hook_orphelin():
    texte = (RACINE / "hermes" / "config.exemple.yaml").read_text(encoding="utf-8")
    for ligne in texte.splitlines():
        m = exporter.HOOK_CMD.match(ligne)
        assert m is None or (RACINE / "hermes" / "agent-hooks" / m.group(1)).exists(), ligne


def test_export_garde_ajouts_du_kit(tmp_path, monkeypatch):
    """Apres export : bloc sinfano et 4 hooks du kit presents, meme si le vivant n'a pas sinfano."""
    vivant = tmp_path / "home"
    vivant.mkdir()
    (vivant / "config.yaml").write_text(
        "platforms:\n  telegram:\n    extra:\n      command_menu:\n        a: 1\n"
        "hooks:\n  pre_llm_call:\n"
        + "".join(
            f"  - command: ~/.hermes/agent-hooks/{h}.py\n    timeout: 5\n"
            for h in ("stop-fond", "notifier-bascule", "rappel-fil", "qg-collecter")
        )
        + "providers:\n  claude-proxy:\n    name: x\n"
    )
    dep = tmp_path / "depot"
    (dep / "hermes").mkdir(parents=True)
    (dep / "hermes" / "agent-hooks").symlink_to(RACINE / "hermes" / "agent-hooks")
    (dep / "hermes" / "config.kit.yaml").write_text(
        (RACINE / "hermes" / "config.kit.yaml").read_text()
    )
    monkeypatch.chdir(dep)
    monkeypatch.setattr(exporter, "H", vivant)
    exporter.main()
    sortie = (dep / "hermes" / "config.exemple.yaml").read_text()
    assert sortie.count("sinfano") >= 8 and "key_env: SINFANO_API_KEY" in sortie
    for h in ("stop-fond", "notifier-bascule", "rappel-fil", "qg-collecter"):
        assert f"agent-hooks/{h}.py" in sortie
    assert sortie.index("  claude-proxy:") > sortie.index("  sinfano:")
