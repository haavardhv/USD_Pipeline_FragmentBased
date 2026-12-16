"""Clear the type on /Root of every geo and scatter data file under a content root.

Geo and scatter data files have an untyped /Root (fragment_types.json: root_typeless). Files published
before that rule have a Scope there. A payload maps the file's /Root onto the prim that holds the arc, and
the front door types that prim, so the type in the data file changes nothing composed. This script removes
it, and nothing else, then checks that every entity under the content root composes the same as before.

    python untype_roots.py <content root> [--dry-run]

Run it with the workbench's Python (it needs usd-core). Close Houdini, usdview and the workbench first, so
no file is held open. Front doors are not touched; assemble a fragment again only if you want new bounds.
"""
import glob
import hashlib
import json
import os
import sys

from pxr import Sdf, Usd

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from entity_model import Project  # noqa: E402


def data_files(project):
    out = []
    base = os.path.join(project.root, project.fragments_dir)
    for ftype, t in project.types.items():
        if not t.get("file", {}).get("root_typeless"):
            continue
        for path in sorted(glob.glob(os.path.join(base, ftype, "*", f"*_{ftype}_*.usd*"))):
            out.append((ftype, path))
    return out


def snapshot(project):
    """{entity: {prim path: (type, a hash of its authored values)}} for every entity, everything loaded."""
    out = {}
    entities = [p for d in ("assets", "sets", "shots")
                for p in glob.glob(os.path.join(project.root, d, "**", "*.usda"), recursive=True)]
    for e in sorted(entities):
        stage = Usd.Stage.Open(e, Usd.Stage.LoadAll)
        prims = {}
        for p in stage.Traverse(Usd.TraverseInstanceProxies(Usd.PrimAllPrimsPredicate)):
            vals = sorted((a.GetName(), repr(a.Get(Usd.TimeCode.EarliestTime()))) for a in p.GetAuthoredAttributes())
            prims[str(p.GetPath())] = (str(p.GetTypeName()), hashlib.md5(repr(vals).encode()).hexdigest())
        out[project.rel(e)] = prims
    return out


def main(argv):
    if not argv or argv[0] in ("-h", "--help"):
        print(__doc__)
        return 2
    project = Project(os.path.abspath(argv[0]))
    dry = "--dry-run" in argv
    todo = []
    for ftype, path in data_files(project):
        L = Sdf.Layer.FindOrOpen(path)
        root = L.GetPrimAtPath("/Root")
        if root is not None and root.typeName:
            todo.append((ftype, path, root.typeName))
    if not todo:
        print("Every geo and scatter data file already has an untyped /Root.")
        return 0
    for ftype, path, t in todo:
        print(f"  {project.rel(path)}: /Root is a {t}")
    if dry:
        print(f"{len(todo)} file(s) would change (dry run: nothing written).")
        return 0
    before = snapshot(project)
    for ftype, path, t in todo:
        L = Sdf.Layer.FindOrOpen(path)
        L.GetPrimAtPath("/Root").ClearInfo("typeName")
        L.Save()
    for path in [p for _, p, _ in todo]:
        Sdf.Layer.FindOrOpen(path).Reload()
    after = snapshot(project)
    changed = {e: [p for p in set(before[e]) | set(after.get(e, {})) if before[e].get(p) != after.get(e, {}).get(p)]
               for e in before}
    changed = {e: ps for e, ps in changed.items() if ps}
    print(f"Cleared the type on {len(todo)} file(s).")
    if changed:
        print("These entities compose differently now, which shouldn't happen. Check them:")
        print(json.dumps({e: sorted(ps)[:10] for e, ps in changed.items()}, indent=2))
        return 1
    print(f"All {len(before)} entities compose the same as before.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
