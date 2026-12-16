"""What a USD file uses, and what uses it. No GUI: inspector.py draws it.

An edge is one way a layer brings in another file:
  sublayer   the layer's subLayers
  reference  a prim's references, in any list-op position, inside variants too
  payload    a prim's payloads
  asset      an asset-valued attribute, such as a texture's inputs:file (default and time samples)
Every edge also says where it is authored (the prim, the variant, or the attribute), so
"env-column.usda uses env-column_geo.usda" comes with "on /Root, as a reference".

Files are named by what the project layout says they are, using the same registry as the composer:
  entity      a file in assets/, sets/ or shots/
  front door  <fragments folder>/<type>/<name>/<name>_<type>.usd*, when data files sit beside it
              (<name>_<type>_*.usd*): it composes them, as a geo fragment's front door does
  fragment    the same file with no data files beside it: a single-file fragment, where the file IS the
              fragment's data (a material, a node graph, a binding, a light rig...). Nothing to assemble.
  data        any other layer in a fragment folder, such as a geo payload file
  texture     an image file
  external    anything outside the content folder
A file that doesn't exist on disk is marked missing, whatever it would have been.

"Used by" needs every layer in the project read once. Graph.build_index() does that and remembers
each file's modification time, so a refresh only re-reads what changed.
"""
import glob
import os
import re
from dataclasses import dataclass, field

from pxr import Sdf, Usd, UsdShade

LAYER_EXT = (".usda", ".usdc", ".usd")
IMAGE_EXT = (".exr", ".tx", ".rat", ".tex", ".png", ".jpg", ".jpeg", ".tif", ".tiff", ".hdr", ".tga", ".bmp")
ARCS = ("sublayer", "reference", "payload", "asset")
PATTERN = re.compile(r"<UDIM>|<UVTILE>|<udim>|%\(UDIM\)d|\$F\d?|#+")
TIER_FOLDERS = {"assets": "asset", "sets": "set", "shots": "shot"}


def has_data_files(folder, name, ftype):
    """Does a fragment folder hold data files (<name>_<type>_*.usd*) for a front door to compose?
    Without any, <name>_<type>.usd* is a single-file fragment: the file is the data."""
    prefix = f"{name}_{ftype}_"
    try:
        return any(f.startswith(prefix) and f.lower().endswith(LAYER_EXT) for f in os.listdir(folder))
    except OSError:
        return False


def single_file(folder, name, ftype):
    """The path of a single-file fragment's one file, or None if the fragment is assembled (or empty)."""
    if has_data_files(folder, name, ftype):
        return None
    for ext in LAYER_EXT:
        p = os.path.join(folder, f"{name}_{ftype}{ext}")
        if os.path.exists(p):
            return p
    return None


def key(path):
    """Comparable form of a path: absolute, normalised, case-folded on Windows."""
    return os.path.normcase(os.path.normpath(os.path.abspath(path)))


@dataclass(frozen=True)
class Edge:
    src: str          # key of the file holding the arc
    dst: str          # key of the file it brings in
    arc: str          # one of ARCS
    site: str         # where it's authored: "" for a sublayer, a prim path (with {variant}) or an attribute path
    written: str      # the path as authored in the layer


@dataclass
class Node:
    path: str                     # as found on disk (or as resolved, if missing)
    kind: str                     # entity | front door | fragment | data | texture | external | file
    type: str = ""                # asset/set/shot for entities, the fragment type for fragment files
    fragment: str = ""            # the fragment's name, for fragment files
    exists: bool = True
    pattern: bool = False         # a UDIM or frame pattern: exists means at least one file matches
    info: dict = field(default_factory=dict)   # customLayerData, defaultPrim, size, ...
    error: str = ""               # the layer could not be read
    unsaved: bool = False         # read from an editor's unsaved version, not the file on disk

    @property
    def name(self):
        return os.path.basename(self.path)

    @property
    def label(self):
        """Short kind description: "asset", "geo fragment", "geo data", "texture"."""
        if self.kind == "entity":
            return self.type
        if self.kind == "front door":
            return f"{self.type} front door"
        if self.kind == "fragment":
            return f"{self.type} fragment"
        if self.kind == "data":
            return f"{self.type} data"
        if self.kind == "texture" and self.type:
            return f"{self.type} texture"
        return self.kind


def _list_items(list_op):
    """Every item a list op adds, in whichever position (explicit, prepended, appended, added)."""
    out = []
    for items in (list_op.explicitItems, list_op.prependedItems, list_op.appendedItems, list_op.addedItems):
        out.extend(items)
    return out


def _asset_values(value):
    if isinstance(value, Sdf.AssetPath):
        return [value.path] if value.path else []
    try:
        return [v.path for v in value if v.path]
    except TypeError:
        return []


def read_arcs(layer):
    """[(arc, site, written path)] for every external file layer brings in."""
    out = [("sublayer", "", p) for p in layer.subLayerPaths]

    def visit(path):
        spec = layer.GetObjectAtPath(path)
        if isinstance(spec, Sdf.VariantSpec):     # arcs written on a variant itself, as a look's front door does
            spec = spec.primSpec
        if isinstance(spec, Sdf.PrimSpec):
            for arc, list_op in (("reference", spec.referenceList), ("payload", spec.payloadList)):
                for item in _list_items(list_op):
                    if item.assetPath:
                        out.append((arc, str(path), item.assetPath))
        elif isinstance(spec, Sdf.AttributeSpec) and spec.typeName in (Sdf.ValueTypeNames.Asset,
                                                                      Sdf.ValueTypeNames.AssetArray):
            values = [spec.default] if spec.default is not None else []
            values += [layer.QueryTimeSample(path, t) for t in layer.ListTimeSamplesForPath(path)]
            seen = set()
            for v in values:
                for p in _asset_values(v):
                    if p not in seen:
                        seen.add(p)
                        out.append(("asset", str(path), p))

    layer.Traverse(Sdf.Path.absoluteRootPath, visit)
    return out


def resolve(written, layer_path):
    """Absolute path of an authored asset path, relative to the layer that holds it. None if it can't be
    resolved without an asset resolver (a URI, a variable, a search-path lookup we don't do)."""
    if not written or "://" in written or written.startswith(("$", "@")):
        return None
    if os.path.isabs(written) or re.match(r"^[A-Za-z]:[\\/]", written):
        return os.path.normpath(written)
    return os.path.normpath(os.path.join(os.path.dirname(layer_path), written))


class Graph:
    """Nodes and edges between files, read on demand. project is an entity_model.Project, or None for
    files outside a project (then only "uses" works and files are named by extension)."""

    def __init__(self, project=None):
        self.project = project
        self.nodes = {}               # key -> Node
        self._uses = {}               # key -> (mtime, [Edge])
        self._users = None            # key -> [Edge], from build_index
        self._read_at = {}            # key -> modification time when the layer was last read
        self._overrides = {}          # key -> layer standing in for the file (an editor's unsaved version)
        self.index_errors = []        # (path, message) for layers the index could not read

    # ------------------------------------------------------------------ nodes
    def node(self, path):
        k = key(path)
        n = self.nodes.get(k)
        if n is None:
            n = self.nodes[k] = self._classify(os.path.normpath(os.path.abspath(path)))
        return n

    def _classify(self, path):
        pattern = bool(PATTERN.search(os.path.basename(path)))
        if pattern:
            glob_pat = PATTERN.sub("*", path)
            matches = sorted(glob.glob(glob_pat))
            exists = bool(matches)
        else:
            matches, exists = [], os.path.exists(path)
        ext = os.path.splitext(path)[1].lower()
        n = Node(path, "texture" if ext in IMAGE_EXT else "file", exists=exists, pattern=pattern)
        if pattern:
            n.info["matching files"] = len(matches)
        p = self.project
        if p:
            rel = os.path.relpath(path, p.root).replace(os.sep, "/") if _inside(path, p.root) else None
            parts = rel.split("/") if rel else []
            if rel is None:
                n.kind = "external" if n.kind == "file" else n.kind
            elif parts[0] in TIER_FOLDERS and ext in LAYER_EXT:
                n.kind, n.type = "entity", TIER_FOLDERS[parts[0]]
            elif parts[0] == p.fragments_dir and len(parts) >= 4:
                n.type, n.fragment = parts[1], parts[2]
                stem = os.path.splitext(parts[-1])[0]
                if n.kind != "texture" and ext in LAYER_EXT:
                    if len(parts) == 4 and stem == f"{n.fragment}_{n.type}":
                        n.kind = "front door" if has_data_files(os.path.dirname(path), n.fragment, n.type) \
                            else "fragment"
                    else:
                        n.kind = "data"
        if ext in LAYER_EXT and exists:
            try:
                st = os.stat(path)
                n.info["size"] = st.st_size
                n.info["modified"] = st.st_mtime
            except OSError:
                pass
        elif exists and not pattern:
            try:
                n.info["size"] = os.path.getsize(path)
            except OSError:
                pass
        return n

    def is_layer(self, path):
        return os.path.splitext(path)[1].lower() in LAYER_EXT

    # ------------------------------------------------------------------ edges
    def set_override(self, path, layer, unsaved=True):
        """Read path's arcs from layer instead of the file: an editor's version, saved or not. The file
        need not exist yet. clear_override() goes back to the disk."""
        k = key(path)
        self._overrides[k] = layer
        n = self.node(path)
        n.exists, n.error, n.unsaved = True, "", unsaved

    def clear_override(self, path):
        k = key(path)
        if self._overrides.pop(k, None) is not None and k in self.nodes:
            n = self.nodes[k]
            n.unsaved = False
            n.exists = os.path.exists(n.path)

    def invalidate(self, path):
        """path changed on disk (an editor saved it): read it again, and rebuild "used by" on next use."""
        k = key(path)
        self.nodes.pop(k, None)
        self._uses.pop(k, None)
        self._users = None

    def _override_edges(self, k, n):
        layer = self._overrides[k]
        n.info.update(_layer_info(layer))
        edges = []
        for arc, site, written in read_arcs(layer):
            target = resolve(written, n.path) or os.path.join(os.path.dirname(n.path), "<unresolved>", written)
            self.node(target)
            edges.append(Edge(k, key(target), arc, site, written))
        return edges

    def uses(self, path):
        """Direct edges out of path (an empty list for files that aren't layers or can't be read)."""
        k = key(path)
        n = self.node(path)
        if k in self._overrides:
            return self._override_edges(k, n)
        if not self.is_layer(path) or not n.exists or n.pattern:
            return []
        mtime = n.info.get("modified")
        cached = self._uses.get(k)
        if cached and cached[0] == mtime:
            return cached[1]
        edges = []
        try:
            layer = Sdf.Layer.FindOrOpen(n.path)
            if layer is None:
                raise RuntimeError("USD could not open the file")
            if k in self._read_at and self._read_at[k] != mtime:
                layer.Reload()                         # changed on disk since USD last read it
            self._read_at[k] = mtime
            n.info.update(_layer_info(layer))
            n.error = ""
            for arc, site, written in read_arcs(layer):
                target = resolve(written, n.path)
                if target is None:
                    target = os.path.join(os.path.dirname(n.path), "<unresolved>", written)
                self.node(target)
                edges.append(Edge(k, key(target), arc, site, written))
        except Exception as ex:                        # a broken or too-new file is information, not a crash
            n.error = str(ex).strip().splitlines()[-1] if str(ex).strip() else type(ex).__name__
        self._uses[k] = (mtime, edges)
        return edges

    def build_index(self, progress=None):
        """Read every layer under the content folder, for users(). progress(i, total, path) is called per file."""
        if not self.project:
            self._users = {}
            return
        files = []
        for d, dirs, names in os.walk(self.project.root):
            dirs[:] = [x for x in dirs if not x.startswith(".") and x != "__pycache__"]
            files += [os.path.join(d, f) for f in names if f.lower().endswith(LAYER_EXT)]
        users = {}
        self.index_errors = []
        for i, f in enumerate(sorted(files)):
            if progress:
                progress(i, len(files), f)
            n = self.node(f)
            n.exists = os.path.exists(f)
            try:
                n.info["modified"] = os.stat(f).st_mtime
            except OSError:
                pass
            for e in self.uses(f):
                users.setdefault(e.dst, []).append(e)
            if n.error:
                self.index_errors.append((f, n.error))
        self._users = users

    def refresh(self):
        """Forget what was read. Layers changed on disk are read again on next use; the rest come from
        USD's layer registry, so a refresh is cheap."""
        was_indexed = self.indexed
        self.nodes.clear()
        self._uses.clear()
        self._users = None
        return was_indexed

    @property
    def indexed(self):
        return self._users is not None

    def users(self, path):
        """Direct edges into path, from any layer in the project. Needs build_index()."""
        if self._users is None:
            self.build_index()
        return self._users.get(key(path), [])

    # ------------------------------------------------------------------ walks
    def walk(self, root, direction="down", depth=None, skip_kinds=()):
        """Nodes and edges reachable from root. direction is "down" (uses) or "up" (used by).
        Returns ({key: distance}, [Edge]). A node whose kind is in skip_kinds is left out with its edges."""
        step = self.uses if direction == "down" else self.users
        far = {key(root): 0}
        edges, todo = [], [root]
        seen_edges = set()
        while todo:
            nxt = []
            for path in todo:
                d = far[key(path)]
                if depth is not None and d >= depth:
                    continue
                for e in step(path):
                    other = e.dst if direction == "down" else e.src
                    if self.nodes[other].kind in skip_kinds:
                        continue
                    if e not in seen_edges:
                        seen_edges.add(e)
                        edges.append(e)
                    if other not in far:
                        far[other] = d + 1
                        nxt.append(self.nodes[other].path)
            todo = nxt
        return far, edges

    def problems(self, root):
        """Missing files and unreadable layers below root: [(level, message)]."""
        far, edges = self.walk(root)
        out = []
        for k in far:
            n = self.nodes[k]
            if not n.exists:
                by = sorted({self.nodes[e.src].name for e in edges if e.dst == k})
                out.append(("error", f"{n.name} is missing (used by {', '.join(by)})"))
            elif n.error:
                out.append(("error", f"{n.name} could not be read: {n.error}"))
        return out


def _inside(path, root):
    try:
        return os.path.commonpath([os.path.normcase(path), os.path.normcase(root)]) == os.path.normcase(root)
    except ValueError:                          # different drives
        return False


def _layer_info(layer):
    info = {}
    if layer.defaultPrim:
        info["defaultPrim"] = layer.defaultPrim
        prim = layer.GetPrimAtPath("/" + layer.defaultPrim)
        if prim:
            if prim.typeName:
                info["root type"] = prim.typeName
            if prim.kind:
                info["kind"] = prim.kind
    for k, v in dict(layer.customLayerData).items():
        info[k] = v
    return info


# ---------------------------------------------------------------------------------------- prims
def _arc_name(arc_type):
    """Pcp.ArcTypeReference -> "reference"."""
    name = str(arc_type).split(".")[-1]
    for prefix in ("PcpArcType", "ArcType"):
        if name.startswith(prefix):
            name = name[len(prefix):]
    return name.lower()


def prim_arcs(prim):
    """The composition arcs of a prim, strongest first: [dict(arc, layer, target, introduced_in, at, ...)]."""
    out = []
    for a in Usd.PrimCompositionQuery(prim).GetCompositionArcs():
        node = a.GetTargetNode()
        arc = _arc_name(a.GetArcType())
        stack = node.layerStack
        target_layer = stack.identifier.rootLayer if stack else None
        intro_layer = a.GetIntroducingLayer()
        out.append({
            "arc": arc,
            "layer": target_layer.realPath if target_layer else "",
            "target": str(node.path),
            "introduced_in": intro_layer.realPath if intro_layer else "",
            "at": str(a.GetIntroducingPrimPath()) if intro_layer else "",
            "implicit": a.IsImplicit(),
            "ancestral": a.IsAncestral(),
            "has_specs": a.HasSpecs(),
        })
    return out


def prim_stack(prim):
    """Every spec contributing to prim, strongest first: [(layer real path, spec path)]."""
    return [(s.layer.realPath or s.layer.identifier, str(s.path)) for s in prim.GetPrimStack()]


def bound_material(prim):
    """(material path, binding relationship path) for prim, or ("", "")."""
    try:
        mat, rel = UsdShade.MaterialBindingAPI(prim).ComputeBoundMaterial()
    except Exception:
        return "", ""
    if not mat:
        return "", ""
    return str(mat.GetPath()), (str(rel.GetPath()) if rel else "")
