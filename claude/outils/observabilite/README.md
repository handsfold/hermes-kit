# Observabilité locale

## Installation vérifiée

- Bilan : `bilan-tokens` (coûts équivalents et facture d'abonnement séparés).
- Collecteur natif : http://127.0.0.1:4318/health ; journaux, métriques, spans.
- Suivi des compteurs Hermès : timer local toutes les 10 minutes, zéro modèle.
- Sauvegarde avant installation : `$HOME/.hermes/backups/observabilite-install-20261113-134635`.
- Tests : 29 tests réussis. Sortie conservée dans `$HOME/.hermes/cache/scratch/conso-unifiee-20261113/tests-final.txt`.
- Dernier bilan lisible : `$HOME/.hermes/cache/scratch/conso-unifiee-20261113/bilan-final.txt`.

## Limites à garder visibles

- Pas de somme entre Claude, proxy, Hermès et OpenTelemetry : ces vues se recouvrent.
- Montants API équivalents, pas argent réellement prélevé sur un abonnement.
- Quota HTTP 429 : conserver la mesure ancienne datée, aucune fausse actualisation ni alerte fondée sur ce cache.
- Anciennes attributions absentes restent inconnues. Hermès : deltas à partir du premier relevé valide, pas de journée historique inventée.
- Les tables dérivées Hermès v1 contiennent des essais invalidés. Seules les tables `*_v2` sont lues. Aucune donnée source effacée.
- Identité Hermès complète : session, modèle, fournisseur, URL de facturation, mode, tâche. Identité hachée dans les tables dérivées.
- Les sources natives existantes conservent leur politique de contenu. Cette nouvelle collecte ne copie pas de prompts, réponses ou entrées/sorties d'outils.
- Les nouveaux processus Claude prennent les settings de télémétrie ; aucune coupure forcée des processus existants.

## Services

`bilan-tokens-otel.service` : collecteur local privé.
`bilan-tokens-ledger.timer` : registre et deltas, muet.
`bilan-tokens-quota.timer` : contrôle de quota préexistant ; bloque l'alerte si mesure ancienne.

Ne pas redémarrer le gateway pour ce suivi. Ne pas réactiver des dumps de requêtes brutes.

## Règle obligatoire pour tout nouveau job ou appel fournisseur

Avant activation, déclarer la source, le propriétaire du job et le moyen de relier job, exécution et tentative. Chaque tentative, y compris échec et repli, garde son identifiant stable, son horodatage, son statut, le modèle et le fournisseur effectifs, et un alias de compte non secret. Reprendre en priorité les compteurs natifs (entrée, sortie, cache lu, cache écrit, raisonnement). Une valeur absente reste inconnue, jamais inventée. Séparer le coût estimé, le montant remonté par le fournisseur et la facture vérifiée. Ne consigner ni texte, ni arguments d’outil, ni erreur brute, ni secret. La mesure doit être non bloquante ; tester le rapprochement, une lacune et un doublon avec des données locales avant activation. Un job sans modèle doit le déclarer et vérifier ses scripts indirects : `no_agent` ne prouve que l’absence d’agent dans le planificateur.

Pour toute création locale, faire passer le manifeste à `python3 measurement_admission.py <manifeste.json>` avant activation. Le manifeste contient `mode` (`model` ou `no_model`), `owner`, `source`, `evidence` (référence sans contenu ni secret) et `fields` (liste fermée définie dans le validateur, vide pour `no_model`). La vérification est obligatoire dans cette procédure, mais le validateur ne s’interpose pas dans les entrées natives CLI, API ou planificateur. Pour une automatisation CLI ou API sous notre contrôle, chaîner la validation et l’action de création : n’appeler la CLI ou l’API qu’après un code de sortie 0 du validateur. Ce contrôle précède la création ; il ne s’exécute pas pendant le job. Un succès valide la déclaration, pas la réalité de la mesure : vérifier ensuite une exécution naturelle.

`bilan-tokens-coverage.timer` relit chaque heure le registre et les métadonnées locales des profils sans les modifier, repère les nouveaux écarts et les changements d’inventaire dans le journal local, puis publie `~/.local/state/bilan-tokens/coverage-latest.json` en mode privé. Voir `AUDIT-TOKENS.md` pour la mesure initiale et ce qui reste hors champ.

`bilan-tokens-scheduler-watch.path` surveille les écritures de `~/.hermes/cron/jobs.json` (profil default). Il signale les ajouts et changements de définition à vérifier, sans bloquer ni exécuter un job. Les écritures d’état seules, dont `repeat.completed`, sont ignorées. Modifier la limite `repeat.times` déclenche le contrôle. Les changements fugitifs regroupés entre deux lectures, les scripts indirects et les autres profils ne bénéficient pas de cette notification immédiate ; le relevé horaire reste le filet de rattrapage pour les états encore présents. Ce contrôle ne remplace pas le manifeste ni une admission native.

Le crontab USER a son propre export local à `:55`, avant le relevé horaire. L’export utilise seulement `crontab -l` dans le contexte utilisateur capable de le lire. Il ne transmet que des graphes statiques bornés : empreintes, indicateurs booléens et classification fermée ; le collecteur principal reste protégé et rejette un export ancien ou mal formé.
