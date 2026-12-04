import pytest

from streamclipper import config, posting


@pytest.fixture
def workspace(tmp_path, monkeypatch):
    """An empty workspace folder with a demo streamclipper.toml."""
    monkeypatch.setenv("STREAMCLIPPER_HOME", str(tmp_path))
    (tmp_path / "streamclipper.toml").write_text('''
[channel]
name = "Demo Clips"

[channel.footers]
youtube = "Subscribe to Demo Clips!"
instagram = "Follow @democlips"

[tags]
x = "#GTA6"

[streamers.pixelpilot]
name = "PixelPilot"
tag = "#PixelPilot"
handles = { youtube = "@PixelPilot", instagram = "@pixelpilot", x = "@PixelPilotTV" }
''', encoding="utf-8")
    cfg = config.load()
    posting.set_config(cfg)
    yield cfg
    posting.set_config(None)
