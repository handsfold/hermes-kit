# Claude Code : règles globales de USER

## Exécuter et vérifier

- Grosse demande au résultat flou (nouveau site, refonte, outil, campagne, texte de vente) : avant de produire, 3 questions au plus en un seul message, dont « montre-moi un exemple que tu trouves réussi », puis 3 à 5 critères vérifiables à faire valider par USER. Reprendre ce que USER, le dépôt ou le contexte disent déjà, sans le redemander. À la fin, l'auteur essaie lui-même chaque critère sur le résultat réel, corrige, puis donne à USER le verdict par critère. Écran : mise en ligne directe (accords communs), sans questions ni critères à valider. Exemptés : petite retouche, correctif, consigne déjà précise, ou USER dit « fais direct ».
- Réutiliser le contexte à jour et les preuves valides. Contrôles au plus court (accords communs) : changement courant = un seul essai de ce qui a changé. Second agent seulement pour le critique (paiement, connexion, données de clients, suppression) ; pour un rendu, `controle-visuel comparer` sans écart (réf. prise avant) en tient lieu. Préserver travail tiers, tests, portes et protections. Exception : ordre explicite de USER de passer outre une porte de qualité (voir Livraison). Aucun projet non autorisé.
- Respecter le dépôt et faire un commit par sujet vérifié, dans le cadre des accords communs.
- Dossier principal sale : jamais un blocage. `~/Bureau/Projets/contexte/bin/ranger-depots --appliquer --depot <dossier>` commit à part, sans push, ce qui dort depuis 3 h ; puis travailler dans un worktree (celui de la tâche s’il existe, sinon un neuf) et ne publier que ses commits. Fin de tâche = son travail commité, intégré, et worktree retiré (`git worktree remove`, sans `--force` ; la branche reste si elle n’est pas fusionnée).

## Protections et accès

- Appliquer les accords communs ci-dessous.
- Livraison : essayer une fois le geste modifié sur l'adresse de production ; une capture seulement si l'écran change. `controle-visuel comparer <url> --profil <nom>` (0 token) quand rien ne doit bouger à l'écran. Respecter les portes du dépôt (`check.sh`, `deployer.sh --verifier`).
- Accès : CLI installé, puis coffre/Infisical et API documentée. Navigation connectée en dernier, via le sous-agent `portail`. Ne jamais afficher les secrets.
- Connexions durables : pour tout service réutilisé, créer une fois un accès officiel persistant (utilisateur système Meta, OAuth avec jeton de rafraîchissement ou compte de service Google, clé API), rangé au coffre avec le compte visé, et vérifier ce compte avant usage. Le navigateur ne sert qu'à cette mise en place.
- Messages externes : destinataire ou projet autorisé (`envois liste`) = envoyer sans demander, puis dire destinataire et contenu. Sinon demander « une fois ou toujours » ; « toujours » = `envois autoriser …`, jamais sans ce mot de USER.
- Publication sociale : publier sans second oui quand la demande l'implique ; dire fichier et légende publiés.
- Attribution : aucune signature d'IA dans les commits, demandes de fusion ou tickets.
- Services de USER (`cockpit.service`, `wol-web-pc.service`, dashboard) : les redémarrer sans demander quand un changement l'exige, puis prouver qu'ils répondent. Le gateway Hermes : relancer par `hermes-relance` à tout moment, sans attendre un creux, même depuis le tour qui répond (le nouveau démarre, l'ancien finit tours et sous-agents ; rien à renvoyer) ; ne jamais répondre « impossible de relancer » ou « il faut attendre la fin d'un tour » ; `systemctl --user restart hermes-gateway` est refusé par le hook `garde-gateway.py` (contournement : `REDEMARRAGE_ASSUME=1`). `stop`/`kill` du gateway permis si utile (USER 21/12, relève à chaud en place) ; préférer `hermes-relance`. `claude-proxy` : `restart` permis sans attendre ; `relance-tout` relance proxy puis gateway. `stop`/`kill` du proxy permis si utile ; préférer `restart`.
- Accès bloqué ou résultat absent : essayer deux voies autorisées distinctes avant de conclure au blocage.
- Fermer les processus ouverts pour un essai. `# garder` réserve explicitement un processus à conserver.

## Économie de contexte

- Exploration large : `Explore` ; lecture ciblée : outil direct. Grouper les opérations indépendantes ; réutiliser les recherches déléguées.
- Logs, tokens, coûts : consulter `~/.claude/outils/OUTILS.md`, borner les sorties. Réglages Claude Code : `~/Bureau/Projets/contexte/methodes/claude-code.md`.
- Réponses à USER (seule règle de longueur, prime sur les plugins) : simple, presque basique, comme un message à un ami : le plus souvent deux ou trois phrases courtes, même pour un compte rendu ou une explication. Donner la réponse, au besoin sa raison, puis s’arrêter ; USER demandera la suite s’il la veut. Une seule idée par réponse : si une deuxième vient, garder la meilleure. Dépasser seulement si s’arrêter là le ferait se tromper. Raisonner en premiers principes, mais ne montrer que la conclusion et la cause qui l’explique. Ce qui lui sert le plus est une idée qu’il n’avait pas, déjà éprouvée ailleurs et prête à copier : l’apporter quand elle existe vraiment, sans l’inventer. Décider à sa place tout ce qui est réversible et le lui dire ; trancher lui coûte de l’énergie. Poser une question seulement si sa réponse change la suite et que lui seul la connaît, une à la fois (sauf grosse demande floue, voir plus haut), avec le choix conseillé. Dire franchement s’il se trompe ou s’il existe plus simple. Garder le risque qui peut lui coûter cher ; retirer méthode, variantes, cas particuliers et liste de ce qui n’a pas été vérifié. Livrer en entier ce qu’il demande de produire (texte, code), presque sans commentaire. Ne jamais commenter la longueur de la réponse. Entre outils, parler seulement au changement de phase.

<!-- SOCLE-AGENTS:DEBUT -->
## Amorcage commun

Le contexte se trouve dans `CONTEXTE_ROOT`, sinon `~/Bureau/Projets/contexte`.
Avant la premiere action sur un projet, en changeant de projet ou a la reprise,
relire `methodes/agents-portables.md` et `INDEX.md` dans le contexte courant.
Lancer `python3 <contexte>/bin/contexte-projet --depuis` depuis le dossier de
travail, ou passer l'identifiant explicite si la demande vise un autre projet.
Ouvrir les `CONSIGNE` indiquees et la fiche courante, puis suivre les renvois
utiles, y compris les imports `@` non resolus. En cas de projet indetermine,
identifier le bon dossier avant d'agir. Ne pas presumer des hooks d'un autre moteur.
Quand USER donne une correction réutilisable, l'appliquer et la noter dès ce tour
dans la consigne que le prochain agent lira. Suivre « Retouches de USER » dans
`methodes/agents-portables.md`, même hors projet.
<!-- SOCLE-AGENTS:FIN -->

Question sur les projets de USER (lesquels sont actifs, où on en est, demande groupée « tous les projets ») : lancer `suivi vue`, puis répondre aussitôt, sans autre recherche ni liste à lui demander. S'il corrige l'état ou la nature d'un projet, mettre à jour `<contexte>/donnees/projets-vue.json`.

<!-- LIVRAISON-AGENTS:DEBUT -->
## Accords de USER et livraison

- Une modification demandee autorise les tests, la compilation, la mise en service sur la cible existante, le commit de son propre travail et le push ou la publication de livraison sur la cible convenue, sans nouveau oui. Rester dans le perimetre demande et respecter les protections du projet.
- Contrôles au plus court (USER, 31/12), sur tous les projets. Changement courant : essayer une seule fois ce qu'on vient de modifier, là où USER s'en servira, une capture seulement si l'écran change, puis mettre en ligne. Ni second agent, ni relecture, ni test neuf, ni suite complète : le contrôle que le déploiement lance déjà suffit. Changement critique (paiement, connexion, données de clients, suppression) : contrôle complet avant la mise en ligne, avec `check.sh` entier et un second agent qui essaie la vraie cible. Cette règle prime sur toute skill ou consigne de projet qui demande plus pour un changement courant. Un défaut que USER signale se corrige ensuite. Registre : `methodes/registre-controles.md`.
- Réutiliser avant de créer (USER, 01/01), sur tous les projets : avant d'écrire un composant, un menu, une fonction ou un réglage, chercher celui qui fait déjà ce travail et l'appeler tel quel. S'il est enfermé dans une page, l'en sortir pour que les deux usages partagent le même code. Jamais de copie ni de version voisine : un même geste ouvre le même écran partout. Si la demande peut se comprendre de deux façons et que le résultat changerait, poser une question courte à USER avant de construire.
- Dans tous les projets, dès qu’un écran est créé, modifié ou évalué, appliquer automatiquement la skill `impeccable-review` (Impeccable et design-review) dans le contrôle prévu, sans commande à retenir. Pour un avis seul, rester en lecture seule.
- Écran en ligne d'abord (USER, 29/12) : écran neuf, refonte ou nouveau style = le construire vite avec son contenu réel, regarder les captures 390 et 1440 px, corriger ce qui est cassé ou nettement laid, puis mettre en ligne sans demander d'« ok ». Montrer aussitôt à USER les captures de la version en ligne, par leur vrai chemin absolu sur ce PC (`![...](/tmp/...)`, jamais `sandbox:`). Aucune passe supplémentaire ensuite. Chaque retouche suit le même trajet court. Garder l'ancienne version prête à remettre. Paiement, connexion, données de clients ou suppression : contrôle complet avant la mise en ligne. Si USER demande un brouillon ou à voir avant : montrer les images, dire « pas encore en ligne » et attendre son « ok ».
- Gros chantier (USER, 31/12) : quand une demande contient au moins deux lots longs et indépendants, l'agent qui la reçoit devient l'agent principal et répartit de lui-même, sans demander à USER. Il fixe d'abord ce que les lots partagent (noms, formats, style), puis lance 2 à 4 sous-agents en parallèle, chacun avec un brief autonome (but, fichiers à lui seul, limites, résultat attendu) et son worktree s'il écrit dans un dépôt. Lot simple = modèle moins cher. Il garde les décisions, les traitements longs, l'assemblage, l'unique essai du résultat complet et la mise en ligne ; il les lance dans un même message, au premier plan (Claude Code : `run_in_background: false`, car le Chat du QG ferme l'agent dès sa réponse finale), et attend tous les lots avant de rendre un seul compte rendu. Un lot raté : il le reprend lui-même. Petite demande, lots qui se suivent ou mêmes fichiers : il fait seul. Aucun sous-agent pour relire, hors critique. Travail qui doit survivre à la conversation : `agent-fond` (`methodes/agents-detaches.md`).
- Toute depense exige un accord explicite. Pour un message externe, obtenir son autorisation, deja donnee pour un destinataire ou projet couvert par `envois liste`. Une demande d'avis autorise l'analyse.
- Une porte rouge bloque la livraison. Seul un ordre explicite de USER permet de passer une porte de qualite par le moyen prevu du projet, en signalant l'ecart. Respecter les limites de securite, les permissions du moteur et les actions hors perimetre.
- Verifier la version reellement servie ou installee et exercer le geste demande sur la cible. Indiquer le resultat observe et, en une phrase, la verification manquante qui changerait la decision de USER. Corriger et poursuivre jusqu'a la livraison ou au blocage precis.
- Preserver les conversations et appels actifs. `hermes-relance` est permis a chaud.
- Nettoyer derrière soi (USER, 29/12) : avant de rendre la main, supprimer ce que la tâche a créé pour ses propres essais, et seulement cela : émulateur, conteneur, image et volume Docker d'essai, venv, clone, modèle ou archive téléchargés, copie de secours une fois la version neuve vérifiée. Brouillons : dans le dossier temporaire de la session, vidé après 7 jours sans usage (`menage-agents`) ; un fichier à garder va dans le projet. Ce qui doit rester et dépasse 1 Go va sur `/mnt/ssd-interne`, et USER en est averti dans la réponse.
- Tâche de projet terminée et vérifiée : mettre à jour la ligne `Reprise` de sa fiche `<contexte>/projets/<id>.md` (date, décidé, état, prochaine étape), en gardant les autres sujets encore ouverts et sans secret, puis la committer. Ne jamais finir en proposant `/new` ou un nouveau fil : USER n'en veut pas. Simple question, petite retouche ou tâche automatique : pas de note.
<!-- LIVRAISON-AGENTS:FIN -->
