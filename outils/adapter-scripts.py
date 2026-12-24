#!/usr/bin/env python3
"""Adapte hermes-verif.sh importe pour une installation neuve.

- /mwbot n'existe pas dans le kit : la synchro s'arrete si la source se remet a l'attendre.
- Le registre des retouches est un fichier personnel : sans lui, le point 5 est ignore
  (au lieu de compter un KO). On peut en indiquer un autre par la variable REGISTRE.
Chaque ancre est exigee. Rejouable.
"""

import pathlib
import re
import sys

p = pathlib.Path("hermes/scripts/hermes-verif.sh")
if not p.exists():
    sys.exit("adapter-scripts : hermes-verif.sh absent")
t = p.read_text()

defaut = "REGISTRE=${REGISTRE:-$HOME_H/maj/retouches.md}"
t, n = re.subn(r"^REGISTRE=.*$", defaut, t, count=1, flags=re.M)
if n != 1 and "REGISTRE:-" not in t:
    sys.exit("adapter-scripts : ligne REGISTRE introuvable")

for ancien, nouveau in (
    (
        'ko "registre des retouches introuvable : $REGISTRE"',
        'note "pas de registre des retouches ($REGISTRE) : point ignore"',
    ),
):
    if ancien not in t and nouveau not in t:
        sys.exit(f"adapter-scripts : ancre absente : {ancien[:50]!r}")
    t = t.replace(ancien, nouveau)

if "mwbot" in t:
    sys.exit("adapter-scripts : hermes-verif.sh cite encore mwbot")

p.write_text(t)
print("hermes-verif.sh adapte")
