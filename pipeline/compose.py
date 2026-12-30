"""Frames + narration + captions + effects -> finished 1080x1920 MP4."""
import multiprocessing
import os
import re
import subprocess
from pathlib import Path

import numpy as np
import soundfile as sf
from PIL import Image, ImageDraw, ImageFilter, ImageFont

from . import audio

ROOT = Path(__file__).resolve().parent.parent
W, H = 1080, 1920
SMALL = {"a", "an", "of", "the", "to", "is", "it", "in", "on", "at", "by", "so", "or", "and", "for", "your", "you", "as", "if"}


def caption_groups(words, min_len=.24):
    """One word at a time like the reference style, but tiny words ride along with the next so nothing flickers."""
    out, buf = [], []
    for i, w in enumerate(words):
        buf.append(w)
        txt = " ".join(x["w"] for x in buf)
        end = words[i + 1]["t0"] if i + 1 < len(words) else w["t1"] + .15
        plain = re.sub(r"[^a-z0-9']", "", w["w"].lower())
        stop = re.search(r"[.!?,;:]$", w["w"])
        if i + 1 < len(words) and not stop and (plain in SMALL or end - buf[0]["t0"] < min_len) and len(txt) < 12:
            continue
        out.append((txt, buf[0]["t0"], end))
        buf = []
    return out


class Captions:
    def __init__(self, font=None, size=118, accent="#ffe13a"):
        self.path = str(font or ROOT / "assets/fonts/caption.ttf")
        self.size, self.accent, self.cache = size, accent, {}

    def image(self, text, hot):
        k = (text, hot)
        if k not in self.cache:
            t = re.sub(r"[^\w\s'%?!$-]", "", text).upper().strip()
            size = self.size
            while True:
                f = ImageFont.truetype(self.path, size)
                x0, y0, x1, y1 = f.getbbox(t, stroke_width=16)
                if x1 - x0 <= W * .88 or size < 50:
                    break
                size -= 6
            im = Image.new("RGBA", (x1 - x0 + 60, y1 - y0 + 60), (0, 0, 0, 0))
            d = ImageDraw.Draw(im)
            o = (30 - x0, 30 - y0)
            sh = Image.new("RGBA", im.size, (0, 0, 0, 0))
            ImageDraw.Draw(sh).text((o[0], o[1] + 8), t, font=f, fill=(0, 0, 0, 170), stroke_width=16, stroke_fill=(0, 0, 0, 170))
            im = Image.alpha_composite(im, sh.filter(ImageFilter.GaussianBlur(7)))
            d = ImageDraw.Draw(im)
            d.text(o, t, font=f, fill=self.accent if hot else "#ffffff", stroke_width=15, stroke_fill="#000000")
            self.cache[k] = im
        return self.cache[k]

    def draw(self, frame, text, age, hot, y=.735):
        im = self.image(text, hot)
        x = min(1, age / .10)
        s = .72 + .28 * (1 - (1 - x) ** 3) + .07 * np.sin(np.pi * min(1, age / .17))
        im = im.resize((max(1, int(im.width * s)), max(1, int(im.height * s))), Image.BICUBIC)
        frame.paste(im, ((W - im.width) // 2, int(H * y - im.height / 2)), im)


yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
RAD = np.sqrt(((xx - W / 2) / (W * .62)) ** 2 + ((yy - H * .46) / (H * .56)) ** 2)
VIG = (1 - .20 * np.clip(RAD - .45, 0, 1) ** 1.5)[..., None]
del yy, xx


def motion(img, kind, k):
    """k in 0..1: strength of the transition smear."""
    if k <= 0:
        return img
    if kind == "whip":
        n = 9
        span = int(W * .55 * k)
        a = np.asarray(img, np.float32)
        acc = np.zeros_like(a)
        for i in range(n):
            acc += np.roll(a, int(span * (i / (n - 1) - .5) + span * .3), axis=1)
        return Image.fromarray((acc / n).astype(np.uint8))
    if kind == "zoom":
        n, acc = 8, np.zeros((H, W, 3), np.float32)
        for i in range(n):
            z = 1 + .55 * k * (i + 1) / n
            w, h = int(W / z), int(H / z)
            acc += np.asarray(img.crop(((W - w) // 2, (H - h) // 2, (W + w) // 2, (H + h) // 2)).resize((W, H), Image.BILINEAR), np.float32)
        return Image.fromarray((acc / n).astype(np.uint8))
    if kind == "flash":
        a = np.asarray(img, np.float32)
        return Image.fromarray((a + (255 - a) * .85 * k).astype(np.uint8))
    return img


def effects(img, fx, t, dur):
    for e in fx:
        t0 = e.get("t", 0)
        t1 = min(e.get("until", dur), dur)
        if t < t0:
            continue
        if e["type"] == "flash":
            k = max(0, 1 - (t - t0) / .22)
            if k > 0:
                a = np.asarray(img, np.float32)
                img = Image.fromarray((a + (255 - a) * .75 * k * k).astype(np.uint8))
        else:
            p = np.clip((t - t0) / max(.05, t1 - t0), 0, 1) * e.get("to", 1)
            if e["type"] == "darken":
                img = Image.fromarray((np.asarray(img, np.float32) * (1 - p)).astype(np.uint8))
            elif e["type"] == "tunnel":
                b = img.resize((W // 6, H // 6), Image.BILINEAR).filter(ImageFilter.GaussianBlur(5)).resize((W, H), Image.BILINEAR)
                pulse = .06 * np.sin(t * 7) * p
                m = np.clip((RAD - (1.25 - 1.25 * p + pulse)) / .5, 0, 1)[..., None]
                mix = p ** .8 * .85
                a = np.asarray(img, np.float32) * (1 - mix) + np.asarray(b, np.float32) * mix
                img = Image.fromarray((a * (1 - m) * (1 - .25 * p)).astype(np.uint8))
            elif e["type"] == "shake":
                d = 26 * e.get("power", 1) * np.exp(-(t - t0) * 6)
                img = img.transform((W, H), Image.AFFINE, (1, 0, d * np.sin(t * 70), 0, 1, d * np.cos(t * 83)), Image.BILINEAR)
            elif e["type"] == "cold":
                a = np.asarray(img, np.float32)
                g = a.mean(2, keepdims=True) * np.array([.78, .95, 1.2], np.float32)
                img = Image.fromarray(np.clip(a * (1 - .6 * p) + g * .6 * p, 0, 255).astype(np.uint8))
    return img


def hot_words(board):
    """Numbers and the board's keywords get the accent colour."""
    k = {re.sub(r"\W", "", w.lower()) for w in board.get("keywords", [])}
    nums = {"two", "three", "four", "five", "six", "seven", "eight", "nine", "ten", "twenty", "thirty", "hundred", "thousand", "million", "billion", "percent", "zero"}
    return k | nums


def compose(board, frames_dir, voices, out, seed=0, crf=17, preset="medium"):
    fps = board["fps"]
    frames_dir, out = Path(frames_dir), Path(out)
    wav = out.with_suffix(".wav")
    sf.write(wav, audio.mix(board, voices, seed=seed), audio.SR)
    cmd = ["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(fps), "-i", "-", "-i", str(wav),
           "-af", "loudnorm=I=-14:TP=-1.5:LRA=9", "-ar", "48000", "-c:v", "libx264", "-preset", preset, "-crf", str(crf), "-pix_fmt", "yuv420p", "-profile:v", "high",
           "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709", "-g", str(fps), "-c:a", "aac", "-b:a", "192k", "-shortest", "-movflags", "+faststart", str(out)]
    p = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    jobs = [(si, f) for si, s in enumerate(board["scenes"]) for f in range(int(round(s["duration"] * fps)))]
    # Frames are finished on all cores and written in order.
    with multiprocessing.get_context("spawn").Pool(min(4, os.cpu_count() or 1), _start, (board, str(frames_dir))) as pool:
        for raw in pool.imap(_frame, jobs, chunksize=4):
            p.stdin.write(raw)
    p.stdin.close()
    if p.wait():
        raise RuntimeError("ffmpeg failed")
    wav.unlink()
    return out


_S = {}


def _start(board, frames_dir):
    _S.update(board=board, dir=Path(frames_dir), cap=Captions(accent=board.get("accent", "#ffe13a")), hot=hot_words(board), groups=[caption_groups(s["words"]) for s in board["scenes"]])


def _frame(job, k=5):
    si, f = job
    board, fps = _S["board"], _S["board"]["fps"]
    s = board["scenes"][si]
    n = int(round(s["duration"] * fps))
    prev = board["scenes"][si - 1].get("transition", "cut") if si else "cut"
    nxt = s.get("transition", "cut") if si < len(board["scenes"]) - 1 else "cut"
    im = Image.open(_S["dir"] / str(si) / f"{f:05d}.jpg").convert("RGB")
    if im.size != (W, H):
        im = im.resize((W, H), Image.LANCZOS).filter(ImageFilter.UnsharpMask(1.6, 55, 2))
    t = f / fps
    im = effects(im, s.get("fx", []), t, s["duration"])
    if f < k and prev in ("whip", "zoom", "flash"):
        im = motion(im, prev, (1 - f / k) ** 2)
    if n - f <= k and nxt in ("whip", "zoom", "flash"):
        im = motion(im, nxt, (1 - (n - 1 - f) / k) ** 2)
    im = Image.fromarray((np.asarray(im, np.float32) * VIG).astype(np.uint8))
    for txt, a, b in _S["groups"][si]:
        if a <= t < b:
            hot = any(re.sub(r"\W", "", w.lower()) in _S["hot"] for w in txt.split())
            _S["cap"].draw(im, txt, t - a, hot, y=.29 if s.get("captions") == "top" else .735)
            break
    return np.asarray(im).tobytes()
