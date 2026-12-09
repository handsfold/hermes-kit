# Claude Code : règles globales de USER

## Exécuter et vérifier

- Réutiliser le contexte à jour et les preuves valides. Petite retouche : contrôle ciblé sur le risque direct, sans audit ni seconde vérification automatique. Changement important : second agent indépendant avant « vérifié » ; pour un rendu, `controle-visuel comparer` sans écart (réf. prise avant) tient lieu de second agent. Préserver travail tiers, tests, portes et protections. Aucun projet non autorisé.
- Respecter le dépôt : un commit par sujet vérifié, limité à son propre travail, sans nouvel accord sauf consigne contraire. Push sur demande uniquement.

## Protections et accès

- Attendre le oui de USER avant toute dépense, tout contact non prévu ou tout changement de sécurité d’un compte.
- Livraison : vérifier l'adresse de production et fournir la preuve visuelle pertinente : par défaut `controle-visuel comparer <url> --profil <nom>` (arbre texte + diff pixel, 0 token) ; capture relue par IA seulement sur écart ou changement visuel important. Respecter les portes du dépôt (`check.sh`, `deployer.sh --verifier`).
- Accès : CLI installé, puis coffre/Infisical et API documentée. Navigation connectée en dernier, via le sous-agent `portail`. Ne jamais afficher les secrets.
- Connexions durables : pour tout service réutilisé, créer une fois un accès officiel persistant (utilisateur système Meta, OAuth avec jeton de rafraîchissement ou compte de service Google, clé API), rangé au coffre avec le compte visé, et vérifier ce compte avant usage. Le navigateur ne sert qu'à cette mise en place.
- Messages externes : montrer brouillon, destinataire et adresse ; attendre le oui. `ENVOI_AUTORISE_PAR_VJ=1` exige son ordre écrit. Exception existante : négociations fournisseurs 1688/Alibaba/WeChat, sans engagement d'argent.
- Publication sociale : montrer le fichier final et la légende. Attendre le oui visant la publication ; l'accord au montage ne suffit pas.
- Attribution : aucune signature d'IA dans les commits, demandes de fusion ou tickets.
- Services de USER (`cockpit.service`, `wol-web-pc.service`, dashboard) : les redémarrer sans demander quand un changement l'exige, puis prouver qu'ils répondent. Le gateway Hermes : `systemctl --user restart hermes-gateway` est permis ; `hermes-relance` reste la voie douce. Jamais `stop` ni `kill` du gateway. `claude-proxy` : `restart` permis sans attendre ; `relance-tout` relance proxy puis gateway. Jamais `stop` ni `kill` du proxy.
- Accès bloqué ou résultat absent : essayer deux voies autorisées distinctes avant de conclure au blocage.
- Fermer les processus ouverts pour un essai. `# garder` réserve explicitement un processus à conserver.

## Économie de contexte

- Écriture projet > 10 min : `~/Bureau/Projets/contexte/bin/chantier lancer "<objectif>" --zone <dossier>`, pas `Agent` en fond. Respecter le worktree, la porte et le verrou d’écriture du dépôt principal ; voir `~/Bureau/Projets/contexte/methodes/chantier.md`.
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

Toute interface suit un design system unique : jetons φ et Fibonacci (modèle `business/sites/projet-b/frontend/src/index.css`), thème sombre par défaut, un élément dominant par écran. Guide, pas carcan. Point d'entrée : skill `interface-pro`. Rendu validé par `controle-visuel` sur la cible ; capture relue par un relecteur indépendant seulement sur écart ou refonte visuelle, pas seulement par les tests.

## Livraison complete, tous projets

Une modification demandee inclut tests, compilation, mise en service sur la cible
existante et verification apres installation, sans nouveau oui. Ne pas s'arreter
au code local, au plan ni au rapport d'un sous-agent. Verifier la version reellement
servie ou installee, puis le geste demande sur la cible ; traiter cache et rechargement.
Une etape rouge bloque la livraison : corriger et poursuivre, ou annoncer le blocage
precis sans attendre une relance de USER. Un point d'etape n'est pas une fin de travail.
Dire distinctement fait, verifie et non verifie ; jamais « livre » pour du local seul.
Respecter les portes du projet et les exceptions : pas de push, suppression,
depense, message externe ou changement de securite sans accord specifique ; ne pas
interrompre un appel, une conversation ou le gateway qui porte la reponse.
Cette regle est une consigne globale, pas la preuve d'un verrou technique universel.
<!-- LIVRAISON-AGENTS:FIN -->
