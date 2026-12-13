#!/usr/bin/env python3
"""A stand-in for tools/asr/asr_server.py used by the tests: no model. Same stdin/stdout protocol: it says ready,
then answers each audio frame with one line "own line <n>" (t0 0, t1 0.5 s of its recording).
FAKE_ASR_FAIL=1: it ends at once with an error (the server is broken). --check: prints ok."""
import json
import os
import struct
import sys

if "--check" in sys.argv:
    print(json.dumps({"ok": True}))
    sys.exit(0)
if os.environ.get("FAKE_ASR_FAIL"):
    print(json.dumps({"error": "model: broken"}), flush=True)
    sys.exit(1)
print(json.dumps({"ready": True, "load_s": 0.0}), flush=True)
inp, stream, n = sys.stdin.buffer, 0, 0
while True:
    head = inp.read(5)
    if len(head) < 5:
        break
    kind, size = head[:1], struct.unpack(">I", head[1:])[0]
    payload = inp.read(size) if size else b""
    if kind == b"Q":
        break
    if kind == b"R":
        stream += 1
    elif kind == b"A" and payload:
        n += 1
        print(json.dumps({"text": f"own line {n}", "t0": 0.0, "t1": 0.5, "stream": stream}), flush=True)
    elif kind == b"P" and len(payload) > 1:   # a native capture channel: one line for its first piece
        ch = payload[0]
        seen = globals().setdefault("pcm_seen", set())
        if ch not in seen:
            seen.add(ch)
            print(json.dumps({"text": f"native line ch{ch}", "t0": 0.0, "t1": 0.2, "stream": 1000 + ch}), flush=True)
