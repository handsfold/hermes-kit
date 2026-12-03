"""Telemetrie : anonyme sans jeton, coupee par HK_TELEMETRIE=0, inchangee avec jeton, attente."""

import http.server
import importlib.util
import json
import shutil
import subprocess
import threading
from pathlib import Path

import pytest

RACINE = Path(__file__).resolve().parents[2]
INSTALL = RACINE / "install" / "install.sh"


@pytest.fixture
def tmp_path():  # hors /tmp
    d = Path.home() / ".hermes" / "cache" / "scratch" / "test-telemetrie"
    shutil.rmtree(d, ignore_errors=True)
    d.mkdir(parents=True)
    yield d
    shutil.rmtree(d, ignore_errors=True)


def serveur():
    recus = []

    class H(http.server.BaseHTTPRequestHandler):
        def do_POST(self):
            recus.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
            self.send_response(200)
            self.end_headers()

        def log_message(self, *a):
            pass

    s = http.server.HTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    return s, recus


def bloc_envoi(tmp, env):
    """Charge les fonctions du bloc statistiques de install.sh et lance deux evenements."""
    src = INSTALL.read_text(encoding="utf-8")
    bloc = src[src.index("TELEM=") : src.index("ecrire_telemetrie()")]
    appels = "evenement etape navigateur.ko\nevenement_unique installe\n"
    script = f'a() {{ return 0; }}\nETAT_DIR="{tmp}"\n{bloc}\n{appels}'
    return subprocess.run(
        ["bash", "-c", script],
        env={"PATH": "/usr/bin:/bin", **env},
        check=False,
        capture_output=True,
    )


def test_install_anonyme_sans_jeton(tmp_path):
    s, recus = serveur()
    url = f"http://127.0.0.1:{s.server_port}/api/kit/event"
    bloc_envoi(
        tmp_path, {"HK_TELEMETRIE": "1", "HK_EVENT_URL": url, "HK_INSTALL_ID": "abcd1234abcd"}
    )
    s.shutdown()
    assert [(r["event"], r["step"], r["jeton"]) for r in recus] == [
        ("etape", "navigateur.ko", ""),
        ("installe", "", ""),
    ]
    assert (tmp_path / "evenements-envoyes").read_text() == "installe\n"


def test_install_coupee_et_jeton(tmp_path):
    s, recus = serveur()
    url = f"http://127.0.0.1:{s.server_port}/api/kit/event"
    bloc_envoi(
        tmp_path, {"HK_TELEMETRIE": "0", "HK_EVENT_URL": url, "HK_INSTALL_ID": "abcd1234abcd"}
    )
    assert recus == []
    bloc_envoi(
        tmp_path,
        {
            "HK_TELEMETRIE": "1",
            "HK_MEMBER_TOKEN": "tok123",
            "HK_EVENT_URL": url,
            "HK_INSTALL_ID": "abcd1234abcd",
        },
    )
    s.shutdown()
    assert {r["jeton"] for r in recus} == {"tok123"}


def test_echec_reseau_mis_en_attente_puis_renvoye(tmp_path, monkeypatch):
    bloc_envoi(
        tmp_path,
        {
            "HK_TELEMETRIE": "1",
            "HK_EVENT_URL": "http://127.0.0.1:9/x",
            "HK_INSTALL_ID": "abcd1234abcd",
        },
    )
    assert (tmp_path / "evenements-attente").read_text() == "etape navigateur.ko\ninstalle \n"
    spec = importlib.util.spec_from_file_location("hkt", RACINE / "install" / "hk-telemetrie.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    m.ENVOYES, m.ATTENTE = tmp_path / "evenements-envoyes", tmp_path / "evenements-attente"
    envoyes = []
    monkeypatch.setattr(
        m.urllib.request,
        "urlopen",
        lambda req, timeout: (
            envoyes.append(json.loads(req.data))
            or type(
                "R", (), {"status": 200, "__enter__": lambda s: s, "__exit__": lambda s, *a: None}
            )()
        ),
    )
    e = {"HK_TELEMETRIE": "1", "HK_EVENT_URL": "https://x.test/e", "HK_INSTALL_ID": "abcd1234abcd"}
    assert m.envoyer(e, "installe") and envoyes[-1]["jeton"] == ""  # anonyme
    envoyes.clear()
    m.vider_attente(e)
    assert [(r["event"], r["step"]) for r in envoyes] == [
        ("etape", "navigateur.ko"),
        ("installe", ""),
    ]
    assert not m.ATTENTE.exists()
    m.envoyer({**e, "HK_TELEMETRIE": "0"}, "installe")
    assert len(envoyes) == 2
