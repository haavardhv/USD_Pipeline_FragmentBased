"""Read, check and write a fragment's front door: the .usda that composes the fragment's data files.

A fragment folder (<fragments folder>/<type>/<name>/) holds data files and, when there is more than one,
a front door <name>_<type>.usda that composes them. Which types do this, and how, is 'variants' per type
in fragment_types.json:
  geo      payloads onto the prims the files land on (Geo, Geo/Render, Geo/Proxy), purposes, and
           extentsHint, so an unloaded fragment still has its bounds
  scatter  the same, onto Instances, Instances/Render and Instances/Proxy (purpose_root)
  lightrig one rig per file, referenced onto /Root inside its lightVariant variant, like a look
  binding  one complete look per file, each referenced onto /Root inside its lookVariant variant

Nothing here is decided automatically. Each data file's row (variant set, variant, purpose, where it
lands) is prefilled from the existing front door, else the file's metadata, else its filename, and
every field can be changed. Opinions in an existing front door that the assembler does not manage
(Houdini's identity transforms, for example) are listed, and kept or dropped as the user chooses.
"""
import os
from dataclasses import dataclass, field

from pxr import Sdf, Usd, UsdGeom, Vt

from bounds import extents_hint
from entity_model import TOKEN, Project
from dependency_model import single_file

PURPOSES = ("render", "proxy")
RESERVED_VARIANTS = ("default",) + PURPOSES
DATA_EXT = (".usd", ".usda", ".usdc")
METRICS = ["metersPerUnit", "upAxis", "timeCodesPerSecond", "framesPerSecond"]
ROOT_FIELDS = {"specifier", "typeName", "variantSetNames", "variantSelection", "primChildren", "properties",
               "variantSetChildren", "references", "payload"}
CHAIN_FIELDS = {"specifier", "typeName", "payload", "references", "primChildren", "properties", "kind"}
GEO_VARIANTS = {"arc": "payload", "lands": "purpose", "purposes": True}


def arcs_of(spec):
    """Asset paths of the payloads and references authored on a prim spec."""
    return [x.assetPath for lst in (spec.payloadList, spec.referenceList)
            for x in lst.GetAddedOrExplicitItems() if x.assetPath]


def composes_folder(path, folder):
    """Whether the layer at path brings in files of its own folder, as a front door does."""
    try:
        L = Sdf.Layer.OpenAsAnonymous(path)
    except Exception:
        return False
    folder = os.path.normcase(os.path.abspath(folder))
    return bool(L) and any(
        os.path.dirname(os.path.normcase(os.path.abspath(os.path.join(folder, p)))) == folder
        for p in L.GetCompositionAssetDependencies() if p)


def bound_prims(path):
    """{prim path: binding targets} for the material:binding relationships a layer authors."""
    out = {}
    L = Sdf.Layer.FindOrOpen(path)
    if not L:
        return out

    def visit(p):
        spec = L.GetObjectAtPath(p)
        if isinstance(spec, Sdf.RelationshipSpec) and spec.name.startswith("material:binding"):
            out[f"{p.GetPrimPath().StripAllVariantSelections()}.{spec.name}"] = \
                tuple(str(t) for t in spec.targetPathList.GetAddedOrExplicitItems())
    L.Traverse(Sdf.Path.absoluteRootPath, visit)
    return out



def _describe(variant, purpose, purposes=True):
    """'variant damaged, purpose render', 'no variant, no purpose': what a row or a file says it is."""
    v = f"variant {variant}" if variant else "no variant"
    if not purposes:
        return v
    return f"{v}, {'purpose ' + purpose if purpose else 'no purpose'}"


def _difference(published, row, purposes=True):
    """Only what differs between what a file says it is and what its row says: ('purpose render',
    'purpose proxy'). A variant that agrees isn't mentioned."""
    keys = ("variant", "purpose") if purposes else ("variant",)
    was, now = [], []
    for k, a, b in zip(keys, published, row):
        if a != b:
            was.append(f"{k} {a}" if a else f"no {k}")
            now.append(f"{k} {b}" if b else f"no {k}")
    return ", ".join(was), ", ".join(now)


@dataclass
class DataFile:
    path: str
    use: bool = True
    variant_set: str = ""
    variant: str = ""
    purpose: str = ""
    lands_on: str = ""            # under /Root, for example Geo/Render
    source: str = ""              # front door | metadata | filename | manual
    default_prim: str = ""
    type_name: str = ""
    root_extra: list = field(default_factory=list)   # anything on the root besides specifier and type
    meta: dict = field(default_factory=dict)

    @property
    def name(self):
        return os.path.basename(self.path)


@dataclass
class Unmanaged:
    path: str                     # spec path in the existing front door, variant selections included
    kind: str                     # attribute | field
    key: str

    def label(self):
        return f"{self.path}  {self.key}" if self.kind == "field" else self.path


def fill_empty_pairs(pts):
    """extentsHint holds one box per purpose, in the order default, render, proxy, guide. USD writes a
    purpose with no geometry as an empty box, min +3.4e38 and max -3.4e38. Houdini's bounding-box
    display draws that as a box reaching +-1e38, far past the geometry. An empty box is replaced by the
    union of the purposes that have geometry: as a bound it is never too small, and it is what Houdini's
    own single-pair extentsHint holds."""
    pairs = [(pts[i], pts[i + 1]) for i in range(0, len(pts) - 1, 2)]
    full = [(lo, hi) for lo, hi in pairs if all(a <= b for a, b in zip(lo, hi))]
    if not full or len(full) == len(pairs):
        return pts
    union = (tuple(min(p[0][k] for p in full) for k in range(3)), tuple(max(p[1][k] for p in full) for k in range(3)))
    out = []
    for lo, hi in pairs:
        out += list(union) if any(a > b for a, b in zip(lo, hi)) else [lo, hi]
    return out


class SingleFile(ValueError):
    """Raised by FrontDoor.open for a single-file fragment; .path is its one file."""

    def __init__(self, path, message):
        super().__init__(message)
        self.path = path


class FrontDoor:
    def __init__(self, project, folder, ftype, name):
        self.project, self.folder, self.type, self.name = project, folder, ftype, name
        self.path = os.path.join(folder, f"{name}_{ftype}.usda")
        self.files = []
        self.defaults = {}            # variant set -> default variant
        self.extents = {}             # (variant set, variant) -> [(x, y, z), ...]; ("", "") without variants
        self.unmanaged = []
        self.keep_unmanaged = True
        self.guessed_defaults = set()
        self.skipped = []
        self.custom = {}
        self.loaded_mtime = 0.0
        self._old = None
        self.replaces = False         # the file at self.path is a one-file fragment, not a front door
        t = project.types.get(ftype, {})
        self.rule = t.get("variants") or (GEO_VARIANTS if ftype == "geo" else {})
        self.arc = self.rule.get("arc", "payload")
        self.on_root = self.rule.get("lands") == "root"      # each file is the whole of /Root, in its variant
        self.purposes = bool(self.rule.get("purposes"))
        self.bounds = self.rule.get("lands", "purpose") == "purpose"

    # ------------------------------------------------------------------ open
    @classmethod
    def open(cls, folder, use_existing=True):
        folder = os.path.abspath(folder)
        project = Project.containing(folder)
        parts = project.rel(folder).split("/")
        if len(parts) != 3 or parts[0] != project.fragments_dir:
            raise ValueError(f"Assemble works on a fragment folder: {project.fragments_dir}/<type>/<name>/. "
                             f"This is {project.rel(folder)}.")
        fd = cls(project, folder, parts[1], parts[2])
        single = single_file(folder, fd.name, fd.type)
        if single:                                   # .usda as much as .usdc: a material is one .usda
            raise SingleFile(single, f"{os.path.basename(single)} is a single-file fragment: the file is the "
                                     "fragment's data, with no data files beside it to assemble.")
        for f in sorted(os.listdir(folder)):
            p = os.path.join(folder, f)
            if os.path.isfile(p) and f.endswith(DATA_EXT) and os.path.normcase(p) != os.path.normcase(fd.path):
                fd.files.append(fd._describe(p))
        if os.path.exists(fd.path) and fd.files and not composes_folder(fd.path, folder):
            fd.replaces = True                       # the look published before there were looks
            use_existing = False
        if use_existing and os.path.exists(fd.path):
            fd._read_existing()
        else:
            for f in fd.files:
                fd._prefill(f)
            fd._pick_defaults()
        return fd

    def _describe(self, path):
        L = Sdf.Layer.FindOrOpen(path)
        meta = dict(L.customLayerData)
        dp = L.defaultPrim
        spec = L.GetPrimAtPath("/" + dp) if dp else None
        extra = ([p.name for p in spec.properties] +
                 [k for k in spec.ListInfoKeys() if k not in ("specifier", "typeName")]) if spec else []
        return DataFile(path, default_prim=dp, type_name=spec.typeName if spec else "", root_extra=extra, meta=meta)

    def _prefill(self, f):
        m = f.meta
        if any(k in m for k in ("variant", "variant_set", "purpose")):
            f.variant_set, f.variant, f.purpose = m.get("variant_set", ""), m.get("variant", ""), m.get("purpose", "")
            f.source = "metadata"
        else:
            tokens = os.path.splitext(f.name)[0].split("_")
            if tokens[:2] == [self.name, self.type] and len(tokens) in ((3, 4) if self.purposes else (3,)):
                f.variant = "" if tokens[2] == "default" else tokens[2]
                f.purpose = tokens[3] if len(tokens) == 4 and tokens[3] in PURPOSES else ""
                sets = [x.meta.get("variant_set") for x in self.files if x.meta.get("variant_set")]
                f.variant_set = (self.rule.get("set") or (sets[0] if sets else "model")) if f.variant else ""
                f.source = "filename"
            else:
                f.source = ""
        f.lands_on = self.default_lands(f)

    def default_lands(self, f):
        """Where a data file lands under the front door's /Root. A geo file follows from its purpose: Geo,
        Geo/Render or Geo/Proxy. A scatter (purpose_root "") lands on /Root itself, or on /Root/Render and
        /Root/Proxy, so the instancer sits right under the prim the entity lands it on."""
        if self.on_root:
            return ""
        if not self.bounds:
            return f.default_prim
        top = self.rule.get("purpose_root", "Geo")
        return "/".join(p for p in (top, f.purpose.capitalize() if f.purpose in PURPOSES else "") if p)

    def _pick_defaults(self):
        for vs, variants in self.variant_sets().items():
            if vs not in self.defaults or self.defaults[vs] not in variants:
                self.defaults[vs] = sorted(variants)[0]
                self.guessed_defaults.add(vs)

    def _read_existing(self):
        L = Sdf.Layer.OpenAsAnonymous(self.path)
        self._old = L
        self.loaded_mtime = os.path.getmtime(self.path)
        self.custom = dict(L.customLayerData)
        by_path = {os.path.normcase(f.path): f for f in self.files}
        seen = set()
        root = L.GetPrimAtPath("/Root")
        if not root:
            for f in self.files:
                self._prefill(f)
            self.unmanaged.append(Unmanaged("/", "field", "no /Root prim"))
            return
        self.defaults = dict(root.variantSelections)

        def chain(spec, base, vs, v):
            for c in spec.nameChildren:
                rel = (base + "/" if base else "") + c.name
                for asset in arcs_of(c):
                    f = by_path.get(os.path.normcase(os.path.normpath(os.path.join(self.folder, asset))))
                    if f:
                        f.variant_set, f.variant, f.lands_on, f.source = vs, v, rel, "front door"
                        pa = c.attributes.get("purpose")
                        f.purpose = pa.default if pa and pa.default in PURPOSES else ""
                        seen.add(os.path.normcase(f.path))
                    else:
                        self.unmanaged.append(Unmanaged(str(c.path), "field", f"arc to {asset} (not a file in this folder)"))
                for k in c.ListInfoKeys():
                    if k not in CHAIN_FIELDS:
                        self.unmanaged.append(Unmanaged(str(c.path), "field", k))
                for a in c.attributes:
                    if a.name != "purpose":
                        self.unmanaged.append(Unmanaged(str(a.path), "attribute", a.name))
                for r in c.relationships:
                    self.unmanaged.append(Unmanaged(str(r.path), "attribute", r.name))
                chain(c, rel, vs, v)

        def scope(spec, vs, v):           # /Root itself, or one of its variants
            for asset in arcs_of(spec):   # a file that is the whole of /Root (a look)
                f = by_path.get(os.path.normcase(os.path.normpath(os.path.join(self.folder, asset))))
                if f:
                    f.variant_set, f.variant, f.lands_on, f.source = vs, v, "", "front door"
                    seen.add(os.path.normcase(f.path))
                else:
                    self.unmanaged.append(Unmanaged(str(spec.path), "field", f"arc to {asset} (not a file in this folder)"))
            for a in spec.attributes:
                if a.name == "extentsHint" and a.default is not None:
                    self.extents[(vs, v)] = [tuple(x) for x in a.default]
                else:
                    self.unmanaged.append(Unmanaged(str(a.path), "attribute", a.name))
            for r in spec.relationships:
                self.unmanaged.append(Unmanaged(str(r.path), "attribute", r.name))
            for k in spec.ListInfoKeys():
                if k not in ROOT_FIELDS:
                    self.unmanaged.append(Unmanaged(str(spec.path), "field", k))
            chain(spec, "", vs, v)

        scope(root, "", "")
        for vs_name, vs in root.variantSets.items():
            for v_name, var in vs.variants.items():
                scope(var.primSpec, vs_name, v_name)
        for f in self.files:
            if os.path.normcase(f.path) not in seen:
                self._prefill(f)
                f.use = False
                f.source = (f.source + ", " if f.source else "") + "not in the current front door"
            elif self.bounds and "purpose_root" in self.rule:
                f.lands_on = self.default_lands(f)   # the layout is the registry's, not a choice
        self._pick_defaults()

    # ------------------------------------------------------------------ queries
    def used(self):
        return [f for f in self.files if f.use]

    def variant_sets(self):
        out = {}
        for f in self.used():
            if f.variant_set and f.variant and f.variant not in out.setdefault(f.variant_set, []):
                out[f.variant_set].append(f.variant)
        return out

    def extent_keys(self):
        if not self.bounds:
            return []
        sets = self.variant_sets()
        keys = [(vs, v) for vs, vars_ in sets.items() for v in vars_]
        if any(not f.variant_set for f in self.used()) and not keys:
            keys.append(("", ""))
        return keys

    # ------------------------------------------------------------------ write
    def to_layer(self, layer=None, with_extents=True):
        L = layer or Sdf.Layer.CreateAnonymous(".usda")
        used = self.used()
        first = Sdf.Layer.FindOrOpen(used[0].path) if used else None
        for k in METRICS:
            if first and first.pseudoRoot.HasInfo(k):
                L.pseudoRoot.SetInfo(k, first.pseudoRoot.GetInfo(k))
        data = dict(self.custom)
        data.update({"fragment_type": self.type, "fragment_arc": "reference",
                     "fragment_assembled": f"{len(used)} data files, by the fragment assembler"})
        L.customLayerData = data
        L.defaultPrim = "Root"
        if self.on_root:                  # an opinion on the entity's /Root, like the files it selects
            root = Sdf.PrimSpec(L, "Root", Sdf.SpecifierOver)
        else:
            root = Sdf.CreatePrimInLayer(L, "/Root")              # a container: the entity types where it lands
            root.specifier = Sdf.SpecifierDef
        sets = self.variant_sets()
        variant_spec = {}
        for vs_name in sorted(sets):
            vset = Sdf.VariantSetSpec(root, vs_name)
            root.variantSetNameList.prependedItems.append(vs_name)
            for v in sorted(sets[vs_name]):
                variant_spec[(vs_name, v)] = Sdf.VariantSpec(vset, v).primSpec
            if self.defaults.get(vs_name):
                root.variantSelections[vs_name] = self.defaults[vs_name]
        for f in sorted(used, key=lambda f: (f.variant_set, f.variant, f.lands_on)):
            parent = variant_spec.get((f.variant_set, f.variant)) if f.variant_set else root
            if parent is not None and self.on_root:
                self._add_arc(parent, f.name)
                continue
            on_root = self.bounds and f.lands_on == "" and self.rule.get("purpose_root") == ""
            if parent is None or (not on_root and (not f.lands_on or
                                                   not Sdf.Path.IsValidPathString("/Root/" + f.lands_on))):
                continue
            names = f.lands_on.split("/") if f.lands_on else []
            for i, n in enumerate(names):
                child = parent.nameChildren.get(n)
                if not child:
                    last = i == len(names) - 1
                    child = Sdf.PrimSpec(parent, n, Sdf.SpecifierDef, (f.type_name or "Scope") if last else "Scope")
                    if self.rule.get("purpose_kind"):
                        child.kind = self.rule["purpose_kind"]   # keeps the model hierarchy unbroken down to
                parent = child                                   # the instancer's prototypes
            if f.purpose:
                a = parent.attributes.get("purpose") or Sdf.AttributeSpec(
                    parent, "purpose", Sdf.ValueTypeNames.Token, Sdf.VariabilityUniform)
                a.default = f.purpose
            self._add_arc(parent, f.name)
        if with_extents and self.bounds:
            for (vs, v), value in self.extents.items():
                target = variant_spec.get((vs, v)) if vs else root
                if target is not None and value:
                    a = Sdf.AttributeSpec(target, "extentsHint", Sdf.ValueTypeNames.Float3Array)
                    a.default = Vt.Vec3fArray([tuple(x) for x in value])
        self.skipped = []
        if self.keep_unmanaged and self._old:
            for u in self.unmanaged:
                p = Sdf.Path(u.path)
                if u.kind == "attribute":
                    owner = L.GetObjectAtPath(p.GetParentPath())
                    if owner:
                        Sdf.CopySpec(self._old, p, L, p)
                    else:
                        self.skipped.append(u)
                else:
                    owner, old = L.GetObjectAtPath(p), self._old.GetObjectAtPath(p)
                    if owner and old and old.HasInfo(u.key):
                        owner.SetInfo(u.key, old.GetInfo(u.key))
                    else:
                        self.skipped.append(u)
        return L

    def _add_arc(self, spec, name):
        if self.arc == "reference":
            spec.referenceList.prependedItems.append(Sdf.Reference("./" + name))
        else:
            spec.payloadList.prependedItems.append(Sdf.Payload("./" + name))

    def text(self):
        return self.to_layer().ExportToString()

    _n = 0

    def compose(self, load=False, with_extents=True):
        FrontDoor._n += 1
        ident = os.path.join(self.folder, f".fragment-assembler-preview-{os.getpid()}-{FrontDoor._n}.usda")
        L = Sdf.Layer.New(Sdf.FileFormat.FindByExtension("usda"), ident)
        self.to_layer(L, with_extents)
        return Usd.Stage.Open(L, Usd.Stage.LoadAll if load else Usd.Stage.LoadNone), L

    def empty_pairs(self):
        """[(variant label, purpose)] whose stored extentsHint pair is an empty (inverted) box."""
        names = ["default", "render", "proxy", "guide"]
        out = []
        for (vs, v), pts in self.extents.items():
            for i in range(0, len(pts) - 1, 2):
                if any(lo > hi for lo, hi in zip(pts[i], pts[i + 1])):
                    out.append((f"{vs}={v}" if vs else "the fragment", names[i // 2] if i // 2 < 4 else str(i // 2)))
        return out

    def compute_extents(self):
        """extentsHint per variant from the geometry's points, one pair per purpose, as USD defines it."""
        stage, _layer = self.compose(load=True, with_extents=False)
        root = stage.GetPrimAtPath("/Root")
        out = {}
        for vs, v in self.extent_keys():
            if vs:
                root.GetVariantSets().SetSelection(vs, v)
            # earliest time: Houdini often writes geometry as a single time sample, with no default value
            # from the points, so a rotated mesh doesn't inflate the box (see bounds.py)
            out[(vs, v)] = fill_empty_pairs(extents_hint(root, Usd.TimeCode.EarliestTime()))
        for vs, d in self.defaults.items():
            root.GetVariantSets().SetSelection(vs, d)
        self.extents = out
        return out

    def save(self):
        errors = [m for lvl, m in self.check(compose=False) if lvl == "error"]
        if errors:
            raise ValueError("not saved: " + "; ".join(errors))
        self.to_layer().Export(self.path)
        self.loaded_mtime = os.path.getmtime(self.path)

    # ------------------------------------------------------------------ checks
    def check(self, compose=True):
        out = []
        if self.type not in self.project.types:
            out.append(("error", f"'{self.type}' is not a type in fragment_types.json."))
        if not TOKEN.match(self.name):
            out.append(("error", f"The fragment name '{self.name}' breaks the filename grammar."))
        used = self.used()
        if not used:
            out.append(("error", "No data file is used."))
        if self.loaded_mtime and os.path.exists(self.path) and os.path.getmtime(self.path) != self.loaded_mtime:
            out.append(("error", "The front door changed on disk after it was opened. Revert before saving."))
        slots = {}
        for f in used:
            n = f.name
            if not os.path.exists(f.path):
                out.append(("error", f"{n} no longer exists."))
                continue
            if not f.default_prim:
                out.append(("error", f"{n} has no default prim, so it cannot be "
                                     f"{'a payload' if self.arc == 'payload' else 'referenced'}."))
            if self.on_root:
                if not (f.variant_set and f.variant):
                    out.append(("error", f"{n} has no variant. In a front door each {self.type} file is one variant "
                                         f"of {self.rule.get('set') or 'a variant set'}: give it one, or untick it."))
                elif self.rule.get("set") and f.variant_set != self.rule["set"]:
                    out.append(("warning", f"{n}: the variant set is '{f.variant_set}'; every {self.type} uses "
                                           f"{self.rule['set']} (fragment_types.json), so all assets switch the same way."))
            elif not (self.bounds and f.lands_on == "" and self.rule.get("purpose_root") == "") and \
                    (not f.lands_on or not Sdf.Path.IsValidPathString("/Root/" + f.lands_on)):
                out.append(("error", f"{n}: '{f.lands_on}' is not a prim path under /Root to land on."))
            file_rule = self.project.types.get(self.type, {}).get("file", {})
            if self.bounds and f.default_prim and f.default_prim != "Root":
                out.append(("error", f"{n}: a {self.type} data file's default prim is /Root, holding the data "
                                     f"below. This one is /{f.default_prim}."))
            elif file_rule.get("root_typeless") and f.type_name:
                out.append(("error", f"{n}: /Root is a {f.type_name}. A {self.type} data file's /Root is an untyped "
                                     "container: republish it without a type."))
            elif self.bounds and f.root_extra:
                out.append(("error", f"{n}: /Root carries {', '.join(f.root_extra)}. The root holds nothing: "
                                     "purpose, bounds and transforms belong to the front door."))
            if bool(f.variant_set) != bool(f.variant):
                out.append(("error", f"{n}: give both a variant set and a variant, or neither."))
            if f.variant and not Sdf.Path.IsValidPathString(f"/Root{{{f.variant_set}={f.variant}}}"):
                out.append(("error", f"{n}: '{f.variant_set}' / '{f.variant}' is not a valid variant set or variant name."))
            if f.variant.lower() in RESERVED_VARIANTS:
                out.append(("error", f"{n}: '{f.variant}' is reserved in filenames and cannot be a variant name."))
            if f.purpose and not self.purposes:
                out.append(("error", f"{n}: a {self.type} has no purposes. Clear the purpose."))
            elif f.purpose not in ("",) + PURPOSES:
                out.append(("error", f"{n}: purpose is render, proxy or empty."))
            elif self.bounds and f.lands_on != self.default_lands(f):
                where = self.default_lands(f) or "/Root"
                out.append(("warning", f"{n} lands on {f.lands_on or '/Root'}, but a file with "
                                       f"{_describe(f.variant, f.purpose, self.purposes)} lands on {where}."))
            key = (f.variant_set, f.variant, f.lands_on)
            if key in slots:
                out.append(("error", f"{n} and {slots[key]} both land on {f.lands_on}"
                                     + (f" in {f.variant_set}={f.variant}." if f.variant else ".")))
            slots[key] = n
            m = f.meta
            published = None                 # what the file says it is: its metadata, else its name
            if any(k in m for k in ("variant", "purpose")):
                published = (m.get("variant", ""), m.get("purpose", ""))
            disagrees = published is not None and published != (f.variant, f.purpose)
            if disagrees:
                was, now = _difference(published, (f.variant, f.purpose), self.purposes)
                out.append(("warning", f"{n} was published with {was}; this row gives it {now}. The front door "
                                       f"follows the row. To make the file agree, republish it with {now}, or "
                                       "set the row back."))
            if f.source == "filename":
                out.append(("warning", f"{n}: {'variant and purpose were' if self.purposes else 'the variant was'} "
                                       "guessed from the filename. Confirm the row."))
            elif not f.source:
                out.append(("warning", f"{n}: nothing to go on (no metadata, filename doesn't follow the pattern). Fill in the row."))
            expected = f"{self.name}_{self.type}_{(f.variant or 'default').lower()}" + (f"_{f.purpose}" if f.purpose else "")
            if self.on_root:
                expected = f"{self.name}_{self.type}_{f.variant.lower()}" if f.variant else os.path.splitext(n)[0]
            if os.path.splitext(n)[0] != expected and not disagrees:     # one cause, one message
                out.append(("warning", f"{n} is named off the pattern: for {_describe(f.variant, f.purpose, self.purposes)} "
                                       f"it would be {expected}{os.path.splitext(n)[1]}."))
        for vs, variants in self.variant_sets().items():
            lands = {v: sorted(f.lands_on for f in used if f.variant_set == vs and f.variant == v) for v in variants}
            if len({tuple(x) for x in lands.values()}) > 1:
                out.append(("warning", f"Variants of '{vs}' don't load the same prims: "
                                       + "; ".join(f"{v}: {', '.join(x)}" for v, x in lands.items())))
            if self.defaults.get(vs) not in variants:
                out.append(("error", f"Choose a default variant for '{vs}'."))
            elif vs in self.guessed_defaults:
                out.append(("warning", f"The default for '{vs}' ({self.defaults[vs]}) was picked alphabetically. Choose one."))
        if self.type == "binding" and len(used) > 1:
            # A look that binds different prims usually missed a republish after the geometry changed.
            binds = {f.variant or f.name: set(bound_prims(f.path)) for f in used if os.path.exists(f.path)}
            every = set().union(*binds.values()) if binds else set()
            for look, b in sorted(binds.items()):
                missing = sorted(every - b)
                if missing:
                    out.append(("warning", f"Look {look} doesn't bind {missing[0].split('.')[0]}"
                                           + (f" and {len(missing) - 1} more" if len(missing) > 1 else "")
                                           + ", which another look does. Looks usually bind the same prims, each "
                                             "to its own materials: was this one published before the geometry changed?"))
        if self.replaces:
            out.append(("warning", f"{os.path.basename(self.path)} is a {self.type} published without a variant: it "
                                   "composes none of these files. Saving writes the front door over it, and that "
                                   f"{self.type} is gone. To keep it, publish it as a variant first."))
        for k in self.extent_keys():
            if not self.extents.get(k):
                label = f"{k[0]}={k[1]}" if k[0] else "the fragment"
                out.append(("warning", f"No extentsHint for {label}: an unloaded asset has no bounds. Press Recompute."))
        for label, purpose in self.empty_pairs():
            out.append(("error", f"extentsHint for {label} has an empty {purpose} box (+-3.4e38). Houdini draws it as a huge "
                                 "box. Press Recompute: an empty purpose gets the union of the others."))
        if self.unmanaged:
            if self.keep_unmanaged:
                out.append(("warning", f"Keeping {len(self.unmanaged)} opinions the assembler doesn't manage."))
            else:
                out.append(("ok", f"Dropping {len(self.unmanaged)} opinions the assembler doesn't manage."))
                if any(u.key == "xformOpOrder" for u in self.unmanaged):
                    out.append(("warning", "Dropping the root's xformOpOrder. Placements that only set xformOp values "
                                           "(as Houdini's transform edits do) rely on it, and would silently stop moving "
                                           "this asset. Keep it unless every placement writes its own xformOpOrder."))
        if compose and not any(l == "error" for l, _ in out):
            try:
                stage, _layer = self.compose()
                errs = stage.GetCompositionErrors()
                for e in errs[:5]:
                    out.append(("error", "Composition: " + str(e).strip()))
                if self.skipped:
                    out.append(("warning", f"{len(self.skipped)} kept opinions had nowhere to go and are left out: "
                                           + ", ".join(u.label() for u in self.skipped[:3])))
                if not errs:
                    out.append(("ok", f"Composes: {len(used)} data files, "
                                      f"{sum(len(v) for v in self.variant_sets().values())} variants, no composition errors."))
            except Exception as ex:
                out.append(("error", f"Could not compose: {ex}"))
        if not any(l in ("error", "warning") for l, _ in out):
            out.insert(0, ("ok", "All checks pass."))
        return out
