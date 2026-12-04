<div align="center">

<a href="https://github.com/nishankk18/streamclipper"><img src="docs/images/logo.svg" width="112" alt="streamclipper logo"></a>

<h1>streamclipper</h1>

<h3>Live streams in. Ready-to-post Shorts out.</h3>

<p><b>Records Twitch, Kick and YouTube live streams and cuts vertical clips with AI while the stream is still running,<br>then writes captions for every platform and plans your posting schedule.</b></p>

[![CI](https://img.shields.io/github/actions/workflow/status/nishankk18/streamclipper/ci.yml?branch=main&style=flat-square&label=CI)](https://github.com/nishankk18/streamclipper/actions/workflows/ci.yml)
[![CodeQL](https://img.shields.io/github/actions/workflow/status/nishankk18/streamclipper/codeql.yml?branch=main&style=flat-square&label=CodeQL)](https://github.com/nishankk18/streamclipper/actions/workflows/codeql.yml)
[![Python](https://img.shields.io/badge/python-3.11%20%7C%203.12%20%7C%203.13-3776AB?style=flat-square&logo=python&logoColor=white)](pyproject.toml)
[![License: MIT](https://img.shields.io/badge/license-MIT-22c55e?style=flat-square)](LICENSE)
[![Stars](https://img.shields.io/github/stars/nishankk18/streamclipper?style=flat-square&logo=github)](https://github.com/nishankk18/streamclipper/stargazers)
[![PRs welcome](https://img.shields.io/badge/PRs-welcome-a3e635?style=flat-square)](CONTRIBUTING.md)

**[Quick start](#-quick-start) · [Features](#-features) · [Screenshots](#-screenshots) · [Compare](#-how-it-compares) · [Roadmap](#-roadmap) · [Report a bug](https://github.com/nishankk18/streamclipper/issues/new?template=bug_report.yml)**

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/banner-dark.png">
  <img src="docs/images/banner-light.png" alt="streamclipper: live streams in, ready-to-post Shorts out" width="100%">
</picture>

<img src="docs/images/demo.gif" alt="Demo: the posting queue collects clips, plans publish times and lists the queue, while finished vertical clips play" width="100%">

<sub>The demo uses synthetic clips made by <a href="examples/demo_workspace.py"><code>examples/demo_workspace.py</code></a> and a fictional streamer. No real footage.</sub>

</div>

## 🤔 Why

Clipping streams by hand means waiting for the VOD, scrubbing hours of footage, reframing every clip to 9:16, and writing five different captions. streamclipper does that loop for you.

| Pain | What streamclipper does |
|---|---|
| You wait hours for the VOD before you can start clipping | Records the stream live and clips 20-minute chunks **while the stream keeps going** |
| Highlights sit on chunk boundaries and get cut in half | Chunks **overlap by a minute**, so every moment is whole in at least one chunk |
| Five streams at once melt your GPU | All channels share **one clipping queue** with a `--parallel` limit |
| Stream clips crop the streamer's face out | The **gameplay + webcam layout** puts the game on top and the webcam below |
| Every platform wants different text and hashtags | One command writes **YouTube, TikTok, Instagram, Facebook, X and Threads** captions, with credit to the streamer |
| Posting schedules live in your head | `queue plan` picks the best-scoring clips, gives them **publish times** and writes a checklist |

## ✨ Features

<table>
<tr>
<td width="50%" valign="top">

### 🔴 Live recording
Twitch, Kick and YouTube Live through [streamlink](https://streamlink.github.io/). Bare names like `pixelpilot` are treated as Twitch channels. `--wait` watches offline channels and starts when they go live, and keeps watching after drops.

</td>
<td width="50%" valign="top">

### ✂️ Clips during the stream
FFmpeg writes 1-minute pieces with no re-encode. Every N pieces become an overlapping chunk, which [OpenShorts](https://github.com/mutonby/openshorts) turns into scored vertical clips while recording continues.

</td>
</tr>
<tr>
<td valign="top">

### 🎮 Gameplay + webcam layout
Gemini finds the webcam box on 4 stills per clip (most must agree), MediaPipe re-centres it on the face, and the clip becomes game on top, streamer below, with captions on the seam. Fixed boxes per streamer via `cam_boxes.json`.

</td>
<td valign="top">

### 🧠 Smarter clips and titles
Clips are widened to whole sentences, so they never start mid-word. `CONTENT_CONTEXT` tells Gemini about your game, the streamer's name is enforced in titles, and `GAME_NAME_FIX` rewrites "GTA V" to "GTA VI".

</td>
</tr>
<tr>
<td valign="top">

### 📝 Captions for 6 platforms
Per-platform text limits, deduplicated hashtags, channel footers, a `🎥 @handle` credit line per platform, and titles that always name the game. Old-game hashtags are removed.

</td>
<td valign="top">

### 🗓️ Posting queue
`collect` copies finished clips out of reach of OpenShorts' cleanup, `plan` schedules the best ones, `mark` tracks where each is scheduled. **Nothing is posted automatically**: you stay in control.

</td>
</tr>
<tr>
<td valign="top">

### 🏷️ Logo badge
A round badge cut from your logo, burned top-right where it clears the title, captions and webcam band.

</td>
<td valign="top">

### 💬 Word-timed captions
`streamclipper subs` burns karaoke-style captions from the clip's own speech (faster-whisper) or adds an AI voice-over (Kokoro) with ducked game audio, normalised to -14 LUFS.

</td>
</tr>
</table>

## 📸 Screenshots

<table>
<tr>
<td width="62%"><img src="docs/images/screenshot-queue-light.png" alt="Posting queue in the terminal next to finished clips (light)"></td>
<td width="38%"><img src="docs/images/screenshot-queue-phone.png" alt="Posting queue at phone width"></td>
</tr>
<tr>
<td colspan="2"><img src="docs/images/screenshot-batch-dark.png" alt="Posting batch: slots and captions for every platform (dark)"></td>
</tr>
</table>

<details>
<summary><b>More screenshots</b> (dark queue, light batch, phone batch)</summary>

<br>

<img src="docs/images/screenshot-queue-dark.png" alt="Posting queue (dark)">

<img src="docs/images/screenshot-batch-light.png" alt="Posting batch (light)">

<p align="center"><img src="docs/images/screenshot-batch-phone.png" width="360" alt="Posting batch at phone width"></p>

</details>

<sub>Screens show real command output on the demo workspace. The batch view renders the Markdown checklist that <code>queue plan</code> writes.</sub>

## ⚖️ How it compares

| | **streamclipper** | Hosted AI clippers (OpusClip, Vizard, Klap…) | Editing by hand |
|---|---|---|---|
| Clips a stream **while it is live** | ✅ chunk by chunk | Usually after the stream, from a link or VOD | After the VOD |
| Runs on | Your PC (Docker + GPU) | Vendor's cloud | Your PC |
| Cost | Free (MIT) + your Gemini API usage | Subscription; free tiers have limits | Your time |
| Gameplay + webcam split layout | ✅ automatic, per-streamer overrides | Varies by plan | Manual |
| Captions for 6 platforms + streamer credit | ✅ | Varies | Manual |
| Posts for you | ❌ by design: you schedule in each platform | Some auto-post | Manual |
| Polished web editor | Uses the OpenShorts dashboard | ✅ | ✅ |

<sub>Competitor features and pricing change often; check each vendor's current plans. This table reflects general product categories as of December 2026.</sub>

## 🚀 Quick start

**Requirements:** Python 3.11+, [FFmpeg](https://ffmpeg.org/download.html) on `PATH`, [Docker](https://docs.docker.com/get-docker/), an NVIDIA GPU (recommended), and a [Gemini API key](https://aistudio.google.com/apikey).

```bash
# 1. Install streamclipper
git clone https://github.com/nishankk18/streamclipper.git
cd streamclipper
pip install -e .            # add [captions] for `streamclipper subs`

# 2. Get OpenShorts at the tested commit and apply the streamclipper patch
git clone https://github.com/mutonby/openshorts.git
git -C openshorts checkout 8af4a48a2bdda96c9a02bb8df3f09d4e7ec99e0f
git -C openshorts apply ../openshorts-patch/openshorts.diff
cp -r openshorts-patch/files/. openshorts/
cp openshorts/.env.example openshorts/.env     # then set GEMINI_API_KEY in it

# 3. Start the OpenShorts backend (GPU)
cd openshorts && docker compose up -d backend && cd ..

# 4. Configure your channel and clip a stream
cp streamclipper.example.toml streamclipper.toml
streamclipper live pixelpilot --layout gameplay --wait
```

Then, once clips land:

```bash
streamclipper queue collect                                   # copy finished clips into posting/queue/
streamclipper queue plan --count 4 --every 2                  # best clips get publish times + a checklist
streamclipper queue mark 20261118-a1b2c3 youtube tiktok instagram x
```

<details>
<summary><b>Try it without a stream</b> (demo workspace, no Docker needed)</summary>

```bash
python examples/demo_workspace.py ../demo --logo docs/images/avatar.png
cd ../demo
streamclipper queue collect
streamclipper queue plan --count 3 --every 2 --start "2026-11-18 09:00"
streamclipper queue list --all
```

</details>

<details>
<summary><b>All commands</b></summary>

```text
streamclipper live <url> [<url> ...] [--chunk-minutes 20] [--overlap-minutes 1] [--wait]
                   [--parallel 2] [--layout gameplay|screencast|split|auto|none]
                   [--quality 1080p60,1080p,720p60,720p,best] [--keep-source] [--no-title] [--max-minutes N]
streamclipper queue collect | list [--all] | plan [--count] [--every] [--min-score] [--start]
                    | mark <id> <platform...> | skip <id> | brand [ids] [--force]
streamclipper subs IN.mp4 OUT.mp4 --speech [--lang en] [--whisper-model large-v3-turbo]
streamclipper subs IN.mp4 SCRIPT.txt OUT.mp4 [--voice am_adam] [--speed 1.05]
streamclipper brand LOGO.png IN.mp4 OUT.mp4
```

</details>

## 🏗️ Architecture

```mermaid
flowchart LR
    A["Twitch / Kick / YouTube Live"] -->|streamlink| B["FFmpeg segmenter<br/>1-min .ts pieces"]
    B --> C["Overlapping chunks<br/>20 min, 1 min overlap"]
    C --> Q[["Shared clip queue<br/>--parallel N"]]
    Q -->|docker exec| D["OpenShorts + patch<br/>Whisper · Gemini · reframe"]
    D --> E["Vertical clips<br/>+ *_metadata.json"]
    E -->|queue collect| F["posting/queue/<br/>badge · captions · credit"]
    F -->|queue plan| G["batch_*.md checklist"]
    G --> H["You schedule in YouTube Studio,<br/>TikTok, Meta Business Suite, X"]
```

- **Never block the recorder.** Recording, chunking and clipping run on separate threads, and a failed clip job is logged and skipped. Pieces are deleted as soon as no later chunk needs them.
- **Stand on OpenShorts, patch don't fork.** Transcription, scoring and reframing stay upstream; streamclipper ships a small, tested patch (layout, prompts, sentence snapping) pinned to a known commit.
- **Prepare, don't post.** The queue writes files and checklists only. Scheduling stays in each platform's own tools, which keeps accounts safe and you in charge of what goes out.

| Layer | Tech |
|---|---|
| Recording | streamlink, FFmpeg segment muxer (stream copy) |
| Clipping engine | [OpenShorts](https://github.com/mutonby/openshorts) in Docker: faster-whisper, Gemini, MediaPipe, YOLO |
| Orchestration and queue | Python 3.11+ standard library (threads, argparse, tomllib) |
| Branding | Pillow, FFmpeg overlay |
| Captions / voice | faster-whisper, Kokoro TTS, libass |
| Quality | pytest, ruff, pip-audit, CodeQL, GitHub Actions |

## 📁 Project layout

```text
streamclipper/
├── streamclipper/          # the package: cli, live, posting, captions, brand, config
├── openshorts-patch/       # OpenShorts diff + new files (gameplay layout, content context, tests)
├── examples/               # demo_workspace.py: synthetic clips to try the tool
├── tests/                  # pytest suite (no network, no GPU)
├── docs/images/            # logo, banners, screenshots, demo GIF
└── streamclipper.example.toml
```

## 🧪 Testing

```bash
pip install -e ".[dev]"
ruff check .
pytest
```

CI also applies `openshorts-patch/` to the pinned OpenShorts commit and runs the patch's own tests, audits the shipped dependencies with `pip-audit`, builds the wheel, and runs CodeQL.

## 🖥️ Deploy

streamclipper runs where your GPU is: a desktop or a GPU server with Docker. For running OpenShorts headless on a server, follow the [OpenShorts self-hosting docs](https://github.com/mutonby/openshorts#readme), then run `streamclipper live … --wait` under a service manager (systemd, NSSM or a scheduled task).

## 🗺️ Roadmap

- [x] Live recording with overlapping chunks and a shared clip queue
- [x] Gameplay + webcam layout with per-streamer overrides
- [x] Captions for YouTube, TikTok, Instagram, Facebook, X and Threads
- [x] Posting queue with planning and a checklist
- [x] Demo workspace with synthetic clips
- [ ] Publish to PyPI
- [ ] One `docker compose up` for streamclipper + OpenShorts together
- [ ] Upstream the OpenShorts patch as pull requests
- [ ] Games other than GTA as presets (title fixes and hashtags)
- [ ] Optional upload through official platform APIs

## 🤝 Contributing

| I want to… | Start here |
|---|---|
| Report a bug | [Bug report](https://github.com/nishankk18/streamclipper/issues/new?template=bug_report.yml) |
| Suggest a feature | [Feature request](https://github.com/nishankk18/streamclipper/issues/new?template=feature_request.yml) |
| Send a fix or feature | [CONTRIBUTING.md](CONTRIBUTING.md) |
| Report a vulnerability | [SECURITY.md](SECURITY.md) (private reporting) |

**Responsible use:** only clip streams you have permission to use, credit creators, and follow each platform's rules and each streamer's clipping policy.

## ⭐ Star history

<a href="https://star-history.com/#nishankk18/streamclipper&Date">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="https://api.star-history.com/svg?repos=nishankk18/streamclipper&type=Date&theme=dark">
    <img alt="Star history chart" src="https://api.star-history.com/svg?repos=nishankk18/streamclipper&type=Date">
  </picture>
</a>

## 📄 License

[MIT](LICENSE). The OpenShorts patch modifies [OpenShorts](https://github.com/mutonby/openshorts), which is also MIT-licensed. Not affiliated with Rockstar Games, Twitch, Kick, Google or any platform named here.
