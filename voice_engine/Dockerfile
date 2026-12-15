# SPIDY Voice server. One image per engine:
#   docker build --build-arg ENGINE=piper -t spidy-voice:piper .
#   docker build --build-arg ENGINE=xtts --build-arg TORCH=cuda -t spidy-voice:xtts .
# ENGINE: piper | xtts | chatterbox | elevenlabs
# TORCH:  cpu (small CPU-only torch) | cuda (PyPI torch, which bundles CUDA; needs the NVIDIA container toolkit)
FROM python:3.11-slim

ARG ENGINE=piper
ARG TORCH=cpu

RUN apt-get update \
 && apt-get install -y --no-install-recommends ffmpeg espeak-ng libsndfile1 ca-certificates \
 && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY requirements*.txt ./
RUN pip install --no-cache-dir -r requirements.txt -r requirements-prep.txt
RUN set -e; \
    case "$ENGINE" in piper|xtts|chatterbox|elevenlabs) ;; *) echo "unknown ENGINE=$ENGINE"; exit 1;; esac; \
    if [ "$ENGINE" = "xtts" ] || [ "$ENGINE" = "chatterbox" ]; then \
      if [ "$TORCH" = "cpu" ]; then \
        pip install --no-cache-dir torch torchaudio --index-url https://download.pytorch.org/whl/cpu; \
      fi; \
    fi; \
    if [ "$ENGINE" != "elevenlabs" ]; then pip install --no-cache-dir -r "requirements-$ENGINE.txt"; fi

COPY spidy_voice ./spidy_voice

RUN useradd --create-home --uid 10001 voice && mkdir -p /data && chown voice:voice /data
USER voice
ENV VOICE_DATA_DIR=/data \
    HF_HOME=/data/.cache/huggingface \
    PYTHONUNBUFFERED=1
VOLUME ["/data"]
EXPOSE 8020
HEALTHCHECK --interval=30s --timeout=5s --start-period=60s \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8020/health', timeout=4)"
CMD ["python", "-m", "spidy_voice", "serve", "--host", "0.0.0.0", "--port", "8020"]
