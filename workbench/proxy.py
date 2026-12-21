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

Each mesh is made lighter one of three ways (Settings.method; the work is in proxy_mesh.py):
    decimate       triangles, collapsed to Keep of what there was
    quads          quad remesh: new, even quads over the shape, Keep of its triangles
    unsubdivide    subdivision levels taken back out, where the mesh was subdivided

Normals are flat (none written, which USD draws faceted) or smooth. Only the shape survives otherwise: UVs,
primvars and the material-slot subsets are left out, since a proxy is drawn in the viewport, not rendered.
Its time samples are left out too: the earliest one is used.

build() writes a proxy anywhere, which is what the panel previews; publish() takes a built one into the
fragment; create() does both.
"""
import dataclasses
import getpass
import os
import shutil
import sys

from pxr import Gf, Sdf, Usd, UsdGeom, Vt

import proxy_mesh
from proxy_mesh import decimator, triangle_total  # noqa: F401  (decimator: whether the package is there)

HERE = os.path.dirname(os.path.abspath(__file__))
KEEP_ATTRS = ("orientation", "doubleSided", "visibility", "purpose")   # what a decimated mesh keeps, with
                                                                     # its transform (xformOp:*, xformOpOrder)

METHODS = {"decimate": "Decimate", "quads": "Quad remesh", "unsubdivide": "Un-subdivide"}
NORMALS = {"flat": "Flat", "smooth": "Smooth"}
SMALL = 100                      # quad remesh leaves meshes of fewer triangles as they are


@dataclasses.dataclass(frozen=True)
class Settings:
    method: str = "decimate"
    keep: float = 0.1            # decimate and quads: the share of triangles kept, a quad counting as two
    levels: int = 1              # unsubdivide: how many to take out
    merge: bool = True           # one mesh for the whole file, or the render file's hierarchy
    borders: bool = False        # decimate and quads: open edges stay in place
    sharp: bool = False          # quads: follow sharp edges
    normals: str = "flat"
    angle: float = 60.0          # smooth normals: an edge that turns more than this stays sharp

    def describe(self):
        what = (f"un-subdivided {self.levels}x" if self.method == "unsubdivide" else
                f"{'quad remesh, ' if self.method == 'quads' else ''}{self.keep * 100:.3g}%")
        return what + (", one mesh" if self.merge else "") + \
            (f", smooth to {self.angle:g} degrees" if self.normals == "smooth" else "")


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


def _faces(prim, time):
    """(points (n,3), counts, indices) of a mesh, wound right-handed whatever its orientation, or None."""
    import numpy as np
    m = UsdGeom.Mesh(prim)
    pts, counts, idx = m.GetPointsAttr().Get(time), m.GetFaceVertexCountsAttr().Get(time), \
        m.GetFaceVertexIndicesAttr().Get(time)
    if not pts or not counts or not idx:
        return None
    counts, idx = np.asarray(counts, np.int64), np.asarray(idx, np.int64)
    if counts.min() < 3:                             # points and lines aren't faces
        idx, counts = idx[np.repeat(counts >= 3, counts)], counts[counts >= 3]
        if not len(counts):
            return None
    if _left_handed(prim, time):
        idx = proxy_mesh.flip(counts, idx)
    return np.asarray(pts, dtype=np.float64), counts, idx


def _left_handed(prim, time):
    return UsdGeom.Mesh(prim).GetOrientationAttr().Get(time) == UsdGeom.Tokens.leftHanded


def _top(prim, protos):
    """The prototype prim sits in, or None when it isn't in one."""
    p = prim.GetParent()
    while p and not p.IsPseudoRoot():
        if p.GetPath() in protos:
            return p
        p = p.GetParent()
    return None


def _meshes(stage, time, protos=None):
    """[(prim, points, counts, indices)] for every mesh in the file that is drawn, directly or through an
    instancer. A prototype's mesh is counted once, however many instances draw it."""
    protos = _prototypes(stage) if protos is None else protos
    out = []
    for p in stage.Traverse():
        if not p.IsA(UsdGeom.Mesh) or not _drawn(p, _top(p, protos), time):
            continue
        faces = _faces(p, time)
        if faces:
            out.append((p, *faces))
    return out


def _collect(top, time, protos):
    """What sits under top, short of any instancer: (meshes [(prim, points, counts, indices)], instancers)."""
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
            faces = _faces(p, time)
            if faces:
                meshes.append((p, *faces))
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
        pts, counts, idx, offset = [], [], [], 0
        for prim, local, c, i in meshes:
            m = np.array(ctx["xf"].ComputeRelativeTransform(prim, top)[0], dtype=np.float64)  # p' = p * M
            pts.append((np.hstack([local, np.ones((len(local), 1))]) @ m)[:, :3])
            if np.linalg.det(m[:3, :3]) < 0:         # mirrored: the faces would point inwards
                i = proxy_mesh.flip(c, i)
            counts.append(c)
            idx.append(i + offset)
            offset += len(local)
            ctx["meshes"] += 1
        spec = Sdf.PrimSpec(dst, _unique(dst, "ProxyMesh"), Sdf.SpecifierDef, "Mesh")
        ctx["jobs"].append((spec, np.concatenate(pts), np.concatenate(counts), np.concatenate(idx), False))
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


def _reduce(meshes, st):
    """[(points, counts, indices)] made lighter as st says. Returns (the same list, lighter, and notes: how
    many were kept whole because QuadriFlow refused them, why, and whether every un-subdivide was exact)."""
    notes = {"refused": 0, "why": "", "exact": True}
    if st.method == "quads":
        out = list(meshes)
        big = [k for k, m in enumerate(meshes) if triangle_total(m[1]) >= SMALL]
        if big and st.keep < 0.999:
            made, notes["why"] = proxy_mesh.quad_remesh([meshes[k] for k in big], st.keep, st.sharp, st.borders)
            for k, m in zip(big, made):
                if m is not None:
                    out[k] = m
            notes["refused"] = sum(m is None for m in made)
            if notes["refused"] == len(big):
                raise ValueError(f"Quad remesh could not take this shape. {notes['why']}")
        return out, notes
    if st.method == "unsubdivide":
        out = []
        for p, c, i in meshes:
            *m, exact = proxy_mesh.unsubdivide(p, c, i, st.levels)
            out.append(tuple(m))
            notes["exact"] = notes["exact"] and exact
        return out, notes
    return [proxy_mesh.decimate(p, c, i, st.keep, st.borders) for p, c, i in meshes], notes


def _write_mesh(spec, points, counts, idx, left, st):
    """The mesh into spec, wound right-handed as it comes, or left-handed when that's what spec says."""
    import numpy as np

    def attr(n, t, v, uniform=False):
        a = spec.attributes.get(n) or Sdf.AttributeSpec(spec, n, t, Sdf.VariabilityUniform if uniform else
                                                         Sdf.VariabilityVarying)
        a.default = v
        return a
    points = np.asarray(points, dtype=np.float32)
    normals = proxy_mesh.smooth_normals(points, counts, idx, st.angle) if st.normals == "smooth" else None
    if left:
        if normals and normals[1] == "faceVarying":  # per corner: they turn round with the corners
            normals = normals[0][proxy_mesh.flip(counts, np.arange(len(idx)))], normals[1]
        idx = proxy_mesh.flip(counts, idx)
    pts = Vt.Vec3fArray.FromNumpy(points)
    attr("points", Sdf.ValueTypeNames.Point3fArray, pts)
    attr("faceVertexCounts", Sdf.ValueTypeNames.IntArray, Vt.IntArray.FromNumpy(np.asarray(counts, np.int32)))
    attr("faceVertexIndices", Sdf.ValueTypeNames.IntArray, Vt.IntArray.FromNumpy(np.asarray(idx, np.int32)))
    attr("subdivisionScheme", Sdf.ValueTypeNames.Token, "none", uniform=True)
    attr("extent", Sdf.ValueTypeNames.Float3Array, UsdGeom.PointBased.ComputeExtent(pts))
    if normals:
        a = attr("normals", Sdf.ValueTypeNames.Normal3fArray,
                 Vt.Vec3fArray.FromNumpy(np.asarray(normals[0], np.float32)))
        a.SetInfo("interpolation", normals[1])


def build(render_path, out_path, settings=Settings()):
    """Write the proxy for render_path to out_path. Returns a stats dict: meshes, before and after (triangles),
    faces, instancers, instances, and _reduce's notes. The layer is built in memory and written once, whole: a failure leaves no file."""
    src = Usd.Stage.Open(render_path)
    time = Usd.TimeCode.EarliestTime()
    srcL = src.GetRootLayer()
    protos = _prototypes(src)
    ctx = dict(time=time, protos=protos, xf=UsdGeom.XformCache(time), srcL=srcL, jobs=[], meshes=0,
               instancers=0, instances=0)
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
    if settings.merge:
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
            ctx["jobs"].append((spec, *drawn[p.GetPath()][1:], _left_handed(p, time)))
            ctx["meshes"] += 1
        for p in src.Traverse():
            if p.IsA(UsdGeom.PointInstancer):
                n = p.GetAttribute("protoIndices").Get(time)
                ctx["instancers"] += 1
                ctx["instances"] += len(n) if n else 0
    stats = {k: ctx[k] for k in ("meshes", "instancers", "instances")}
    stats["before"] = sum(triangle_total(j[2]) for j in ctx["jobs"])
    made, notes = _reduce([j[1:4] for j in ctx["jobs"]], settings)
    stats.update(notes)
    for (spec, _p, _c, _i, left), mesh in zip(ctx["jobs"], made):
        _write_mesh(spec, *mesh, left, settings)
    stats["after"] = sum(triangle_total(m[1]) for m in made)
    stats["faces"] = sum(len(m[1]) for m in made)
    _instancer_extents(L, time)
    if not L.Export(out_path):
        raise ValueError(f"Could not write {out_path}.")
    return stats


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


def report(s, settings):
    """What a build did, in one line."""
    line = (f"{s['meshes']} mesh{'es' if s['meshes'] != 1 else ''}, {s['before']:,} triangles → {s['after']:,} "
            f"({100 * s['after'] / max(s['before'], 1):.3g}%)" + (", merged" if settings.merge else ""))
    if s["instancers"]:
        line += (f"; {s['instancers']} point instancer{'s' if s['instancers'] != 1 else ''} kept "
                 f"({s['instances']:,} instances), each prototype made lighter")
    if s["refused"]:
        line += f"; {s['refused']} kept whole, since QuadriFlow refused them ({s['why']})"
    if not s["exact"]:
        line += "; not a subdivided mesh, so un-subdivide is approximate"
    return line


def publish(project, render_path, settings, stats, built=None):
    """Publish render_path's proxy through fragment_publish. built is a file build() already wrote (the one
    previewed), with its stats; without it, it's built here. Returns (path, report lines). Raises ValueError
    with the reasons when the file doesn't fit the geo rules."""
    fp = fragment_publish()
    data = dict(Sdf.Layer.FindOrOpen(render_path).customLayerData)
    folder = os.path.dirname(render_path)
    req = fp.Request(project.root, "geo", os.path.basename(folder), artist=getpass.getuser(),
                     comment=f"proxy: {settings.describe()} of {os.path.basename(render_path)}",
                     status="placeholder", hip_file=render_path, rop_path="workbench Create proxy",
                     variant_set=data.get("variant_set", ""), variant=data.get("variant", ""), purpose="proxy")
    temp = req.temp_output()
    if not _remove(temp):
        raise ValueError(f"An earlier publish left {os.path.basename(temp)} behind, and a program still has it "
                         "open. Close it (restart the workbench if it's this one), delete the file, and try again.")
    try:
        if built:
            shutil.copyfile(built, temp)
        else:
            stats = build(render_path, temp, settings)
    except Exception:
        _remove(temp)                                # never hide the real error behind a failed clean-up
        raise
    path, notes = fp.publish_file(req, temp)
    open_layer = Sdf.Layer.Find(path)                # a view holding the old proxy shows the new one
    if open_layer:
        open_layer.Reload(force=True)
    return path, [report(stats, settings)] + list(notes)


def create(project, render_path, settings=Settings()):
    """Build render_path's proxy and publish it, for scripts. Returns (path, report lines)."""
    if settings.method == "decimate":
        decimator()                                  # missing: say so before anything is written
    return publish(project, render_path, settings, None)


def triangle_count(render_path):
    """How many triangles the render file's drawn meshes make, for the dialog."""
    try:
        return sum(triangle_total(m[2]) for m in _meshes(Usd.Stage.Open(render_path), Usd.TimeCode.EarliestTime()))
    except Exception:
        return 0
