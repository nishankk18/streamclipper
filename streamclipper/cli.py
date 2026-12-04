"""streamclipper: turn live streams into ready-to-post vertical Shorts.

  streamclipper live <url> [<url> ...] [options]   record streams and clip them while they run
  streamclipper queue <collect|list|plan|mark|skip|brand> ...   posting queue and captions
  streamclipper subs IN.mp4 OUT.mp4 --speech       burn word-timed captions into a clip
  streamclipper brand LOGO.png IN.mp4 OUT.mp4      burn a round logo badge into a clip

Run `streamclipper <command> --help` for a command's options.
"""
from __future__ import annotations

import importlib
import sys

from . import __version__

COMMANDS = {"live": "live", "queue": "posting", "subs": "captions", "brand": "brand"}


def main(argv=None):
    argv = sys.argv[1:] if argv is None else list(argv)
    if not argv or argv[0] in ("-h", "--help", "help"):
        print(__doc__.strip())
        return 0
    if argv[0] in ("-V", "--version"):
        print(f"streamclipper {__version__}")
        return 0
    cmd, rest = argv[0], argv[1:]
    if cmd not in COMMANDS:
        print(f"unknown command {cmd!r}\n\n{__doc__.strip()}", file=sys.stderr)
        return 2
    module = importlib.import_module(f".{COMMANDS[cmd]}", __package__)
    module.main(rest)
    return 0


if __name__ == "__main__":
    sys.exit(main())
