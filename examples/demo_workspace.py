"""Build a demo workspace with synthetic clips, to try streamclipper without a live stream.

  python examples/demo_workspace.py DEMO_DIR [--clips 4] [--logo docs/images/avatar.png]

Writes DEMO_DIR/openshorts/output/live/pixelpilot/<session>/chunk_001/ with vertical
clips made by ffmpeg test sources (game band on top, "webcam" band below, burned
word captions) and an OpenShorts-style *_metadata.json, plus a streamclipper.toml
for a fictional channel. No real footage is used. Then:

  cd DEMO_DIR
  streamclipper queue collect
  streamclipper queue plan --count 3 --every 2 --start "2026-11-18 09:00"
  streamclipper queue list
"""
from __future__ import annotations

import argparse
import json
import shutil
import subprocess
from pathlib import Path

from streamclipper import captions

CLIPS = [
    ("He jumped the drawbridge on a scooter", "Did he really make that jump?",
     "Scooter vs drawbridge, who wins? #stunt", "Cleanest drawbridge jump you'll see today", 96,
     "no way he made that jump"),
    ("Five-star chase ends in the canal", "Five stars... into the canal?!",
     "Five stars and zero brakes #chase", "This chase ended exactly how you'd expect", 92,
     "five stars and no brakes"),
    ("The heist went wrong in ten seconds", "Ten seconds. That's all it took.",
     "Fastest failed heist ever #heist", "Ten seconds from plan to panic", 88,
     "okay that went wrong fast"),
    ("He parked a jet on the beach", "Who parks a jet on the beach?",
     "Beach parking, jet edition #funny", "Valet would never", 81,
     "parking like a pro"),
]
PALETTES = [("0xff7a59", "0x7c3aed"), ("0x22d3ee", "0x1e3a8a"), ("0xfacc15", "0xdb2777"),
            ("0x34d399", "0x0f766e")]


def webcam_png(path: Path):
    """A flat 'streamer' silhouette on a dark webcam background (1080x614)."""
    from PIL import Image, ImageDraw
    img = Image.new("RGB", (1080, 614), (17, 24, 39))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle((330, 330, 750, 700), radius=150, fill=(55, 65, 81))   # shoulders
    d.ellipse((440, 110, 640, 330), fill=(75, 85, 99))                         # head
    d.rounded_rectangle((420, 150, 470, 260), radius=20, fill=(31, 41, 55))   # headset
    d.rounded_rectangle((610, 150, 660, 260), radius=20, fill=(31, 41, 55))
    d.arc((430, 90, 650, 300), 200, 340, fill=(31, 41, 55), width=18)
    d.rectangle((0, 0, 1080, 8), fill=(255, 255, 255))
    img.save(path)


def make_clip(out: Path, palette, words_text: str, hook: str = "", seconds=6.0,
              font_dir: Path | None = None):
    """A 1080x1920 vertical clip: animated 'game' band, 'webcam' band, hook title, captions."""
    raw = out.with_name(out.stem + ".raw.mp4")
    cam = out.with_name(out.stem + ".cam.png")
    webcam_png(cam)
    c0, c1 = palette
    title = ""
    font = font_dir / "Anton-Regular.ttf" if font_dir else None
    if hook and font and font.exists():
        # OpenShorts burns the Gemini hook at the top for the first seconds; imitate it here.
        txt = out.with_name(out.stem + ".hook.txt")
        txt.write_text(hook, encoding="utf-8")
        title = (f",drawtext=fontfile={captions.ff_path(font)}:textfile={captions.ff_path(txt)}:"
                 "fontsize=64:fontcolor=black:box=1:boxcolor=white:boxborderw=26:"
                 "x=(w-text_w)/2:y=150:enable='lt(t,4.5)'")
    vf = (f"gradients=s=1080x1306:c0={c0}:c1={c1}:speed=0.02:d={seconds}:r=30{title}[game];"
          "[1:v]loop=-1:1,trim=duration=" + str(seconds) + ",fps=30,format=yuv420p[cam];"
          "[game][cam]vstack=inputs=2[v]")
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", f"sine=f=220:d={seconds}",
                    "-i", str(cam),
                    "-filter_complex", vf, "-map", "[v]", "-map", "0:a", "-t", str(seconds),
                    "-c:v", "libx264", "-preset", "veryfast", "-pix_fmt", "yuv420p", "-c:a", "aac",
                    str(raw)], check=True)
    # Word timings as Whisper would give them, then the real caption renderer.
    words, t = [], 0.6
    for w in words_text.split():
        words.append({"w": w, "s": t, "e": t + 0.38})
        t += 0.42
    ass = out.with_suffix(".captions.ass")
    captions.build_ass(words, ass)
    if font_dir:
        captions.FONT_DIR = font_dir
    captions.render(raw, None, ass, out, seconds, True, 1080, 1920)
    for f in (raw, ass, cam, out.with_name(out.stem + ".hook.txt")):
        f.unlink(missing_ok=True)


TOML = '''[channel]
name = "Demo Clips"
{logo}
[channel.footers]
youtube = "New clips every day. Subscribe for more!"
instagram = "Follow @democlips for daily clips"
facebook = "Follow Demo Clips for daily clips"

[streamers.pixelpilot]
name = "PixelPilot"
tag = "#PixelPilot"
handles = {{ youtube = "@PixelPilot", tiktok = "@pixelpilot", instagram = "@pixelpilot", facebook = "PixelPilot", x = "@PixelPilotTV" }}
'''


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("dir", type=Path)
    ap.add_argument("--clips", type=int, default=4, choices=range(1, len(CLIPS) + 1))
    ap.add_argument("--logo", type=Path, help="PNG logo for the badge (optional)")
    ap.add_argument("--font-dir", type=Path, help="folder with Anton-Regular.ttf for the captions")
    a = ap.parse_args(argv)

    job = a.dir / "openshorts" / "output" / "live" / "pixelpilot" / "20261118_0911" / "chunk_001"
    job.mkdir(parents=True, exist_ok=True)
    shorts = []
    for i, (title, hook, tiktok, insta, score, said) in enumerate(CLIPS[:a.clips], start=1):
        make_clip(job / f"subtitled_chunk_001_clip_{i}.mp4", PALETTES[i - 1], said, hook,
                  font_dir=a.font_dir)
        shorts.append({"start": 60.0 * i, "end": 60.0 * i + 28.5, "predicted_score": score,
                       "video_title_for_youtube_short": title, "viral_hook_text": hook,
                       "video_description_for_tiktok": tiktok,
                       "video_description_for_instagram": insta})
        print(f"clip {i}: {title}")
    (job / "chunk_001_metadata.json").write_text(json.dumps({"shorts": shorts}, indent=2), encoding="utf-8")
    logo_line = ""
    if a.logo:
        shutil.copy2(a.logo, a.dir / "logo.png")
        logo_line = 'logo = "logo.png"\n'
    (a.dir / "streamclipper.toml").write_text(TOML.format(logo=logo_line), encoding="utf-8")
    print(f"demo workspace ready: {a.dir}")


if __name__ == "__main__":
    main()
