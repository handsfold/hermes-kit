# Chantier : un travail isole, avec sa porte

Nee le 2026-11-08. Un chantier est un agent qui modifie du code sans jamais
toucher le depot principal, et qui ne se declare pas fini tout seul.

## Le principe

Un agent qui rend du travail rend une **branche neuve dans un worktree git** et
la sortie d'une **porte**. Jamais l'inverse. La porte decide si le rapport vaut
une relecture ; sans porte passee, le rapport ne s'affiche pas comme pret.

C'est la difference entre « l'agent dit qu'il a fini » et « quelque chose le
prouve ». Mesure du 2026-11-08 : un agent a rendu un rapport vert sur une mission
sans objet, sans qu'on sache si le code compilait.

## Le lancer

```bash
chantier lancer "<objectif>" --zone <fichier ou dossier> [--zone ...]
```

- `--zone` est obligatoire.
- `--sujet <cle>` nomme le sujet. Sans lui, la cle est un slug de `--nom`, sinon de
  l'objectif (40 caracteres au plus). Le registre garde `sujet`, `projet`, `worktree`
  et `branche`.
- Meme depot et meme sujet qu'un chantier actif, ou `pret` / `echec_porte` sans
  `fusion == "fusionne"` : pas de 2e worktree. Le nouvel agent reprend le worktree et
  la branche existants (`agent-fond lancer --dossier <worktree>`, sans `--worktree`),
  et `chantier` copie `worktree`, `branche` et `dossier.src` dans son dossier d'agent
  pour que `fusionner` marche. agent-fond n'est pas modifie. La consigne dit
  qu'il s'agit d'une reprise.
- Sinon le worktree est **automatique** : `<projet>-worktrees/wt-<slug>`, branche
  `chantier-<slug>` sur la branche courante. `--sans-worktree` pour s'en passer.
- La porte est lue dans le champ `Portes` de la fiche du projet, executee apres
  le travail. **Sans porte, le chantier ne part pas** (sortie 3) ; `--sans-porte`
  pour l'assumer sciemment (aucune porte executee, fusion alors interdite).
- Le premier fragment entre accents graves du champ `Portes` est la commande.
  Si plusieurs verifications sont necessaires, les reunir dans ce fragment avec
  `&&`. Les livraisons, commandes distantes et redemarrages ne sont pas des portes.

### Le verrou de zone

Une zone reste prise quand le statut est `en_attente` ou `en_cours`. Elle reste prise
aussi en `pret` ou `echec_porte`, tant que l'entree n'a ni `fusion: "fusionne"` ni le
statut `abandonne`. Le champ `fusion` (`fusionne`, `conflit`, `porte_rouge`) est ecrit
par `bin/integrer`. Un meme sujet du meme depot ne se bloque pas lui-meme.

### La file

Zone prise par un autre sujet : pas de refus. La demande entre au registre avec
`statut: "en_file"`, `chantier lancer` rend 0 et dit qui tient la zone.
`chantier tick` lance, dans l'ordre, les demandes dont la zone est libre et qui passent
le plafond. Il tourne sous le meme `flock` que le registre : on peut le mettre en cron.
`chantier abandonner <id>` retire une demande en file.
`chantier liste --sujets` donne une ligne par sujet ouvert.

### Les plafonds

Sous le meme verrou que les zones : 12 chantiers actifs par depot, 8 au total
(sortie 4). `CHANTIER_MAX_DEPOT` et `CHANTIER_MAX_TOTAL` les reglent, `--force` les
depasse explicitement. Un conflit de zone met en file, jamais `--force`.
Pour les tests, `CHANTIER_AGENT_FOND` designe un faux agent-fond.

## La fin d'un chantier

Statuts : `pret` (porte passee), `echec_porte` (porte rouge, sa sortie dit quoi
corriger), `coince` (agent muet, tue), `echec`, `interrompu`.

Le rapport part dans la file du QG dans les deux cas. Une porte rouge porte son
extrait de sortie, c'est la seule chose a lire pour savoir quoi reprendre.

```bash
chantier liste          etat de tous les chantiers
chantier voir <id>      rapport, branche, sortie de porte
chantier fusionner <id> merge la branche, puis supprime worktree et branche
```

`fusionner` **refuse** plutot que de forcer : travail non commite dans le
worktree, porte absente ou rouge, index principal deja prepare, ou modifications locales recouvrant les
chemins de la branche. Une salete sur d'autres fichiers ne bloque pas et reste
intacte. La porte est rejouee avant fusion. Il n'y a qu'un point d'entree vers
la branche courante, tenu par USER. Apres revue, commiter explicitement le diff
selectionne dans le worktree avant de demander la fusion.

## Le chien de garde

Un agent dont le journal ne bouge plus de 12 minutes est tue et marque `coince`
(`HEARTBEAT_MIN` pour regler). Un agent coince est relance avec sa consigne
corrigee : rien d'important ne vit dans sa session, l'etat est dans le worktree.

## Ce que le chantier ne fait pas

L'agent ne commite pas, ne fusionne pas et ne deploie pas. Ce
sont des gestes de USER. Le launcher depose le rapport dans la file QG existante,
sans doubler l'envoi dans le topic d'origine. Le plafond est de 4 chantiers par depot et 8 au total,
mesure de Context Studios : au-dela, on convertit du temps de frappe en temps de
lecture, ce qui est pire.

## Ordre de reprise quand un chantier revient

1. `chantier voir <id>` : si `coince`, corriger la consigne et relancer.
2. Si `echec_porte`, lire la sortie de porte, corriger, relancer.
3. Si `pret`, relire le diff du worktree (`git -C <worktree> diff <base>`).
4. Apres revue et commit explicite, `chantier fusionner <id>` si les fichiers
   touches ne recouvrent pas du travail local.

## Inbox centrale, trois regimes

`chantier inbox --json` expose l'etat durable des chantiers, meme finis.
`qg-attente inbox` lit les rapports ouverts dans la file QG existante :

- `notify` : information accumulee, aucune interruption ni memoire injectee.
- `question` : panne, porte rouge ou agent coince. Reprise attendue.
- `review` : code a relire avant une action. Tous les worktrees finis sont ici.

`agent-fond lancer ... --regime notify|question|review` permet de nommer un
rapport de lecture. Une panne force `question`, un worktree force `review`.
Aucun silence ni rapport lu ne vaut autorisation. Le relais QG vers les topics
reste celui qui existe, sans nouveau bus de dispatch.

## Limites mesurees

Moteur unique : Claude Code (`claude -p`) via `~/bin/agent-fond`, branche sur le
routeur ami par `~/bin/claude-routeur` (abonnement Claude refuse le 29/11 ; `chantier
consulter` passe par le meme helper). Modele par defaut `sonnet` (alias accepte par le
routeur), `--modele` pour changer. Chaque mission garde `claude-resultat.json`
(`--output-format json` : modele reel dans `modelUsage`, `total_cost_usd`, tokens) ;
`chantier voir <id>` les affiche. Un cout nul ne prouve pas la gratuite (routeur ami).

Le seuil du chien de garde peut tuer
une longue execution d'outil silencieuse. Un depot sans
commit ne peut pas fournir de worktree : aucune initialisation automatique ne
commite le travail de USER.

Pi a ete retire le 30/11 (archive `~/.local/state/archive-pi-20261130.tgz`) : plus
de `reprendre` ni d'outils Pi. Pour corriger apres un rapport, lancer un nouveau chantier.

Le lancement exige un cadrage lisible et complet et transmet la fiche exacte,
les declarations de fichiers sensibles et l'etat Git au worker. Cela ne prouve
pas a lui seul la validite des declarations : chemins, branche, commande et
fichiers sensibles sont verifies progressivement sur chaque projet utilise.

## Integration automatique

`integrer [<id>] [--essai]` (accord de USER du 2026-12-03) traite les chantiers
`pret` avec worktree dont `fusion` n'est pas `fusionne`, un seul integrateur a la
fois (flock). Par chantier : commit sur sa branche, rebase sur la branche
principale du depot, porte rejouee, `merge --ff-only`, puis worktree et branche
supprimes si propres. Jamais de push ni de deploiement.

Echec : champ `fusion` du registre = `conflit` (rebase, ou `depot_principal_sale`
si le depot principal a des modifications sur les memes fichiers) ou `porte_rouge`,
avec date et detail, plus un rapport `question` dans la file QG. `--essai` liste
les candidats sans rien ecrire. Timer : `integrer.timer` (10 min), a activer par USER.

Integration ciblee (2026-12-05, accord de USER pour FOTA) : `integrer --projet <depot>`
ne traite que les chantiers de ce depot puis lance sa file d'attente (`tick` limite
au projet). Unite `integrer-fota.timer` (10 min, Persistent) active ;
`integrer.timer` global reste desactive (il fusionnerait tous les projets).
Un echec (conflit, porte rouge) garde `fusion_cle` = sha branche:sha base : une
seule alerte QG, nouvel essai des que la branche ou la base bouge. Pas de push,
pas de deploiement. Nouveau projet : copier l'unite en changeant `--projet`.
