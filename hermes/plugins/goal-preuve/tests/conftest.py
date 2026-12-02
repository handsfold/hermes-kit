"""Isole HERMES_HOME et le stockage des goals (pas de state.db reel)."""
import importlib.util
import sys
from pathlib import Path

import pytest

ICI = Path(__file__).resolve().parents[1]


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("HERMES_HOME", str(tmp_path))
    return tmp_path


@pytest.fixture
def gp():
    spec = importlib.util.spec_from_file_location("goal_preuve_test", ICI / "__init__.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules["goal_preuve_test"] = mod
    spec.loader.exec_module(mod)
    return mod


class FausseDB:
    def __init__(self):
        self.meta = {}

    def get_meta(self, k):
        return self.meta.get(k)

    def set_meta(self, k, v):
        self.meta[k] = v


@pytest.fixture
def goals(monkeypatch, gp, home):
    import hermes_cli.goals as g
    db = FausseDB()
    monkeypatch.setattr(g, "_get_session_db", lambda: db)
    # enveloppes posees sur des copies, restaurees en fin de test
    for nom in ("set", "evaluate_after_turn"):
        monkeypatch.setattr(g.GoalManager, nom, getattr(g.GoalManager, nom))
    for nom in ("goal_kick_prompt", "_call_goal_judge_llm"):
        monkeypatch.setattr(g, nom, getattr(g, nom))
    gp._alertes = []
    monkeypatch.setattr(gp, "prevenir_vj", lambda titre, texte: gp._alertes.append(titre))
    gp.installer()
    return g
