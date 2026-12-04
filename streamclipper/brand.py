"""Channel branding for finished clips: a round logo badge in the top-right corner.

  streamclipper brand LOGO.png IN.mp4 OUT.mp4     burn the badge (audio copied)

The badge is made once from your logo (circle crop, thin white ring, slight
transparency) and cached next to it as <logo>.badge.png. Top-right sits clear of
the title (top centre), the word captions (seam / bottom band) and the webcam band.
"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

SIZE = 132          # badge diameter in a 1080-wide frame
MARGIN = 36         # from the top and right edges
OPACITY = 0.92


def badge_path(logo: Path) -> Path:
    return logo.with_name(logo.stem + ".badge.png")


def make_badge(logo: Path, force=False) -> Path:
    logo = Path(logo)
    badge = badge_path(logo)
    if badge.exists() and not force:
        return badge
    from PIL import Image, ImageDraw
    big = SIZE * 4  # draw large, downscale for smooth edges
    img = Image.open(logo).convert("RGBA")
    w, h = img.size
    s = int(min(w, h) * 0.86)                     # trim the empty border a little
    img = img.crop(((w - s) // 2, (h - s) // 2, (w + s) // 2, (h + s) // 2))
    img = img.resize((big, big), Image.LANCZOS)
    mask = Image.new("L", (big, big), 0)
    ImageDraw.Draw(mask).ellipse((0, 0, big - 1, big - 1), fill=int(255 * OPACITY))
    out = Image.new("RGBA", (big, big), (0, 0, 0, 0))
    out.paste(img, (0, 0), mask)
    ring = int(big * 0.035)
    ImageDraw.Draw(out).ellipse((ring // 2, ring // 2, big - 1 - ring // 2, big - 1 - ring // 2),
                                outline=(255, 255, 255, 235), width=ring)
    out.resize((SIZE, SIZE), Image.LANCZOS).save(badge)
    return badge


def badge_filter(margin=MARGIN) -> str:
    """ffmpeg filtergraph: normalise to 1080x1920, then overlay input 1 top-right."""
    return (f"[0:v]scale=1080:1920:force_original_aspect_ratio=decrease,"
            f"pad=1080:1920:(ow-iw)/2:(oh-ih)/2,setsar=1[v];"
            f"[v][1:v]overlay=x=W-w-{margin}:y={margin}:format=auto")


def brand_video(src, dst, logo):
    """Burn the badge into src -> dst (all clips are 9:16, normalised to 1080x1920)."""
    badge = make_badge(Path(logo))
    src, dst = Path(src), Path(dst)
    tmp = dst.with_name(dst.stem + ".branding.mp4")
    cmd = ["ffmpeg", "-y", "-v", "error", "-i", str(src), "-i", str(badge),
           "-filter_complex", badge_filter(),
           "-map", "0:a?", "-c:v", "libx264", "-preset", "medium", "-crf", "19", "-pix_fmt", "yuv420p",
           "-c:a", "copy", "-movflags", "+faststart", str(tmp)]
    subprocess.run(cmd, check=True)
    tmp.replace(dst)
    return dst


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if len(argv) != 3 or argv[0] in ("-h", "--help"):
        sys.exit(__doc__)
    brand_video(argv[1], argv[2], logo=argv[0])


if __name__ == "__main__":
    main()
