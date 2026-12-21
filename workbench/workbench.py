"""The workbench: one window for composing entities, assembling fragment front doors and inspecting
any USD file. It reads left to right:

  project    the content folder: assets, sets, shots and fragments, as they are on disk
  stage      the open file, seen one way at a time: Compose (or Assemble), Graph, Scene (with the
             viewport), Source. The header names the file, goes back and forward, holds Save and Revert.
  inspector  whatever is picked on the stage: the checks while composing, a file in the graph, a prim
             in the scene

One file is open at a time, like a browser: opening another replaces it (asking first if it has unsaved
changes), and back and forward walk the files you've opened. Tabs can be turned on in the ⋯ menu.

Every view shows an editor's unsaved version, composed in memory. Right-click entries in Explorer hand
their file to the window that's already open instead of starting another.

    entity_composer.py <file>               open a file (its kind picks the editor)
    entity_composer.py --new <folder>       a new entity in assets/..., sets/ or shots/...
    entity_composer.py --assemble <folder>  a fragment's front door, in <fragments folder>/<type>/<name>/
    entity_composer.py --inspect <file>     open a file on its graph
"""
import getpass
import json
import os
import sys
import traceback

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import conda_env  # noqa: F401,E402  (before PySide6 and pxr)

from PySide6.QtCore import QEvent, QSettings, Qt, QTimer, Signal  # noqa: E402
from PySide6.QtCore import QUrl  # noqa: E402
from PySide6.QtGui import QColor, QDesktopServices, QFont, QKeySequence, QShortcut  # noqa: E402
from PySide6.QtNetwork import QLocalServer, QLocalSocket  # noqa: E402
from PySide6.QtWidgets import (  # noqa: E402
    QApplication, QCheckBox, QDialog, QDialogButtonBox, QFileDialog, QFormLayout, QHBoxLayout,
    QHeaderView, QLabel, QLineEdit, QListWidget, QSpinBox,
    QListWidgetItem, QMainWindow, QMenu, QMessageBox, QPushButton, QSplitter, QStackedWidget, QTabBar,
    QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget)

from pxr import Usd  # noqa: E402

import editors  # noqa: E402
import inspector  # noqa: E402
import proxy  # noqa: E402
import stage as stage_mod  # noqa: E402
import theme  # noqa: E402
from dependency_model import IMAGE_EXT, LAYER_EXT, TIER_FOLDERS, Graph, has_data_files, key  # noqa: E402
from entity_model import PROJECT_EXT, Entity, Project  # noqa: E402
from fragment_model import FrontDoor, SingleFile  # noqa: E402

APP = "Workbench"
SERVER = f"mz-workbench-{getpass.getuser()}"
def project_of(path):
    try:
        return Project.containing(path)
    except (ValueError, OSError):
        return None


# ---------------------------------------------------------------------------------------- browser
class ProjectBrowser(QWidget):
    """The project's content folder, on two tabs as C4D shares a panel between managers: Entities (assets,
    sets and shots, the things you open and compose) and Fragments (by type, the published data). Opening a
    file shows it on its tab. Emits requested(action, path), action being "open", "new" (an entity in that
    folder) or "assemble" (that fragment folder)."""

    requested = Signal(str, str)
    PATH, KIND = Qt.UserRole, Qt.UserRole + 1

    def __init__(self, graph_for):
        super().__init__()
        self.graph_for = graph_for
        self.project = None
        self.items = {}
        self.setObjectName("sidebar")
        self.setAttribute(Qt.WA_StyledBackground, True)
        v = QVBoxLayout(self)
        v.setContentsMargins(10, 10, 6, 8)
        v.setSpacing(6)
        head = QHBoxLayout()
        head.setSpacing(4)
        self.name = QLabel("No project", objectName="project")
        head.addWidget(self.name, 1)
        refresh = QPushButton("⟳", objectName="ghost")
        refresh.setToolTip("Read the project's folders again")
        refresh.clicked.connect(self.rebuild)
        opener = QPushButton("Open…", objectName="ghost")
        opener.setToolTip("Open any USD file or texture")
        opener.clicked.connect(self.choose)
        head.addWidget(refresh)
        head.addWidget(opener)
        self.menu_btn = QPushButton("⋯", objectName="ghost")
        self.menu_btn.setToolTip("Options")
        self.menu_btn.setFixedWidth(30)
        head.addWidget(self.menu_btn)
        v.addLayout(head)
        tabs = QHBoxLayout()
        tabs.setSpacing(0)
        self.tab_btns = {}
        for name, label in (("entities", "Entities"), ("fragments", "Fragments")):
            b = QPushButton(label, objectName="segment")
            b.setCheckable(True)
            b.clicked.connect(lambda _=False, n=name: self.show_tab(n))
            tabs.addWidget(b)
            self.tab_btns[name] = b
        tabs.addStretch()
        v.addLayout(tabs)
        self.goto = QPushButton("Go to file…            Ctrl+P", objectName="search")
        self.goto.setToolTip("Find any file in the project by a few letters of its name or folder")
        v.addWidget(self.goto)
        self.filter = QLineEdit(placeholderText="Filter")
        self.filter.setClearButtonEnabled(True)
        self.filter.textChanged.connect(self.apply_filter)
        v.addWidget(self.filter)
        self._settling = False                  # True while the trees are opened by code, not by a click
        self.stack = QStackedWidget()
        self.trees = {}
        for name in ("entities", "fragments"):
            t = QTreeWidget(objectName="browser")
            t.setHeaderHidden(True)
            t.setColumnCount(2)
            t.header().setStretchLastSection(False)
            t.header().setSectionResizeMode(0, QHeaderView.Stretch)
            t.header().setSectionResizeMode(1, QHeaderView.ResizeToContents)
            t.setIndentation(14)
            t.setTextElideMode(Qt.ElideMiddle)
            # One click does it: a file opens, a folder opens or closes. Opening a folder closes its siblings,
            # so the tree only ever shows the branch you're in.
            t.setExpandsOnDoubleClick(False)
            t.itemClicked.connect(lambda it, _c: self.clicked(it, toggle=True))
            t.itemActivated.connect(lambda it, _c: self.clicked(it, toggle=False))   # Enter
            t.itemExpanded.connect(self.close_siblings)
            t.setContextMenuPolicy(Qt.CustomContextMenu)
            t.customContextMenuRequested.connect(lambda pos, t=t: self.context_menu(pos, t))
            self.stack.addWidget(t)
            self.trees[name] = t
        self.entities, self.fragments = self.trees["entities"], self.trees["fragments"]
        v.addWidget(self.stack, 1)
        tab = QSettings("Myreze", "Workbench").value("browser/tab", "entities")
        self.show_tab(tab if tab in self.trees else "entities")

    @property
    def tree(self):
        """The tree on the tab that's showing."""
        return self.stack.currentWidget()

    def show_tab(self, name):
        self.stack.setCurrentWidget(self.trees[name])
        for n, b in self.tab_btns.items():
            b.setChecked(n == name)
        QSettings("Myreze", "Workbench").setValue("browser/tab", name)

    def is_section(self, it):
        """A top-level row of the Entities tab (Assets, Sets, Shots): it stays open."""
        return it.parent() is None and it.treeWidget() is self.entities

    def choose(self):
        path, _ = QFileDialog.getOpenFileName(self, "Open a USD file", self.project.root if self.project else "",
                                              "USD files (*.usda *.usdc *.usd);;Textures (*.exr);;All files (*)")
        if path:
            self.requested.emit("open", path)

    def set_project(self, project):
        if project is None or (self.project and os.path.normcase(project.root) == os.path.normcase(self.project.root)):
            return
        self.project = project
        self.rebuild()

    def status_of(self, path):
        """The pipeline status a layer carries in its metadata, or ""."""
        try:
            g = self.graph_for(path)
            g.uses(path)
            return str(g.node(path).info.get("status", "") or "")
        except Exception:
            return ""

    def rebuild(self):
        self._settling = True
        try:
            self._rebuild()
        finally:
            self._settling = False

    def _rebuild(self):
        expanded = {it.data(0, self.PATH) for it in self.items.values() if it.isExpanded()}
        for t in self.trees.values():
            t.clear()
        self.items = {}
        p = self.project
        if not p:
            return
        self.name.setText(os.path.basename(p.root))
        self.name.setToolTip(p.root)

        def add(parent, text, path, kind, colour=None, hollow=False, status=None, note="", icon=None, tree=None):
            it = QTreeWidgetItem([text, note])
            it.setData(0, self.PATH, path)
            it.setData(0, self.KIND, kind)
            it.setToolTip(0, p.rel(path) if path else "")
            it.setStatusTip(0, os.path.basename(path) if path else "")
            if icon is not None:
                it.setIcon(0, icon)
            elif colour:
                it.setIcon(0, theme.dot_icon(colour, hollow, square=True))
            if status:
                it.setIcon(1, theme.dot_icon(theme.status_colour(status)))
                it.setToolTip(1, status.replace("_", " "))
            if note:
                it.setForeground(1, QColor(theme.FG3))
            if kind == "section":
                f = it.font(0)
                f.setWeight(QFont.DemiBold)
                it.setFont(0, f)
                it.setForeground(0, QColor(theme.FG1))
                it.setText(0, text.capitalize())
            elif kind in ("tierdir", "dir"):
                it.setForeground(0, QColor(theme.FG2))
            (parent.addChild(it) if parent else (tree or self.entities).addTopLevelItem(it))
            self.items[key(path) if path else id(it)] = it
            return it

        for folder, tier in TIER_FOLDERS.items():
            d = os.path.join(p.root, folder)
            sec = add(None, folder, d, "section")
            sec.setData(0, self.KIND, "tierdir")           # a section can still take "New entity here"
            colour = theme.TIER_COLOUR.get(tier)

            def walk(parent, d):
                try:
                    names = sorted(os.listdir(d))
                except OSError:
                    return 0
                count = 0
                for n in names:
                    full = os.path.join(d, n)
                    if os.path.isdir(full) and not n.startswith((".", "_")):
                        sub = add(parent, n, full, "tierdir")
                        c = walk(sub, full)
                        sub.setText(1, str(c) if c else "")
                        sub.setForeground(1, QColor(theme.FG3))
                        count += c
                for n in names:
                    full = os.path.join(d, n)
                    if os.path.isfile(full) and n.lower().endswith(LAYER_EXT) and not n.startswith("."):
                        add(parent, os.path.splitext(n)[0], full, "entity", colour, status=self.status_of(full))
                        count += 1
                return count
            sec.setText(1, str(walk(sec, d) or ""))
            sec.setForeground(1, QColor(theme.FG3))

        fr = os.path.join(p.root, p.fragments_dir)
        for ftype in sorted(os.listdir(fr)) if os.path.isdir(fr) else []:
            td = os.path.join(fr, ftype)
            if not os.path.isdir(td):
                continue
            names = sorted(n for n in os.listdir(td) if os.path.isdir(os.path.join(td, n)))
            ticon = theme.houdini_icon(theme.FRAGMENT_ICON.get(ftype, "COMMON__usd"))
            t_item = add(None, ftype, td, "fragtype", note=str(len(names)), icon=ticon, tree=self.fragments)
            for name in names:
                fd = os.path.join(td, name)
                front = self._front_door(fd, name, ftype)
                f_item = add(t_item, name, fd, "fragfolder", status=self.status_of(front) if front else None, icon=ticon)
                self._add_files(add, f_item, fd, name, ftype, ticon)
        for it in self.items.values():
            if it.data(0, self.PATH) in expanded or self.is_section(it):
                it.setExpanded(True)
        self.apply_filter(self.filter.text())

    @staticmethod
    def _front_door(folder, name, ftype):
        for ext in LAYER_EXT:
            f = os.path.join(folder, f"{name}_{ftype}{ext}")
            if os.path.exists(f):
                return f
        return None

    def _add_files(self, add, parent, folder, name, ftype, ticon):
        try:
            names = sorted(os.listdir(folder))
        except OSError:
            return
        front = [n for n in names if os.path.splitext(n)[0] == f"{name}_{ftype}" and n.lower().endswith(LAYER_EXT)]
        prefix = f"{name}_{ftype}_"

        def short(n):                                 # env-column_geo_damaged_proxy.usdc -> damaged_proxy.usdc
            for p in (prefix, f"{name}_"):
                if n.startswith(p) and len(n) > len(p):
                    return n[len(p):]
            return n
        usd = theme.houdini_icon("COMMON__usd")
        tex = theme.houdini_icon("SCENEGRAPH__primtype__shader")
        assembled = has_data_files(folder, name, ftype)
        for n in front:
            if assembled:
                add(parent, "front door", os.path.join(folder, n), "file", note=os.path.splitext(n)[1], icon=usd)
            else:                                   # a single-file fragment: this file is the fragment
                add(parent, n, os.path.join(folder, n), "file", icon=ticon)
        parent.setData(0, self.KIND, "fragfolder" if assembled or not front else "singlefolder")
        parent.setData(0, self.PATH + 10, os.path.join(folder, front[0]) if front else None)
        for n in names:
            full = os.path.join(folder, n)
            if n in front or n.startswith("."):
                continue
            if os.path.isdir(full):
                imgs = [m for m in sorted(os.listdir(full))
                        if m.lower().endswith(IMAGE_EXT) and not m.lower().endswith(".rat")]
                sub = add(parent, n + "/", full, "dir", note=str(len(imgs)) if imgs else "")
                for m in imgs:
                    add(sub, short(m), os.path.join(full, m), "file", icon=tex)
            elif n.lower().endswith(LAYER_EXT):
                it = add(parent, short(n), full, "file", icon=ticon)
                it.setForeground(0, QColor(theme.FG2))
            elif n.lower().endswith(IMAGE_EXT) and not n.lower().endswith(".rat"):
                add(parent, short(n), full, "file", icon=tex)

    def apply_filter(self, text):
        text = text.strip().lower()

        def visit(it):
            shown = False
            for i in range(it.childCount()):
                shown |= visit(it.child(i))
            mine = not text or text in it.text(0).lower() or text in it.statusTip(0).lower()
            it.setHidden(not (mine or shown))
            if text and shown:
                it.setExpanded(True)
            return mine or shown
        for t in self.trees.values():
            for i in range(t.topLevelItemCount()):
                visit(t.topLevelItem(i))

    def select_path(self, path, follow=True):
        """Pick the item for path. With follow, the tree opens the branch path is in and closes every other
        one (the sections stay open), so a big project shows only where you are."""
        it = self.items.get(key(path))
        if it is None and os.path.basename(os.path.dirname(path)):
            it = self.items.get(key(os.path.dirname(path)))
        if it:
            t = it.treeWidget()
            self.show_tab("entities" if t is self.entities else "fragments")    # the file's own tab
            t.blockSignals(True)
            self._settling = True
            if follow and not self.filter.text().strip():
                chain, p = set(), it
                while p is not None:
                    chain.add(id(p))
                    p = p.parent()
                for other in self.items.values():
                    if other.treeWidget() is t and not self.is_section(other) and other.childCount():
                        other.setExpanded(id(other) in chain and (other is not it or
                                                                  other.data(0, self.KIND) in ("fragfolder",)))
            t.setCurrentItem(it)
            t.scrollToItem(it)
            self._settling = False
            t.blockSignals(False)

    def all_files(self):
        """[(kind, path)] for everything the tree lists that can be opened, for Go to file."""
        return [(it.data(0, self.KIND), it.data(0, self.PATH)) for it in self.items.values()
                if it.data(0, self.KIND) in ("entity", "file", "fragfolder")]   # single-file: its file is listed

    def clicked(self, item, toggle):
        """A file or entity opens. A folder opens (closing its siblings) or, clicked again, closes; a
        fragment folder also opens its front door, or its one file, in the view you're in."""
        kind, path = item.data(0, self.KIND), item.data(0, self.PATH)
        if kind in ("entity", "file"):
            self.requested.emit("open", path)
            return
        if item.childCount():
            item.setExpanded(not item.isExpanded() if toggle else True)
        if kind == "fragfolder" and item.isExpanded():
            self.requested.emit("openfolder", path)  # like opening a file: the view you're in stays
        elif kind == "singlefolder" and item.isExpanded():
            self.requested.emit("open", item.data(0, self.PATH + 10))

    def close_siblings(self, item):
        """Opening a folder by hand closes the other folders beside it (the sections stay as they are)."""
        if self._settling or self.filter.text().strip() or self.is_section(item):
            return
        parent = item.parent()
        siblings = [parent.child(i) for i in range(parent.childCount())] if parent else \
            [item.treeWidget().topLevelItem(i) for i in range(item.treeWidget().topLevelItemCount())]
        for other in siblings:
            if other is not item and other.isExpanded():
                other.setExpanded(False)

    def context_menu(self, pos, tree):
        item = tree.itemAt(pos)
        if not item:
            return
        kind, path = item.data(0, self.KIND), item.data(0, self.PATH)
        m = QMenu(self)
        if kind in ("entity", "file"):
            m.addAction("Open", lambda: self.requested.emit("open", path))
        if kind == "tierdir":
            m.addAction("New entity here…", lambda: self.requested.emit("new", path))
        if kind == "fragfolder":
            m.addAction("Assemble front door", lambda: self.requested.emit("assemble", path))
            renders = [os.path.join(path, f) for f in sorted(os.listdir(path))
                       if proxy.is_render_file(os.path.join(path, f))] if os.path.isdir(path) else []
            if renders:
                m.addAction(f"Create proxies… ({len(renders)} render file{'s' if len(renders) > 1 else ''})",
                            lambda: self.requested.emit("proxy", path))
        if kind == "file" and path and proxy.is_render_file(path):
            m.addAction("Create proxy…", lambda: self.requested.emit("proxy", path))
        if kind == "singlefolder":
            m.addAction("Open", lambda: self.requested.emit("open", item.data(0, self.PATH + 10)))
        if path and os.path.exists(path):
            if not m.isEmpty():
                m.addSeparator()
            m.addAction("Show in Explorer", lambda: inspector.show_in_explorer(path))
        if not m.isEmpty():
            m.exec(tree.viewport().mapToGlobal(pos))


# ---------------------------------------------------------------------------------------- welcome
class Welcome(QWidget):
    """The middle when nothing is open: what the workbench does, and recent files."""

    def __init__(self, window):
        super().__init__()
        self.window = window
        outer = QVBoxLayout(self)
        outer.setContentsMargins(40, 40, 40, 40)
        outer.addStretch(1)
        col = QVBoxLayout()
        col.setSpacing(14)
        title = QLabel(APP, objectName="welcomeTitle")
        col.addWidget(title)
        col.addSpacing(10)
        self.recent_title = theme.section("Recent")
        col.addWidget(self.recent_title)
        self.recent_box = QVBoxLayout()
        self.recent_box.setSpacing(0)
        col.addLayout(self.recent_box)
        wrap = QHBoxLayout()
        wrap.addStretch(1)
        holder = QWidget()
        holder.setLayout(col)
        holder.setMaximumWidth(820)
        holder.setMinimumWidth(560)
        wrap.addWidget(holder, 4)
        wrap.addStretch(1)
        outer.addLayout(wrap)
        outer.addStretch(2)

    def refresh(self, recent):
        while self.recent_box.count():
            w = self.recent_box.takeAt(0).widget()
            if w:
                w.deleteLater()
        shown = [p for p in recent if os.path.exists(p)][:8]
        self.recent_title.setVisible(bool(shown))
        for p in shown:
            b = QPushButton(objectName="recent")
            project = project_of(p)
            where = project.rel(p) if project else p
            b.setText(f"{os.path.basename(p)}      {os.path.dirname(where)}")
            b.setToolTip(p)
            b.setCursor(Qt.PointingHandCursor)
            b.clicked.connect(lambda _=False, path=p: self.window.open(path))
            self.recent_box.addWidget(b)


# ---------------------------------------------------------------------------------------- help
HELP_KEYS = [
    ("Ctrl+P", "Go to file"), ("Ctrl+1 – 4", "Compose, Graph, Scene, Source"), ("Alt+← / →", "Back, forward"),
    ("Ctrl+S", "Save"), ("N", "Details panel"), ("F1", "This help"),
    ("F / .", "Frame all / selected"), ("1  3  7  5", "Front, right, top, orthographic"), ("W", "Wireframe"),
    ("Ctrl+click", "Pick a prim in the viewport"),
    ("Space / Shift+Space", "Play / play backwards"), ("← / →", "Step a frame"),
    ("Shift+← / →", "First / last frame"), ("↑ / ↓", "Next / previous key"),
]


class HelpDialog(QDialog):
    """F1: the shortcuts and what the colours mean, in one place instead of hints around the window."""

    def __init__(self, parent):
        super().__init__(parent)
        self.setWindowTitle("Help")
        v = QVBoxLayout(self)
        v.setContentsMargins(20, 16, 20, 16)
        cols = QHBoxLayout()
        cols.setSpacing(28)
        keys = QFormLayout()
        keys.setVerticalSpacing(3)
        keys.setHorizontalSpacing(14)
        for k, what in HELP_KEYS:
            keys.addRow(QLabel(f"<b>{k}</b>"), QLabel(what))
        left = QVBoxLayout()
        left.addWidget(theme.section("Keys"))
        left.addLayout(keys)
        left.addStretch()
        cols.addLayout(left)

        def swatches(title, rows):
            box = QVBoxLayout()
            box.setSpacing(2)
            box.addWidget(theme.section(title))
            box.addWidget(QLabel("<br>".join(f"<span style='color:{colour}'>●</span>&nbsp; {text}" for colour, text in rows)))
            box.addSpacing(8)
            return box
        right = QVBoxLayout()
        right.addLayout(swatches("Status", [(theme.status_colour(s), s.replace("_", " ")) for s in theme.STATUS_COLOUR]))
        right.addLayout(swatches("Tier", [(c, t) for t, c in theme.TIER_COLOUR.items()]))
        right.addLayout(swatches("Scene tree", [
            (theme.SCENE_INSTANCE, "instanceable"), (theme.SCENE_PROXY, "inside an instance"),
            (theme.SCENE_PAYLOAD, "payload, loaded (bold)"), (theme.SCENE_PAYLOAD_UNLOADED, "payload, not loaded"),
            (theme.SCENE_ARC, "reference, inherit or specialize"), (theme.SCENE_INVALID, "kind breaks the hierarchy")]))
        right.addStretch()
        cols.addLayout(right)
        v.addLayout(cols)
        row = QHBoxLayout()
        manual = QPushButton("Manual", objectName="ghost")
        manual.setToolTip("workbench/README.md")
        manual.clicked.connect(lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(
            os.path.join(os.path.dirname(os.path.abspath(__file__)), "README.md"))))
        row.addWidget(manual)
        row.addStretch()
        close = QPushButton("Close", objectName="primary")
        close.clicked.connect(self.accept)
        row.addWidget(close)
        v.addLayout(row)


# ---------------------------------------------------------------------------------------- go to file
class ProxyDialog(QDialog):
    """Create proxy's settings: how much to keep, one mesh or the hierarchy, open edges kept."""

    def __init__(self, parent, renders):
        super().__init__(parent)
        self.setWindowTitle("Create proxy")
        self.renders = renders
        self.tris = [proxy.triangle_count(r) for r in renders]
        v = QVBoxLayout(self)
        lead = QLabel("→ <b>" + "</b>, <b>".join(os.path.basename(proxy.proxy_path(r)) for r in renders) + "</b>",
                      wordWrap=True)
        lead.setToolTip("The render geometry, decimated. Only the shape is kept: no UVs, normals or material "
                        "slots, since a proxy is drawn in the viewport, not rendered.")
        v.addWidget(lead)
        existing = [os.path.basename(proxy.proxy_path(r)) for r in renders if os.path.exists(proxy.proxy_path(r))]
        if existing:
            v.addWidget(QLabel(f"<span style='color:{theme.WARN}'>Replaces {', '.join(existing)}.</span>",
                               wordWrap=True))
        form = QFormLayout()
        self.keep = QSpinBox(minimum=1, maximum=90, value=10, suffix=" %")
        self.keep.setToolTip("The share of triangles each proxy keeps.")
        self.merge = QCheckBox("One mesh for the whole file", checked=True)
        self.merge.setToolTip("On: every mesh becomes one ProxyMesh under /Root: the lightest to draw.\n"
                              "Off: the render file's hierarchy is kept, each mesh decimated in place.")
        self.borders = QCheckBox("Keep open edges in place", checked=False)
        self.borders.setToolTip("For open meshes, like a cloth or a terrain patch: their outline stays put.")
        form.addRow("Keep", self.keep)
        form.addRow("", self.merge)
        form.addRow("", self.borders)
        v.addLayout(form)
        self.estimate = QLabel("", objectName="hint", wordWrap=True)
        v.addWidget(self.estimate)
        self.keep.valueChanged.connect(self.update_estimate)
        self.update_estimate()
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.button(QDialogButtonBox.Ok).setText("Create proxy" if len(renders) == 1 else "Create proxies")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        v.addWidget(buttons)
        self.resize(520, self.sizeHint().height())

    def update_estimate(self):
        k = self.keep.value() / 100.0
        self.estimate.setText("<br>".join(f"{os.path.basename(r)}: {t:,} triangles → about {int(t * k):,}"
                                          for r, t in zip(self.renders, self.tris)))


class GoToFile(QDialog):
    """Ctrl+P: type a few letters of any file's name or folder, Enter opens it."""

    def __init__(self, window, files):
        super().__init__(window, Qt.Popup | Qt.FramelessWindowHint)
        self.window = window
        self.files = files
        self.setObjectName("card")
        self.setStyleSheet(f"QDialog#card {{ background: {theme.BG1}; border: 1px solid {theme.LINE_STRONG}; "
                           f"border-radius: 12px; }}")
        v = QVBoxLayout(self)
        v.setContentsMargins(10, 10, 10, 10)
        self.edit = QLineEdit(placeholderText="Type part of a name or folder, e.g. column geo")
        self.edit.textChanged.connect(self.fill)
        self.edit.returnPressed.connect(self.accept_current)
        v.addWidget(self.edit)
        self.list = QListWidget()
        self.list.itemActivated.connect(lambda _it: self.accept_current())
        v.addWidget(self.list)
        self.resize(620, 420)
        self.fill("")
        self.edit.installEventFilter(self)

    def eventFilter(self, obj, ev):
        if obj is self.edit and ev.type() == QEvent.KeyPress and ev.key() in (Qt.Key_Down, Qt.Key_Up):
            r = self.list.currentRow() + (1 if ev.key() == Qt.Key_Down else -1)
            self.list.setCurrentRow(max(0, min(self.list.count() - 1, r)))
            return True
        return super().eventFilter(obj, ev)

    def fill(self, text):
        words = text.lower().split()
        self.list.clear()
        project = self.window.browser.project
        for kind, path in self.files:
            rel = project.rel(path) if project else path
            if all(w in rel.lower() for w in words):
                name = os.path.basename(path) + ("/" if kind == "fragfolder" else "")
                it = QListWidgetItem(f"{name}\n{os.path.dirname(rel)}")
                it.setData(Qt.UserRole, (kind, path))
                if kind == "fragfolder":
                    ftype = rel.split("/")[1] if rel.count("/") >= 2 else ""
                    it.setIcon(theme.houdini_icon(theme.FRAGMENT_ICON.get(ftype, "COMMON__usd")))
                else:
                    it.setIcon(inspector.icon_of(self.window.graph_for(path).node(path)))
                self.list.addItem(it)
                if self.list.count() >= 200:
                    break
        self.list.setCurrentRow(0)

    def accept_current(self):
        it = self.list.currentItem()
        if it:
            kind, path = it.data(Qt.UserRole)
            self.close()
            (self.window.assemble if kind == "fragfolder" else self.window.open)(path)


# ---------------------------------------------------------------------------------------- window
class Workbench(QMainWindow):
    def __init__(self):
        super().__init__()
        theme.apply(QApplication.instance())
        self.graphs = {}
        self._pending_view = None
        self.back, self.forward = [], []           # [(action, path)] for back and forward
        self._navigating = False
        self.settings = QSettings("Myreze", APP)
        self.use_tabs = self.settings.value("tabs", False, type=bool)
        self.setWindowTitle(APP)
        split = QSplitter(Qt.Horizontal)
        split.setHandleWidth(1)
        split.setChildrenCollapsible(False)
        self.setCentralWidget(split)

        self.browser = ProjectBrowser(self.graph_for)
        self.browser.requested.connect(self.request)
        self.browser.goto.clicked.connect(self.go_to_file)
        split.addWidget(self.browser)

        centre = QWidget(objectName="centre")
        centre.setAttribute(Qt.WA_StyledBackground, True)
        cv = QVBoxLayout(centre)
        cv.setContentsMargins(0, 0, 0, 0)
        cv.setSpacing(0)
        self.tabs = QTabBar(objectName="doctabs")
        self.tabs.setTabsClosable(True)
        self.tabs.setMovable(True)
        self.tabs.setDocumentMode(True)
        self.tabs.setExpanding(False)
        self.tabs.setElideMode(Qt.ElideRight)
        self.tabs.tabCloseRequested.connect(self.close_tab)
        self.tabs.currentChanged.connect(self.current_changed)
        cv.addWidget(self.tabs)
        self.tabs.setVisible(self.use_tabs)
        self.middle = QStackedWidget(objectName="middle")
        self.welcome = Welcome(self)
        self.middle.addWidget(self.welcome)
        self.inspector = inspector.Inspector()
        self.stage = stage_mod.Stage(self.graph_for, self.inspector)
        self.stage.openRequested.connect(self.open)
        self.stage.backRequested.connect(self.go_back)
        self.stage.forwardRequested.connect(self.go_forward)
        self.stage.detailsRequested.connect(lambda show: self.set_details(True if show else None))
        menu = QMenu(self)
        self.tabs_action = menu.addAction("Keep files open in tabs")
        self.tabs_action.setCheckable(True)
        self.tabs_action.setChecked(self.use_tabs)
        self.tabs_action.toggled.connect(self.set_tabs)
        menu.addSeparator()
        menu.addAction("Help", self.show_help).setShortcut("F1")
        self.browser.menu_btn.setMenu(menu)
        self.middle.addWidget(self.stage)
        cv.addWidget(self.middle, 1)
        split.addWidget(centre)
        split.addWidget(self.inspector)
        split.setStretchFactor(0, 0)
        split.setStretchFactor(1, 1)
        split.setStretchFactor(2, 0)
        split.setSizes([300, 1180, 400])
        self.set_details(self.settings.value("details", False, type=bool))
        QShortcut(QKeySequence("N"), self, activated=lambda: self.set_details(None))

        QShortcut(QKeySequence.Save, self, activated=self.stage.save)
        QShortcut(QKeySequence("Ctrl+W"), self, activated=lambda: self.close_tab(self.tabs.currentIndex()))
        QShortcut(QKeySequence("Ctrl+P"), self, activated=self.go_to_file)
        QShortcut(QKeySequence("F1"), self, activated=self.show_help)
        v = Usd.GetVersion()
        self.statusBar().addPermanentWidget(QLabel(f"OpenUSD {v[1]}.{v[2]:02d}"))
        self.statusBar().setSizeGripEnabled(False)
        self.welcome.refresh(self.recent())
        self.resize(1900, 1000)

    def show_help(self):
        HelpDialog(self).exec()

    def set_details(self, on=None):
        """Show or hide the details panel on the right (the inspector); None toggles it. Remembered."""
        on = not self.inspector.isVisible() if on is None else on
        self.inspector.setVisible(on)
        self.stage.details_btn.setChecked(on)
        self.settings.setValue("details", on)

    # ------------------------------------------------------------------ recent and go to
    def recent(self):
        value = self.settings.value("recent", [])
        return [value] if isinstance(value, str) else list(value or [])

    def remember(self, path):
        r = [p for p in self.recent() if os.path.normcase(p) != os.path.normcase(path)]
        self.settings.setValue("recent", ([path] + r)[:12])

    def go_to_file(self):
        if not self.browser.project:
            self.browser.choose()
            return
        d = GoToFile(self, self.browser.all_files())
        top = self.browser.goto.mapToGlobal(self.browser.goto.rect().bottomLeft())
        d.move(top.x(), top.y() + 4)
        d.show()
        d.edit.setFocus()

    # ------------------------------------------------------------------ projects
    def graph_for(self, path):
        project = project_of(path)
        k = os.path.normcase(project.root) if project else ""
        if k not in self.graphs:
            self.graphs[k] = Graph(project)
        return self.graphs[k]

    # ------------------------------------------------------------------ opening
    def request(self, action, path):
        {"open": self.open, "new": self.new_entity, "assemble": self.assemble, "proxy": self.create_proxy,
         "openfolder": lambda p: self.assemble(p, view=None)}[action](path)

    def handle_args(self, args):
        """Arguments from the command line, or handed over by a second start."""
        try:
            if len(args) == 2 and args[0] == "--new":
                self.new_entity(args[1])
            elif len(args) == 2 and args[0] == "--assemble":
                self.assemble(args[1])
            elif len(args) == 2 and args[0] == "--inspect":
                self.open(args[1])
            elif len(args) == 1:
                self.open(args[0])
            elif args:
                QMessageBox.information(self, APP, __doc__)
        except Exception as ex:
            QMessageBox.warning(self, APP, str(ex))
        self.raise_window()

    def raise_window(self):
        self.show()
        self.setWindowState(self.windowState() & ~Qt.WindowMinimized)
        self.raise_()
        self.activateWindow()

    def docs(self):
        return [self.tabs.tabData(i) for i in range(self.tabs.count())]

    def find_doc(self, path):
        k = key(path)
        for i, d in enumerate(self.docs()):
            if key(d.path) == k:
                return i
        return -1

    def current_doc(self):
        i = self.tabs.currentIndex()
        return self.tabs.tabData(i) if i >= 0 else None

    def open(self, path, view=None):
        path = os.path.normpath(os.path.abspath(path))
        if path.lower().endswith(PROJECT_EXT):
            return self.open_project(path)
        if os.path.isdir(path):
            project = project_of(path)
            if project and project.rel(path).split("/")[0] == project.fragments_dir and \
                    len(project.rel(path).split("/")) == 3:
                return self.assemble(path)
            self.browser.set_project(project)
            return
        i = self.find_doc(path)
        if i >= 0:
            self.tabs.setCurrentIndex(i)
            if view is not None:
                self.stage.set_view(view)
            return
        if not self.make_room():
            return
        graph = self.graph_for(path)
        node = graph.node(path)
        doc = None
        if node.kind == "entity" and path.lower().endswith(".usda") and node.exists:
            try:
                doc = editors.EntityEditor(Entity.load(path))
            except Exception as ex:
                self.statusBar().showMessage(f"Opened read-only: {ex}", 10000)
        elif node.kind == "front door" and node.exists:     # single-file fragments ("fragment") stay read-only
            try:
                doc = editors.FrontDoorEditor(FrontDoor.open(os.path.dirname(path)))
            except Exception as ex:
                self.statusBar().showMessage(f"Opened read-only: {ex}", 10000)
        if doc is None:
            if not node.exists:
                QMessageBox.warning(self, APP, f"{path} doesn't exist.")
                return
            doc = editors.FileView(path, graph.project, node)
        self.add_doc(doc, view)

    def open_project(self, path):
        """A project file: the project in the panel and the start page in the middle, as Unreal opens a
        .uproject. A file from another project that's open goes first (asking about unsaved changes)."""
        try:
            project = Project.from_project_file(path)
        except (ValueError, OSError) as ex:
            QMessageBox.warning(self, APP, str(ex))
            return
        cur = self.current_doc()
        if cur is not None:
            mine = project_of(cur.path)
            if not (mine and os.path.normcase(mine.root) == os.path.normcase(project.root)):
                if not all(d.maybe_close() for d in self.docs()):
                    return
                while self.tabs.count():
                    self.drop(0)
        self.browser.set_project(project)
        self.remember(path)
        self.welcome.refresh(self.recent())
        self.update_title()

    def assemble(self, folder, view=stage_mod.EDIT):
        """Open a fragment folder's front door in the assembler. view None keeps the view you're in, as
        opening any file does; an explicit Assemble (the menu, Explorer) asks for the assembler."""
        try:
            fd = FrontDoor.open(folder)
        except SingleFile as ex:                     # nothing to assemble: open the fragment's one file
            return self.open(ex.path)
        i = self.find_doc(fd.path)
        if i >= 0:
            self.tabs.setCurrentIndex(i)
            if view is not None:
                self.stage.set_view(view)
            return
        if not self.make_room():
            return
        self.add_doc(editors.FrontDoorEditor(fd), view)

    def create_proxy(self, path):
        """Decimate a geo render file (or every render file in a fragment folder) into its proxy file."""
        renders = [path] if os.path.isfile(path) else \
            [os.path.join(path, f) for f in sorted(os.listdir(path)) if proxy.is_render_file(os.path.join(path, f))]
        project = self.browser.project
        if not renders or not project:
            return
        try:
            proxy.decimator()
        except ImportError as ex:
            QMessageBox.warning(self, "Create proxy", str(ex))
            return
        dlg = ProxyDialog(self, renders)
        if dlg.exec() != QDialog.Accepted:
            return
        keep, merge, borders = dlg.keep.value() / 100.0, dlg.merge.isChecked(), dlg.borders.isChecked()
        lines, failed, made = [], [], []
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            for r in renders:
                try:
                    out, report = proxy.create(project, r, keep, merge, borders)
                    made.append(out)
                    lines.append(f"<b>{os.path.basename(out)}</b>: " + "; ".join(report))
                except Exception as ex:
                    failed.append(f"<b>{os.path.basename(r)}</b>: {ex}")
        finally:
            QApplication.restoreOverrideCursor()
        project.fragments(refresh=True)
        for out in made:
            self.graph_for(out).invalidate(out)
        self.browser.rebuild()
        folder = os.path.dirname(renders[0])
        text = "<br>".join(lines + failed)
        if made:
            box = QMessageBox(QMessageBox.Information, "Create proxy",
                              f"{text}<br><br>The front door uses a new file once it's assembled again.", parent=self)
            assemble = box.addButton("Assemble now", QMessageBox.AcceptRole)
            box.addButton("Later", QMessageBox.RejectRole)
            box.exec()
            if box.clickedButton() is assemble:
                self.assemble(folder)
        else:
            QMessageBox.warning(self, "Create proxy", text)

    def new_entity(self, folder):
        entity = editors.ask_new_entity(folder)
        if entity and self.make_room():
            self.add_doc(editors.EntityEditor(entity), stage_mod.EDIT)

    # ------------------------------------------------------------------ one file at a time, or tabs
    def make_room(self):
        """Without tabs, the open file goes when another opens: ask about its unsaved changes first."""
        cur = self.current_doc()
        return self.use_tabs or cur is None or cur.maybe_close()

    def set_tabs(self, on):
        if not on:                                   # back to one file: close the others, asking about each
            cur = self.current_doc()
            for d in [d for d in self.docs() if d is not cur]:
                i = self.docs().index(d)
                if not d.maybe_close():
                    self.tabs_action.blockSignals(True)
                    self.tabs_action.setChecked(True)
                    self.tabs_action.blockSignals(False)
                    return
                self.drop(i)
        self.use_tabs = on
        self.settings.setValue("tabs", on)
        self.tabs.setVisible(on)

    def drop(self, i):
        """Remove tab i and its editor, without asking."""
        doc = self.tabs.tabData(i)
        self.stage.remove_doc(doc)
        self.tabs.blockSignals(True)
        self.tabs.removeTab(i)
        self.tabs.blockSignals(False)
        doc.deleteLater()

    @staticmethod
    def entry(doc):
        action = "assemble" if isinstance(doc, editors.FrontDoorEditor) else "open"
        return action, (os.path.dirname(doc.path) if action == "assemble" else doc.path)

    def record(self, doc):
        """Remember doc for Back, unless we're walking the history."""
        if self._navigating or doc is None or not os.path.exists(doc.path):
            return
        e = self.entry(doc)
        if not self.back or self.back[-1] != e:
            self.back.append(e)
        self.forward.clear()

    def go_back(self):
        self._walk(self.back, self.forward)

    def go_forward(self):
        self._walk(self.forward, self.back)

    def _walk(self, src, dst):
        while src and not os.path.exists(src[-1][1]):
            src.pop()
        if not src:
            self.update_history()
            return
        cur = self.current_doc()
        if not self.use_tabs and cur is not None and not cur.maybe_close():
            return
        action, target = src.pop()
        if cur is not None and os.path.exists(cur.path):
            dst.append(self.entry(cur))
        self._navigating = True
        try:
            if not self.use_tabs and cur is not None:
                cur.set_dirty(False)                 # already asked: opening the next one won't ask again
            if action == "assemble":
                self.assemble(target, view=None)
            else:
                self.open(target)
        finally:
            self._navigating = False
            self.update_history()

    def update_history(self):
        self.stage.set_history(bool(self.back), bool(self.forward))

    def add_doc(self, doc, view=None):
        if os.path.exists(doc.path):
            self.remember(doc.path)
        doc.stateChanged.connect(lambda d=doc: self.doc_state(d))
        doc.updated.connect(lambda d=doc: self.doc_updated(d))
        doc.saved.connect(lambda path, d=doc: self.doc_saved(d, path))
        old = self.current_doc()
        self.record(old)
        self.stage.add_doc(doc)
        self._pending_view = view                    # None keeps the view you're in
        i = self.tabs.addTab("")
        self.tabs.setTabData(i, doc)
        self.doc_state(doc)
        if self.tabs.currentIndex() == i:
            self.current_changed(i)
        else:
            self.tabs.setCurrentIndex(i)
        if not self.use_tabs and old is not None and old in self.docs():
            self.drop(self.docs().index(old))      # one file at a time: the old one goes (already asked)
        self.update_history()

    # ------------------------------------------------------------------ documents
    def doc_state(self, doc):
        i = self.docs().index(doc) if doc in self.docs() else -1
        if i < 0:
            return
        node = self.graph_for(doc.path).node(doc.path)
        self.tabs.setTabText(i, ("● " if doc.dirty else "") + doc.title)
        self.tabs.setTabToolTip(i, f"{doc.label}\n{doc.path}" + ("\nunsaved changes" if doc.dirty else ""))
        self.tabs.setTabIcon(i, inspector.icon_of(node))
        if doc is self.current_doc():
            self.update_title()
            self.stage.update_header()

    def update_title(self):
        doc = self.current_doc()
        project = self.browser.project
        parts = [APP] + ([project.name] if project else []) + ([doc.title + (" ●" if doc.dirty else "")] if doc else [])
        self.setWindowTitle(" – ".join(parts))

    def current_changed(self, _i):
        doc = self.current_doc()
        if doc is None:
            self.middle.setCurrentIndex(0)
            self.inspector.empty("")
            self.welcome.refresh(self.recent())
            self.update_title()
            return
        self.middle.setCurrentIndex(1)
        view, self._pending_view = getattr(self, "_pending_view", None), None
        self.stage.show_doc(doc, view)
        self.browser.set_project(doc.project or self.graph_for(doc.path).project)
        self.browser.select_path(doc.path)
        self.update_title()

    def doc_updated(self, doc):
        if doc is self.current_doc():
            self.stage.doc_updated()

    def doc_saved(self, doc, path):
        self.graph_for(path).invalidate(path)
        self.browser.rebuild()
        self.browser.select_path(path)
        self.remember(path)
        if doc is self.current_doc():
            self.stage.doc_updated(now=True)
        self.statusBar().showMessage(f"Saved {path}", 6000)

    def close_tab(self, i):
        if i < 0:
            return
        doc = self.tabs.tabData(i)
        if doc is None or not doc.maybe_close():
            return
        self.stage.remove_doc(doc)
        self.tabs.removeTab(i)
        doc.deleteLater()

    def closeEvent(self, ev):
        for i, doc in enumerate(self.docs()):
            if doc.dirty:
                self.tabs.setCurrentIndex(i)
                if not doc.maybe_close():
                    ev.ignore()
                    return
        self.stage.close_renderer()
        ev.accept()


# ---------------------------------------------------------------------------------------- start
def absolute_args(argv):
    args = list(argv)
    if len(args) == 2 and args[0] in ("--new", "--assemble", "--inspect"):
        return [args[0], os.path.abspath(args[1])]
    if len(args) == 1 and not args[0].startswith("--"):
        return [os.path.abspath(args[0])]
    return args


def send_to_running(args):
    """Hand args to a workbench that's already open. False if there isn't one."""
    sock = QLocalSocket()
    sock.connectToServer(SERVER)
    if not sock.waitForConnected(400):
        return False
    if sys.platform == "win32":                      # let the open window come to the front
        try:
            import ctypes
            ctypes.windll.user32.AllowSetForegroundWindow(-1)
        except Exception:
            pass
    sock.write(json.dumps({"args": args}).encode("utf-8"))
    sock.flush()
    sock.waitForBytesWritten(2000)
    sock.disconnectFromServer()
    if sock.state() != QLocalSocket.UnconnectedState:
        sock.waitForDisconnected(1000)
    return True


def listen(window):
    server = QLocalServer(window)
    if not server.listen(SERVER):
        QLocalServer.removeServer(SERVER)                # a stale socket left by a crash
        if not server.listen(SERVER):
            return None

    def connection():
        sock = server.nextPendingConnection()
        buf = bytearray()

        def read():
            buf.extend(bytes(sock.readAll()))

        def done():
            read()
            sock.deleteLater()
            if os.environ.get("MZ_WORKBENCH_DEBUG"):
                print("received", bytes(buf), flush=True)
            try:
                args = json.loads(buf.decode("utf-8")).get("args", [])
            except ValueError:
                return
            QTimer.singleShot(0, lambda: window.handle_args(args))
        sock.readyRead.connect(read)
        sock.disconnected.connect(done)
        if sock.state() == QLocalSocket.UnconnectedState:
            done()
    server.newConnection.connect(connection)
    return server


def main(argv):
    app = QApplication.instance() or QApplication(argv)
    theme.apply(app)
    app.setApplicationName(APP)

    def excepthook(t, v, tb):                         # started with pythonw: there is no console to print to
        QMessageBox.critical(None, APP, "".join(traceback.format_exception(t, v, tb))[-3000:])
    sys.excepthook = excepthook

    args = absolute_args(argv[1:])
    if os.environ.get("MZ_WORKBENCH_SINGLE", "1") != "0" and send_to_running(args):
        return 0
    w = Workbench()
    w.server = listen(w)
    w.show()
    if args:
        QTimer.singleShot(0, lambda: w.handle_args(args))
    return app.exec()


if __name__ == "__main__":
    sys.exit(main(sys.argv))
