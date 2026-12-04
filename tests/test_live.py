import argparse
import queue

import pytest

from streamclipper import live


@pytest.mark.parametrize("url, name", [
    ("https://www.twitch.tv/PixelPilot", "pixelpilot"),
    ("https://kick.com/neonrally?x=1", "neonrally"),
    ("https://www.youtube.com/@CaptainTurbo/live", "@captainturbo"),
    ("https://example.com/some/Stream", "https_example_com_some_stream"),
])
def test_channel_name(url, name):
    assert live.channel_name(url) == name


def test_normalise_url():
    assert live.normalise_url("pixelpilot") == "https://www.twitch.tv/pixelpilot"
    assert live.normalise_url("https://kick.com/x") == "https://kick.com/x"


def test_layouts_map_to_openshorts_env():
    assert live.LAYOUT_ENV["gameplay"] == {"GAMEPLAY_LAYOUT": "1"}
    assert live.LAYOUT_ENV["none"] == {}


def test_clip_worker_env_args():
    w = live.ClipWorker(queue.Queue(), keep_source=False, layout="gameplay", title=True)
    assert w.env_args == ["-e", "GAMEPLAY_LAYOUT=1", "-e", "AUTO_HOOK=1"]
    assert live.ClipWorker(queue.Queue(), False, "none", title=False).env_args == []


def _session(tmp_path, monkeypatch, chunk=5, overlap=1, min_final=3):
    monkeypatch.setattr(live, "OUTPUT_ROOT", tmp_path)
    args = argparse.Namespace(segment_seconds=60, chunk_minutes=chunk, overlap_minutes=overlap,
                              min_final_minutes=min_final)
    s = live.Session("https://www.twitch.tv/pixelpilot", args, queue.Queue())
    made = []

    def fake_make_chunk(segs):        # record which pieces would be joined, then advance like the real one
        s.chunk_no += 1
        made.append([s.seg_index(p) for p in segs])
        s.next_start = s.seg_index(segs[-1]) + 1 - s.overlap_segs
        for p in segs:
            if s.seg_index(p) < s.next_start:
                p.unlink()
    monkeypatch.setattr(s, "make_chunk", fake_make_chunk)
    return s, made


def _write_segments(s, n, start=0):
    for i in range(start, n):
        (s.seg_dir / f"seg_{i:05d}.ts").write_bytes(b"")


def test_chunks_overlap_and_the_newest_piece_waits(tmp_path, monkeypatch):
    s, made = _session(tmp_path, monkeypatch)
    assert (s.chunk_segs, s.overlap_segs) == (5, 1)
    _write_segments(s, 9)             # piece 8 is still being written
    s.cut_ready(final=False)
    assert made == [[0, 1, 2, 3, 4]]  # 4-7 is not a full chunk yet
    assert [s.seg_index(p) for p in s.segments()] == [4, 5, 6, 7, 8]
    _write_segments(s, 10, start=9)
    s.cut_ready(final=False)
    assert made == [[0, 1, 2, 3, 4], [4, 5, 6, 7, 8]]   # one piece of overlap


def test_final_leftover_long_enough_is_clipped(tmp_path, monkeypatch):
    s, made = _session(tmp_path, monkeypatch)
    _write_segments(s, 8)
    s.cut_ready(final=True)
    assert made == [[0, 1, 2, 3, 4], [4, 5, 6, 7]]
    assert s.segments() == []                            # leftovers cleaned up


def test_final_leftover_too_short_is_skipped(tmp_path, monkeypatch):
    s, made = _session(tmp_path, monkeypatch)
    _write_segments(s, 6)
    s.cut_ready(final=True)
    assert made == [[0, 1, 2, 3, 4]]                     # 4-5 is 2 min < --min-final-minutes 3
    assert s.segments() == []
