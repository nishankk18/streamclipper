import json
from datetime import datetime

import pytest

from streamclipper import posting

SHORT = {
    "video_title_for_youtube_short": "He jumped the bridge in GTA V",
    "viral_hook_text": "Did he really make it?",
    "video_description_for_tiktok": "Bridge jump #GTA5 #stunt",
    "video_description_for_instagram": "The cleanest bridge jump #GTAV",
    "predicted_score": 91,
    "start": 10.0,
    "end": 38.5,
}


@pytest.mark.parametrize("title, expected", [
    ("Bridge jump in GTA V #Shorts", "Bridge jump in GTA 6 #Shorts"),
    ("Grand Theft Auto 5 chaos", "GTA 6 chaos"),
    ("GTA VI heist", "GTA 6 heist"),
    ("Police chase! #Shorts", "Police chase in GTA 6 #Shorts"),
    ("Big win", "Big win in GTA 6"),
])
def test_gta6_title(title, expected):
    assert posting.gta6_title(title) == expected


def test_gta6_title_respects_the_limit():
    out = posting.gta6_title("x" * 120 + " #Shorts")
    assert len(out) <= 100 and out.endswith("#Shorts") and "GTA 6" in out


def test_merge_tags_dedupes_and_drops_old_game_tags():
    assert posting.merge_tags("Wild #GTA5 moment #gta6", "#GTA6 #gaming") == "Wild moment #gta6 #gaming"


def test_merge_tags_drops_extra_tags_before_trimming_text():
    out = posting.merge_tags("a" * 20, "#one #two #three", limit=26)
    assert out == "a" * 20 + " #one"


def test_threads_text_keeps_one_topic():
    assert posting.threads_text("Clean jump #GTAV #stunt\n\nFollow us") == "Clean jump #GTA6"


def test_channel_and_streamer_tag(workspace):
    assert posting.channel_of("live/PixelPilot/20261118_0911") == "pixelpilot"
    assert posting.channel_of("my_vod") == ""
    assert posting.streamer_tag("live/pixelpilot/x") == "#PixelPilot"
    assert posting.streamer_tag("live/unknown/x") == "#unknown"
    assert posting.streamer_tag("my_vod") == ""


def test_captions_for_every_platform(workspace):
    caps = posting.captions(SHORT, "#PixelPilot")
    assert set(caps) == set(posting.PLATFORMS)
    assert caps["youtube"]["title"] == "He jumped the bridge in GTA 6 #Shorts"
    yt = caps["youtube"]["description"]
    assert "Subscribe to Demo Clips!" in yt and "#PixelPilot" in yt
    assert "#GTAV " not in yt and not yt.endswith("#GTAV")
    assert "Follow @democlips" in caps["instagram"]["caption"]
    assert "#GTA5" not in caps["tiktok"]["caption"]
    assert caps["x"]["text"] == "Did he really make it? #PixelPilot #GTA6"
    assert len(caps["x"]["text"]) <= 270


def test_add_credit_once_before_the_footer(workspace):
    src = "live/pixelpilot/20261118_0911"
    caps = posting.add_credit(posting.captions(SHORT, "#PixelPilot"), src)
    ig = caps["instagram"]["caption"]
    assert "\n🎥 @pixelpilot\n\nFollow @democlips" in ig
    assert caps["x"]["text"].endswith(" 🎥 @PixelPilotTV")
    assert caps["threads"]["text"].endswith("\n🎥 @pixelpilot")      # Instagram handle
    again = posting.add_credit(caps, src)
    assert again["instagram"]["caption"].count("🎥") == 1


def test_add_credit_skips_unknown_streamers(workspace):
    caps = posting.captions(SHORT)
    assert posting.add_credit(dict(caps), "live/nobody/x") == caps


def test_mark_becomes_scheduled_once_required_platforms_are_set():
    x = {"scheduled_on": [], "status": "planned"}
    posting.mark(x, ["youtube", "tiktok"])
    assert x["status"] == "planned"
    posting.mark(x, ["instagram", "x"])
    assert x["status"] == "scheduled" and x["scheduled_on"] == ["instagram", "tiktok", "x", "youtube"]
    with pytest.raises(ValueError):
        posting.mark(x, ["myspace"])


def test_plan_times():
    now = datetime(2026, 11, 18, 9, 41)
    assert posting.plan_times(2, 2, now=now) == [datetime(2026, 11, 18, 10), datetime(2026, 11, 18, 12)]
    assert posting.plan_times(1, 3, start="2026-11-20 08:00") == [datetime(2026, 11, 20, 8)]
    assert posting.plan_times(1, 2, planned=["2026-11-19 20:00", "2026-11-19 22:00"]) == [
        datetime(2026, 11, 20, 0)]


def _fake_job(workspace, rel, n=2):
    job = workspace.output / rel
    job.mkdir(parents=True)
    shorts = []
    for i in range(1, n + 1):
        (job / f"subtitled_demo_clip_{i}.mp4").write_bytes(b"fake mp4 %d" % i)
        shorts.append(dict(SHORT, predicted_score=80 + i * 5))
    (job / "demo_metadata.json").write_text(json.dumps({"shorts": shorts}), encoding="utf-8")


def test_collect_plan_mark_end_to_end(workspace, capsys):
    _fake_job(workspace, "live/pixelpilot/20261118_0911/chunk_001")
    posting.main(["collect"])
    rows = posting.items()
    assert len(rows) == 2
    d, x = rows[0]
    assert (d / "clip.mp4").read_bytes().startswith(b"fake mp4")     # no logo: plain copy
    assert x["source"] == "live/pixelpilot/20261118_0911" and x["branded"] is False
    assert "🎥 @pixelpilot" in x["captions"]["instagram"]["caption"]

    posting.main(["collect"])                                         # nothing new twice
    assert len(posting.items()) == 2

    posting.main(["plan", "--count", "1", "--min-score", "85", "--start", "2026-11-18 09:00"])
    planned = [x for _d, x in posting.items() if x["status"] == "planned"]
    assert len(planned) == 1 and planned[0]["score"] == 90 and planned[0]["publish_at"] == "2026-11-18 09:00"
    batch = next(workspace.posting.glob("batch_*.md")).read_text(encoding="utf-8")
    assert batch.startswith("# Demo Clips: posting batch") and "**YouTube title:**" in batch

    posting.main(["mark", planned[0]["id"], "youtube", "tiktok", "instagram", "x"])
    assert [x["status"] for _d, x in posting.items() if x["id"] == planned[0]["id"]] == ["scheduled"]
    posting.main(["list", "--all"])
    assert "2 item(s)." in capsys.readouterr().out


def test_plan_without_good_clips_exits(workspace):
    with pytest.raises(SystemExit):
        posting.main(["plan", "--min-score", "99"])
