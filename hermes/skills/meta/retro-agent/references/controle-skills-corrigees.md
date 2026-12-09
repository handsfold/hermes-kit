# Contrôle hebdo des skills corrigées par USER

Même passe du lundi, 0 token, deux commandes :

```bash
~/.claude/outils/issue-skills.py 7
~/.claude/outils/usage-skills.py 7 --rates
```

Toute skill **corrigée par USER dans plus de 25 % des sessions suivies** (3 sessions
suivies au moins) se traite comme suit :

1. `~/.claude/outils/issue-skills.py 30 --exemples <skill>` : lire les corrections et
   **remonter au contexte** (la session est dans `~/.claude/projects/`). Beaucoup de
   corrections sont du bruit (la skill était chargée, la correction portait sur autre chose) :
   ne retenir que celles qu'une règle de la skill aurait évitées.
2. Chercher le motif : règle absente, ambiguë, ou présente mais trop bas dans le fichier.
3. Trouver la vraie source (`readlink -f`). **Sauvegarder le dossier avant toute modif** :
   `/tmp/skills-avant-retours/<skill>/`.
4. Corriger la source, règles courtes et datées, en tête de la section concernée, sans
   doublon. Un paquet tiers (ex. `opencli-browser`, npm `@jackwener/opencli`) ne se modifie
   pas, écrire un fichier à nous (ex. `opencli-browser-poste`) et dire où il est appelé.
5. Vérifier : `~/.claude/outils/audit-skills.py --perso` reste à « 0 avec au moins un
   ecart ».

Ces corrections comptent dans la limite de 3 du §4.
`~/.claude/outils/controle-skills.py` (timer systemd, lundi 8 h) dépose déjà l'alerte au
QG, cette étape est le traitement, pas la détection.
