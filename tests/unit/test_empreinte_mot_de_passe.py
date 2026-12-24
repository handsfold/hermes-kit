"""Le compte et l'empreinte du tableau de bord ne sortent jamais dans le depot public."""

import importlib.util
from pathlib import Path

RACINE = Path(__file__).resolve().parents[2]


def charger(nom):
    spec = importlib.util.spec_from_file_location(nom, RACINE / "outils" / f"{nom}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_export_vide_compte_et_empreinte():
    secretes = charger("exporter-config").SECRETES
    assert secretes.match("    password_hash: valeur")
    assert secretes.match("    username: quelquun")


def test_audit_refuse_une_empreinte():
    fautes = []
    charger("verifier-cles").parcourir({"basic_auth": {"password_hash": "valeur"}}, "f", fautes)
    assert len(fautes) == 1
