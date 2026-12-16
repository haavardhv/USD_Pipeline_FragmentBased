"""Blender's USD export -> the shape a geo fragment's data file must have. No Blender here: it works on the
file Blender wrote, so it's tested outside it, and it never touches the user's own USD exports.

Blender can't author that shape itself, so these changes are fixed and the same for every file:

    /Root                   Blender writes an Xform with its own customData.   -> untyped, carrying nothing
    /Root/<Collection>      Blender puts the Y-up rotation here.                -> carries nothing; the rotation
                                                                                   is multiplied into each
                                                                                   object below it
    materials               Blender writes them, and binds them.              -> removed, with every binding
    material slots          Blender writes a GeomSubset per slot, when a mesh  -> kept: the face sets a
                            uses more than one.                                   binding fragment binds to
    Body.001                Blender keeps object and mesh names unique in the  -> Body, so every variant has
                            whole .blend, so a second Body is Body.001.           the same prim paths (unless
                                                                                  a sibling is already Body)

Nothing the artist chose is changed: names, hierarchy and geometry stay as Blender wrote them.
"""
import re

from pxr import Gf, Sdf, Usd, UsdGeom, UsdShade

BLENDER_NAMES = ("userProperties:blender:object_name", "userProperties:blender:data_name")
DUPLICATE = re.compile(r"\.\d{3,}$")


def _safe(name):
    """A Blender name as Blender's exporter makes it a prim name."""
    name = re.sub(r"[^A-Za-z0-9_]", "_", name)
    return name if name and not name[0].isdigit() else "_" + name


def _drop_api(spec, name):
    op = spec.GetInfo("apiSchemas") if spec.HasInfo("apiSchemas") else None
    if op is None:
        return
    lists = {k: [x for x in getattr(op, k) if x != name]
             for k in ("explicitItems", "prependedItems", "appendedItems", "deletedItems")}
    new = Sdf.TokenListOp()
    if op.isExplicit:
        new.explicitItems = lists["explicitItems"]
    else:
        new.prependedItems, new.appendedItems, new.deletedItems = \
            lists["prependedItems"], lists["appendedItems"], lists["deletedItems"]
    if any(lists.values()):
        spec.SetInfo("apiSchemas", new)
    else:
        spec.ClearInfo("apiSchemas")


def _set_local(prim, matrix):
    xf = UsdGeom.Xformable(prim)
    for op in xf.GetOrderedXformOps():
        prim.RemoveProperty(op.GetName())
    if matrix != Gf.Matrix4d(1):
        xf.ClearXformOpOrder()
        xf.MakeMatrixXform().Set(matrix)
    else:
        prim.RemoveProperty("xformOpOrder")         # an empty order is still an opinion


def _push_down(prim, matrix):
    """Give each object below prim the transform it had under prim's: child' = child * matrix."""
    for child in prim.GetChildren():
        if child.IsA(UsdGeom.Xformable):
            _set_local(child, UsdGeom.Xformable(child).GetLocalTransformation() * matrix)
        else:
            _push_down(child, matrix)


def to_fragment_layout(path, prim_name):
    """Rewrite the file Blender wrote at path, in place. Returns notes on what it changed."""
    layer = Sdf.Layer.FindOrOpen(path)
    layer.Reload(force=True)                         # Blender wrote it with the same USD: drop any cached copy
    stage = Usd.Stage.Open(layer)
    notes = []
    root = stage.GetPrimAtPath("/Root")
    group = stage.GetPrimAtPath(f"/Root/{prim_name}")
    if not root or not group:
        raise ValueError(f"Blender's export has no /Root/{prim_name}: did the collection export anything?")

    # The axis conversion: off /Root and the collection prim, into the objects.
    for p in (root, group):
        m = UsdGeom.Xformable(p).GetLocalTransformation() if p.IsA(UsdGeom.Xformable) else Gf.Matrix4d(1)
        if m != Gf.Matrix4d(1):
            _push_down(p, m)
            notes.append(f"moved the Z-up to Y-up rotation from {p.GetPath()} into the objects below it")
        if p.IsA(UsdGeom.Xformable):
            _set_local(p, Gf.Matrix4d(1))

    # Materials and bindings out; the slots' GeomSubsets stay.
    materials = [p.GetPath() for p in stage.Traverse() if p.IsA(UsdShade.Material)]
    for path in materials:
        stage.RemovePrim(path)
    removed = len(materials)
    for path in [p.GetPath() for p in stage.Traverse() if p.GetName() == "_materials" and not p.GetChildren()]:
        stage.RemovePrim(path)
    bindings = []

    def unbind(path):
        spec = layer.GetObjectAtPath(path)
        if isinstance(spec, Sdf.PrimSpec):
            for rel in list(spec.relationships):
                if rel.name.startswith("material:binding"):
                    bindings.append(rel.path)
            _drop_api(spec, "MaterialBindingAPI")
    layer.Traverse(Sdf.Path.absoluteRootPath, unbind)
    for p in bindings:
        layer.GetPrimAtPath(p.GetPrimPath()).RemoveProperty(layer.GetObjectAtPath(p))
    if removed or bindings:
        notes.append(f"removed {removed} material(s) and {len(bindings)} binding(s): materials are mtl and "
                     "binding fragments")

    notes += _undo_duplicate_names(layer)

    # /Root: untyped, carrying nothing; the front door types the prim it lands on. The collection prim:
    # carries nothing either.
    rs = layer.GetPrimAtPath("/Root")
    rs.ClearInfo("typeName")
    for spec in (rs, layer.GetPrimAtPath(f"/Root/{prim_name}")):
        if spec.HasInfo("customData"):
            spec.ClearInfo("customData")
    layer.defaultPrim = "Root"
    stage.SetMetadata("upAxis", UsdGeom.Tokens.y)
    stage.SetMetadata("metersPerUnit", 1.0)
    layer.Save()
    return notes


def _undo_duplicate_names(layer):
    """Body_001 -> Body, where Blender named it Body.001 only because another Body exists in the .blend.
    Reads the names Blender recorded (author_blender_name), then removes them."""
    renames, spare = [], []

    def visit(path):
        spec = layer.GetObjectAtPath(path)
        if not isinstance(spec, Sdf.PrimSpec):
            return
        attrs = spec.attributes
        names = [attrs[n].default for n in BLENDER_NAMES if n in attrs]
        for n in BLENDER_NAMES:
            if n in attrs:
                spec.RemoveProperty(attrs[n])
        if not names:
            return
        # A merged object and mesh prim is named after the object, else after the mesh.
        wanted = _safe(DUPLICATE.sub("", names[0]))
        if wanted != spec.name and _safe(names[0]) == spec.name:
            renames.append((path, wanted))
    layer.Traverse(Sdf.Path.absoluteRootPath, visit)
    done = 0
    for path, wanted in sorted(renames, key=lambda r: -r[0].pathElementCount):   # children first
        parent = layer.GetPrimAtPath(path.GetParentPath())
        if wanted in parent.nameChildren:
            spare.append(f"{path.name} (a sibling is {wanted})")
            continue
        edit = Sdf.BatchNamespaceEdit()
        edit.Add(Sdf.NamespaceEdit.Rename(path, wanted))
        if layer.Apply(edit):
            done += 1
    notes = [f"removed Blender's duplicate-name suffix from {done} prim name(s)"] if done else []
    if spare:
        notes.append(f"kept the suffix on {', '.join(spare)}")
    return notes


def prim_names(path):
    """Every prim name in the file below /Root, the generated ones left out."""
    layer = Sdf.Layer.FindOrOpen(path)
    names = []

    def visit(p):
        if p.IsPrimPath() and p.pathElementCount > 2:
            names.append(p.name)
    layer.Traverse(Sdf.Path.absoluteRootPath, visit)
    return names
