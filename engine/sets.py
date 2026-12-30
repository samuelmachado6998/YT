"""Environments. Each returns dict(light=target height, key=energy scale) and fills the scene."""
import math

import bpy
import numpy as np

from . import materials as M
from .props import BUILDERS, empty, link, shape, tube
from .rig import _action, _curve


def _world(top, bottom, strength=1.0, high=.75):
    w = bpy.data.worlds.new("world")
    bpy.context.scene.world = w
    nt = w.node_tree
    nt.nodes.clear()
    N, L = nt.nodes.new, nt.links.new
    tc, sep, ramp, bg, out = N("ShaderNodeTexCoord"), N("ShaderNodeSeparateXYZ"), N("ShaderNodeValToRGB"), N("ShaderNodeBackground"), N("ShaderNodeOutputWorld")
    L(tc.outputs["Generated"], sep.inputs[0])
    mp = N("ShaderNodeMapRange")
    mp.inputs["From Min"].default_value, mp.inputs["From Max"].default_value = -.15, high
    L(sep.outputs["Z"], mp.inputs[0])
    L(mp.outputs[0], ramp.inputs[0])
    ramp.color_ramp.elements[0].color, ramp.color_ramp.elements[1].color = M.rgba(bottom), M.rgba(top)
    L(ramp.outputs[0], bg.inputs[0])
    bg.inputs[1].default_value = strength
    L(bg.outputs[0], out.inputs[0])
    return w


def _ground(mat, size=60, bumps=0.0, seed=0, dip=2.5):
    n = 160 if bumps else 2
    ax = np.linspace(-size / 2, size / 2, n)
    X, Y = np.meshgrid(ax, ax, indexing="ij")
    Z = np.zeros_like(X)
    if bumps:
        r = np.random.default_rng(seed)
        for k in range(14):
            a, f = r.uniform(0, 6.28), r.uniform(.12, .9)
            Z += np.sin((X * math.cos(a) + Y * math.sin(a)) * f + r.uniform(0, 6)) / (1 + 3 * f)
        Z *= bumps * np.clip((np.hypot(X, Y) - dip) / 6, 0, 1)
    me = bpy.data.meshes.new("ground")
    me.from_pydata(np.c_[X.ravel(), Y.ravel(), Z.ravel()], [], [(i * n + j, (i + 1) * n + j, (i + 1) * n + j + 1, i * n + j + 1) for i in range(n - 1) for j in range(n - 1)])
    me.polygons.foreach_set("use_smooth", np.ones(len(me.polygons), bool))
    me.materials.append(mat)
    return link(bpy.data.objects.new("ground", me))


def studio(color="#1668d8", **k):
    """Seamless coloured sweep with a faint grid, like a science explainer stage."""
    c = M.rgba(color)
    m, nt, out = M._mat("sweep")
    N, L = nt.nodes.new, nt.links.new
    geo, sep = N("ShaderNodeNewGeometry"), N("ShaderNodeSeparateXYZ")
    L(geo.outputs["Position"], sep.inputs[0])

    def line(sock):
        a = N("ShaderNodeMath")
        a.operation = "PINGPONG"
        a.inputs[1].default_value = .45
        L(sock, a.inputs[0])
        b = N("ShaderNodeMapRange")
        for q, v in (("From Min", .005), ("From Max", .0), ("To Min", 0), ("To Max", 1)):
            b.inputs[q].default_value = v
        L(a.outputs[0], b.inputs[0])
        return b.outputs[0]

    attr = N("ShaderNodeAttribute")
    attr.attribute_name = "along"
    mx = N("ShaderNodeMath")
    mx.operation = "MAXIMUM"
    L(line(sep.outputs["X"]), mx.inputs[0])
    L(line(attr.outputs["Fac"]), mx.inputs[1])
    # radial glow behind the subject
    dist = N("ShaderNodeVectorMath")
    dist.operation = "DISTANCE"
    dist.inputs[1].default_value = (0, 2.6, 1.3)
    L(geo.outputs["Position"], dist.inputs[0])
    gl = N("ShaderNodeMapRange")
    for q, v in (("From Min", .3), ("From Max", 4.5), ("To Min", 1.0), ("To Max", 0)):
        gl.inputs[q].default_value = v
    gl.interpolation_type = "SMOOTHSTEP"
    L(dist.outputs["Value"], gl.inputs[0])
    col = N("ShaderNodeMix")
    col.data_type = "RGBA"
    col.inputs["A"].default_value = tuple(x * .42 for x in c[:3]) + (1,)
    col.inputs["B"].default_value = tuple(min(1, x * 1.25 + .02) for x in c[:3]) + (1,)
    L(gl.outputs[0], col.inputs["Factor"])
    cg = N("ShaderNodeMix")
    cg.data_type = "RGBA"
    s = N("ShaderNodeMath")
    s.operation = "MULTIPLY"
    s.inputs[1].default_value = .28
    L(mx.outputs[0], s.inputs[0])
    L(s.outputs[0], cg.inputs["Factor"])
    L(col.outputs["Result"], cg.inputs["A"])
    cg.inputs["B"].default_value = tuple(min(1, x * 1.6 + .35) for x in c[:3]) + (1,)
    d, e, ad = N("ShaderNodeBsdfDiffuse"), N("ShaderNodeEmission"), N("ShaderNodeAddShader")
    hf = N("ShaderNodeMix")
    hf.data_type = "RGBA"
    hf.inputs["Factor"].default_value = .55
    L(cg.outputs["Result"], hf.inputs["A"])
    hf.inputs["B"].default_value = (0, 0, 0, 1)
    L(hf.outputs["Result"], d.inputs[0])
    L(cg.outputs["Result"], e.inputs[0])
    e.inputs[1].default_value = .62
    L(d.outputs[0], ad.inputs[0])
    L(e.outputs[0], ad.inputs[1])
    L(ad.outputs[0], out.inputs[0])
    prof = [(-14, 0)] + [(y, 0) for y in np.linspace(-12, 1.6, 12)] + [(1.6 + 1.4 * math.sin(a), 1.4 * (1 - math.cos(a))) for a in np.linspace(.1, math.pi / 2, 14)] + [(3.0, z) for z in np.linspace(2, 12, 8)]
    V, F, al, d_ = [], [], [], 0
    for i, (y, z) in enumerate(prof):
        if i:
            d_ += math.hypot(y - prof[i - 1][0], z - prof[i - 1][1])
        V += [(-14, y, z), (14, y, z)]
        al += [d_, d_]
        if i:
            F.append((2 * i - 2, 2 * i - 1, 2 * i + 1, 2 * i))
    me = bpy.data.meshes.new("sweep")
    me.from_pydata(V, [], F)
    me.polygons.foreach_set("use_smooth", np.ones(len(F), bool))
    a = me.attributes.new("along", "FLOAT", "POINT")
    a.data.foreach_set("value", np.array(al, np.float32))
    me.materials.append(m)
    link(bpy.data.objects.new("sweep", me))
    _world(tuple(x * .9 for x in c[:3]), tuple(x * .5 for x in c[:3]), .55)
    return dict(rim=tuple(min(1, x * .5 + .5) for x in c[:3]))


def dark(color="#0b1330", **k):
    r = studio(color)
    return {**r, "fill": .5}


def _wall(size, loc, rot, mat):
    return shape("box", size, loc, rot, mat, bevel=.0)


def room(color="#e9b872", **k):
    fl = M.simple("floor", "#a8744a", .45, coat=.3, bump=(3, .2, 6, .01), vary=.12)
    _wall((9, 9, .1), (0, 0, -.05), (0, 0, 0), fl)
    w = M.simple("wall", color, .9)
    _wall((9, .1, 4), (0, 2.6, 2), (0, 0, 0), w)
    _wall((.1, 9, 4), (-3.2, 0, 2), (0, 0, 0), w)
    _wall((9, .06, .16), (0, 2.53, .08), (0, 0, 0), M.simple("skirt", "#f6f1e8", .5))
    wd = M.simple("wd", "#f6f1e8", .4)
    shape("box", (1.5, .08, 1.4), (1.1, 2.54, 1.9), mat=wd)
    shape("box", (1.3, .09, 1.2), (1.1, 2.53, 1.9), mat=M.emission("sky", "#9fd4ff", 1.6))
    shape("box", (.05, .10, 1.2), (1.1, 2.52, 1.9), mat=wd)
    shape("box", (1.3, .10, .05), (1.1, 2.52, 1.9), mat=wd)
    so = M.fabric("sofa", "#3f7f8c", fold=.4)
    for s, l in (((1.9, .85, .42), (-1.3, 1.95, .3)), ((1.9, .25, .75), (-1.3, 2.35, .62)), ((.25, .85, .62), (-2.2, 1.95, .4)), ((.25, .85, .62), (-.4, 1.95, .4))):
        shape("box", s, l, mat=so, bevel=.25)
    shape("cylinder", (2.6, 2.6, .02), (0, 0, .01), mat=M.fabric("rug", "#a8402f", fold=.1))
    pot = shape("cylinder", (.36, .36, .4), (2.2, 2.0, .2), mat=M.simple("pot", "#f1efe9", .5))
    lf = M.simple("lf", "#3d8b47", .6)
    for i in range(12):
        a, h = i * 2.4, .7 + .5 * ((i * 37) % 10) / 10
        tube([(2.2, 2, .4), (2.2 + .15 * math.cos(a), 2 + .15 * math.sin(a), h), (2.2 + .42 * math.cos(a), 2 + .42 * math.sin(a), h + .1)], [.01, .05, .004], lf, sides=6)
    _world("#dfeaf5", "#cbbba8", .32)
    return dict(rim=(1, .9, .75), dim=.62)


def hospital(color="#a9d8d6", **k):
    _wall((9, 9, .1), (0, 0, -.05), (0, 0, 0), M.simple("floor", "#dfe7ea", .25, coat=.5))
    w = M.simple("wall", color, .9)
    _wall((9, .1, 4), (0, 2.8, 2), (0, 0, 0), w)
    _wall((9, .04, .25), (0, 2.73, 1.0), (0, 0, 0), M.simple("band", "#4c9fb0", .5))
    lamp = M.emission("lamp", "#ffffff", 5)
    shape("box", (1.6, .5, .05), (0, .8, 3.2), mat=lamp)
    shape("box", (.9, .45, 1.5), (-2.4, 2.4, .75), mat=M.simple("cab", "#f4f7f8", .35, coat=.4))
    p = M.simple("pole", "#c9d0d6", .25, metal=1)
    shape("cylinder", (.03, .03, 2), (1.9, 2.1, 1), mat=p)
    shape("box", (.24, .1, .34), (1.9, 2.1, 1.85), mat=M.simple("bag", "#d8f0ff", .1, alpha=.6, coat=1), bevel=.3)
    _world("#eef6f8", "#bfd2d6", .32)
    return dict(rim=(.85, .97, 1), dim=.55)


def meadow(color="#6fae3f", **k):
    _ground(M.simple("grass", color, .95, vary=.25, bump=(40, 1, 6, .04)), bumps=1.1, seed=k.get("seed", 2))
    r = np.random.default_rng(5)
    for i in range(13):
        a, d = r.uniform(.15, 3.0), r.uniform(6, 16)
        t = BUILDERS["tree"](None)
        t.location = (d * math.cos(a), d * math.sin(a) + 1, 0)
        t.scale = (r.uniform(1.4, 2.6),) * 3
        t.rotation_euler = (0, 0, r.uniform(0, 6))
    _world("#1d74dc", "#cfe8fa", .95, high=.42)
    return dict(sun=3.2, rim=(1, .95, .8))


def desert(color="#dba766", **k):
    _ground(M.simple("sand", color, .95, vary=.12, bump=(14, .5, 6, .04)), bumps=1.6, seed=9)
    if k.get("pyramids"):
        for x, y, s in ((-5, 15, 4.2), (4.5, 20, 5.2), (10, 14, 2.6)):
            p = BUILDERS["pyramid"](None)
            p.location, p.scale, p.rotation_euler = (x, y, -.1), (s,) * 3, (0, 0, .35)
    _world("#1f7ad6", "#f6dcae", 1.0, high=.42)
    return dict(sun=3.8, rim=(1, .85, .6))


def snow(color="#e8f1f8", **k):
    _ground(M.simple("snow", color, .8, sss=.1, bump=(12, .4, 6, .05)), bumps=1.4, seed=4)
    ic = M.simple("rock", "#7f93a8", .8, vary=.2, bump=(3, 1, 6, .2))
    for x, y, s in ((-7, 16, 6), (2, 22, 9), (9, 17, 6.5)):
        shape("cone", (s * 1.5, s * 1.5, s), (x, y, s / 2 - .3), (0, 0, 20), ic, seg=4)
        shape("cone", (s * .72, s * .72, s * .48), (x, y, s * .77 - .3), (0, 0, 20), M.simple("cap", "#ffffff", .8), seg=4)
    _world("#4b93d4", "#e6f1f9", .9, high=.42)
    k_ = dict(sun=2.4, rim=(.8, .9, 1))
    fl = M.emission("flake", "#ffffff", 1.2)
    r = np.random.default_rng(2)
    k_["particles"] = [(shape("sphere", (.022,) * 3, (0, 0, 0), mat=fl, seg=5), r.uniform([-3, -3, 0], [3, 4, 4]), (.35, 0, -.9), 4.0) for _ in range(150)]
    return k_


def temple(color="#e6e0d2", **k):
    _wall((14, 14, .1), (0, 0, -.05), (0, 0, 0), M.simple("floor", "#cfc4ae", .4, coat=.2, vary=.1, bump=(4, .2, 6, .02)))
    for i in range(6):
        for y in (2.4, 4.6):
            c = BUILDERS["column"](color)
            c.location, c.scale = ((i - 2.5) * 1.6, y, 0), (1.9,) * 3
    shape("box", (11, 3.4, .5), (0, 3.5, 3.95), mat=M.simple("arch", color, .6, vary=.06))
    _world("#1f78d8", "#f3e2c0", .9, high=.42)
    return dict(sun=3.2, rim=(1, .88, .65))


def space(color="#05070f", **k):
    _world("#05070f", "#0a0f22", .6)
    st = M.emission("star", "#ffffff", 6)
    r = np.random.default_rng(1)
    pts = r.normal(0, 1, (420, 3))
    pts = pts / np.linalg.norm(pts, axis=1, keepdims=True) * 55
    V, F = [], []
    for p, s in zip(pts, r.uniform(.03, .13, len(pts))):
        i = len(V)
        for d in ((s, 0, 0), (-s, 0, 0), (0, s, 0), (0, -s, 0), (0, 0, s), (0, 0, -s)):
            V.append(p + np.array(d))
        F += [(i + a, i + b, i + c) for a, b, c in ((0, 2, 4), (2, 1, 4), (1, 3, 4), (3, 0, 4), (2, 0, 5), (1, 2, 5), (3, 1, 5), (0, 3, 5))]
    me = bpy.data.meshes.new("stars")
    me.from_pydata(V, [], F)
    me.materials.append(st)
    link(bpy.data.objects.new("stars", me))
    return dict(sun=4.0, fill=.12, rim=(.5, .65, 1))


def ocean(color="#0d5e8c", **k):
    m = M.simple("water", color, .08, coat=1, bump=(1.6, .8, 6, .25))
    _ground(m, 80, .5, 3, dip=0)
    _world("#1f72c8", "#d3e8f4", .95, high=.42)
    return dict(sun=3.0, rim=(.9, .95, 1))


def vessel(color="#a3262b", speed=((0, 1.0),), cells=70, **k):
    """Inside an artery: camera looks along +Y, cells stream towards +Y at a keyable speed."""
    n, s = 90, 48
    y = np.linspace(-6, 22, n)
    r = np.random.default_rng(6)
    V = []
    for i in range(n):
        for a in np.linspace(0, 2 * math.pi, s, endpoint=False):
            rad = 1.0 + .035 * math.sin(3 * a + y[i] * 1.4) + .03 * math.sin(y[i] * 3.1 + a)
            V.append((rad * math.cos(a) + .5 * math.sin(max(0, y[i] - 4) * .16), y[i], rad * math.sin(a) + .02 * max(0, y[i] - 4) ** 1.4))
    F = [(i * s + j, (i + 1) * s + j, (i + 1) * s + (j + 1) % s, i * s + (j + 1) % s) for i in range(n - 1) for j in range(s)]
    me = bpy.data.meshes.new("vessel")
    me.from_pydata(V, [], F)
    me.polygons.foreach_set("use_smooth", np.ones(len(F), bool))
    me.materials.append(M.organ("wall", "#8f1f24", "#c9493f", 3.2, wet=.12))
    link(bpy.data.objects.new("vessel", me))
    _world("#5a0e12", "#2a0507", .8)
    proto = BUILDERS["red_cell"](None).children[0]
    ob = []
    for i in range(cells):
        o = proto if i == 0 else link(bpy.data.objects.new("rbc", proto.data))
        o.parent = None
        a, q = r.uniform(0, 6.28), .80 * math.sqrt(r.uniform(.22, 1))
        ob.append((o, q * math.cos(a), q * math.sin(a), r.uniform(0, 18), 1.25 - .55 * q ** 2, r.uniform(0, 6.28, 3), r.uniform(-1.6, 1.6, 3), r.uniform(.24, .32)))
    for yy, en in ((-1.7, 11), (2.5, 13), (7.0, 20), (12.0, 45)):
        l = bpy.data.lights.new("in", "POINT")
        l.energy, l.color, l.shadow_soft_size = en, (1, .80, .72), .4
        o = link(bpy.data.objects.new("in", l))
        o.location = (0, yy, .6)
    return dict(inside=True, cells=ob, speed=speed)


def bake_cells(info, fps, frames):
    t = np.arange(frames + 1) / fps
    fr = np.arange(frames + 1, dtype=np.float32)
    kt, kv = zip(*sorted(info["speed"]))
    v = np.interp(t, kt, kv)
    pulse = 1 + .55 * np.maximum(0, np.sin(t * 2 * np.pi * 1.15)) ** 2
    dist = np.cumsum(v * pulse) / fps * 3.2
    drift = np.cumsum(.12 + .88 * np.minimum(1, v)) / fps
    for o, x, z, y0, rel, r0, rv, s in info["cells"]:
        y = (y0 + dist * rel) % 18 - 3
        o.scale = (s,) * 3
        ac = _action(o, "cell")
        bend = np.maximum(0, y - 4)
        for i, a in enumerate((x + .5 * np.sin(bend * .16) + .03 * np.sin(t * .9 + y0), y, z + .02 * bend ** 1.4 + .03 * np.sin(t * .7 + x * 9))):
            _curve(ac, o, "location", i, fr, a.astype(np.float32))
            _curve(ac, o, "rotation_euler", i, fr, (r0[i] + rv[i] * drift).astype(np.float32))


def bake_particles(info, fps, frames):
    t = np.arange(frames + 1) / fps
    fr = np.arange(frames + 1, dtype=np.float32)
    for o, p, v, h in info["particles"]:
        ac = _action(o, "p")
        z = (p[2] + v[2] * t) % h
        for i, a in enumerate((p[0] + v[0] * (t % 6) + .15 * np.sin(t * 1.5 + p[1] * 5), p[1] + 0 * t, z)):
            _curve(ac, o, "location", i, fr, a.astype(np.float32))


SETS = {f.__name__: f for f in (studio, dark, room, hospital, meadow, desert, snow, temple, space, ocean, vessel)}
