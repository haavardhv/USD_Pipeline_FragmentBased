"""Rename a fragment, an entity, or prims inside one layer, and re-point everything that refers to them.

A fragment is its folder plus the files named after it, so renaming fragment <type>/<old> to <new>:
  - renames <fragments folder>/<type>/<old>/ to <fragments folder>/<type>/<new>/
  - renames every file in it (tex/ included) whose name starts with "<old>_" to start with "<new>_"
An entity is one file; renaming it also changes its assetInfo name.
Then every .usda/.usdc under the content root that points at a moved file (references, payloads,
sublayers, asset-valued attributes such as texture paths, inside variants too) is re-pointed,
relative paths kept relative. fragment_source metadata is history and is left as it was.

Nothing is deleted. Returns a list of lines saying what changed.
"""
import os
import re

from pxr import Sdf

LAYER_EXT = (".usda", ".usdc", ".usd")


def _layers(root):
    for d, _, files in os.walk(root):
        for f in files:
            if f.endswith(LAYER_EXT):
                yield os.path.join(d, f)


def _asset_paths(L):
    """[(spec, kind, value)] for every asset path a layer holds."""
    out = []
    def visit(path):
        spec = L.GetObjectAtPath(path)
        if isinstance(spec, Sdf.AttributeSpec) and spec.typeName in (Sdf.ValueTypeNames.Asset, Sdf.ValueTypeNames.AssetArray):
            if spec.default is not None:
                out.append((spec, "attr", spec.default))
    L.Traverse(Sdf.Path.absoluteRootPath, visit)
    return out


def _repoint(L, old_dir, new_dir, moved):
    """Re-point the asset paths of layer L, which lived in old_dir and will live in new_dir.
    moved maps old absolute file paths to new ones. Returns the number of paths changed."""
    def fix(p):
        if not p or os.path.isabs(p) or p.startswith(("$", "@")) or "://" in p or "<UDIM>" in p:
            return p
        old_abs = os.path.normpath(os.path.join(old_dir, p))
        new_abs = moved.get(old_abs, old_abs)
        if new_abs == old_abs and old_dir == new_dir:
            return p
        rel = os.path.relpath(new_abs, new_dir).replace(os.sep, "/")
        if p.startswith("./") and not rel.startswith("."):
            rel = "./" + rel
        return rel
    changed = 0
    for e in list(L.GetExternalReferences()):
        n = fix(e)
        if n != e:
            L.UpdateExternalReference(e, n)
            changed += 1
    for spec, _, value in _asset_paths(L):
        if isinstance(value, Sdf.AssetPath):
            n = fix(value.path)
            if n != value.path:
                spec.default = Sdf.AssetPath(n)
                changed += 1
        else:
            new = [Sdf.AssetPath(fix(v.path)) for v in value]
            if [v.path for v in new] != [v.path for v in value]:
                spec.default = Sdf.AssetPathArray(new)
                changed += 1
    return changed


def _apply(root, dir_moves, file_moves, edit=None):
    """dir_moves and file_moves are (old_abs, new_abs). Files inside a moved dir are given by
    their old paths. edit(layer, new_path) may change a moved layer before it is saved."""
    moved = {}
    for o, n in dir_moves:
        for d, _, files in os.walk(o):
            for f in files:
                p = os.path.join(d, f)
                moved[os.path.normpath(p)] = os.path.normpath(os.path.join(n, os.path.relpath(p, o)))
    for o, n in file_moves:
        o, n = os.path.normpath(o), os.path.normpath(n)
        inner = next(((do, dn) for do, dn in dir_moves if o.startswith(os.path.normpath(do) + os.sep)), None)
        moved[o] = os.path.normpath(os.path.join(inner[1], os.path.relpath(n, inner[0]))) if inner else n
    clash = [n for n in moved.values() if os.path.exists(n) and n not in moved]
    if clash:
        raise FileExistsError("would overwrite " + ", ".join(clash))
    report = []
    for path in _layers(root):
        path = os.path.normpath(path)
        L = Sdf.Layer.FindOrOpen(path)
        new = moved.get(path, path)
        n = _repoint(L, os.path.dirname(path), os.path.dirname(new), moved)
        if edit and path in moved:
            n += edit(L, new) or 0
        if n:
            if not L.Save():
                raise OSError(f"could not save {path}: is it open in another program?")
            report.append(f"re-pointed {n} path(s) in {os.path.relpath(new, root)}")
    for o, n in dir_moves:
        os.rename(o, n)
        report.append(f"moved {os.path.relpath(o, root)}/ -> {os.path.relpath(n, root)}/")
    for o, n in sorted(moved.items()):
        cur = o
        for do, dn in dir_moves:                      # where the file is now, after its folder moved
            if o.startswith(os.path.normpath(do) + os.sep):
                cur = os.path.join(dn, os.path.relpath(o, do))
        if os.path.normpath(cur) != n:
            os.makedirs(os.path.dirname(n), exist_ok=True)
            os.rename(cur, n)
            report.append(f"renamed {os.path.relpath(n, root)}")
    return report


def fragments_dir(root):
    """The fragments folder's name, from fragment_types.json above root."""
    import json
    d = os.path.abspath(root)
    while True:
        f = os.path.join(d, "fragment_types.json")
        if os.path.exists(f):
            with open(f, encoding="utf-8") as fh:
                return json.load(fh).get("fragments_folder", "fragments")
        if os.path.dirname(d) == d:
            return "fragments"
        d = os.path.dirname(d)


def rename_fragment(root, ftype, old, new):
    folder = os.path.join(root, fragments_dir(root), ftype, old)
    if not os.path.isdir(folder):
        raise FileNotFoundError(folder)
    target = os.path.join(root, fragments_dir(root), ftype, new)
    files = []
    for d, _, fs in os.walk(folder):
        for f in fs:
            if f.startswith(old + "_"):
                files.append((os.path.join(d, f), os.path.join(d, new + "_" + f[len(old) + 1:])))
    return _apply(root, [(folder, target)], files)


def rename_entity(root, rel, new):
    """rel: the entity file relative to root, like assets/dressing/env-stone.usda."""
    path = os.path.join(root, rel)
    old = os.path.splitext(os.path.basename(path))[0]
    target = os.path.join(os.path.dirname(path), new + os.path.splitext(path)[1])
    def edit(L, _):
        prim = L.GetPrimAtPath("/" + (L.defaultPrim or "Root"))
        info = dict(prim.assetInfo) if prim and prim.assetInfo else {}
        if info.get("name") == old:
            info["name"] = new
            prim.assetInfo = info
            return 1
    return _apply(root, [], [(path, target)], edit)


def move_folder(root, old_rel, new_rel):
    """Rename a folder under root (like the fragments folder itself) and re-point every path in the
    tree that goes into it."""
    return _apply(root, [(os.path.join(root, old_rel), os.path.join(root, new_rel))], [])


def rename_prims(root, rel, mapping):
    """Rename prims in one layer by name, everywhere in that layer, and update relationship targets
    and connections inside it. mapping: {old name: new name}. Other layers that mention an old
    name are listed, not changed: a prim path in another layer depends on where this one lands."""
    path = os.path.join(root, rel)
    L = Sdf.Layer.FindOrOpen(path)
    paths = []
    def collect(p):
        if p.IsPrimPath() and p.name in mapping:
            paths.append(p)
    L.Traverse(Sdf.Path.absoluteRootPath, collect)
    for p in sorted(paths, key=lambda p: -p.pathElementCount):
        edit = Sdf.BatchNamespaceEdit()
        edit.Add(Sdf.NamespaceEdit.Rename(p, mapping[p.name]))
        if not L.Apply(edit):
            raise RuntimeError(f"could not rename {p}")
    def fix(p):
        spec = L.GetObjectAtPath(p)
        lst = spec.targetPathList if isinstance(spec, Sdf.RelationshipSpec) else \
            spec.connectionPathList if isinstance(spec, Sdf.AttributeSpec) else None
        if lst is None:
            return
        for attr in ("explicitItems", "prependedItems", "appendedItems"):
            items = list(getattr(lst, attr))
            new = [Sdf.Path("/".join(mapping.get(e, e) for e in str(t).split("/"))) for t in items]
            if new != items:
                setattr(lst, attr, new)
    L.Traverse(Sdf.Path.absoluteRootPath, fix)
    if not L.Save():
        raise OSError(f"could not save {path}: is it open in another program?")
    report = [f"renamed {len(paths)} prim(s) in {rel}"]
    pat = re.compile("|".join(re.escape(k) for k in mapping).encode())
    for other in _layers(root):
        if os.path.normpath(other) != os.path.normpath(path):
            with open(other, "rb") as fh:
                if pat.search(fh.read()):
                    report.append(f"CHECK {os.path.relpath(other, root)} mentions an old prim name")
    return report
