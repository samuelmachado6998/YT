"""Automatic technical checks. A video that fails any hard check is never uploaded."""
import json
import re
import subprocess

import numpy as np


def _run(*a):
    return subprocess.run(a, capture_output=True, text=True)


def frames(path, fps=6, w=54, h=96):
    r = subprocess.run(["ffmpeg", "-loglevel", "error", "-i", str(path), "-vf", f"fps={fps},scale={w}:{h}", "-f", "rawvideo", "-pix_fmt", "gray", "-"], capture_output=True)
    return np.frombuffer(r.stdout, np.uint8).reshape(-1, h, w).astype(np.float32)


def check(path, board=None):
    """Returns (ok, report)."""
    err, warn = [], []
    j = json.loads(_run("ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", str(path)).stdout or "{}")
    v = next((s for s in j.get("streams", []) if s["codec_type"] == "video"), None)
    a = next((s for s in j.get("streams", []) if s["codec_type"] == "audio"), None)
    if not v or not a:
        return False, {"errors": ["missing video or audio stream"], "warnings": []}
    dur = float(j["format"]["duration"])
    n, d = map(int, v["r_frame_rate"].split("/"))
    if (v["width"], v["height"]) != (1080, 1920):
        err.append(f"resolution {v['width']}x{v['height']}")
    if n / d < 29.9:
        err.append(f"fps {n / d:.2f}")
    if not 25 <= dur <= 60:
        err.append(f"duration {dur:.1f}s outside 25-60s")
    if board and abs(dur - board["seconds"]) > .4:
        err.append(f"duration {dur:.2f}s does not match storyboard {board['seconds']:.2f}s")
    g = frames(path)
    mean = g.mean((1, 2))
    dark = longest(mean < 10) / 6
    if dark > 1.2:
        err.append(f"{dark:.1f}s of black")
    top = g[:, : 62]  # above the captions, so moving text cannot hide a frozen picture
    mv = np.abs(np.diff(top, axis=0)).mean((1, 2))
    still = longest(mv < .12) / 6
    if still > 1.5:
        err.append(f"picture frozen for {still:.1f}s")
    if mv.mean() < .6:
        warn.append(f"little movement overall ({mv.mean():.2f})")
    e = _run("ffmpeg", "-hide_banner", "-i", str(path), "-af", "ebur128=peak=true", "-f", "null", "-").stderr
    I = re.findall(r"I:\s+(-?[\d.]+) LUFS", e)
    P = re.findall(r"Peak:\s+(-?[\d.]+|-inf) dBFS", e)
    lufs = float(I[-1]) if I else -99
    if not -18 <= lufs <= -11:
        err.append(f"loudness {lufs} LUFS")
    if P and P[-1] != "-inf" and float(P[-1]) > -.1:
        warn.append(f"true peak {P[-1]} dBFS")
    rep = dict(seconds=round(dur, 2), fps=n / d, size=f"{v['width']}x{v['height']}", lufs=lufs, motion=round(float(mv.mean()), 2), megabytes=round(int(j["format"]["size"]) / 1e6, 1), errors=err, warnings=warn)
    return not err, rep


def longest(m):
    best = cur = 0
    for x in m:
        cur = cur + 1 if x else 0
        best = max(best, cur)
    return best
