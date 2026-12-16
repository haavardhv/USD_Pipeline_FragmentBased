"""The Blender side: which collections publish, what's checked before Blender writes anything, and the
publish itself. The file checks and the tags are fragment_publish's, the same code mz_fragment_rop runs,
so a geo file from Blender passes exactly the rules one from Houdini does."""
import os

import bpy

from . import convert, naming
from .shared import fragment_publish as fp

EXPORT = "Export"

# Blender's USD exporter, set the same way for every file. Materials are written only so their per-face
# subsets are; convert.py removes the materials and bindings afterwards.
EXPORT_SETTINGS = dict(
    export_meshes=True, export_lights=False, export_cameras=False, export_curves=False, export_points=False,
    export_volumes=False, export_hair=False, export_armatures=False, export_shapekeys=False,
    export_animation=False, use_instancing=False, export_custom_properties=True, author_blender_name=True,   # Blender names: see convert
    export_materials=True, generate_preview_surface=False, generate_materialx_network=False,
    export_textures_mode="KEEP", convert_world_material=False,
    export_uvmaps=True, rename_uvmaps=True, export_normals=True, export_mesh_colors=True,
    merge_parent_xform=True, triangulate_meshes=False, export_subdivision="BEST_MATCH",
    convert_orientation=True, export_global_up_selection="Y", export_global_forward_selection="NEGATIVE_Z",
    convert_scene_units="METERS", xform_op_mode="MAT", evaluation_mode="RENDER", selected_objects_only=False,
    relative_paths=True, allow_unicode=False,
)


def export_root():
    col = bpy.data.collections.get(EXPORT)
    if col is None or col.library is not None:
        return None
    return col


def export_collections():
    root = export_root()
    return list(root.children) if root else []


class Job:
    """One collection under Export, and the file it publishes."""

    def __init__(self, col, scene):
        s = scene.mz_fragment
        self.col, self.problems, self.req = col, [], None
        try:
            ident = naming.parse(col.name)
        except ValueError as e:
            self.ident, self.prim = None, ""
            self.problems.append(("error", str(e)))
            return
        self.ident = ident
        self.prim = col.mz_prim_name.strip() or naming.default_prim_name(ident["fragment"])
        vset = col.mz_variant_set.strip() or s.variant_set.strip()
        self.req = fp.Request(s.project_root, "geo", ident["fragment"], artist=s.artist, comment=s.comment,
                              status=s.status, hip_file=bpy.data.filepath, rop_path=f"{EXPORT}/{col.name}",
                              variant_set=vset if ident["variant"] else "", variant=ident["variant"],
                              purpose=ident["purpose"])

    @property
    def file_name(self):
        return self.req.output_names()[0] if self.req else "—"

    def check(self, scene):
        """[(level, message)] before Blender writes anything."""
        out = list(self.problems)
        if self.req is None:
            return out
        if self.ident["variant"] and not self.req.variant_set:
            out.append(("error", f"{self.col.name} has the variant {self.ident['variant']}, but no Variant Set: "
                                 "set it in the Mz Fragments panel, or on the collection."))
        out += self.req.check(fp.find_registry(self.req.project_root))
        if naming.bad_prim_names([self.prim]):
            out.append(("error", f"Prim Name '{self.prim}' must be PascalCase: letters and digits, starting "
                                 "with a capital."))
        out += blender_checks(self.col, scene)
        if not bpy.data.filepath:
            out.append(("warning", "The .blend isn't saved, so the file can't record where it came from."))
        return out


def _rendered(obj, scene):
    return not obj.hide_render and obj.name in scene.objects


def blender_checks(col, scene):
    out = []
    objs = [o for o in col.all_objects if _rendered(o, scene)]
    meshes = [o for o in objs if o.type == "MESH"]
    if not meshes:
        out.append(("error", f"{col.name} has no mesh that renders: a geo file needs geometry."))
    skipped = sorted({o.type.lower() for o in objs if o.type not in ("MESH", "EMPTY")})
    if skipped:
        out.append(("warning", f"{col.name} also holds {', '.join(skipped)} objects. Only meshes are written."))
    for o in meshes:
        used = sorted({p.material_index for p in o.data.polygons})
        if len(used) < 2:
            continue                                  # one slot: the binding goes on the mesh itself
        for i in used:
            mat = o.material_slots[i].material if i < len(o.material_slots) else None
            if mat is None:
                out.append(("error", f"{o.name}: faces use material slot {i + 1}, which is empty. Give it a "
                                     "material: only its name is written, as the name of that face set."))
    if abs(scene.unit_settings.scale_length - 1.0) > 1e-9:
        out.append(("warning", f"The scene's Unit Scale is {scene.unit_settings.scale_length}, not 1: the file "
                               "is written in metres, so check its size."))
    return out


def plan(scene):
    jobs = [Job(c, scene) for c in export_collections()]
    seen = {}
    for j in jobs:
        if j.req:
            seen.setdefault(j.file_name, []).append(j)
    for name, js in seen.items():
        if len(js) > 1:
            for j in js:
                j.problems.append(("error", f"{', '.join(x.col.name for x in js)} all write {name}."))
    return jobs


def publish(job, scene):
    """(ok, [(level, message)]) for one collection."""
    msgs = job.check(scene)
    if any(lvl == "error" for lvl, _ in msgs):
        return False, msgs
    req = job.req
    os.makedirs(req.folder(), exist_ok=True)
    temp = req.temp_output()
    result = bpy.ops.wm.usd_export(filepath=temp, collection=job.col.name, root_prim_path=f"/Root/{job.prim}",
                                   **EXPORT_SETTINGS)
    if "FINISHED" not in result or not os.path.exists(temp):
        return False, msgs + [("error", f"Blender's USD export didn't write {os.path.basename(temp)}.")]
    try:
        notes = convert.to_fragment_layout(temp, job.prim)
        bad = naming.bad_prim_names(convert.prim_names(temp))
        if bad:
            msgs.append(("warning", f"{len(bad)} prim name(s) aren't PascalCase, e.g. {bad[0]}. They come from "
                                    "object, mesh and material names: rename them in Blender."))
        path, more = fp.publish_file(req, temp)
    except Exception as e:                           # a refusal (ValueError) or a bug: nothing is published
        try:
            os.remove(temp)
        except OSError:
            pass
        lines = [line for line in str(e).splitlines() if line] or [repr(e)]
        if not isinstance(e, ValueError):
            lines[0] = f"The export failed: {lines[0]}"
        return False, msgs + [("error", line) for line in lines]
    msgs += [("info", n) for n in notes + more]
    msgs.append(("info", f"published {os.path.relpath(path, os.path.expandvars(req.project_root))}"))
    return True, msgs
