"""The inspector: the right-hand column, about whatever is picked in the stage.

  composing    the checks, as Save would write the file, and the files it brings in
  a file       (the Graph or Source view, or nothing picked) what it is, its publish record, what it
               uses and what uses it, each with where the arc is authored
  a prim       (the Scene or Viewport view) type, kind, material, its variant sets (for looking only),
               and its opinions: every layer with something to say about it, strongest first, each with
               the Houdini icon of the arc that brought that layer in

It never writes. A double-click on any file opens it in the workbench.
"""
import datetime
import os
import subprocess
import sys

from PySide6.QtCore import QRect, QSize, Qt, QUrl, Signal
from PySide6.QtGui import QColor, QDesktopServices, QFont, QFontMetrics, QIcon, QPixmap
from PySide6.QtWidgets import (QAbstractItemView, QApplication, QComboBox, QFormLayout, QFrame, QHBoxLayout,
                               QLabel, QListWidget, QListWidgetItem, QPushButton, QScrollArea, QStyle,
                               QStyledItemDelegate, QVBoxLayout, QWidget)

from pxr import Usd

import theme
from dependency_model import LAYER_EXT, bound_material, prim_arcs, prim_stack

PREVIEW_MARKS = (".entity-composer-preview-", ".fragment-assembler-preview-")
TIER_COLOUR, TYPE_COLOUR = theme.TIER_COLOUR, theme.TYPE_COLOUR
ERROR = theme.DANGER


def colour_of(node):
    if node is None:
        return theme.FG3
    if node.kind == "entity":
        return TIER_COLOUR.get(node.type, theme.FG3)
    if node.kind == "texture":
        return theme.TEXTURE_COLOUR
    return theme.FG2


def icon_of(node):
    """The icon for a file: its tier's square for an entity, its fragment type's Houdini icon otherwise."""
    if node is None:
        return theme.houdini_icon("COMMON__usd")
    if node.kind == "entity":
        return theme.dot_icon(colour_of(node), square=True)
    if node.type in theme.FRAGMENT_ICON and node.kind in ("front door", "fragment", "data"):
        return theme.houdini_icon(theme.FRAGMENT_ICON[node.type])
    if node.kind == "texture":
        return theme.houdini_icon("SCENEGRAPH__primtype__shader")
    return theme.houdini_icon("COMMON__usd")


def plural(n, word):
    return f"{n} {word}" + ("" if n == 1 else "s")


def human_size(n):
    n = float(n)
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return f"{n:.0f} {unit}" if unit == "B" else f"{n:.1f} {unit}"
        n /= 1024


def when(t):
    try:
        return datetime.datetime.fromtimestamp(float(t)).strftime("%Y-%m-%d %H:%M")
    except (TypeError, ValueError, OSError):
        return str(t)


def show_in_explorer(path):
    if sys.platform == "win32":
        if os.path.exists(path):
            subprocess.Popen(["explorer", "/select,", os.path.normpath(path)])
        else:
            subprocess.Popen(["explorer", os.path.normpath(os.path.dirname(path))])
    else:
        QDesktopServices.openUrl(QUrl.fromLocalFile(os.path.dirname(path)))


# ---------------------------------------------------------------------------------------- rows
TITLE, META, RIGHT, TARGET = Qt.UserRole + 1, Qt.UserRole + 2, Qt.UserRole + 3, Qt.UserRole


class RowDelegate(QStyledItemDelegate):
    """Two-line rows: an icon, a title, a faint monospaced line under it, and a note on the right."""
    H = 40

    def paint(self, p, option, index):
        r = option.rect
        if option.state & QStyle.State_Selected:
            p.fillRect(r, QColor(theme.BG4))
        elif option.state & QStyle.State_MouseOver:
            p.fillRect(r, QColor(theme.BG3))
        icon = index.data(Qt.DecorationRole)
        x = r.x() + 8
        if isinstance(icon, QIcon):
            icon.paint(p, x, r.y() + (self.H - 16) // 2, 16, 16)
        elif isinstance(icon, QPixmap):
            p.drawPixmap(x, r.y() + (self.H - 6) // 2, icon)
        x += 26
        right = index.data(RIGHT) or ""
        f = QFont(option.font)
        f.setPixelSize(10)
        fm_small = QFontMetrics(f)
        rw = fm_small.horizontalAdvance(right) + 10 if right else 0
        f2 = QFont(option.font)
        f2.setPixelSize(12)
        p.setFont(f2)
        colour = index.data(Qt.ForegroundRole)
        p.setPen(colour.color() if hasattr(colour, "color") else QColor(theme.FG1))
        w = r.width() - (x - r.x()) - rw - 8
        p.drawText(QRect(x, r.y() + 4, w, 18), Qt.AlignLeft | Qt.AlignVCenter,
                   QFontMetrics(f2).elidedText(index.data(TITLE) or "", Qt.ElideMiddle, w))
        mono = theme.mono_font(10)
        p.setFont(mono)
        p.setPen(QColor(theme.FG3))
        p.drawText(QRect(x, r.y() + 21, w, 15), Qt.AlignLeft | Qt.AlignVCenter,
                   QFontMetrics(mono).elidedText(index.data(META) or "", Qt.ElideMiddle, w))
        if right:
            p.setFont(f)
            p.setPen(QColor(theme.FG2))
            p.drawText(QRect(r.right() - rw, r.y(), rw - 4, self.H), Qt.AlignRight | Qt.AlignVCenter, right)

    def sizeHint(self, option, index):
        return QSize(200, self.H)


class RowList(QListWidget):
    def __init__(self, open_fn):
        super().__init__(objectName="rows")
        self.setItemDelegate(RowDelegate(self))
        self.setMouseTracking(True)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setSelectionMode(QAbstractItemView.SingleSelection)
        self.itemDoubleClicked.connect(lambda it: it.data(TARGET) and open_fn(it.data(TARGET)))

    def add(self, icon, title, meta="", right="", target=None, tip="", colour=None):
        it = QListWidgetItem()
        it.setData(Qt.DecorationRole, icon)
        it.setData(TITLE, title)
        it.setData(META, meta)
        it.setData(RIGHT, right)
        it.setData(TARGET, target)
        if colour:
            it.setForeground(QColor(colour))
        it.setToolTip(tip or (target or ""))
        self.addItem(it)
        self.setFixedHeight(self.count() * RowDelegate.H + 4)
        return it


# ---------------------------------------------------------------------------------------- inspector
class Inspector(QWidget):
    """openRequested(path): open a file in the workbench. variantChosen(prim, set, value): show another variant
    (in the session layer). showChecks(): the stage should switch to the editor's view."""

    openRequested = Signal(str)
    variantChosen = Signal(str, str, str)

    def __init__(self):
        super().__init__(objectName="inspector")
        self.setAttribute(Qt.WA_StyledBackground, True)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        outer.addWidget(self.scroll)
        self.body = None
        self.empty("Open a file from the project.")

    # ------------------------------------------------------------------ building blocks
    def _start(self):
        body = QWidget(objectName="inspectorBody")
        body.setAttribute(Qt.WA_StyledBackground, True)
        lay = QVBoxLayout(body)
        lay.setContentsMargins(16, 14, 16, 16)
        lay.setSpacing(6)
        self.scroll.setWidget(body)
        self.body, self.lay = body, lay
        return lay

    def _end(self):
        self.lay.addStretch(1)

    def _header(self, title, line="", status=None, actions=()):
        t = QLabel(title, objectName="inspectorTitle", wordWrap=True)
        t.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.lay.addWidget(t)
        row = QHBoxLayout()
        row.setSpacing(6)
        if status:
            row.addWidget(theme.status_chip(status))
        if line:
            lab = QLabel(line, objectName="subtitle", wordWrap=True)
            row.addWidget(lab, 1)
        else:
            row.addStretch(1)
        self.lay.addLayout(row)
        if actions:
            a = QHBoxLayout()
            a.setSpacing(4)
            for text, fn, primary in actions:
                b = QPushButton(text, objectName="link" if primary else "ghost")
                b.clicked.connect(fn)
                a.addWidget(b)
            a.addStretch()
            self.lay.addLayout(a)

    def _section(self, text, note=""):
        self.lay.addSpacing(8)
        h = QHBoxLayout()
        h.addWidget(QLabel(text, objectName="inspectorSection"))
        if note:
            h.addStretch()
            h.addWidget(QLabel(note, objectName="hint"))
        self.lay.addLayout(h)

    def _facts(self, rows):
        form = QFormLayout()
        form.setHorizontalSpacing(14)
        form.setVerticalSpacing(3)
        form.setLabelAlignment(Qt.AlignLeft)
        for k, val in rows:
            lab = QLabel(k, objectName="hint")
            v = QLabel(str(val), wordWrap=True)
            v.setTextInteractionFlags(Qt.TextSelectableByMouse)
            form.addRow(lab, v)
        self.lay.addLayout(form)

    def _check(self, level, message):
        """One check: a coloured mark and the message, wrapped."""
        sym, colour = theme.LEVEL[level]
        row = QHBoxLayout()
        row.setSpacing(8)
        mark = QLabel(sym)
        mark.setStyleSheet(f"color: {colour}; font-weight: 700;")
        mark.setFixedWidth(12)
        mark.setAlignment(Qt.AlignTop | Qt.AlignHCenter)
        row.addWidget(mark)
        text = QLabel(message, wordWrap=True)
        text.setTextInteractionFlags(Qt.TextSelectableByMouse)
        if level == "error":
            text.setStyleSheet(f"color: {theme.FG};")
        row.addWidget(text, 1)
        self.lay.addLayout(row)

    def _hint(self, text):
        self.lay.addWidget(QLabel(text, objectName="hint", wordWrap=True))

    # ------------------------------------------------------------------ pages
    def empty(self, text):
        self._start()
        self._hint(text)
        self._end()

    def show_checks(self, doc, below, facts):
        """The checks of an editor's document, as Save would write it, and the files it brings in."""
        self._start()
        checks = doc.checks()
        e = sum(1 for lvl, _ in checks if lvl == "error")
        w = sum(1 for lvl, _ in checks if lvl == "warning")
        state = ("Ready to save" if doc.dirty else "Saved") if not e else f"{plural(e, 'error')} to fix before saving"
        self._header("Checks", state + (f" · {plural(w, 'warning')}" if w else ""))
        self._section("As Save would write it")
        for level, message in checks:
            self._check(level, message)
        if not checks:
            self._hint("Nothing to report.")
        self._section("Files it brings in")
        for level, message in below:
            self._check(level, message)
        if not below:
            self._check("ok", "Every file it uses, all the way down, exists and can be read.")
        if facts:
            self._section("Composed")
            self._facts(facts)
        self._end()

    def show_file(self, graph, path, current=False, unsaved=False):
        """A file: what it is, its publish record, what it uses and what uses it."""
        n = graph.node(path)
        uses = graph.uses(path)
        users = graph.users(path) if graph.indexed else None
        self._start()
        bits = [n.label]
        ext = os.path.splitext(path)[1].lstrip(".")
        if ext:
            bits.append(ext)
        if "size" in n.info:
            bits.append(human_size(n.info["size"]))
        if users is not None and len({e.src for e in users}) > 1:
            bits.append(f"used by {len({e.src for e in users})}")
        if unsaved:
            bits.append("unsaved changes")
        actions = []
        if not current and n.exists:
            actions.append(("Open", lambda: self.openRequested.emit(path), True))
        actions.append(("Show in Explorer", lambda: show_in_explorer(path), False))
        actions.append(("Copy path", lambda: QApplication.clipboard().setText(path), False))
        self._header(n.name, " · ".join(bits), n.info.get("status") or None, actions)
        if not n.exists:
            self._hint(f"<span style='color:{theme.DANGER}'>Missing on disk: {path}</span>")
        if n.error:
            self._hint(f"<span style='color:{theme.DANGER}'>Could not be read: {n.error}</span>")
        rec = []
        for k, label in (("artist", "artist"), ("comment", "comment"), ("export_datetime_unix", "published"),
                         ("hip_file", "workfile"), ("rop_path", "ROP"), ("fragment_source", "source"),
                         ("fragment_base", "base set"), ("defaultPrim", "default prim"), ("kind", "kind"),
                         ("modified", "modified")):
            v = n.info.get(k)
            if v not in (None, ""):
                rec.append((label, when(v) if k in ("export_datetime_unix", "modified") else v))
        if rec:
            self._section("Publish record" if n.info.get("artist") else "About")
            self._facts(rec)
        if graph.is_layer(path):
            self._section("Uses", plural(len({e.dst for e in uses}), "file"))
            self._edges(graph, uses, "dst")
        self._section("Used by", plural(len({e.src for e in users}), "file") if users is not None else "")
        if users is None:
            self._hint("Switch the graph to <i>What uses it</i> to search the project.")
        else:
            self._edges(graph, users, "src")
        self._end()

    def _edges(self, graph, edges, end):
        if not edges:
            self._hint("Nothing.")
            return
        from graphview import arc_sample
        by = {}
        for e in edges:
            by.setdefault((getattr(e, end), e.arc), []).append(e)
        lst = RowList(self.openRequested.emit)
        for (k, arc), es in sorted(by.items(), key=lambda kv: (theme.ARC_ORDER.index(kv[0][1])
                                                                if kv[0][1] in theme.ARC_ORDER else 9,
                                                                graph.nodes[kv[0][0]].name)):
            other = graph.nodes[k]
            sites = sorted({e.site or "(layer)" for e in es})
            meta = sites[0] + (f"  +{len(sites) - 1}" if len(sites) > 1 else "")
            bad = not other.exists or other.error
            lst.add(arc_sample(arc, 22), other.name, meta, theme.ARC_LABEL.get(arc, arc), other.path,
                    other.path + "\n" + "\n".join(sites[:10]), theme.DANGER if bad else None)
        self.lay.addWidget(lst)

    def show_prim(self, stage, path, real_layer, root_dir=""):
        """A prim: what it is, its variant sets, and every layer with an opinion on it."""
        prim = stage.GetPrimAtPath(path) if stage and path else None
        self._start()
        if not prim:
            self._hint("Pick a prim in the tree or in the viewport.")
            self._end()
            return
        kind = Usd.ModelAPI(prim).GetKind()
        bits = [prim.GetTypeName() or "typeless"]
        if kind:
            bits.append(kind)
        if prim.IsInstance():
            bits.append("instance")
        if prim.IsInstanceProxy():
            bits.append("inside an instance")
        if not prim.IsActive():
            bits.append("deactivated")
        self._header(prim.GetName() or "/", " · ".join(bits))
        mono = QLabel(str(prim.GetPath()), objectName="mono", wordWrap=True)
        mono.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.lay.addWidget(mono)
        facts = []
        mat, rel = bound_material(prim)
        if mat:
            facts.append(("material", mat))
        purpose = prim.GetAttribute("purpose")
        if purpose and purpose.HasAuthoredValue():
            facts.append(("purpose", purpose.Get()))
        if facts:
            self._section("About")
            self._facts(facts)
        vsets = prim.GetVariantSets()
        if vsets.GetNames():
            self._section("Variants", "for looking only")
            form = QFormLayout()
            form.setHorizontalSpacing(14)
            for name in vsets.GetNames():
                vs = vsets.GetVariantSet(name)
                combo = QComboBox()
                combo.addItems(vs.GetVariantNames())
                combo.setCurrentText(vs.GetVariantSelection())
                combo.currentTextChanged.connect(lambda value, n=name: self.variantChosen.emit(path, n, value))
                form.addRow(QLabel(name, objectName="hint"), combo)
            self.lay.addLayout(form)

        def short(p):
            if root_dir and p and not os.path.relpath(p, root_dir).startswith(".."):
                return os.path.relpath(p, root_dir).replace(os.sep, "/")
            return os.path.basename(p or "")
        arcs = prim_arcs(prim)
        opinions = [a for a in arcs if a["has_specs"]]
        self._section("Opinions", "strongest first")
        lst = RowList(self.openRequested.emit)
        for a in opinions:
            layer = real_layer(a["layer"])
            icon = theme.houdini_icon(theme.ARC_ICON.get(a["arc"], "COMMON__usd"))
            intro = real_layer(a["introduced_in"])
            how = a["arc"] + (" (from parent)" if a["ancestral"] else "") + (" (implied)" if a["implicit"] else "")
            meta = a["target"] + (f"   via {os.path.basename(intro)}" if intro and a["arc"] != "root" else "")
            lst.add(icon, os.path.basename(layer), meta, how, layer, short(layer))
        if opinions:
            self.lay.addWidget(lst)
        else:
            self._hint("No layer has an opinion here; the prim exists because a child does.")
        quiet = [a for a in arcs if not a["has_specs"]]
        if quiet:
            self._section("Arcs with nothing to say here", str(len(quiet)))
            lst2 = RowList(self.openRequested.emit)
            for a in quiet:
                layer = real_layer(a["layer"])
                lst2.add(theme.houdini_icon(theme.ARC_ICON.get(a["arc"], "COMMON__usd")), os.path.basename(layer),
                         a["target"], a["arc"], layer, short(layer), theme.FG3)
            self.lay.addWidget(lst2)
        stack = prim_stack(prim)
        self._hint(f"{plural(len(stack), 'spec')} in {plural(len({real_layer(l) for l, _ in stack}), 'file')}.")
        self._end()


def is_crate(path):
    """True for a binary (crate) layer: any .usdc, and a .usd that holds crate data."""
    ext = os.path.splitext(path)[1].lower()
    if ext == ".usdc":
        return True
    if ext == ".usd":
        try:
            with open(path, "rb") as f:
                return f.read(8) == b"PXR-USDC"
        except OSError:
            return False
    return False


def layer_text(path, size=0):
    """(text, note) for the Source view of a file on disk."""
    from pxr import Sdf
    if os.path.splitext(path)[1].lower() not in LAYER_EXT:
        return "", "Not a USD layer."
    if path.lower().endswith(".usdc") and size > 20 * 1024 * 1024:
        return "", f"A {human_size(size)} binary file; too big to show as text."
    try:
        if path.lower().endswith(".usda"):
            with open(path, encoding="utf-8", errors="replace") as f:
                text = f.read()
            note = ""
        else:
            text = Sdf.Layer.FindOrOpen(path).ExportToString()
            note = "A binary layer, shown converted to text."
    except Exception as ex:
        return "", f"Could not read the file: {ex}"
    limit = 4_000_000
    if len(text) > limit:
        note = (note + " " if note else "") + f"Cut off: the text is {len(text) // 1_000_000} MB long."
        text = text[:limit]
    return text, note or "Ctrl+click an @asset path@ to open that file."
