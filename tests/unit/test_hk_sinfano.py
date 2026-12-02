"""hk-sinfano : flux d'appareil contre un faux serveur, ecriture de la cle et du fournisseur."""

import importlib.util
import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

RACINE = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("hk_sinfano", RACINE / "install" / "hk-sinfano.py")
hk = importlib.util.module_from_spec(spec)
spec.loader.exec_module(hk)


def faux_serveur(reponses):
    """Sert /v1/device/code puis /v1/device/token : une reponse par appel, la derniere se repete."""

    class H(BaseHTTPRequestHandler):
        def do_POST(self):
            if "urllib" in self.headers.get("user-agent", "urllib"):  # Cloudflare le refuse
                self.send_response(403)
                self.end_headers()
                return
            if self.path.endswith("/code"):
                st, corps = (
                    200,
                    {
                        "device_code": "dc",
                        "user_code": "ABCD-EFGH",
                        "interval": 0,
                        "expires_in": 600,
                        "verification_uri_complete": "http://x/connecter?code=ABCD-EFGH",
                    },
                )
            else:
                st, corps = reponses.pop(0) if len(reponses) > 1 else reponses[0]
            self.send_response(st)
            self.end_headers()
            self.wfile.write(json.dumps(corps).encode())

        def log_message(self, *a):
            pass

    s = HTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    return s


def lancer(monkeypatch, tmp_path, reponses):
    s = faux_serveur(reponses)
    monkeypatch.setattr(hk, "URL", f"http://127.0.0.1:{s.server_port}")
    monkeypatch.setattr(hk, "HA", tmp_path)
    monkeypatch.setattr(hk, "entree", lambda d: False)
    monkeypatch.setattr(hk, "ouvrir", lambda lien: None)
    return s


def test_cle_apres_attente(monkeypatch, tmp_path, capsys):
    s = lancer(
        monkeypatch,
        tmp_path,
        [(400, {"error": "authorization_pending"}), (200, {"access_token": "sk-sinfano-abc"})],
    )
    assert hk.connecter(30) == "sk-sinfano-abc"
    assert "ABCD-EFGH" in capsys.readouterr().err
    s.shutdown()


def test_slow_down_puis_expire(monkeypatch, tmp_path):
    s = lancer(
        monkeypatch, tmp_path, [(400, {"error": "slow_down"}), (400, {"error": "expired_token"})]
    )
    assert hk.connecter(30) is None
    s.shutdown()


def test_entree_passe(monkeypatch, tmp_path):
    s = lancer(monkeypatch, tmp_path, [(400, {"error": "authorization_pending"})])
    monkeypatch.setattr(hk, "entree", lambda d: True)
    assert hk.connecter(30) is None
    s.shutdown()


def test_ecriture_env_et_fournisseur(monkeypatch, tmp_path):
    monkeypatch.setattr(hk, "HA", tmp_path)
    monkeypatch.setenv("HK_HOME", str(RACINE))
    (tmp_path / ".env").write_text("A=1\nSINFANO_API_KEY=vieux\n")
    (tmp_path / "config.yaml").write_text("# garde\nproviders: {}\nmodel: x\n")
    hk.ecrire_env("sk-sinfano-neuf")
    hk.declarer()
    hk.declarer()  # idempotent
    assert (tmp_path / ".env").read_text() == "A=1\nSINFANO_API_KEY=sk-sinfano-neuf\n"
    assert oct((tmp_path / ".env").stat().st_mode & 0o777) == "0o600"
    cfg = (tmp_path / "config.yaml").read_text()
    assert cfg.count("  sinfano:") == 1 and "# garde" in cfg and "sk-sinfano" not in cfg
    assert cfg.index("providers:") < cfg.index("  sinfano:") < cfg.index("model: x")
