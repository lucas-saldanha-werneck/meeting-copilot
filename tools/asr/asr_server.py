#!/usr/bin/env python3
"""meeting-copilot's own transcription on a server: Parakeet TDT 0.6B v3 (int8, sherpa-onnx), on the CPU.

The copilot on the Mac starts one of these per capture, over ssh: `ssh <server> docker exec -i copilot-asr
python3 /app/asr_server.py`. Nothing listens on a port. It talks through stdin/stdout:

  in  (stdin): frames of 1 type byte + 4-byte big-endian length + payload
        b"A" audio: the next bytes of the browser's recording (WebM/Opus from MediaRecorder, as it comes)
        b"R" a new recording starts (the next "A" bytes begin with a new WebM header); payload: nothing
        b"P" raw audio of a channel: 1 byte channel number + 16 kHz mono 16-bit little-endian PCM (the copilot's
             native capture on the Mac: the call's sound and the microphone, no browser); its lines carry
             "stream": 1000 + the channel number, one segmenter per channel, one model for all
        b"Q" quit
  out (stdout): one JSON object per line
        {"ready": true, "load_s": 2.1}                       the model is loaded
        {"text": "...", "t0": 12.0, "t1": 15.1, "stream": 1, "decode_s": 0.31}   one piece of speech;
                                                             t0/t1: seconds from the start of that recording;
                                                             "speaker": 0, 1... with --speakers
        {"error": "..."}

The audio is cut into pieces of about 3 s, at a quiet moment when there is one (a short pause ends a piece
early; a long stretch of speech is cut at its quietest 100 ms between 2.5 and 4 s). Never a whole file: one
long piece runs the model out of memory. Silence is not sent to the model.

`--speakers`: tell voices apart by their sound, when the speaker model (ASR_SPEAKER_MODEL) is there. Each piece
gets a voice print (one small model, about 0.1 s per piece on one core); a piece close enough to a voice already
heard (cosine >= ASR_SPEAKER_THRESHOLD) is that voice, else a new one. Kept for the whole capture, across
recordings. Without the model the lines simply have no "speaker".

`--check`: the model files are there and ffmpeg runs (does not load the model). `--file x.wav`: transcribe a
file in the same pieces and print the lines (for a test on the server).
"""
from __future__ import annotations

import json
import math
import os
import queue
import struct
import subprocess
import sys
import threading
import time
from array import array

RATE = 16000
FRAME = RATE // 10                 # 100 ms
MODEL_DIR = os.environ.get("ASR_MODEL_DIR", "/models/sherpa-onnx-nemo-parakeet-tdt-0.6b-v3-int8")
THREADS = int(os.environ.get("ASR_THREADS", "3"))
SPEAKER_MODEL = os.environ.get("ASR_SPEAKER_MODEL", "/models/wespeaker_en_voxceleb_resnet34.onnx")
SPEAKER_THRESHOLD = float(os.environ.get("ASR_SPEAKER_THRESHOLD", "0.6"))
SPEAKER_MIN_S = 1.0     # a shorter piece has too little voice to start a new speaker (it joins the nearest)
SPEAKER_MAX = 8


class Speakers:
    """Online grouping of voice prints: each one joins the nearest known voice (cosine of the running mean) when
    it is close enough, else starts a new voice. Pure Python, so the tests run it without the model."""

    def __init__(self, threshold: float = SPEAKER_THRESHOLD) -> None:
        self.threshold = threshold
        self.sums: list[list[float]] = []

    @staticmethod
    def _unit(v):
        n = math.sqrt(sum(x * x for x in v)) or 1.0
        return [x / n for x in v]

    def assign(self, emb, seconds: float) -> int | None:
        e = self._unit(emb)
        best, k = -2.0, None
        for i, c in enumerate(self.sums):
            sim = sum(a * b for a, b in zip(e, self._unit(c)))
            if sim > best:
                best, k = sim, i
        if k is not None and (best >= self.threshold or seconds < SPEAKER_MIN_S or len(self.sums) >= SPEAKER_MAX):
            self.sums[k] = [a + b for a, b in zip(self.sums[k], e)]
            return k
        if seconds < SPEAKER_MIN_S:
            return None
        self.sums.append(list(e))
        return len(self.sums) - 1


def load_speaker_model():
    """The voice print model, or None when it is not there."""
    if not os.path.exists(SPEAKER_MODEL):
        return None
    import sherpa_onnx
    return sherpa_onnx.SpeakerEmbeddingExtractor(
        sherpa_onnx.SpeakerEmbeddingExtractorConfig(model=SPEAKER_MODEL, num_threads=1))


def voice_print(ex, samples) -> list[float]:
    st = ex.create_stream()
    st.accept_waveform(RATE, [x / 32768.0 for x in samples])
    st.input_finished()
    return list(ex.compute(st))


def rms(samples) -> float:
    if not samples:
        return 0.0
    return math.sqrt(sum(x * x for x in samples) / len(samples))


class Segmenter:
    """Cuts 16 kHz mono int16 audio into pieces for the model. push() takes samples (array('h')) and returns
    the finished pieces as (start_s, end_s, samples). Pure Python, so the tests run it without the model."""
    MIN_S = 2.0       # a pause of PAUSE_S ends a piece this long
    PAUSE_S = 0.4
    END_S = 0.8       # a pause this long ends any piece with speech (the end of a short sentence)
    MAX_S = 4.0       # longer: cut at the quietest frame between CUT_FROM_S and MAX_S
    CUT_FROM_S = 2.5
    MIN_SPEECH_S = 0.3

    def __init__(self) -> None:
        self.buf = array("h")
        self.levels: list[float] = []   # rms of each whole frame in buf
        self.start = 0                  # sample index of buf[0] since the start of the recording
        self.pending = array("h")       # less than one frame, waiting for more
        self.history: list[float] = []  # recent frame levels, for the noise floor

    def threshold(self) -> float:
        h = sorted(self.history[-150:])
        floor = h[len(h) // 10] if h else 0.0
        # 3x the noise floor, never above a level speech reaches (a long stretch of speech is no noise floor)
        return min(max(150.0, 3.0 * floor), 1200.0)

    def _frames(self, n: int) -> int:
        return int(round(n / 0.1))

    def push(self, samples) -> list[tuple[float, float, array]]:
        self.pending.extend(samples)
        out = []
        while len(self.pending) >= FRAME:
            fr = self.pending[:FRAME]
            del self.pending[:FRAME]
            lv = rms(fr)
            self.history.append(lv)
            if len(self.history) > 600:
                del self.history[:300]
            self.buf.extend(fr)
            self.levels.append(lv)
            piece = self._cut()
            if piece:
                out.append(piece)
        return out

    def _speech(self, levels) -> int:
        th = self.threshold()
        return sum(1 for v in levels if v >= th)

    def _take(self, nframes: int):
        n = nframes * FRAME
        samples, levels = self.buf[:n], self.levels[:nframes]
        start = self.start
        del self.buf[:n]
        del self.levels[:nframes]
        self.start += n
        if self._speech(levels) < self._frames(self.MIN_SPEECH_S):
            return None   # silence or a click: not worth a model call
        return (start / RATE, (start + n) / RATE, samples)

    def _cut(self):
        th = self.threshold()
        n = len(self.levels)
        trail = 0
        for v in reversed(self.levels):
            if v >= th:
                break
            trail += 1
        if trail == n:   # only silence so far: keep the last 0.3 s as a lead-in
            if n > 3:
                drop = n - 3
                del self.buf[:drop * FRAME]
                del self.levels[:drop]
                self.start += drop * FRAME
            return None
        if (n >= self._frames(self.MIN_S) and trail >= self._frames(self.PAUSE_S)) or trail >= self._frames(self.END_S):
            keep = max(0, trail - 2)   # leave 0.2 s of the pause on the piece
            return self._take(n - keep)
        if n >= self._frames(self.MAX_S):
            lo, hi = self._frames(self.CUT_FROM_S), self._frames(self.MAX_S)
            k = min(range(lo, hi), key=lambda i: self.levels[i])
            return self._take(k + 1)
        return None

    def flush(self):
        if not self.levels:
            return None
        return self._take(len(self.levels))


def ffmpeg_exe() -> str:
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        return "ffmpeg"


def decoder(path: str = "pipe:0") -> subprocess.Popen:
    return subprocess.Popen([ffmpeg_exe(), "-hide_banner", "-loglevel", "error", "-i", path,
                             "-f", "s16le", "-ac", "1", "-ar", str(RATE), "pipe:1"],
                            stdin=subprocess.PIPE if path == "pipe:0" else subprocess.DEVNULL,
                            stdout=subprocess.PIPE)


def model_files() -> dict:
    return {k: os.path.join(MODEL_DIR, f) for k, f in (("encoder", "encoder.int8.onnx"), ("decoder", "decoder.int8.onnx"),
                                                       ("joiner", "joiner.int8.onnx"), ("tokens", "tokens.txt"))}


def load_model():
    import sherpa_onnx
    return sherpa_onnx.OfflineRecognizer.from_transducer(**model_files(), num_threads=THREADS,
                                                         model_type="nemo_transducer", sample_rate=RATE)


def transcribe(rec, samples) -> str:
    st = rec.create_stream()
    st.accept_waveform(RATE, [x / 32768.0 for x in samples])
    rec.decode_stream(st)
    return st.result.text.strip()


OUT_LOCK = threading.Lock()


def emit(obj: dict) -> None:
    with OUT_LOCK:
        sys.stdout.write(json.dumps(obj, ensure_ascii=False) + "\n")
        sys.stdout.flush()


def read_pcm(proc: subprocess.Popen, seg: Segmenter, stream: int, pieces: queue.Queue) -> None:
    left = b""
    while True:
        data = proc.stdout.read(3200)
        if not data:
            break
        data = left + data
        cut = len(data) - len(data) % 2
        left = data[cut:]
        a = array("h")
        a.frombytes(data[:cut])
        if sys.byteorder != "little":
            a.byteswap()
        for p in seg.push(a):
            pieces.put((stream, p))
    last = seg.flush()
    if last:
        pieces.put((stream, last))


PCM_STREAM = 1000   # "stream" of a "P" channel's lines: 1000 + its channel number


def pcm_samples(data: bytes, left: bytes) -> tuple[array, bytes]:
    """16-bit little-endian PCM bytes (after what was left over) -> (samples, the odd byte left over)."""
    data = left + data
    cut = len(data) - len(data) % 2
    a = array("h")
    a.frombytes(data[:cut])
    if sys.byteorder != "little":
        a.byteswap()
    return a, data[cut:]


def serve(speakers: bool = False) -> int:
    t = time.time()
    try:
        rec = load_model()
    except Exception as ex:
        emit({"error": f"model: {ex}"})
        return 1
    voices, ex_sp = None, None
    if speakers:
        try:
            ex_sp = load_speaker_model()
            voices = Speakers() if ex_sp is not None else None
        except Exception as ex:
            emit({"error": f"speaker model: {ex} (lines go without a speaker)"})
    emit({"ready": True, "load_s": round(time.time() - t, 2), "speakers": voices is not None})
    pieces: queue.Queue = queue.Queue()

    def work() -> None:
        while True:
            item = pieces.get()
            if item is None:
                return
            stream, (t0, t1, samples) = item
            t = time.time()
            try:
                text = transcribe(rec, samples)
            except Exception as ex:
                emit({"error": f"decode: {ex}"})
                continue
            if text:
                out = {"text": text, "t0": round(t0, 2), "t1": round(t1, 2), "stream": stream,
                       "decode_s": round(time.time() - t, 3)}
                if voices is not None and stream < PCM_STREAM:   # a native channel already says who speaks
                    try:
                        k = voices.assign(voice_print(ex_sp, samples), len(samples) / RATE)
                        if k is not None:
                            out["speaker"] = k
                    except Exception as ex:
                        emit({"error": f"speaker: {ex}"})
                emit(out)

    worker = threading.Thread(target=work, daemon=True)
    worker.start()
    proc, reader, stream = None, None, 0
    channels: dict[int, list] = {}   # "P" channel -> [Segmenter, odd byte left over]
    inp = sys.stdin.buffer

    def end_stream():
        if proc is not None:
            try:
                proc.stdin.close()
            except OSError:
                pass
            reader.join(timeout=10)
            proc.wait(timeout=5)

    while True:
        head = inp.read(5)
        if len(head) < 5:
            break
        kind, n = head[:1], struct.unpack(">I", head[1:])[0]
        payload = inp.read(n) if n else b""
        if kind == b"Q":
            break
        if kind == b"P" and payload:
            ch = channels.setdefault(payload[0], [Segmenter(), b""])
            a, ch[1] = pcm_samples(payload[1:], ch[1])
            for piece in ch[0].push(a):
                pieces.put((PCM_STREAM + payload[0], piece))
            continue
        if kind == b"R" or (kind == b"A" and proc is None):
            end_stream()
            stream += 1
            proc = decoder()
            reader = threading.Thread(target=read_pcm, args=(proc, Segmenter(), stream, pieces), daemon=True)
            reader.start()
        if kind == b"A" and payload:
            try:
                proc.stdin.write(payload)
                proc.stdin.flush()
            except OSError as ex:
                emit({"error": f"audio decoder: {ex}"})
                proc = None
    end_stream()
    for n, (seg, _) in channels.items():
        last = seg.flush()
        if last:
            pieces.put((PCM_STREAM + n, last))
    pieces.put(None)
    worker.join(timeout=30)
    return 0


def check() -> int:
    missing = [f for f in model_files().values() if not os.path.exists(f)]
    if missing:
        print(json.dumps({"ok": False, "why": "model files missing: " + ", ".join(missing)}))
        return 1
    try:
        subprocess.run([ffmpeg_exe(), "-version"], capture_output=True, check=True, timeout=10)
    except Exception as ex:
        print(json.dumps({"ok": False, "why": f"ffmpeg: {ex}"}))
        return 1
    print(json.dumps({"ok": True}))
    return 0


def run_file(path: str) -> int:
    rec = load_model()
    proc = decoder(path)
    pieces: queue.Queue = queue.Queue()
    read_pcm(proc, Segmenter(), 1, pieces)
    while not pieces.empty():
        _, (t0, t1, samples) = pieces.get()
        t = time.time()
        text = transcribe(rec, samples)
        print(json.dumps({"t0": t0, "t1": t1, "decode_s": round(time.time() - t, 3), "text": text}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    if "--check" in sys.argv:
        sys.exit(check())
    if "--file" in sys.argv:
        sys.exit(run_file(sys.argv[sys.argv.index("--file") + 1]))
    sys.exit(serve("--speakers" in sys.argv))
