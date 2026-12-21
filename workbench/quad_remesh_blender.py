"""Runs inside Blender, started by proxy_mesh.quad_remesh:

    blender --background --factory-startup --python quad_remesh_blender.py -- <folder>

The folder holds job.json ({"faces": [target quads per mesh], "sharp", "borders"}) and one <i>.npz per mesh
(p points, c face counts, i face corners). Each is remeshed with QuadriFlow into <i>.out.npz, held the same way. A mesh QuadriFlow refuses gets no file; Blender prints why.
"""
import json
import os
import sys

import bpy
import numpy as np

DENSITY = 4                      # QuadriFlow gets this many times the triangles it's to end up with


def load(path):
    with np.load(path) as z:
        points, counts, corners = z["p"], z["c"].tolist(), z["i"].tolist()
    faces, at = [], 0
    for n in counts:
        faces.append(corners[at:at + n])
        at += n
    me = bpy.data.meshes.new("mesh")
    me.from_pydata(points.tolist(), [], faces)
    me.validate()
    ob = bpy.data.objects.new("mesh", me)
    bpy.context.collection.objects.link(ob)
    bpy.ops.object.select_all(action="DESELECT")
    bpy.context.view_layer.objects.active = ob
    ob.select_set(True)
    return ob, sum(counts) - 2 * len(counts)


def remesh(path, faces, sharp, borders):
    for reduce in (True, False):
        ob, n = load(path)
        ratio = faces * 2 * DENSITY / max(n, 1)
        if reduce and ratio < 0.8:                   # a dense mesh takes minutes: Blender's own Decimate first,
            m = ob.modifiers.new("d", "DECIMATE")    # which keeps it manifold, as QuadriFlow needs
            m.ratio = ratio
            bpy.ops.object.modifier_apply(modifier=m.name)
        elif not reduce:
            print("QuadriFlow: trying the mesh undecimated")
        r = bpy.ops.object.quadriflow_remesh(mode="FACES", target_faces=faces, use_mesh_symmetry=False,
                                             use_preserve_sharp=sharp, use_preserve_boundary=borders, seed=0)
        me = ob.data
        if "FINISHED" in r and len(me.polygons):
            p = np.zeros(len(me.vertices) * 3, np.float32)
            me.vertices.foreach_get("co", p)
            c = np.zeros(len(me.polygons), np.int32)
            me.polygons.foreach_get("loop_total", c)
            i = np.zeros(len(me.loops), np.int32)
            me.loops.foreach_get("vertex_index", i)
            np.savez(path[:-4] + ".out.npz", p=p.reshape(-1, 3), c=c, i=i)
            return
        if not (reduce and ratio < 0.8):
            return                                   # it was refused whole already


folder = sys.argv[sys.argv.index("--") + 1]
with open(os.path.join(folder, "job.json"), encoding="utf-8") as f:
    job = json.load(f)
for k, faces in enumerate(job["faces"]):
    remesh(os.path.join(folder, f"{k}.npz"), faces, job["sharp"], job["borders"])
