#!/usr/bin/env bash
# hk-maj: update the kit clone without ever losing the user's changes.
# Usage: hk-maj.sh <clone> <branch>            update (called by hk update and install.sh)
#        hk-maj.sh <clone> <branch> --annuler [<backup dir>]   go back to the last backup
# Steps: backup (git bundle + tar of changed files) -> fetch -> fast-forward, or, when the
# public history was rewritten, switch to the new upstream and replay the user's diff
# (git apply --3way, file by file). Conflicts: Claude Code resolves them if connected,
# otherwise the new kit version is kept and the user's pieces are saved in the backup.
set -uo pipefail
CLONE=${1:?clone}; BR=${2:-master}; ACTION=${3:-}
ETAT="${XDG_CONFIG_HOME:-$HOME/.config}/hermes-kit"
SAUV_ROOT=${HK_SAUVEGARDES_MAJ:-$ETAT/sauvegardes-maj}
G() { git -C "$CLONE" "$@"; }
t() { case "${HK_LANG:-en}" in fr*) printf '%s\n' "$2";; *) printf '%s\n' "$1";; esac; }
say() { printf '\033[1;34m==>\033[0m %s\n' "$(t "$1" "$2")"; }
warn() { printf '\033[1;33m !! \033[0m %s\n' "$(t "$1" "$2")"; }

if [ "$ACTION" = --annuler ]; then
  D=${4:-$(ls -d "$SAUV_ROOT"/*/ 2>/dev/null | sort | tail -n 1)}; D=${D%/}
  [ -f "$D/clone.bundle" ] || { warn "no backup found in $SAUV_ROOT" "aucune sauvegarde dans $SAUV_ROOT"; exit 1; }
  B=$(cat "$D/branche")
  G fetch -q "$D/clone.bundle" '+refs/remotes/*:refs/remotes/*' || true
  G fetch -q "$D/clone.bundle" HEAD || { warn "backup unreadable: $D" "sauvegarde illisible : $D"; exit 1; }
  G checkout -q -f -B "$B" FETCH_HEAD && G clean -fdq -- . ':!proxy'
  [ -s "$D/fichiers.tar" ] && tar -xf "$D/fichiers.tar" -C "$CLONE"
  say "kit restored from $D (your files in ~/.hermes are untouched)" "kit restauré depuis $D (vos fichiers dans ~/.hermes ne sont pas touchés)"
  exit 0
fi

# 1. Backup, before anything else.
D="$SAUV_ROOT/$(date +%Y%m%d-%H%M%S)"
n=0; while [ -e "$D" ]; do n=$((n+1)); D="$SAUV_ROOT/$(date +%Y%m%d-%H%M%S)-$n"; done
mkdir -p "$D"
G bundle create "$D/clone.bundle" --all HEAD >/dev/null 2>&1 || { warn "backup impossible, update cancelled" "sauvegarde impossible, mise à jour annulée"; exit 1; }
G ls-files -z -m -o --exclude-standard -- . ':!proxy' | while IFS= read -r -d '' f; do
  [ -e "$CLONE/$f" ] || [ -L "$CLONE/$f" ] && printf '%s\0' "$f"; done > "$D/liste"
{ [ ! -s "$D/liste" ] && : > "$D/fichiers.tar" || tar -cf "$D/fichiers.tar" -C "$CLONE" --null -T "$D/liste"; } || { warn "backup impossible, update cancelled" "sauvegarde impossible, mise à jour annulée"; exit 1; }
echo "$BR" > "$D/branche"
say "backup: $D (undo: hk update --annuler)" "sauvegarde : $D (retour : hk update --annuler)"

# 2. Old upstream base (before the fetch), then fetch.
OLD=$(G rev-parse -q --verify "refs/remotes/origin/$BR" 2>/dev/null || G rev-parse HEAD)
G fetch -q origin "+refs/heads/$BR:refs/remotes/origin/$BR" || { warn "fetch failed (network?), kit unchanged" "fetch impossible (réseau ?), kit inchangé"; exit 1; }
NEW=$(G rev-parse "origin/$BR")

# 3. Fast-forward: as before.
if G merge-base --is-ancestor HEAD "$NEW" 2>/dev/null && G merge -q --ff-only "$NEW" >/dev/null 2>&1; then
  say "kit updated (fast-forward)" "kit mis à jour (avance rapide)"
  exit 0
fi

# 4. History rewritten (or local changes in the way): user diff = old base -> working tree.
IDX=$(mktemp "${TMPDIR:-/tmp}/hk-maj-idx.XXXXXX"); rm -f "$IDX"
TREE=$(GIT_INDEX_FILE=$IDX git -C "$CLONE" read-tree "$OLD" && GIT_INDEX_FILE=$IDX git -C "$CLONE" add -A -- . ':!proxy' && GIT_INDEX_FILE=$IDX git -C "$CLONE" write-tree)
rm -f "$IDX"
[ -n "$TREE" ] || { warn "cannot compute your changes, kit unchanged (backup: $D)" "calcul de vos modifications impossible, kit inchangé (sauvegarde : $D)"; exit 1; }
G diff --name-only -z "$OLD" "$TREE" -- . ':!proxy' > "$D/modifies"
G checkout -q -f -B "$BR" "$NEW" && G clean -fdq -- . ':!proxy'
if [ ! -s "$D/modifies" ]; then
  say "history rewritten upstream, no local change: kit switched" "historique réécrit en amont, aucune modification locale : kit basculé"
  exit 0
fi
say "history rewritten upstream: replaying your changes on the new kit" "historique réécrit en amont : vos modifications sont rejouées sur le nouveau kit"

CONF=(); PERDU=()
mkdir -p "$D/non-appliques"
while IFS= read -r -d '' f; do
  p=$(G diff --binary "$OLD" "$TREE" -- "$f")
  if printf '%s\n' "$p" | G apply --3way -q 2>/dev/null; then continue; fi
  if [ -n "$(G ls-files -u -- "$f")" ]; then CONF+=("$f")
  else PERDU+=("$f"); fi
  mkdir -p "$D/non-appliques/$(dirname "$f")"; printf '%s\n' "$p" > "$D/non-appliques/$f.patch"
done < "$D/modifies"

# 5. Conflicts: Claude Code first, otherwise keep the new kit version.
resolu=1
if [ "${#CONF[@]}" -gt 0 ]; then
  mkdir -p "$D/conflits"
  for f in "${CONF[@]}"; do mkdir -p "$D/conflits/$(dirname "$f")"; cp -p "$CLONE/$f" "$D/conflits/$f"; done
  if command -v claude >/dev/null 2>&1 && claude auth status 2>/dev/null | grep -q '"loggedIn": *true'; then
    say "conflicts in ${#CONF[@]} file(s): Claude Code merges them" "conflits dans ${#CONF[@]} fichier(s) : Claude Code les fusionne"
    consigne="Merge conflicts from a kit update are in these files of the current directory: ${CONF[*]}. Resolve every conflict marker (<<<<<<<, =======, >>>>>>>): keep the NEW kit version (upstream side) and also keep the user's own changes. Edit only these files, touch nothing else, leave no marker."
    TO=""; command -v timeout >/dev/null 2>&1 && TO="timeout 900"
    (cd "$CLONE" && $TO claude -p "$consigne" --permission-mode acceptEdits --allowedTools Read,Edit >/dev/null 2>&1) || true
  fi
  for f in "${CONF[@]}"; do
    if grep -qE '^(<<<<<<<|>>>>>>>) |^=======$' "$CLONE/$f" 2>/dev/null; then
      G checkout -q "$NEW" -- "$f"; resolu=0
      warn "not merged: $f (new kit version kept; yours: $D/conflits/$f)" "non fusionné : $f (version du kit gardée ; la vôtre : $D/conflits/$f)"
    fi
  done
fi
G reset -q
for f in "${PERDU[@]}"; do
  resolu=0
  warn "not applied: $f (new kit version kept; your patch: $D/non-appliques/$f.patch, your file: in $D/fichiers.tar)" "non appliqué : $f (version du kit gardée ; votre patch : $D/non-appliques/$f.patch, votre fichier : dans $D/fichiers.tar)"
done
if [ "$resolu" = 1 ]; then say "your changes are kept on the new kit" "vos modifications sont conservées sur le nouveau kit"
else say "to redo by hand: git apply --3way <patch>, or hk update --annuler to go back" "à refaire à la main : git apply --3way <patch>, ou hk update --annuler pour revenir"; fi
exit 0
