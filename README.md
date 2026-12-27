# merlin-tts

Read-aloud (text-to-speech) service for [Merlin](https://github.com/Dexxes/merlin-nextcloud),
the read-it-later app for Nextcloud and standalone servers. It runs in one Docker
container and turns article text into an MP3 stream, sentence by sentence.

| Language | Engine |
|---|---|
| German, Italian | [Piper](https://github.com/OHF-Voice/piper1-gpl) |
| English, French, Spanish | [Paradee](https://github.com/sahilmahendrakar/paradee) 1.3 (small model distilled from Kokoro-82M) |

## How it fits together

```
Merlin app / web  →  Merlin server (PHP)  →  127.0.0.1:5051  (this container)
                                              ├─ Piper or Paradee: text → PCM
                                              └─ ffmpeg: PCM → MP3 stream
```

Apps never talk to this service. The Merlin server extracts the article text,
sends it here and passes the MP3 stream through to the client.

**The service has no authentication.** `docker-compose.yml` publishes the port on
`127.0.0.1` only, so it is reachable from the host and not from the network. Keep it
that way. The Merlin server has to run on the same host and reaches it at
`http://127.0.0.1:5051`. If Merlin itself runs in a container, that address points to
its own container, so it needs host networking or a shared network namespace.

## Setup

```bash
git clone https://github.com/Dexxes/merlin-tts
cd merlin-tts
docker compose up -d --build
curl http://127.0.0.1:5051/health
```

Piper voices are stored in `./models` and downloaded on first start. The Paradee
model and its language data are built into the image.

## Configuration

Set these in a `.env` file next to `docker-compose.yml`.

| Variable | Default | Meaning |
|---|---|---|
| `TTS_LANGS` | `de` | Languages to load Piper voices for, comma separated |
| `VOICE_DE_QUALITY` | `medium` | Quality of the German Piper voice (`medium` is about twice as fast as `high`) |
| `PARADEE_LANGS` | `en,fr,es` | Languages handled by Paradee. They do not need to be in `TTS_LANGS` |
| `PARADEE_VOICE` | `bf_isabella` | English voice: `bf_isabella`, `bm_fable`, `af_heart`, `am_puck` |
| `PARADEE_LEAD_SILENCE` | `0.2` | Seconds of silence before the first sentence |

`docker-compose.yml` also sets `MAX_PARALLEL` (syntheses at the same time),
`MP3_BITRATE`, `cpus` and `mem_limit`. The defaults are sized for an Intel N100.

If Paradee fails to load, the service logs the reason and uses Piper for those
languages, provided they are listed in `TTS_LANGS`.

## German text normalization

Before German text is synthesized, `normalize_de.py` writes out numbers, dates, times,
units and abbreviations. Set `NORMALIZE=0` under `environment` to turn this off.
Own pronunciation fixes go into `models/lexicon_de.txt`, one `word=pronunciation` per
line. Restart the container after changing it.

## API

| Request | Result |
|---|---|
| `POST /synthesize` with `{"text": "…", "lang": "de", "speaker": 7}` | `201 {"session_id": "…"}` (`speaker` is optional) |
| `GET /stream/{session_id}` | MP3 stream, once per session. If synthesis fails or no slot gets free, the connection is cut, so an incomplete stream is never taken for a complete one |
| `DELETE /stream/{session_id}` | `204`, drops the session |
| `GET /health` | loaded languages and which ones Paradee handles |

A language that is not available is read by the first Piper voice.

## Files

| File | Purpose |
|---|---|
| `server.py` | HTTP API, Piper synthesis, ffmpeg pipe |
| `paradee_engine.py` | Paradee synthesis |
| `normalize_de.py` | Writes out German numbers and dates before synthesis |
| `entrypoint.sh` | Fetches the Piper voices and starts the server |
| `Dockerfile`, `docker-compose.yml` | Image and service |

## Apache in front of Nextcloud

With `mod_proxy_fcgi`, Apache may buffer the whole stream before the client gets the
first byte. Add this to the Nextcloud virtual host:

```apache
<LocationMatch "^/index\.php/apps/merlin/(api|s)/.*/tts">
    ProxyFCGISetEnvIf "true" proxy-sendcl ""
    SetEnv proxy-sendchunks 1
</LocationMatch>
```

## License

[GNU Affero General Public License v3.0](LICENSE).

The image includes third-party software under its own licenses, among them piper-tts
(GPL-3.0), Paradee (Apache-2.0) and ffmpeg. Voice models are not part of this
repository; each Piper voice has its own license.
