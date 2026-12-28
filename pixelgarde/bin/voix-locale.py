#!/usr/bin/env python3
"""Transcrit un tour de micro sur hote-1, sans rien envoyer dehors (Whisper local).

Usage : voix-locale.py <tour.wav> [auto.json]
Ecrit le texte force en francais. Avec auto.json, y range aussi la langue
reconnue (forme attendue par voix-langue.py, mains libres).
A lancer avec le Python du relais live, qui a faster-whisper.
"""
import json
import sys
import wave

import numpy as np
from faster_whisper import WhisperModel

with wave.open(sys.argv[1]) as w:
    if (w.getframerate(), w.getnchannels(), w.getsampwidth()) != (16000, 1, 2):
        sys.exit("wav attendu : 16 kHz mono 16 bits")
    son = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype(np.float32) / 32768

modele = WhisperModel("base", device="cpu", compute_type="int8", cpu_threads=4)
seg, _ = modele.transcribe(son, language="fr", beam_size=1, condition_on_previous_text=False,
                           initial_prompt="Creeper, EntrepriseA, Amazon.")
texte = " ".join(s.text.strip() for s in seg).strip()
if len(sys.argv) > 2:
    seg, info = modele.transcribe(son, beam_size=1, condition_on_previous_text=False)
    with open(sys.argv[2], "w", encoding="utf-8") as f:
        json.dump({"language": info.language, "text": " ".join(s.text.strip() for s in seg)}, f)
print(texte)
