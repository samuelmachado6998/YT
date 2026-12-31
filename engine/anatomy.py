"""Anatomy sculpted from signed distance fields: original meshes, no third-party scans to license.

Every organ is modelled in its own unit space (roughly 1 unit = the organ's height) and scaled by props.py.
"""
import bpy
import numpy as np
from skimage import measure


def smin(a, b, k):
    h = np.clip(0.5 + 0.5 * (b - a) / k, 0, 1)
    return b * (1 - h) + a * h - k * h * (1 - h)


def smax(a, b, k):
    return -smin(-a, -b, k)


class Grid:
    def __init__(self, lo, hi, res):
        self.lo, self.hi = np.array(lo, float), np.array(hi, float)
        n = np.ceil((self.hi - self.lo) / res).astype(int) + 1
        self.res = res
        ax = [np.linspace(l, l + res * (k - 1), k, dtype=np.float32) for l, k in zip(self.lo, n)]
        self.X, self.Y, self.Z = np.meshgrid(*ax, indexing="ij")

    def ell(self, c, r, rot=None):
        x, y, z = self.X - c[0], self.Y - c[1], self.Z - c[2]
        if rot is not None:
            x, y, z = (rot[0][i] * x + rot[1][i] * y + rot[2][i] * z for i in range(3))
        k0 = np.sqrt((x / r[0]) ** 2 + (y / r[1]) ** 2 + (z / r[2]) ** 2)
        k1 = np.sqrt((x / r[0] ** 2) ** 2 + (y / r[1] ** 2) ** 2 + (z / r[2] ** 2) ** 2) + 1e-9
        return k0 * (k0 - 1) / k1

    def tube(self, pts, r0, r1=None):
        """Capsule chain through pts with a linearly varying radius."""
        pts = np.asarray(pts, float)
        r1 = r0 if r1 is None else r1
        out = None
        n = len(pts) - 1
        for i in range(n):
            a, b = pts[i], pts[i + 1]
            ba = b - a
            t = ((self.X - a[0]) * ba[0] + (self.Y - a[1]) * ba[1] + (self.Z - a[2]) * ba[2]) / (ba @ ba)
            t = np.clip(t, 0, 1)
            d = np.sqrt((self.X - a[0] - ba[0] * t) ** 2 + (self.Y - a[1] - ba[1] * t) ** 2 + (self.Z - a[2] - ba[2] * t) ** 2)
            d = d - (r0 + (r1 - r0) * (i + t) / n)
            out = d if out is None else np.minimum(out, d)
        return out

    def noise(self, freq, seed=0, octaves=1):
        """Smooth value noise sampled on this grid."""
        from scipy.ndimage import map_coordinates

        rng = np.random.default_rng(seed)
        tot, amp = 0, 1.0
        for o in range(octaves):
            f = freq * 2 ** o
            lat = rng.normal(0, 1, (48, 48, 48)).astype(np.float32)
            c = [((V * f) + 20) % 47 for V in (self.X, self.Y, self.Z)]
            tot = tot + amp * map_coordinates(lat, c, order=3, mode="wrap").astype(np.float32)
            amp *= 0.5
        return tot

    def mesh(self, d, name, mat, smooth=True):
        v, f, _, _ = measure.marching_cubes(d, 0.0)
        v = v * self.res + self.lo
        me = bpy.data.meshes.new(name)
        me.from_pydata(v, [], f[:, ::-1])
        me.polygons.foreach_set("use_smooth", np.ones(len(f), bool))
        me.materials.append(mat)
        me.update()
        ob = bpy.data.objects.new(name, me)
        bpy.context.scene.collection.objects.link(ob)
        return ob, v


def spline(pts, n=24):
    """Catmull-Rom through pts."""
    p = np.asarray(pts, float)
    p = np.vstack([2 * p[0] - p[1], p, 2 * p[-1] - p[-2]])
    out = []
    seg = len(p) - 3
    for s in np.linspace(0, seg - 1e-6, n):
        i = int(s)
        t = s - i
        a, b, c, d = p[i:i + 4]
        out.append(.5 * ((2 * b) + (c - a) * t + (2 * a - 5 * b + 4 * c - d) * t ** 2 + (3 * b - a - 3 * c + d) * t ** 3))
    return np.array(out)


def rot_y(a):
    c, s = np.cos(a), np.sin(a)
    return np.array([[c, 0, s], [0, 1, 0], [-s, 0, c]])


def attr(ob, name, values):
    a = ob.data.attributes.new(name, "FLOAT", "POINT")
    a.data.foreach_set("value", np.asarray(values, np.float32))


def heart(mats, res=0.014):
    """Front is -Y. The apex points down and to the body's left (+X), as in the chest."""
    g = Grid((-.62, -.45, -.68), (.72, .5, .95), res)
    tilt = rot_y(-0.62)
    lv = g.ell((.10, .03, -.12), (.27, .27, .47), tilt)
    rv = g.ell((-.09, -.10, -.08), (.27, .22, .40), rot_y(-.40))
    body = smin(lv, rv, .09)
    ra = g.ell((-.30, .02, .20), (.17, .19, .21))
    la = g.ell((.12, .17, .27), (.24, .16, .15))
    aur = g.ell((.20, -.03, .28), (.12, .09, .08), rot_y(.5))
    aurR = g.ell((-.22, -.14, .27), (.12, .07, .08), rot_y(-.5))
    d = smin(body, smin(ra, la, .06), .05)
    d = smin(d, smin(aur, aurR, .02), .035)
    # interventricular and atrioventricular grooves
    groove = np.abs((g.X - .045) * .82 + (g.Z + .05) * .56 - .02) + np.maximum(0, g.Y + .02) * 2
    d += .022 * np.exp(-(groove / .035) ** 2) * (g.Z < .2)
    d += .006 * g.noise(5, 3)
    fat = np.exp(-(groove / .06) ** 2)
    parts = {}
    parts["muscle"], v = g.mesh(d, "heart_muscle", mats["muscle"])
    gv = np.abs((v[:, 0] - .045) * .82 + (v[:, 2] + .05) * .56 - .02) + np.maximum(0, v[:, 1] + .02) * 2
    av = np.abs(v[:, 2] - .14 + .25 * v[:, 0])
    attr(parts["muscle"], "fat", np.clip(.75 * np.exp(-(gv / .035) ** 2) + .8 * np.exp(-(av / .045) ** 2), 0, .85))
    # great vessels
    ao = spline([(.0, .03, .22), (-.05, .0, .46), (-.02, .04, .66), (.12, .13, .72), (.24, .22, .60), (.25, .27, .30), (.24, .30, -.1)], 26)
    A = g.tube(ao, .092, .075)
    for x, y, h in ((-.07, .05, .90), (.05, .09, .92), (.16, .14, .90)):
        A = smin(A, g.tube([(x + .02, y, .66), (x, y, h)], .036), .03)
    parts["aorta"], _ = g.mesh(smax(A, g.Z - .88, .01), "heart_aorta", mats["artery"])
    pa = g.tube(spline([(.02, -.17, .18), (.07, -.13, .36), (.12, -.02, .47), (.10, .10, .50)], 12), .088, .075)
    pa = smin(pa, g.tube([(-.30, .17, .46), (.10, .11, .50), (.46, .17, .48)], .056), .04)
    parts["pulmonary"], _ = g.mesh(pa, "heart_pulmonary", mats["vein"])
    svc = smin(g.tube([(-.27, .03, .22), (-.26, .04, .55), (-.24, .05, .86)], .072), g.tube([(-.28, .10, .1), (-.24, .13, -.45)], .07), .01)
    parts["cava"], _ = g.mesh(svc, "heart_cava", mats["vein"])
    # coronary arteries: walk down the surface along guide curves
    def on_surface(p):
        p = np.array(p, float)
        idx = np.clip(((p - g.lo) / g.res).astype(int), 1, np.array(d.shape) - 2)
        i, j, k = idx
        col = d[i, :, k]
        jj = np.argmax(col < 0)
        return np.array([p[0], g.lo[1] + jj * g.res - .004 if col.min() < 0 else p[1], p[2]])

    guides = [([(.06, 0, .16), (.10, 0, .02), (.17, 0, -.14), (.24, 0, -.30), (.30, 0, -.42)], .017),
              ([(.11, 0, -.0), (.20, 0, -.06), (.27, 0, -.16)], .011), ([(.18, 0, -.15), (.27, 0, -.22), (.33, 0, -.30)], .009),
              ([(-.06, 0, .15), (-.16, 0, .10), (-.27, 0, .0), (-.28, 0, -.12)], .015), ([(-.26, 0, -.02), (-.15, 0, -.14), (-.02, 0, -.28)], .009),
              ([(.12, 0, -.06), (.05, 0, -.18), (.03, 0, -.30)], .008), ([(-.20, 0, .06), (-.13, 0, -.03), (-.06, 0, -.10)], .008)]
    C = None
    for pts, r in guides:
        c = np.array([on_surface(p) for p in spline(pts, 16)])
        t = g.tube(c, r, r * .45)
        C = t if C is None else np.minimum(C, t)
    parts["coronary"], _ = g.mesh(C, "heart_coronary", mats["artery"])
    # beat shape keys: ventricles wring and shorten, atria squeeze just before
    for ob in parts.values():
        co = np.empty(len(ob.data.vertices) * 3, np.float32)
        ob.data.vertices.foreach_get("co", co)
        co = co.reshape(-1, 3)
        base = np.array([-.04, .05, .20])
        rel = co - base
        ven = np.clip((.22 - co[:, 2]) / .25, 0, 1)[:, None]
        atr = np.clip(1 - np.abs(co[:, 2] - .24) / .2, 0, 1)[:, None] * (np.linalg.norm(co[:, :2], axis=1) < .5)[:, None]
        ang = -.28 * ven[:, 0] * np.clip(-rel[:, 2] / .6, 0, 1)
        sq = co.copy()
        ctr = np.array([.05, .0, 0])
        x, y = (co[:, 0] - ctr[0]) * (1 - .17 * ven[:, 0]), (co[:, 1] - ctr[1]) * (1 - .17 * ven[:, 0])
        sq[:, 0] = ctr[0] + x * np.cos(ang) - y * np.sin(ang)
        sq[:, 1] = ctr[1] + x * np.sin(ang) + y * np.cos(ang)
        sq[:, 2] = co[:, 2] + .10 * ven[:, 0] * np.clip(-rel[:, 2] / .6, 0, 1)
        at = co - (co - np.array([-.05, .06, .24])) * .12 * atr
        ob.shape_key_add(name="Basis")
        ob.shape_key_add(name="ventricle").data.foreach_set("co", sq.astype(np.float32).ravel())
        ob.shape_key_add(name="atrium").data.foreach_set("co", at.astype(np.float32).ravel())
    return parts


def folds(shape, res, wave=.078, seed=5, steps=60):
    """Winding, evenly spaced ridges like the folds of the cortex (Swift-Hohenberg pattern). About -1..1, 0 along the grooves."""
    from scipy import fft

    k = np.sqrt(sum(np.meshgrid(*[(2 * np.pi * fft.fftfreq(n, res)) ** 2 for n in shape[:2]], (2 * np.pi * fft.rfftfreq(shape[2], res)) ** 2, indexing="ij")))
    k0 = np.pi / wave           # one ridge every `wave`
    lin = 1 / (1 + .5 * (((k / k0) ** 2 - 1) ** 2 * 4 - .9))
    u = np.random.default_rng(seed).normal(0, .3, shape)
    for _ in range(steps):
        u = fft.irfftn(fft.rfftn(u - .5 * u ** 3, workers=-1) * lin, s=shape, workers=-1)
    return (u / (np.abs(u).max() * .8)).astype(np.float32)


def _brain_arrays(res=.0095):
    """Front is -Y. Unit: about 1 front to back. Returns {part: (vertices, faces, groove depth)}."""
    g = Grid((-.47, -.62, -.64), (.47, .62, .44), res)
    ax = np.abs(g.X)
    front = np.clip((-g.Y - .05) / .5, 0, 1)
    cer = np.sqrt((ax / (.405 - .075 * front ** 1.5)) ** 2 + ((g.Y + .01) / .535) ** 2 + ((g.Z - .02) / np.where(g.Z > .02, .385, .30)) ** 2)
    cer = (cer - 1) * .36
    cer = smax(cer, -(g.Z + .135 + .05 * front), .06)                         # flat underside
    pole = np.sqrt(((ax - .215) / .115) ** 2 + ((g.Y + .075) / .285) ** 2 + ((g.Z + .165) / .105) ** 2)
    d = smin(cer, (pole - 1) * .11, .035)                                       # temporal lobes, tucked under the side
    syl = np.abs(g.Z + .075 - .33 * (g.Y + .28)) + np.maximum(0, np.abs(g.Y + .09) - .24) * .8
    lat = np.clip((ax - .24) / .08, 0, 1)
    cut = np.exp(-(syl / .016) ** 2) * lat                                      # Sylvian fissure
    cen = np.abs(g.Y - .02 + .28 * (g.Z - .2) + .018 * np.sin(g.Z * 26)) + np.maximum(0, .07 - g.Z) * 2
    u = folds(d.shape, res)
    gro = np.maximum(np.exp(-(u / .24) ** 2), .95 * np.exp(-(cen / .012) ** 2))
    round_ = 1 - np.abs(u) ** .8
    d = d + .026 * gro + .012 * round_ - .010 + .034 * cut
    d = np.maximum(d, -(ax - .007 - .010 * np.clip((g.Z - .05) / .3, 0, 1)))    # gap between the hemispheres
    out = {}

    def keep(name, f, depth=None):
        v, t, _, _ = measure.marching_cubes(f, 0.0)
        a = np.zeros(len(v), np.float32) if depth is None else depth[tuple(np.clip(v.round().astype(int), 0, np.array(f.shape) - 1).T)]
        out[name] = ((v * res + g.lo).astype(np.float32), t[:, ::-1].astype(np.int32), a.astype(np.float32))

    keep("cortex", d, np.clip(np.maximum(gro, cut), 0, 1))
    c1 = np.sqrt(((ax - .15) / .195) ** 2 + ((g.Y - .325) / .165) ** 2 + ((g.Z + .255) / .125) ** 2)
    leaf = np.sin((g.Z + .7 * (g.Y - .33) ** 2 + .15 * ax) * 300)
    keep("cerebellum", (c1 - 1) * .13 + .005 * leaf, np.clip(leaf, 0, 1))
    st = smin(g.tube(spline([(0, .02, -.10), (0, .07, -.27), (0, .12, -.42), (0, .13, -.62)], 10), .078, .042), g.ell((0, .045, -.27), (.10, .095, .09)), .03)
    keep("stem", st)
    return out


def brain(mats):
    """The shape is computed once and kept in assets/brain.npz (delete the file to rebuild it)."""
    from pathlib import Path

    f = Path(__file__).resolve().parent.parent / "assets/brain.npz"
    if f.exists():
        z = np.load(f)
        arr = {n: (z[n + "_v"].astype(np.float32), z[n + "_f"], z[n + "_a"].astype(np.float32)) for n in ("cortex", "cerebellum", "stem")}
    else:
        arr = _brain_arrays()
        np.savez_compressed(f, **{f"{n}_{k}": x for n, (v, t, a) in arr.items() for k, x in (("v", v.astype(np.float16)), ("f", t), ("a", a.astype(np.float16)))})
    parts = {}
    for n, (v, t, a) in arr.items():
        me = bpy.data.meshes.new("brain_" + n)
        me.from_pydata(v, [], t)
        me.polygons.foreach_set("use_smooth", np.ones(len(t), bool))
        me.materials.append(mats[n])
        me.update()
        ob = parts[n] = bpy.data.objects.new("brain_" + n, me)
        bpy.context.scene.collection.objects.link(ob)
        attr(ob, "sulcus", a * .9)
        ob.modifiers.new("soft", "SMOOTH").iterations = 2
    return parts


def lungs(mats, res=0.018):
    g = Grid((-.75, -.42, -.75), (.75, .45, .95), res)
    parts = {}
    for s, nm in ((1, "L"), (-1, "R")):
        w = .27 if s > 0 else .30
        d = g.ell((s * .37, .02, -.08), (w, .32, .62))
        d = smax(d, -(g.Z + .50 + .5 * (g.X * s - .35) ** 2 - .15 * g.Y), .05)
        d = smax(d, -g.ell((.13, -.12, -.22), (.24, .26, .30)), .04)
        fis = np.abs(g.Z + .12 + .75 * g.Y)
        d = d + .022 * np.exp(-(fis / .014) ** 2)
        if s < 0:
            f2 = np.abs(g.Z - .06) + np.maximum(0, g.Y - .0) * 3
            d = d + .02 * np.exp(-(f2 / .014) ** 2)
        d = d + .004 * g.noise(9, 7)
        parts["lung" + nm], _ = g.mesh(d, "lung_" + nm, mats["lung"])
    t = g.tube([(0, .05, .92), (0, .06, .28)], .055) + .008 * np.sin(g.Z * 85)
    for s in (1, -1):
        t = smin(t, g.tube(spline([(0, .06, .30), (s * .12, .05, .18), (s * .26, .04, .06)], 8), .042, .03), .02)
        for q in ((.40, 0, .22), (.42, -.05, -.05), (.36, .05, -.25)):
            t = smin(t, g.tube([(s * .24, .04, .08), (s * q[0], q[1], q[2])], .024, .010), .01)
    parts["trachea"], _ = g.mesh(t, "trachea", mats["cartilage"])
    for k in ("lungL", "lungR"):
        ob = parts[k]
        co = np.empty(len(ob.data.vertices) * 3, np.float32)
        ob.data.vertices.foreach_get("co", co)
        co = co.reshape(-1, 3)
        big = (co - [0, .05, .35]) * [1.10, 1.14, 1.10] + [0, .05, .35]
        ob.shape_key_add(name="Basis")
        ob.shape_key_add(name="inhale").data.foreach_set("co", big.astype(np.float32).ravel())
    return parts


def ribcage(mats, res=0.02):
    """Fits the same frame as lungs(): 1.7 units tall, front is -Y."""
    g = Grid((-.80, -.55, -.85), (.80, .60, .95), res)
    d = None
    for i in range(10):
        z = .72 - i * .135
        w = .30 + .40 * np.sin(min(1, (i + 1) / 7.5) * np.pi / 2)
        dep = .24 + .17 * np.sin(min(1, (i + 1) / 7) * np.pi / 2)
        a = np.linspace(-np.pi / 2, np.pi / 2 - .12 - max(0, i - 6) * .22, 16)
        for s in (1, -1):
            p = np.c_[s * (w * np.cos(a) + .035), -dep * np.sin(a) + .04, z - .16 * (np.sin(a) + 1) + .05 * np.cos(a)]
            if i < 8:  # costal cartilage curves into the breastbone
                e = np.array([s * .045, -.385, max(-.06, z - .10 + i * .03)])
                for q, f in ((-3, .25), (-2, .6), (-1, 1)):
                    p[q] = p[q] * (1 - f) + e * f
            t = g.tube(p, .024)
            d = t if d is None else np.minimum(d, t)
    st = smax(g.tube([(0, -.38, .46), (0, -.40, -.05)], .055), np.abs(g.Y + .39) - .022, .01)
    d = smin(d, st, .015)
    for i in range(12):
        z = .82 - i * .135
        d = np.minimum(d, smin(g.ell((0, .28, z), (.075, .06, .05)), g.tube([(0, .32, z), (0, .43, z - .05)], .02), .02))
    ob, _ = g.mesh(d, "ribcage", mats["bone"])
    return {"ribcage": ob}


def skull(mats, res=0.0135):
    """Unit: about 1 tall, front is -Y."""
    g = Grid((-.42, -.52, -.58), (.42, .52, .52), res)
    ax = np.abs(g.X)
    d = g.ell((0, .06, .14), (.335, .42, .33))
    face = g.ell((0, -.22, -.12), (.225, .20, .27))
    d = smin(d, face, .08)
    q = lambda c, r: (np.sqrt(((ax - c[0]) / r[0]) ** 2 + ((g.Y - c[1]) / r[1]) ** 2 + ((g.Z - c[2]) / r[2]) ** 2) - 1) * min(r)
    d = smin(d, q((.215, -.21, -.10), (.085, .13, .045)), .04)      # zygomatic
    d = smin(d, q((.12, -.355, .075), (.12, .05, .035)), .04)      # brow ridge
    d = smax(d, -q((.128, -.40, -.015), (.088, .16, .076)), .02)   # orbits
    nose = (np.sqrt((ax / (.052 - .10 * np.clip(g.Z + .13, -.1, .12))) ** 2 + ((g.Y + .42) / .12) ** 2 + ((g.Z + .135) / .085) ** 2) - 1) * .05
    d = smax(d, -nose, .012)
    d = smax(d, -q((.29, -.12, .02), (.05, .13, .12)), .05)        # temples
    # jaw
    jaw = spline([(.225, -.04, -.06), (.215, -.07, -.28), (.15, -.24, -.40), (.0, -.345, -.43)], 14)
    j = np.minimum(g.tube(jaw, .058, .062), g.tube(jaw * [-1, 1, 1], .058, .062))
    d = smin(d, q((.0, -.24, -.25), (.15, .13, .12)), .05)
    d = smin(d, j, .03)
    # tooth rows
    a = np.linspace(-1.15, 1.15, 14)
    for z, s in ((-.285, 1), (-.345, -1)):
        for t in a:
            c = (.135 * np.sin(t), -.245 - .135 * np.cos(t), z)
            d = np.minimum(d, g.ell(c, (.021, .020, .036)))
    ob, _ = g.mesh(d, "skull", mats["bone"])
    return {"skull": ob}
