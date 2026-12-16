"""Move a work file from mz_usd_rop to mz_fragment_rop. Only ever run it on a copy.

  * From a terminal (opens the file, migrates, saves it in place, writes a report beside it):
        hython V:/Projects_Havard/2026/USD_RND/USD_Pipeline_FragmentBased/houdini/src/mz_fragment_rop/migrate_to_fragment_rop.py <work file> <fragments project tree> [--dry-run] [--rename old=new ...]
    e.g.
        hython V:/Projects_Havard/2026/USD_RND/USD_Pipeline_FragmentBased/houdini/src/mz_fragment_rop/migrate_to_fragment_rop.py ^
            V:/Projects_Havard/2026/Alhambra/WORK_TREE_FRAGMENTS/workfile_havard/workfile_havard_v003.hiplc ^
            V:/Projects_Havard/2026/Alhambra/PROJECT_TREE_FRAGMENTS --rename env-stone=env-pebbles
  * Inside Houdini, on the open scene (nothing is saved: look, then save yourself):
        PROJECT_TREE = r"V:/Projects_Havard/2026/Alhambra/PROJECT_TREE_FRAGMENTS"
        RENAMES = {"env-stone": "env-pebbles"}
        exec(open(r"V:/Projects_Havard/2026/USD_RND/USD_Pipeline_FragmentBased/houdini/src/mz_fragment_rop/migrate_to_fragment_rop.py").read())

What it does, and what it leaves to you:
  1. Sets $PROJECT to the fragments project tree.
  2. Each mz_usd_rop becomes what its fields say it published (plan_for below):
       block model -> geo, block lookdev -> binding (plus an mtl ROP beside it when the network
       defines materials itself, named mtl-<asset>: env-pebbles -> mtl-pebbles), set layout -> placement, set lighting -> lightrig,
       shot camera -> camera, shot prune -> prune, assembly of an mtl-/mtlf- asset -> mtl/nodegraph.
     A geo ROP becomes one ROP per variant and purpose in its input (one ROP, one file), in a row on
     the same input, named <old name>_<variant>_<purpose>.
     A fragment ROP's output is the file it published, so nodes downstream of a geo ROP are connected
     to its input instead, the whole asset, as they read before.
     Entity files (assemblies, shot layout) are not published from Houdini any more: those ROPs
     become a null with the same name and a comment, so the network still connects.
     Names that depend on the stage (the light rig, the camera, the prune's base) are read from
     the cooked input; when that fails, a placeholder is used and the report says so.
  4. Texture ROPs (mz_texture_rop 1.0) become 2.0, which writes into the material's mtl fragment;
     Name becomes the mtl fragment's name. Build 2.0 first (src/mz_texture_rop).
  3. File paths under $PROJECT/content/<project>/ in other nodes (loaders) are moved to where that
     data lives now, but only where there is exactly one place it went (remap_path). The rest are
     listed in the report and left as they were.
The new ROPs export what they are fed and refuse anything not shaped like their file type
(fragment_types.json, "file"). This script only swaps and names the ROPs: networks that author a whole
component or a lookdev with materials in it have to be re-authored before those ROPs will publish.
The work file is refused if it is not under a folder whose name ends in _FRAGMENTS.
"""
import os
import re
import sys

ASSET = "Havard::mz_fragment_rop::1.0"
TEX_OLD = "Havard::mz_texture_rop::1.0"
TEX_NEW = "Havard::mz_texture_rop::2.0"


def find_node_type(name):
    import hou
    for cat in hou.nodeTypeCategories().values():
        t = cat.nodeType(name)
        if t is not None and t.definition() is not None:
            return t
    return None
OLD = "Havard::mz_usd_rop::1.0"
HDA_FILE = "V:/Projects_Havard/2026/USD_RND/USD_Pipeline_FragmentBased/houdini/lop_Havard--mz_fragment_rop-1.0.hdalc"


# ------------------------------------------------------------------------------------ pure rules
def plan_for(tier, category, name, block):
    """What one mz_usd_rop becomes: (kind, fragment type or None, fragment name or None).
    kind is 'fragment', 'entity' (null) or 'unknown' (left alone)."""
    if category == "assembly":
        if tier == "asset" and name.startswith("mtlf-"):
            return "fragment", "nodegraph", name
        if tier == "asset" and name.startswith("mtl-"):
            return "fragment", "mtl", name
        return "entity", None, None
    table = {("asset", "model"): "geo", ("asset", "lookdev"): "binding", ("set", "layout"): "placement",
             ("set", "lighting"): "lightrig", ("shot", "camera"): "camera", ("shot", "prune"): "prune"}
    if (tier, block) == ("shot", "layout"):
        return "entity", None, None
    t = table.get((tier, block))
    return ("fragment", t, name) if t else ("unknown", None, None)


def _fragments_dir(content_root):
    """The fragments folder's name, from fragment_types.json at or above the content root."""
    import json
    d = os.path.abspath(content_root)
    while True:
        f = os.path.join(d, "fragment_types.json")
        if os.path.exists(f):
            with open(f, encoding="utf-8") as fh:
                return json.load(fh).get("fragments_folder", "fragments")
        if os.path.dirname(d) == d:
            return "fragments"
        d = os.path.dirname(d)


def renamed(text, renames):
    """Apply {old name: new name} to whole name tokens in a name or path (env-stone_geo.usda too)."""
    for old, new in (renames or {}).items():
        text = re.sub(r"(?<![a-z0-9-])%s(?![a-z0-9-])" % re.escape(old), new, text)
    return text


def remap_path(rel, new_content, renames=None):
    """A path relative to the old content root -> the one place that data is in the fragments tree,
    or None. new_content is the fragments tree's content root, used to check the target exists.
    renames: names changed in the fragments tree since, {old: new}."""
    rel = rel.replace("\\", "/").lstrip("/")
    fdir = _fragments_dir(new_content)
    rules = [
        (r"^assets/_global/(mtlf-[\w-]+)/\1\.usda$", r"%FRAG%/nodegraph/\1/\1_nodegraph.usda"),
        (r"^assets/_global/(mtl-[\w-]+)/\1\.usda$", r"%FRAG%/mtl/\1/\1_mtl.usda"),
        (r"^assets/(\w+)/([\w-]+)/\2\.usda$", r"assets/\1/\2.usda"),
        (r"^assets/\w+/([\w-]+)/\1_model\.usdc?$", r"%FRAG%/geo/\1/\1_geo.usda"),
        (r"^assets/\w+/([\w-]+)/\1_lookdev\.usda$", r"%FRAG%/binding/\1/\1_binding.usda"),
        (r"^sets/([\w-]+)/\1\.usda$", r"sets/\1.usda"),
        (r"^shots/(\w+)/(\w+)/\1-\2\.usda$", r"shots/\1/\1-\2.usda"),
    ]
    for pat, rep in rules:
        if re.match(pat, rel):
            new = renamed(re.sub(pat, rep.replace("%FRAG%", fdir), rel), renames)
            return new if os.path.exists(os.path.join(new_content, new)) else None
    m = re.match(r"^assets/_global/([\w-]+)/tex/(.+)$", rel)            # a shared material's textures
    if m:
        t = "nodegraph" if m[1].startswith("mtlf-") else "mtl"
        new = f"{fdir}/{t}/{m[1]}/tex/{m[2]}"
        return new if os.path.exists(os.path.join(new_content, new)) else None
    m = re.match(r"^assets/\w+/([\w-]+)/tex/\1_(.+)$", rel)               # an asset's own material's textures
    if m:
        own = own_material_name(renamed(m[1], renames))
        new = f"{fdir}/mtl/{own}/tex/{own}_{m[2]}"
        return new if os.path.exists(os.path.join(new_content, new)) else None
    m = re.match(r"^shots/(\w+)/(\w+)/\1-\2_camera\.usdc?$", rel)
    if m:
        root = os.path.join(new_content, fdir, "camera")
        hits = [d for d in (os.listdir(root) if os.path.isdir(root) else []) if d.startswith(f"{m[1]}-{m[2]}-")]
        if len(hits) == 1:
            return f"{fdir}/camera/{hits[0]}/{hits[0]}_camera.usdc"
    return None


# ------------------------------------------------------------------------------------ Houdini part
def _old_fields(node):
    def s(n):
        p = node.parm(n)
        return p.evalAsString().strip().strip("/") if p is not None else ""
    return {k: s(k) for k in ("tier", "layer_category", "name", "block", "artist", "comment", "status", "trange")} | \
        {"project_root": node.parm("project_root").unexpandedString() if node.parm("project_root") else "$PROJECT"}


def _stage(node):
    """(the input's composed stage, None) or (None, why it could not be had)."""
    inp = node.inputs()[0] if node.inputs() else None
    if inp is None:
        return None, "no input"
    try:
        st = inp.stage()
    except Exception as e:
        return None, f"{type(e).__name__}: {e}"[:200]
    if st is None:
        errs = list(inp.errors()) or [e for a in inp.inputAncestors() for e in a.errors()][:1]
        return None, ("; ".join(errs) or "the input gave no stage")[:200]
    return st, None


def _upstream(node, type_base):
    """Nodes of a type (base name, like camera or materiallibrary) feeding node, nearest first."""
    inp = node.inputs()[0] if node.inputs() else None
    if inp is None:
        return []
    chain = [inp] + list(inp.inputAncestors())
    return [n for n in chain if n.type().nameComponents()[2] == type_base]


def _authored_materials(stage):
    """Materials this network defines itself: typed Material in one of Houdini's in-memory layers,
    not brought in by a reference or payload."""
    from pxr import Sdf
    out = []
    if stage is None:
        return out
    for p in stage.Traverse():
        if p.GetTypeName() == "Material" and not (p.HasAuthoredReferences() or p.HasAuthoredPayloads()) and any(
                s.layer.anonymous and s.typeName == "Material" for s in p.GetPrimStack()):
            out.append(str(p.GetPath()))
    return out


def kebab(prim_name):
    """Prim name -> fragment name word(s): a new word at each capital, so CamA -> cam-a and
    Natural -> natural. The composer's pascal() turns it back into the prim name."""
    return re.sub(r"(?<=[a-z0-9])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])", "-", prim_name).replace("_", "-").lower()


def own_material_name(asset):
    """An asset's own material: mtl- plus the asset name without its category prefix.
    env-pebbles -> mtl-pebbles. Shared materials keep the name they were made with."""
    return "mtl-" + (asset.split("-", 1)[1] if "-" in asset else asset)


def _derived_name(ftype, name, stage, content_root, why="", node=None):
    """Fragment names that the old ROP did not have: light rig and camera take the prim's name,
    the prune's base is the set the shot sublayers. Returns (name, base, problem or None).
    Without a stage, a camera is named from the camera node that makes it."""
    if ftype not in ("lightrig", "camera", "prune"):
        return name, "", None
    if stage is None:
        if ftype == "camera" and node is not None:
            cams = _upstream(node, "camera")
            prim = cams[0].evalParm("primpath").rstrip("/").rsplit("/", 1)[-1] if cams and cams[0].parm("primpath") else ""
            if prim:
                return f"{name}-{kebab(prim)}", "", f"named from {cams[0].path()} (input did not cook: {why})"
        return name, "", f"input did not cook: {why}"
    if ftype == "lightrig":
        rigs = [p.GetName() for p in stage.GetPrimAtPath("/World/Lighting").GetChildren()] \
            if stage.GetPrimAtPath("/World/Lighting") else []
        return (f"{name}-{kebab(rigs[0])}", "", None) if len(rigs) == 1 else \
            (name, "", f"expected one rig under /World/Lighting, found {rigs}")
    if ftype == "camera":
        cams = [p.GetName() for p in stage.TraverseAll() if p.GetTypeName() == "Camera"]
        return (f"{name}-{kebab(cams[0])}", "", None) if len(cams) == 1 else \
            (name, "", f"expected one camera, found {cams}")
    if ftype == "prune":
        sets_dir = os.path.normcase(os.path.join(content_root, "sets"))
        hits = [os.path.relpath(L.realPath, content_root).replace(os.sep, "/") for L in stage.GetLayerStack()
                if L.realPath and os.path.normcase(L.realPath).startswith(sets_dir)]
        return (name, hits[0], None) if hits else (name, "", "no set in the input's layer stack: set Base")
    return name, "", None


def _set_rop(n, f, ftype, fname, base, variant_set, variant, purpose):
    """Fill a new fragment ROP from the old ROP's fields."""
    for k, v in (("project_root", f["project_root"]), ("type", ftype), ("name", fname), ("base", base),
                 ("variant_set", variant_set), ("variant", variant)):
        n.parm(k).set(v)
    n.parm("purpose").set(purpose or "none")
    for k in ("artist", "comment"):
        if f[k]:
            n.parm(k).set(f[k])
    if f["status"] in ("placeholder", "production_ready", "locked"):
        n.parm("status").set(f["status"])
    if f["trange"] not in ("", "off", "0"):
        n.parm("trange").set("range")


def _geo_files(stage):
    """[(variant set, variant, purpose)] the input holds, one per file to write. Variants are read from
    the specs in the stage's layers, where Houdini keeps all of them; the composed stage shows only the
    selected one."""
    out = []
    for L in stage.GetLayerStack(includeSessionLayers=False):
        root = L.GetPrimAtPath("/Root")
        if not root or not root.variantSets:
            continue
        for vs, vs_spec in root.variantSets.items():
            for v, var in vs_spec.variants.items():
                kids = var.primSpec.nameChildren
                geo = kids.get("geo") or kids.get("Geo")
                ps = [c.name.lower() for c in geo.nameChildren if c.name.lower() in ("render", "proxy")] if geo else []
                out += [(vs, v, p) for p in ps or [""] if (vs, v, p) not in out]
    if out:
        return out
    geo = stage.GetPrimAtPath("/Root/geo") or stage.GetPrimAtPath("/Root/Geo")
    ps = [c.GetName().lower() for c in geo.GetChildren() if c.GetName().lower() in ("render", "proxy")] if geo else []
    return [("", "", p) for p in ps or [""]]


def _swap(old, new_type):
    """Put a new node where old is: same parent, position, name, inputs and outputs."""
    parent, pos, name = old.parent(), old.position(), old.name()
    inputs = list(old.inputs())
    outputs = [(c.outputNode(), c.inputIndex()) for c in old.outputConnections()]
    old.setName(name + "_migrating", unique_name=True)
    new = parent.createNode(new_type, name)
    new.setPosition(pos)
    for i, n in enumerate(inputs[:1]):
        if n is not None:
            new.setInput(i, n)
    for dst, idx in outputs:
        dst.setInput(idx, new)
    old.destroy()
    return new


def _remap_paths(project_tree, renames, dry_run, report):
    """Loader and other file paths under $PROJECT/content/<project>/ -> where that data is now."""
    import hou
    report.append("\nFile paths")
    prefix = re.compile(r"^\$PROJECT/content/(\w[\w-]*)/(.+)$")
    for n in hou.node("/").allSubChildren():
        if n.isInsideLockedHDA() or n.type().name() == ASSET:
            continue
        for p in n.parms():
            if p.parmTemplate().type() != hou.parmTemplateType.String or p.isLocked():
                continue
            try:
                raw = p.unexpandedString()
            except hou.OperationFailed:
                continue
            m = prefix.match(raw.replace("\\", "/"))
            if not m or p.name() == "project_root":
                continue
            new_content = os.path.join(project_tree, "content", m[1])
            if os.path.exists(os.path.join(new_content, m[2])):
                continue
            new = remap_path(m[2], new_content, renames)
            if new:
                report.append(f"  MOVED  {p.path()}: {m[2]} -> {new}")
                if not dry_run:
                    p.set(f"$PROJECT/content/{m[1]}/{new}")
            else:
                report.append(f"  CHECK  {p.path()}: {m[2]} has no single new home; left as it was")


def migrate(project_tree, dry_run=False, renames=None):
    import hou
    report = []
    content = None
    hou.hscript('set -g PROJECT = "%s"' % project_tree.replace("\\", "/"))
    report.append(f"$PROJECT = {project_tree}")
    if renames:
        report.append("renamed since: " + ", ".join(f"{o} -> {n}" for o, n in renames.items()))
    # Paths first: the ROPs below read names (light rig, camera, prune base) from the cooked stage.
    _remap_paths(project_tree, renames, dry_run, report)
    if dry_run:
        report.append("(dry run: loaders were not re-pointed, so names read from the stage may be placeholders)")
    if hou.nodeType(hou.lopNodeTypeCategory(), ASSET) is None:
        hou.hda.installFile(HDA_FILE)
    olds = [n for n in hou.node("/").allSubChildren() if n.type().name() == OLD]
    report.append(f"\n{len(olds)} mz_usd_rop nodes")
    # Upstream ROPs first. An old mz_usd_rop outputs a stage that reloads the file it wrote, which no
    # longer exists under the new $PROJECT, so anything fed through one cannot cook until it is replaced
    # by a fragment ROP, which passes its input through.
    old_paths = {n.path() for n in olds}
    def upstream_rops(n):
        return sum(1 for a in n.inputAncestors() if a.path() in old_paths)
    for old in sorted(olds, key=lambda n: (upstream_rops(n), n.path())):
        f = _old_fields(old)
        path = old.path()
        kind, ftype, fname = plan_for(f["tier"], f["layer_category"], f["name"], f["block"])
        content = hou.text.expandString(f["project_root"])
        stage, why = _stage(old) if kind == "fragment" else (None, "")
        if kind == "unknown":
            report.append(f"  LEFT   {path}: {f['tier']} {f['layer_category']} {f['block']} has no fragment type")
            continue
        if kind == "entity":
            report.append(f"  NULL   {path}: was the {f['tier']} file of {renamed(f['name'], renames)}; compose it with Compose entity")
            if not dry_run:
                n = _swap(old, "null")
                n.setComment(f"was mz_usd_rop ({f['tier']} {f['layer_category']} {f['name']}). "
                             "Entity files are composed with Compose entity, not published from here.")
                n.setGenericFlag(hou.nodeFlag.DisplayComment, True)
                n.setColor(hou.Color(0.5, 0.5, 0.5))
            continue
        fname, base, problem = _derived_name(ftype, renamed(fname, renames), stage, content, why, old)
        extra_mtl, extra_note = [], ""
        if ftype == "binding":
            if stage is not None:
                extra_mtl = _authored_materials(stage)
            else:                                    # no stage: a Material Library feeding it defines one
                libs = _upstream(old, "materiallibrary")
                if libs:
                    extra_mtl, extra_note = [""], f" (found {libs[0].path()}; input did not cook: {why})"
                else:
                    problem = f"could not check for materials defined here: input did not cook: {why}"
        # One ROP writes one file: a geo ROP becomes one ROP per variant and purpose the input holds.
        files = [("", "", "")]
        if ftype == "geo":
            files = _geo_files(stage) if stage is not None else []
            if not files:
                files = [("", "", "")]
                problem = f"could not read the variants and purposes: input did not cook: {why}. Set them on the ROP"
        if ftype == "geo" and len(files) > 1:
            problem = (problem + "; " if problem else "") + ("the input is the whole component: give each ROP only "
                       "its variant and purpose, as /Root (Scope) with the meshes below")
        report.append(f"  ROP    {path}: {ftype} {fname}" + (f" (base {base})" if base else "") +
                      (f", {len(files)} files" if len(files) > 1 else "") + (f"  CHECK: {problem}" if problem else ""))
        if dry_run:
            for vs, v, p in files if len(files) > 1 else []:
                report.append(f"           {fname}_geo_{(v or 'default').lower()}{'_' + p if p else ''}.usdc")
            if extra_mtl:
                report.append(f"  +ROP   {path}_MTL: mtl {own_material_name(fname)}. The network defines {extra_mtl[0] or 'a Material'}{extra_note}; feed this ROP that material alone, as /Root")
            continue
        parent, pos, base_name, inp = old.parent(), old.position(), old.name(), (old.inputs() or [None])[0]
        made = []
        for i, (vs, v, p) in enumerate(files):
            n = _swap(old, ASSET) if i == 0 else parent.createNode(ASSET, base_name)
            if len(files) > 1:
                n.setName("_".join(x for x in (base_name, v.lower(), p) if x), unique_name=True)
            if i:
                n.setPosition(pos + hou.Vector2(2.5 * i, 0))
                if inp is not None:
                    n.setInput(0, inp)
            _set_rop(n, f, ftype, fname, base, vs, v, p)
            made.append(n)
            if len(files) > 1:
                report.append(f"         {n.path()}: {n.hdaModule().request(n).output_names()[0]}")
        if ftype == "geo" and made and inp is not None:
            # A geo ROP's output is one file (one variant, one purpose), so nodes that read the whole
            # asset downstream of it are fed from its input instead: the same stage they read before.
            moved = []
            for c in list(made[0].outputConnections()):
                c.outputNode().setInput(c.inputIndex(), inp)
                moved.append(c.outputNode().path())
            if moved:
                report.append(f"         downstream {', '.join(moved)} now reads {inp.path()}, the geo ROPs' input")
        if extra_mtl:
            if len(extra_mtl) > 1:
                report.append(f"         {len(extra_mtl)} materials defined here; the mtl ROP takes {extra_mtl[0]}")
            m = parent.createNode(ASSET, base_name + "_MTL")
            m.setPosition(pos + hou.Vector2(2.5 * len(made), 0))
            if inp is not None:
                m.setInput(0, inp)
            mtl_name = own_material_name(fname)
            _set_rop(m, f, "mtl", mtl_name, "", "", "", "")
            made.append(m)
            report.append(f"  +ROP   {m.path()}: mtl {mtl_name}. The network defines {extra_mtl[0] or 'a Material'}{extra_note}; feed this ROP that material alone, as /Root")
        for n in made:                                 # message box and Publish state, once all exist
            try:
                n.hdaModule().refresh(n)
            except Exception:
                pass

    # Texture ROPs: 1.0 writes into the old tree, 2.0 into the material's fragment. The node keeps its
    # parameters; Name becomes the mtl fragment: mtl- names stay, an asset's own material becomes
    # mtl-<asset> (env-stone -> env-pebbles -> mtl-pebbles).
    tex_old = [n for n in hou.node("/").allSubChildren() if n.type().name() == TEX_OLD]
    if tex_old:
        report.append(f"\n{len(tex_old)} texture ROPs (mz_texture_rop 1.0 -> 2.0)")
        if find_node_type(TEX_NEW) is None:
            report.append(f"  LEFT   all: {TEX_NEW} is not installed. Build it first (build_mz_texture_rop.py).")
            tex_old = []
    for old in sorted(tex_old, key=lambda n: n.path()):
        name = old.parm("name").evalAsString()
        new_name = name if name.startswith("mtl-") else own_material_name(renamed(name, renames))
        report.append(f"  TEX    {old.path()}: {name} -> {new_name}")
        if dry_run:
            continue
        n = old.changeNodeType(TEX_NEW, keep_name=True, keep_parms=True, keep_network_contents=False)
        n.parm("name").set(new_name)
        try:
            n.hdaModule().refresh(n)
        except Exception:
            pass
    return report


def _main_hython(argv):
    import hou
    renames = dict(a.split("=", 1) for a in argv[argv.index("--rename") + 1:] if "=" in a and not a.startswith("--")) \
        if "--rename" in argv else {}
    args = [a for a in argv if not a.startswith("--") and "=" not in a]
    if len(args) != 2:
        print(__doc__)
        return 2
    hip, tree = args
    dry = "--dry-run" in argv
    if not any(part.endswith("_FRAGMENTS") for part in os.path.abspath(hip).replace("\\", "/").split("/")):
        print(f"Refusing: {hip} is not under a *_FRAGMENTS folder. Migrate a copy.")
        return 1
    hou.hipFile.load(hip, suppress_save_prompt=True, ignore_load_warnings=True)
    report = migrate(tree, dry_run=dry, renames=renames)
    if not dry:
        hou.hipFile.save()
    out = os.path.splitext(hip)[0] + ("_migration_plan.txt" if dry else "_migration.txt")
    with open(out, "w", encoding="utf-8") as fh:
        fh.write("\n".join(report) + "\n")
    print("\n".join(report))
    print(f"\nReport: {out}" + ("" if dry else f"\nSaved: {hip}"))
    return 0


if __name__ == "__main__" and len(sys.argv) > 2 and "PROJECT_TREE" not in globals():   # hython
    sys.exit(_main_hython(sys.argv[1:]))
if "PROJECT_TREE" in globals() and "hou" in sys.modules:   # exec() from the Python Shell
    import hou
    if not any(p.endswith("_FRAGMENTS") for p in hou.hipFile.path().split("/")):
        print("Refusing: the open scene is not under a *_FRAGMENTS folder. Open the copy first.")
    else:
        _report = migrate(PROJECT_TREE, renames=globals().get("RENAMES"))
        _out = os.path.splitext(hou.hipFile.path())[0] + "_migration.txt"
        with open(_out, "w", encoding="utf-8") as fh:
            fh.write("\n".join(_report) + "\n")
        print("\n".join(_report))
        print(f"\nReport: {_out}\nNothing saved. Look the network over, then save, or reopen the file to discard.")
