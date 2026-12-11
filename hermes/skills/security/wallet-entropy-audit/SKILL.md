---
name: wallet-entropy-audit
description: Audite l'entropie d'un hardware wallet Bitcoin (source du RNG, chemin de repli, flags de build) à la recherche de la classe de bug Coldcard. À utiliser quand USER veut savoir si un wallet est exposé à un RNG logiciel déterministe ou analyser un repo wallet.
disable-model-invocation: true
---

# Audit d'entropie de wallet

## Classe de bug Coldcard

Un repli RNG logiciel déterministe (Yasmarang MicroPython) remplace en silence le TRNG hardware, à cause d'une erreur de build (`#ifndef` au lieu de `#if`) :
- `MICROPY_HW_ENABLE_RNG` est défini à 0, pas absent ; `#ifndef` teste l'existence, pas la valeur, donc libngu croit le TRNG présent.
- Seed Yasmarang déterministe (UID + RTC) : 40 bits d'entropie effective au lieu de 128 sur Mk2/Mk3, 72 bits sur Mk4/Mk5/Q (4 octets du secure element en plus).
- Seed finale : SHA256d du XOR de `rng_get()` et `my_yasmarang()` (init : pad=UID^SysTick, n=RTC->TR, d=RTC->SSR).

## Méthode, pour chaque wallet

1. Code partagé avec Coldcard : fork, mêmes librairies, même archi STM32+MicroPython ?
2. Source d'entropie documentée : TRNG hardware, accumulateur, multi-source ?
3. Chemin de repli si le TRNG échoue : fail-closed ou fallback ?
4. Flags de build : `MICROPY_HW_ENABLE_RNG` ou équivalent.
5. Seed finale : XOR appareil+hôte, hash d'accumulateur, TRNG brut.

Références : `references/rng-rust.md` (code Rust complet), `references/wallet-tiers.md` (classification et justifications des wallets déjà audités), `references/cryptojs-mwc.md` (Ill Bloom, PRNG MWC de CryptoJS), `references/milksad-findings.md`.

## Pièges

- **DK27ss/ColdCard-38M-PoC** : repo malveillant, son `go_poc` vole des credentials ; `victims_wave1.json` est un leurre (65 536 UIDs × 200 indices, 0 hit). Bannir tout ce qui vient de DK27ss (coût perdu : environ 180 $ Modal, 6 h CPU).
- Ne pas se fier à un dataset sans vérification indépendante.
- Un wallet peut documenter un TRNG sans que le binaire compilé l'appelle.
- **Ill Bloom (CryptoJS)** : même classe de bug, mais tout a déjà été drainé (2 vagues, 5,7 M$) et Coinspect a énuméré l'espace complet : scanner aujourd'hui, c'est chercher des miettes.
