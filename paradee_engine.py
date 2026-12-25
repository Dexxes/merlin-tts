"""Vorlesen auf Englisch, Französisch und Spanisch mit Paradee (https://github.com/sahilmahendrakar/paradee).

Liefert s16le-PCM (24 kHz, mono) Satz für Satz. Die Modelldateien liegen im Image.
"""
import os
import re
import threading

import numpy as np
from paradee import Paradee

MODEL_DIR = os.environ.get("PARADEE_DIR", "/app/paradee")
# Sprachen, die Paradee übernimmt (PARADEE_LANGS=en lässt fr/es bei Piper).
LANGS = [x for x in os.environ.get("PARADEE_LANGS", "en,fr,es").split(",") if x]
VOICES = {
    "en": os.environ.get("PARADEE_VOICE") or "bf_isabella",
    "fr": os.environ.get("PARADEE_VOICE_FR") or "ff_siwis",
    "es": os.environ.get("PARADEE_VOICE_ES") or "em_alex",
}

# TtsStreamService.php stellt fremdsprachigen Texten "DODODO…." bzw. "DODO-KO-KO." voran, um den Player zu
# überbrücken. Paradee würde das buchstabieren, deshalb wird daraus echte Stille.
# Länge dieser Stille in Sekunden. Sie verzögert den ersten hörbaren Ton eins zu eins.
LEAD_SILENCE = float(os.environ.get("PARADEE_LEAD_SILENCE", "0.2"))
_WARMUP = re.compile(r"^[\s.]*DODO[DOK-]*\.\s*")


class ParadeeEngine:
    sample_rate = 24000

    def __init__(self, length_scale: float = 1.0) -> None:
        self.langs = [x for x in LANGS if x in VOICES]
        self.speed = 1.0 / length_scale  # Piper: höher = langsamer
        self.lock = threading.Lock()  # misaki/spaCy sind nicht zugesichert thread-sicher
        self.tts = Paradee(
            version="1.3",
            model_path=os.path.join(MODEL_DIR, "paradee_int8.onnx"),
            config_path=os.path.join(MODEL_DIR, "config.json"),
            threads=2,
        )
        # Einmal synthetisieren: meldet fehlende Daten oder eine falsche Stimme beim Start.
        for lang in self.langs:
            self.tts("Test.", voice=VOICES[lang])

    def pcm_chunks(self, text: str, lang: str):
        text, warmup = _WARMUP.subn("", text)
        if warmup:
            yield bytes(int(self.sample_rate * LEAD_SILENCE) * 2)
        for sentence in re.split(r"(?<=[.!?…])\s+", text):
            if not any(c.isalnum() for c in sentence):
                continue
            with self.lock:
                audio = self.tts(sentence, speed=self.speed, voice=VOICES[lang])
            yield (np.clip(audio, -1.0, 1.0) * 32767).astype("<i2").tobytes()
