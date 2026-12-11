---
name: video-transcription
description: 'Lien vidéo, transcris, résume-moi ça, lire sans voir. Lit une vidéo en ligne à partir de son lien, sans la regarder : titre, auteur, durée et transcription'
when_to_use: "Se déclenche dès qu'un lien vidéo est collé, ou que USER dit « transcris cette vidéo », « c'est quoi cette vidéo », « résume-moi ça », « qu'est-ce qu'il dit ». Pas pour analyser les images ni le montage (voir analyse-video)."
disable-model-invocation: true
---

# Transcrire une vidéo depuis son lien

Un lien vidéo collé seul est une demande implicite : lancer le script.

```bash
~/.hermes/skills/media/video-transcription/transcrire.sh "<url>" [--lang fr] [--json] [--garder]
```

`--lang` force la langue (saute la détection), `--json` sort du `verbose_json` horodaté, `--garder` conserve l'audio dans `/tmp/transcriptions/<id>/`. Codes de sortie : voir `transcrire.sh`.

Le script lit les métadonnées via `yt-dlp --print` (jamais `--print-json` : 37 Ko de bruit), essaie les sous-titres sur YouTube, sinon télécharge l'audio (mono 16 kHz 32 kbit/s) et le passe à Groq `whisper-large-v3-turbo` (tranches de 20 min au-delà de 24 Mo). Cache par empreinte d'URL.

## Pièges

- **TikTok ne passe pas par yt-dlp** (bloqué : "Unexpected response from webpage request"). Le script bascule sur l'API publique `tikwm.com` (mp4 sans filigrane + métadonnées). Compte privé, vidéo supprimée ou refus tikwm : code 4.
- **Instagram marche sans cookies** et sert un `.m4a` : le script détecte l'extension réelle.
- **Langue** : détectée sur 30 s d'extrait puis imposée à toute la transcription (sans ce verrou Whisper change de langue en route).
- **Clé** : `GROQ_API_KEY` (env, puis `~/.bashrc`). Sans clé, secours `whisper` local modèle `small` : lent, hors ligne. Limite Groq 25 Mo, environ 100 min à 32 kbit/s.
- **Loom : le script tronque l'audio** (66 s sur 24 min). Comparer `duration` du JSON à DUREE. Sinon : `yt-dlp -o 'video.%(ext)s' <url>`, `ffmpeg -vn -ac 1 -ar 16000 -b:a 32k`, puis envoi Groq direct en `verbose_json`.

## Après la transcription

Répondre à la question de USER, pas au script. Sans question : auteur, durée, contenu en 3 puces maximum. Ne jamais recracher la transcription brute dans le chat, sauf demande explicite.
