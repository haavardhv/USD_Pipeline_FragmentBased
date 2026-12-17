"""Bounds that hug what's drawn. USD's own bounds wrap each mesh's extent box, and once a mesh is rotated
that box, wrapped again in a world-aligned one, grows past the geometry: a head turned 126 degrees came out
2.6 tall instead of 1.6. These take each mesh's points to world space instead. The viewport draws and
frames with them, and the fragment assembler writes them as a front door's extentsHint.
"""
from pxr import Gf, Usd, UsdGeom

TIGHT_BOUNDS_LIMIT = 50000      # boundable prims; past this, bounds come from extents, as usdview's do


def tight_bound(prims, purposes, time):
    """The world box around what prims draw, from their points: a rotated mesh's box hugs it, where USD's
    own bounds wrap its rotated extent box and grow. An unloaded payload counts with its extentsHint. None
    past TIGHT_BOUNDS_LIMIT, so a heavy scene falls back to usdview's bounds."""
    box, n = Gf.Range3d(), 0
    xf = UsdGeom.XformCache(time)
    allowed = set(purposes)
    order = list(UsdGeom.Imageable.GetOrderedPurposeTokens())    # extentsHint holds one box per purpose
    hinted = set()

    def from_hint(p):
        """An unloaded prim counts through the nearest extentsHint at or above it."""
        a = p
        while a and not a.IsPseudoRoot():
            attr = UsdGeom.ModelAPI(a).GetExtentsHintAttr()
            if attr.HasAuthoredValue():
                if a.GetPath() in hinted:
                    return
                hinted.add(a.GetPath())
                ext, world = attr.Get(time) or [], xf.GetLocalToWorldTransform(a)
                for i in range(0, len(ext) - 1, 2):
                    if i // 2 < len(order) and order[i // 2] in allowed:
                        r = Gf.BBox3d(Gf.Range3d(Gf.Vec3d(ext[i]), Gf.Vec3d(ext[i + 1])), world)
                        box.UnionWith(r.ComputeAlignedRange())
                return
            a = a.GetParent()

    pred = Usd.TraverseInstanceProxies(Usd.PrimIsActive & Usd.PrimIsDefined & ~Usd.PrimIsAbstract)
    for top in prims:
        if not top or not top.IsActive():
            continue
        it = iter(Usd.PrimRange(top, pred))
        for p in it:
            if not p.IsLoaded():
                from_hint(p)
                it.PruneChildren()
                continue
            if not p.IsA(UsdGeom.Imageable):
                continue
            img = UsdGeom.Imageable(p)
            if img.GetVisibilityAttr().Get(time) == UsdGeom.Tokens.invisible:
                it.PruneChildren()
                continue
            if not (p.IsA(UsdGeom.Gprim) or p.IsA(UsdGeom.PointInstancer)):
                continue
            if img.ComputePurpose() not in allowed:
                it.PruneChildren()
                continue
            n += 1
            if n > TIGHT_BOUNDS_LIMIT:
                return None
            ext = UsdGeom.Boundable.ComputeExtentFromPlugins(UsdGeom.Boundable(p), time,
                                                             xf.GetLocalToWorldTransform(p))
            if ext:
                box.UnionWith(Gf.Range3d(Gf.Vec3d(ext[0]), Gf.Vec3d(ext[1])))
            if p.IsA(UsdGeom.PointInstancer):
                it.PruneChildren()                   # its prototypes count through the instancer
    return box




def extents_hint(prim, time):
    """prim's extentsHint from its geometry's points: one box per purpose (default, render, proxy, guide),
    in prim's own space, trailing empty purposes left out, as UsdGeomModelAPI.ComputeExtentsHint writes it.
    prim must have no transform of its own above it (a front door's /Root). Falls back to
    ComputeExtentsHint past TIGHT_BOUNDS_LIMIT."""
    order = list(UsdGeom.Imageable.GetOrderedPurposeTokens())
    pairs = []
    for p in order:
        r = tight_bound([prim], [p], time)
        if r is None:
            hint = UsdGeom.ModelAPI(prim).ComputeExtentsHint(UsdGeom.BBoxCache(time, order))
            return [tuple(x) for x in hint]
        pairs.append(r)
    while pairs and pairs[-1].IsEmpty():
        pairs.pop()
    out = []
    for r in pairs:
        if r.IsEmpty():
            out += [(3.4028234663852886e38,) * 3, (-3.4028234663852886e38,) * 3]
        else:
            out += [tuple(r.GetMin()), tuple(r.GetMax())]
    return out
