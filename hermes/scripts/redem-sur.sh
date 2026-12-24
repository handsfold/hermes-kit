#!/usr/bin/env bash
# Ancien nom, garde pour ses appelants (hermes-maj-sure, quota-veilleur, voix-veille...).
# Depuis le 2026-12-01 (USER : « simplifier, centraliser ») : plus d'attente du calme.
# Releve a chaud : le nouveau gateway demarre, l'ancien finit ses tours et sous-agents.
# Gateway seul ici ; proxy + gateway : ~/.local/bin/relance-tout.
set -uo pipefail
case "${1:-}" in
  --qui-suis-je) echo "-"; exit 0 ;;
  --compte) echo 0; exit 0 ;;   # plus aucun tour a attendre avant de relancer
  --essai) echo "essai : hermes-relance serait lance"; exit 0 ;;
esac
echo "$(date '+%F %T') redem-sur -> hermes-relance" >>/tmp/redem-sur.log
# Gateway arrete : le reload est refuse, on le demarre simplement.
REDEMARRAGE_ASSUME=1 "$HOME/.local/bin/hermes-relance" \
  || systemctl --user is-active -q hermes-gateway || systemctl --user start hermes-gateway
for _ in $(seq 1 40); do systemctl --user is-active -q hermes-gateway && break; sleep 3; done
systemctl --user is-active -q hermes-gateway
