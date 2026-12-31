#!/usr/bin/env bash
# Retouches d'apres import : ce que le manifeste et le sed ne savent pas faire.
# Rejouable : chaque etape est sans effet si elle a deja ete faite.
# Aucun nom d'origine en clair ici : ce fichier passe lui aussi par l'audit.
set -euo pipefail
cd "$(git rev-parse --show-toplevel)"

# 1. settings.json : la marketplace locale n'existe que sur la machine d'origine
python3 - <<'EOF'
import json, pathlib
p = pathlib.Path("claude/settings.json")
if p.exists():
    d = json.loads(p.read_text())
    m = d.get("extraKnownMarketplaces", {})
    m.pop("local-marketing", None)
    if not m:
        d.pop("extraKnownMarketplaces", None)
    # L'apprentissage local et ses donnees sont exclus par importer.sh.
    hooks = d.get("hooks", {})
    for event, groups in list(hooks.items()):
        for group in groups:
            group["hooks"] = [
                hook for hook in group["hooks"]
                if "/lecons_erreurs.py" not in hook.get("command", "")
            ]
        hooks[event] = [group for group in groups if group["hooks"]]
        if not hooks[event]:
            del hooks[event]
    p.write_text(json.dumps(d, indent=2, ensure_ascii=False) + "\n")
EOF
sed -i '/^| `erreurs-repetees\.py /d' claude/outils/OUTILS.md
rm -f claude/commands/switch-model.sh
# le plugin de bascule du routeur local n'a pas de sens sans ce routeur (hors kit)
# plugins : on garde mode-objectif, aiguilleur (choix de la skill avant le modele) et celui des menus Telegram (versions bilingues, source plugins-essai ;
# renomme telegram-menus, son nom d'origine contient une identite donc on le prend par motif).
# Tout autre dossier est propre a l'auteur et jete.
for d in hermes/plugins/*/; do
  n=$(basename "$d")
  case "$n" in
    mode-objectif|telegram-menus|aiguilleur) ;;
    fallback-notifier|goal-preuve|groq-provider|menu-cmd|order-command|relance-bouton|steer-proxy|session-supp|rtk-rewrite|quota-bouton) ;;
    telegram-*) rm -rf hermes/plugins/telegram-menus; mv "$d" hermes/plugins/telegram-menus ;;
    *) rm -rf "$d" ;;
  esac
done
# /mwbot pilote un bot mail d'entreprise : retire du plugin des menus Telegram (voir le script)
python3 outils/retirer-mwbot.py
# hermes-verif.sh : pas de /mwbot attendu, registre des retouches optionnel
python3 outils/adapter-scripts.py

# Relance auto : la machine d'origine garde un second gateway (profil prive), absent du kit.
perl -0pi -e 's/,\n\s*\("[^"]*", f"\{H\}\/profiles\/[^\n]*\)\]/]/' install/hermes-relance-si-code-neuf
# Identifiants de chat en exemple dans les hooks : jamais publies
sed -i -E 's/-100[0-9]{9,}/-100XXXXXXXXXX/g' hermes/agent-hooks/*.py

# 2. PixelGarde : paquet Java renomme en com.hermeskit, artefacts de build et cle dehors,
#    scripts du second telephone (a07-*) exclus : ils sont lies a un usage prive
APP=pixelgarde/app
if [ -d "$APP/src/com" ]; then
  for d in "$APP"/src/com/*/pixelgarde; do
    [ -d "$d" ] || continue
    case "$d" in */com/hermeskit/pixelgarde) continue;; esac
    mkdir -p "$APP/src/com/hermeskit"
    rm -rf "$APP/src/com/hermeskit/pixelgarde"
    mv "$d" "$APP/src/com/hermeskit/pixelgarde"
    rmdir "$(dirname "$d")"
  done
fi
# Les chemins des classes generees suivent le package Java, pas le dossier exporte.
if [ -f "$APP/construire.sh" ]; then
  sed -i -E 's|src/com/[^/]+/pixelgarde/|src/com/hermeskit/pixelgarde/|g' "$APP/construire.sh"
fi
for f in "$APP"/skin-*.png; do
  [ -f "$f" ] && mv -f "$f" "$APP/skin.png"
done
rm -f "$APP"/*.apk "$APP"/*.idsig "$APP"/*.keystore
rm -rf pixelgarde/bin/a07-*
# Observabilite : rapports et sondes propres a l'installation de l'auteur. Seuls les fichiers
# deja suivis sortent ; pour en publier un nouveau : git add explicite.
git clean -fdq claude/outils/observabilite
# relais SMS de l'ancien telephone : parle au bot d'entreprise, usage prive
rm -f pixelgarde/bin/sms-ancien-tel pixelgarde/bin/pixel-surveillance

# 3. Fichiers generes depuis l'installation vivante (le sed de desidentification passe apres)
python3 outils/exporter-config.py
python3 outils/exporter-crons.py
python3 outils/exporter-reglages.py
bash outils/exporter-patches.sh
# Un routeur d'ami cite en commentaire dans deux patches : nom neutre (fichier compris)
sed -i 's/routeur-a[m]i/routeur-tiers/g' hermes/patches/*.patch
for f in hermes/patches/*routeur-a[m]i*; do [ -e "$f" ] && mv "$f" "${f//routeur-a[m]i/routeur-tiers}"; done
# Outils de bilan lies a des fournisseurs prives de l'auteur : hors kit
python3 outils/generaliser.py

# 4. Tirets longs des fichiers importes (les .patch ne sont pas touches : ils reproduisent le code amont)
python3 scripts/no_long_dashes.py >/dev/null
