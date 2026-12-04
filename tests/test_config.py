from streamclipper import config


def test_defaults_without_a_config_file(tmp_path, monkeypatch):
    monkeypatch.setenv("STREAMCLIPPER_HOME", str(tmp_path))
    cfg = config.load()
    assert cfg.home == tmp_path.resolve()
    assert cfg.output == tmp_path.resolve() / "openshorts" / "output"
    assert cfg.queue == tmp_path.resolve() / "posting" / "queue"
    assert cfg.tags["youtube"].startswith("#Shorts")
    assert cfg.logo is None and cfg.streamers == {}


def test_config_file_values(workspace):
    assert workspace.channel_name == "Demo Clips"
    assert workspace.footers["instagram"] == "Follow @democlips"
    assert workspace.tags["x"] == "#GTA6"
    assert workspace.tags["tiktok"] == config.DEFAULT_TAGS["tiktok"]   # untouched default
    s = workspace.streamers["pixelpilot"]
    assert s.name == "PixelPilot" and s.handles["x"] == "@PixelPilotTV"


def test_paths_and_logo_are_relative_to_the_workspace(tmp_path, monkeypatch):
    monkeypatch.setenv("STREAMCLIPPER_HOME", str(tmp_path))
    (tmp_path / "streamclipper.toml").write_text(
        '[channel]\nlogo = "art/logo.png"\n[paths]\nopenshorts = "../os"\n', encoding="utf-8")
    cfg = config.load()
    assert cfg.logo == (tmp_path / "art" / "logo.png").resolve()
    assert cfg.output == (tmp_path.parent / "os" / "output").resolve()


def test_example_config_parses(monkeypatch, tmp_path):
    from pathlib import Path
    example = Path(__file__).resolve().parent.parent / "streamclipper.example.toml"
    monkeypatch.setenv("STREAMCLIPPER_HOME", str(tmp_path))
    cfg = config.load(example)
    assert "examplestreamer" in cfg.streamers
