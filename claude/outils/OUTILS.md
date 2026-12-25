# Outils d'analyse et supertool

Deplace de ~/.claude/CLAUDE.md le 2026-10-27 (2 250 tokens relus a chaque tour, lus ici a la demande).

## Outils d'analyse deja ecrits : les lancer, ne pas les reecrire

`~/.claude/outils/` contient les analyses que je refaisais en heredoc a chaque fois.
Un hook `PreToolUse` refuse une commande Bash quand l'un d'eux couvre deja le besoin.

| Outil | Ce qu'il donne |
|---|---|
| `mes-tokens.py [n]` | Repartition de ce que l'agent produit, par categorie |
| `jetons-bilan.py [jours]` | Etat des jetons OAuth et API (veilleur-jetons, 7 h 30) : dernier passage et pannes sur n jours |
| `mes-commandes.py [n]` | Taille, heredocs et repetition des commandes Bash |
| `rtk-bilan.py [jours]` | Gains RTK par jour, par commande, et ce qui passe a cote |
| `cache-bilan.py [jours]` | Compactages par seuil (marge, appels et ecart entre deux, rafales, sessions les plus compactees), anatomie (poids ecriture / lecture / sortie, allers-retours par demande, gros appels ecrits par cause, prefixes reecrits a chaud, socle au premier appel), budget par projet (sous-agents rendus au parent), contexte relu, cache repaye, equivalent $ par jour et sessions les plus cheres |
| `cout-modeles.py [jours]` | Mix de tokens par modele et cout API equivalent du meme mix sous chaque grille |
| `estimations.py [jours] [--liste N]` | Justesse des delais annonces : ratio reel / annonce par tranche |
| `mes-sorties.py [jours] [famille]` | Poids des sorties d'outils (captures comprises, sous-agents inclus) ; `opencli` detaille par sous-commande, plus commandes par run, echecs, doublons et enchainements |
| `conso-prime.py [jours] [--liste N]` | Consommation de **Prime Agent** : part ecriture / relecture / sortie, effort reel par modele, cache froid par tour, par jour, par modele, tours les plus chers |
| `conso-hermes.py [jours] [--topic N \| --gestes]` | Consommation REELLE d'Hermes en tokens via le proxy (`~/.hermes/proxy-usage.jsonl`) : par topic, cron, skill, modele, appels a cache froid ; `--gestes` : appels groupes, grosses sorties, skills rechargees |
| `refus-bilan.py [jours]` | Refus de raisonnement de Claude Code, par jour et par session, lus dans les transcripts : la visibilite demandee apres le ban du 2026-11-08 |
| `sensibles-bilan.py [jours]` | Vocabulaire sensible expose a Claude : reformulations du filtre du proxy (`sensibles.log`) et exposition brute dans les transcripts |
| `claude-bouclier.py [jours]` | L'etat du bouclier en une commande : config des mots, filtrages, refus, replis Opus, lecons. Fiche mere : `projets/claude-bouclier.md` |
| `routeur-skills.py --chercher "mots" [--limite 5]` | Recherche locale bornee dans le catalogue reel de Pi (liens, exclusions et frontmatter respectes). `--json` exporte le catalogue, `--generer` regenere la petite skill routeur. Aucun appel LLM. |
| `test-routeur-skills.py` | Regression : 40 phrases positives/negatives sur 5 skills, catalogue et recherche. Profil Pi : `node ~/.pi/agent/tests/skills-profile.test.mjs` (non-mutation, projets, restriction explicite, hook et taille du prompt). |
| `bilan-skills-pi.sh` | Rapport local : profil Pi, regression, usage et aiguilleur sur 15 jours. Timer unique le 25/11/2026 a 9 h, sorties dans `~/.claude/rapports/skills-pi/`. Aucun LLM ni envoi. Attention : usage-skills ne couvre pas encore Pi. |
| `aiguilleur-bilan.py [jours]` | Aiguilleur de skills (Sonnet choisit la skill avant le modele), Hermes (plugin `aiguilleur`), Claude Code (hook `hooks/aiguilleur-cc.py`) et Pi (extension `skills-profile.ts`) : tours vus, part injectee, voies (llm, cache, court, repli, muet, panne), latence ajoutee, skills choisies, et cout des appels `hk-aiguilleur` et `hk-aiguilleur-cc` au proxy |
| `latence-pi.py [--jours 3] [--json]` | Latence Pi demande -> livraison par tour, decomposee en temps LLM et temps outils, depuis les sessions `~/.pi/agent/sessions` : mediane/p75/p90, repartition par nombre de requetes LLM du tour, tours les plus lents et commandes bash les plus lourdes. Mesure du 2026-11-10 : la latence vient du nombre d'allers-retours, pas du modele ; scans interdits sur ~/Bureau/Projets (extension `latence-outils.ts`). Reglé par la demande « pourquoi Pi est lent » ; declencheurs.json l'y aiguille |
| `latence-cc.py [--jours 7] [--top 10] [--json]` | Section 0 « Reglages en place » : gardes de fond leves (3 hooks) et tours du proxy portant la directive de groupage (lignes `[directive] oui` du journal claude-proxy). Latence Claude Code, depuis `~/.claude/projects/*/*.jsonl` et les transcripts `subagents/` : tours de 5 min ou plus (mediane, p90, part modele/outils, appels modele), temps par outil, sous-agents par type et mode fond/attente, modele reel des sous-agents, boucles d'attente Bash (top normalise, arretees a 590 s ou plus) et commandes Bash les plus longues. Fusionne lenteur_cc, cause_lenteur, cause_lenteur2 et boucles_top (scratch Hermes) |
| `audit-skills.py [--perso] [--tout]` | Skills actives (Claude, Hermes, Prime) contre le guide Anthropic : SKILL.md > 500 lignes, fichier > 100 lignes sans sommaire, renvoi au 2e niveau, description trop longue. `--perso` lit le parc de `parc_skills.py` (3 dossiers, tri par source : `parc_skills.py` seul donne le compte). Page visuelle (Tailscale) : http://__HOST_IP__:8740/, unite `skills-audit.service` |
| `usage-skills.py [jours] [--dormantes] [--rates] [--hors-aiguilleur]` | Usage reel des skills (outil Skill, skill_view, lecture de SKILL.md) : les plus chargees, les dormantes, les doublons Claude et Hermes. `--rates` : sessions ou un mot de `declencheurs.json` est tape par USER sans que la skill soit chargee (% rate par skill). `--hors-aiguilleur` : sessions Hermes ou l agent charge seul une skill que l aiguilleur n avait pas injectee (`--voir=SKILL` pour les sessions) |
| `issue-skills.py [jours] [--remplir] [--relire] [--exemples SKILL]` | Issue de chaque skill (journal du hook `journal-skills.py`) : sessions suivies, part corrigee par USER (signal regex), confirmees par relecture, echecs d outils. `--remplir` reconstruit le passe depuis les transcripts. `--relire` fait juger chaque correction signalee par Sonnet (skill, agent ou aucune), verdicts dans `journal-skills/relu.jsonl` |
| `utilite-routines.py [jours] [--json]` | Utilite des routines sur 7 jours : cout, resultats produits, resultats repris par USER (message dans le topic de livraison sous 12 h, compare a l attendu au hasard), passages vides et leur cout. Timers : `usage non mesure` avec la raison. Alimente les Conseils de la semaine du cockpit (`donnees/blocs/conseils.py`) |
| `controle-skills.py [--sec]` | Controle hebdo (timer lundi 8 h) : format, liens casses, doublons, rates, skills corrigees ; depose au QG seulement s'il y a un ecart |
| `controle-mesure.py [--sec]` | Toute routine (timer, crontab, hote-1 et hotes de `~/.config/controle-mesure.conf`) qui appelle un modele sans se nommer au proxy, timers coupes dans le meme cas, part du journal proxy sans appelant, tours dont le cout depasse ce que valent leurs tokens (cumul de session compte comme un tour, ne le 27/10). Timer 8 h 30, QG seulement si l ecart change. Reparer : skill `mesure-partout` |
| `sonde_mesure.py` | Reperage commun (cockpit et controle) : drapeaux modele, local, se_nomme par routine, en JSON, sans commande ni secret. A distance : `ssh hote python3 - --crontabs a,b < sonde_mesure.py` |
| `sentinelle-revue.py [--sec] [--essai]` | Les 10 systemes de revue produisent-ils encore ? Age du fichier temoin, dernier passage des crons et timers. Timer 9 h chaque jour, alerte au QG seulement sur une panne nouvelle (nee de la collecte aveugle du 14/09 au 13/10) |
| `aiguillage-rejeu.py rejouer\|noter\|regle\|etapes\|boutons` | Aiguillage du standard vocal du QG : rejoue a blanc les 30 phrases de `~/.hermes/cache/aiguillage/corpus.jsonl` (faux HOME, rien ne part), note le bon topic, la regle « une question fermee » et le temps des etapes de `voixtour.log`. `--corpus controle` rejoue les 10 phrases neuves (`controle.jsonl`), `--modele <nom>` passe `QG_STANDARD_MODELE`, `AIG_SCRIPT=<chemin>` rejoue une autre version du standard. `boutons` rejoue 4 gestes sous rapport et compte les appels au modele (doit etre 0). Un « envoi reel : OUI » peut venir d un geste de USER en parallele : verifier la ligne. Fiche : `projets/qg.md` (section 2026-10-22) |

S'ils ne repondent pas exactement au besoin : **modifier le fichier**, jamais en
ecrire un jetable. Un nouvel outil d'analyse se pose ici et s'ajoute au tableau.

