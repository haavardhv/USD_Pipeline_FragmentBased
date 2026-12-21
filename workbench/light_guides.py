"""Where the viewport draws a stage's lights, and as what: lines, in world space.

Storm draws no lights itself. An area light is drawn at its real size, with its transform's scale: a rectangle, a
disk, a sphere, a cylinder. What has no size of its own takes the viewport's guide size: the arrow for where a
light points, a spotlight's cone, a distant light's parallel arrows, a dome's half sphere. A mesh light is already
drawn, as its mesh.
"""
import math

from pxr import Gf, Usd, UsdGeom, UsdLux

SEGMENTS = 24                    # of a circle; a multiple of 4, so its quarters are points


def is_light(prim):
    """A light with no geometry of its own. A light type this copy of USD doesn't know (Karma's sky dome,
    outside Houdini) has no LightAPI here, and goes by its name."""
    if prim.IsA(UsdGeom.Gprim):
        return False
    return prim.HasAPI(UsdLux.LightAPI) or str(prim.GetTypeName()).endswith("Light")


def find_lights(stage):
    """The stage's lights, those inside instances too. Not a point instancer's: its prototypes aren't drawn
    where they stand."""
    out = []
    it = iter(Usd.PrimRange.Stage(stage, Usd.TraverseInstanceProxies(Usd.PrimDefaultPredicate)))
    for p in it:
        if p.IsA(UsdGeom.PointInstancer):
            it.PruneChildren()
        elif is_light(p):
            out.append(p)
    return out


def _visible(prim, time):
    """Imageable.ComputeVisibility, for a prim of an unknown type as well."""
    while prim and not prim.IsPseudoRoot():
        attr = prim.GetAttribute("visibility")
        if attr and attr.Get(time) == UsdGeom.Tokens.invisible:
            return False
        prim = prim.GetParent()
    return True


def _circle(point):
    """Lines around point(cos, sin)."""
    p = [point(math.cos(2 * math.pi * i / SEGMENTS), math.sin(2 * math.pi * i / SEGMENTS)) for i in range(SEGMENTS)]
    return [q for i in range(SEGMENTS) for q in (p[i], p[(i + 1) % SEGMENTS])]


def _sphere(r):
    return (_circle(lambda c, s: (c * r, s * r, 0)) + _circle(lambda c, s: (c * r, 0, s * r)) +
            _circle(lambda c, s: (0, c * r, s * r)))


def _arrow(size, x=0.0, y=0.0):
    """An arrow along -Z, where every light points."""
    tip, back, h = (x, y, -size), (x, y, -size * 0.8), size * 0.07
    return [(x, y, 0), tip] + [q for dx, dy in ((h, 0), (-h, 0), (0, h), (0, -h))
                               for q in (tip, (x + dx, y + dy, back[2]))]


def _cone(size, angle):
    """A spotlight's cone, angle degrees from its axis, its slant side as long as size."""
    a = math.radians(angle)
    r, z = size * math.sin(a), -size * math.cos(a)
    return (_circle(lambda c, s: (c * r, s * r, z)) +
            [q for c, s in ((1, 0), (-1, 0), (0, 1), (0, -1)) for q in ((0, 0, 0), (c * r, s * r, z))])


def _dome(size, zup):
    """Half a sphere standing on its horizon, up the stage's up axis."""
    def at(x, y, up):
        return (x * size, y * size, up * size) if zup else (x * size, up * size, y * size)
    out = _circle(lambda c, s: at(c, s, 0))
    half = [(math.cos(math.pi * i / (SEGMENTS // 2)), math.sin(math.pi * i / (SEGMENTS // 2)))
            for i in range(SEGMENTS // 2 + 1)]
    for (c0, s0), (c1, s1) in zip(half, half[1:]):
        out += [at(c0, 0, s0), at(c1, 0, s1), at(0, c0, s0), at(0, c1, s1)]
    return out


def light_lines(prim, time, size):
    """The lines (a flat list of world points, two a line) that draw the light at time, or [] when it's gone,
    inactive or invisible. size is the length of what has no size of its own."""
    if not prim or not prim.IsActive() or not _visible(prim, time):
        return []

    def value(name, default):
        attr = prim.GetAttribute(name)
        v = attr.Get(time) if attr else None
        return default if v is None else v

    kind = str(prim.GetTypeName())
    world = UsdGeom.XformCache(time).GetLocalToWorldTransform(prim)
    real, fixed = [], []          # in the light's space: at its own size, and at the guide size
    if "Dome" in kind:            # its turn moves only the sky's picture, so it stays upright
        zup = UsdGeom.GetStageUpAxis(prim.GetStage()) == UsdGeom.Tokens.z
        at = world.ExtractTranslation()
        return [at + Gf.Vec3d(*p) for p in _dome(size, zup)]
    if kind in ("RectLight", "PortalLight"):
        w, h = value("inputs:width", 1.0) / 2, value("inputs:height", 1.0) / 2
        c = [(-w, -h, 0), (w, -h, 0), (w, h, 0), (-w, h, 0)]
        real = [q for i in range(4) for q in (c[i], c[(i + 1) % 4])]
        fixed = _arrow(size)
    elif kind == "DiskLight":
        r = value("inputs:radius", 0.5)
        real, fixed = _circle(lambda c, s: (c * r, s * r, 0)), _arrow(size)
    elif kind == "CylinderLight":
        r, x = value("inputs:radius", 0.5), value("inputs:length", 1.0) / 2
        for end in (-x, x):
            real += _circle(lambda c, s, e=end: (e, c * r, s * r))
        real += [q for c, s in ((1, 0), (-1, 0), (0, 1), (0, -1)) for q in ((-x, c * r, s * r), (x, c * r, s * r))]
    elif kind == "DistantLight":
        g = size * 0.25
        fixed = [q for x, y in ((0, 0), (g, 0), (-g, 0), (0, g), (0, -g)) for q in _arrow(size, x, y)]
    else:                         # a star: a point light, and any light with no shape known here
        if kind == "SphereLight" and not value("treatAsPoint", False):
            real = _sphere(value("inputs:radius", 0.5))
        s = size * 0.15
        fixed = [q for a in ((s, 0, 0), (0, s, 0), (0, 0, s)) for q in (a, tuple(-v for v in a))]
    if prim.HasAPI(UsdLux.ShapingAPI):
        angle = value("inputs:shaping:cone:angle", 90.0)
        if 0 < angle < 90:        # 90 is a light that isn't narrowed
            fixed += _cone(size, angle)
    turn = Gf.Matrix4d(world)     # without the scale
    turn.Orthonormalize(False)
    return [world.Transform(Gf.Vec3d(*p)) for p in real] + [turn.Transform(Gf.Vec3d(*p)) for p in fixed]
