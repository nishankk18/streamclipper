"""GAMEPLAY layout: the streamer's webcam on top, the gameplay underneath.

Local addition (not upstream). The case is a stream VOD: the whole frame is the
game, and the streamer's webcam is composited into a box, usually in a corner.
The default layouts lose that box: GENERAL shrinks the whole frame into a strip
over a blurred copy (the webcam ends up a thumbnail), TRACK/WIDE crop it away,
and INSET (camera_inset) finds the box from a face detection grown by a guessed
padding, which on a dim 1080p webcam came out a third of the real size and cut
the face off. INSET also re-checks every scene for a face, so a cutscene or a
look away dropped the camera for that stretch.

Here Gemini is asked for the webcam RECTANGLE itself on a few stills of the
clip (one call per clip, ~4 small images): it sees the overlay's edges, which a
face detector cannot. The box is then used for every scene of the clip, because
a stream overlay does not move while the stream runs.

On by job option (``layouts=["gameplay"]`` -> ``GAMEPLAY_LAYOUT=1``). When no
webcam is found the clip keeps the normal layouts, so the option is safe to
leave on for streams that sometimes run without a camera.
"""
import json
import os

ENABLED = os.environ.get("GAMEPLAY_LAYOUT", "0") == "1"

# "bottom" (default) or "top": where the webcam band goes.
CAM_POSITION = os.environ.get("GAMEPLAY_CAM_POSITION", "bottom").strip().lower()

# The webcam band's height follows the box's own aspect ratio (a stretched face
# is immediately visible), clamped to this share of the output height. 16:9
# webcams land at ~0.32 on a 9:16 output.
CAM_MIN_RATIO = float(os.environ.get("GAMEPLAY_CAM_MIN", "0.22"))
CAM_MAX_RATIO = float(os.environ.get("GAMEPLAY_CAM_MAX", "0.42"))

# Fixed share of the output height for the webcam band, so every clip has the
# same game/streamer split whatever box Gemini returns or the source resolution
# (0.32 = the split the first version gave a 16:9 webcam: game 68%, streamer
# 32%). The webcam is cropped inside its box to fit. Empty or 0 = follow the
# box's own aspect ratio (bounded by CAM_MIN/CAM_MAX).
try:
    CAM_RATIO = float(os.environ.get("GAMEPLAY_CAM_RATIO", "0.32") or 0)
except ValueError:
    CAM_RATIO = 0.32

# Stills sent to Gemini, and their width. 1024px reads a small overlay's edges.
SAMPLES = 4
SAMPLE_WIDTH = 1024

# Sanity limits for a returned box, as fractions of the frame.
MIN_BOX_SIDE = 0.05     # narrower/shorter than this is a logo or an icon
MAX_BOX_AREA = 0.40     # bigger than this is not an overlay, it is the shot
AGREE_IOU = 0.5         # two frames' boxes this similar are the same overlay

PROMPT = """
Each image is a still from a recorded gaming livestream, in order.

Many streamers composite their live webcam (a camera filming the real streamer)
into a rectangle on top of the gameplay, often in a corner.

For each image, answer:
- has_webcam: true only if such a live webcam overlay of a real person is
  visible. In-game characters, cutscenes, avatars/VTubers, photos, chat boxes,
  alerts, donation pop-ups and channel logos are NOT a webcam.
- box_2d: the bounding box of the WHOLE webcam rectangle (its outer edges,
  including the room behind the person, not just the face), as
  [ymin, xmin, ymax, xmax] normalised to 0-1000. Use [0, 0, 0, 0] when
  has_webcam is false.

Return one entry per image, with "frame" set to the image number starting at 0.
"""


def _iou(a, b):
    ax, ay, aw, ah = a
    bx, by, bw, bh = b
    ix = max(0, min(ax + aw, bx + bw) - max(ax, bx))
    iy = max(0, min(ay + ah, by + bh) - max(ay, by))
    inter = ix * iy
    union = aw * ah + bw * bh - inter
    return inter / union if union > 0 else 0.0


def box_from_2d(box_2d, frame_w, frame_h):
    """Gemini's [ymin, xmin, ymax, xmax] (0-1000) -> pixel [x, y, w, h], or None."""
    try:
        ymin, xmin, ymax, xmax = (float(v) for v in box_2d[:4])
    except (TypeError, ValueError):
        return None
    ymin, ymax = sorted((max(0.0, min(1000.0, ymin)), max(0.0, min(1000.0, ymax))))
    xmin, xmax = sorted((max(0.0, min(1000.0, xmin)), max(0.0, min(1000.0, xmax))))
    x, y = xmin / 1000.0 * frame_w, ymin / 1000.0 * frame_h
    w, h = (xmax - xmin) / 1000.0 * frame_w, (ymax - ymin) / 1000.0 * frame_h
    if w < MIN_BOX_SIDE * frame_w or h < MIN_BOX_SIDE * frame_h:
        return None
    if w * h > MAX_BOX_AREA * frame_w * frame_h:
        return None
    return [x, y, w, h]


def consensus_box(boxes, frame_w, frame_h):
    """The box most frames agree on (median of the agreeing group), or None.

    One stray answer (a frame where the model boxed a character) must not move
    the crop, and a single answer alone is not trusted."""
    import numpy as np

    boxes = [b for b in boxes if b]
    if len(boxes) < 2:
        return None
    best = []
    for b in boxes:
        group = [o for o in boxes if _iou(b, o) >= AGREE_IOU]
        if len(group) > len(best):
            best = group
    if len(best) < 2:
        return None
    x, y, w, h = (float(np.median([b[i] for b in best])) for i in range(4))
    x, y = max(0.0, x), max(0.0, y)
    w, h = min(w, frame_w - x), min(h, frame_h - y)
    ix, iy, iw, ih = (int(round(v)) for v in (x, y, w, h))
    return (ix - ix % 2, iy - iy % 2, iw - iw % 2, ih - ih % 2)


def _sample_frames(video_path, n=SAMPLES):
    """(frame_w, frame_h, [jpeg bytes]) for n stills spread over the clip."""
    import cv2
    from layout_picker import _encode_frame

    cap = cv2.VideoCapture(video_path)
    if not cap.isOpened():
        return 0, 0, []
    try:
        total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
        frame_w = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
        frame_h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
        jpgs = []
        for k in range(n):
            # 10%..90%: skip the very ends, where a cut or a fade sits.
            cap.set(cv2.CAP_PROP_POS_FRAMES, int(total * (0.1 + 0.8 * k / max(1, n - 1))))
            ok, frame = cap.read()
            if ok and frame is not None and frame.mean() >= 16:
                jpg = _encode_frame(frame, SAMPLE_WIDTH)
                if jpg:
                    jpgs.append(jpg)
        return frame_w, frame_h, jpgs
    finally:
        cap.release()


def detect_facecam(video_path):
    """The webcam overlay's pixel box (x, y, w, h) in this clip, or None.

    None covers "no webcam" and "could not ask" alike: either way the clip keeps
    the normal layouts, which is a safe result for a stream without a camera."""
    if not ENABLED:
        return None
    fixed = fixed_box_for(video_path)
    if fixed:
        print(f"   🎮 Webcam box from cam_boxes.json: {fixed}")
        return fixed
    api_key = os.getenv("GEMINI_API_KEY")
    if not api_key:
        print("   ⚠️ Gameplay layout needs GEMINI_API_KEY to find the webcam.")
        return None
    frame_w, frame_h, jpgs = _sample_frames(video_path)
    if len(jpgs) < 2:
        print("   ⚠️ Gameplay layout: too few readable frames to find the webcam.")
        return None

    from typing import List
    from pydantic import BaseModel
    from google import genai
    from google.genai import types as genai_types
    import gemini_worker

    class FacecamFrame(BaseModel):
        frame: int
        has_webcam: bool
        box_2d: List[int]

    class FacecamResponse(BaseModel):
        frames: List[FacecamFrame]

    parts = []
    for n, jpg in enumerate(jpgs):
        parts.append(f"Image {n}:")
        parts.append(genai_types.Part.from_bytes(data=jpg, mime_type="image/jpeg"))
    model_name = os.environ.get("GEMINI_MODEL") or "gemini-3.1-flash-lite"
    client = genai.Client(api_key=api_key)
    raw = None
    for attempt in range(3):  # 503 "high demand" is common and passes quickly
        try:
            response = client.models.generate_content(
                model=model_name,
                contents=parts + [PROMPT],
                config=genai_types.GenerateContentConfig(
                    response_mime_type="application/json",
                    response_schema=FacecamResponse,
                ))
            gemini_worker.raise_if_blocked(response)
            raw = (json.loads(response.text) or {}).get("frames") or []
            break
        except Exception as e:
            if attempt == 2:
                print(f"   ⚠️ Webcam check failed ({e}) — normal layouts.")
                return None
            import time
            time.sleep(4 * (attempt + 1))

    boxes = [box_from_2d(f.get("box_2d"), frame_w, frame_h)
             for f in raw if isinstance(f, dict) and f.get("has_webcam")]
    box = consensus_box(boxes, frame_w, frame_h)
    seen = sum(1 for b in boxes if b)
    if not box:
        print(f"   🎮 No webcam overlay found ({seen}/{len(jpgs)} frames) — normal layouts.")
        return None
    print(f"   🎮 Webcam overlay at {box} ({seen}/{len(jpgs)} frames agree)")
    refined = refine_box_with_face(video_path, box, frame_w, frame_h)
    if refined and refined != box:
        print(f"   🎮 Webcam box re-centred on the face: {refined}")
        return refined
    return box


CAM_BOXES_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "cam_boxes.json")


def fixed_box_for(video_path):
    """A streamer's fixed webcam box from cam_boxes.json, scaled to this video, or None.

    The channel is the folder after "live/" in the clip's path (live_clipper's
    output/live/<channel>/<session>/chunk_NNN/...)."""
    try:
        parts = os.path.normpath(os.path.abspath(video_path)).replace("\\", "/").split("/")
        if "live" not in parts:
            return None
        channel = parts[parts.index("live") + 1].lower()
        with open(CAM_BOXES_FILE, encoding="utf-8") as fh:
            boxes = json.load(fh)
        ref = boxes.get(channel)
        if not ref or len(ref) != 4:
            return None
        import cv2
        cap = cv2.VideoCapture(video_path)
        fw, fh_ = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)), int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
        cap.release()
        if not fw or not fh_:
            return None
        sx, sy = fw / 1920.0, fh_ / 1080.0
        x, y, w, h = ref[0] * sx, ref[1] * sy, ref[2] * sx, ref[3] * sy
        w, h = min(w, fw - x), min(h, fh_ - y)
        ix, iy, iw, ih = (int(round(v)) for v in (x, y, w, h))
        return (ix - ix % 2, iy - iy % 2, iw - iw % 2, ih - ih % 2)
    except Exception as e:
        print(f"   ⚠️ cam_boxes.json not used ({e})")
        return None


def _face_boxes(frame, region):
    """MediaPipe face boxes (x, y, w, h, score) in full-frame pixels inside region."""
    import mediapipe as mp
    rx, ry, rw, rh = region
    crop = frame[ry:ry + rh, rx:rx + rw]
    if crop.size == 0:
        return []
    import cv2
    rgb = cv2.cvtColor(crop, cv2.COLOR_BGR2RGB)
    with mp.solutions.face_detection.FaceDetection(
            model_selection=1, min_detection_confidence=0.5) as det:
        res = det.process(rgb)
    out = []
    for d in (res.detections or []):
        bb = d.location_data.relative_bounding_box
        out.append((rx + bb.xmin * rw, ry + bb.ymin * rh,
                    bb.width * rw, bb.height * rh, d.score[0] if d.score else 0))
    return out


def refine_box_with_face(video_path, box, frame_w, frame_h, n=SAMPLES):
    """Gemini sometimes boxes only part of a borderless cut-out webcam (e.g. just the
    top of the head). Look for the streamer's face in and around the box; when the
    face pokes out of the box, or the box is barely taller than the face, rebuild the
    box around the face at the webcam band's aspect. A normal framed webcam whose box
    already holds the face comfortably is returned unchanged. None on any failure."""
    try:
        import cv2
        import numpy as np
        bx, by, bw, bh = box
        # Search area: the box grown on every side (cut-outs sit in a corner, so
        # the real cam usually extends down/sideways from what Gemini boxed).
        gx, gy = bw * 1.0, bh * 1.2
        rx, ry = int(max(0, bx - gx)), int(max(0, by - gy))
        rx2, ry2 = int(min(frame_w, bx + bw + gx)), int(min(frame_h, by + bh + gy))
        region = (rx, ry, rx2 - rx, ry2 - ry)
        cap = cv2.VideoCapture(video_path)
        total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
        faces = []
        for k in range(n):
            cap.set(cv2.CAP_PROP_POS_FRAMES, int(total * (0.1 + 0.8 * k / max(1, n - 1))))
            ok, frame = cap.read()
            if not ok or frame is None:
                continue
            found = _face_boxes(frame, region)
            if found:
                # The face nearest the Gemini box centre is the streamer.
                cxb, cyb = bx + bw / 2, by + bh / 2
                faces.append(min(found, key=lambda f: (f[0] + f[2] / 2 - cxb) ** 2
                                 + (f[1] + f[3] / 2 - cyb) ** 2))
        cap.release()
        if len(faces) < 2:
            return None
        fx, fy, fw, fh = (float(np.median([f[i] for f in faces])) for i in range(4))
        inside = (fx >= bx - 2 and fy >= by - 2 and fx + fw <= bx + bw + 2
                  and fy + fh <= by + bh + 2)
        if inside and bh >= 2.0 * fh:
            return None  # Gemini's box already frames the face well
        # Band aspect (out 1080x1920 with the cam band at CAM_RATIO of the height).
        ratio = CAM_RATIO if 0.1 <= CAM_RATIO <= 0.6 else 0.32
        aspect = 1080.0 / (ratio * 1920.0)
        w = min(frame_w, max(bw, 2.6 * fw))
        h = w / aspect
        if h > frame_h:
            h = frame_h
            w = h * aspect
        cx, cy = fx + fw / 2, fy + fh / 2
        x = min(max(0.0, cx - w / 2), frame_w - w)
        y = min(max(0.0, cy - 0.42 * h), frame_h - h)
        ix, iy, iw, ih = (int(round(v)) for v in (x, y, w, h))
        return (ix - ix % 2, iy - iy % 2, iw - iw % 2, ih - ih % 2)
    except Exception as e:  # never break a render over this refinement
        print(f"   ⚠️ Webcam face check skipped ({e})")
        return None


def _even(v):
    v = int(round(v))
    return v - v % 2


def gameplay_geometry(orig_w, orig_h, out_w, out_h, box, centre=0.5):
    """Crops for the two bands: ((cam crop), cam_h, (game crop), game_h).

    Each crop is (x, y, w, h) in source pixels, already at its band's aspect so
    the scale is uniform."""
    bx, by, bw, bh = box
    if 0.1 <= CAM_RATIO <= 0.6:
        cam_h = _even(CAM_RATIO * out_h)
    else:
        cam_h = out_w * bh / float(bw)
        cam_h = _even(max(CAM_MIN_RATIO * out_h, min(CAM_MAX_RATIO * out_h, cam_h)))
    game_h = out_h - cam_h

    # Webcam crop: stays INSIDE the box (widening it would pull in gameplay).
    # When the box is taller than the band, keep its upper part: faces sit high.
    target = out_w / float(cam_h)
    if bw / float(bh) > target:
        cw, ch = bh * target, bh
        cx, cy = bx + (bw - cw) / 2.0, by
    else:
        cw, ch = bw, bw / target
        cx, cy = bx, by + (bh - ch) * 0.3
    cam = (_even(cx), _even(cy), max(2, _even(cw)), max(2, _even(ch)))

    # Gameplay crop: full source height at the band's aspect, around `centre`.
    target = out_w / float(game_h)
    gh = float(orig_h)
    gw = gh * target
    if gw > orig_w:
        gw, gh = float(orig_w), orig_w / target
    gx = centre * orig_w - gw / 2.0
    gx = max(0.0, min(gx, orig_w - gw))
    # Keep the original small webcam out of the gameplay band when there is room
    # to: showing the streamer twice reads as a mistake.
    if gx < bx + bw and gx + gw > bx:
        if bx + bw / 2.0 < orig_w / 2.0 and bx + bw + gw <= orig_w:
            gx = max(gx, float(bx + bw))
        elif bx + bw / 2.0 >= orig_w / 2.0 and bx - gw >= 0:
            gx = min(gx, float(bx - gw))
    gy = (orig_h - gh) / 2.0
    game = (_even(gx), _even(gy), max(2, _even(gw)), max(2, _even(gh)))
    return cam, cam_h, game, game_h


def game_band_fraction(orig_w, orig_h, out_w, out_h, box):
    """Share of the source width the gameplay band shows (for the action centre)."""
    _cam, _ch, game, _gh = gameplay_geometry(orig_w, orig_h, out_w, out_h, box)
    return game[2] / float(orig_w)


def caption_seam(orig_w, orig_h, out_w, out_h, box):
    """Frame fraction of the line between gameplay and webcam when the webcam
    is at the bottom (captions sit just above it, off the streamer's face), or
    None when the webcam is on top (captions stay at the bottom, over gameplay)."""
    if CAM_POSITION != "bottom":
        return None
    _cam, cam_h, _game, game_h = gameplay_geometry(orig_w, orig_h, out_w, out_h, box)
    return round(game_h / float(out_h), 4)


def gameplay_filtergraph(orig_w, orig_h, out_w, out_h, box, centre=0.5):
    """Webcam band and gameplay band stacked (crop/scale/vstack only, so the
    GPU render reads it)."""
    (cx, cy, cw, ch), cam_h, (gx, gy, gw, gh), game_h = gameplay_geometry(
        orig_w, orig_h, out_w, out_h, box, centre)
    order = "[cam][game]" if CAM_POSITION != "bottom" else "[game][cam]"
    return (
        f"[0:v]split=2[ca][ga];"
        f"[ca]crop=w={cw}:h={ch}:x={cx}:y={cy},scale={out_w}:{cam_h}[cam];"
        f"[ga]crop=w={gw}:h={gh}:x={gx}:y={gy},scale={out_w}:{game_h}[game];"
        f"{order}vstack=inputs=2,pad={out_w}:{out_h}:0:0,setsar=1[v]"
    )
