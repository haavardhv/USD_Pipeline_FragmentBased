"""Publish fragments: check what Houdini's USD ROP wrote and, if it fits, make it the fragment's file.

No Houdini in here, only pxr, so it can be tested outside Houdini. The HDA (build_mz_fragment_rop.py)
embeds this file in its Python module.

The ROP exports what it is fed. Nothing is cut, renamed, re-rooted or added to the data: artists author
the data the way the fragment type says, and the ROP checks it. One publish writes exactly one file:
  1. The USD ROP inside the asset writes the input to a temporary name in the fragment's own folder,
     so relative paths are already right for the final file.
  2. check_file() checks it against its type's rules in fragment_types.json ("file" per type).
  3. If it fits, the provenance tags are added to the layer metadata, the default prim is set when
     there is exactly one root prim, and it is written under its final name. If not, the temporary
     file is deleted and nothing is published.
For geo, Variant Set, Variant and Purpose say which file it is: they go in the file name and the
metadata, never in the prims. The data file is /Root, a Scope, with the meshes below; the front door
the fragment assembler writes puts each file where it lands. A scatter works like geo. A binding works the same way when it has
several looks: Variant Set lookVariant and Variant <look> write <name>_binding_<look>.usda, one complete
look per file, and the assembler's front door selects one. Which types can do this is 'variants' per
type in fragment_types.json.
"""
import fnmatch
import json
import os
import re
import time

from pxr import Sdf

TOKEN = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
METRICS = ["metersPerUnit", "upAxis", "timeCodesPerSecond", "framesPerSecond", "startTimeCode", "endTimeCode"]
STATUSES = ("placeholder", "production_ready", "locked")


# ------------------------------------------------------------------------------------ registry
def find_registry(project_root):
    d = os.path.abspath(os.path.expandvars(project_root))
    while True:
        f = os.path.join(d, "fragment_types.json")
        if os.path.exists(f):
            with open(f, encoding="utf-8") as fh:
                return json.load(fh)
        if os.path.dirname(d) == d:
            return None
        d = os.path.dirname(d)


GEO_VARIANTS = {"arc": "payload", "lands": "purpose", "purposes": True}


def variant_rule(registry, ftype):
    """The type's 'variants' block (one file per variant, and a front door), or None: always one file."""
    t = ((registry or {}).get("types") or {}).get(ftype) or {}
    if "variants" in t:
        return t["variants"]
    return GEO_VARIANTS if ftype == "geo" else None    # a registry from before 'variants'


def is_front_door(path, folder):
    """Whether the file at path composes files of its own folder: then the assembler wrote it."""
    try:
        L = Sdf.Layer.OpenAsAnonymous(path)
    except Exception:
        return False
    if L is None:
        return False
    folder = os.path.normcase(os.path.abspath(folder))
    for p in L.GetCompositionAssetDependencies():
        if p and not p.startswith("$"):
            full = os.path.normcase(os.path.abspath(os.path.join(folder, p)))
            if os.path.dirname(full) == folder:
                return True
    return False


# ------------------------------------------------------------------------------------ request
class Request:
    def __init__(self, project_root, ftype, name, base="", artist="", comment="", status="placeholder",
                 hip_file="", rop_path="", frame_range=None, variant_set="", variant="", purpose=""):
        self.project_root = os.path.expandvars(project_root or "")
        self.type, self.name = ftype, name
        self.variant_set, self.variant, self.purpose = variant_set, variant, purpose
        self.base = base
        self.artist, self.comment, self.status = artist, comment, status
        self.hip_file, self.rop_path = hip_file, rop_path
        self.frame_range = frame_range            # (start, end) or None
        self._registry = None

    def registry(self):
        if self._registry is None:
            self._registry = find_registry(self.project_root) or {}
        return self._registry

    def fragments_dir(self):
        """The fragments folder's name, from the registry (fragments_folder)."""
        return self.registry().get("fragments_folder", "fragments")

    def ext(self):
        return ".usdc" if self.type in ("geo", "scatter", "camera", "edit") else ".usda"

    def single_name(self):
        """<name>_<type>.<ext>: the one file of a one-file fragment, or the front door of one with variants."""
        rule = variant_rule(self.registry(), self.type)
        return f"{self.name}_{self.type}{'.usda' if rule and rule.get('purposes') else self.ext()}"

    def variant_files(self):
        """The variant files already in the folder, other than the one this publish writes."""
        prefix, mine = f"{self.name}_{self.type}_", self.output_names()[0]
        try:
            names = sorted(os.listdir(self.folder()))
        except OSError:
            return []
        return [n for n in names if n.startswith(prefix) and n != mine and ".publishing." not in n
                and n.lower().endswith((".usd", ".usda", ".usdc"))]

    def folder(self):
        return os.path.join(self.project_root, self.fragments_dir(), self.type, self.name)

    def output_names(self):
        """The one file this publish writes."""
        rule = variant_rule(self.registry(), self.type)
        if rule and rule.get("purposes"):            # geo, scatter: always a data file, default or a variant
            purpose = f"_{self.purpose}" if self.purpose else ""
            return [f"{self.name}_{self.type}_{(self.variant or 'default').lower()}{purpose}{self.ext()}"]
        if self.variant and rule:
            return [f"{self.name}_{self.type}_{self.variant.lower()}{self.ext()}"]
        return [f"{self.name}_{self.type}{self.ext()}"]

    def output(self):
        return os.path.join(self.folder(), self.output_names()[0])

    def temp_output(self):
        """Where the USD ROP writes first: the same folder, so relative paths are right, and the same
        extension, so the same format."""
        stem, ext = os.path.splitext(self.output())
        return f"{stem}.publishing{ext}"

    def locked(self):
        p = self.output()
        if os.path.exists(p):
            L = Sdf.Layer.OpenAsAnonymous(p, metadataOnly=True)
            return bool(L and L.customLayerData.get("status") == "locked")
        return False

    def _front_door_clashes(self):
        """A type with variants is one file until its first variant: then <name>_<type>.usda becomes the
        front door. Say when a publish would mix the two."""
        out = []
        single = os.path.join(self.folder(), self.single_name())
        others = self.variant_files()
        if self.variant and os.path.exists(single) and not is_front_door(single, self.folder()):
            out.append(("warning", f"{self.single_name()} holds a {self.type} published without a variant. Once "
                                   f"Assemble fragment writes the front door, {self.single_name()} becomes that front "
                                   "door and what is in it now is gone. To keep it, publish it as a variant too."))
        if not self.variant and others:
            out.append(("error", f"This {self.type} already has variants ({', '.join(others)}), and "
                                 f"{self.single_name()} is their front door, written by Assemble fragment. Set Variant "
                                 "Set and Variant to publish one more."))
        return out

    def check(self, registry):
        """[(level, message)] about the fields, before anything is written."""
        out = []
        if not self.project_root or not os.path.isdir(self.project_root):
            out.append(("error", f"Project root {self.project_root or '(empty)'} does not exist."))
        if registry is None:
            out.append(("error", f"No fragment_types.json in {os.path.abspath(self.project_root)} or any folder "
                                  "above it. Is Project Root (or $PROJECT) pointing at the right project tree?"))
            return out
        t = registry["types"].get(self.type)
        if not t:
            out.append(("error", f"'{self.type}' is not a type in fragment_types.json."))
            return out
        if not TOKEN.match(self.name or ""):
            out.append(("error", f"Fragment name '{self.name}' breaks the filename grammar: lowercase words joined by hyphens."))
        rule = variant_rule(registry, self.type)
        if rule:
            if rule.get("purposes") and self.purpose not in ("", "render", "proxy"):
                out.append(("error", "Purpose is render, proxy or none."))
            if self.variant and not re.match(r"^[A-Za-z0-9]+$", self.variant):
                out.append(("error", f"Variant '{self.variant}' must be letters and digits only: it becomes one filename token."))
            elif self.variant.lower() in ("default", "render", "proxy"):
                out.append(("error", f"'{self.variant}' is reserved in filenames and cannot be a variant name."))
            if bool(self.variant_set) != bool(self.variant):
                out.append(("error", "Give both Variant Set and Variant, or neither."))
            elif self.variant_set and not re.match(r"^[A-Za-z][A-Za-z0-9]*$", self.variant_set):
                out.append(("error", f"Variant Set '{self.variant_set}' must start with a letter, then letters and digits."))
            elif self.variant_set and rule.get("set") and self.variant_set != rule["set"]:
                out.append(("error", f"A {self.type}'s variant set is {rule['set']} (fragment_types.json), so every "
                                     f"asset's {self.type} switches the same way. Set Variant Set to {rule['set']}."))
            if not rule.get("purposes") and self.name and TOKEN.match(self.name):
                out += self._front_door_clashes()
        if t.get("needs_base"):
            if not self.base:
                out.append(("error", f"An {self.type} is written against a base: give the entity it edits, like shots/test/test-0010.usda."))
            elif not os.path.exists(os.path.join(self.project_root, self.base)):
                out.append(("error", f"Base {self.base} does not exist in the project."))
        if self.status not in STATUSES:
            out.append(("error", f"Status is one of {', '.join(STATUSES)}."))
        if self.locked():
            out.append(("error", f"{self.output_names()[0]} is locked: unlock it (status in its layer metadata) before publishing over it."))
        if not t.get("lands") and self.type not in ("mtl", "nodegraph"):
            out.append(("warning", f"{self.type} is not used by any entity yet (fragment_types.json)."))
        return out


# ------------------------------------------------------------------------------------ file rules
def check_file(L, ftype, registry):
    """[problem] for a written layer against its type's rules (registry types.<type>.file). Each
    problem says what to change in the network that authored it."""
    t = registry["types"][ftype]
    rule = t.get("file", {})
    out = []
    roots = list(L.rootPrims)
    if L.subLayerPaths:
        out.append(f"It sublayers {len(L.subLayerPaths)} file(s). A fragment composes nothing below it: "
                   "put a Layer Break before the part you author, so only that is written.")
    want = rule.get("root", "Root")
    if want is not None:
        names = [p.name for p in roots]
        if len(roots) != 1 or (want != "*" and names[0] != want):
            out.append(f"The file must hold one root prim{'' if want == '*' else ' named ' + want}; it holds "
                       f"{', '.join('/' + n for n in names) or 'none'}.")
        root = roots[0] if len(roots) == 1 else None
        if root is not None:
            if rule.get("root_typeless") and root.typeName:
                hint = (" From SOPs, for example: a packed primitive with the string attribute usdprimtype = "
                        "\"None\" in SOP Import." if ftype in ("geo", "scatter") else "")
                out.append(f"/{root.name} must have no type; it is a {root.typeName}. It is only a container: the "
                           "prim it lands on is typed by the front door or the entity. Author it without a type from "
                           f"the start, since a later node can't take a type away.{hint}")
            if rule.get("root_types") and root.typeName not in rule["root_types"]:
                out.append(f"/{root.name} must be a {' or '.join(rule['root_types'])}; it is "
                           f"{root.typeName or 'untyped'}.")
            if root.variantSets:
                out.append(f"/{root.name} has variant sets ({', '.join(root.variantSets.keys())}). One file holds "
                           "one variant: feed this ROP that variant only, and set Variant.")
            if root.HasInfo("kind"):
                out.append(f"/{root.name} has kind '{root.kind}'. Identity belongs to the entity: remove it.")
            if rule.get("root_empty"):
                extra = [p.name for p in root.properties] + \
                        [k for k in root.ListInfoKeys() if k not in ("specifier", "typeName", "kind")]
                if extra:
                    out.append(f"/{root.name} must carry nothing; it has {', '.join(extra)}. Purpose, bounds and "
                               "transforms belong to the front door.")
            allowed_spec = rule.get("root_specifiers", ["def"])
            spec_name = {Sdf.SpecifierDef: "def", Sdf.SpecifierOver: "over", Sdf.SpecifierClass: "class"}[root.specifier]
            if spec_name not in allowed_spec:
                out.append(f"/{root.name} must be a {' or '.join(allowed_spec)}; it is a {spec_name}.")
    else:
        schema = t.get("schema") if isinstance(t.get("schema"), dict) else {}
        out += _check_absolute(L, schema)
        out += _check_areas(L, rule.get("areas"))
    if rule.get("needs_types"):
        found = []
        L.Traverse(Sdf.Path.absoluteRootPath, lambda p: found.append(L.GetObjectAtPath(p).typeName)
                   if isinstance(L.GetObjectAtPath(p), Sdf.PrimSpec) else None)
        if not set(found) & set(rule["needs_types"]):
            out.append(f"A {ftype} file must contain a {' or '.join(rule['needs_types'])}; this one has none.")

    allowed = rule.get("below_only_properties")
    banned = set(rule.get("no_types", []))
    full_xf = rule.get("full_transforms")
    no_arcs = rule.get("no_arcs")
    slot_rule = rule.get("slot_arcs")             # binding: references to mtl fragments on the slots only
    slots_filled, bound_slots = set(), set()
    bad_props, bad_types, no_order, arcs = [], [], [], []
    here = os.path.dirname(L.realPath or "")

    def visit(path):
        spec = L.GetObjectAtPath(path)
        if isinstance(spec, Sdf.PrimSpec) and path != Sdf.Path.absoluteRootPath:
            if spec.typeName in banned:
                bad_types.append(f"{path} ({spec.typeName})")
            refs = spec.referenceList.GetAddedOrExplicitItems()
            others = any(lst.GetAddedOrExplicitItems() for lst in (
                spec.payloadList, spec.inheritPathList, spec.specializesList))
            if (no_arcs or slot_rule) and (refs or others):
                ok = False
                if slot_rule and refs and not others and path.GetParentPath() == Sdf.Path(slot_rule["under"]):
                    kinds = [_fragment_type(os.path.join(here, r.assetPath)) if r.assetPath else None for r in refs]
                    ok = all(k in slot_rule["to_types"] for k in kinds)
                    if ok:
                        slots_filled.add(str(path))
                if not ok:
                    arcs.append(str(path))
            if full_xf and (spec.referenceList.GetAddedOrExplicitItems() or spec.payloadList.GetAddedOrExplicitItems()):
                ops = [n for n in spec.attributes.keys() if n.startswith("xformOp:")]
                if ops and "xformOpOrder" not in spec.attributes:
                    no_order.append(str(path))
        elif isinstance(spec, Sdf.PropertySpec) and allowed is not None and path.GetPrimPath().pathElementCount > 1:
            if not any(fnmatch.fnmatchcase(spec.name, a) for a in allowed):
                bad_props.append(str(path))
        if slot_rule and isinstance(spec, Sdf.RelationshipSpec) and spec.name.startswith("material:binding"):
            for t in spec.targetPathList.GetAddedOrExplicitItems():
                if str(t).startswith(slot_rule["under"] + "/"):
                    bound_slots.add(str(t))
    L.Traverse(Sdf.Path.absoluteRootPath, visit)
    if bad_props:
        out.append(f"Only {', '.join(allowed)} may be authored here; it also has {len(bad_props)} other "
                   f"propert{'y' if len(bad_props) == 1 else 'ies'}, e.g. {bad_props[0]}. Put a Layer Break "
                   "before the assignments, so the geometry they bind is not written.")
    if bad_types:
        out.append(f"{', '.join(sorted(banned))} don't belong in a {ftype} file; it has {bad_types[0]}"
                   + (f" and {len(bad_types) - 1} more" if len(bad_types) > 1 else "") + ".")
    if arcs:
        if slot_rule:
            out.append(f"A {ftype} file composes only its slots: references to {' or '.join(slot_rule['to_types'])} "
                       f"fragments on {slot_rule['under']}/<Slot>. {len(arcs)} prim(s) compose something else, e.g. "
                       f"{arcs[0]}. Put the geometry above the Layer Break.")
        else:
            out.append(f"A {ftype} file composes nothing; {len(arcs)} prim(s) reference or inherit something, e.g. "
                       f"{arcs[0]}. Put a Layer Break after loading them.")
    if slot_rule and rule.get("slots_filled"):
        for t in sorted(bound_slots - slots_filled):
            out.append(f"It binds {t}, but doesn't fill that slot: reference the mtl fragment at {t}, below the Layer Break.")
        for s_ in sorted(slots_filled - bound_slots):
            out.append(f"It fills {s_}, but nothing binds it.")
    if no_order:
        out.append(f"{len(no_order)} placed prim(s) set xformOp values without xformOpOrder, so they would not "
                   f"move, e.g. {no_order[0]}. A placement writes each prim's full transform.")
    return out


def _fragment_type(path):
    """fragment_type in a file's layer metadata, or None."""
    try:
        L = Sdf.Layer.OpenAsAnonymous(path, metadataOnly=True)
        return L.customLayerData.get("fragment_type") if L else None
    except Exception:
        return None


def _check_areas(L, areas):
    """An absolute file authors only inside its areas: every prim is in one of them or an ancestor of
    one, and ancestors carry no properties."""
    if not areas:
        return []
    areas = [Sdf.Path(a) for a in areas]
    outside, busy = [], []
    def visit(p):
        s = L.GetObjectAtPath(p)
        if not isinstance(s, Sdf.PrimSpec) or p == Sdf.Path.absoluteRootPath:
            return
        if any(p.HasPrefix(a) for a in areas):
            return
        if any(a.HasPrefix(p) for a in areas):
            if s.properties:
                busy.append(str(p))
            return
        outside.append(str(p))
    L.Traverse(Sdf.Path.absoluteRootPath, visit)
    out = []
    where = " or ".join(str(a) for a in areas)
    if outside:
        out.append(f"It authors outside {where}: {outside[0]}" + (f" and {len(outside) - 1} more" if len(outside) > 1 else "")
                   + ". This file lives under " + where + " only.")
    if busy:
        out.append(f"{busy[0]} sits above {where} and must carry no properties.")
    if not any(L.GetPrimAtPath(a) for a in areas):
        out.append(f"Nothing is authored under {where}.")
    return out


def _check_absolute(L, schema):
    """A sublayered fragment (absolute paths): only what its schema allows, for types that have one."""
    if not schema:
        return []
    out, bad = [], []
    specs, props, fields = schema.get("specifiers", []), schema.get("properties", []), schema.get("prim_fields", [])
    def visit(p):
        s = L.GetObjectAtPath(p)
        if isinstance(s, Sdf.PrimSpec) and p != Sdf.Path.absoluteRootPath:
            if specs and str(s.specifier).split("Specifier")[-1].lower() not in specs:
                bad.append(f"{p} is a {str(s.specifier).split('Specifier')[-1].lower()}")
            extra = set(s.ListInfoKeys()) - {"specifier"} - set(fields)
            if extra:
                bad.append(f"{p} sets {', '.join(sorted(extra))}")
        elif isinstance(s, Sdf.PropertySpec) and props and props != "*" and s.name not in props:
            bad.append(str(p))
    L.Traverse(Sdf.Path.absoluteRootPath, visit)
    if bad:
        out.append(f"{len(bad)} thing(s) outside what this type may author, e.g. {bad[0]}.")
    return out


# ------------------------------------------------------------------------------------ publish
def _tag(L, req, t):
    data = dict(L.customLayerData)                  # whatever Houdini wrote stays,
    data.pop("fragment_assembled", None)            # except the assembler's tag, carried over from the input
    rule = t.get("variants") or (GEO_VARIANTS if req.type == "geo" else None)
    data.update({"fragment_type": req.type,
                 "fragment_arc": "payload" if rule and rule.get("arc") == "payload" and rule.get("purposes") else
                                 ("sublayer" if t["arcs"] == ["sublayer"] else "reference"),
                 "fragment_source": " ".join(x for x in (req.hip_file, req.rop_path) if x),
                 "artist": req.artist, "comment": req.comment, "status": req.status,
                 "export_datetime_unix": str(int(time.time()))})
    for k in ("variant_set", "variant", "purpose"):
        data.pop(k, None)                           # only this publish says which file it is
    if rule and (req.variant or rule.get("purposes")):
        data.update({"variant_set": req.variant_set, "variant": req.variant})
        if rule.get("purposes"):
            data["purpose"] = req.purpose
    if t.get("needs_base"):
        data["fragment_base"] = req.base
    L.customLayerData = data


def check_edit(L, base_path):
    """[problem] for an edit (overs written against a base) against the base it edits: every over must
    land on a prim the base defines, and not inside an instance, where USD ignores it."""
    from pxr import Usd
    try:
        stage = Usd.Stage.Open(base_path, Usd.Stage.LoadNone)
    except Exception as e:
        return [f"The base {os.path.basename(base_path)} can't be opened: {e}"]
    deinstanced = set()

    def visit(p):
        s = L.GetObjectAtPath(p)
        if isinstance(s, Sdf.PrimSpec) and s.HasInfo("instanceable") and not s.instanceable:
            deinstanced.add(p)
    L.Traverse(Sdf.Path.absoluteRootPath, visit)

    def prim(path):
        p = stage.GetPrimAtPath(path)
        if p and p.IsDefined():
            return p
        for anc in path.GetAncestorsRange():          # inside a payload not loaded yet: load just that
            a = stage.GetPrimAtPath(anc)
            if a and a.HasAuthoredPayloads() and not a.IsLoaded():
                stage.Load(anc)
                p = stage.GetPrimAtPath(path)
                return p if p and p.IsDefined() else None
        return None
    missing, inside = [], []

    def check(p):
        s = L.GetObjectAtPath(p)
        if not isinstance(s, Sdf.PrimSpec) or p == Sdf.Path.absoluteRootPath:
            return
        found = prim(p)
        if found is None:
            missing.append(str(p))
        elif found.IsInstanceProxy() and not any(p.HasPrefix(d) for d in deinstanced):
            inst = found
            while inst and not inst.IsInstance():
                inst = inst.GetParent()
            inside.append((str(p), str(inst.GetPath()) if inst else ""))
    L.Traverse(Sdf.Path.absoluteRootPath, check)
    out = []
    if missing:
        out.append(f"{len(missing)} over(s) change a prim {os.path.basename(base_path)} doesn't have, e.g. "
                   f"{missing[0]}. It was renamed or removed: edit what it is now, or leave it out.")
    if inside:
        out.append(f"{len(inside)} over(s) are inside an instance, where USD ignores them, e.g. {inside[0][0]}. "
                   f"Set instanceable to false on {inside[0][1]} in this edit, or change the instance as a whole.")
    return out


def publish_file(req, temp_path):
    """temp_path is what the USD ROP wrote (req.temp_output()). Returns (published path, notes).
    Raises ValueError with the reasons, and removes the temporary file, when it doesn't fit."""
    registry = find_registry(req.project_root)
    errors = [m for lvl, m in req.check(registry) if lvl == "error"]
    if not errors:
        L = Sdf.Layer.FindOrOpen(temp_path)
        if L is None:
            errors = [f"The USD ROP wrote nothing at {temp_path}."]
        else:
            errors = check_file(L, req.type, registry)
            if not errors and registry["types"][req.type].get("needs_base") and req.base:
                errors = check_edit(L, os.path.join(req.project_root, req.base))
    if errors:
        L = None                                     # release the layer before deleting its file
        try:
            os.remove(temp_path)
        except OSError:
            pass
        raise ValueError("\n".join(errors))
    notes = []
    roots = list(L.rootPrims)
    t = registry["types"][req.type]
    if len(roots) == 1 and not L.defaultPrim and t.get("file", {}).get("root", "Root") is not None:
        L.defaultPrim = roots[0].name
        notes.append(f"default prim set to {roots[0].name}")
    _tag(L, req, t)
    final = req.output()
    outside = [f for f in _files_read(L, os.path.dirname(final)) if not _inside(f, req.project_root)]
    if outside:
        notes.append(f"reads {len(outside)} file(s) outside the project, e.g. {outside[0]}: a render reads "
                     "only what is in the snapshot")
    # Write the checked layer to its final name, then drop the temporary file. (Renaming instead can
    # fail on Windows while a .usdc is still memory-mapped.) Same folder, so relative paths hold.
    if not L.Export(final):
        raise ValueError(f"Could not write {final}: is it open in another program?")
    del L, roots
    try:
        os.remove(temp_path)
    except OSError:
        notes.append(f"could not remove {os.path.basename(temp_path)}; delete it by hand")
    return final, notes


def _files_read(L, folder):
    """Absolute paths of every file a layer points at: composition arcs and asset-valued attributes."""
    paths = set(e for e in L.GetExternalReferences() if e)
    def visit(path):
        spec = L.GetObjectAtPath(path)
        if isinstance(spec, Sdf.AttributeSpec) and spec.typeName == Sdf.ValueTypeNames.Asset and spec.default:
            paths.add(spec.default.path)
    L.Traverse(Sdf.Path.absoluteRootPath, visit)
    return sorted(os.path.normpath(p if os.path.isabs(p) else os.path.join(folder, p))
                  for p in paths if p and not p.startswith(("$", "@")) and "://" not in p)


def _inside(path, folder):
    return os.path.normcase(os.path.abspath(path)).startswith(os.path.normcase(os.path.abspath(folder)) + os.sep)
