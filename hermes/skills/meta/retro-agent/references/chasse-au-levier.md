# Chasse au levier : méthode et historique

**Pourquoi cette règle existe.** À la première rétro (août 2026), l'agent a
produit trois patchs de skills honnêtes, règle de pivot, mémoire compactée,
routage signalé. Utile, marginal. Le vrai problème était que l'agent cherchait
avec un seul moteur, indexé et censuré. Brancher SearXNG, Tor, l'archivage et
les réseaux sociaux a démultiplié ce qu'il peut trouver, sans toucher une
seule règle de comportement. **Une capacité nouvelle vaut plus que dix
optimisations de l'existant.** USER a dû le dire lui-même, c'est cet oubli-là
que la présente section corrige.

### Comment le chercher

1. **Regrouper les frictions par ce qui manquait**, pas par ce qui a raté.
   Trois échecs différents qui butent tous sur « je n'ai pas accès à X »
   forment un seul levier, pas trois correctifs.
2. **Reformuler chaque friction en manque de capacité.** « L'agent s'acharne
   à chercher » → « l'agent n'a qu'un canal de recherche ». « L'agent devine
   l'état d'un service » → « l'agent n'a pas de sonde ». « USER doit rappeler
   le contexte » → « l'agent n'a pas de mémoire de projet ».
3. **Chercher l'outil qui existe déjà dehors.** Utiliser la skill `recherche` (guide
   agent-reach-hermes), ce manque est presque toujours résolu par un CLI, un MCP,
   une API ou une skill publique. Ne pas concevoir avant d'avoir cherché.
4. **Estimer la démultiplication.** Un levier valide n'améliore pas une tâche :
   il ouvre une classe de tâches. Si le gain se chiffre en « un peu mieux »,
   ce n'est pas un levier, c'est une optimisation, elle repasse en §4.
5. **Le construire et le tester en vrai**, dans la rétro même. Une capacité
   annoncée mais non branchée ne compte pas.

### Les axes où chercher, par ordre de rendement observé

- **Perception** : ce que l'agent peut voir : moteurs, index, archives,
  sources fermées, capteurs, journaux, écrans.
- **Action** : ce qu'il peut faire : navigateur piloté, machines distantes,
  appareils, API en écriture.
- **Mémoire** : ce qu'il retient : fiches contexte, index de sessions, corpus.
- **Calcul** : ce qu'il peut lancer : GPU, exécution parallèle, sous-agents.
- **Vérification** : ce qu'il peut prouver : tests, sondes, captures d'écran.
