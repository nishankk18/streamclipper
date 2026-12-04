from pathlib import Path

from PIL import Image

from streamclipper import __version__, brand, captions, cli


def test_cli_help_and_version(capsys):
    assert cli.main([]) == 0
    assert "streamclipper live" in capsys.readouterr().out
    assert cli.main(["--version"]) == 0
    assert __version__ in capsys.readouterr().out
    assert cli.main(["nope"]) == 2


def test_cli_dispatches_to_the_queue(workspace, capsys):
    assert cli.main(["queue", "list"]) == 0
    assert "0 item(s)." in capsys.readouterr().out


def test_badge_is_round_and_cached(tmp_path):
    logo = tmp_path / "logo.png"
    Image.new("RGB", (800, 800), (255, 0, 128)).save(logo)
    badge = brand.make_badge(logo)
    assert badge == tmp_path / "logo.badge.png"
    img = Image.open(badge)
    assert img.size == (brand.SIZE, brand.SIZE) and img.mode == "RGBA"
    assert img.getpixel((0, 0))[3] == 0                          # transparent corner
    assert img.getpixel((brand.SIZE // 2, brand.SIZE // 2))[3] > 200
    mtime = badge.stat().st_mtime_ns
    assert brand.make_badge(logo) == badge and badge.stat().st_mtime_ns == mtime


def test_badge_filter_places_it_top_right():
    f = brand.badge_filter()
    assert "scale=1080:1920" in f and "overlay=x=W-w-36:y=36" in f


def test_ass_time():
    assert captions.ass_time(0) == "0:00:00.00"
    assert captions.ass_time(3725.456) == "1:02:05.46"
    assert captions.ass_time(-1) == "0:00:00.00"


def test_build_ass_groups_words_and_highlights_the_spoken_one(tmp_path):
    words = [{"w": "no", "s": 0.0, "e": 0.3}, {"w": "way", "s": 0.3, "e": 0.6},
             {"w": "he", "s": 0.6, "e": 0.8}, {"w": "made", "s": 0.8, "e": 1.0},
             {"w": "it!", "s": 1.0, "e": 1.3}, {"w": "{wow}", "s": 3.0, "e": 3.4}]
    ass = tmp_path / "c.ass"
    n = captions.build_ass(words, ass, max_words=3)
    text = ass.read_text(encoding="utf-8")
    assert n == 3                       # [no way he] [made it!] [wow] (pause > 0.8 s splits too)
    assert "{\\c&H00FFFF&}NO{\\c&HFFFFFF&} WAY HE" in text
    assert "WOW" in text and "{WOW}" not in text
    assert text.count("Dialogue:") == len(words)


def test_ff_path_escapes_drive_colons():
    out = captions.ff_path(Path("C:/a b/c.ass"))
    assert out.startswith("'") and "\\:" in out and "\\" not in out.replace("\\:", "")
