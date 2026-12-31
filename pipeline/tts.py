"""Narration with Kokoro (Apache-2.0 weights, runs on CPU). Word timings come from the model itself, so captions need no Whisper pass."""
import os
import re
from pathlib import Path

import numpy as np

MODELS = Path(os.environ.get("KOKORO_DIR", Path(__file__).resolve().parent.parent / "vendor/kokoro"))
SR = 24000
_k = None


def _model():
    global _k
    if _k is None:
        from kokoro_onnx import Kokoro

        _k = Kokoro(str(MODELS / "kokoro-v1.0.onnx"), str(MODELS / "voices-v1.0.bin"))
    return _k


def _trim(a, thr=.004):
    i = np.where(np.abs(a) > thr)[0]
    return (0, len(a)) if len(i) == 0 else (max(0, i[0] - 240), min(len(a), i[-1] + 1200))


def speak(text, voice="af_heart", speed=1.1, lang="en-us"):
    """Returns (samples, words) with words = [{'w', 't0', 't1'}] in seconds."""
    k = _model()
    text = re.sub(r"\s+", " ", text).strip()
    audio, sr, tm = k.create_timed(text, voice=voice, speed=speed, lang=lang)
    assert sr == SR
    groups, cur = [], None
    for x in tm:
        if x.phoneme == " ":
            if cur:
                groups.append(cur)
            cur = None
            continue
        if not re.match(r"\w|[ˈˌəɪʊɛɔæɑʌɜɚɝθðʃʒŋɹɾʔ]", x.phoneme) and cur is None:
            continue
        cur = [x.start, x.end] if cur is None else [cur[0], x.end if re.match(r"\w|[^\W]|ˈ", x.phoneme) or x.phoneme not in ".,!?;:—…" else cur[1]]
    if cur:
        groups.append(cur)
    words = [w for w in text.split(" ") if re.search(r"\w", w)]
    if len(groups) != len(words):
        # The phonemizer sometimes joins or splits words; map proportionally by letters instead.
        a, b = groups[0][0], groups[-1][1]
        L = np.cumsum([0] + [len(re.sub(r"\W", "", w)) + 1.5 for w in words])
        src = np.linspace(0, 1, len(groups) + 1)
        edges = np.array([g[0] for g in groups] + [b])
        q = np.interp(L / L[-1], src, edges)
        groups = [[q[i], q[i + 1]] for i in range(len(words))]
    s, e = _trim(audio)
    off = s / SR
    out = audio[s:e]
    return out.astype(np.float32), [{"w": w, "t0": max(0.0, float(g[0] - off)), "t1": max(0.02, float(g[1] - off))} for w, g in zip(words, groups)]
