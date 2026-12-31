"""Procedural materials. No image textures, so nothing here has a licence to track."""
import bpy


def _mat(name):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    return m, nt, out


def rgba(c):
    """Accepts '#rrggbb' (sRGB) or a linear tuple."""
    if isinstance(c, str):
        h = c.lstrip("#")
        v = [int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)]
        return tuple(x / 12.92 if x <= 0.04045 else ((x + 0.055) / 1.055) ** 2.4 for x in v) + (1.0,)
    return tuple(c)[:3] + (1.0,)


def _bump(nt, bsdf, scale, strength, detail=4, distance=0.002, coord="Object"):
    tc = nt.nodes.new("ShaderNodeTexCoord")
    n = nt.nodes.new("ShaderNodeTexNoise")
    n.inputs["Scale"].default_value = scale
    n.inputs["Detail"].default_value = detail
    b = nt.nodes.new("ShaderNodeBump")
    b.inputs["Strength"].default_value = strength
    b.inputs["Distance"].default_value = distance
    nt.links.new(tc.outputs[coord], n.inputs["Vector"])
    nt.links.new(n.outputs["Fac"], b.inputs["Height"])
    nt.links.new(b.outputs["Normal"], bsdf.inputs["Normal"])
    return n


def simple(name, color, rough=0.5, metal=0.0, coat=0.0, sss=0.0, emit=0.0, alpha=1.0, bump=None, vary=0.0):
    m, nt, out = _mat(name)
    p = nt.nodes.new("ShaderNodeBsdfPrincipled")
    p.inputs["Base Color"].default_value = rgba(color)
    p.inputs["Roughness"].default_value = rough
    p.inputs["Metallic"].default_value = metal
    p.inputs["Coat Weight"].default_value = coat
    p.inputs["Coat Roughness"].default_value = 0.15
    p.inputs["Alpha"].default_value = alpha
    if sss:
        p.inputs["Subsurface Weight"].default_value = sss
        p.inputs["Subsurface Scale"].default_value = 0.02
        p.inputs["Subsurface Radius"].default_value = (1.0, 0.3, 0.2)
    if emit:
        p.inputs["Emission Color"].default_value = rgba(color)
        p.inputs["Emission Strength"].default_value = emit
    if bump:
        _bump(nt, p, *bump)
    if vary:
        tc = nt.nodes.new("ShaderNodeTexCoord")
        n = nt.nodes.new("ShaderNodeTexNoise")
        n.inputs["Scale"].default_value = 6
        mix = nt.nodes.new("ShaderNodeMix")
        mix.data_type = "RGBA"
        c = rgba(color)
        mix.inputs["A"].default_value = tuple(x * (1 - vary) for x in c[:3]) + (1,)
        mix.inputs["B"].default_value = tuple(min(1, x * (1 + vary)) for x in c[:3]) + (1,)
        nt.links.new(tc.outputs["Object"], n.inputs["Vector"])
        nt.links.new(n.outputs["Fac"], mix.inputs["Factor"])
        nt.links.new(mix.outputs["Result"], p.inputs["Base Color"])
    nt.links.new(p.outputs[0], out.inputs[0])
    return m


def skin(name, tone="#d9a583", lip="#b5675c", blush="#c4684f"):
    """Reads the 'lips', 'blush' and 'stubble' point attributes painted by characters.py."""
    m, nt, out = _mat(name)
    N, L = nt.nodes.new, nt.links.new
    p = N("ShaderNodeBsdfPrincipled")

    def attr(n):
        a = N("ShaderNodeAttribute")
        a.attribute_name = n
        return a.outputs["Fac"]

    def mix(fac, a, b):
        x = N("ShaderNodeMix")
        x.data_type = "RGBA"
        L(fac, x.inputs["Factor"])
        for k, v in (("A", a), ("B", b)):
            if isinstance(v, bpy.types.NodeSocket):
                L(v, x.inputs[k])
            else:
                x.inputs[k].default_value = v
        return x.outputs["Result"]

    tc = N("ShaderNodeTexCoord")
    mott = N("ShaderNodeTexNoise")
    mott.inputs["Scale"].default_value = 14
    mott.inputs["Detail"].default_value = 5
    L(tc.outputs["Object"], mott.inputs["Vector"])
    t = rgba(tone)
    c = mix(mott.outputs["Fac"], tuple(x * 0.86 for x in t[:3]) + (1,), tuple(min(1, x * 1.1) for x in t[:3]) + (1,))
    c = mix(attr("blush"), c, rgba(blush))
    c = mix(attr("stubble"), c, tuple(x * 0.45 for x in t[:3]) + (1,))
    c = mix(attr("lips"), c, rgba(lip))
    pale = N("ShaderNodeValue")
    pale.name = "pallor"
    pale.outputs[0].default_value = 0.0
    g = .2126 * t[0] + .7152 * t[1] + .0722 * t[2]   # ashen version of the person's own tone, never another skin colour
    c = mix(pale.outputs[0], c, tuple(min(1, 1.22 * (.3 * x + .7 * g)) for x in t[:3]) + (1,))
    L(c, p.inputs["Base Color"])
    p.inputs["Roughness"].default_value = 0.48
    p.inputs["Specular IOR Level"].default_value = 0.45
    p.inputs["Subsurface Weight"].default_value = 0.18
    p.inputs["Subsurface Scale"].default_value = 0.012
    p.inputs["Subsurface Radius"].default_value = (1.0, 0.35, 0.2)
    _bump(nt, p, 420, 0.12, detail=2, distance=0.0008)
    L(p.outputs[0], out.inputs[0])
    return m


def eye(name, iris="#4a6b7c"):
    """'eyepos' holds the rest position on a unit eyeball looking along -Y."""
    m, nt, out = _mat(name)
    N, L = nt.nodes.new, nt.links.new
    a = N("ShaderNodeAttribute")
    a.attribute_name = "eyepos"
    nrm = N("ShaderNodeVectorMath")
    nrm.operation = "NORMALIZE"
    L(a.outputs["Vector"], nrm.inputs[0])
    dot = N("ShaderNodeVectorMath")
    dot.operation = "DOT_PRODUCT"
    dot.inputs[1].default_value = (0, -1, 0)
    L(nrm.outputs[0], dot.inputs[0])
    ac = N("ShaderNodeMath")
    ac.operation = "ARCCOSINE"
    L(dot.outputs["Value"], ac.inputs[0])
    ramp = N("ShaderNodeValToRGB")
    mp = N("ShaderNodeMapRange")
    mp.inputs["From Max"].default_value = 1.2
    L(ac.outputs[0], mp.inputs["Value"])
    L(mp.outputs[0], ramp.inputs[0])
    e = ramp.color_ramp.elements
    i = rgba(iris)
    e[0].position, e[0].color = 0.0, (0.003, 0.003, 0.004, 1)
    e[1].position, e[1].color = 1.0, (0.72, 0.62, 0.58, 1)
    for pos, col in ((0.155, (0.003, 0.003, 0.004, 1)), (0.18, tuple(x * 0.9 for x in i[:3]) + (1,)),
                     (0.29, tuple(min(1, x * 1.5) for x in i[:3]) + (1,)), (0.36, tuple(x * 0.25 for x in i[:3]) + (1,)),
                     (0.40, (0.80, 0.76, 0.74, 1))):
        el = e.new(pos)
        el.color = col
    p = N("ShaderNodeBsdfPrincipled")
    L(ramp.outputs[0], p.inputs["Base Color"])
    p.inputs["Roughness"].default_value = 0.25
    p.inputs["Coat Weight"].default_value = 1.0
    p.inputs["Coat Roughness"].default_value = 0.02
    L(p.outputs[0], out.inputs[0])
    return m


def fabric(name, color, rough=0.85, fold=0.5):
    m, nt, out = _mat(name)
    N, L = nt.nodes.new, nt.links.new
    p = N("ShaderNodeBsdfPrincipled")
    p.inputs["Base Color"].default_value = rgba(color)
    p.inputs["Roughness"].default_value = rough
    p.inputs["Sheen Weight"].default_value = 0.25
    p.inputs["Sheen Roughness"].default_value = 0.4
    tc = N("ShaderNodeTexCoord")
    mp = N("ShaderNodeMapping")
    mp.inputs["Scale"].default_value = (1, 1, 2.0)
    mp.inputs["Rotation"].default_value = (0.3, 0.5, 0.2)
    L(tc.outputs["Object"], mp.inputs["Vector"])
    big = N("ShaderNodeTexNoise")
    big.inputs["Scale"].default_value = 7
    big.inputs["Detail"].default_value = 2
    big.inputs["Distortion"].default_value = 0.8
    L(mp.outputs[0], big.inputs["Vector"])
    b1 = N("ShaderNodeBump")
    b1.inputs["Strength"].default_value = fold
    b1.inputs["Distance"].default_value = 0.03
    L(big.outputs["Fac"], b1.inputs["Height"])
    fine = N("ShaderNodeTexNoise")
    fine.inputs["Scale"].default_value = 700
    L(tc.outputs["Object"], fine.inputs["Vector"])
    b2 = N("ShaderNodeBump")
    b2.inputs["Strength"].default_value = 0.15
    b2.inputs["Distance"].default_value = 0.0008
    L(fine.outputs["Fac"], b2.inputs["Height"])
    L(b1.outputs[0], b2.inputs["Normal"])
    L(b2.outputs[0], p.inputs["Normal"])
    L(p.outputs[0], out.inputs[0])
    return m


def hair(name, color="#1d120c"):
    m, nt, out = _mat(name)
    N, L = nt.nodes.new, nt.links.new
    p = N("ShaderNodeBsdfPrincipled")
    info = N("ShaderNodeHairInfo")
    mix = N("ShaderNodeMix")
    mix.data_type = "RGBA"
    c = rgba(color)
    mix.inputs["A"].default_value = tuple(x * 0.6 for x in c[:3]) + (1,)
    mix.inputs["B"].default_value = tuple(min(1, x * 1.8) for x in c[:3]) + (1,)
    L(info.outputs["Random"], mix.inputs["Factor"])
    L(mix.outputs["Result"], p.inputs["Base Color"])
    p.inputs["Roughness"].default_value = 0.38
    p.inputs["Specular IOR Level"].default_value = 0.6
    L(p.outputs[0], out.inputs[0])
    return m


def ghost(name, color="#7fd4ff", strength=1.0, core=0.04):
    """X-ray shell: bright at grazing angles, clear when facing the camera."""
    m, nt, out = _mat(name)
    N, L = nt.nodes.new, nt.links.new
    lw = N("ShaderNodeLayerWeight")
    lw.inputs["Blend"].default_value = 0.35
    pw = N("ShaderNodeMath")
    pw.operation = "POWER"
    pw.inputs[1].default_value = 1.6
    L(lw.outputs["Facing"], pw.inputs[0])
    add = N("ShaderNodeMath")
    add.operation = "ADD"
    add.inputs[1].default_value = core
    add.use_clamp = True
    L(pw.outputs[0], add.inputs[0])
    em = N("ShaderNodeEmission")
    em.inputs["Color"].default_value = rgba(color)
    em.inputs["Strength"].default_value = strength
    tr = N("ShaderNodeBsdfTransparent")
    mx = N("ShaderNodeMixShader")
    L(add.outputs[0], mx.inputs[0])
    L(tr.outputs[0], mx.inputs[1])
    L(em.outputs[0], mx.inputs[2])
    L(mx.outputs[0], out.inputs[0])
    return m


def organ(name, a="#8e1f22", b="#d0574c", scale=9.0, wet=0.8, attr=None, attr_color="#e8c07a"):
    m, nt, out = _mat(name)
    N, L = nt.nodes.new, nt.links.new
    p = N("ShaderNodeBsdfPrincipled")
    tc = N("ShaderNodeTexCoord")
    n = N("ShaderNodeTexNoise")
    n.inputs["Scale"].default_value = scale
    n.inputs["Detail"].default_value = 6
    L(tc.outputs["Object"], n.inputs["Vector"])
    r = N("ShaderNodeMapRange")
    r.inputs["From Min"].default_value = 0.35
    r.inputs["From Max"].default_value = 0.68
    L(n.outputs["Fac"], r.inputs["Value"])
    mix = N("ShaderNodeMix")
    mix.data_type = "RGBA"
    mix.inputs["A"].default_value, mix.inputs["B"].default_value = rgba(a), rgba(b)
    L(r.outputs[0], mix.inputs["Factor"])
    col = mix.outputs["Result"]
    if attr:
        at = N("ShaderNodeAttribute")
        at.attribute_name = attr
        m2 = N("ShaderNodeMix")
        m2.data_type = "RGBA"
        L(at.outputs["Fac"], m2.inputs["Factor"])
        L(col, m2.inputs["A"])
        m2.inputs["B"].default_value = rgba(attr_color)
        col = m2.outputs["Result"]
    L(col, p.inputs["Base Color"])
    p.inputs["Roughness"].default_value = 0.38
    p.inputs["Coat Weight"].default_value = wet
    p.inputs["Coat Roughness"].default_value = 0.12
    p.inputs["Subsurface Weight"].default_value = 0.12
    p.inputs["Subsurface Scale"].default_value = 0.02
    glow = N("ShaderNodeEmission")
    glow.name = "glow"
    glow.inputs["Strength"].default_value = 0.0
    L(col, glow.inputs["Color"])
    ad = N("ShaderNodeAddShader")
    _bump(nt, p, scale * 7, 0.25, distance=0.004)
    L(p.outputs[0], ad.inputs[0])
    L(glow.outputs[0], ad.inputs[1])
    L(ad.outputs[0], out.inputs[0])
    return m


def emission(name, color, strength=1.0, alpha=1.0):
    m, nt, out = _mat(name)
    e = nt.nodes.new("ShaderNodeEmission")
    e.inputs["Color"].default_value = rgba(color)
    e.inputs["Strength"].default_value = strength
    if alpha < 1:
        t = nt.nodes.new("ShaderNodeBsdfTransparent")
        x = nt.nodes.new("ShaderNodeMixShader")
        x.inputs[0].default_value = alpha
        nt.links.new(t.outputs[0], x.inputs[1])
        nt.links.new(e.outputs[0], x.inputs[2])
        nt.links.new(x.outputs[0], out.inputs[0])
    else:
        nt.links.new(e.outputs[0], out.inputs[0])
    return m
