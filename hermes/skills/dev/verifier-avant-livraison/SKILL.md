---
name: verifier-avant-livraison
description: "Verifier livraison cote utilisateur avant declaration."
when_to_use: "Sur demande de verification, livraison, validation ; avant d'annoncer qu'une tache est terminee."
---

# Verification avant livraison

## Contrat

- **Jamais** annoncer "c'est fait", "corrige", "livre" sans une verification cote utilisateur (sur l'appareil/navigateur/compte de USER).
- Une verification agent-cote (tests, logs, sortie terminal) NE SUFFIT PAS. Il faut une preuve cote utilisateur : capture d'ecran, lecture reelle, action jouee par USER, ou confirmation explicite de USER.
- Si la verification cote utilisateur n'est pas possible maintenant (ex: USER pas devant l'appareil), le dire explicitement : "Corrige cote agent, verification cote utilisateur en attente - USER a l'appareil ?"

## Porte de livraison proportionnée

- Définir avant de coder le parcours observable : demande d'origine, traitement, activation, résultat visible dans la destination attendue. Un test de fonction isolée ne valide pas ce parcours.
- Pour un bug, reproduire l'échec avant correction, obtenir le succès après, puis retirer le correctif dans une copie isolée pour vérifier que le test détecte réellement le défaut lorsque c'est pertinent.
- Pendant les retouches, choisir le contrôle le plus court qui détecte le risque direct (ex. rendu sur les formats concernés pour un libellé, geste réel pour une interaction). Réutiliser la preuve tant que le changement, la configuration et les dépendances qui la concernent restent identiques. Faire passer les portes obligatoires au point prévu par le projet, dont la suite complète avant publication si exigée ; ne pas les relancer à chaque retouche ni les affaiblir. Un test régulièrement vert n'est pas un doublon.
- Utiliser les contrôles au commit pour les vérifications rapides ; placer la preuve du parcours complet au point de livraison et le contrôle de la version réellement servie après activation. Ne pas bloquer une publication nécessaire au contrôle réel par une exigence de preuve de production encore impossible.
- Pour une interface, ajouter une revue visuelle indépendante et les gestes réels sur les formats concernés ; charger controle-visuel-ui. Une capture seule ne prouve pas un geste.
- Pour un traitement asynchrone, couvrir fin normale, panne, redémarrage, livraison et absence de doublon. Un état en base ou un retour API réussi ne prouve pas que l'utilisateur a vu le résultat.
- Une preuve absente, un test ignoré ou un échec donne « non vérifié » ou « bloqué », jamais « terminé ». Conserver commande, version, environnement, résultat attendu et preuve observée.
- Ne pas transférer systématiquement la recette à USER : exécuter soi-même les contrôles accessibles. Si son appareil réel reste inaccessible, distinguer clairement le résultat testé dans l'environnement équivalent et cette limite, sans prétendre avoir testé son appareil.
- Avant de qualifier deux builds ou tests de doublons, tracer leur chaîne d'appel réelle : un build de test autonome et un build de déploiement ne sont pas redondants si le déploiement ne lance pas ce test. Comparer entrées et assertions avant suppression ; conserver les couvertures uniques et ne pas présenter une petite variation de durée comme un gain établi.
- Avant d'ajouter un hook, examiner les portes existantes. Préférer un contrôle unique de preuves au moment de la livraison ; éviter les hooks empilés, les validations humaines répétées et les tests externes à effets de bord non autorisés.

## Checklist obligatoire avant "c'est fait"

1. **Capture reelle** : screenshot/video de l'appareil/navigateur de USER montrant le resultat (pas une maquette locale).
2. **Action jouee** : USER a execute le geste (clic, commande, dictee) et ca a marche.
3. **Confirmation explicite** : USER a dit "ca marche" / "valide" / "ok".
4. **Si impossible** : ecrire "VERIFICATION EN ATTENTE : [raison]" dans la reponse.

## Pièges de livraison (retro 2026-11-30)

- **Tiers cles "corrigees" non verifiees** (session Whonix) : agent a dit "cles Tiers sur bonne cle" mais c'etait cote agent seulement ; USER a du verifier sur son device et a trouve la cle sur le mauvais device (4 cles, 1 valide).
- **Micro "corrige" refuse sur telephone** (session trading-coach) : agent a dit "micro active" mais USER a vu "Micro refuse pour ce site" sur son Chrome mobile. Pas de test sur l'appareil utilisateur.
- **Regle actionnable** : Si tu ne peux pas tester sur l'appareil de USER, NE DIS PAS "c'est fait". Dis "Corrige cote agent, a verifier sur ton [telephone/navigateur/compte] quand tu y es".