import json
import subprocess
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "verif_progress.py"


def gate(progress):
    p = subprocess.run(["/usr/bin/python3", str(SCRIPT), str(progress)], capture_output=True, text=True)
    return p.returncode, p.stdout


def ecrire(tmp_path, reste, preuve, dossier=None):
    f = tmp_path / "PROGRESS.md"
    f.write_text(f"# Objectif\nx\n\n## Reste\n{reste}\n\n## Preuve\n{preuve}\n\nDossier: {dossier or tmp_path}\n")
    return f


# ── Regle 2 : la gate ──

def test_gate_fichier_absent(tmp_path):
    code, out = gate(tmp_path / "PROGRESS.md")
    assert code == 1 and "Format attendu" in out


def test_gate_case_ouverte(tmp_path):
    code, out = gate(ecrire(tmp_path, "- [x] a\n- [ ] b", "$ ls"))
    assert code == 1 and "- [ ] b" in out


def test_gate_sans_preuve(tmp_path):
    code, out = gate(ecrire(tmp_path, "- [x] a", "rien"))
    assert code == 1 and "Aucune commande" in out


def test_gate_preuve_triviale(tmp_path):
    code, out = gate(ecrire(tmp_path, "- [x] a", "$ echo ok"))
    assert code == 1 and "refusee" in out


def test_gate_preuve_en_echec(tmp_path):
    code, out = gate(ecrire(tmp_path, "- [x] a", "$ test -f absent.txt"))
    assert code == 1 and "echec" in out


def test_gate_ok(tmp_path):
    (tmp_path / "fait.txt").write_text("ok")
    code, out = gate(ecrire(tmp_path, "- [x] a", "$ test -f fait.txt"))
    assert code == 0, out


# ── Regle 1 : set ajoute la gate et la note ──

def test_set_ajoute_gate_et_note(goals, home):
    m = goals.GoalManager("s1", default_max_turns=20)
    st = m.set("faire un truc")
    assert len(st.gates) == 1 and "verif_progress.py" in st.gates[0].command
    assert st.gates[0].max_retries >= 20
    assert "PROGRESS.md" in goals.goal_kick_prompt(st.goal, "")
    assert st.goal == "faire un truc"


def test_set_libre_sans_gate(goals):
    m = goals.GoalManager("s2")
    st = m.set("[libre] veille")
    assert not st.gates


# ── Regle 3 : verificateur KO relance ──

def test_verificateur_ko_relance(goals, gp, monkeypatch, home):
    m = goals.GoalManager("s3", default_max_turns=20)
    m.set("objectif")
    monkeypatch.setattr(goals, "run_gate", lambda g, cwd=None: (True, 0, "ok"))
    monkeypatch.setattr(goals, "judge_goal", lambda *a, **k: ("done", "fini", False, None, False))
    monkeypatch.setattr(gp, "verifier", lambda *a: ("ko", "la fonction x est vide"))
    d = m.evaluate_after_turn("termine")
    assert d["should_continue"] and d["status"] == "active"
    assert "fonction x est vide" in d["continuation_prompt"]
    assert m.state.status == "active"


def test_verificateur_ok_termine(goals, gp, monkeypatch):
    m = goals.GoalManager("s4")
    m.set("objectif")
    monkeypatch.setattr(goals, "run_gate", lambda g, cwd=None: (True, 0, "ok"))
    monkeypatch.setattr(goals, "judge_goal", lambda *a, **k: ("done", "fini", False, None, False))
    monkeypatch.setattr(gp, "verifier", lambda *a: ("ok", "confirme"))
    d = m.evaluate_after_turn("termine")
    assert d["status"] == "done" and "OK" in d["message"]


# ── Regle 4 : Haiku seulement avec gates ──

class Resp:
    def __init__(self, t):
        self.choices = [type("C", (), {"message": type("M", (), {"content": t})()})()]


def test_juge_haiku_si_gates(goals, gp):
    vus = []

    def call_llm(**kw):
        vus.append(kw)
        return Resp('{"done": false}')

    gp._local.avec_gates = True
    goals._call_goal_judge_llm(call_llm, "sys", "user", 10)
    gp._local.avec_gates = False
    goals._call_goal_judge_llm(call_llm, "sys", "user", 10)
    assert vus[0].get("model") == "claude-haiku-5-5" and vus[0].get("provider") == "routeur"
    assert "model" not in vus[1]


# ── Regle 5 : 2 tours sans changement, plafond de depense ──

def test_deux_tours_sans_changement(goals, monkeypatch):
    m = goals.GoalManager("s5", default_max_turns=20)
    m.set("objectif")
    d1 = m.evaluate_after_turn("rien")      # gate echoue (fichier absent), rien ne change
    assert d1["should_continue"]
    d2 = m.evaluate_after_turn("rien")
    assert d2["status"] == "paused" and "sans" in d2["message"]


def test_changement_remet_a_zero(goals, monkeypatch, gp):
    m = goals.GoalManager("s6", default_max_turns=20)
    m.set("objectif")
    p = gp.chemin_progress("s6")
    for i in range(4):
        p.write_text(f"# Objectif\n## Reste\n- [ ] etape {i}\n")
        assert m.evaluate_after_turn("avance")["should_continue"]


def test_plafond_depense(goals, gp, monkeypatch, home):
    m = goals.GoalManager("s7")
    m.set("objectif")
    monkeypatch.setattr(gp, "_topic_de_session", lambda sid: "42")
    monkeypatch.setattr(gp, "depense_topic", lambda t, d: 99.0)
    d = m.evaluate_after_turn("x")
    assert d["status"] == "paused" and "99" in d["message"]


def test_depense_topic(tmp_path, gp):
    f = tmp_path / "u.jsonl"
    f.write_text("\n".join(json.dumps(x) for x in [
        {"ts": "2026-10-13T10:00:00.000Z", "topic": "42", "cout_usd": 1.5},
        {"ts": "2026-10-13T11:00:00.000Z", "topic": "42", "cout_usd": 2.0},
        {"ts": "2026-10-13T11:00:00.000Z", "topic": "7", "cout_usd": 9.0},
    ]))
    from datetime import datetime
    depuis = datetime.fromisoformat("2026-10-13T10:30:00+00:00").timestamp()
    assert gp.depense_topic("42", depuis, f) == 2.0


def test_cache_verif_suit_les_fichiers(tmp_path, gp, monkeypatch, home):
    w = tmp_path / "w"
    w.mkdir()
    (w / "a.py").write_text("x = 1\n")
    prog = ecrire(tmp_path, "- [x] a", "$ test -f a.py", w)
    appels = []

    def faux_run(cmd, **kw):
        if cmd and str(cmd[0]).endswith("claude"):
            appels.append(1)
            return subprocess.CompletedProcess(cmd, 0, "VERDICT: KO - vide", "")
        return subprocess.run(cmd, **kw)

    monkeypatch.setattr(gp.subprocess, "run", faux_run)
    monkeypatch.setattr(gp, "_claude", lambda: "/x/claude")
    gp.verifier("obj", prog, gp.reglages())
    gp.verifier("obj", prog, gp.reglages())
    assert len(appels) == 1          # meme etat : cache
    import os, time
    (w / "a.py").write_text("x = 2  # corrige\n")
    os.utime(w / "a.py", (time.time() + 5, time.time() + 5))
    gp.verifier("obj", prog, gp.reglages())
    assert len(appels) == 2          # fichier change : nouvelle verification


# ── Historique des tours et obstacles (2026-10-13) ───────────────────

def _etat(gp, sid):
    import json
    return json.loads((gp.dossier_goal(sid) / "etat.json").read_text())


def test_historique_des_tours(goals, gp):
    m = goals.GoalManager("h1", default_max_turns=20)
    m.set("objectif")
    m.evaluate_after_turn("rien")
    m.evaluate_after_turn("rien")
    tours = _etat(gp, "h1")["tours"]
    assert [t["n"] for t in tours] == [1, 2]
    assert tours[-1]["verdict"] == "stalled"
    assert gp._alertes == ["Goal en pause : il tourne en rond"]


def test_obstacle_qui_boucle_dans_un_tour(goals, gp, monkeypatch):
    monkeypatch.setattr(gp, "obstacles_du_tour", lambda sid, depuis: {"captcha": 4})
    m = goals.GoalManager("o1", default_max_turns=20)
    m.set("objectif")
    d = m.evaluate_after_turn("rien")
    assert d["status"] == "paused" and d["verdict"] == "obstacle" and "captcha" in d["message"]
    assert gp._alertes == ["Goal en pause : un captcha"]
    assert _etat(gp, "o1")["tours"][-1]["obstacle"] == "captcha"


def test_obstacle_deux_tours_de_suite(goals, gp, monkeypatch):
    monkeypatch.setattr(gp, "obstacles_du_tour", lambda sid, depuis: {"acces refuse": 2})
    m = goals.GoalManager("o2", default_max_turns=20)
    m.set("objectif")
    assert m.evaluate_after_turn("rien")["should_continue"]
    d = m.evaluate_after_turn("rien")
    assert d["verdict"] == "obstacle" and "2 tours de suite" in d["message"]


def test_obstacle_isole_ignore(goals, gp, monkeypatch):
    monkeypatch.setattr(gp, "obstacles_du_tour", lambda sid, depuis: {"connexion coupee": 1})
    m = goals.GoalManager("o3", default_max_turns=20)
    m.set("objectif")
    assert m.evaluate_after_turn("rien")["should_continue"]
    assert _etat(gp, "o3")["tours"][-1]["obstacle"] == ""


def test_obstacles_lus_dans_les_messages(gp, home):
    import sqlite3
    con = sqlite3.connect(home / "state.db")
    con.execute("create table messages (session_id text, role text, content text, timestamp real)")
    con.executemany("insert into messages values (?,?,?,?)", [
        ("s", "tool", "Error: please verify to continue (captcha)", 10),
        ("s", "tool", "HTTP 403 Forbidden", 11),
        ("s", "assistant", "captcha", 12),
        ("s", "tool", "captcha encore", 1)])
    con.commit(); con.close()
    assert gp.obstacles_du_tour("s", 5) == {"captcha": 1, "acces refuse": 1}
