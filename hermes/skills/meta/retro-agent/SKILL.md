---
name: retro-agent
description: "Rétrospective hebdomadaire de l'agent Hermès sur ses propres sessions : repère où USER a dû reprendre la main, qualifie la cause, applique au plus 3 corrections durables et cherche un levier (capacité manquante). À utiliser quand USER dit « fais la rétro », « où tu t'es planté », ou par le cron hebdomadaire."
version: 2.0.0
metadata:
  hermes:
    tags: [meta, qualite, retrospective, auto-amelioration]
    related_skills: [verifier-avant-livraison, r]
disable-model-invocation: true
---

# Rétro agent : apprendre de ses propres sessions

**Sommaire**
- 0. Deux cadences
- 1. Extraire les signaux (0 token)
- 2. Lire les 2-3 sessions les plus chaudes
- 3. Qualifier chaque friction
- 3bis. Test du levier
- 4. Appliquer les corrections
- 5. Journaliser
- 6. Livrer à USER
- Pièges

L'agent lit ses transcripts de la semaine, trouve où USER a dû reprendre la main, et transforme chaque friction en correction durable. La sortie utile est le diff, pas le rapport. Le signal le plus précieux est la répétition humaine : chaque fois que USER redemande, reformule ou relance, l'agent a coûté un tour de trop.

## 0. Deux cadences

| Passe | Quand | Fenêtre | Objet |
|---|---|---|---|
| Friction | lundi 8h47 (`fe10c91539e7`) | 7 jours | corriger règles, patcher skills |
| Levier | le 3 du mois 9h23 (`090d2e809470`) | 30 jours | ajouter une capacité (§3bis seulement, sans patch) |

## 1. Extraire les signaux (0 token)

```bash
python3 ~/.hermes/scripts/retro-extract.py --jours 7 > /tmp/retro.json
```

Par session : `score_friction`, `frictions` (repetition, echec, correction, relance, agacement, verification), `boucles` (même outil >= 4 fois d'affilée), `outils_en_erreur`, `tours_agent` vs `tours_user` (ratio > 15 sur une tâche simple = suspect). Options : `--jours N`, `--min-score N`.

Contrôle des skills corrigées par USER (même passe, 0 token) : `~/.claude/outils/issue-skills.py 7` puis `~/.claude/outils/usage-skills.py 7 --rates`. Une skill corrigée dans plus de 25 % des sessions suivies (3 minimum) se traite selon [references/controle-skills-corrigees.md](references/controle-skills-corrigees.md). Ces corrections comptent dans la limite de 3 du §4.

## 2. Lire les 2-3 sessions les plus chaudes

Tout est dans `~/.hermes/state.db` ; `fichier` vaut `db:<session_id> [source/topic] titre`.

```bash
python3 - <<'PY'
import sqlite3
con = sqlite3.connect("file:$HOME/.hermes/state.db?mode=ro", uri=True)
for r, c in con.execute("select role, substr(replace(content,char(10),' '),1,300) "
    "from messages where session_id=? and role in ('user','assistant') and content<>'' "
    "order by id", ("<session_id>",)):
    print(f"{r}: {c}")
PY
```

Pour une friction précise, lis les 2 messages qui la précèdent : la promesse non tenue s'y voit. Trois sessions au plus : trois causes racines valent mieux que vingt symptômes.

## 3. Qualifier chaque friction

1. Qu'est-ce que USER voulait vraiment ?
2. Au bout de combien de tours l'agent aurait-il dû pivoter ? Nomme le tour.
3. Quelle règle, en une phrase, aurait évité ça ?
4. Une règle suffit-elle ? Si l'agent ne pouvait pas mieux faire avec ses outils, passe au §3bis.

| Famille | Où corriger |
|---|---|
| Persévération (10 tours sans issue) | skill du domaine : règle de pivot chiffrée |
| Livraison non vérifiée | `verifier-avant-livraison` |
| Connaissance manquante (fait déjà connu re-cherché) | mémoire ou fiche `~/contexte/` |
| Outil mal utilisé | skill de l'outil, section Pièges |
| Malentendu de cadrage | `SOUL.md` ou skill de style |
| Capacité manquante (bon jeu, mauvais outils) | nouvel outil : §3bis |

## 3bis. Test du levier

Sur l'ensemble des frictions, pas une par une : existe-t-il une capacité absente dont l'ajout rendrait plusieurs frictions structurellement impossibles ? Si oui, c'est le livrable de la rétro. Méthode (regrouper par manque, chercher l'outil existant avec la skill `recherche`, estimer, construire et tester) et axes : [references/chasse-au-levier.md](references/chasse-au-levier.md).

Un levier s'installe, se teste, se documente dans la skill concernée et se commite : une capacité non câblée dans une skill n'existe pas pour l'agent. Un levier par rétro au plus, et il doit sortir d'une friction réelle du journal.

## 4. Appliquer les corrections

Au moins un changement écrit, 3 au plus (la dilution tue l'adhérence). Par préférence :
- installer et câbler le levier du §3bis ;
- patcher une skill (`skill_manage action=patch`) : ajouter le piège à sa section « Pièges » ;
- créer une skill seulement si le sujet est nouveau et reviendra ;
- écrire en mémoire un fait déclaratif (état du monde), jamais un impératif ni le contenu d'une tâche ;
- mettre à jour `~/contexte/` pour un ancrage infra (chemin, port, machine).

## 5. Journaliser

En tête de `~/.hermes/retro/JOURNAL.md` :

```markdown
## Semaine du <date> : score <total>

- **Angle mort** : <une phrase>
- **Cause** : <famille> : <où exactement>
- **Corrigé** : <fichier patché ou fait mémorisé>
- **Levier** : <capacité ajoutée, ou « aucun : pas de manque structurel »>
- **À surveiller** : <ce qui devrait baisser la semaine prochaine>
```

Compare avec la semaine précédente. Même cause trois rétros de suite : le correctif est au mauvais endroit, remonte-le d'un cran (skill vers `SOUL.md`, fait mémoire vers fiche contexte).

## 6. Livrer à USER

Message Telegram court, réponse d'abord, sans tableau ni préambule. Semaine propre : deux lignes.

```
Rétro semaine : <N> frictions, <M> sessions analysées.

**L'angle mort** : <une phrase>

**Levier** : <capacité ajoutée et testée, ou rien>

- <correction 1 appliquée>
- <correction 2 appliquée>

Tendance : <en baisse / stable / en hausse> vs semaine dernière.
```

## Pièges
- Volume n'est pas problème : 200 appels d'outils peuvent être sains ; 12 tours où USER répète trois fois ne le sont pas. Le script compte, il ne juge : un score élevé sur une exploration voulue est un faux positif.
- Ne réécris jamais une skill entière sur une seule session : patche.
- Les sessions du jour sont incomplètes : ne les compte pas comme échec.
- Une rétro sans recherche de levier est incomplète, même avec de bons patchs.
- `sessions_analysees: 0` n'est jamais une semaine propre : compte les messages `user` dans `state.db` avant de répondre `[SILENT]`.
- Autres pièges datés (comptage, cadence, extracteur) : [references/pieges-retro.md](references/pieges-retro.md).
