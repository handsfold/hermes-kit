#!/usr/bin/env python3
"""Refuse les clics opencli par numéro de ref ([N] de `state` ou `find`).

Incident du 2026-11-28 (Bookvault) : `find` a rendu ref 3 pour « White 80gsm Bond ».
Le `state` suivant a renuméroté : [3] était devenu le logo. Le clic a quitté
l'assistant et perdu le travail. Un sélecteur stable (--text, --label, CSS) ne
change pas entre deux lectures. S'applique aussi aux sous-agents.
"""
import json
import re
import sys

ACTION = r"(?:click|dblclick|check|uncheck|hover|focus|type|fill|select)"
REF_NUM = re.compile(rf"opencli\s+browser\b[^\n;&|]*?\s{ACTION}\s+(?:--\S+\s+\S+\s+)*['\"]?\[?\d+\]?['\"]?(?=\s|$)")

MOTIF = """Refus : clic par numéro de ref. Les numéros de `state`/`find` changent à chaque lecture
(Bookvault perdu le 2026-11-28 : [3] était devenu le logo).
Fais : cible stable. Exemples :
  opencli browser --session S check --label "White 80gsm Bond"
  opencli browser --session S click --text "Next" --role button
  opencli browser --session S click "#Binding-1"
Vérifie `matches_n` = 1 dans la réponse."""


def refuse(cmd):
    return bool(REF_NUM.search(cmd))


def main():
    try:
        data = json.load(sys.stdin)
    except Exception:
        return 0
    cmd = (data.get("tool_input") or {}).get("command") or ""
    if "opencli-ref-garde" in cmd or not refuse(cmd):
        return 0
    print(json.dumps({"hookSpecificOutput": {
        "hookEventName": "PreToolUse",
        "permissionDecision": "deny",
        "permissionDecisionReason": MOTIF,
    }}))
    return 0


if __name__ == "__main__":
    if sys.argv[1:] == ["--test"]:
        bloque = ["opencli browser --session bv click 3", "opencli browser --session bv check '[12]'",
                  "PORTAIL_DIRECT=1 opencli browser --session bv click 7 && echo ok",
                  "opencli browser --session bv type 4 hello"]
        passe = ["opencli browser --session bv click '#Binding-1'", "opencli browser --session bv click --text Next",
                 "opencli browser --session bv check --label 'White 80gsm Bond'", "opencli browser --session bv wait time 3",
                 "opencli browser --session bv type '#nudHeight' 279", "opencli browser --session bv screenshot --width 1920 a.png"]
        assert all(refuse(c) for c in bloque), [c for c in bloque if not refuse(c)]
        assert not any(refuse(c) for c in passe), [c for c in passe if refuse(c)]
        print("ok", len(bloque), "bloqués,", len(passe), "passent")
        sys.exit(0)
    sys.exit(main())
