"""Burn word-timed captions into a vertical clip, with optional AI commentary.

Two modes:

  Commentary (Kokoro voice over game audio):
    streamclipper subs IN.mp4 SCRIPT.txt OUT.mp4 [--voice am_adam] [--speed 1.05]

  Speech (captions from the original speech, for streamer clips):
    streamclipper subs IN.mp4 OUT.mp4 --speech [--whisper-model large-v3-turbo] [--lang en]

Steps (commentary):
  1. Kokoro reads SCRIPT.txt -> narration.wav, keeping per-word timestamps.
  2. Words are grouped into short caption chunks -> captions.ass.
  3. ffmpeg: crop/scale to 1080x1920 if needed, duck the game audio under the
     voice, normalise loudness to -14 LUFS, burn the captions, H.264 output.

Steps (speech):
  1. faster-whisper transcribes the clip's own audio with word timestamps.
  2. Same caption chunks -> captions.ass.
  3. ffmpeg: crop/scale, normalise the original audio to -14 LUFS, burn captions.
"""
import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

SR = 24000
# Caption font folder (needs Anton, OFL): $CAPTION_FONT_DIR, else <workspace>/openshorts/fonts.
FONT_DIR = Path(os.environ.get("CAPTION_FONT_DIR")
                or Path(os.environ.get("STREAMCLIPPER_HOME") or Path.cwd()) / "openshorts" / "fonts")
FONT_NAME = "Anton"

# Kokoro's phonemizer needs to find espeak-ng's DLL on Windows.
_ESPEAK_DLL = Path(os.environ.get("ESPEAK_DLL", r"C:\Program Files\eSpeak NG\libespeak-ng.dll"))
if _ESPEAK_DLL.exists():
    os.environ.setdefault("PHONEMIZER_ESPEAK_LIBRARY", str(_ESPEAK_DLL))
    os.environ.setdefault("PHONEMIZER_ESPEAK_PATH", str(_ESPEAK_DLL.parent / "espeak-ng.exe"))


# ---------------------------------------------------------------- word timings

def tts(text: str, voice: str, speed: float, wav_path: Path):
    import numpy as np
    import soundfile as sf
    from kokoro import KPipeline

    pipe = KPipeline(lang_code="a")  # American English
    audio_parts, words, offset = [], [], 0.0
    for res in pipe(text, voice=voice, speed=speed, split_pattern=r"\n+"):
        audio = res.audio.numpy() if hasattr(res.audio, "numpy") else np.asarray(res.audio)
        for t in res.tokens or []:
            if t.start_ts is None or t.end_ts is None:
                continue
            w = (t.text or "").strip()
            if not w or all(not c.isalnum() for c in w):
                # punctuation: attach to previous word
                if words and w:
                    words[-1]["w"] += w
                continue
            words.append({"w": w, "s": offset + t.start_ts, "e": offset + t.end_ts})
        audio_parts.append(audio)
        gap = np.zeros(int(0.25 * SR), dtype=audio.dtype)  # short pause between lines
        audio_parts.append(gap)
        offset += (len(audio) + len(gap)) / SR
    sf.write(wav_path, np.concatenate(audio_parts), SR)
    return words, offset


def transcribe_words(clip: Path, model_name: str, lang: str | None):
    """Word timestamps from the clip's own audio (faster-whisper)."""
    from faster_whisper import WhisperModel

    try:
        model = WhisperModel(model_name, device="cuda", compute_type="float16")
    except Exception as e:  # no CUDA / out of VRAM: CPU is slower but works
        print(f"whisper on CUDA failed ({e}); falling back to CPU", file=sys.stderr)
        model = WhisperModel(model_name, device="cpu", compute_type="int8")
    segments, info = model.transcribe(
        str(clip), language=lang, word_timestamps=True, vad_filter=True,
        condition_on_previous_text=False)
    words = []
    for seg in segments:
        for wd in seg.words or []:
            w = (wd.word or "").strip()
            if not w:
                continue
            if all(not c.isalnum() for c in w):
                if words:
                    words[-1]["w"] += w
                continue
            words.append({"w": w, "s": float(wd.start), "e": float(wd.end)})
    return words, info.language


# ---------------------------------------------------------------- captions

def ass_time(t: float) -> str:
    cs = int(round(max(t, 0) * 100))
    h, cs = divmod(cs, 360000)
    m, cs = divmod(cs, 6000)
    s, cs = divmod(cs, 100)
    return f"{h}:{m:02d}:{s:02d}.{cs:02d}"


def ass_clean(txt: str) -> str:
    # Strip anything ASS would read as an override tag or line break.
    return txt.replace("{", "").replace("}", "").replace("\\", "")


def build_ass(words, ass_path: Path, max_words=3, max_gap=0.8):
    header = f"""[Script Info]
ScriptType: v4.00+
PlayResX: 1080
PlayResY: 1920
WrapStyle: 2

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Cap,{FONT_NAME},96,&H00FFFFFF,&H0000FFFF,&H00000000,&H64000000,0,0,0,0,100,100,1,0,1,7,3,2,80,80,560,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    lines = []
    chunk = []
    for w in words:
        # A pause in real speech also starts a new caption.
        if chunk and w["s"] - chunk[-1]["e"] > max_gap:
            lines.append(chunk)
            chunk = []
        chunk.append(w)
        ends_sentence = w["w"][-1:] in ".!?,"
        if len(chunk) >= max_words or ends_sentence:
            lines.append(chunk)
            chunk = []
    if chunk:
        lines.append(chunk)

    events = []
    for i, ch in enumerate(lines):
        end = lines[i + 1][0]["s"] if i + 1 < len(lines) else ch[-1]["e"] + 0.3
        end = min(end, ch[-1]["e"] + 0.6)
        # highlight the word being spoken (yellow), others white
        for j, w in enumerate(ch):
            ws = w["s"]
            we = ch[j + 1]["s"] if j + 1 < len(ch) else end
            if we <= ws:
                continue
            parts = []
            for k, x in enumerate(ch):
                txt = ass_clean(x["w"].upper())
                parts.append(("{\\c&H00FFFF&}" + txt + "{\\c&HFFFFFF&}") if k == j else txt)
            events.append(
                f"Dialogue: 0,{ass_time(ws)},{ass_time(we)},Cap,,0,0,0,,"
                "{\\fad(40,0)}" + " ".join(parts)
            )
    ass_path.write_text(header + "\n".join(events) + "\n", encoding="utf-8")
    return len(lines)


# ---------------------------------------------------------------- ffmpeg

def probe(path: Path):
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
         "stream=width,height:format=duration", "-of", "json", str(path)],
        capture_output=True, text=True, check=True).stdout
    j = json.loads(out)
    st = j["streams"][0]
    has_audio = subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", "a", "-show_entries",
         "stream=index", "-of", "csv=p=0", str(path)],
        capture_output=True, text=True).stdout.strip() != ""
    return st["width"], st["height"], float(j["format"]["duration"]), has_audio


def ff_path(p: Path) -> str:
    """Quote a Windows path for an ffmpeg filter option (D:\\a b -> 'D\\:/a b')."""
    s = str(Path(p).resolve()).replace("\\", "/").replace(":", "\\:").replace("'", "\\'")
    return f"'{s}'"


def render(clip: Path, wav: Path | None, ass: Path, out: Path, vdur: float,
           has_audio: bool, w: int, h: int):
    # Vertical frame: centre-crop to 9:16 if the clip is not already vertical.
    if w * 16 == h * 9:
        vf = "scale=1080:1920"
    else:
        vf = "crop='min(iw,ih*9/16)':'min(ih,iw*16/9)',scale=1080:1920"
    vf += f",ass=filename={ff_path(ass)}:fontsdir={ff_path(FONT_DIR)}"
    length = min(vdur, 60.0)  # keep the whole clip, Shorts cap at 60s
    loud = "loudnorm=I=-14:TP=-1.5:LRA=11"
    inputs = ["-i", str(clip)]
    if wav is None:  # speech mode: the clip's own audio only
        if not has_audio:
            sys.exit("speech mode needs a clip with audio")
        af = f"[0:a]aresample=48000,{loud}[aout]"
    else:
        inputs += ["-i", str(wav)]
        if has_audio:
            af = (
                "[0:a]aresample=48000,volume=0.9[game];"
                "[1:a]aresample=48000,apad,asplit=2[vo][vokey];"
                "[game][vokey]sidechaincompress=threshold=0.03:ratio=8:attack=20:release=400[ducked];"
                f"[ducked][vo]amix=inputs=2:duration=first:normalize=0,{loud}[aout]"
            )
        else:
            af = f"[1:a]aresample=48000,apad,{loud}[aout]"
    cmd = [
        "ffmpeg", "-y", "-loglevel", "error", *inputs,
        "-filter_complex", f"[0:v]{vf}[vout];{af}",
        "-map", "[vout]", "-map", "[aout]", "-t", f"{length:.2f}",
        "-c:v", "libx264", "-preset", "medium", "-crf", "21", "-maxrate", "6M", "-bufsize", "12M",
        "-pix_fmt", "yuv420p", "-r", "30", "-c:a", "aac", "-b:a", "160k",
        "-movflags", "+faststart", str(out),
    ]
    subprocess.run(cmd, check=True)


# ---------------------------------------------------------------- main

def main(argv=None):
    ap = argparse.ArgumentParser(prog="streamclipper subs", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("paths", nargs="+", type=Path,
                    help="IN SCRIPT OUT (commentary) or IN OUT (--speech)")
    ap.add_argument("--speech", action="store_true",
                    help="caption the clip's original speech with Whisper instead of adding a voice")
    ap.add_argument("--voice", default="am_adam")
    ap.add_argument("--speed", type=float, default=1.05)
    ap.add_argument("--whisper-model", default=os.environ.get("WHISPER_MODEL", "large-v3-turbo"))
    ap.add_argument("--lang", default=None, help="speech language code (default: auto-detect)")
    ap.add_argument("--max-words", type=int, default=3, help="words per caption line")
    a = ap.parse_args(argv)

    if a.speech:
        if len(a.paths) != 2:
            ap.error("--speech takes IN OUT")
        clip, out = a.paths
        script = None
    else:
        if len(a.paths) != 3:
            ap.error("commentary mode takes IN SCRIPT OUT (or add --speech for IN OUT)")
        clip, script, out = a.paths

    out.parent.mkdir(parents=True, exist_ok=True)
    work = out.with_suffix("")
    ass = work.with_suffix(".captions.ass")
    w, h, vdur, has_audio = probe(clip)
    info = {"out": str(out), "clip_s": round(vdur, 1), "game_audio": has_audio}

    if a.speech:
        words, lang = transcribe_words(clip, a.whisper_model, a.lang)
        if not words:
            sys.exit("Whisper found no speech; nothing to caption.")
        wav = None
        info.update(mode="speech", language=lang)
    else:
        text = script.read_text(encoding="utf-8").strip()
        wav = work.with_suffix(".narration.wav")
        words, dur = tts(text, a.voice, a.speed, wav)
        if not words:
            sys.exit("Kokoro returned no word timings; cannot build captions.")
        if dur > vdur:
            print(f"warning: narration {dur:.1f}s is longer than the clip {vdur:.1f}s; it will be cut off")
        info.update(mode="commentary", narration_s=round(dur, 1))

    n = build_ass(words, ass, max_words=a.max_words)
    render(clip, wav, ass, out, vdur, has_audio, w, h)
    info.update(words=len(words), caption_lines=n)
    print(json.dumps(info))


if __name__ == "__main__":
    main()
