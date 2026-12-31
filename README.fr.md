<p align="center">
  <img src="docs/handsfold-avatar.png" width="96" alt="HandsFold">
</p>

<h1 align="center">Hermes Kit - Un QG pour Hermes Agent</h1>

<p align="center">
  <b>Ton propre agent IA sur Telegram, installé en une commande.</b><br>
  Inspiré de T3 Code, conçu pour Hermes Agent.
</p>

<p align="center">
  <a href="LICENSE"><img src="https://img.shields.io/badge/licence-MIT-blue" alt="Licence MIT"></a>
  <img src="https://img.shields.io/badge/tourne%20sur-Linux%20%C2%B7%20macOS%20%C2%B7%20WSL2-lightgrey" alt="Linux, macOS, WSL2">
  <img src="https://img.shields.io/badge/Hermes-v2026.9.14-orange" alt="Hermes v2026.9.14">
</p>

<p align="center">
  <a href="#en-images">En images</a> ·
  <a href="#démarrage-rapide">Démarrage</a> ·
  <a href="#ce-que-tu-obtiens">Ce que tu obtiens</a> ·
  <a href="#comment-ça-marche">Fonctionnement</a> ·
  <a href="#commandes-du-quotidien">Commandes</a> ·
  <a href="#vie-privée">Vie privée</a> ·
  <a href="README.md">English</a>
</p>

---

Hermes Kit reprend l'idée de [T3 Code](https://t3.codes/). L'agent tourne sur ta
machine et utilise ton abonnement. Le kit applique ce principe à Hermes Agent avec
Claude Code, un QG Telegram organisé par sujets, des tâches planifiées et un essai
automatique des nouvelles versions d'Hermes.

**Aucune clé d'API à acheter.** Le kit utilise l'abonnement Claude Code que tu paies déjà.

## En images

**Menu de commandes Telegram.** Retrouve les commandes par catégorie et règle l'effort de réflexion par sujet. L'aperçu reprend les boutons générés par le plugin `/menu` du kit.

![Catégories de commandes Telegram et réglage du niveau de réflexion](docs/screenshots/telegram-menu-fr.png)

**Creeper sur Android.** Ouvre la bulle par-dessus une autre appli ou lance la lecture d'un rapport depuis une notification. Ces captures viennent d'un projet fictif sur un émulateur Android.

<img src="docs/screenshots/creeper-menu.png" alt="Menu flottant de Creeper sur Android" width="275"> <img src="docs/screenshots/creeper-report.png" alt="Notification Creeper avec un bouton pour lire le rapport" width="430">

## Démarrage rapide

L'installateur configure Hermes Agent, l'intégration Claude Code et le QG Telegram ensemble. Prévois de te connecter à Claude Code et de créer ton bot Telegram.

```bash
curl -fsSL https://raw.githubusercontent.com/handsfold/hermes-kit/master/install/install.sh | bash
```

Puis, dans Telegram :

1. Envoie `/newbot` à [@BotFather](https://t.me/BotFather) et colle le jeton quand l'installateur le demande.
2. Dans @BotFather : ton bot, puis Bot Settings, puis **Topics in private chats** : activé.
3. Ouvre ton bot et appuie sur **Start**.

Un message de test arrive dans ton nouveau sujet QG. C'est tout.

Durée, mesurée en CI : **2 min 30** sur Ubuntu, **4 min 20** sur macOS, **11 min** sur WSL2.
Relancer la commande est sans risque : chaque étape déjà faite est sautée.

## Ce que tu obtiens

- **Un QG privé dans Telegram.** 3 sujets (QG, Coach, Idées), créés par Hermes lui-même. Ni groupe, ni réglage à la main.
- **Creeper pour Android (facultatif).** Le code de la bulle flottante est fourni. [Voir les prérequis](install/README.md#creeper-optional).
- **Le Hermes officiel**, épinglé au tag testé `v2026.9.14`. Son code n'est pas modifié.
- **Un proxy local** qui fait tourner Hermes sur ton abonnement Claude Code ([claude-proxy](https://github.com/Topxl/claude-proxy)).
- **28 skills** prêtes, et un **aiguilleur** qui choisit la bonne avant que le modèle lise ton message.
- **3 plugins** : `telegram-menus` (un `/menu` à boutons), `mode-objectif` (garder un but d'un tour à l'autre), `aiguilleur`.
- **22 hooks Claude Code** : des garde-fous contre les commandes risquées, les secrets qui fuient et les modifications dangereuses.
- **Des outils de mesure** : jetons, coût par modèle, skills qui se déclenchent et ce qu'elles apportent (`hk banc`).
- **Des mises à jour sûres** : essai hebdomadaire de la version suivante de Hermes, tes réglages jamais écrasés.

L'installateur demande d'abord ta langue (English, Français, ไทย ; Entrée garde celle du système). Pour sauter la question : `HK_LANG=en|fr|th`. Sans terminal, il prend `HK_LANG`, sinon l'anglais.

## Fournisseur facultatif : Sinfano

[Sinfano](https://sinfano.com) est une API de modèles payante, compatible OpenAI, sans filtre de refus ajouté (18+). L'installateur la propose une fois et affiche un lien : ouvre-le, connecte-toi ou crée un compte, recharge si besoin, clique « Connecter ce kit ». Le kit reçoit la clé tout seul (rien à copier ; Entrée ou un délai dépassé permet de passer) et le fournisseur `sinfano` apparaît dans `/model`. Plus tard, `hk sinfano` refait la même connexion. `SINFANO_API_KEY` dans l'environnement reste prioritaire (CI). La clé reste dans `~/.hermes/.env`, jamais dans `config.yaml`.

## Comment ça marche

```
 Toi (Telegram)
      │
      ▼
 Passerelle Hermes  ──  skills · aiguilleur · plugins · crons
      │
      ▼
 claude-proxy (local, port 8000)
      │
      ▼
 CLI Claude Code  ──  ton abonnement · hooks · garde-fous
```

Tout tourne sur ta machine. Tes messages vont de Telegram à Hermes, puis à Claude
par ta propre connexion. Le kit n'ajoute aucun serveur à lui au milieu.

## Prérequis

- Un abonnement Claude Code (connexion claude.ai).
- Un compte Telegram.
- Linux, macOS, ou Windows avec WSL2 (`wsl --install`, puis la commande dans Ubuntu).
- L'accès `sudo` pour installer des paquets (git, curl, python3, jq, node 18+).
- Environ 2 Go libres sur le disque (estimation).

## Commandes du quotidien

L'installateur ajoute `hk` :

| Commande | Effet |
|---|---|
| `hk status` | État du proxy et de la passerelle |
| `hk restart` | Relance les deux |
| `hk logs` | Suit les journaux |
| `hk doctor` | Vérifie toute l'installation |
| `hk reparer` | Répare une étape cassée |
| `hk update` | Met le kit à jour |
| `hk audit` | Ta config avant et après le kit, en chiffres |
| `hk annuler` | Défait la dernière migration de skills |
| `hk telemetrie on\|off\|voir` | Statistiques d'installation (voir Vie privée) |
| `hk coauteur on\|off\|voir` | La ligne de co-auteur des commits (voir Vie privée) |

## Options

À passer dans l'environnement, devant la commande. Liste complète : `install/env.exemple`.

| Variable | Effet |
|---|---|
| `HK_LANG=en\|fr\|th` | Langue de l'installateur et des messages `hk`. Demandée une fois avec un terminal, sinon `en`. |
| `HK_PATCHES=1` | Applique la série de patchs Hermes sur une branche locale. Coupé par défaut. |
| `HK_TELEGRAM_TOKEN`, `HK_TELEGRAM_USER` | Saute les questions Telegram (installation sans surveillance). |
| `HK_PIXEL_IP=<ip>` | Ajoute Creeper, une bulle Android pilotée par ADB. Jamais obligatoire. |
| `HK_SANS_SERVICES=1` | Saute les services systemd (conteneurs, CI). |

Détail pas à pas : [`install/README.md`](install/README.md).

## Vie privée

- **Tes données restent sur ta machine.** Le dépôt ne contient aucune donnée personnelle : le contenu entre par une liste blanche (`MANIFESTE.txt`), et chaque commit est contrôlé contre les secrets (gitleaks) et les identités privées.
- **Statistiques d'installation** : actives par défaut, même pour une installation depuis GitHub sans jeton de membre (alors anonymes : identifiant d'installation aléatoire, aucun compte, aucune IP stockée). L'installation affiche une ligne qui le dit. Une liste fermée d'événements, chacun envoyé une fois : installation finie, chaque étape (réussie ou ratée), Telegram branché, le bot a répondu une fois, le bot est encore actif au 7e jour. Jamais un message, un identifiant Telegram ni une IP. Les voir : `hk telemetrie voir`. Les couper : `hk telemetrie off` ou `HK_TELEMETRIE=0` avant l'installation.
- **Ligne de co-auteur.** Les commits faits par Claude Code finissent par `Co-Authored-By: HandsFold <hello@handsfold.com>`. La couper : `hk coauteur off`. Une `attribution` que tu as posée toi-même n'est jamais touchée.

## Organisation du dépôt

| Dossier | Contenu |
|---|---|
| `install/` | L'installateur en une commande et les outils `hk` |
| `hermes/` | Modèle de config Hermes, skills, plugins, scripts, patchs optionnels |
| `claude/` | Réglages Claude Code, hooks, agents, outils d'analyse |
| `proxy/` | Le proxy LLM local (sous-module git) |
| `pixelgarde/` | Creeper, la bulle Android optionnelle |
| `docs/` | Guides, par exemple [mettre Hermes à jour sans risque](docs/mise-a-jour-hermes.md) |

## FAQ

**J'utilise déjà Hermes. Comment ajouter cette interface ?** L'installateur crée le QG Telegram et sauvegarde ta configuration avant d'écrire les réglages du kit. L'APK de Creeper se compile à part.

**Est-ce que ça modifie Hermes ?** Non. Hermes s'installe depuis son tag officiel. La série de patchs existe, mais seulement avec `HK_PATCHES=1`.

**Je garde mes réglages Claude Code ?** Oui. Le kit fusionne dans `~/.claude/settings.json`, prend une photo avant (`hk audit`) et garde tes propres choix.

**Quelque chose a cassé.** Lance `hk doctor`, puis `hk reparer`. Chaque étape se rejoue.

## Remerciements

Construit sur [Hermes Agent](https://github.com/NousResearch/hermes-agent) de Nous Research,
[Claude Code](https://claude.com/claude-code) d'Anthropic, et [RTK](https://github.com/rtk-ai/rtk).

## Licence

[MIT](LICENSE) · fait par [HandsFold](https://handsfold.com)
