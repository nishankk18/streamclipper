"""Local addition: gameplay_layout (webcam band over gameplay)."""
import gameplay_layout as g
import gpu_render


def test_box_from_2d_converts_and_rejects():
    assert g.box_from_2d([245, 0, 440, 193], 1920, 1080) == [0.0, 264.6, 370.56, 210.6]
    assert g.box_from_2d([0, 0, 0, 0], 1920, 1080) is None          # no webcam
    assert g.box_from_2d([0, 0, 1000, 1000], 1920, 1080) is None    # whole frame
    assert g.box_from_2d(["x"], 1920, 1080) is None


def test_consensus_ignores_a_stray_box_and_needs_two():
    a = g.box_from_2d([245, 0, 440, 193], 1920, 1080)
    b = g.box_from_2d([248, 2, 442, 190], 1920, 1080)
    stray = g.box_from_2d([10, 500, 600, 900], 1920, 1080)
    box = g.consensus_box([a, b, stray], 1920, 1080)
    assert box is not None and box[0] < 10 and 250 < box[1] < 280
    assert g.consensus_box([a, None], 1920, 1080) is None


def test_geometry_fills_the_frame_and_skips_the_corner_cam(monkeypatch):
    monkeypatch.setattr(g, "CAM_RATIO", 0)
    box = (0, 264, 370, 210)
    cam, cam_h, game, game_h = g.gameplay_geometry(1920, 1080, 1080, 1920, box, 0.05)
    assert cam_h + game_h == 1920
    assert cam == (0, 264, 370, 210)
    assert game[0] >= 370                      # pushed past the webcam
    assert abs(game[2] / game[3] - 1080 / game_h) < 0.01   # uniform scale


def test_split_is_fixed_whatever_the_box_or_source(monkeypatch):
    monkeypatch.setattr(g, "CAM_RATIO", 0.32)
    for src, box in (((1920, 1080), (0, 264, 370, 210)), ((3840, 2160), (0, 528, 740, 430)),
                     ((1920, 1080), (0, 0, 300, 300))):
        cam, cam_h, game, game_h = g.gameplay_geometry(*src, 1080, 1920, box)
        assert cam_h == 614 and game_h == 1306
        assert abs(cam[2] / cam[3] - 1080 / 614) < 0.02          # no stretched face
        assert cam[0] >= box[0] and cam[2] <= box[2] and cam[3] <= box[3]


def test_tall_box_is_cropped_inside_and_capped(monkeypatch):
    monkeypatch.setattr(g, "CAM_RATIO", 0)
    cam, cam_h, _game, _gh = g.gameplay_geometry(1920, 1080, 1080, 1920, (0, 0, 300, 300))
    assert cam_h == int(g.CAM_MAX_RATIO * 1920) - int(g.CAM_MAX_RATIO * 1920) % 2
    assert cam[0] >= 0 and cam[1] >= 0 and cam[2] <= 300 and cam[3] <= 300


def test_graph_is_readable_by_the_gpu_render():
    graph = g.gameplay_filtergraph(1920, 1080, 1080, 1920, (1500, 700, 420, 380), 0.9)
    layers = gpu_render.layers_from_graph(graph, 1920, 1080, 1080, 1920)
    assert len(layers) == 2


def test_caption_line_travels_with_the_layout(monkeypatch):
    import layout_ranges
    monkeypatch.setattr(g, "CAM_POSITION", "bottom")
    seam = g.caption_seam(1920, 1080, 1080, 1920, (0, 264, 370, 210))
    assert 0.6 < seam < 0.75
    ranges = layout_ranges.normalise([(0, 5, "GAMEPLAY", None, seam), (5, 9, "split")])
    assert layout_ranges.split_ranges(ranges) == [(0.0, 5.0, seam), (5.0, 9.0)]
    moved = layout_ranges.remap(ranges, [{"start": 1, "end": 4}])
    assert moved[0]["seam"] == seam
    monkeypatch.setattr(g, "CAM_POSITION", "top")
    assert g.caption_seam(1920, 1080, 1080, 1920, (0, 264, 370, 210)) is None
