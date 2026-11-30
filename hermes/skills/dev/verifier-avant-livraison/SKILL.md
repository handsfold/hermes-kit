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

## Checklist obligatoire avant "c'est fait"

1. **Capture reelle** : screenshot/video de l'appareil/navigateur de USER montrant le resultat (pas une maquette locale).
2. **Action jouee** : USER a execute le geste (clic, commande, dictee) et ca a marche.
3. **Confirmation explicite** : USER a dit "ca marche" / "valide" / "ok".
4. **Si impossible** : ecrire "VERIFICATION EN ATTENTE : [raison]" dans la reponse.

## Pièges de livraison (retro 2026-11-30)

- **[prive] cles "corrigees" non verifiees** (session Whonix) : agent a dit "cles [prive] sur bonne cle" mais c'etait cote agent seulement ; USER a du verifier sur son device et a trouve la cle sur le mauvais device (4 cles, 1 valide).
- **Micro "corrige" refuse sur telephone** (session trading-coach) : agent a dit "micro active" mais USER a vu "Micro refuse pour ce site" sur son Chrome mobile. Pas de test sur l'appareil utilisateur.
- **Regle actionnable** : Si tu ne peux pas tester sur l'appareil de USER, NE DIS PAS "c'est fait". Dis "Corrige cote agent, a verifier sur ton [telephone/navigateur/compte] quand tu y es".