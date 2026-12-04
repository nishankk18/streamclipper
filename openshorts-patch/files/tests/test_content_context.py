import pytest

import content_context
from content_context import fix_clip, fix_game_name


@pytest.mark.parametrize("text, expected", [
    ("GTA V car chase", "GTA VI car chase"),
    ("GTA 5 heist", "GTA VI heist"),
    ("gta v police chase", "GTA VI police chase"),
    ("GTAV moments", "GTA VI moments"),
    ("Best GTA-5 clip!", "Best GTA VI clip!"),
    ("Grand Theft Auto V gameplay", "GTA VI gameplay"),
    ("Grand Theft Auto 5 gameplay", "GTA VI gameplay"),
    ("#GTA5", ""),
    ("#GTAV #gta5 #GTA6", " #GTA6"),
    ("Big win #GTAVI #GTA6", "Big win #GTAVI #GTA6"),
    ("GTA VI", "GTA VI"),
    ("GTA 6", "GTA 6"),
    ("GTA vs reality", "GTA vs reality"),
    ("GTA 50 stars", "GTA 50 stars"),
    ("Alex in GTA V?! #GTA5 #GTAV", "Alex in GTA VI?!"),
])
def test_fix_game_name(text, expected):
    assert fix_game_name(text, "GTA VI") == expected


def test_no_fix_name_leaves_text(monkeypatch):
    assert fix_game_name("GTA V car chase", "") == "GTA V car chase"


def test_fix_clip_fields():
    clip = {"viral_hook_text": "GTA 5 chaos 😳", "video_title_for_youtube_short": "GTA V heist",
            "video_description_for_tiktok": "Alex in GTA V #GTA5",
            "video_description_for_instagram": "Grand Theft Auto V #GTAV", "start": 1.0}
    fix_clip(clip, "GTA VI")
    assert clip["viral_hook_text"] == "GTA VI chaos 😳"
    assert clip["video_title_for_youtube_short"] == "GTA VI heist"
    assert clip["video_description_for_tiktok"] == "Alex in GTA VI"
    assert clip["video_description_for_instagram"] == "GTA VI"
    assert clip["start"] == 1.0


def test_instruction_empty_when_unset(monkeypatch):
    monkeypatch.setattr(content_context, "_ENV_FILES", ())
    monkeypatch.setenv("CONTENT_CONTEXT", "")
    monkeypatch.setenv("STREAMER_CHANNEL", "")
    content_context._setting.cache_clear()
    content_context.current_channel.cache_clear()
    monkeypatch.setattr(content_context, "current_channel", lambda: "")
    try:
        assert content_context.instruction() == ""
        monkeypatch.setenv("CONTENT_CONTEXT", "The game is GTA VI.")
        content_context._setting.cache_clear()
        assert "The game is GTA VI." in content_context.instruction()
    finally:
        content_context._setting.cache_clear()


NAMES = {"pixelpilot": "PixelPilot", "captainturbo": "Captain Turbo", "neonrally": "NeonRally"}


def test_streamer_named_and_other_names_replaced(monkeypatch):
    monkeypatch.setattr(content_context, "STREAMER_NAMES", NAMES)
    monkeypatch.setattr(content_context, "current_channel", lambda: "pixelpilot")
    monkeypatch.setattr(content_context, "_ENV_FILES", ())
    monkeypatch.setenv("CONTENT_CONTEXT", "")
    content_context._setting.cache_clear()
    try:
        assert "THIS footage is PixelPilot" in content_context.instruction()
        assert (content_context.fix_streamer_name("Captain Turbo's 1 HP escape #CaptainTurbo")
                == "PixelPilot's 1 HP escape")
        assert content_context.fix_streamer_name("NeonRally reacts") == "PixelPilot reacts"
        assert content_context.fix_streamer_name("PixelPilot wins") == "PixelPilot wins"
    finally:
        content_context._setting.cache_clear()


def test_channel_from_output_arg(monkeypatch):
    monkeypatch.setattr(content_context, "STREAMER_NAMES", NAMES)
    monkeypatch.delenv("STREAMER_CHANNEL", raising=False)
    monkeypatch.setattr("sys.argv", ["main.py", "-i", "a.mp4", "-o",
                                     "output/live/captainturbo/20261119_1000/chunk_003"])
    content_context.current_channel.cache_clear()
    try:
        assert content_context.current_channel() == "captainturbo"
        assert content_context.current_streamer() == "Captain Turbo"
    finally:
        content_context.current_channel.cache_clear()


def test_streamer_names_file(monkeypatch, tmp_path):
    f = tmp_path / "streamers.json"
    f.write_text('{"_comment": "x", "PixelPilot": "PixelPilot"}', encoding="utf-8")
    monkeypatch.setenv("STREAMER_NAMES_FILE", str(f))
    assert content_context._load_streamer_names() == {"pixelpilot": "PixelPilot"}
    monkeypatch.setenv("STREAMER_NAMES_FILE", str(tmp_path / "missing.json"))
    assert content_context._load_streamer_names() == {}
