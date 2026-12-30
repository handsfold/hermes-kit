#!/usr/bin/env bash
# Routine du lundi. Le QG reçoit uniquement les nouveaux résultats.
set -uo pipefail

MAJ_SURE=${MAJ_SURE:-$(dirname -- "$0")/hermes-maj-qg.sh}
QG=${QG_ATTENTE:-qg-attente}
ETAT=${ETAT_FICHIER:-$HOME/.hermes/maj/hebdo-etat.txt}
JOURNAL=${JOURNAL:-$HOME/.hermes/maj/hebdo.log}
mkdir -p -- "$(dirname -- "$ETAT")" "$(dirname -- "$JOURNAL")"

note() { printf '%s %s\n' "$(date '+%F %H:%M')" "$*" >> "$JOURNAL"; }

deposer() {
  local signature=$1 titre=$2
  [[ "$signature" != "$(cat "$ETAT" 2>/dev/null)" ]] || return 0
  if "$QG" add "$titre" --source hermes-maj-hebdo --origine hermes-maj-qg --resume -; then
    printf '%s\n' "$signature" > "$ETAT"
  else
    note "ECHEC du dépôt au QG"
    return 1
  fi
}

cible=$("$MAJ_SURE" prochain)
code=$?
if [[ $code -ne 0 ]]; then
  note "Recherche de version en échec (code $code)"
  deposer "detection|$code" "Hermès : recherche de mise à jour en échec" <<'EOF'
La veille du lundi n'a pas pu déterminer la dernière version stable. Le détail figure dans le journal du service hermes-maj-hebdo.
EOF
  exit $?
fi
if [[ -z "$cible" ]]; then
  note "Version active à jour"
  exit 0
fi

sortie=$("$MAJ_SURE" essai --cible "$cible" 2>&1)
code=$?
resume=$(sed -n '/ retouches reposées, 0 à revoir$/p' <<< "$sortie" | tail -1)
tests=$(sed -n '/^Tests : /p' <<< "$sortie" | tail -1)
rapport=$(sed -n 's/^Rapport : //p' <<< "$sortie" | tail -1)

if [[ $code -eq 0 && -n "$resume" && "$tests" == "Tests : OK" ]]; then
  statut=PRET
  titre="Hermès : le palier $cible passe l'essai initial"
  suite="Avant la bascule, rejouer la migration et le retour sur une copie des données avec le lanceur du service."
elif [[ $code -eq 3 ]]; then
  statut=CONFLIT
  titre="Hermès : conflit en préparant $cible"
  suite="Le rapport indique le premier conflit à résoudre avant de reprendre l'essai."
else
  statut="ERREUR code $code"
  titre="Hermès : l'essai de $cible a échoué"
  suite="Le rapport indique l'étape qui a échoué."
fi

signature="$cible|$statut"
note "$signature (rapport ${rapport:-aucun})"
deposer "$signature" "$titre" <<EOF
${resume:-Rejeu à vérifier}. ${tests:-Tests à vérifier}.
$suite
Rapport : ${rapport:-voir le journal du service}
EOF
