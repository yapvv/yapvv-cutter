import json
import math
import os
import subprocess
import tempfile
import uuid
from pathlib import Path

from editor import captions


def run(args, **kwargs):
    proc = subprocess.run([str(x) for x in args], capture_output=True, text=True,
                          encoding="utf-8", errors="replace", **kwargs)
    if proc.returncode:
        raise RuntimeError(proc.stderr.strip()[-2200:] or f"Ошибка запуска {args[0]}")
    return proc.stdout


def probe(path):
    data = json.loads(run(["ffprobe", "-v", "error", "-show_format", "-show_streams",
                           "-of", "json", path]))
    video = next((s for s in data["streams"] if s["codec_type"] == "video"
                  and not s.get("disposition", {}).get("attached_pic")), None)
    if not video or not any(s["codec_type"] == "audio" for s in data["streams"]):
        raise ValueError("Для анализа выберите видео со звуковой дорожкой.")
    seconds = min(float(data["format"]["duration"]), float(video.get("duration") or data["format"]["duration"]))
    if not math.isfinite(seconds) or seconds < 20:
        raise ValueError("Видео должно длиться не менее 20 секунд.")
    return seconds, video["index"]


def track(path, clip, stream):
    """Координаты лица с учётом движения рта и устойчивости предыдущей цели."""
    import cv2
    import numpy as np

    detector = cv2.CascadeClassifier(cv2.data.haarcascades + "haarcascade_frontalface_default.xml")

    # Обе оси нормализованы, геометрия исходника восстанавливается перед детекцией.
    info = json.loads(run(["ffprobe", "-v", "error", "-show_streams", "-of", "json", path]))
    v = next(s for s in info["streams"] if s["index"] == stream)
    from fractions import Fraction
    sar = v.get("sample_aspect_ratio", "1:1")
    ratio = v["width"] / v["height"] * (float(Fraction(sar.replace(":", "/"))) if sar not in ("N/A", "0:1", None) else 1)
    rot = next((s.get("rotation", 0) for s in v.get("side_data_list", []) if "rotation" in s), 0)
    if int(rot) % 180:
        ratio = 1 / ratio
    w = max(32, round(min(480, 480 * ratio)))
    h = max(32, round(min(480, 480 / ratio)))
    duration = clip["end"] - clip["start"]
    args = ["ffmpeg", "-v", "error", "-ss", str(clip["start"]), "-i", path, "-t", str(duration),
            "-map", f"0:{stream}", "-vf", f"fps=4,scale={w}:{h},format=gray", "-an", "-f", "rawvideo", "-"]
    points, prior, memory = [], [], (.5, .5)
    with tempfile.TemporaryFile() as errors, subprocess.Popen(args, stdout=subprocess.PIPE, stderr=errors) as proc:
        n = 0
        while True:
            raw = proc.stdout.read(w*h)
            if len(raw) != w*h:
                break
            frame = np.frombuffer(raw, np.uint8).reshape(h, w)
            faces = []
            for x, y, fw, fh in detector.detectMultiScale(frame, 1.12, 5, minSize=(18, 18)):
                cx, cy = (x+fw*.5)/w, (y+fh*.55)/h
                mouth = cv2.resize(frame[y+fh*2//3:y+fh*9//10, x+fw//4:x+fw*3//4], (24, 12))
                mouth = mouth.astype("float32") - mouth.mean()
                near = sorted(prior, key=lambda p: abs(p[0]-cx)+abs(p[1]-cy))
                motion = 0
                if near and abs(near[0][0]-cx)+abs(near[0][1]-cy) < .13:
                    motion = min(28, np.abs(mouth-near[0][2]).mean()) + .45*near[0][3]
                confidence = motion + 8*fw/w + (5 if abs(cx-memory[0]) < .13 else 0)
                faces.append((cx, cy, mouth, motion, confidence))
            if faces:
                target = max(faces, key=lambda face: face[4])
                memory = target[:2]
            prior = faces
            if n % 4 == 0:
                points.append((n/4, *memory))
            n += 1
        if proc.wait():
            errors.seek(0)
            raise RuntimeError(errors.read().decode(errors="replace")[-1200:])
    return points or [(0, .5, .5)]


def coordinate(points, axis):
    base = points[0][axis]
    terms = [f"{base:.4f}"]
    previous = base
    for t, *values in points[1:]:
        current = values[axis-1]
        if abs(current-previous) >= .025:
            terms.append(f"{current-previous:+.4f}*clip((t-{t-1:.2f})/1,0,1)")
            previous = current
    return "".join(terms)


def render(path, stream, segments, clip, style, mode, output, preview=False):
    path, output = Path(path).resolve(), Path(output).resolve()
    crop = clip.get("look", {}).get("crop", {})
    mode = {"auto":"По говорящему","center":"По центру","manual":"Вручную"}.get(crop.get("mode"),mode)
    zoom = max(1,min(2.5,float(crop.get("zoom",1)))) if mode=="Вручную" else 1
    points = track(path, clip, stream) if mode == "По говорящему" else [(0, .5, .5)]
    xx, yy = coordinate(points, 1), coordinate(points, 2)
    if mode == "Вручную":
        x,y = (max(0,min(1,float(crop.get(axis,.5)))) for axis in ("x","y"))
        xx=f"{x}*(1-ow/iw)+ow/iw/2"
        yy=f"{y}*(1-oh/ih)+oh/ih/2"
    ow, oh = (540, 960) if preview else (1080, 1920)
    filters = ("scale='trunc(iw*sar/2)*2':ih,setsar=1,"
               f"crop=w='max(2,trunc(min(iw,ih*9/16)/{zoom}/2)*2)':h='max(2,trunc(min(ih,iw*16/9)/{zoom}/2)*2)':"
               f"x='clip(iw*({xx})-ow/2,0,iw-ow)':y='clip(ih*({yy})-oh/2,0,ih-oh)',"
               f"scale={ow}:{oh},setsar=1,fps=30,ass=captions.ass")
    output.parent.mkdir(parents=True, exist_ok=True)
    part = output.with_name((os.getenv("CUTTER_RENDER_TOKEN") or uuid.uuid4().hex) + ".part.mp4")
    try:
        with tempfile.TemporaryDirectory() as temp:
            captions(Path(temp)/"captions.ass", segments, clip, style)
            run(["ffmpeg", "-nostdin", "-v", "error", "-ss", str(clip["start"]), "-i", path,
                 "-t", f'{clip["end"]-clip["start"]:.3f}', "-map", f"0:{stream}", "-map", "0:a:0",
                 "-vf", filters, "-c:v", "libx264", "-preset", "veryfast", "-crf", "22" if preview else "19",
                 "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart", part], cwd=temp)
        os.replace(part, output)
    finally:
        part.unlink(missing_ok=True)

