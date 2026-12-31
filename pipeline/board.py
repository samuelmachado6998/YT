"""Storyboard helpers: load, validate, and turn anchors such as "@stops+0.2" or "50%" into seconds."""
import json
import re
import unicodedata

TIME_KEYS = ("t", "until")
plain = lambda s: unicodedata.normalize("NFKD", s.lower()).encode("ascii", "ignore").decode()   # "Coração" -> "coracao"
norm = lambda w: re.sub(r"[^a-z0-9]", "", plain(w))


class BoardError(ValueError):
    pass


def prune(node):
    """Drops empty (null) fields, which the model sometimes writes instead of leaving them out."""
    if isinstance(node, dict):
        return {k: prune(v) for k, v in node.items() if v is not None}
    if isinstance(node, list):
        return [prune(x) for x in node if x is not None]
    return node


def when(v, words, dur):
    if isinstance(v, (int, float)):
        return float(v)
    s = str(v).strip()
    m = re.fullmatch(r"(-?\d+(?:\.\d+)?)%", s)
    if m:
        return float(m[1]) / 100 * dur
    m = re.fullmatch(r"@((?:[^+\-#]|-(?=[A-Za-z]))+)(?:#(\d+))?([+-]\d*\.?\d+)?", s)
    if m:
        hits = [w for w in words if norm(w["w"]) == norm(m[1])]
        if not hits:
            raise BoardError(f"anchor {s!r}: word not in narration {' '.join(w['w'] for w in words)!r}")
        return max(0.0, hits[min(int(m[2] or 1), len(hits)) - 1]["t0"] + float(m[3] or 0))
    try:
        return float(s)
    except ValueError:
        raise BoardError(f"bad time {v!r}") from None


def resolve(node, words, dur):
    """Deep copy with every time field in seconds."""
    if isinstance(node, dict):
        return {k: (when(v, words, dur) if k in TIME_KEYS and not isinstance(v, (dict, list)) else resolve(v, words, dur)) for k, v in node.items()}
    if isinstance(node, list):
        return [resolve(x, words, dur) for x in node]
    return node


def time_board(board, narrate, lead=.10, tail=.22):
    """Runs TTS for every scene and returns (timed board, [audio per scene])."""
    out = {**board, "fps": board.get("fps", 30), "scenes": []}
    audio, clock = [], 0.0
    fps = out["fps"]
    for i, s in enumerate(board["scenes"]):
        a, words = narrate(s["narration"])
        last = i == len(board["scenes"]) - 1
        dur = lead + len(a) / 24000 + s.get("hold", 0) + (.05 if last else tail)
        dur = round(dur * fps) / fps
        words = [{"w": w["w"], "t0": w["t0"] + lead, "t1": w["t1"] + lead} for w in words]
        r = resolve({k: v for k, v in s.items() if k not in ("narration", "description")}, words, dur)
        r.update(narration=s["narration"], description=s.get("description", ""), words=words, duration=dur, start=clock, lead=lead)
        clock += dur
        out["scenes"].append(r)
        audio.append(a)
    out["seconds"] = clock
    return out, audio


def load(path):
    with open(path) as f:
        return json.load(f)
