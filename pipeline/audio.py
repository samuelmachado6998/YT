"""Original music and sound effects, synthesised in code. Nothing is sampled, so there is nothing to license or claim."""
import numpy as np
from scipy.signal import butter, fftconvolve, lfilter, sosfilt

SR = 44100
rng = np.random.default_rng(7)


def T(d):
    return np.arange(int(d * SR)) / SR


def bp(x, lo=None, hi=None, order=2):
    if lo and hi:
        s = butter(order, [lo, hi], "band", fs=SR, output="sos")
    elif lo:
        s = butter(order, lo, "high", fs=SR, output="sos")
    else:
        s = butter(order, hi, "low", fs=SR, output="sos")
    return sosfilt(s, x)


def sweep(f0, f1, d, curve=1.0):
    t = T(d)
    f = f0 + (f1 - f0) * (t / d) ** curve
    return np.sin(2 * np.pi * np.cumsum(f) / SR)


def env(n, a=.005, r=.1, curve=4.0):
    t = np.arange(n) / SR
    return np.minimum(1, t / a) * np.exp(-t / r * curve / 4)


def moving_noise(d, f0, f1, width=.6):
    """Noise whose colour glides from f0 to f1: crossfaded band-passed layers."""
    n = int(d * SR)
    x = rng.normal(0, 1, n)
    fs = np.geomspace(f0, f1, 7)
    pos = np.linspace(0, 6, n)
    out = np.zeros(n)
    for i, f in enumerate(fs):
        w = np.clip(1 - np.abs(pos - i), 0, 1)
        out += bp(x, f * (1 - width / 2), min(f * (1 + width / 2), SR * .45)) * w
    return out


def verb(x, d=1.2, wet=.25):
    n = int(d * SR)
    ir = rng.normal(0, 1, n) * np.exp(-np.arange(n) / SR * 5 / d)
    ir = bp(ir, 200, 6000)
    y = fftconvolve(np.pad(x, (0, n)), ir)[: len(x) + n]
    return np.pad(x, (0, n)) + wet * y / (np.abs(y).max() + 1e-9) * np.abs(x).max()


def heartbeat(**k):
    def thump(f, d):
        return sweep(f * 1.9, f, d, .5) * env(int(d * SR), .004, .07) + .25 * bp(rng.normal(0, 1, int(d * SR)), 60, 260) * env(int(d * SR), .003, .03)

    x = np.zeros(int(.62 * SR))
    a, b = thump(48, .3), thump(60, .22) * .72
    x[: len(a)] += a
    o = int(.20 * SR)
    x[o:o + len(b)] += b
    return np.tanh(x * 1.8)


def fastbeat(dur=1.5, **k):
    b, n = heartbeat(), int(dur * SR)
    x = np.zeros(n + len(b))
    for i in range(int(dur / .325) + 1):
        p = int(i * .325 * SR)
        x[p:p + len(b)] += b * .8
    return x[:n]


def boom(**k):
    x = sweep(120, 32, 1.3, .35) * env(int(1.3 * SR), .003, .38)
    x = x + .5 * bp(rng.normal(0, 1, len(x)), None, 900) * env(len(x), .001, .06)
    return verb(np.tanh(x * 1.6), 1.0, .2)


def impact(**k):
    n = int(.7 * SR)
    x = sweep(190, 45, .7, .3) * env(n, .001, .12) + .8 * bp(rng.normal(0, 1, n), 300, 5000) * env(n, .0008, .035)
    return verb(np.tanh(x * 2), .8, .25)


def bodyfall(**k):
    n = int(.5 * SR)
    a = sweep(120, 50, .5, .4) * env(n, .002, .09) + .6 * bp(rng.normal(0, 1, n), 80, 900) * env(n, .002, .06)
    x = np.pad(a, (0, int(.16 * SR)))
    o = int(.13 * SR)
    x[o:o + n] += .5 * a
    return np.tanh(x * 1.7)


def whoosh(**k):
    d = .48
    x = moving_noise(d, 350, 3800)
    return x * np.sin(np.pi * np.linspace(0, 1, len(x)) ** .8) ** 2


def riser(dur=1.2, **k):
    t = np.linspace(0, 1, int(dur * SR))
    return (moving_noise(dur, 300, 7000) * .7 + .3 * sweep(180, 900, dur, 2)) * t ** 2.2


def powerdown(**k):
    d = 1.1
    x = sweep(420, 55, d, .6) + .4 * sweep(640, 80, d, .6)
    return verb(bp(x, None, 1800) * env(int(d * SR), .01, .5), .6, .2)


def flatline(dur=2.0, **k):
    t = T(dur)
    x = np.sin(2 * np.pi * 988 * t) + .15 * np.sin(2 * np.pi * 1976 * t)
    return x * np.minimum(1, t / .02) * np.minimum(1, (dur - t) / .05)


def ringing(dur=2.0, **k):
    t = T(dur)
    x = np.sin(2 * np.pi * 3950 * t) * (.8 + .2 * np.sin(2 * np.pi * 4.3 * t))
    return x * np.minimum(1, t / (.4 * dur)) * np.minimum(1, (dur - t) / .15)


def zap(**k):
    n = int(.4 * SR)
    t = T(.4)
    x = np.sign(np.sin(2 * np.pi * 62 * t + 6 * np.sin(2 * np.pi * 180 * t))) * bp(rng.normal(0, 1, n), 1500, 9000)
    return np.tanh(x * 1.4) * env(n, .001, .11)


def gasp(**k):
    d = .55
    x = moving_noise(d, 700, 2600, .9)
    return x * np.linspace(0, 1, len(x)) ** .6 * np.clip((1 - np.linspace(0, 1, len(x))) * 9, 0, 1)


def pop(**k):
    return sweep(380, 980, .09, .5) * env(int(.09 * SR), .002, .03)


def ding(**k):
    t = T(1.1)
    return sum(a * np.sin(2 * np.pi * f * t) * np.exp(-t * r) for f, a, r in ((1318, 1, 4), (2637, .45, 6), (3951, .2, 9))) * np.minimum(1, t / .002)


def sparkle(**k):
    x = np.zeros(int(1.2 * SR))
    for i, f in enumerate((1568, 1976, 2349, 3136, 3951)):
        t = T(.5)
        o = int(i * .07 * SR)
        x[o:o + len(t)] += np.sin(2 * np.pi * f * t) * np.exp(-t * 9)
    return x


def tick(**k):
    n = int(.05 * SR)
    return bp(rng.normal(0, 1, n), 1800, 7000) * env(n, .0004, .006)


def clang(**k):
    t = T(1.0)
    return sum(np.sin(2 * np.pi * f * t + i) * np.exp(-t * (5 + i * 2)) for i, f in enumerate((523, 1187, 1893, 2741, 3967, 5213))) + bp(rng.normal(0, 1, len(t)), 3000, 9000) * np.exp(-t * 60)


def explosion(**k):
    n = int(1.8 * SR)
    x = bp(rng.normal(0, 1, n), None, 700) * env(n, .003, .5) * 1.5 + sweep(90, 28, 1.8, .4) * env(n, .003, .5)
    return np.tanh(x * 1.8)


def thunder(**k):
    n = int(2.2 * SR)
    crack = bp(rng.normal(0, 1, n), 800, 8000) * env(n, .001, .05)
    roll = bp(rng.normal(0, 1, n), None, 220) * (np.exp(-T(2.2) * 1.4) * (1 + .6 * np.sin(T(2.2) * 19)))
    return np.tanh(crack * 1.3 + roll * 3)


def splash(**k):
    d = .8
    return moving_noise(d, 3500, 600, 1.0) * env(int(d * SR), .006, .22)


def _bed(lo, hi, wob):
    def f(dur=3.0, **k):
        t = T(dur)
        x = bp(rng.normal(0, 1, len(t)), lo, hi) * (.65 + .35 * np.sin(2 * np.pi * wob * t + 1) * np.sin(2 * np.pi * wob * .37 * t))
        return x * np.minimum(1, t / .2) * np.minimum(1, (dur - t) / .2)

    return f


wind, rumble, fire = _bed(250, 1100, .5), _bed(25, 110, .9), _bed(700, 5000, 6.0)
SFX = dict(heartbeat=(heartbeat, .80), fastbeat=(fastbeat, .7), boom=(boom, .75), impact=(impact, .70), bodyfall=(bodyfall, .85), whoosh=(whoosh, .30), riser=(riser, .3),
           powerdown=(powerdown, .42), flatline=(flatline, .22), ringing=(ringing, .12), zap=(zap, .35), gasp=(gasp, .35), pop=(pop, .35), ding=(ding, .28),
           sparkle=(sparkle, .25), tick=(tick, .4), clang=(clang, .35), explosion=(explosion, .7), thunder=(thunder, .65), splash=(splash, .45), wind=(wind, .22),
           rumble=(rumble, .5), fire=(fire, .22))
SUSTAINED = ("fastbeat", "flatline", "ringing", "wind", "rumble", "fire", "riser")

# ------------------------------------------------------------------ music
MOODS = {
    "tension": dict(bpm=104, root=38, chords=[(0, 3, 7), (0, 3, 8), (0, 5, 8), (-2, 2, 7)], pulse=1.0, perc=.8, bright=.35),
    "wonder": dict(bpm=92, root=45, chords=[(0, 4, 7, 11), (-3, 0, 4, 7), (5, 9, 12, 16), (7, 11, 14)], pulse=.45, perc=.35, bright=.7),
    "epic": dict(bpm=96, root=38, chords=[(0, 3, 7), (-4, 0, 3), (3, 7, 10), (-2, 2, 5)], pulse=.9, perc=1.0, bright=.5),
    "playful": dict(bpm=116, root=48, chords=[(0, 4, 7), (5, 9, 12), (-3, 0, 4), (7, 11, 14)], pulse=.7, perc=.7, bright=.8),
    "dark": dict(bpm=80, root=36, chords=[(0, 3, 7), (0, 3, 6), (-1, 3, 6), (0, 3, 8)], pulse=.6, perc=.3, bright=.2),
    "space": dict(bpm=78, root=41, chords=[(0, 7, 14, 16), (-5, 2, 7, 11), (-3, 4, 7, 12), (-7, 0, 9)], pulse=.3, perc=.1, bright=.6),
}
hz = lambda m: 440 * 2 ** ((m - 69) / 12)


def saw(f, t, det=0.0, h=8):
    return sum(np.sin(2 * np.pi * f * (1 + det) * k * t) / k for k in range(1, h))


def music(mood, seconds, seed=0):
    m = MOODS.get(mood, MOODS["wonder"])
    r = np.random.default_rng(seed)
    beat = 60 / m["bpm"]
    n = int((seconds + 1) * SR)
    out = np.zeros(n)
    chords = [m["chords"][i] for i in ([0, 1, 2, 3] if r.random() < .5 else [0, 2, 1, 3])]
    root = m["root"] + int(r.integers(-3, 4))
    bar = beat * 4
    arp_pat = r.permutation(8)
    k = 0

    def add(x, t0, g):
        i = int(t0 * SR)
        if i < n:
            e = min(n, i + len(x))
            out[i:e] += x[: e - i] * g

    while k * bar < seconds:
        c, t0 = chords[k % 4], k * bar
        t = T(bar + .6)
        e = np.minimum(1, t / .5) * np.minimum(1, (bar + .6 - t) / .6)
        for note in c:
            f = hz(root + 12 + note)
            add(bp(saw(f, t, .002) + saw(f, t, -.0025), None, 500 + 1500 * m["bright"]) * e, t0, .040)
        for q in range(8):
            tb = T(beat * .48)
            f = hz(root - 12 + c[0] + 12 * (q % 4 == 3))
            add(np.tanh(bp(saw(f, tb, 0, 5), None, 420) * 1.3) * np.exp(-tb * 8), t0 + q * beat / 2, .15 * m["pulse"])
            ta = T(.5)
            nt = c[arp_pat[q] % len(c)] + (12 if arp_pat[q] > 4 else 0)
            add(np.sin(2 * np.pi * hz(root + 24 + nt) * ta) * np.exp(-ta * 9) * np.minimum(1, ta / .004), t0 + q * beat / 2, .05 * (.4 + m["bright"]))
        for q in range(4):
            if q % 2 == 0:
                add(sweep(110, 42, .25, .4) * env(int(.25 * SR), .002, .07), t0 + q * beat, .30 * m["perc"])
            else:
                x = bp(r.normal(0, 1, int(.14 * SR)), 1500, 7000)
                add(x * env(len(x), .001, .035), t0 + q * beat, .05 * m["perc"])
            for h in (0, .5):
                x = bp(r.normal(0, 1, int(.04 * SR)), 7000, None)
                add(x * env(len(x), .001, .012), t0 + (q + h) * beat, .022 * m["perc"])
        k += 1
    out = verb(out, 1.4, .18)[:n]
    return out[: int(seconds * SR)] / (np.abs(out).max() + 1e-9)


def _resample(x, sr):
    if sr == SR:
        return x
    n = int(len(x) * SR / sr)
    return np.interp(np.arange(n) * sr / SR, np.arange(len(x)), x)


def loud(x):
    """Rough gated loudness in dB used only to set relative levels; FFmpeg's loudnorm sets the final LUFS."""
    y = bp(x, 100, 8000)
    f = np.array([np.sqrt(np.mean(y[i:i + SR // 10] ** 2)) for i in range(0, max(1, len(y) - SR // 10), SR // 10)] or [1e-6])
    f = f[f > f.max() * .1]
    return 20 * np.log10(np.sqrt(np.mean(f ** 2)) + 1e-9)


def mix(board, voices, voice_sr=24000, seed=0, music_db=-19):
    """Returns the stereo master (float32)."""
    n = int(board["seconds"] * SR)
    nar, fx = np.zeros(n + SR * 3), np.zeros(n + SR * 3)
    for s, v in zip(board["scenes"], voices):
        i = int((s["start"] + s["lead"]) * SR)
        x = _resample(np.asarray(v, float), voice_sr)
        nar[i:i + len(x)] += x
        for q in s.get("sfx", []):
            if q["name"] not in SFX:
                continue
            fn, g = SFX[q["name"]]
            kw = {}
            if q["name"] in SUSTAINED:
                kw["dur"] = max(.3, min(q.get("until", q["t"] + 2.5), s["duration"]) - q["t"])
            x = fn(**kw)
            x = x / (np.abs(x).max() + 1e-9) * g * q.get("gain", 1)
            i = int((s["start"] + q["t"]) * SR)
            fx[i:i + len(x)] += x[: max(0, len(fx) - i)]
    nar = nar[:n]
    fx = fx[:n]
    nar = bp(nar, 75)
    nar = np.tanh(nar / (np.abs(nar).max() + 1e-9) * 1.5) * .62
    mu = music(board.get("music", "wonder"), board["seconds"], seed)
    mu *= 10 ** ((loud(nar) + music_db - loud(mu)) / 20)
    # the voice pushes music and effects down while it speaks
    e = np.abs(nar)
    a = np.exp(-1 / (SR * .12))
    e = lfilter([1 - a], [1, -a], e)
    duck = 1 / (1 + 5 * np.clip(e / (e.max() + 1e-9), 0, 1))
    side = bp(mu, 400)
    d = int(.011 * SR)
    wide = np.concatenate([np.zeros(d), side[:-d]]) * .5
    fx *= .55 + .45 * duck
    mu *= .5 + .6 * duck
    wide *= .5 + .6 * duck
    f = np.minimum(1, (n - np.arange(n)) / (SR * .04))
    L, R = nar + fx + mu + wide, nar + fx + mu - wide
    st = np.stack([L, R], 1) * f[:, None]
    return (st / max(1, np.abs(st).max() / .97)).astype(np.float32)
