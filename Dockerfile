FROM python:3.12-slim
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg curl ca-certificates \
    && rm -rf /var/lib/apt/lists/*
RUN pip install --no-cache-dir piper-tts fastapi "uvicorn[standard]" pydantic
# Englisch: Paradee samt Sprachdaten und Modell fest ins Image, zur Laufzeit wird nichts nachgeladen
RUN pip install --no-cache-dir \
    https://github.com/sahilmahendrakar/paradee/archive/2de547e45da92840a636c499eb0782e988be1e47.tar.gz \
    https://github.com/explosion/spacy-models/releases/download/en_core_web_sm-3.8.0/en_core_web_sm-3.8.0-py3-none-any.whl
RUN mkdir -p /app/paradee \
    && curl -fL -o /app/paradee/paradee_int8.onnx https://huggingface.co/sahilmahendrakar/Paradee-8M-v1.3/resolve/v1.3/onnx/paradee_int8.onnx \
    && curl -fL -o /app/paradee/config.json https://huggingface.co/sahilmahendrakar/Paradee-8M-v1.3/resolve/v1.3/config.json
WORKDIR /app
COPY server.py paradee_engine.py normalize_de.py entrypoint.sh ./
# Windows-Zeilenenden und fehlendes Ausführrecht abfangen
RUN sed -i 's/\r$//' entrypoint.sh server.py paradee_engine.py normalize_de.py && chmod +x entrypoint.sh
ENTRYPOINT ["/bin/sh", "/app/entrypoint.sh"]
