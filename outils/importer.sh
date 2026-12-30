#!/usr/bin/env bash
# Copie dans le depot ce que MANIFESTE.txt autorise, puis lance l'audit.
# Une ligne commentee est une ligne inactive.
set -eu
cd "$(dirname "$0")/.."
EXCL=(--exclude .git --exclude node_modules --exclude __pycache__ --exclude .venv
      --exclude '*.bak*' --exclude .curator_backups --exclude '*.pyc' --exclude '*.db' --exclude '*.log'
      # Bancs d'essai de ~/.claude/outils : 43 Go recopies le 2026-12-23, synchro rouge.
      --exclude '.base-*' --exclude 'qg5413-*' --max-size=5m
      # Destinataires autorises de l'auteur : jamais dans un depot public.
      --exclude envois-autorises.json)
n=0
while IFS= read -r ligne; do
  case "$ligne" in ''|'#'*) continue;; esac
  src=$(echo "$ligne" | sed 's/ *-> .*//' | sed "s|^~|$HOME|")
  dst=${ligne##* -> }
  dst=${dst#"${dst%%[! ]*}"}
  [ -e "$src" ] || { echo "absent : $src"; continue; }
  mkdir -p "$(dirname "$dst")"
  filtres=()
  # Ces fichiers dependent de l'apprentissage local ou contiennent son etat.
  # H masque la source et laisse --delete retirer les anciens exports.
  case "$dst" in
    claude/hooks/)
      filtres=(--filter 'H /config/lecons-erreurs.json' --filter 'H /lecons_erreurs.py'
               --filter 'H /tests/test_lecons_erreurs.py') ;;
    claude/outils/)
      filtres=(--filter 'H /erreurs-repetees.py') ;;
  esac
  rsync -a --delete "${EXCL[@]}" "${filtres[@]}" "$src" "$dst"
  n=$((n+1))
done < MANIFESTE.txt
echo "importe : $n entree(s)"
bash outils/apres-import.sh
SED=${HK_DESIDENT:-$HOME/Bureau/Projets/contexte/infra/desidentification.sed}
if [ -f "$SED" ]; then
  git ls-files -z --others --cached --exclude-standard claude hermes pixelgarde install contexte 2>/dev/null \
    | xargs -0 grep -IlZ . 2>/dev/null | xargs -0 -r sed -i -f "$SED"
  echo "desidentification appliquee"
else
  echo "regles de desidentification absentes : $SED"
fi
# Conserver la consigne de lisibilite, sans la raison personnelle.
for fichier in claude/output-styles/clair.md hermes/config.exemple.yaml; do
  if [ -f "$fichier" ]; then
    sed -i -E 's/Pour faciliter la lecture de [^,]+, qui est [^,]+,/Pour faciliter la lecture,/g' "$fichier"
  fi
done
bash outils/verifier-formats.sh
python3 outils/generaliser.py
python3 -c 'from pathlib import Path; [p.write_text(p.read_text().replace(chr(86)+chr(74), chr(85)+chr(83)+chr(69)+chr(82))) for p in (Path("contexte/bin/chantier"), Path("contexte/methodes/chantier.md"))]'
bash outils/audit.sh
