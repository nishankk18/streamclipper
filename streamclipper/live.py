"""Clip live streams while they are still running.

Records one or more Twitch / Kick / YouTube live streams with streamlink, cuts
each into overlapping chunks, and sends every finished chunk to OpenShorts (the
Docker backend). Clips land in openshorts/output/live/<channel>/<session>/chunk_NNN/
while the streams are still going.

Usage:
  streamclipper live <url> [<url> ...] [--chunk-minutes 20] [--overlap-minutes 1]
                  [--wait] [--parallel 2] [--quality 1080p60,1080p,best] [--keep-source]
                  [--layout gameplay|screencast|split|auto|none] [--no-title]

  Several URLs record side by side (one recorder per channel). All channels
  share one clipping queue, and at most --parallel chunks are clipped at the
  same time, so five streams don't run five OpenShorts jobs on the GPU at once.

  --layout    vertical layout for the clips. "gameplay" puts the game on top and
              the streamer's webcam below (Gemini finds the webcam box; clips
              without a webcam keep the normal layouts).

  --wait      if a channel is offline (or goes offline), keep checking every
              minute and start recording when it comes back. Stop with Ctrl+C.

How it works:
  streamlink -> ffmpeg segment muxer writes 1-minute .ts pieces (no re-encode).
  Every N pieces become one chunk (.mp4, stream copy). Consecutive chunks share
  --overlap-minutes of footage so a moment on a boundary is in one of them whole.
  Worker threads run OpenShorts on the chunks while recording continues. Pieces
  are deleted once no later chunk needs them; the chunk .mp4 is deleted after
  OpenShorts finishes unless --keep-source.
"""
import argparse
import copy
import os
import queue
import re
import shutil
import signal
import subprocess
import sys
import threading
import time
from datetime import datetime
from pathlib import Path

from . import config as _config

CONTAINER = os.environ.get("OPENSHORTS_CONTAINER", "openshorts-backend")
OUTPUT_ROOT = None    # <workspace>/openshorts/output, mounted at /app/output in the container
HERE = None           # the workspace folder (set in main)

# --layout -> env for the OpenShorts job (same switches as app.py:layout_env).
LAYOUT_ENV = {
    "gameplay": {"GAMEPLAY_LAYOUT": "1"},
    "screencast": {"SCREENCAST_LAYOUT": "1"},
    "split": {"SPLIT_LAYOUT": "1", "SPEAKER_SIGNAL": "1"},
    "auto": {"AUTO_LAYOUT": "1"},
    "none": {},
}


def find_streamlink():
    """streamlink on PATH, else next to this Python (a venv that wasn't activated)."""
    exe = shutil.which("streamlink")
    if exe:
        return exe
    for name in ("streamlink.exe", "streamlink"):
        p = Path(sys.executable).parent / name
        if p.exists():
            return str(p)
    return "streamlink"


STREAMLINK = find_streamlink()

STOP = threading.Event()          # Ctrl+C: every recorder finishes its current piece
_print_lock = threading.Lock()


def log(msg, who=None):
    tag = f"[{who}] " if who else ""
    with _print_lock:
        print(f"[{datetime.now():%H:%M:%S}] {tag}{msg}", flush=True)


def find_ffmpeg():
    exe = shutil.which("ffmpeg")
    if exe:
        return exe
    # winget installs ffmpeg here; a shell opened before the install has no PATH entry.
    base = Path(os.environ.get("LOCALAPPDATA", "")) / "Microsoft" / "WinGet" / "Packages"
    for p in base.glob("Gyan.FFmpeg_*/ffmpeg-*/bin/ffmpeg.exe"):
        return str(p)
    sys.exit("ffmpeg not found: install it and put it on PATH")


FFMPEG = None   # resolved in main(), so importing this module never exits


def channel_name(url):
    m = re.search(r"(?:twitch\.tv|kick\.com)/([^/?#]+)", url)
    if m:
        return m.group(1).lower()
    m = re.search(r"youtube\.com/(@[^/?#]+)", url)
    if m:
        return m.group(1).lower()
    return re.sub(r"[^a-z0-9]+", "_", url.lower()).strip("_")[-40:]


def normalise_url(url):
    """Accept a bare channel name as a Twitch channel."""
    if "://" not in url and "/" not in url and "." not in url:
        return f"https://www.twitch.tv/{url}"
    return url


def is_live(url, quality):
    r = subprocess.run([STREAMLINK, "--stream-url", url, quality],
                       capture_output=True, text=True)
    return r.returncode == 0 and r.stdout.strip().startswith("http")


def backend_running():
    r = subprocess.run(["docker", "inspect", "-f", "{{.State.Running}}", CONTAINER],
                       capture_output=True, text=True)
    return r.stdout.strip() == "true"


def wait_or_stop(seconds):
    """Sleep, waking early on Ctrl+C. True when stopping."""
    return STOP.wait(seconds)


# ----------------------------------------------------------------- OpenShorts

class ClipWorker(threading.Thread):
    """Runs OpenShorts on finished chunks from the shared queue, one at a time.
    Start several to clip several chunks in parallel (--parallel)."""

    def __init__(self, q, keep_source, layout="none", title=True):
        super().__init__(daemon=True)
        self.q = q
        self.keep_source = keep_source
        env = dict(LAYOUT_ENV.get(layout, {}))
        if title:
            # The title (hook text) Gemini writes for each clip, burned in at the
            # top for its first seconds, as the dashboard does. Style and length
            # come from openshorts/.env (AUTO_HOOK_STYLE, AUTO_HOOK_SECONDS).
            env["AUTO_HOOK"] = "1"
        self.env_args = [a for k, v in env.items() for a in ("-e", f"{k}={v}")]

    def run(self):
        while True:
            item = self.q.get()
            if item is None:
                self.q.task_done()
                break
            who, chunk = item
            try:
                self.process(who, chunk)
            except Exception as e:  # keep recording whatever happens to one chunk
                log(f"clip job failed for {chunk.name}: {e}", who)
            finally:
                self.q.task_done()

    def process(self, who, chunk: Path):
        out_dir = chunk.with_suffix("")
        out_dir.mkdir(exist_ok=True)
        rel_in = chunk.relative_to(OUTPUT_ROOT).as_posix()
        rel_out = out_dir.relative_to(OUTPUT_ROOT).as_posix()
        log(f"OpenShorts: {chunk.name} -> {rel_out}/  ({self.q.qsize()} waiting)", who)
        t0 = time.time()
        with open(out_dir / "run.log", "w", encoding="utf-8", errors="replace") as fh:
            r = subprocess.run(
                ["docker", "exec", "-w", "/app", *self.env_args, CONTAINER, "python", "main.py",
                 "-i", f"output/{rel_in}", "-o", f"output/{rel_out}"],
                stdout=fh, stderr=subprocess.STDOUT)
        clips = sorted(out_dir.glob("subtitled_*.mp4")) or sorted(out_dir.glob("*_clip_*.mp4"))
        log(f"OpenShorts: {chunk.name} done in {time.time() - t0:.0f}s, exit {r.returncode}, "
            f"{len(clips)} clip(s)", who)
        if r.returncode == 0 and not self.keep_source:
            chunk.unlink(missing_ok=True)


# ----------------------------------------------------------------- recording

class Session:
    def __init__(self, url, args, clip_q):
        self.url = url
        self.who = channel_name(url)
        self.args = args
        self.clip_q = clip_q
        stamp = datetime.now().strftime("%Y%m%d_%H%M")
        self.dir = OUTPUT_ROOT / "live" / self.who / stamp
        self.seg_dir = self.dir / "segments"
        self.seg_dir.mkdir(parents=True, exist_ok=True)
        self.seg_s = args.segment_seconds
        self.chunk_segs = max(2, round(args.chunk_minutes * 60 / self.seg_s))
        self.overlap_segs = min(self.chunk_segs - 1, round(args.overlap_minutes * 60 / self.seg_s))
        self.next_start = 0       # first segment index of the next chunk
        self.chunk_no = 0
        self.procs = []

    def segments(self):
        return sorted(self.seg_dir.glob("seg_*.ts"))

    def seg_index(self, p):
        return int(p.stem.split("_")[1])

    def record(self):
        """Record until the stream ends (or Ctrl+C). Cuts chunks as segments complete."""
        sl = subprocess.Popen(
            [STREAMLINK, "--stdout", "--retry-open", "3", "--hls-live-edge", "3",
             self.url, self.args.quality],
            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        ff = subprocess.Popen(
            [FFMPEG, "-hide_banner", "-loglevel", "error", "-i", "pipe:0",
             "-map", "0:v:0", "-map", "0:a:0?", "-c", "copy",
             "-f", "segment", "-segment_time", str(self.seg_s), "-reset_timestamps", "1",
             str(self.seg_dir / "seg_%05d.ts")],
            stdin=sl.stdout, stderr=subprocess.PIPE)
        sl.stdout.close()  # ffmpeg owns the pipe now
        self.procs = [sl, ff]
        log(f"recording -> {self.dir} "
            f"(chunks of {self.chunk_segs * self.seg_s / 60:g} min, "
            f"{self.overlap_segs * self.seg_s / 60:g} min overlap)", self.who)
        t_end = time.time() + self.args.max_minutes * 60 if self.args.max_minutes else None
        try:
            while ff.poll() is None and not STOP.is_set():
                self.cut_ready(final=False)
                if t_end and time.time() >= t_end:
                    log(f"--max-minutes {self.args.max_minutes:g} reached, stopping", self.who)
                    self.args.wait = False
                    break
                time.sleep(5)
        finally:
            for p in self.procs:
                if p.poll() is None:
                    p.terminate()
            for p in self.procs:
                try:
                    p.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    p.kill()
        err = (ff.stderr.read() or b"").decode(errors="replace").strip()
        if err and not STOP.is_set():
            log(f"ffmpeg: {err.splitlines()[-1]}", self.who)
        log("stopped" if STOP.is_set() else "stream ended or dropped", self.who)
        self.cut_ready(final=True)

    def cut_ready(self, final):
        segs = self.segments()
        # While recording, the newest segment is still being written.
        done = segs if final else segs[:-1]
        avail = [s for s in done if self.seg_index(s) >= self.next_start]
        while len(avail) >= self.chunk_segs:
            self.make_chunk(avail[:self.chunk_segs])
            avail = [s for s in done if self.seg_index(s) >= self.next_start]
        if final and avail:
            new = [s for s in avail if self.seg_index(s) >= self.next_start + self.overlap_segs] \
                if self.chunk_no else avail
            if len(avail) * self.seg_s >= self.args.min_final_minutes * 60 and new:
                self.make_chunk(avail)
            elif new:
                log(f"last {len(new) * self.seg_s / 60:g} min too short for a chunk, skipped", self.who)
            for s in avail:
                s.unlink(missing_ok=True)

    def make_chunk(self, segs):
        self.chunk_no += 1
        chunk = self.dir / f"chunk_{self.chunk_no:03d}.mp4"
        lst = self.dir / f"chunk_{self.chunk_no:03d}.txt"
        lst.write_text("".join(f"file '{s.as_posix()}'\n" for s in segs), encoding="utf-8")
        r = subprocess.run(
            [FFMPEG, "-hide_banner", "-loglevel", "error", "-y", "-f", "concat", "-safe", "0",
             "-i", str(lst), "-c", "copy", "-bsf:a", "aac_adtstoasc", "-movflags", "+faststart",
             str(chunk)], capture_output=True, text=True)
        lst.unlink(missing_ok=True)
        first, last = self.seg_index(segs[0]), self.seg_index(segs[-1])
        if r.returncode != 0:
            log(f"chunk {self.chunk_no} failed to build: {r.stderr.strip()[-300:]}", self.who)
        else:
            log(f"chunk {self.chunk_no}: segments {first}-{last} "
                f"(~{len(segs) * self.seg_s / 60:g} min) queued for OpenShorts", self.who)
            self.clip_q.put((self.who, chunk))
        self.next_start = last + 1 - self.overlap_segs
        for s in segs:  # pieces no later chunk will use
            if self.seg_index(s) < self.next_start:
                s.unlink(missing_ok=True)


def watch_channel(url, args, clip_q):
    """Record one channel; with --wait keep watching it until Ctrl+C."""
    who = channel_name(url)
    while not STOP.is_set():
        try:
            live = is_live(url, args.quality)
        except Exception as e:
            log(f"live check failed ({e})", who)
            live = False
        if live:
            try:
                Session(url, args, clip_q).record()
            except Exception as e:
                log(f"recording failed ({e})", who)
        elif not args.wait:
            log("not live (use --wait to wait for it)", who)
            return
        if not args.wait or STOP.is_set():
            return
        log("offline; checking again in 60s", who)
        if wait_or_stop(60):
            return


def main(argv=None):
    global FFMPEG, OUTPUT_ROOT, HERE
    ap = argparse.ArgumentParser(prog="streamclipper live", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("urls", nargs="+", metavar="url",
                    help="channel URLs (or bare Twitch names), e.g. https://www.twitch.tv/<channel>")
    ap.add_argument("--chunk-minutes", type=float, default=20)
    ap.add_argument("--overlap-minutes", type=float, default=1)
    ap.add_argument("--segment-seconds", type=int, default=60, help=argparse.SUPPRESS)
    ap.add_argument("--min-final-minutes", type=float, default=3,
                    help="skip a leftover piece at stream end shorter than this")
    ap.add_argument("--quality", default="1080p60,1080p,720p60,720p,best")
    ap.add_argument("--wait", action="store_true", help="wait for channels to go live, and keep watching")
    ap.add_argument("--parallel", type=int, default=2,
                    help="clip at most this many chunks at the same time (GPU memory)")
    ap.add_argument("--keep-source", action="store_true", help="keep each chunk's .mp4 after clipping")
    ap.add_argument("--layout", choices=sorted(LAYOUT_ENV), default="none",
                    help="vertical layout for the clips (gameplay = game on top, webcam below)")
    ap.add_argument("--no-title", action="store_true",
                    help="don't burn the title (hook text) into the clips")
    ap.add_argument("--max-minutes", type=float, default=0, help="stop recording after this many minutes")
    a = ap.parse_args(argv)

    cfg = _config.load()
    HERE, OUTPUT_ROOT = cfg.home, cfg.output
    FFMPEG = find_ffmpeg()
    if not backend_running():
        sys.exit(f"OpenShorts backend ({CONTAINER}) is not running: start Docker, then "
                 "`docker compose up -d backend` in your openshorts folder")

    urls = list(dict.fromkeys(normalise_url(u) for u in a.urls))
    clip_q = queue.Queue()
    workers = [ClipWorker(clip_q, a.keep_source, a.layout, title=not a.no_title)
               for _ in range(max(1, a.parallel))]
    for w in workers:
        w.start()

    def on_sigint(*_):
        if STOP.is_set():
            os._exit(1)
        STOP.set()
        log("Ctrl+C: finishing current recordings; press again to quit immediately")

    signal.signal(signal.SIGINT, on_sigint)

    log(f"watching {len(urls)} channel(s): {', '.join(channel_name(u) for u in urls)}; "
        f"clipping {len(workers)} chunk(s) at a time")
    recorders = []
    for u in urls:
        # Each recorder gets its own copy of the options (--max-minutes flips .wait).
        t = threading.Thread(target=watch_channel, args=(u, copy.copy(a), clip_q), daemon=True)
        t.start()
        recorders.append(t)
    while any(t.is_alive() for t in recorders):
        for t in recorders:
            t.join(timeout=1)

    if clip_q.unfinished_tasks:
        log(f"waiting for OpenShorts to finish {clip_q.unfinished_tasks} chunk(s)...")
    clip_q.join()
    for _ in workers:
        clip_q.put(None)
    log("done")


if __name__ == "__main__":
    main()
