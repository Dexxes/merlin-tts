"""Piper-TTS-Daemon für merlin (API-kompatibel zu TtsStreamService.php).

POST   /synthesize     {"text","lang","speaker"?} -> 201 {"session_id"}
GET    /stream/{id}    MP3-Stream (Satz für Satz, erster Ton nach dem ersten Satz)
DELETE /stream/{id}    Session freigeben
GET    /health

Das Modell bleibt dauerhaft im RAM, kein Neuladen pro Anfrage.
"""
import asyncio
import os
import subprocess
import threading
import time
import uuid

from fastapi import FastAPI, HTTPException
from fastapi.responses import Response, StreamingResponse
from pydantic import BaseModel
from piper_tts import PiperVoice
from piper_tts.config import SynthesisConfig

from normalize_de import normalize as normalize_de
MODEL_DIR = os.environ.get("MODEL_DIR", "/models")
LANGS = [x for x in os.environ.get("LANGS", "de").split(",") if x]
MAX_PARALLEL = int(os.environ.get("MAX_PARALLEL", "1"))
# Sekunden, die ein Stream auf einen freien Platz wartet (unter dem 2-Minuten-Timeout der Android-App)
SLOT_WAIT = float(os.environ.get("SLOT_WAIT", "100"))
SESSION_TTL = int(os.environ.get("SESSION_TTL", "60"))
BITRATE = os.environ.get("MP3_BITRATE", "48k")
LENGTH_SCALE = float(os.environ.get("LENGTH_SCALE", "1.0"))
NORMALIZE = os.environ.get("NORMALIZE", "1") == "1"  # Zahlen/Daten ausschreiben (de)
USE_PARADEE = os.environ.get("EN_ENGINE", "paradee") == "paradee"  # "piper" schaltet Paradee ab

# Dateiname je Sprache: <MODEL_DIR>/<lang>.onnx (+ .onnx.json), vom Entrypoint angelegt
voices = {}
for lang in LANGS:
    voices[lang] = PiperVoice.load(f"{MODEL_DIR}/{lang}.onnx")

# Englisch, Französisch und Spanisch mit Paradee. Die Stimmen stecken im Image,
# die Sprachen müssen dafür nicht in LANGS stehen.
# Lädt Paradee nicht, gilt das bisherige Verhalten (Piper).
paradee = None
if USE_PARADEE:
    try:
        from paradee_engine import ParadeeEngine

        paradee = ParadeeEngine(LENGTH_SCALE)
        print(f"Paradee aktiv für {paradee.langs}", flush=True)
    except Exception as e:
        print(f"Paradee nicht verfügbar, nutze Piper: {e!r}", flush=True)

paradee_langs = paradee.langs if paradee else []

slots = threading.BoundedSemaphore(MAX_PARALLEL)
sessions: dict = {}
lock = threading.Lock()
piper_lock = threading.Lock()  # espeak (Phonemisierung) ist nicht thread-sicher
app = FastAPI()


class Req(BaseModel):
    text: str
    lang: str = "de"
    speaker: int | None = None


def _gc():
    now = time.time()
    with lock:
        for sid in [s for s, v in sessions.items() if now - v["t"] > SESSION_TTL]:
            sessions.pop(sid, None)


@app.get("/health")
def health():
    langs = list(voices)
    langs += [x for x in paradee_langs if x not in langs]
    return {"ok": True, "langs": langs, "paradee": paradee_langs}


@app.post("/synthesize", status_code=201)
def synthesize(r: Req):
    _gc()
    known = r.lang in voices or r.lang in paradee_langs
    lang = r.lang if known else next(iter(voices))
    if not r.text.strip():
        raise HTTPException(422, "empty text")
    sid = uuid.uuid4().hex
    text = normalize_de(r.text) if lang == "de" and NORMALIZE else r.text
    with lock:
        sessions[sid] = {"t": time.time(), "text": text, "lang": lang, "speaker": r.speaker}
    return {"session_id": sid}


@app.delete("/stream/{sid}", status_code=204)
def drop(sid: str):
    with lock:
        sessions.pop(sid, None)
    return Response(status_code=204)


def _piper_source(sess):
    """(Sample-Rate, PCM-Chunks) für eine Piper-Stimme."""
    voice = voices[sess["lang"]]
    sp = sess["speaker"]
    multi = (voice.config.num_speakers or 1) > 1
    cfg = SynthesisConfig(
        speaker_id=sp if (multi and sp is not None and 0 <= sp < voice.config.num_speakers) else None,
        length_scale=LENGTH_SCALE,
    )
    # synthesize() liefert einen Chunk je Satz -> Wiedergabe startet nach Satz 1
    return voice.config.sample_rate, _locked_chunks(voice.synthesize(sess["text"], cfg))


def _locked_chunks(sentences):
    """Satz für Satz unter piper_lock, damit sich parallele Streams abwechseln."""
    sentences = iter(sentences)
    while True:
        with piper_lock:
            chunk = next(sentences, None)
        if chunk is None:
            return
        yield chunk.audio_int16_bytes


async def _mp3_stream(sess):
    if sess["lang"] in paradee_langs:
        sample_rate, chunks = paradee.sample_rate, paradee.pcm_chunks(sess["text"], sess["lang"])
    else:
        sample_rate, chunks = _piper_source(sess)
    # async, damit ein Abbruch durch den Client sofort im finally unten ankommt. Die frühere
    # synchrone Variante blieb dann bei vollem ffmpeg-Puffer stehen und gab den Slot nie frei.
    # Fehler brechen die Verbindung ab, statt den Stream normal zu beenden: merlin speichert
    # nur vollständig übertragenes Audio.
    for _ in range(max(1, int(SLOT_WAIT * 10))):
        if slots.acquire(blocking=False):
            break
        await asyncio.sleep(0.1)
    else:
        raise RuntimeError("no free synthesis slot")
    proc = subprocess.Popen(
        ["ffmpeg", "-loglevel", "error", "-f", "s16le", "-ar", str(sample_rate),
         "-ac", "1", "-i", "-", "-f", "mp3", "-b:a", BITRATE, "-"],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE,
    )
    stop = threading.Event()
    failed = []

    def feed():
        try:
            for data in chunks:
                if stop.is_set():
                    break
                proc.stdin.write(data)
                proc.stdin.flush()
        except Exception as e:
            if not stop.is_set():  # nach einem Abbruch durch den Client erwartet
                print(f"Synthese abgebrochen: {e!r}", flush=True)
                failed.append(e)
        finally:
            try:
                proc.stdin.close()
            except Exception:
                pass

    threading.Thread(target=feed, daemon=True).start()
    try:
        fd = proc.stdout.fileno()
        while True:
            data = await asyncio.to_thread(os.read, fd, 4096)
            if not data:
                break
            yield data
        if failed or await asyncio.to_thread(proc.wait) != 0:
            raise RuntimeError("synthesis failed")
    finally:  # läuft auch bei Client-Abbruch
        stop.set()
        proc.kill()
        proc.wait()
        slots.release()


@app.get("/stream/{sid}")
def stream(sid: str):
    with lock:
        sess = sessions.pop(sid, None)
    if not sess:
        raise HTTPException(404, "unknown session")
    return StreamingResponse(_mp3_stream(sess), media_type="audio/mpeg")
