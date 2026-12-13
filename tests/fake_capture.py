#!/usr/bin/env python3
"""A stand-in for the native capture app (tools/capture) used by the tests: connects to --socket, says it is on,
then sends 0.1 s of silent 16 kHz PCM on the call channel ("S") and the microphone ("M") every 0.1 s until the
socket closes. FAKE_CAPTURE_FAIL=1: sends an error and ends. FAKE_CAPTURE_SILENT=1: connects and sends no audio."""
import os
import socket
import struct
import sys
import time

path = sys.argv[sys.argv.index("--socket") + 1]
s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
s.connect(path)


def send(tag: bytes, data: bytes) -> None:
    s.sendall(tag + struct.pack(">I", len(data)) + data)


if os.environ.get("FAKE_CAPTURE_FAIL"):
    send(b"E", b"system audio: no tap (-1); is System Audio Recording allowed?")
    sys.exit(1)
send(b"I", b"system audio on (48000 Hz, 2 ch)")
if os.environ.get("FAKE_CAPTURE_SILENT"):   # connected, but no audio ever comes (a tap that gets nothing)
    try:
        while s.recv(64):
            pass
    except OSError:
        pass
    sys.exit(0)
try:
    while True:
        send(b"S", b"\0" * 3200)
        send(b"M", b"\0" * 3200)
        time.sleep(0.1)
except OSError:
    pass
