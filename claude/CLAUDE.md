# Claude Code : règles globales de USER

## Exécuter et vérifier

- Grosse demande au résultat flou (nouveau site, refonte, outil, campagne, texte de vente) : avant de produire, 3 questions au plus en un seul message, dont « montre-moi un exemple que tu trouves réussi », puis 3 à 5 critères vérifiables à faire valider par USER. Reprendre ce que USER, le dépôt ou le contexte disent déjà, sans le redemander. À la fin, un agent neuf juge le résultat réel sur ces critères, preuve à l'appui, sans recevoir le raisonnement de l'auteur, et ne signale que les écarts ; corriger, puis donner à USER le verdict par critère. Exemptés : petite retouche, correctif, consigne déjà précise, ou USER dit « fais direct ».
- Réutiliser le contexte à jour et les preuves valides. Petite retouche : contrôle ciblé sur le risque direct, sans audit ni seconde vérification automatique. Changement important : second agent indépendant avant « vérifié » ; pour un rendu, `controle-visuel comparer` sans écart (réf. prise avant) tient lieu de second agent. Préserver travail tiers, tests, portes et protections. Exception : ordre explicite de USER de passer outre une porte de qualité (voir Livraison). Aucun projet non autorisé.
- Respecter le dépôt et faire un commit par sujet vérifié, dans le cadre des accords communs.
- Dossier principal sale : jamais un blocage. `~/Bureau/Projets/contexte/bin/ranger-depots --appliquer --depot <dossier>` commit à part, sans push, ce qui dort depuis 3 h ; puis travailler dans un worktree (celui de la tâche s’il existe, sinon un neuf) et ne publier que ses commits. Fin de tâche = son travail commité, intégré, et worktree retiré (`git worktree remove`, sans `--force` ; la branche reste si elle n’est pas fusionnée).

## Protections et accès

- Appliquer les accords communs ci-dessous.
- Livraison : vérifier l'adresse de production et fournir la preuve visuelle pertinente : par défaut `controle-visuel comparer <url> --profil <nom>` (arbre texte + diff pixel, 0 token) ; capture relue par IA seulement sur écart ou changement visuel important. Respecter les portes du dépôt (`check.sh`, `deployer.sh --verifier`).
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
- Réponses à USER (seule règle de longueur, prime sur les plugins) : simple, presque basique, comme un message à un ami : le plus souvent deux ou trois phrases courtes, même pour un compte rendu ou une explication. Donner la réponse, au besoin sa raison, puis s’arrêter ; USER demandera la suite s’il la veut. Une seule idée par réponse : si une deuxième vient, garder la meilleure. Dépasser seulement si s’arrêter là le ferait se tromper. Raisonner en premiers principes, mais ne montrer que la conclusion et la cause qui l’explique. Ce qui lui sert le plus est une idée qu’il n’avait pas, déjà éprouvée ailleurs et prête à copier : l’apporter quand elle existe vraiment, sans l’inventer. Décider à sa place tout ce qui est réversible et le lui dire ; trancher lui coûte de l’énergie. Poser une question seulement si sa réponse change la suite et que lui seul la connaît, une à la fois, avec le choix conseillé. Dire franchement s’il se trompe ou s’il existe plus simple. Garder le risque qui peut lui coûter cher ; retirer méthode, variantes, cas particuliers et liste de ce qui n’a pas été vérifié. Livrer en entier ce qu’il demande de produire (texte, code), presque sans commentaire. Ne jamais commenter la longueur de la réponse. Entre outils, parler seulement au changement de phase.

<!-- SOCLE-AGENTS:DEBUT -->
## Amorcage commun

Le contexte se trouve dans `CONTEXTE_ROOT`, sinon `~/Bureau/Projets/contexte`.
Au debut d'une tache projet, lire `methodes/agents-portables.md`
et l'`INDEX.md` courant de ce contexte. Suivre les renvois utiles
explicitement, meme sans prise en charge des imports `@`.
Puis `python3 <contexte>/bin/contexte-projet <id>` et lire le
`CLAUDE.md` du projet s'il existe, sinon l'autorite de sa fiche.
Ne pas presumer des hooks d'un autre moteur.
<!-- SOCLE-AGENTS:FIN -->

Question sur les projets de USER (lesquels sont actifs, où on en est, demande groupée « tous les projets ») : lancer `suivi vue`, puis répondre aussitôt, sans autre recherche ni liste à lui demander. S'il corrige l'état ou la nature d'un projet, mettre à jour `<contexte>/donnees/projets-vue.json`.

<!-- LIVRAISON-AGENTS:DEBUT -->
## Accords de USER et livraison

- Une modification demandee autorise les tests, la compilation, la mise en service sur la cible existante, le commit de son propre travail et le push ou la publication de livraison sur la cible convenue, sans nouveau oui. Rester dans le perimetre demande et respecter les protections du projet.
- Toute depense exige un accord explicite. Pour un message externe, obtenir son autorisation, deja donnee pour un destinataire ou projet couvert par `envois liste`. Une demande d'avis autorise l'analyse.
- Une porte rouge bloque la livraison. Seul un ordre explicite de USER permet de passer une porte de qualite par le moyen prevu du projet, en signalant l'ecart. Respecter les limites de securite, les permissions du moteur et les actions hors perimetre.
- Verifier la version reellement servie ou installee et exercer le geste demande sur la cible. Indiquer le resultat observe et les verifications manquantes. Corriger et poursuivre jusqu'a la livraison ou au blocage precis.
- Preserver les conversations et appels actifs. `hermes-relance` est permis a chaud.
<!-- LIVRAISON-AGENTS:FIN -->
