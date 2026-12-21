"""Read, check and write entity files. No GUI: entity_composer.py is the window on top of this.

An entity file holds composition only:
  asset  /Root with kind, assetInfo name and an ordered list of referenced fragments
  set    referenced fragments on landing prims under /World, sublayered fragments, variant selections
  shot   the same, plus the set (always the weakest sublayer) and the frame range

Anything else in an entity file is reported as unmanaged, and saving is refused so it is never
dropped silently. What each fragment type is, how it enters a stage and where it lands comes from
fragment_types.json, found by walking up from the project.
"""
import json
import os
import re
from dataclasses import dataclass, field

from pxr import Sdf, Usd, UsdShade

TOKEN = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
TIER_FOLDERS = {"assets": "asset", "sets": "set", "shots": "shot"}
MANAGED_PRIM_FIELDS = {"specifier", "typeName", "kind", "assetInfo", "references", "variantSelection", "instanceable"}
MANAGED_LAYER_FIELDS = {"customLayerData", "defaultPrim", "metersPerUnit", "upAxis", "framesPerSecond",
                        "timeCodesPerSecond", "startTimeCode", "endTimeCode", "subLayers", "subLayerOffsets",
                        "documentation", "primChildren"}


def pascal(s):
    return "".join(w[:1].upper() + w[1:] for w in re.split(r"[-_]", s) if w)


def rel_path(target, from_file):
    r = os.path.relpath(target, os.path.dirname(from_file)).replace(os.sep, "/")
    return r if r.startswith(".") else "./" + r


# ---------------------------------------------------------------------------------------- project
PROJECT_EXT = ".mzproject"      # <name>.mzproject at $PROJECT: the project's own file, opened like Unreal's .uproject


@dataclass
class Fragment:
    type: str
    name: str
    path: str                 # front door, absolute
    arc: str                  # reference | sublayer
    base: str = ""            # content-relative, for sublayered fragments
    source: str = ""
    status: str = ""
    variants: dict = field(default_factory=dict)   # variant set -> [variants], on the default prim

    @property
    def key(self):
        return f"{self.type}/{self.name}"


class Project:
    """The content folder (it holds the fragments folder, assets/, sets/, shots/) and the type registry.
    The fragments folder's name comes from the registry (fragments_folder)."""

    def __init__(self, content_root):
        self.root = os.path.abspath(content_root)
        self.registry_path = self._find_registry()
        with open(self.registry_path, encoding="utf-8") as f:
            self.registry = json.load(f)
        self.types = self.registry["types"]
        self.fragments_dir = self.registry.get("fragments_folder", "fragments")
        self._fragments = None

    @classmethod
    def from_project_file(cls, path):
        """The content folder a project file stands for: content/<name>, by its own name (alhambra.mzproject ->
        content/alhambra). The file holds nothing the tree already says, so it starts as {}."""
        name = os.path.splitext(os.path.basename(path))[0]
        root = os.path.join(os.path.dirname(os.path.abspath(path)), "content", name)
        if not os.path.isdir(root):
            raise ValueError(f"{os.path.basename(path)} stands for content/{name}/, which isn't there")
        return cls(root)

    @property
    def project_file(self):
        """$PROJECT/<name>.mzproject for this content folder, or None if the project has none (yet)."""
        name = os.path.basename(self.root)
        f = os.path.join(os.path.dirname(os.path.dirname(self.root)), name + PROJECT_EXT)
        return f if os.path.isfile(f) else None

    @property
    def name(self):
        return os.path.basename(self.root)

    @classmethod
    def containing(cls, path):
        d = os.path.abspath(path if os.path.isdir(path) else os.path.dirname(path))
        while True:
            if any(os.path.isdir(os.path.join(d, t)) for t in TIER_FOLDERS):
                try:
                    p = cls(d)
                except ValueError:
                    p = None                                  # no registry above: keep looking
                if p and os.path.isdir(os.path.join(d, p.fragments_dir)):
                    return p
            if os.path.dirname(d) == d:
                raise ValueError(f"{path} is not inside a project content folder (one with assets/, sets/ or shots/, "
                                 "a fragments folder, and fragment_types.json above it)")
            d = os.path.dirname(d)

    def _find_registry(self):
        d = self.root
        while True:
            f = os.path.join(d, "fragment_types.json")
            if os.path.exists(f):
                return f
            if os.path.dirname(d) == d:
                raise ValueError("fragment_types.json was not found above " + self.root)
            d = os.path.dirname(d)

    def rel(self, path):
        return os.path.relpath(path, self.root).replace(os.sep, "/")

    def tier_of(self, path):
        first = self.rel(path).split("/")[0]
        return TIER_FOLDERS.get(first)

    def types_for(self, tier):
        return [t for t, d in self.types.items() if tier in d.get("lands", {})]

    def slots(self, tier):
        """Fragment types a tier holds exactly one of, picked like a shot's set: a shot's camera."""
        return list(self.registry["tiers"].get(tier, {}).get("slots", []))

    def fragments(self, refresh=False):
        if self._fragments is not None and not refresh:
            return self._fragments
        out = []
        base = os.path.join(self.root, self.fragments_dir)
        for ftype in sorted(os.listdir(base)) if os.path.isdir(base) else []:
            for name in sorted(os.listdir(os.path.join(base, ftype))):
                folder = os.path.join(base, ftype, name)
                for ext in (".usda", ".usdc", ".usd"):
                    fd = os.path.join(folder, f"{name}_{ftype}{ext}")
                    if os.path.exists(fd):
                        out.append(self._describe(ftype, name, fd))
                        break
        self._fragments = out
        return out

    def unassembled(self):
        """[(type, name, folder, [data files])]: fragment folders that hold data files but no front door yet,
        for the types that are written as one file per variant. An entity can't use them until they're assembled."""
        out = []
        base = os.path.join(self.root, self.fragments_dir)
        for ftype in sorted(os.listdir(base)) if os.path.isdir(base) else []:
            if not self.types.get(ftype, {}).get("variants") and ftype != "geo":
                continue
            tdir = os.path.join(base, ftype)
            for name in sorted(os.listdir(tdir)) if os.path.isdir(tdir) else []:
                folder = os.path.join(tdir, name)
                if not os.path.isdir(folder) or any(os.path.exists(os.path.join(folder, f"{name}_{ftype}{e}"))
                                                    for e in (".usda", ".usdc", ".usd")):
                    continue
                data = sorted(f for f in os.listdir(folder)
                              if f.startswith(f"{name}_{ftype}_") and f.lower().endswith((".usd", ".usda", ".usdc")))
                if data:
                    out.append((ftype, name, folder, data))
        return out

    def _describe(self, ftype, name, path):
        L = Sdf.Layer.FindOrOpen(path)
        data = dict(L.customLayerData)
        variants = {}
        dp = L.GetPrimAtPath("/" + L.defaultPrim) if L.defaultPrim else None
        if dp:
            variants = {n: list(vs.variants.keys()) for n, vs in dp.variantSets.items()}
        arcs = self.types.get(ftype, {}).get("arcs", ["reference"])
        arc = data.get("fragment_arc", arcs[0])
        if arc not in arcs:              # published under an older rule (a sublayered light rig): the registry's
            arc = arcs[0]
        return Fragment(ftype, name, os.path.abspath(path), arc,
                        data.get("fragment_base", ""), data.get("fragment_source", ""), data.get("status", ""), variants)

    def fragment_at(self, path):
        path = os.path.normcase(os.path.abspath(path))
        for f in self.fragments():
            if os.path.normcase(f.path) == path:
                return f
        return None

    def sets(self):
        d = os.path.join(self.root, "sets")
        if not os.path.isdir(d):
            return []
        return sorted(os.path.join(d, f) for f in os.listdir(d) if f.endswith(".usda"))

    def default_landing(self, ftype, tier, frag_name, entity_name):
        pattern = self.types.get(ftype, {}).get("lands", {}).get(tier)
        if not pattern:
            return ""
        short = frag_name[len(entity_name) + 1:] if frag_name.startswith(entity_name + "-") else frag_name
        if short.startswith(ftype + "-"):
            short = short[len(ftype) + 1:]
        return pattern.replace("{Name}", pascal(short or ftype))

    def landing_ok(self, ftype, tier, landing):
        """Does landing fit the type's pattern for this tier? {Name} matches one prim name."""
        pattern = self.types.get(ftype, {}).get("lands", {}).get(tier) or ""
        if "{Name}" not in pattern:                    # a fixed landing: /Root, a shot's /World/Cameras/Main
            return landing == pattern if pattern else landing.startswith("/World/")
        prefix = pattern.split("{Name}")[0]
        rest = landing[len(prefix):]
        return landing.startswith(prefix) and bool(rest) and "/" not in rest

    def structure(self, tier):
        """Types and kinds for prims an entity creates: the /World scopes, and an asset's /Root/Mtl."""
        out = dict(self.registry.get("world", {}))
        out.update(self.registry["tiers"].get(tier, {}).get("structure", {}))
        return out


# ---------------------------------------------------------------------------------------- entity
@dataclass
class Entry:
    fragment: str             # front door, absolute
    arc: str                  # reference | sublayer
    landing: str = ""         # prim path, for references


@dataclass
class Entity:
    project: Project
    path: str
    tier: str
    name: str
    entries: list = field(default_factory=list)          # strongest first
    set_path: str = ""                                    # shots only
    start: float = 1001.0
    end: float = 1100.0
    fps: float = 24.0
    variants: dict = field(default_factory=dict)          # prim path -> {variant set: selection}
    custom: dict = field(default_factory=dict)            # customLayerData
    meters_per_unit: float = 1.0
    up_axis: str = "Y"
    structure: dict = field(default_factory=dict)         # prim path -> (specifier, typeName, kind)
    instanceable: dict = field(default_factory=dict)      # landing prim -> True
    unmanaged: list = field(default_factory=list)
    loaded_mtime: float = 0.0

    # ------------------------------------------------------------------ create and load
    @classmethod
    def new(cls, folder, name):
        project = Project.containing(folder)
        path = os.path.join(os.path.abspath(folder), name + ".usda")
        tier = project.tier_of(path)
        if not tier:
            raise ValueError(f"{folder} is not inside assets/, sets/ or shots/")
        e = cls(project, path, tier, name)
        e.custom = {"comment": "Entity: composition only. Written by the entity composer."}
        return e

    @classmethod
    def load(cls, path):
        path = os.path.abspath(path)
        project = Project.containing(path)
        tier = project.tier_of(path)
        if not tier:
            raise ValueError(f"{path} is not an entity file: it is not inside assets/, sets/ or shots/")
        L = Sdf.Layer.OpenAsAnonymous(path)
        if not L:
            raise ValueError(f"could not open {path}")
        e = cls(project, path, tier, os.path.splitext(os.path.basename(path))[0])
        e.loaded_mtime = os.path.getmtime(path)
        e.custom = dict(L.customLayerData)
        pr = L.pseudoRoot
        if pr.HasInfo("metersPerUnit"):
            e.meters_per_unit = pr.GetInfo("metersPerUnit")
        if pr.HasInfo("upAxis"):
            e.up_axis = pr.GetInfo("upAxis")
        if pr.HasInfo("timeCodesPerSecond"):
            e.fps = pr.GetInfo("timeCodesPerSecond")
        if pr.HasInfo("startTimeCode"):
            e.start = pr.GetInfo("startTimeCode")
        if pr.HasInfo("endTimeCode"):
            e.end = pr.GetInfo("endTimeCode")
        for k in pr.ListInfoKeys():
            if k not in MANAGED_LAYER_FIELDS:
                e.unmanaged.append(f"layer metadata '{k}'")
        here = os.path.dirname(path)
        sets_dir = os.path.normcase(os.path.join(project.root, "sets"))
        for sub in L.subLayerPaths:
            a = os.path.normpath(os.path.join(here, sub))
            if tier == "shot" and os.path.normcase(os.path.dirname(a)) == sets_dir:
                e.set_path = a
            else:
                e.entries.append(Entry(a, "sublayer"))

        def walk(spec):                                   # parents before children, so the list reads top-down
            p = spec.path
            e.structure[str(p)] = (spec.specifier, spec.typeName, spec.kind if spec.HasInfo("kind") else "")
            for r in spec.referenceList.GetAddedOrExplicitItems():
                if r.assetPath:
                    e.entries.append(Entry(os.path.normpath(os.path.join(here, r.assetPath)), "reference", str(p)))
                if r.primPath or r.layerOffset != Sdf.LayerOffset():
                    e.unmanaged.append(f"{p}: reference with a prim path or offset")
            if spec.variantSelections:
                e.variants[str(p)] = dict(spec.variantSelections)
            if spec.HasInfo("instanceable") and spec.instanceable:
                e.instanceable[str(p)] = True
            for k in spec.ListInfoKeys():
                if k not in MANAGED_PRIM_FIELDS:
                    e.unmanaged.append(f"{p}: '{k}'")
            if tier == "asset" and str(p) == "/Root" and spec.HasInfo("assetInfo"):
                if set(spec.assetInfo.keys()) - {"name"}:
                    e.unmanaged.append("/Root: assetInfo fields other than name")
            for prop in spec.properties:
                e.unmanaged.append(f"{prop.path}: property")
            for vs in spec.variantSets:
                e.unmanaged.append(f"{p}: variant set '{vs.name}'")
            for c in spec.nameChildren:
                walk(c)

        for top in L.rootPrims:
            walk(top)
        e.entries = e.listed_entries() + [x for x in e.entries if e.is_slot(x)]   # slots after the list
        return e

    # ------------------------------------------------------------------ edit
    def fragment(self, entry):
        return self.project.fragment_at(entry.fragment)

    # ------------------------------------------------------------------ slots (a shot's camera)
    def is_slot(self, x):
        f = self.fragment(x)
        return bool(f) and f.type in self.project.slots(self.tier)

    def listed_entries(self):
        """The entries the composition list shows: all but the slots, which always come after them."""
        return [x for x in self.entries if not self.is_slot(x)]

    def slot(self, ftype):
        return next((x for x in self.entries if (self.fragment(x) or Fragment("", "", "", "")).type == ftype), None)

    def set_slot(self, ftype, frag):
        """Put frag (a Fragment, or None to empty it) in the slot for ftype, on the type's fixed landing."""
        self.entries = [x for x in self.entries if (self.fragment(x) or Fragment("", "", "", "")).type != ftype]
        if frag is not None:
            self.entries.append(Entry(frag.path, frag.arc,
                                      self.project.default_landing(frag.type, self.tier, frag.name, self.name)))

    def add(self, frag):
        if frag.type in self.project.slots(self.tier):
            return self.set_slot(frag.type, frag)
        landing = ""
        if frag.arc == "reference":
            pattern = self.project.types.get(frag.type, {}).get("lands", {}).get(self.tier) or ""
            slots = [s for s in self.open_slots() if self.project.landing_ok(frag.type, self.tier, s)]
            landing = slots[0] if slots and frag.type == "mtl" else \
                self.project.default_landing(frag.type, self.tier, frag.name, self.name)
            if self.project.types.get(frag.type, {}).get("instanceable"):
                self.instanceable[landing] = True
        self.entries.insert(len(self.listed_entries()), Entry(frag.path, frag.arc, landing))

    def move(self, i, d):
        j = i + d
        n = len(self.listed_entries())                  # the slots stay after the list
        if 0 <= i < n and 0 <= j < n:
            self.entries[i], self.entries[j] = self.entries[j], self.entries[i]
            return j
        return i

    # ------------------------------------------------------------------ write
    def to_layer(self, layer=None):
        """The entity as a layer. Pass a layer to fill (for previews that must resolve paths)."""
        L = layer or Sdf.Layer.CreateAnonymous(".usda")
        custom = dict(self.custom)
        L.customLayerData = custom
        L.pseudoRoot.SetInfo("metersPerUnit", self.meters_per_unit)
        L.pseudoRoot.SetInfo("upAxis", self.up_axis)
        L.timeCodesPerSecond = L.framesPerSecond = self.fps   # every tier: USD retimes references across rates
        if self.tier == "shot":
            L.startTimeCode, L.endTimeCode = self.start, self.end
        subs = [rel_path(x.fragment, self.path) for x in self.entries if x.arc == "sublayer"]
        if self.tier == "shot" and self.set_path:
            subs.append(rel_path(self.set_path, self.path))
        for s in subs:
            L.subLayerPaths.append(s)
        world = self.project.structure(self.tier)
        set_prims = self.set_prims() if self.tier == "shot" else set()

        def ensure(path):
            p = Sdf.Path(path)
            for anc in reversed(list(p.GetAncestorsRange())):
                if L.GetPrimAtPath(anc):
                    continue
                spec = Sdf.CreatePrimInLayer(L, anc)
                known = self.structure.get(str(anc))
                if known:
                    spec.specifier = known[0]
                    if known[1]:
                        spec.typeName = known[1]
                    if known[2]:
                        spec.kind = known[2]
                elif str(anc) in set_prims:
                    spec.specifier = Sdf.SpecifierOver          # the set defines it: never retype it
                else:
                    spec.specifier = Sdf.SpecifierDef
                    reg = world.get(str(anc), {})
                    if reg.get("type"):
                        spec.typeName = reg["type"]
                    if reg.get("kind"):
                        spec.kind = reg["kind"]
            return L.GetPrimAtPath(p)

        if self.tier == "asset":
            L.defaultPrim = "Root"
            root = ensure("/Root")
            root.specifier, root.typeName = Sdf.SpecifierDef, self.project.registry["tiers"]["asset"]["root_type"]
            root.kind = self.project.registry["tiers"]["asset"]["kind"]
            root.assetInfo = {"name": self.name}
        if self.tier in ("set", "shot"):
            # A set or shot always writes /World and the /World scopes it has, even when every fragment
            # is sublayered and nothing lands on a prim: the entity owns the world structure.
            top = self.project.registry["tiers"][self.tier].get("root", "/World")
            for path in [top] + [p for p in self.structure if p in world and p != top]:
                ensure(path)
        by_landing = {}
        for x in self.entries:
            if x.arc == "reference" and x.landing:
                by_landing.setdefault(x.landing, []).append(Sdf.Reference(rel_path(x.fragment, self.path)))
        kinds, types = {}, {}
        for x in self.entries:
            f = self.fragment(x)
            if x.arc == "reference" and x.landing and f:
                kinds.setdefault(x.landing, self.project.types.get(f.type, {}).get("landing_kind"))
                types.setdefault(x.landing, self.project.types.get(f.type, {}).get("landing_type"))
        for landing, refs in by_landing.items():
            if Sdf.Path.IsValidPathString(landing) and Sdf.Path(landing).IsAbsolutePath():
                spec = ensure(landing)
                spec.referenceList.prependedItems = refs
                if kinds.get(landing) and not spec.HasInfo("kind"):
                    spec.kind = kinds[landing]      # the entity's, so the model hierarchy runs down to its assets
                if types.get(landing) and spec.specifier == Sdf.SpecifierDef and not spec.typeName:
                    spec.typeName = types[landing]  # the fragment's /Root is an untyped container: the entity types it
                if self.instanceable.get(landing):
                    spec.instanceable = True
        for p, sels in self.variants.items():
            sels = {k: v for k, v in sels.items() if v}
            if sels and Sdf.Path.IsValidPathString(p):
                spec = L.GetPrimAtPath(p) or ensure(p)
                for k, v in sels.items():
                    spec.variantSelections[k] = v
        return L

    _set_cache = {}

    def set_prims(self):
        """Prim paths the shot's set defines, down to /World/a/b/c, so the shot only overs them."""
        if not self.set_path or not os.path.exists(self.set_path):
            return set()
        key = (self.set_path, os.path.getmtime(self.set_path))
        if key not in Entity._set_cache:
            stage = Usd.Stage.Open(self.set_path, Usd.Stage.LoadNone)
            paths = set()
            it = iter(Usd.PrimRange(stage.GetPseudoRoot()))
            for p in it:
                if p.GetPath().pathElementCount >= 4:
                    it.PruneChildren()
                paths.add(str(p.GetPath()))
            Entity._set_cache[key] = paths
        return Entity._set_cache[key]

    def text(self):
        return self.to_layer().ExportToString()

    def save(self):
        problems = [m for lvl, m in self.check(compose=False) if lvl == "error"]
        if problems:
            raise ValueError("not saved: " + "; ".join(problems))
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        self.to_layer().Export(self.path)
        self.loaded_mtime = os.path.getmtime(self.path)

    # ------------------------------------------------------------------ compose and check
    _preview_n = 0

    def compose(self, load=False):
        """Compose the entity as it would be saved, without writing anything. Geometry stays unloaded
        unless load is True."""
        Entity._preview_n += 1
        ident = os.path.join(os.path.dirname(self.path), f".entity-composer-preview-{os.getpid()}-{Entity._preview_n}.usda")
        L = Sdf.Layer.New(Sdf.FileFormat.FindByExtension("usda"), ident)
        self.to_layer(L)
        stage = Usd.Stage.Open(L, Usd.Stage.LoadAll if load else Usd.Stage.LoadNone)
        return stage, L

    @staticmethod
    def bindings(stage):
        """[(prim, relationship, target)] for every authored material binding, including overs."""
        out = []
        for p in Usd.PrimRange.Stage(stage, Usd.PrimAllPrimsPredicate):
            for r in p.GetRelationships():
                if r.GetName().startswith("material:binding") and not r.GetName().startswith("material:binding:collection"):
                    for t in r.GetTargets():
                        out.append((p, r.GetName(), t))
        return out

    def open_slots(self):
        """Material slots the bindings name that no material fills yet."""
        if self.tier != "asset":
            return []
        try:
            stage, _layer = self.compose()
        except Exception:
            return []
        out = []
        for _p, _r, t in self.bindings(stage):
            tp = stage.GetPrimAtPath(t)
            if str(t).startswith("/Root/Mtl/") and not (tp and tp.IsA(UsdShade.Material)) and str(t) not in out:
                out.append(str(t))
        return out

    def variant_sets(self, stage):
        """Variant sets a user may want to select: on /Root for assets, on prims up to /World/a/b/c otherwise."""
        out = []
        if self.tier == "asset":
            prims = [stage.GetPrimAtPath("/Root")]
        else:
            w = stage.GetPrimAtPath("/World")
            prims = []
            if w:
                it = iter(Usd.PrimRange(w))
                for p in it:
                    if p.GetPath().pathElementCount > 4:
                        it.PruneChildren()
                        continue
                    prims.append(p)
        for p in prims:
            if not p:
                continue
            vs = p.GetVariantSets()
            for n in vs.GetNames():
                out.append((str(p.GetPath()), n, vs.GetVariantSet(n).GetVariantNames(), vs.GetVariantSelection(n)))
        return out

    def check_slots(self):
        """Bindings point at named slots under /Root/Mtl, which the binding fragment fills with mtl
        fragments. Both fail silently in USD, so: every bound slot must hold a Material, and every binding
        must sit on a prim the geometry defines (a stale binding). Composes with geometry loaded."""
        out = []
        try:
            stage, _layer = self.compose(load=True)
        except Exception as ex:
            return [("error", f"Could not compose to check materials: {ex}")]
        used = set()
        for p, rel, t in self.bindings(stage):
            used.add(str(t))
            tp = stage.GetPrimAtPath(t)
            if not (tp and tp.IsA(UsdShade.Material)):
                out.append(("error", f"{p.GetPath()} binds {t}, but no material fills that slot. The binding fragment fills its slots: republish it with the material referenced at {t}."))
            if not p.IsDefined():
                out.append(("error", f"{p.GetPath()} has a binding, but the geometry has no such prim (a stale binding)."))
        for x in self.entries:
            f = self.fragment(x)
            if f and f.type == "mtl" and x.landing not in used:
                out.append(("warning", f"{x.landing} holds {f.key}, but no binding uses it."))
        return out

    def name_problems(self):
        """[(level, message)] for the entity's name alone."""
        out = []
        n = self.name
        if not TOKEN.match(n):
            out.append(("error", f"Name '{n}' breaks the filename grammar: lowercase words joined by hyphens."))
        elif self.tier == "asset" and "-" not in n:
            out.append(("error", f"An asset is named <category>-<name>, like env-column. '{n}' has no category."))
        elif self.tier == "set" and not n.startswith("set-"):
            out.append(("error", f"A set is named set-<name>. '{n}' does not start with set-."))
        elif self.tier == "shot":
            seq = os.path.basename(os.path.dirname(self.path))
            if not re.match(rf"^{re.escape(seq)}-\d{{4}}$", n):
                out.append(("warning", f"A shot in {seq}/ is named {seq}-<4 digits>, like {seq}-0010."))
        return out

    def check(self, compose=True):
        """[(level, message)], level is error, warning or ok."""
        reg = self.project.registry
        out = self.name_problems()
        if self.unmanaged:
            out.append(("error", "The file holds content the composer does not manage, so saving would drop it: "
                        + "; ".join(self.unmanaged[:5]) + ("…" if len(self.unmanaged) > 5 else "")))
        if self.loaded_mtime and os.path.exists(self.path) and os.path.getmtime(self.path) != self.loaded_mtime:
            out.append(("error", "The file changed on disk after it was opened. Revert before saving."))
        allowed = self.project.types_for(self.tier)
        slots = self.project.slots(self.tier)
        seen = set()
        for i, x in enumerate(self.entries, 1):
            f = self.fragment(x)
            label = f.key if f else self.project.rel(x.fragment)
            if f and f.type in slots:
                i = f"The {f.type} slot:"                # messages read "The camera slot: camera/...", not a row number
            else:
                i = f"{i}."
            if not os.path.exists(x.fragment):
                out.append(("error", f"{i} {label}: the fragment file does not exist."))
                continue
            if not f:
                out.append(("error", f"{i} {label}: not a fragment front door ({self.project.fragments_dir}/<type>/<name>/<name>_<type>)."))
                continue
            if x.fragment in seen:
                out.append(("warning", f"{i} {label} is listed twice."))
            seen.add(x.fragment)
            if f.type not in allowed:
                out.append(("error", f"{i} {label}: a {f.type} fragment does not belong in a {self.tier} (fragment_types.json)."))
            if f.arc != x.arc:
                out.append(("error", f"{i} {label}: the fragment says it is {f.arc}ed, the entity {x.arc}s it."))
            if x.arc not in reg["types"].get(f.type, {}).get("arcs", []):
                out.append(("error", f"{i} {label}: {f.type} fragments cannot be {x.arc}ed."))
            if x.arc == "reference":
                if not x.landing or not Sdf.Path.IsValidPathString(x.landing) or not Sdf.Path(x.landing).IsAbsolutePath():
                    out.append(("error", f"{i} {label}: '{x.landing}' is not a valid prim path to land on."))
                elif not self.project.landing_ok(f.type, self.tier, x.landing):
                    where = self.project.types[f.type]["lands"].get(self.tier) or "under /World"
                    fix = f" Pick it again under {self.tier.capitalize()} to move it." if f.type in slots else ""
                    out.append(("error", f"{i} {label}: lands on {x.landing}, but a {f.type} in {'an' if self.tier == 'asset' else 'a'} {self.tier} lands on {where}.{fix}"))
            if x.arc == "sublayer" and f.base:
                if self.tier == "shot" and not self.set_path:
                    out.append(("error", f"{i} {label} was written against {f.base}, but this shot includes no set."))
                else:
                    expected = self.project.rel(self.set_path) if self.tier == "shot" else self.project.rel(self.path)
                    if f.base != expected:
                        out.append(("error", f"{i} {label} was written against {f.base}, but this {self.tier} is built on {expected}."))
        for t in slots:
            n = sum(1 for x in self.entries if (self.fragment(x) or Fragment("", "", "", "")).type == t)
            if n == 0:
                out.append(("warning", f"The {self.tier} has no {t}: pick one under {self.tier.capitalize()}."))
            elif n > 1:
                out.append(("error", f"The {self.tier} lists {n} {t} fragments, and holds exactly one. Pick one under "
                                     f"{self.tier.capitalize()}."))
        if self.tier == "asset" and not any((self.fragment(x) or Fragment('', '', '', '')).type == "geo" for x in self.entries):
            out.append(("warning", "The asset has no geo fragment."))
        if self.tier == "shot":
            if not self.set_path:
                out.append(("warning", "The shot includes no set."))
            elif not os.path.exists(self.set_path):
                out.append(("error", f"The set {self.project.rel(self.set_path)} does not exist."))
            if self.start > self.end:
                out.append(("error", "The frame range ends before it starts."))
        if compose and self.tier == "asset" and not any(l == "error" for l, _ in out):
            out += self.check_slots()
        if compose and not any(l == "error" for l, _ in out):
            try:
                stage, _layer = self.compose()
                errs = stage.GetCompositionErrors()
                for err in errs[:5]:
                    out.append(("error", "Composition: " + str(err).strip()))
                prims = sum(1 for _ in stage.TraverseAll())
                for x in self.entries:
                    if x.arc == "reference" and x.landing and Sdf.Path.IsValidPathString(x.landing):
                        p = stage.GetPrimAtPath(x.landing)
                        if not p or not p.GetTypeName():
                            out.append(("warning", f"{x.landing} has no type after composing. Does the fragment have a default prim?"))
                if not errs:
                    out.append(("ok", f"Composes: {prims} prims, no composition errors (geometry not loaded)."))
            except Exception as ex:   # a broken file should be reported, not crash the window
                out.append(("error", f"Could not compose: {ex}"))
        if not any(l in ("error", "warning") for l, _ in out):
            out.insert(0, ("ok", "All checks pass."))
        return out
