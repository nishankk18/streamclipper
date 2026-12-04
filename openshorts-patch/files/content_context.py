"""Local change: channel-specific context for every viewer-facing Gemini prompt.

``CONTENT_CONTEXT``  free text appended to the title / hook / description
                     prompts (clip detail, vision, hook grounding, thumbnail
                     studio). Unset or empty = prompts exactly as upstream.
``GAME_NAME_FIX``    e.g. ``GTA VI``. When set, a standalone "GTA V", "GTA 5",
                     "GTAV", "GTA5" or "Grand Theft Auto V/5" in the model's
                     titles, hook and descriptions is rewritten to it after the
                     model answers (before the hook is burned). Old-game
                     hashtags (#GTA5, #GTAV) are removed; "GTA VI"/"GTA 6"
                     and #GTAVI/#GTA6 are left alone.

Both are read from the environment; when a key is absent there (a container
started before the key was added to .env), it is read from the .env file
next to this module or /app/.env.
"""
import functools
import os
import re

_ENV_FILES = (os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env"),
              "/app/.env")

CLIP_TEXT_FIELDS = ("viral_hook_text", "video_title_for_youtube_short",
                    "video_description_for_tiktok", "video_description_for_instagram",
                    "title", "description", "why")


@functools.lru_cache(maxsize=None)
def _setting(name: str) -> str:
    # The .env file wins over the process environment: the container's env is a
    # snapshot from its last start, while .env is edited live (bind-mounted).
    try:
        from dotenv import dotenv_values
    except ImportError:  # python-dotenv missing: only the process environment is used
        dotenv_values = None
    if dotenv_values is not None:
        for path in _ENV_FILES:
            if os.path.isfile(path):
                value = dotenv_values(path).get(name)
                if value is not None:
                    return str(value).strip()
    return os.environ.get(name, "").strip()


# Live channel folder -> how the streamer is named in titles, from streamers.json
# next to this module (or $STREAMER_NAMES_FILE); see streamers.example.json.
# The channel comes from main.py's -o path (output/live/<channel>/...) or STREAMER_CHANNEL.
def _load_streamer_names() -> dict:
    import json
    path = os.environ.get("STREAMER_NAMES_FILE") or os.path.join(
        os.path.dirname(os.path.abspath(__file__)), "streamers.json")
    try:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        return {}
    return {str(k).lower(): str(v) for k, v in data.items() if not str(k).startswith("_")}


STREAMER_NAMES = _load_streamer_names()


@functools.lru_cache(maxsize=None)
def current_channel() -> str:
    ch = os.environ.get("STREAMER_CHANNEL", "").strip().lower()
    if ch:
        return ch
    import sys
    args = sys.argv[1:]
    for i, a in enumerate(args):
        val = None
        if a in ("-o", "--output") and i + 1 < len(args):
            val = args[i + 1]
        elif a.startswith("--output="):
            val = a.split("=", 1)[1]
        if val:
            parts = val.replace("\\", "/").split("/")
            if "live" in parts and parts.index("live") + 1 < len(parts):
                return parts[parts.index("live") + 1].lower()
    return ""


def current_streamer() -> str:
    ch = current_channel()
    return STREAMER_NAMES.get(ch, ch) if ch else ""


def instruction() -> str:
    """Extra prompt text, or "" when neither CONTENT_CONTEXT nor a streamer is known."""
    ctx = _setting("CONTENT_CONTEXT")
    who = current_streamer()
    if who:
        ctx = (ctx + " " if ctx else "") + (
            f"The streamer in THIS footage is {who}. Only ever call the streamer {who}; "
            "never name any other streamer.")
    if not ctx:
        return ""
    return ("\n\nCONTENT CONTEXT (facts about this footage; they override your own "
            "assumptions and apply to every title, hook and description you write):\n"
            f"{ctx}\n")


def fix_streamer_name(text, who=None):
    """Replace other known streamers' full names with this footage's streamer."""
    who = current_streamer() if who is None else who
    if not who or not isinstance(text, str) or not text:
        return text
    for name in STREAMER_NAMES.values():
        if name.lower() != who.lower():
            text = re.sub(rf"(?<![#\w]){re.escape(name)}(?!\w)", who, text, flags=re.IGNORECASE)
            # ...and drop that other streamer's hashtag (#OtherStreamer on this streamer's clip).
            tag = re.escape(name.replace(" ", ""))
            text = re.sub(rf" ?#{tag}(?!\w)", "", text, flags=re.IGNORECASE)
    return text


# "GTA V", "GTA 5", "GTAV", "GTA-5", "Grand Theft Auto V" — not after '#' or a
# word character (hashtags, "XGTA5"), not followed by a word character (so
# "GTA VI", "GTA 50", "GTA vs" stay).
_OLD_GAME = re.compile(r"(?<![#\w])(?:GTA|Grand\s+Theft\s+Auto)[\s\-]?(?:V|5)(?!\w)",
                       re.IGNORECASE)
_OLD_GAME_TAG = re.compile(r" ?#(?:GTA_?5|GTA_?V|GrandTheftAuto_?(?:5|V))(?!\w)", re.IGNORECASE)


def fix_game_name(text, name=None):
    """Replace old-game mentions in ``text`` with ``name`` (default GAME_NAME_FIX)."""
    name = _setting("GAME_NAME_FIX") if name is None else name
    if not name or not isinstance(text, str) or not text:
        return text
    # Old-game hashtags (#GTA5, #GTAV, #gta_5) are dropped too; #GTAVI/#GTA6 stay.
    text = _OLD_GAME_TAG.sub("", text)
    return _OLD_GAME.sub(name, text)


def fix_clip(clip, name=None):
    """Apply fix_game_name in place to a clip dict's viewer-facing fields."""
    name = _setting("GAME_NAME_FIX") if name is None else name
    if not isinstance(clip, dict):
        return clip
    for key in CLIP_TEXT_FIELDS:
        if isinstance(clip.get(key), str):
            if name:
                clip[key] = fix_game_name(clip[key], name)
            clip[key] = fix_streamer_name(clip[key])
    return clip


def fix_clips(clips, name=None):
    for clip in clips or []:
        fix_clip(clip, name)
    return clips
