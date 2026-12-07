#!/usr/bin/env python3
"""meeting-copilot's semantic notes search: a small resident service on the server, next to the remote text
search (MEETING_COPILOT_SEMANTIC=1, see "Hybrid notes search" in the README).

It keeps multilingual-e5-small (ONNX int8, CPU) and an embedding index of some of the notes in memory and
answers, on a unix socket, one JSON request a line:
  {"q": question, "k": 50, "skip": [globs], "exclude": [paths], "lines": [[path, line, text], ...]}
  -> {"sem": [chunk, ...], "lines": [chunk or null, ...], "ms": ...}
where a chunk is {"id", "path", "lo", "hi", "text"}: "sem" are the k chunks closest to the question, "lines"
the chunk holding each line the text search found (so the copilot can deliver whole chunks). {"ping": 1}
answers the index size and the process memory. lib/factrank.py (the remote text search) asks it and fuses the
two rankings; when this service is down or slow, the copilot's search is the text search alone.

The index is refreshed every SEMANTIC_REFRESH_S (300) seconds: only files whose time or size changed are
embedded again; the new index replaces the old one in memory in one step and is written to disk in a new
folder that is renamed into place.

Environment:
  SEMANTIC_ROOTS      folders to index, separated by ":" (the server's copy of the notes, e.g. /notes/wiki)
  SEMANTIC_DATA       data folder of the index (default /data)
  SEMANTIC_MODEL      model folder (default $SEMANTIC_DATA/models/e5s; the Dockerfile puts it in the image)
  SEMANTIC_SOCKET     unix socket path (default /semantic/semantic.sock)
  SEMANTIC_REFRESH_S  seconds between index refreshes (default 300; 0: never)
  SEMANTIC_SKIP       file name globs left out of the index (default *.mbox,*.gz)
  ORT_THREADS         CPU threads of the model (default 1)
  EMB_BATCH           chunks embedded at once while indexing (default 4: lower peak memory)

Commands: semantic_server.py [serve] | fetch-model | build | query "text"
"""
from __future__ import annotations

import fnmatch
import hashlib
import json
import os
import re
import shutil
import socket
import socketserver
import sys
import threading
import time
import unicodedata
import urllib.request

# Chunking (keep in step with an existing index: a change here needs a full rebuild, delete index/)
TARGET, MAXC, WIN, STRIDE = 500, 700, 500, 400
FILE_MAX_BYTES = 20_000_000
DIM = 384
MAX_LEN = 256
BOS, PAD, EOS, UNK = 0, 1, 2, 3

MODEL_REV = "614241f622f53c4eeff9890bdc4f31cfecc418b3"
MODEL_FILES = {   # file -> (path in the intfloat/multilingual-e5-small repo, sha256)
    "model.onnx": ("onnx/model_qint8_avx512_vnni.onnx",
                   "dd476dd0c2514e9b9be83aeb3853fac0763e0bdf4a71645407587d77c48a2d88"),
    "sentencepiece.bpe.model": ("sentencepiece.bpe.model",
                                "cfc8146abe2a0488e9e2a0c56de7952f7c11ab059eca145a0a727afce0db2865"),
}


def env(name: str, default: str) -> str:
    v = os.environ.get(name, "").strip()
    return v or default


DATA = env("SEMANTIC_DATA", "/data")
INDEX_DIR = os.path.join(DATA, "index")
MODEL_DIR = env("SEMANTIC_MODEL", os.path.join(DATA, "models", "e5s"))
SOCKET = env("SEMANTIC_SOCKET", "/semantic/semantic.sock")
SKIP = [g.strip() for g in env("SEMANTIC_SKIP", "*.mbox,*.gz").split(",") if g.strip()]


def log(msg: str) -> None:
    print(time.strftime("%Y-%m-%d %H:%M:%S ") + msg, flush=True)


def rss_mb() -> int:
    try:
        with open("/proc/self/status") as f:
            for ln in f:
                if ln.startswith("VmRSS:"):
                    return int(ln.split()[1]) // 1024
    except OSError:
        pass
    return -1


def roots() -> list[str]:
    return [r.rstrip("/") for r in env("SEMANTIC_ROOTS", "").split(":") if r.strip()]


def nfc(text: str) -> str:
    return text if text.isascii() else unicodedata.normalize("NFC", text)


def fold(text: str) -> str:
    return "".join(ch for ch in unicodedata.normalize("NFD", text.lower()) if not unicodedata.combining(ch))


def skipped(path: str, globs: list[str]) -> bool:
    """ripgrep's -g '!glob': a glob without / matches the file name or any folder name."""
    parts = path.split("/")
    return any(fnmatch.fnmatch(p, g) for g in globs for p in parts)


# ---------------------------------------------------------------- files and chunks (standard library only)

def files_for(dirs: list[str]) -> list[tuple[str, float, int]]:
    """(path, mtime, size) of each file to index: no hidden files or folders, no SKIP names, none too big."""
    out = []
    for root in dirs:
        for d, subs, fs in os.walk(root):
            subs[:] = sorted(s for s in subs if not s.startswith("."))
            for f in sorted(fs):
                if f.startswith(".") or any(fnmatch.fnmatch(f, g) for g in SKIP):
                    continue
                p = os.path.join(d, f)
                try:
                    st = os.stat(p)
                except OSError:
                    continue
                if st.st_size <= FILE_MAX_BYTES:
                    out.append((p, st.st_mtime, st.st_size))
    return out


def chunk_text(data: bytes, title: str) -> list[tuple[int, int, str, str]]:
    """[(first line, last line, text, text to embed)]: runs of lines up to ~TARGET characters (a # heading
    starts a new chunk); a line over MAXC characters is cut into WIN-character windows. The embedded text
    starts with "file title > heading"; the text is what goes to the AI. Lines are numbered as ripgrep does."""
    if b"\0" in data[:8000]:
        return []
    lines = [ln.rstrip("\r") for ln in data.decode("utf-8", "replace").split("\n")]
    out: list[tuple[int, int, str, str]] = []
    buf: list[tuple[int, str]] = []
    heading = ""

    def flush() -> None:
        if buf:
            text = "\n".join(t for _, t in buf)
            out.append((buf[0][0], buf[-1][0], text,
                        f"{title} > {heading}\n{text}" if heading else f"{title}\n{text}"))
            buf.clear()
    for i, ln in enumerate(lines, 1):
        s = ln.strip()
        if not s:
            continue
        if s.startswith("#"):
            flush()
            heading = s.lstrip("#").strip()[:120]
        if len(s) > MAXC:
            flush()
            for a in range(0, len(s), STRIDE):
                w = s[a:a + WIN]
                out.append((i, i, w, f"{title} > {heading}\n{w}"))
                if a + WIN >= len(s):
                    break
            continue
        buf.append((i, s))
        if sum(len(t) for _, t in buf) >= TARGET:
            flush()
    flush()
    return out


def chunk_file(path: str) -> list[tuple[int, int, str, str]]:
    try:
        with open(path, "rb") as f:
            data = f.read()
    except OSError:
        return []
    return chunk_text(data, os.path.splitext(os.path.basename(path))[0])


# ---------------------------------------------------------------- model

def fetch_model(dst: str = MODEL_DIR) -> None:
    """Download the model files (pinned revision, sha256 checked) into dst, when missing."""
    os.makedirs(dst, exist_ok=True)
    for name, (src, sha) in MODEL_FILES.items():
        path = os.path.join(dst, name)
        if os.path.exists(path):
            continue
        url = f"https://huggingface.co/intfloat/multilingual-e5-small/resolve/{MODEL_REV}/{src}"
        tmp = path + ".part"
        h = hashlib.sha256()
        with urllib.request.urlopen(url, timeout=60) as r, open(tmp, "wb") as f:
            while True:
                b = r.read(1 << 20)
                if not b:
                    break
                h.update(b)
                f.write(b)
        if h.hexdigest() != sha:
            os.remove(tmp)
            raise RuntimeError(f"{name}: sha256 mismatch")
        os.replace(tmp, path)
        log(f"model file {name}: {os.path.getsize(path)} bytes")


class E5:
    """multilingual-e5-small, ONNX int8 on CPU, with the XLM-R sentencepiece tokenizer (80 MB of memory instead
    of 300 MB for tokenizer.json; the same token ids). Mean pooling, unit vectors."""

    def __init__(self, d: str = MODEL_DIR):
        import numpy as np
        import onnxruntime as ort
        import sentencepiece as spm
        self.np = np
        o = ort.SessionOptions()
        o.intra_op_num_threads = int(env("ORT_THREADS", "1"))
        o.inter_op_num_threads = 1
        o.enable_cpu_mem_arena = False          # keeps memory low between batches
        self.s = ort.InferenceSession(os.path.join(d, "model.onnx"), o, providers=["CPUExecutionProvider"])
        self.sp = spm.SentencePieceProcessor(model_file=os.path.join(d, "sentencepiece.bpe.model"))
        self.lock = threading.Lock()

    def ids(self, s: str) -> list[int]:
        return [x + 1 if x != 0 else UNK for x in self.sp.encode(s)]   # fairseq offset of XLM-R

    def embed(self, texts: list[str], prefix: str = "passage: "):
        np = self.np
        seqs = [[BOS] + self.ids(prefix + t)[:MAX_LEN - 2] + [EOS] for t in texts]
        n = max(len(s) for s in seqs)
        ids = np.full((len(seqs), n), PAD, dtype=np.int64)
        mask = np.zeros((len(seqs), n), dtype=np.int64)
        for i, s in enumerate(seqs):
            ids[i, :len(s)] = s
            mask[i, :len(s)] = 1
        with self.lock:
            h = self.s.run(None, {"input_ids": ids, "attention_mask": mask,
                                  "token_type_ids": np.zeros_like(ids)})[0]
        m = mask[..., None].astype(np.float32)
        v = (h * m).sum(1) / np.maximum(m.sum(1), 1e-9)
        v /= np.linalg.norm(v, axis=1, keepdims=True) + 1e-12
        return v.astype(np.float32)

    def query(self, q: str):
        return self.embed([q], prefix="query: ")[0]


# ---------------------------------------------------------------- index

class Index:
    """emb (N x 384), per chunk: pid (file), lo, hi (lines), text; paths; manifest {path: [mtime, size]}."""

    def __init__(self, paths, pid, lo, hi, texts, emb, manifest):
        import numpy as np
        self.paths, self.pid, self.lo, self.hi = paths, pid, lo, hi
        self.texts, self.manifest = texts, manifest
        self.emb = emb.astype(np.float32)
        self.by_path = {nfc(p): i for i, p in enumerate(paths)}   # the text search sends NFC paths
        self.file_chunks: dict[int, list[int]] = {}
        for j, p in enumerate(pid.tolist()):
            self.file_chunks.setdefault(p, []).append(j)
        self._skip: dict[tuple, object] = {}

    @staticmethod
    def empty():
        import numpy as np
        z = np.zeros(0, np.int32)
        return Index([], z, z, z, [], np.zeros((0, DIM), np.float32), {})

    @staticmethod
    def load(d: str = INDEX_DIR):
        import numpy as np
        if not os.path.exists(os.path.join(d, "manifest.json")) and os.path.exists(d + ".old"):
            d += ".old"                          # stopped between the two renames of a save
        meta = np.load(os.path.join(d, "meta.npz"))
        with open(os.path.join(d, "texts.bin"), "rb") as f:
            blob = f.read()
        off, ln = meta["off"], meta["len"]
        texts = [blob[off[j]:off[j] + ln[j]].decode("utf-8") for j in range(len(off))]
        with open(os.path.join(d, "paths.json")) as f:
            paths = json.load(f)
        with open(os.path.join(d, "manifest.json")) as f:
            manifest = json.load(f)
        return Index(paths, meta["pid"], meta["lo"], meta["hi"], texts, np.load(os.path.join(d, "emb.npy")),
                     manifest)

    def save(self, d: str = INDEX_DIR) -> None:
        """Written to a new folder, then renamed into place (the old one goes to .old, then away)."""
        import numpy as np
        tmp = f"{d}.tmp-{os.getpid()}"
        shutil.rmtree(tmp, ignore_errors=True)
        os.makedirs(tmp)
        blobs = [t.encode("utf-8") for t in self.texts]
        lens = np.array([len(b) for b in blobs], np.int32)
        offs = np.concatenate([[0], np.cumsum(lens, dtype=np.int64)[:-1]]).astype(np.int64) if len(blobs) \
            else np.zeros(0, np.int64)
        np.save(os.path.join(tmp, "emb.npy"), self.emb.astype(np.float16))
        np.savez(os.path.join(tmp, "meta.npz"), pid=self.pid, lo=self.lo, hi=self.hi, off=offs, len=lens)
        with open(os.path.join(tmp, "texts.bin"), "wb") as f:
            f.write(b"".join(blobs))
        with open(os.path.join(tmp, "paths.json"), "w") as f:
            json.dump(self.paths, f)
        with open(os.path.join(tmp, "manifest.json"), "w") as f:
            json.dump(self.manifest, f)
        old = d + ".old"
        shutil.rmtree(old, ignore_errors=True)
        if os.path.exists(d):
            os.rename(d, old)
        os.rename(tmp, d)
        shutil.rmtree(old, ignore_errors=True)

    def chunk(self, j: int) -> dict:
        return {"id": int(j), "path": self.paths[int(self.pid[j])], "lo": int(self.lo[j]), "hi": int(self.hi[j]),
                "text": self.texts[j]}

    def mask(self, skip: list[str], exclude: list[str], dirs: list[str] | None = None):
        """True for chunks of skipped or excluded files, and of files outside dirs (when given)."""
        import numpy as np
        dirs = [d.rstrip("/") + "/" for d in dirs or []]
        key = (tuple(skip), tuple(dirs))
        if key not in self._skip:
            if len(self._skip) > 32:
                self._skip.clear()
            bad = np.array([skipped(p, skip) or bool(dirs and not any(nfc(p).startswith(nfc(d)) for d in dirs))
                            for p in self.paths], dtype=bool)
            self._skip[key] = bad
        bad = self._skip[key]
        if exclude:
            bad = bad.copy()
            for p in exclude:
                i = self.by_path.get(nfc(p))
                if i is not None:
                    bad[i] = True
        return bad[self.pid] if len(self.pid) else np.zeros(0, bool)

    def nearest(self, qv, k: int, skip: list[str], exclude: list[str], dirs: list[str] | None = None) -> list[int]:
        import numpy as np
        if not len(self.pid):
            return []
        s = self.emb @ qv
        s[self.mask(skip, exclude, dirs)] = -9.0
        k = min(k, len(s))
        top = np.argpartition(-s, k - 1)[:k]
        return [int(j) for j in top[np.argsort(-s[top])] if s[j] > -9.0]

    def line_chunk(self, path: str, line: int, text: str) -> int | None:
        """The chunk holding this line of this file; of the windows of a long line, the one sharing the most
        words with the text found. None when that chunk does not hold most of the line's words: the file changed
        since the index was refreshed (its lines moved), so the line is sent as found, not a stale chunk."""
        p = self.by_path.get(nfc(path))
        if p is None:
            return None
        cands = [j for j in self.file_chunks.get(p, []) if self.lo[j] <= line <= self.hi[j]]
        if not cands:
            return None
        words = {w for w in re.findall(r"\w+", fold(text)) if len(w) > 2}

        def shared(j: int) -> int:
            return len(words & set(re.findall(r"\w+", fold(self.texts[j]))))
        best = max(cands, key=shared)
        return best if not words or shared(best) * 10 >= len(words) * 6 else None


def refresh(old, e5, dirs: list[str], batch: int | None = None):
    """A new Index over dirs: files with the same time and size keep their vectors; the rest are chunked and
    embedded. Returns (index, stats)."""
    import numpy as np
    t0 = time.monotonic()
    batch = batch or int(env("EMB_BATCH", "4"))
    files = files_for(dirs)
    keep, new = {}, []
    for p, mt, sz in files:
        i = old.by_path.get(p)
        if i is not None and old.manifest.get(p) == [mt, sz]:
            js = old.file_chunks.get(i, [])
            keep[p] = js
        else:
            new.extend((p, c) for c in chunk_file(p))
    vecs = np.zeros((len(new), DIM), np.float32)
    order = sorted(range(len(new)), key=lambda k: len(new[k][1][3]))     # less padding
    for b in range(0, len(order), batch):
        ks = order[b:b + batch]
        vecs[ks] = e5.embed([new[k][1][3] for k in ks])
    by_new: dict[str, list[int]] = {}
    for k, (p, _) in enumerate(new):
        by_new.setdefault(p, []).append(k)
    paths, pid, lo, hi, texts, rows, manifest = [], [], [], [], [], [], {}
    for p, mt, sz in files:
        if p in keep:
            src = [(int(old.lo[j]), int(old.hi[j]), old.texts[j], old.emb[j]) for j in keep[p]]
        elif p in by_new:
            src = [(new[k][1][0], new[k][1][1], new[k][1][2], vecs[k]) for k in by_new[p]]
        else:
            src = []
        manifest[p] = [mt, sz]
        if not src:
            continue
        i = len(paths)
        paths.append(p)
        for a, b2, t, v in src:
            pid.append(i)
            lo.append(a)
            hi.append(b2)
            texts.append(t)
            rows.append(v)
    emb = np.array(rows, np.float32).reshape(-1, DIM)
    idx = Index(paths, np.array(pid, np.int32), np.array(lo, np.int32), np.array(hi, np.int32), texts, emb,
                manifest)
    changed = len(new) > 0 or set(manifest) != set(old.manifest)
    return idx, {"files": len(paths), "chunks": len(texts), "embedded": len(new), "changed": changed,
                 "s": round(time.monotonic() - t0, 1)}


# ---------------------------------------------------------------- service

class State:
    def __init__(self, e5, index):
        self.e5, self.index = e5, index
        self.built = time.time()

    def answer(self, req: dict) -> dict:
        if req.get("ping"):
            ix = self.index
            return {"ok": 1, "files": len(ix.paths), "chunks": len(ix.texts), "built": int(self.built),
                    "rss_mb": rss_mb()}
        t0 = time.monotonic()
        ix = self.index                           # one index for the whole request (a refresh swaps it)
        q = str(req.get("q") or "").strip()
        k = max(1, min(int(req.get("k") or 50), 200))
        skip = [str(g) for g in req.get("skip") or []]
        exclude = [str(p) for p in req.get("exclude") or []]
        dirs = [str(d) for d in req.get("dirs") or []]
        sem = [ix.chunk(j) for j in ix.nearest(self.e5.query(q), k, skip, exclude, dirs)] if q else []
        bad = {nfc(p) for p in exclude}
        lines = []
        for item in req.get("lines") or []:
            try:
                path, line, text = str(item[0]), int(item[1]), str(item[2])
            except (IndexError, TypeError, ValueError):
                lines.append(None)
                continue
            j = None if nfc(path) in bad or skipped(path, skip) else ix.line_chunk(path, line, text)
            lines.append(ix.chunk(j) if j is not None else None)
        return {"sem": sem, "lines": lines, "ms": round((time.monotonic() - t0) * 1000, 1)}


class Handler(socketserver.StreamRequestHandler):
    def handle(self):
        for raw in self.rfile:
            if not raw.strip():
                continue
            try:
                out = self.server.state.answer(json.loads(raw))
            except Exception as ex:                # one bad request must not stop the service
                out = {"error": f"{type(ex).__name__}: {ex}"[:300]}
            self.wfile.write(json.dumps(out, ensure_ascii=False, separators=(",", ":")).encode("utf-8") + b"\n")
            self.wfile.flush()


def save(index) -> None:
    """Writes the index; a failure (a data folder this user cannot write) is logged, the service keeps it in
    memory and goes on."""
    try:
        index.save()
    except OSError as ex:
        log(f"could not write the index to {INDEX_DIR} ({ex}): kept in memory only; is the folder owned by this "
            "user?")


def refresher(state: State, dirs: list[str], every: float) -> None:
    while True:
        time.sleep(every)
        try:
            idx, st = refresh(state.index, state.e5, dirs)
            if st["changed"]:
                state.index, state.built = idx, time.time()     # one assignment: requests see old or new
                save(idx)
            log(f"refresh: {json.dumps(st)} rss {rss_mb()} MB")
        except Exception as ex:                    # keep serving the old index
            log(f"refresh failed: {type(ex).__name__}: {ex}")


def serve() -> int:
    dirs = roots()
    if not dirs:
        log("SEMANTIC_ROOTS is empty: nothing to index")
        return 2
    fetch_model()
    t0 = time.monotonic()
    e5 = E5()
    try:
        index = Index.load()
    except (OSError, ValueError, KeyError):
        index = Index.empty()
    log(f"loaded model and index ({len(index.texts)} chunks) in {time.monotonic() - t0:.1f}s, rss {rss_mb()} MB")
    state = State(e5, index)
    if not len(index.texts):                       # first start: build before serving
        index, st = refresh(index, e5, dirs)
        state.index = index
        save(index)
        log(f"built: {json.dumps(st)} rss {rss_mb()} MB")
    every = float(env("SEMANTIC_REFRESH_S", "300"))
    if every > 0:
        threading.Thread(target=refresher, args=(state, dirs, every), daemon=True).start()
    os.makedirs(os.path.dirname(SOCKET) or ".", exist_ok=True)
    tmp = SOCKET + ".new"
    for p in (tmp,):
        if os.path.exists(p):
            os.remove(p)
    class Server(socketserver.ThreadingMixIn, socketserver.UnixStreamServer):   # Linux / macOS only
        daemon_threads = True
    srv = Server(tmp, Handler)
    srv.state = state
    os.chmod(tmp, 0o660)
    os.replace(tmp, SOCKET)                        # the socket appears only when it answers
    log(f"listening on {SOCKET}, rss {rss_mb()} MB")
    try:
        srv.serve_forever()
    finally:
        try:
            os.remove(SOCKET)
        except OSError:
            pass
    return 0


def main(argv: list[str]) -> int:
    cmd = argv[1] if len(argv) > 1 else "serve"
    if cmd == "serve":
        return serve()
    if cmd == "fetch-model":
        fetch_model()
        return 0
    if cmd == "build":
        fetch_model()
        e5 = E5()
        try:
            old = Index.load()
        except (OSError, ValueError, KeyError):
            old = Index.empty()
        idx, st = refresh(old, e5, roots())
        idx.save()
        log(f"built: {json.dumps(st)} rss {rss_mb()} MB")
        return 0
    if cmd == "query" and len(argv) > 2:
        s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        s.connect(SOCKET)
        s.sendall(json.dumps({"q": argv[2], "k": 5}).encode() + b"\n")
        print(s.makefile("rb").readline().decode())
        return 0
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
