# meeting-copilot's semantic notes search (MEETING_COPILOT_SEMANTIC=1): semantic_server.py with
# multilingual-e5-small (ONNX int8) on CPU. See "Hybrid notes search" in the README. The model is fetched at
# build time (pinned revision, sha256 checked), so the container needs no network. Nothing listens on a port:
# it answers on a unix socket in a folder shared with the copilot-ai container.
FROM python:3.11-slim-bookworm
RUN pip install --no-cache-dir numpy==2.4.6 onnxruntime==1.32.0 sentencepiece==0.2.3
COPY semantic_server.py /app/semantic_server.py
ENV PYTHONUNBUFFERED=1 SEMANTIC_DATA=/data SEMANTIC_MODEL=/models/e5s SEMANTIC_SOCKET=/semantic/semantic.sock
RUN python3 /app/semantic_server.py fetch-model && chmod -R a+rX /models
CMD ["python3", "/app/semantic_server.py", "serve"]
