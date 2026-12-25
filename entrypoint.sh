#!/bin/sh
# Lädt fehlende Stimmen einmalig nach /models (Volume) und startet den Daemon.
set -e
BASE=https://huggingface.co/rhasspy/piper-voices/resolve/main
fetch() { # <lang> <pfad-ohne-endung>  z. B. de de/de_DE/thorsten/medium/de_DE-thorsten-medium
  [ -f "/models/$1.onnx" ] && return 0
  echo "Lade Stimme $2"
  curl -fsSL -o "/models/$1.onnx"      "$BASE/$2.onnx"
  curl -fsSL -o "/models/$1.onnx.json" "$BASE/$2.onnx.json"
}
for l in $(echo "${LANGS:-de}" | tr ',' ' '); do
  case "$l" in
    de) fetch de "de/de_DE/thorsten/${VOICE_DE_QUALITY:-medium}/de_DE-thorsten-${VOICE_DE_QUALITY:-medium}" ;;
    en) fetch en en/en_US/lessac/medium/en_US-lessac-medium ;;
    es) fetch es es/es_ES/davefx/medium/es_ES-davefx-medium ;;
    fr) fetch fr fr/fr_FR/siwis/medium/fr_FR-siwis-medium ;;
    it) fetch it it/it_IT/paola/medium/it_IT-paola-medium ;;
  esac
done
exec uvicorn server:app --host 0.0.0.0 --port 5051
