"""Create proxy: a geo fragment's proxy data file, decimated from one of its render files.

The workbench writes composition only, with this one exception. A proxy is data, so it is published the way
mz_fragment_rop and the Blender exporter publish: through fragment_publish, with the same checks and tags,
next to the render file it came from:

    <name>_geo_<variant | default>_render.usdc   ->   <name>_geo_<variant | default>_proxy.usdc

What the proxy holds:
    /Root                 untyped, carrying nothing, as every geo data file
      merged              one mesh, ProxyMesh, holding every mesh of the render file in /Root's space;
                          a point instancer is kept, with its instance data, and each of its prototypes
                          becomes one decimated mesh. The instances aren't baked out.
      not merged          the render file's hierarchy, each mesh decimated in place (prototypes too);
                          hidden meshes and guides are left out

Each mesh is triangulated and decimated (quadric edge collapse, fast-simplification) to Keep of its
triangles. Only the shape survives: UVs, normals, primvars and the material-slot subsets are left out, since
a proxy is drawn in the viewport, not rendered. Its time samples are left out too: the earliest one is used.
"""
import getpass
import os
import sys

from pxr import Gf, Sdf, Usd, UsdGeom, Vt

HERE = os.path.dirname(os.path.abspath(__file__))
KEEP_ATTRS = ("orientation", "doubleSided", "visibility", "purpose")   # what a decimated mesh keeps, with
                                                                     # its transform (xformOp:*, xformOpOrder)


def fragment_publish():
    """The publish rules shared with mz_fragment_rop, from the repository's houdini/src/mz_fragment_rop."""
    try:
        import fragment_publish as fp
        return fp
    except ImportError:
        pass
    for d in (os.path.join(HERE, "..", "houdini", "src", "mz_fragment_rop"),
              os.environ.get("MZ_FRAGMENT_ROP_SRC", "")):
        if d and os.path.exists(os.path.join(d, "fragment_publish.py")):
            sys.path.insert(0, os.path.abspath(d))
            import fragment_publish as fp
            return fp
    raise ImportError("fragment_publish.py wasn't found: the workbench looks for it in "
                      "houdini/src/mz_fragment_rop beside it in the repository.")


def decimator():
    try:
        import fast_simplification
        return fast_simplification
    except ImportError:
        raise ImportError("Create proxy needs the fast-simplification package, which isn't in the workbench's "
                          "Python yet. Run setup_viewport.bat again (or setup.bat, whichever you installed with), "
                          f"or: \"{sys.executable}\" -m pip install --no-deps fast-simplification")


def is_render_file(path):
    """A geo data file with purpose render: what Create proxy works from."""
    name = os.path.basename(path)
    if not name.endswith((".usdc", ".usd", ".usda")) or "_geo_" not in name:
        return False
    try:
        data = dict(Sdf.Layer.FindOrOpen(path).customLayerData)
    except Exception:
        return False
    if data.get("fragment_type", "geo") != "geo":
        return False
    if "purpose" in data:
        return data["purpose"] == "render"
    return os.path.splitext(name)[0].endswith("_render")


def proxy_path(render_path):
    stem, ext = os.path.splitext(render_path)
    return (stem[:-len("_render")] if stem.endswith("_render") else stem) + "_proxy" + ext


INSTANCE_ATTRS = ("positions", "orientations", "orientationsf", "scales", "protoIndices", "ids", "invisibleIds",
                  "velocities", "angularVelocities", "accelerations", "visibility", "purpose")


def _prototypes(stage):
    """The paths every point instancer draws from: their meshes are drawn through the instancer."""
    out = set()
    for p in stage.Traverse(Usd.TraverseInstanceProxies()):
        if p.IsA(UsdGeom.PointInstancer):
            out.update(UsdGeom.PointInstancer(p).GetPrototypesRel().GetForwardedTargets())
    return out


def _drawn(prim, top, time):
    """Whether prim is drawn, looking at visibility and purpose up to top. A prototype is often hidden
    where it sits, and drawn through its instancer: so for a prototype's mesh, top is the prototype."""
    p = prim
    while p and p.IsValid() and not p.IsPseudoRoot():
        img = UsdGeom.Imageable(p)
        if img:
            if img.GetVisibilityAttr().Get(time) == UsdGeom.Tokens.invisible:
                return False
            if img.GetPurposeAttr().Get() == UsdGeom.Tokens.guide:
                return False
        if p == top:
            break
        p = p.GetParent()
    return True


def _triangles(prim, time):
    """(points (n,3), triangles (m,3)) of a mesh, fan-triangulated with its winding kept, or None."""
    import numpy as np
    m = UsdGeom.Mesh(prim)
    pts, counts, idx = m.GetPointsAttr().Get(time), m.GetFaceVertexCountsAttr().Get(time), \
        m.GetFaceVertexIndicesAttr().Get(time)
    if not pts or not counts or not idx:
        return None
    counts, idx = np.asarray(counts), np.asarray(idx)
    starts = np.concatenate([[0], np.cumsum(counts)[:-1]])
    tris = []
    for k in range(3, int(counts.max()) + 1):
        faces = starts[counts == k]
        if not len(faces):
            continue
        for i in range(1, k - 1):
            tris.append(np.stack([idx[faces], idx[faces + i], idx[faces + i + 1]], axis=1))
    if not tris:
        return None
    return np.asarray(pts, dtype=np.float64), np.concatenate(tris)


def _top(prim, protos):
    """The prototype prim sits in, or None when it isn't in one."""
    p = prim.GetParent()
    while p and not p.IsPseudoRoot():
        if p.GetPath() in protos:
            return p
        p = p.GetParent()
    return None


def _meshes(stage, time, protos=None):
    """[(prim, points, triangles)] for every mesh in the file that is drawn, directly or through an
    instancer. A prototype's mesh is counted once, however many instances draw it."""
    protos = _prototypes(stage) if protos is None else protos
    out = []
    for p in stage.Traverse():
        if not p.IsA(UsdGeom.Mesh) or not _drawn(p, _top(p, protos), time):
            continue
        tri = _triangles(p, time)
        if tri:
            out.append((p, tri[0], tri[1]))
    return out


def _collect(top, time, protos):
    """What sits under top, short of any instancer: (meshes [(prim, points, triangles)], instancers)."""
    meshes, instancers = [], []
    it = iter(Usd.PrimRange(top, Usd.TraverseInstanceProxies()))
    for p in it:
        if p == top:
            continue
        if p.GetPath() in protos:                   # drawn through its instancer, not here
            it.PruneChildren()
            continue
        if p.IsA(UsdGeom.PointInstancer):
            if _drawn(p, top, time):
                instancers.append(p)
            it.PruneChildren()
            continue
        if p.IsA(UsdGeom.Mesh) and _drawn(p, top, time):
            tri = _triangles(p, time)
            if tri:
                meshes.append((p, tri[0], tri[1]))
    return meshes, instancers


def _unique(spec, name):
    n, i = name, 1
    while n in spec.nameChildren:
        i += 1
        n = f"{name}{i}"
    return n


def _set_transform(spec, m):
    if Gf.IsClose(m, Gf.Matrix4d(1.0), 1e-9):
        return
    a = Sdf.AttributeSpec(spec, "xformOp:transform", Sdf.ValueTypeNames.Matrix4d)
    a.default = m
    o = Sdf.AttributeSpec(spec, "xformOpOrder", Sdf.ValueTypeNames.TokenArray, Sdf.VariabilityUniform)
    o.default = Vt.TokenArray(["xformOp:transform"])


def _merge_into(dst, top, ctx):
    """Every mesh under top (short of instancers) as one decimated ProxyMesh in dst, in top's space; every
    instancer under top kept, with its instance data, its prototypes each merged the same way."""
    import numpy as np
    meshes, instancers = _collect(top, ctx["time"], ctx["protos"])
    if meshes:
        pts, tris, offset = [], [], 0
        for prim, local, t in meshes:
            m = np.array(ctx["xf"].ComputeRelativeTransform(prim, top)[0], dtype=np.float64)  # p' = p * M
            pts.append((np.hstack([local, np.ones((len(local), 1))]) @ m)[:, :3])
            tris.append(t + offset)
            offset += len(local)
            ctx["before"] += len(t)
            ctx["meshes"] += 1
        p, t = _decimate(np.concatenate(pts), np.concatenate(tris), ctx["keep"], ctx["borders"])
        _write_mesh(dst, _unique(dst, "ProxyMesh"), p, t)
        ctx["after"] += len(t)
    for inst in instancers:
        spec = Sdf.PrimSpec(dst, _unique(dst, inst.GetName()), Sdf.SpecifierDef, "PointInstancer")
        _set_transform(spec, ctx["xf"].ComputeRelativeTransform(inst, top)[0])
        for name in INSTANCE_ATTRS:
            src = ctx["srcL"].GetAttributeAtPath(inst.GetPath().AppendProperty(name))
            if src:                                  # time samples and all
                Sdf.CopySpec(ctx["srcL"], src.path, spec.layer, spec.path.AppendProperty(name))
            else:
                a = inst.GetAttribute(name)
                if a and a.HasAuthoredValue():
                    s = Sdf.AttributeSpec(spec, name, a.GetTypeName(), a.GetVariability())
                    s.default = a.Get(ctx["time"])
        scope = Sdf.PrimSpec(spec, "Prototypes", Sdf.SpecifierDef, "Scope")
        targets = []
        for path in UsdGeom.PointInstancer(inst).GetPrototypesRel().GetForwardedTargets():
            proto = inst.GetStage().GetPrimAtPath(path)
            pspec = Sdf.PrimSpec(scope, _unique(scope, path.name), Sdf.SpecifierDef, "Xform")
            if proto and proto.IsA(UsdGeom.Xformable):   # an instance carries its prototype's own transform
                _set_transform(pspec, UsdGeom.Xformable(proto).GetLocalTransformation(ctx["time"]))
            if proto:
                _merge_into(pspec, proto, ctx)
            targets.append(pspec.path)
        rel = Sdf.RelationshipSpec(spec, "prototypes", False)
        rel.targetPathList.explicitItems = targets
        n = inst.GetAttribute("protoIndices").Get(ctx["time"])
        ctx["instancers"] += 1
        ctx["instances"] += len(n) if n else 0


def _decimate(points, tris, keep, borders):
    fs = decimator()
    if len(tris) < 8 or keep >= 0.999:
        return points, tris
    p, t = fs.simplify(points, tris.astype("int32"), target_reduction=1.0 - keep, preserve_border=borders)
    return p, t


def _write_mesh(spec_parent, name, points, tris):
    import numpy as np
    spec = spec_parent.nameChildren.get(name) or Sdf.PrimSpec(spec_parent, name, Sdf.SpecifierDef, "Mesh")
    spec.typeName = "Mesh"
    def attr(n, t, v, uniform=False):
        a = spec.attributes.get(n) or Sdf.AttributeSpec(spec, n, t, Sdf.VariabilityUniform if uniform else
                                                         Sdf.VariabilityVarying)
        a.default = v
    pts = Vt.Vec3fArray.FromNumpy(np.asarray(points, dtype=np.float32))
    attr("points", Sdf.ValueTypeNames.Point3fArray, pts)
    attr("faceVertexCounts", Sdf.ValueTypeNames.IntArray, Vt.IntArray([3] * len(tris)))
    attr("faceVertexIndices", Sdf.ValueTypeNames.IntArray, Vt.IntArray.FromNumpy(np.asarray(tris, dtype=np.int32).ravel()))
    attr("subdivisionScheme", Sdf.ValueTypeNames.Token, "none", uniform=True)
    ext = UsdGeom.PointBased.ComputeExtent(pts)
    attr("extent", Sdf.ValueTypeNames.Float3Array, ext)
    return spec


def build(render_path, out_path, keep=0.1, merge=True, borders=False):
    """Write the proxy for render_path to out_path. Returns a stats dict: meshes, before, after (triangles),
    instancers, instances. The layer is built in memory and written once, whole: a failure leaves no file."""
    src = Usd.Stage.Open(render_path)
    time = Usd.TimeCode.EarliestTime()
    srcL = src.GetRootLayer()
    protos = _prototypes(src)
    ctx = dict(time=time, protos=protos, xf=UsdGeom.XformCache(time), srcL=srcL, keep=keep, borders=borders,
               meshes=0, before=0, after=0, instancers=0, instances=0)
    if not _meshes(src, time, protos):
        raise ValueError(f"{os.path.basename(render_path)} has no drawn mesh to make a proxy from.")
    L = Sdf.Layer.CreateAnonymous("proxy.usdc")
    for k in ("upAxis", "metersPerUnit", "framesPerSecond", "timeCodesPerSecond"):
        if srcL.pseudoRoot.HasInfo(k):
            L.pseudoRoot.SetInfo(k, srcL.pseudoRoot.GetInfo(k))
    data = dict(srcL.customLayerData)
    L.customLayerData = {k: data[k] for k in ("variant_set", "variant") if k in data}
    root = Sdf.CreatePrimInLayer(L, "/Root")
    root.specifier = Sdf.SpecifierDef                # untyped, carrying nothing
    L.defaultPrim = "Root"
    top = src.GetPrimAtPath("/Root") or src.GetPseudoRoot()
    if merge:
        _merge_into(root, top, ctx)
    else:
        for c in srcL.GetPrimAtPath("/Root").nameChildren:       # the hierarchy, as it is
            Sdf.CopySpec(srcL, c.path, L, c.path)
        drawn = {m[0].GetPath(): m for m in _meshes(src, time, protos)}
        for p in src.Traverse():
            if not p.IsA(UsdGeom.Mesh):
                continue
            spec = L.GetPrimAtPath(p.GetPath())
            if spec is None:
                continue
            if p.GetPath() not in drawn:             # hidden or a guide: not in the proxy
                del spec.nameParent.nameChildren[spec.name]
                continue
            for a in list(spec.attributes):
                if a.name not in KEEP_ATTRS and not a.name.startswith("xformOp"):
                    spec.RemoveProperty(a)
            for r in list(spec.relationships):
                spec.RemoveProperty(r)
            for child in list(spec.nameChildren):
                if child.typeName == "GeomSubset":
                    del spec.nameChildren[child.name]
            if spec.HasInfo("apiSchemas"):
                spec.ClearInfo("apiSchemas")
            _prim, local, t = drawn[p.GetPath()]
            pts, tt = _decimate(local, t, keep, borders)
            _write_mesh(spec.nameParent, spec.name, pts, tt)
            ctx["meshes"] += 1
            ctx["before"] += len(t)
            ctx["after"] += len(tt)
        for p in src.Traverse():
            if p.IsA(UsdGeom.PointInstancer):
                n = p.GetAttribute("protoIndices").Get(time)
                ctx["instancers"] += 1
                ctx["instances"] += len(n) if n else 0
    _instancer_extents(L, time)
    if not L.Export(out_path):
        raise ValueError(f"Could not write {out_path}.")
    return ctx


def _instancer_extents(L, time):
    """A point instancer's extent covers its instances: worked out once the proxy is whole."""
    stage = Usd.Stage.Open(L)
    for p in stage.Traverse():
        if p.IsA(UsdGeom.PointInstancer):
            ext = UsdGeom.Boundable.ComputeExtentFromPlugins(UsdGeom.Boundable(p), time)
            if ext:
                spec = L.GetPrimAtPath(p.GetPath())
                a = spec.attributes.get("extent") or Sdf.AttributeSpec(spec, "extent", Sdf.ValueTypeNames.Float3Array)
                a.default = ext


def _remove(path):
    """Delete path if it's there. False when something still has it open (Windows refuses then)."""
    try:
        if os.path.exists(path):
            os.remove(path)
        return True
    except OSError:
        return False


def create(project, render_path, keep=0.1, merge=True, borders=False):
    """Decimate render_path and publish it as its proxy, through fragment_publish. Returns (path, report
    lines). Raises ValueError with the reasons when the file doesn't fit the geo rules."""
    decimator()                                      # missing: say so before anything is written
    fp = fragment_publish()
    data = dict(Sdf.Layer.FindOrOpen(render_path).customLayerData)
    folder = os.path.dirname(render_path)
    req = fp.Request(project.root, "geo", os.path.basename(folder), artist=getpass.getuser(),
                     comment=f"proxy: {int(round(keep * 100))}% of {os.path.basename(render_path)}"
                             + (", one mesh" if merge else ""),
                     status="placeholder", hip_file=render_path, rop_path="workbench Create proxy",
                     variant_set=data.get("variant_set", ""), variant=data.get("variant", ""), purpose="proxy")
    temp = req.temp_output()
    if not _remove(temp):
        raise ValueError(f"An earlier publish left {os.path.basename(temp)} behind, and a program still has it "
                         "open. Close it (restart the workbench if it's this one), delete the file, and try again.")
    try:
        s = build(render_path, temp, keep, merge, borders)
    except Exception:
        _remove(temp)                                # never hide the real error behind a failed clean-up
        raise
    path, notes = fp.publish_file(req, temp)
    open_layer = Sdf.Layer.Find(path)                # a view holding the old proxy shows the new one
    if open_layer:
        open_layer.Reload(force=True)
    line = (f"{s['meshes']} mesh{'es' if s['meshes'] != 1 else ''}, {s['before']:,} triangles → {s['after']:,} "
            f"({100 * s['after'] / max(s['before'], 1):.0f}%)" + (", merged" if merge else ""))
    if s["instancers"]:
        line += (f"; {s['instancers']} point instancer{'s' if s['instancers'] != 1 else ''} kept "
                 f"({s['instances']:,} instances), each prototype decimated")
    return path, [line] + list(notes)


def triangle_count(render_path):
    """How many triangles the render file's drawn meshes make, for the dialog."""
    try:
        return sum(len(m[2]) for m in _meshes(Usd.Stage.Open(render_path), Usd.TimeCode.EarliestTime()))
    except Exception:
        return 0
