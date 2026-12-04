"""Workspace paths and channel settings.

Everything streamclipper reads or writes lives in one workspace folder:
``$STREAMCLIPPER_HOME`` if set, else the current directory.

    <workspace>/
      streamclipper.toml     your channel name, hashtags, streamer credits (optional)
      openshorts/            the OpenShorts checkout (clips land in openshorts/output/)
      posting/queue/         the posting queue (post_queue collect)

Copy ``streamclipper.example.toml`` to ``streamclipper.toml`` and edit it.
Without a config file the defaults below are used.
"""
from __future__ import annotations

import os
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

CONFIG_NAME = "streamclipper.toml"

DEFAULT_TAGS = {
    "youtube": "#Shorts #GTA6 #GTAVI #GrandTheftAuto",
    "tiktok": "#GTA6 #GTAVI #gaming #fyp",
    "instagram": "#GTA6 #GTAVI #GrandTheftAuto #gaming #reels",
    "facebook": "#GTA6 #GTAVI #GrandTheftAuto #gaming",
    "x": "#GTA6 #GTAVI",
}


@dataclass
class Streamer:
    """A streamer you clip: display name, hashtag and per-platform handles for the credit line."""
    name: str
    tag: str = ""
    handles: dict[str, str] = field(default_factory=dict)


@dataclass
class Config:
    home: Path
    channel_name: str = "My Clips Channel"
    footers: dict[str, str] = field(default_factory=dict)
    tags: dict[str, str] = field(default_factory=lambda: dict(DEFAULT_TAGS))
    streamers: dict[str, Streamer] = field(default_factory=dict)
    logo: Path | None = None
    openshorts_dir: Path | None = None

    @property
    def openshorts(self) -> Path:
        return self.openshorts_dir or self.home / "openshorts"

    @property
    def output(self) -> Path:
        """OpenShorts output folder (mounted at /app/output in the container)."""
        return self.openshorts / "output"

    @property
    def posting(self) -> Path:
        return self.home / "posting"

    @property
    def queue(self) -> Path:
        return self.posting / "queue"


def home() -> Path:
    return Path(os.environ.get("STREAMCLIPPER_HOME") or Path.cwd()).resolve()


def load(path: Path | None = None) -> Config:
    """Read ``streamclipper.toml`` from the workspace (missing file = defaults)."""
    root = home()
    path = path or root / CONFIG_NAME
    data = tomllib.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}
    ch = data.get("channel", {})
    cfg = Config(home=root)
    cfg.channel_name = ch.get("name", cfg.channel_name)
    cfg.footers = {k: str(v) for k, v in ch.get("footers", {}).items()}
    cfg.tags.update({k: str(v) for k, v in data.get("tags", {}).items()})
    for key, s in data.get("streamers", {}).items():
        cfg.streamers[key.lower()] = Streamer(
            name=s.get("name", key), tag=s.get("tag", ""), handles=dict(s.get("handles", {})))
    if ch.get("logo"):
        cfg.logo = (root / ch["logo"]).resolve()
    if data.get("paths", {}).get("openshorts"):
        cfg.openshorts_dir = (root / data["paths"]["openshorts"]).resolve()
    return cfg
