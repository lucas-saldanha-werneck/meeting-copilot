# meeting-copilot's own transcription (Parakeet TDT 0.6B v3 int8 on the CPU). See "Own transcription" in the README.
# The copilot reaches it with: ssh <server> docker exec -i copilot-asr python3 /app/asr_server.py
# Nothing listens on a port: each capture is one `docker exec` started over ssh, and the model is loaded only
# while it runs (the container itself only sleeps).
FROM python:3.12-slim
ARG SHERPA_ONNX_VERSION=1.12.40
ARG MODEL=sherpa-onnx-nemo-parakeet-tdt-0.6b-v3-int8
# the voice print model for --speakers (about 26 MB, ~0.1 s per piece on one core, ~150 MB more while it runs)
ARG SPEAKER_MODEL=wespeaker_en_voxceleb_resnet34
RUN apt-get update && apt-get install -y --no-install-recommends ca-certificates curl bzip2 \
 && pip install --no-cache-dir "sherpa-onnx==${SHERPA_ONNX_VERSION}" imageio-ffmpeg \
 && mkdir -p /models \
 && curl -fsSL "https://github.com/k2-fsa/sherpa-onnx/releases/download/asr-models/${MODEL}.tar.bz2" | tar -xj -C /models \
 && rm -f /models/${MODEL}/test_wavs/* \
 && curl -fsSL -o /models/${SPEAKER_MODEL}.onnx \
      "https://github.com/k2-fsa/sherpa-onnx/releases/download/speaker-recongition-models/${SPEAKER_MODEL}.onnx" \
 && apt-get purge -y curl bzip2 && apt-get autoremove -y && rm -rf /var/lib/apt/lists/*
COPY asr_server.py /app/asr_server.py
RUN useradd -m asr && python3 /app/asr_server.py --check
USER asr
ENV ASR_MODEL_DIR=/models/${MODEL} ASR_SPEAKER_MODEL=/models/${SPEAKER_MODEL}.onnx
CMD ["sleep", "infinity"]
