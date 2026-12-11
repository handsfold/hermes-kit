---
name: bitcoin-address-datasets
description: "Scan local de dumps d'adresses Bitcoin (LoyceV) sans réseau, et scans parallèles massifs (hashmap, bloom, GPU PBKDF2). À utiliser quand USER cherche des adresses ou wallets Bitcoin dans un dataset, ou quand un scan séquentiel est trop lent."
disable-model-invocation: true
---

Sommaire :
- Sources de données
- Structure du dump
- Compter d'abord, dimensionner ensuite
- Bloom filter vs hashmap
- Fork COW pour partager la hashmap
- Calibration avant scan complet
- GPU obligatoire pour les scans PBKDF2-bound
- Pitfalls Rust pour les scans
- Profilage du goulet
- Extrapolation
- Extraction de données on-chain (Blockstream)
- References

**Fichiers liés** : `references/benchmarks-aout-2026.md` (perfs hote-1), `references/hash160-binary-search.md` (technique de scan optimale), `references/coldcard-skip-model.md` (modèle de skip Coldcard Mk2/Mk3), `references/rust-bitcoin-scan-lessons.md` (Rust + crate bitcoin : pièges, BIP39, hash160 binary search, Trust Wallet), `templates/build_hashmap.py` (script de construction réutilisable), `scripts/convert_bech32_to_hash160.py` (conversion bech32 → hash160 trié).

## Sources de données

| Source | Vitesse | Format | Gratuit | Fraîcheur |
|---|---|---|---|---|
| **Pymmdrza GitHub Releases** | ~50 Mbit/s | `.txt.gz` (une adresse/ligne) | Oui | Mensuel |
| Blockchair `gz.blockchair.com` | 10 kB/s | `.tsv.gz` (balance incluse) | Oui | Quotidien |
| Blockchair API |, | JSON/SQL | **Payant (402)** | Live |
| **LoyceV** (`addresses.loyce.club`) | **MORT** | `.tsv.gz` |, |, |
| BigQuery `crypto_bitcoin` | ~5 $/TB | SQL | 1er TB gratuit | Live |

**LoyceV est hors ligne depuis août 2026.** Tous les snapshots (`LATEST`, `20260802`, `20260701`, etc.) renvoient 404.
Priorité : Pymmdrza GitHub Releases en premier (gratuit, ~50 Mbit/s, pas de clé API). Blockchair direct = trop lent pour les scans (10 kB/s pour 1.7 GB = heures).

### Datasets Pymmdrza

```bash
wget "https://github.com/Pymmdrza/Rich-Address-Wallet/releases/download/Bitcoin/Latest_Rich_Bitcoin_BECH32.txt.gz"
wget "https://github.com/Pymmdrza/Rich-Address-Wallet/releases/download/Bitcoin/Latest_Rich_Bitcoin_P2PKH.txt.gz"
wget "https://github.com/Pymmdrza/Rich-Address-Wallet/releases/download/Bitcoin/Latest_Rich_Bitcoin_P2SH.txt.gz"
```

| Fichier | Taille | Format | Août 2026 |
|---|---|---|---|
| `Latest_Rich_Bitcoin_BECH32.txt.gz` | ~538 MB | une bc1/ligne | ~19.9M adresses |
| `Latest_Rich_Bitcoin_P2PKH.txt.gz` | ~700 MB | une 1xxx/ligne | ~23M |
| `Latest_Rich_Bitcoin_P2SH.txt.gz` | ~100 MB | une 3xxx/ligne | ~6M |

## Structure du dump

- ~59M lignes, ~29M bc1, ~23M P2PKH (1xxx), ~5.8M P2SH (3xxx)
- Header : `address\tbalance`
- Trié par balance décroissante (satoshis)

### Téléchargement

```bash
curl -o addresses.tsv.gz -L "http://addresses.loyce.club/blockchair_bitcoin_addresses_and_balance_LATEST.tsv.gz"
```

~1.7 GB compressé, ~3-4 minutes à 250 Mbit/s. Toujours vérifier avec `gunzip -t`.

## Compter d'abord, dimensionner ensuite

**Piège** : estimer la capacité sans compter → bloom filter plein → erreur après 30 minutes.

Toujours compter la population cible avant de dimensionner :
```bash
zcat addresses.tsv.gz | grep -c "^bc1"    # retourne le vrai compte
```

Dimensions typiques (août 2026) :
- bc1 : 29.3M → bloom 30M items, fpr=0.001% → ~86 MB
- Hashmap pickle : 1.4 GB pour 29.3M adresses

## Bloom filter vs hashmap

| Approche | RAM | Faux positifs | Lookup |
|---|---|---|---|
| **Hashmap `set()` pickle** | 1.4 GB | 0 | O(1) |
| Bloom filter (pybloom_live) | 86 MB | 0.001% | O(1) |

**Règle** : si RAM dispo > 2× taille hashmap → hashmap. Sinon bloom + vérification secondaire. Avec le fork COW (section suivante), une hashmap proche de la limite RAM reste viable car partagée en lecture entre workers, pas dupliquée.

Construction hashmap :
```python
import gzip, pickle
funded = set()
with gzip.open("addresses.tsv.gz", "rt") as f:
    f.readline()  # skip header
    for line in f:
        addr = line.split("\t")[0]
        if addr.startswith("bc1"):
            funded.add(addr)
with open("hashmap_bc1.pkl", "wb") as f:
    pickle.dump(funded, f, protocol=pickle.HIGHEST_PROTOCOL)
```

## Fork COW pour partager la hashmap

Problème : `Pool` avec `initializer` + pickle → chaque worker a sa copie → N × 1.4 GB.

Solution, charger dans le parent, `fork`, partager via COW (Linux seulement).

```python
import multiprocessing as mp
mp.set_start_method("fork", force=True)

# Charger dans le parent
with open("hashmap_bc1.pkl", "rb") as f:
    hashmap = pickle.load(f)

def worker_init(h):
    global _hashmap
    _hashmap = h

with mp.Pool(workers, initializer=worker_init, initargs=(hashmap,)) as pool:
    for result in pool.imap_unordered(process_chunk, chunks):
        ...
```

**Piège** : ne pas utiliser `apply_async` avec une `Queue` passée en argument → `RuntimeError: Queue objects should only be shared between processes through inheritance`. Utiliser `imap_unordered` avec un générateur de chunks.

**Piège** : ne jamais passer la hashmap elle-même en argument (`imap_unordered(func, [data] * N)`) → N copies picklées. Passer le chemin du fichier pickle via `initargs` et charger dans `init_worker`.

## Calibration avant scan complet

Avant de lancer un scan 2^32, valider les paramètres avec un ensemble de cibles connues (ex : adresses victimes avérées) :

1. Collecter des cibles avérées sur la blockchain.
2. Scanner un petit espace avec toutes les hypothèses de paramètres.
3. S'arrêter dès qu'un match est trouvé = paramètres confirmés.
4. Lancer le scan complet avec les paramètres calibrés.

```python
skips = [(0, 0), (1, 1), (2, 2), (3103, 3161), (3103, 3135)]
for pad in range(0, 10_000_000):
    for cs, ms in skips:
        if derive(pad, cs, ms) in known_victims:
            return pad, cs, ms  # calibré
```

## GPU obligatoire pour les scans PBKDF2-bound

Si le goulet est PBKDF2-HMAC-SHA512 (2048 rounds), le CPU est inutile et le langage ne change rien : Python `hashlib.pbkdf2_hmac` ≈ Rust `ring::pbkdf2` ≈ 300-600 dérivations/s par cœur (les 2048 rounds HMAC dominent, pas l'overhead du langage).

| Implémentation | Dérivations/s (1 cœur) | pour 2^32 pads |
|---|---|---|
| Python (hashlib) | ~600 | ~83 jours |
| Rust (ring) | ~300 | ~166 jours |
| CUDA (PoC, non optimisé) | ~140 000 | ~8.5 heures |
| CUDA (optimisé, théorique) | ~500 000+ | ~2.4 heures |

Si PBKDF2 est dans la boucle interne, passer directement au GPU plutôt que d'optimiser le CPU ou de changer de langage.

## Pitfalls Rust pour les scans

- `ring::pbkdf2::derive` n'est pas plus rapide que Python `hashlib` : le PBKDF2 est le bottleneck, pas le langage.
- `rayon::ThreadPoolBuilder::build_global()` ne peut être appelé qu'une fois ; si rayon est déjà initialisé ailleurs, utiliser `.ok()` ou laisser rayon choisir le nombre de threads.
- Compilation avec beaucoup de dépendances : `CARGO_BUILD_JOBS=2` évite les OOM sur les machines avec beaucoup de CPU mais RAM limitée (~1-2 GB par job de compilation).
- Binaire renommé : `cargo init --name calibrate` crée `target/release/calibrate`, pas `target/release/scanner`. Vérifier le nom réel du binaire avant de l'appeler.
- `CompressedPublicKey` (crate `bitcoin` 0.32) n'implémente ni `From<PublicKey>` ni `TryFrom<PublicKey>` : utiliser `CompressedPublicKey::from_slice(&pk.serialize())`.
- `Address::p2wpkh(&CompressedPublicKey, network)` prend un `Network` directement (`KnownHrp` en dérive). `Address::p2pkh` veut `bitcoin::PublicKey`, pas `secp256k1::PublicKey`.
- `(0u32..).take(batch).into_par_iter()` est refusé par rayon (il exige un range borné) ; utiliser `(0..(batch as u32)).into_par_iter()` ou `(0u32..=u32::MAX).into_par_iter()` pour couvrir 2^32.
- `par_bridge` mange ~60% du débit par rapport au chunking + `into_par_iter` sur indices de chunks (mesuré : 247K vs 643K addr/s). Ne jamais matérialiser 2^32 seeds dans un `Vec` (= 16 GB) : chunker ou itérer par plage.
- Pour dériver des adresses brutes sans BIP39/BIP32 (traiter la sortie MT19937 comme clé privée directe) : x54 de débit (12K/s → 650K/s), utile pour contourner le coût PBKDF2 quand la cible le permet.
- Un même hash160 couvre P2PKH/P2SH-P2WPKH/P2WPKH pour une même clé compressée (et les forks BCH/LTC/DOGE pour le même chemin de dérivation) : un scan bech32 à 0 match couvre déjà ces formats, pas besoin de rescanner.

## Profilage du goulet

Pour un scanner de dérivation d'adresses Bitcoin, le goulet est quasi-systématiquement :

```
entropy_to_mnemonic:  ~0.002 ms  (négligeable)
mnemonic_to_seed:     ~0.630 ms  (PBKDF2 2048 rounds, 80% du temps)
first_address_bip84:  ~0.172 ms  (secp256k1 + hash160)
```

Toute optimisation doit cibler `mnemonic_to_seed` en premier (PBKDF2 → GPU, ou pré-calcul).

## Extrapolation

Règle de calcul pour estimer la durée d'un scan complet :

```
durée_jours = (2^32) / (pads_par_seconde × 86400)
```

Exemple : 2 808 pads/s → 2^32 / (2808 × 86400) = 17.7 jours (24 CPU cores).

## Extraction de données on-chain (Blockstream)

```python
import json, urllib.request

def get_txs(address: str, last_txid: str = None) -> list:
    url = f"https://blockstream.info/api/address/{address}/txs"
    if last_txid:
        url += f"/chain/{last_txid}"
    req = urllib.request.Request(url, headers={"User-Agent": "curl/7.0"})
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.load(resp)
```

Pour extraire les adresses entrantes d'une adresse de consolidation, itérer sur les pages de 25 txs, collecter `vin[].prevout.scriptpubkey_address`.

## References

- `references/coldcard-skip-model.md` : modèle de skip Coldcard Mk2/Mk3 (firmware RE)
- `references/rust-bitcoin-scan-lessons.md` : Rust + crate bitcoin, contournement BIP39, hash160 binary search, Trust Wallet