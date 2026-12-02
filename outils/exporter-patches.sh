#!/usr/bin/env bash
# Retouches apportees a Hermes, en patches numerotes (git format-patch, un par commit).
# Hermes = un tag amont + une serie de commits sur une branche locale (voir BASE.txt).
# Lecture seule sur le clone source. Rejouable : le dossier hermes/patches est refait.
#
# Exclus, car propres a l'installation d'origine (trailer "Retouche: Rnn") :
#   R03 : selecteur de modeles lie a un routeur LLM local (plugin llm, hors kit)
#   R21 : fil en direct des missions, lie au systeme de missions d'origine
set -euo pipefail
cd "$(git rev-parse --show-toplevel)"
HA="$HOME/.hermes/hermes-agent"
# base amont = point de depart de la branche en service (Hermes main du 2026-10-11, pas de tag)
BASE=97a9ae8ee55d31bebce49f1fb6b5ef775323976a
# la serie = la branche que la machine source fait tourner (celle extraite)
SERIE=$(git -C "$HA" branch --show-current)
git -C "$HA" merge-base --is-ancestor "$BASE" "$SERIE" || { echo "$SERIE ne part pas de $BASE dans $HA" >&2; exit 1; }
EXCLUS=" R03 R21 "
DEST=$PWD/hermes/patches
mkdir -p "$DEST"
rm -f "$DEST"/*.patch

n=0
exclus=""
for sha in $(git -C "$HA" rev-list --reverse "$BASE..$SERIE"); do
  r=$(git -C "$HA" log -1 --format=%B "$sha" | sed -n 's/^Retouche: *\(R[0-9]*\).*/\1/p' | tail -1)
  case "$EXCLUS" in *" $r "*) exclus="$exclus $r"; continue;; esac
  n=$((n + 1))
  f=$(git -C "$HA" format-patch -1 "$sha" --start-number "$n" --no-signature -o "$DEST")
  # En-tete anonyme (auteur, date) ; l'identifiant de salon du test du bus devient generique
  sed -i -e '0,/^From: /s//From: hermes-kit <noreply@hermes-kit.invalid>\nX-Orig: /' \
         -e '0,/^Date: .*/s//Date: Mon, 1 Jan 2024 00:00:00 +0000/' \
         -e 's/CHAT = "-100[0-9]*"/CHAT = "-1001"/' "$f"
  sed -i '/^X-Orig: /d' "$f"
done

{
  echo "base amont : Hermes main (commit $(git -C "$HA" rev-parse --short=10 "$BASE^{commit}"))"
  echo "patches : $n, un fichier par retouche, dans l'ordre"
  echo "exclus (propres a l'installation d'origine) :${exclus:- aucun}"
  echo "application : cd ~/.hermes/hermes-agent && git checkout -B hermes-kit $BASE && git am hermes/patches/*.patch"
} > "$DEST/BASE.txt"
echo "patches : $n fichiers (exclus :${exclus:- aucun})"
