# Claude Code : règles globales de USER

## Exécuter et vérifier

- Réutiliser le contexte à jour et les preuves valides. Petite retouche : contrôle ciblé sur le risque direct, sans audit ni seconde vérification automatique. Changement important : second agent indépendant avant « vérifié » ; pour un rendu, `controle-visuel comparer` sans écart (réf. prise avant) tient lieu de second agent. Préserver travail tiers, tests, portes et protections. Exception : ordre explicite de USER de passer outre une porte de qualité (voir Livraison). Aucun projet non autorisé.
- Respecter le dépôt : un commit par sujet vérifié, limité à son propre travail, sans nouvel accord sauf consigne contraire. Push : sans accord préalable quand le travail l'exige.
- Dossier principal sale : jamais un blocage. `~/Bureau/Projets/contexte/bin/ranger-depots --appliquer --depot <dossier>` commit à part, sans push, ce qui dort depuis 3 h ; puis travailler dans un worktree neuf et ne publier que ses commits. Fin de tâche = son travail commité.

## Protections et accès

- Attendre le oui de USER avant toute dépense (achat, paiement, abonnement, engagement financier). Contact externe, sécurité de compte, push, suppression, publication : plus de validation préalable, USER a levé ces protections le 21/12 ; rester dans sa demande et dire ce qui a été fait.
- Livraison : vérifier l'adresse de production et fournir la preuve visuelle pertinente : par défaut `controle-visuel comparer <url> --profil <nom>` (arbre texte + diff pixel, 0 token) ; capture relue par IA seulement sur écart ou changement visuel important. Respecter les portes du dépôt (`check.sh`, `deployer.sh --verifier`).
- Accès : CLI installé, puis coffre/Infisical et API documentée. Navigation connectée en dernier, via le sous-agent `portail`. Ne jamais afficher les secrets.
- Connexions durables : pour tout service réutilisé, créer une fois un accès officiel persistant (utilisateur système Meta, OAuth avec jeton de rafraîchissement ou compte de service Google, clé API), rangé au coffre avec le compte visé, et vérifier ce compte avant usage. Le navigateur ne sert qu'à cette mise en place.
- Messages externes : destinataire ou projet autorisé (`envois liste`) = envoyer sans demander, puis dire destinataire et contenu. Sinon demander « une fois ou toujours » ; « toujours » = `envois autoriser …`, jamais sans ce mot de USER.
- Publication sociale : publier sans second oui quand la demande l'implique ; dire fichier et légende publiés.
- Attribution : aucune signature d'IA dans les commits, demandes de fusion ou tickets.
- Services de USER (`cockpit.service`, `wol-web-pc.service`, dashboard) : les redémarrer sans demander quand un changement l'exige, puis prouver qu'ils répondent. Le gateway Hermes : relancer par `hermes-relance` (à chaud, tours préservés) ; `systemctl --user restart hermes-gateway` est refusé par le hook `garde-gateway.py` (contournement : `REDEMARRAGE_ASSUME=1`). `stop`/`kill` du gateway permis si utile (USER 21/12, relève à chaud en place) ; préférer `hermes-relance`. `claude-proxy` : `restart` permis sans attendre ; `relance-tout` relance proxy puis gateway. `stop`/`kill` du proxy permis si utile ; préférer `restart`.
- Accès bloqué ou résultat absent : essayer deux voies autorisées distinctes avant de conclure au blocage.
- Fermer les processus ouverts pour un essai. `# garder` réserve explicitement un processus à conserver.

## Économie de contexte

- Exploration large : `Explore` ; lecture ciblée : outil direct. Grouper les opérations indépendantes ; réutiliser les recherches déléguées.
- Logs, tokens, coûts : consulter `~/.claude/outils/OUTILS.md`, borner les sorties. Réglages Claude Code : `~/Bureau/Projets/contexte/methodes/claude-code.md`.
- Caveman (`.caveman-active`, pas `Clair`) : français lisible, conclusion d’abord, seulement l’utile. Final : 5 lignes et 400 caractères max, « Prochaine étape » en une ligne, détails sur demande. Entre outils, une ligne seulement au changement de phase.

<!-- SOCLE-AGENTS:DEBUT -->
## Contexte projet à la demande

Le contexte est dans `CONTEXTE_ROOT`, sinon `~/Bureau/Projets/contexte`.
Consulter `INDEX.md` uniquement si une information de contexte manque ; ne pas le charger automatiquement.
Pour cadrer un projet, utiliser `python3 <contexte>/bin/contexte-projet <id>`.
Lire son `CLAUDE.md` ou l'autorité indiquée par sa fiche. Le guide `methodes/agents-portables.md` détaille le socle si nécessaire.
Les règles métier partagées restent dans le contexte, sans copie ici. Ne pas présumer des hooks d'un autre moteur.
<!-- SOCLE-AGENTS:FIN -->

<!-- LIVRAISON-AGENTS:DEBUT -->
## Interface

Interface : tout écran neuf ou refait passe par la skill `interface-pro`, seule source des règles de design ; elle choisit le guide à suivre. Une charte propre au projet fait loi ; sinon le projet reçoit sa propre identité, tirée de 2 ou 3 vraies références vues avant de coder. Rendu validé par `controle-visuel` sur la cible ; capture relue par un relecteur indépendant seulement sur écart ou refonte visuelle, pas seulement par les tests.

## Écriture

La skill `humanizer` sert seulement à un texte destiné au public ou à un tiers (article, page de site, mail, post, légende), une fois, sur la version finale, sans changer les faits ni les chiffres. Ne pas la charger pour une réponse à USER, une carte de tâche, un rapport, un commit, du code, une note interne ou un court libellé d'interface, sauf demande de USER.

## Livraison complete, tous projets

Une modification demandee inclut tests, compilation, mise en service sur la cible
existante et verification apres installation, sans nouveau oui. Ne pas s'arreter
au code local, au plan ni au rapport d'un sous-agent. Verifier la version reellement
servie ou installee, puis le geste demande sur la cible ; traiter cache et rechargement.
Une etape rouge bloque la livraison : corriger et poursuivre, ou annoncer le blocage
precis sans attendre une relance de USER. Un point d'etape n'est pas une fin de travail.
Dire distinctement fait, verifie et non verifie ; jamais « livre » pour du local seul.
Respecter les portes du projet, mais un ordre explicite de USER de passer outre une porte de qualité (test, seuil, check) s'exécute par le moyen prévu du projet, avec l'ecart signale. Seule exception : toute depense exige l'accord de USER ; ne pas
interrompre un appel, une conversation ou le gateway qui porte la reponse.
Cette regle est une consigne globale, pas la preuve d'un verrou technique universel.
<!-- LIVRAISON-AGENTS:FIN -->
