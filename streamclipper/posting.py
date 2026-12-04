"""Posting queue: finished clips -> captions and publish times for each platform.

Collects finished OpenShorts clips into posting/queue/ (copied, so OpenShorts'
daily cleanup can't delete them), writes a caption for each platform, and plans
publish times so a batch can be scheduled in each platform's own scheduler
(YouTube Studio, TikTok, Meta Business Suite for Facebook + Instagram, X).

  streamclipper queue collect                 copy new clips from openshorts/output
  streamclipper queue list [--all]            show the queue
  streamclipper queue plan --count 4 --every 2 [--min-score 85] [--start "2026-11-18 09:00"]
                                              give the best queued clips publish times
                                              and write posting/batch_<date>.md
  streamclipper queue mark <id> <platform...> record where a clip has been scheduled
                                              (youtube tiktok instagram facebook x threads)
  streamclipper queue skip <id>               never post this clip
  streamclipper queue brand [ids]             logo badge + credit + game title on unposted clips

Nothing here posts anything: it prepares files and a checklist.
Channel name, footers, hashtags and streamer credits come from streamclipper.toml.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import sys
from datetime import datetime, timedelta

from . import config as _config

PLATFORMS = ("youtube", "tiktok", "instagram", "facebook", "x", "threads")
# A clip counts as fully "scheduled" once it is on these (Facebook rides along with
# Instagram in Meta Business Suite; Threads is optional).
REQUIRED = ("youtube", "tiktok", "instagram", "x")
CREDIT = "🎥 {}"
_CAPTION_KEY = {"youtube": "description", "tiktok": "caption", "instagram": "caption",
                "facebook": "caption", "x": "text", "threads": "text"}
_LIMIT = {"youtube": 4900, "tiktok": 2000, "instagram": 2100, "facebook": 2100, "x": 270,
          "threads": 500}

_cfg: _config.Config | None = None


def cfg() -> _config.Config:
    global _cfg
    if _cfg is None:
        _cfg = _config.load()
    return _cfg


def set_config(c: _config.Config | None) -> None:
    global _cfg
    _cfg = c


def log(msg):
    print(msg, flush=True)


def _hashtags(text):
    return re.findall(r"#\w+", text or "")


# Old-game hashtags (#GTA5, #GTAV, #gta_5 ...) never go on GTA 6 posts; #GTAVI stays.
_OLD_GAME_TAG = re.compile(r"\s*#(?:GTA_?5|GTA_?V|GrandTheftAuto_?(?:5|V))(?![\w])", re.IGNORECASE)


def strip_old_game_tags(text):
    return _OLD_GAME_TAG.sub("", text or "")


def merge_tags(text, extra, limit=None):
    """Caption text plus the channel tags, without repeating a tag."""
    text = strip_old_game_tags(text).strip()
    have = {t.lower() for t in _hashtags(text)}
    add = [t for t in extra.split() if t.lower() not in have]
    out = (text + " " + " ".join(add)).strip()
    if limit and len(out) > limit:
        # Drop channel tags from the end until it fits, then hard-trim.
        while add and len(out) > limit:
            add.pop()
            out = (text + " " + " ".join(add)).strip()
        out = out[:limit]
    return out


def threads_text(caption):
    """Threads post: the caption sentence(s) without hashtags (Threads turns only one tag into a
    topic), plus one #GTA6 topic."""
    text = re.sub(r"\s*#\w+", "", strip_old_game_tags(caption or "").split("\n\n")[0]).strip()
    return (text + " #GTA6")[:_LIMIT["threads"]]


# Titles always say "GTA 6": old names become it, and a title without it gets it added.
_GTA_NAME = re.compile(r"(?<![#\w])(?:GTA[\s\-]?(?:VI|V|5)|Grand\s+Theft\s+Auto\s+(?:VI|V|5|6))(?!\w)",
                       re.IGNORECASE)


def gta6_title(title, limit=100):
    """'X in GTA VI #Shorts' -> 'X in GTA 6 #Shorts'; adds 'in GTA 6' when the game isn't named."""
    title = _GTA_NAME.sub("GTA 6", title)
    if re.search(r"\bGTA 6\b", title, re.IGNORECASE):
        return title[:limit]
    body, tag = (title[:-len("#Shorts")].rstrip(), " #Shorts") if title.endswith("#Shorts") else (title, "")
    body = body.rstrip(" .!?") + " in GTA 6"
    if len(body) + len(tag) > limit:
        body = "GTA 6: " + body[: limit - len(tag) - 7 - len(" in GTA 6")].rstrip()
    return (body + tag)[:limit]


def channel_of(source):
    """'live/<channel>/20261118_0911' -> '<channel>'; '' for non-live sources."""
    parts = (source or "").split("/")
    return parts[1].lower() if len(parts) >= 2 and parts[0] == "live" else ""


def add_credit(caps, source):
    """Put '🎥 @handle' on each platform's caption (once), just before the channel footer."""
    s = cfg().streamers.get(channel_of(source))
    if not s or not s.handles:
        return caps
    for plat, key in _CAPTION_KEY.items():
        c = caps.get(plat) or {}
        text = c.get(key) or ""
        # Threads usernames are the Instagram ones.
        handle = s.handles.get(plat) or s.handles.get("instagram") or s.name
        line = CREDIT.format(handle)
        if not text or line in text:
            continue
        if "\n\n" in text:                       # caption \n\n footer -> caption + credit \n\n footer
            head, foot = text.split("\n\n", 1)
            new = f"{head}\n{line}\n\n{foot}"
        else:
            new = f"{text}\n{line}" if plat != "x" else f"{text} {line}"
        c[key] = new[:_LIMIT[plat]]
        caps[plat] = c
    return caps


def streamer_tag(source):
    """Streamer hashtag for clips from live/<channel>/... ('#<channel>' if not configured)."""
    ch = channel_of(source)
    if not ch:
        return ""
    s = cfg().streamers.get(ch)
    return (s.tag if s and s.tag else "#" + ch)


def _with_footer(text, plat):
    foot = cfg().footers.get(plat)
    return f"{text}\n\n{foot}" if foot else text


def captions(short, extra=""):
    """Per-platform text from one OpenShorts clip's metadata; extra = more tags (streamer)."""
    tags = cfg().tags
    title = (short.get("video_title_for_youtube_short") or short.get("viral_hook_text")
             or "GTA moment").strip()
    tt = short.get("video_description_for_tiktok") or title
    ig = short.get("video_description_for_instagram") or tt
    hook = (short.get("viral_hook_text") or title).strip()
    yt_title = title if len(title) <= 90 else title[:87].rstrip() + "..."

    def t(plat):
        return (tags.get(plat, "") + " " + extra).strip()

    return {
        "youtube": {
            "title": gta6_title(f"{yt_title} #Shorts"[:100]),
            "description": merge_tags(_with_footer(ig, "youtube"), t("youtube"), 4900),
        },
        "tiktok": {"caption": merge_tags(_with_footer(tt, "tiktok"), t("tiktok"), 2000)},
        "instagram": {"caption": merge_tags(_with_footer(ig, "instagram"), t("instagram"), 2100)},
        "facebook": {"caption": merge_tags(_with_footer(ig, "facebook"), t("facebook"), 2100)},
        "x": {"text": merge_tags(hook, (extra + " " + tags.get("x", "")).strip(), 270)},
        "threads": {"text": threads_text(ig)},
    }


def final_clip(meta_dir, index):
    """The finished file for clip N: the newest subtitled/hooked render, else the raw clip."""
    pats = [f"subtitled_*_clip_{index}.mp4", f"hooked_*_clip_{index}.mp4", f"*_clip_{index}.mp4"]
    for pat in pats:
        hits = [p for p in meta_dir.glob(pat) if not p.name.startswith(("temp_", "wm_", "."))]
        if hits:
            return max(hits, key=lambda p: p.stat().st_mtime)
    return None


def _load(item_dir):
    return json.loads((item_dir / "post.json").read_text(encoding="utf-8"))


def _save(item_dir, data):
    (item_dir / "post.json").write_text(json.dumps(data, indent=2, ensure_ascii=False),
                                        encoding="utf-8")


def items():
    q = cfg().queue
    if not q.exists():
        return []
    out = []
    for d in sorted(q.iterdir()):
        if (d / "post.json").exists():
            out.append((d, _load(d)))
    return out


def cmd_collect(_args):
    c = cfg()
    c.queue.mkdir(parents=True, exist_ok=True)
    known = {data.get("source_key") for _d, data in items()}
    added = 0
    for meta in sorted(c.output.rglob("*_metadata.json")):
        try:
            m = json.loads(meta.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        for i, short in enumerate(m.get("shorts") or [], start=1):
            clip = final_clip(meta.parent, i)
            if not clip:
                continue
            key = f"{meta.parent.relative_to(c.output).as_posix()}#{i}"
            if key in known:
                continue
            item_id = datetime.now().strftime("%Y%m%d") + "-" + hashlib.sha1(key.encode()).hexdigest()[:6]
            d = c.queue / item_id
            d.mkdir(exist_ok=True)
            shutil.copy2(clip, d / "clip_raw.mp4")
            branded = brand_clip(d)
            source = meta.parent.relative_to(c.output).parts
            src = "/".join(source[:3]) if source and source[0] == "live" else source[0]
            _save(d, {
                "id": item_id,
                "source_key": key,
                "source": src,
                "added": datetime.now().isoformat(timespec="seconds"),
                "score": short.get("predicted_score"),
                "duration": round(float(short.get("end", 0)) - float(short.get("start", 0)), 1),
                "status": "queued",            # queued -> planned -> scheduled (or skipped)
                "publish_at": None,
                "scheduled_on": [],
                "captions": add_credit(captions(short, streamer_tag(src)), src),
                "branded": branded,
            })
            known.add(key)
            added += 1
            log(f"+ {item_id}  {short.get('video_title_for_youtube_short', '')[:70]}")
    log(f"{added} new clip(s) collected; {len(items())} in the queue.")


def brand_clip(d) -> bool:
    """clip_raw.mp4 -> clip.mp4 with the channel badge, or a plain copy when no logo is set."""
    raw = d / "clip_raw.mp4"
    if not raw.exists():
        (d / "clip.mp4").replace(raw)
    logo = cfg().logo
    if not logo:
        shutil.copy2(raw, d / "clip.mp4")
        return False
    from .brand import brand_video
    brand_video(raw, d / "clip.mp4", logo=logo)
    return True


def cmd_brand(args):
    """Badge + credit + 'GTA 6' title for queue items not posted anywhere yet."""
    if not cfg().logo:
        sys.exit("No logo set: add [channel] logo = \"path/to/logo.png\" to streamclipper.toml")
    done = 0
    for d, x in items():
        if args.ids and x["id"] not in args.ids:
            continue
        if not args.ids and (x["status"] != "planned" or x["scheduled_on"]):
            continue
        if x.get("branded") and not args.force:
            continue
        brand_clip(d)
        c = x["captions"]
        c["youtube"]["title"] = gta6_title(c["youtube"]["title"])
        add_credit(c, x.get("source", ""))
        x["branded"] = True
        _save(d, x)
        done += 1
        log(f"branded {x['id']}  {c['youtube']['title'][:70]}")
    log(f"{done} clip(s) branded.")


def cmd_list(args):
    rows = items()
    if not args.all:
        rows = [(d, x) for d, x in rows if x["status"] in ("queued", "planned")]
    for _d, x in sorted(rows, key=lambda r: (r[1]["publish_at"] or "9", -(r[1]["score"] or 0))):
        when = x["publish_at"] or "-"
        on = ",".join(x["scheduled_on"]) or "-"
        log(f"{x['id']}  {x['status']:<9} {when:<16} score={x['score']}  on={on}  "
            f"{x['captions']['youtube']['title'][:60]}")
    log(f"{len(rows)} item(s).")


def plan_times(n, every_hours, start=None, planned=(), now=None):
    """Publish times for n clips: from --start, else after the last planned slot, else next hour."""
    if start:
        t = datetime.strptime(start, "%Y-%m-%d %H:%M")
    elif planned:
        t = datetime.strptime(max(planned), "%Y-%m-%d %H:%M") + timedelta(hours=every_hours)
    else:
        t = ((now or datetime.now()) + timedelta(hours=1)).replace(minute=0, second=0, microsecond=0)
    return [t + timedelta(hours=every_hours * i) for i in range(n)]


def cmd_plan(args):
    c = cfg()
    queued = [(d, x) for d, x in items() if x["status"] == "queued"
              and (x["score"] or 0) > args.min_score]
    queued.sort(key=lambda r: -(r[1]["score"] or 0))
    pick = queued[:args.count]
    if not pick:
        sys.exit(f"No queued clip scores over {args.min_score}: run collect, or wait for more clips.")
    if len(pick) < args.count:
        log(f"Only {len(pick)} queued clip(s) score over {args.min_score}.")
    planned = [x["publish_at"] for _d, x in items() if x["status"] in ("planned", "scheduled")
               and x["publish_at"]]
    times = plan_times(len(pick), args.every, args.start, planned)
    lines = [f"# {c.channel_name}: posting batch ({datetime.now():%Y-%m-%d %H:%M})", "",
             f"{len(pick)} clip(s), one every {args.every} h. Schedule each on every "
             "platform at its time (your local time).", ""]
    for (d, x), t in zip(pick, times, strict=True):
        x["publish_at"] = t.strftime("%Y-%m-%d %H:%M")
        x["status"] = "planned"
        _save(d, x)
        cap = x["captions"]
        lines += [
            f"## {x['publish_at']}  ·  {x['id']}",
            f"File: `{(d / 'clip.mp4').relative_to(c.home)}`  ({x['duration']} s, score {x['score']})", "",
            f"**YouTube title:** {cap['youtube']['title']}", "",
            f"**YouTube description:**\n```\n{cap['youtube']['description']}\n```",
            f"**TikTok:**\n```\n{cap['tiktok']['caption']}\n```",
            f"**Instagram + Facebook (Meta Business Suite):**\n```\n{cap['instagram']['caption']}\n```",
            f"**X:**\n```\n{cap['x']['text']}\n```", "",
        ]
    batch = c.posting / f"batch_{datetime.now():%Y%m%d_%H%M}.md"
    batch.write_text("\n".join(lines), encoding="utf-8")
    log(f"Planned {len(pick)} clip(s) -> {batch.relative_to(c.home)}")


def _find(item_id):
    for d, x in items():
        if x["id"] == item_id:
            return d, x
    sys.exit(f"No queue item {item_id}")


def mark(x, platforms):
    """Record platforms on a queue item; it becomes 'scheduled' once every required one is set."""
    bad = [p for p in platforms if p not in PLATFORMS]
    if bad:
        raise ValueError(f"Unknown platform(s): {bad}. Use: {' '.join(PLATFORMS)}")
    x["scheduled_on"] = sorted(set(x["scheduled_on"]) | set(platforms))
    if set(x["scheduled_on"]) >= set(REQUIRED):
        x["status"] = "scheduled"
    return x


def cmd_mark(args):
    d, x = _find(args.id)
    try:
        mark(x, args.platforms)
    except ValueError as e:
        sys.exit(str(e))
    _save(d, x)
    log(f"{x['id']}: scheduled on {', '.join(x['scheduled_on'])} ({x['status']})")


def cmd_skip(args):
    d, x = _find(args.id)
    x["status"] = "skipped"
    _save(d, x)
    log(f"{x['id']}: skipped")


def build_parser():
    ap = argparse.ArgumentParser(prog="streamclipper queue", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("collect", help="copy new clips from openshorts/output into the queue")
    p = sub.add_parser("list", help="show the queue")
    p.add_argument("--all", action="store_true")
    p = sub.add_parser("plan", help="give the best queued clips publish times")
    p.add_argument("--count", type=int, default=4)
    p.add_argument("--every", type=float, default=2)
    p.add_argument("--min-score", type=float, default=85,
                   help="only clips whose virality score is above this (default 85)")
    p.add_argument("--start", help='first publish time, "YYYY-MM-DD HH:MM" (local)')
    p = sub.add_parser("mark", help="record where a clip has been scheduled")
    p.add_argument("id")
    p.add_argument("platforms", nargs="+")
    p = sub.add_parser("skip", help="never post this clip")
    p.add_argument("id")
    p = sub.add_parser("brand", help="logo badge + streamer credit + GTA 6 title on unposted clips")
    p.add_argument("ids", nargs="*", help="only these queue ids (default: every planned clip not yet posted)")
    p.add_argument("--force", action="store_true", help="re-brand clips already branded")
    return ap


def main(argv=None):
    a = build_parser().parse_args(argv)
    {"collect": cmd_collect, "list": cmd_list, "plan": cmd_plan,
     "mark": cmd_mark, "skip": cmd_skip, "brand": cmd_brand}[a.cmd](a)


if __name__ == "__main__":
    main()
