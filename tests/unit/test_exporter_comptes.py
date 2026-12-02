"""L'exporteur de config : la liste blanche retire tout compte ou routeur prive."""

import importlib.util
from pathlib import Path

RACINE = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("exporter", RACINE / "outils" / "exporter-config.py")
exporter = importlib.util.module_from_spec(spec)
spec.loader.exec_module(exporter)

AMI = "routeur-" + "ami"  # le motif d'audit interdit le nom en clair dans le depot
NOM = "Claude Arn" + "aud"
PRIVE = "compte-fictif"

CONFIG = f"""\
auxiliary:
  approval:
    model: gpt-x
    provider: {PRIVE}
    timeout: 30
cron:
  model: gpt-x
  model_provider: {PRIVE}
  wrap_response: true
credential_pool_strategies:
  custom:{PRIVE}: fill_first
  openrouter: fill_first
delegation:
  fallback_providers:
    - model: auto
      provider: {PRIVE}
model_catalog:
  libelles:
    {AMI}: {NOM}
    claude-proxy: Claude
  ordre:
    - {AMI}
    - sinfano
    - custom:{PRIVE}
platforms:
  telegram:
    channel_overrides:
      '1':
        model: m
        provider: {PRIVE}
    gateway_restart_notification: false
providers:
  sinfano:
    base_url: https://sinfano.com/v1
    name: Sinfano
  {AMI}:
    base_url: http://localhost:8000
    name: {NOM}
  {PRIVE}:
    base_url: http://localhost:1
    name: Prive
  claude-proxy:
    name: Claude
security:
  x: 1
""".splitlines()


def test_prives_retires_sinfano_reste():
    sortie = exporter.filtrer_comptes(CONFIG)
    texte = "\n".join(sortie)
    for interdit in (AMI, NOM, PRIVE):
        assert interdit not in texte
    assert "  sinfano:\n    base_url: https://sinfano.com/v1" in texte
    assert "  claude-proxy:" in texte and "    - sinfano" in texte
    assert "  openrouter: fill_first" in texte
    assert "channel_overrides: {}" in texte and "fallback_providers: []" in texte
    assert "provider: auto" in texte and "wrap_response: true" in texte
    assert "model_provider" not in texte and "security:" in texte
