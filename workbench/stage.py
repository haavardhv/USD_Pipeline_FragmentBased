"""The stage: the middle of the workbench, one open file, seen one way at a time.

    Compose / Assemble   the file's editor (an entity or a front door); absent for read-only files
    Graph                what it uses, or what uses it
    Scene                the prims it composes into, its variant sets to explore, and the 3D viewport
                         (OpenUSD with imaging only), side by side
    Source               the file as text: for an editor, exactly what Save will write

Ctrl+1 to Ctrl+4 switch; opening another file keeps the view you're in. Every view shows the editor's
unsaved version, composed in memory. The header names the file, goes back and forward through the files
you've opened, and holds Save and Revert. The inspector on the right follows what is picked here.
"""
import os

from PySide6.QtCore import QTimer, Qt, Signal
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (QApplication, QButtonGroup, QFrame, QHBoxLayout, QLabel, QMessageBox, QProgressDialog,
                               QToolButton,
                               QPushButton, QSplitter, QStackedWidget, QVBoxLayout, QWidget)

from pxr import Sdf, Usd, UsdGeom, UsdLux

import editors
import inspector as insp
import theme
from dependency_model import key
from graphview import GraphView
from sceneview import SceneView, VariantsPanel
from sourceview import SourceView

EDIT, GRAPH, SCENE, SOURCE = range(4)
VIEW = SCENE                     # the viewport lives in the Scene view
NAMES = {EDIT: "Compose", GRAPH: "Graph", SCENE: "Scene", SOURCE: "Source"}


class ClickLabel(QLabel):
    clicked = Signal()

    def mousePressEvent(self, ev):
        self.clicked.emit()


class Stage(QWidget):
    """openRequested(path): open a file in the workbench."""

    openRequested = Signal(str)
    backRequested = Signal()
    forwardRequested = Signal()
    detailsRequested = Signal(bool)     # True: show the details panel; False: toggle it

    def __init__(self, graph_for, inspector):
        super().__init__(objectName="stage")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.graph_for = graph_for
        self.inspector = inspector
        self.doc = None
        self.graph = None
        self.stage = None
        self.stage_stale = True
        # Turned off and isolated prims, per file, for this session only: written into view_layer, a
        # sublayer of the stage's session layer, so no file and no setting ever holds them.
        self.view_layer = Sdf.Layer.CreateAnonymous("viewer-state.usda")
        self.view_states = {}
        self.stale = set()
        self.frame_next = True
        self.viewport = None
        self.view_error = None
        self.picked_file = None
        self.timer = QTimer(self, singleShot=True, interval=250)
        self.timer.timeout.connect(self.refresh)
        self.proxy = None                # the Create proxy panel while it's open: its preview is what Scene shows

        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)

        # header: the file, and what can be done with it
        head = QFrame(objectName="stageHeader")
        h = QHBoxLayout(head)
        h.setContentsMargins(16, 10, 12, 6)
        h.setSpacing(8)
        self.back_btn = QPushButton("‹", objectName="ghost")
        self.back_btn.setToolTip("Back to the previous file (Alt+Left)")
        self.back_btn.clicked.connect(self.backRequested.emit)
        self.fwd_btn = QPushButton("›", objectName="ghost")
        self.fwd_btn.setToolTip("Forward (Alt+Right)")
        self.fwd_btn.clicked.connect(self.forwardRequested.emit)
        for b in (self.back_btn, self.fwd_btn):
            b.setFixedWidth(28)
            b.setEnabled(False)
            h.addWidget(b)
        self.icon = QLabel()
        h.addWidget(self.icon)
        self.title = QLabel(objectName="title")
        h.addWidget(self.title)
        self.status = theme.status_chip("")
        h.addWidget(self.status)
        self.kind = QLabel(objectName="chip")
        h.addWidget(self.kind)
        self.readonly = QLabel("read-only", objectName="chip")
        h.addWidget(self.readonly)
        h.addStretch(1)
        self.state = ClickLabel(objectName="saveState")     # ✕ 2 / ! 1: the checks, by count; click for them
        self.state.setCursor(Qt.PointingHandCursor)
        self.state.clicked.connect(self.show_checks)
        h.addWidget(self.state)
        self.revert_btn = QPushButton("Revert", objectName="ghost")
        self.revert_btn.setToolTip("Throw away the unsaved changes")
        self.revert_btn.clicked.connect(self.revert)
        h.addWidget(self.revert_btn)
        self.save_btn = QPushButton("Save", objectName="primary")
        self.save_btn.setToolTip("Write the file (Ctrl+S)")
        self.save_btn.clicked.connect(self.save)
        h.addWidget(self.save_btn)
        self.details_btn = QToolButton(objectName="vp")
        self.details_btn.setIcon(theme.ui_icon("sidebar"))
        self.details_btn.setCheckable(True)
        self.details_btn.setToolTip("Details: the checks, a file's record, a prim's opinions (N)")
        self.details_btn.setFocusPolicy(Qt.NoFocus)
        self.details_btn.clicked.connect(lambda: self.detailsRequested.emit(False))
        h.addWidget(self.details_btn)
        v.addWidget(head)

        # the view switch
        sw = QFrame(objectName="viewSwitch")
        s = QHBoxLayout(sw)
        s.setContentsMargins(16, 4, 16, 10)
        s.setSpacing(0)
        self.group = QButtonGroup(self)
        self.group.setExclusive(True)
        self.view_btns = {}
        for i in range(4):
            b = QPushButton(NAMES[i], objectName="segment")
            b.setCheckable(True)
            b.setToolTip(f"Ctrl+{i + 1}")
            b.clicked.connect(lambda _=False, n=i: self.set_view(n))
            self.group.addButton(b, i)
            s.addWidget(b)
            self.view_btns[i] = b
        s.addStretch()
        v.addWidget(sw)

        # the views
        self.views = QStackedWidget(objectName="views")
        self.editors = QStackedWidget()
        self.views.addWidget(self.editors)
        self.graph_view = GraphView()
        self.graph_view.owner_index = self.ensure_index
        self.graph_view.selected.connect(self.file_picked)
        self.graph_view.activated.connect(self.openRequested.emit)
        self.views.addWidget(self.graph_view)
        # the Scene view: the viewport on the left, the prim tree and variants on the right
        self.scene_page = QSplitter(Qt.Horizontal)
        self.scene_page.setHandleWidth(1)
        self.scene_page.setChildrenCollapsible(False)
        left = QSplitter(Qt.Vertical)
        left.setHandleWidth(1)
        self.side = left
        self.scene = SceneView()
        self.scene.primSelected.connect(self.prim_picked)
        self.scene.payloadsChanged.connect(lambda _on: self.restage())
        self.scene.activeToggled.connect(lambda p: QTimer.singleShot(0, lambda: self.toggle_view(self.scene.off, p)))
        self.scene.starToggled.connect(lambda p: QTimer.singleShot(0, lambda: self.toggle_view(self.scene.stars, p)))
        self.scene.viewCleared.connect(lambda c: QTimer.singleShot(0, lambda: self.clear_view(c)))
        left.addWidget(self.scene)
        self.variants = VariantsPanel()
        self.variants.setContentsMargins(12, 0, 12, 8)
        self.variants.chosen.connect(lambda a, b, c: QTimer.singleShot(0, lambda: self.set_variant(a, b, c)))
        self.variants.reset.connect(lambda: QTimer.singleShot(0, self.reset_variants))
        left.addWidget(self.variants)
        left.setSizes([560, 300])
        self.view_holder = QWidget()
        self.view_lay = QVBoxLayout(self.view_holder)
        self.view_lay.setContentsMargins(0, 0, 0, 0)
        self.view_placeholder = QLabel("", objectName="placeholder", alignment=Qt.AlignCenter, wordWrap=True)
        self.view_lay.addWidget(self.view_placeholder)
        self.scene_page.addWidget(self.view_holder)
        self.scene_page.addWidget(left)
        self.scene_page.setStretchFactor(0, 1)
        self.scene_page.setStretchFactor(1, 0)
        self.scene_page.setSizes([820, 480])
        self.views.addWidget(self.scene_page)
        self.source = SourceView()
        self.source.openRequested.connect(self.openRequested.emit)
        self.views.addWidget(self.source)
        v.addWidget(self.views, 1)

        # deferred: both rebuild the inspector, whose widget sent the signal
        inspector.openRequested.connect(lambda p: QTimer.singleShot(0, lambda: self.openRequested.emit(p)))
        inspector.variantChosen.connect(lambda a, b, c: QTimer.singleShot(0, lambda: self.set_variant(a, b, c)))
        inspector.usersRequested.connect(lambda _p: QTimer.singleShot(0, self.search_users))
        for i in range(4):
            QShortcut(QKeySequence(f"Ctrl+{i + 1}"), self, activated=lambda n=i: self.set_view(n),
                      context=Qt.WindowShortcut)
        QShortcut(QKeySequence("Alt+Left"), self, activated=self.backRequested.emit, context=Qt.WindowShortcut)
        QShortcut(QKeySequence("Alt+Right"), self, activated=self.forwardRequested.emit, context=Qt.WindowShortcut)
        self.view_index = self.preferred = SCENE      # a file opens in Scene, and then where you were

    # ------------------------------------------------------------------ documents
    def add_doc(self, doc):
        self.editors.addWidget(doc)

    def remove_doc(self, doc):
        self.editors.removeWidget(doc)
        if doc is self.doc:
            self.doc = None

    def show_doc(self, doc, view=None):
        """Show doc. view picks a view; by default the last one used, if the file has it."""
        if self.proxy and doc.path != self.proxy.current:
            if doc.path in self.proxy.renders:
                self.proxy.show_file(doc.path)
            else:
                self.close_proxy()
        if doc is not self.doc:
            self.doc = doc
            self.graph = self.graph_for(doc.path)
            self.stage = None
            self.stage_stale = True
            self.scene.off, self.scene.stars = self.view_states.setdefault(doc.path, (set(), set()))
            # In Scene, the next file opens where the camera is: you're comparing, or looking at one spot.
            # F frames it. From another view, the first look at a file frames it.
            self.frame_next = not (self.view_index == SCENE and self.viewport is not None and self.viewport.shown)
            self.new_doc = True                      # its own bounds and clipping, even from the same spot
            self.picked_file = None
            self.editors.setCurrentWidget(doc)
            self.view_btns[EDIT].setText("Assemble" if isinstance(doc, editors.FrontDoorEditor) else "Compose")
            self.view_btns[EDIT].setVisible(doc.editable)
            layer = os.path.splitext(doc.path)[1].lower() in (".usda", ".usdc", ".usd")
            node = self.graph.node(doc.path)
            self.graph.uses(doc.path)
            readable = doc.editable or (layer and node.exists and not node.error)
            binary = not doc.editable and insp.is_crate(doc.path)
            for i in (SCENE, SOURCE):
                self.view_btns[i].setEnabled(readable)
            self.view_btns[SOURCE].setVisible(not binary)    # a usdc is data, not text to read
            if view is not None:
                self.preferred = view                # asked for (Assemble, New entity): it's the new habit
            view = self.preferred
            if view == EDIT and not doc.editable:
                view = SCENE                         # nothing to edit: look at it instead
            if view == SOURCE and binary:
                view = SCENE
            if not self.view_btns[view].isEnabled() or not self.view_btns[view].isVisibleTo(self):
                view = GRAPH                         # not a layer (a texture): only the graph has something
            else:
                self.preferred = view                # where you are now is where the next file opens
            self.view_index = view
        self.update_header()
        self.doc_updated(now=True)

    def doc_updated(self, now=False):
        """The document changed, or was saved: every view is out of date."""
        if not self.doc:
            return
        self.stale = set(range(4))
        self.stage_stale = True
        self.update_header()
        if now:
            self.refresh()
        else:
            self.timer.start()

    def restage(self):
        self.stage_stale = True
        self.stale |= {SCENE}
        self.refresh()

    def set_view(self, i):
        if not self.doc or not self.view_btns[i].isVisible() or not self.view_btns[i].isEnabled():
            return
        self.view_index = self.preferred = i
        self.refresh()

    # ------------------------------------------------------------------ header
    def update_header(self):
        doc = self.doc
        if not doc:
            return
        node = self.graph.node(doc.path)
        self.icon.setPixmap(insp.icon_of(node).pixmap(16, 16))
        self.title.setText(doc.title + ("  ●" if doc.dirty else ""))
        theme.set_status_chip(self.status, str(node.info.get("status", "") or ""))
        self.kind.setText(doc.label)
        self.readonly.setVisible(not doc.editable)
        self.title.setToolTip(doc.path)
        can_save, _level, _msg = doc.save_state()
        for b in (self.save_btn, self.revert_btn):
            b.setVisible(doc.editable)
        self.save_btn.setEnabled(can_save and doc.dirty)
        self.revert_btn.setEnabled(doc.dirty)
        checks = doc.checks() if doc.editable else []
        e = sum(1 for lvl, _ in checks if lvl == "error")
        w = sum(1 for lvl, _ in checks if lvl == "warning")
        self.state.setVisible(bool(e or w))
        self.state.setText(f"✕ {e}" if e else f"! {w}")
        self.state.setToolTip((f"{e} error{'s' if e > 1 else ''}: Save waits for them. " if e else
                               f"{w} warning{'s' if w > 1 else ''}. ") + "Click for the checks")
        self.state.setProperty("level", "error" if e else "warning")
        self.state.style().unpolish(self.state)
        self.state.style().polish(self.state)

    def save(self):
        if self.doc and self.doc.editable:
            self.doc.save()
            self.update_header()

    def revert(self):
        doc = self.doc
        if doc and doc.editable and doc.dirty:
            r = QMessageBox.question(self, "Revert", f"Throw away the unsaved changes to {doc.title}?",
                                     QMessageBox.Discard | QMessageBox.Cancel)
            if r == QMessageBox.Discard:
                doc.revert()
                self.update_header()

    # ------------------------------------------------------------------ refreshing
    def refresh(self):
        """Bring the visible view, and the inspector, up to date."""
        if not self.doc:
            return
        i = self.view_index
        self.views.setCurrentIndex(i)
        for n, b in self.view_btns.items():
            b.setChecked(n == i)
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            if i in self.stale:
                self.stale.discard(i)
                {EDIT: lambda: None, GRAPH: self.fill_graph, SCENE: self.fill_scene,
                 SOURCE: self.fill_source}[i]()
            self.fill_inspector()
        finally:
            QApplication.restoreOverrideCursor()

    def fill_inspector(self):
        i = self.view_index
        if i == EDIT:
            self.inspector.show_checks(self.doc, self.below(), self.composed_facts())
        elif i == SCENE:
            self.inspector.show_prim(self.stage, self.scene.current_path(), self.real_layer,
                                     self.graph.project.root if self.graph.project else "")
        else:
            path = self.picked_file if (i == GRAPH and self.picked_file) else self.doc.path
            self.apply_override()
            self.inspector.show_file(self.graph, path, current=key(path) == key(self.doc.path),
                                     unsaved=self.doc.editable and self.doc.dirty and key(path) == key(self.doc.path))

    # ------------------------------------------------------------------ data
    def apply_override(self):
        if self.doc.editable:
            try:
                result = self.doc.preview(load=False)
            except Exception:
                result = None
            if result:
                self.graph.set_override(self.doc.path, result[1], unsaved=self.doc.dirty)
                return
        self.graph.clear_override(self.doc.path)

    def real_layer(self, path):
        """An editor's in-memory preview layer stands for the file it will be saved as."""
        return self.doc.path if path and any(m in path for m in insp.PREVIEW_MARKS) else path

    def below(self):
        self.apply_override()
        return self.graph.problems(self.doc.path)

    def composed_facts(self):
        try:
            result = self.doc.preview(load=False)
        except Exception as ex:
            return [("composes", f"no: {ex}")]
        if not result:
            return []
        stage = result[0]
        prims = sum(1 for _ in stage.Traverse(Usd.PrimAllPrimsPredicate))
        far, _ = self.graph.walk(self.doc.path)
        missing = sum(1 for k in far if not self.graph.nodes[k].exists)
        facts = [("prims", prims), ("files used", len(far) - 1)]
        if missing:
            facts.append(("missing", missing))
        return facts

    def search_users(self):
        self.ensure_index()
        self.fill_inspector()

    def ensure_index(self):
        if self.graph.indexed:
            return
        if not self.graph.project:
            self.graph._users = {}
            return
        dlg = QProgressDialog("Reading the project's files…", None, 0, 0, self)
        dlg.setWindowTitle("What uses it")
        dlg.setMinimumDuration(400)
        dlg.setWindowModality(Qt.WindowModal)

        def progress(i, total, path):
            dlg.setMaximum(total)
            dlg.setValue(i)
            dlg.setLabelText(f"Reading the project's files…\n{os.path.basename(path)}")
            QApplication.processEvents()
        self.graph.build_index(progress)
        dlg.close()

    # ------------------------------------------------------------------ create proxy
    def open_proxy(self, panel):
        """Show the Create proxy panel over the prim tree, and its preview in the viewport. Its first render
        file is the open one."""
        self.close_proxy()
        self.proxy = panel
        panel.previewed.connect(self.proxy_previewed)
        panel.closed.connect(self.close_proxy)
        self.side.insertWidget(0, panel)
        self.side.setCollapsible(0, False)
        self.set_view(SCENE)
        self.proxy_purpose = self.viewport.purpose if self.viewport else None
        if self.viewport:
            self.viewport.set_purpose("render")      # until there is a proxy to show
        self.restage()
        panel.build()

    def proxy_previewed(self):
        """A new proxy in the preview stage: the tree and the view follow, the camera stays."""
        if self.stage is not self.proxy.stage or self.view_index != SCENE:
            self.stage_stale = True                  # another file's preview, or Scene isn't showing
            self.stale.add(SCENE)
            if self.view_index == SCENE:
                self.refresh()
        else:
            self.session_changed(keep=self.scene.current_path())
        if self.viewport and not getattr(self.proxy, "seen", False):
            self.proxy.seen = True                   # from here on the purpose is the user's, to compare
            self.viewport.set_purpose("proxy")

    def close_proxy(self):
        panel, self.proxy = self.proxy, None
        if panel is None:
            return
        panel.hide()
        panel.setParent(None)
        if self.viewport and self.proxy_purpose:
            self.viewport.set_purpose(self.proxy_purpose)
        if self.doc is not None:
            self.restage()                           # the open file itself again, before its preview goes
        panel.shut()
        panel.deleteLater()

    def get_stage(self):
        """The composed stage shared by Scene and Viewport. Variant menus live in the session layer and
        survive a recompose."""
        if self.proxy and self.doc.path == self.proxy.current:
            if self.stage is not self.proxy.preview_stage():
                self.stage = self.proxy.preview_stage()
                self.write_view()
            self.stage_stale = False
            return self.stage
        if self.stage is not None and not self.stage_stale:
            return self.stage
        old = self.stage
        load = self.scene.payloads.isChecked()
        try:
            if self.doc.editable:
                result = self.doc.preview(load=load)
                self.stage = result[0] if result else None
            else:
                self.stage = Usd.Stage.Open(self.doc.path, Usd.Stage.LoadAll if load else Usd.Stage.LoadNone)
        except Exception:
            self.stage = None
        if old is not None and self.stage is not None:
            self.stage.GetSessionLayer().TransferContent(old.GetSessionLayer())
        self.stage_stale = False
        self.write_view()
        return self.stage

    # ------------------------------------------------------------------ turned off and isolated
    def toggle_view(self, paths, path):
        paths.symmetric_difference_update({path})
        self.view_changed()

    def clear_view(self, column):
        from sceneview import ACTIVE_COL
        (self.scene.off if column == ACTIVE_COL else self.scene.stars).clear()
        self.view_changed()

    def view_changed(self):
        """Only visibility changed: the tree keeps its rows, scroll and selection; its buttons and the
        viewport follow."""
        if self.stage is None:
            return
        self.write_view()
        self.scene.refresh_toggles()
        if self.viewport:
            self.viewport.refresh()

    def write_view(self):
        """Write the turned-off and isolated prims into view_layer, as visibility only: it hides a whole
        branch and changes nothing else, so the tree keeps every prim (deactivating would drop the
        children). Off hides the prim, lights in it too. Isolating hides, along the way down to each starred
        prim, every branch that leads to none; lights stay, so the stage's lighting holds. Paths that aren't
        in the stage now (another variant, an edit) wait: they apply again when the prim is back."""
        st, L = self.stage, self.view_layer
        if st is None:
            return
        session = st.GetSessionLayer()
        if L.identifier not in session.subLayerPaths:
            session.subLayerPaths.insert(0, L.identifier)
        L.Clear()

        def invisible(prim):
            spec = Sdf.CreatePrimInLayer(L, prim.GetPath())
            if "visibility" not in spec.attributes:
                Sdf.AttributeSpec(spec, "visibility", Sdf.ValueTypeNames.Token).default = UsdGeom.Tokens.invisible

        def off(prim):
            if not prim.IsDefined() or prim.IsInstanceProxy():
                return
            if prim.IsA(UsdGeom.Imageable):
                invisible(prim)
            else:                                     # a typeless prim has no visibility: hide what's in it
                for c in prim.GetAllChildren():
                    off(c)

        def usable(p):
            prim = st.GetPrimAtPath(p)
            return prim if prim and prim.IsDefined() and prim.IsActive() and not prim.IsInstanceProxy() else None

        with Sdf.ChangeBlock():
            for p in sorted(self.scene.off):
                if usable(p):
                    off(usable(p))
        targets = [usable(p).GetPath() for p in self.scene.stars if usable(p)]
        targets = [t for t in targets if not any(t != o and t.HasPrefix(o) for o in targets)]
        if not targets:
            return
        root = Sdf.Path.absoluteRootPath
        along = set()                                 # the prims above a starred one
        for t in targets:
            a = t.GetParentPath()
            while a != root:
                along.add(a)
                a = a.GetParentPath()
        keep = set(targets) | along
        lights = set()                                # lights, and the prims above them
        for prim in st.Traverse():
            if prim.HasAPI(UsdLux.LightAPI):
                a = prim.GetPath()
                while a != root and a not in lights:
                    lights.add(a)
                    a = a.GetParentPath()

        def hide(prim):
            if not prim.IsDefined() or prim.IsInstanceProxy():
                return
            if prim.GetPath() in lights:
                if not prim.HasAPI(UsdLux.LightAPI):
                    for c in prim.GetAllChildren():
                        hide(c)
            elif prim.IsA(UsdGeom.Imageable):
                invisible(prim)
            else:                                     # a typeless prim has no visibility: hide what's in it
                for c in prim.GetAllChildren():
                    hide(c)

        with Sdf.ChangeBlock():
            for a in along | {root}:
                for c in st.GetPrimAtPath(a).GetAllChildren():
                    if c.GetPath() not in keep:
                        hide(c)

    # ------------------------------------------------------------------ views
    def fill_graph(self):
        self.apply_override()
        self.graph_view.display(self.graph, self.doc.path)

    def fill_scene(self):
        stage = self.get_stage()
        self.scene.set_stage(stage, check_kinds=not self.is_fragment())
        explore = self.explores_variants()
        self.variants.set_stage(stage if explore else None)
        self.variants.setVisible(explore and bool(self.variants.rows))    # nothing to explore: no panel
        self.fill_viewport()

    def is_fragment(self):
        """The open file is part of a fragment: its hierarchy is only whole in the entity it lands in."""
        p = self.graph.project if self.doc else None
        return bool(p) and p.rel(self.doc.path).split("/")[0] == p.fragments_dir

    def explores_variants(self):
        """Variants are explored on one asset: an asset entity, or a fragment of a type that lands on an asset
        (geo, binding, look) or on nothing (mtl, node graph). A set, a shot and the fragments that land in
        them (placement, scatter, light rig, camera, render) have already chosen their assets' variants."""
        p = self.graph.project if self.doc else None
        if not p:
            return True
        parts = p.rel(self.doc.path).split("/")
        if parts[0] == p.fragments_dir:
            if len(parts) < 2 or parts[1] not in p.types:
                return True
            lands = p.types[parts[1]].get("lands") or {}
            return not lands or "asset" in lands
        return p.tier_of(self.doc.path) not in ("set", "shot")

    def fill_viewport(self):
        if self.viewport is None and self.view_error is None:
            from viewport import available
            ok, why = available()
            if ok:
                try:
                    from viewport import Viewport
                    self.viewport = Viewport()
                    self.viewport.primPicked.connect(self.picked_in_viewport)
                    self.view_lay.removeWidget(self.view_placeholder)
                    self.view_placeholder.hide()
                    self.view_lay.addWidget(self.viewport)
                except Exception as ex:
                    self.view_error = f"usdview's viewport could not start: {ex}"
            else:
                self.view_error = why
            if self.view_error:
                self.view_placeholder.setText(f"No 3D viewport.\n\n{self.view_error}")
        if self.viewport:
            self.viewport.set_stage(self.get_stage(), frame=self.frame_next, new_doc=getattr(self, "new_doc", False))
            self.frame_next = self.new_doc = False

    def fill_source(self):
        if self.doc.editable:
            self.source.set_text(self.doc.path, self.doc.text())
        else:
            node = self.graph.node(self.doc.path)
            text, note = insp.layer_text(self.doc.path, node.info.get("size", 0))
            self.source.set_text(self.doc.path, text, note)

    # ------------------------------------------------------------------ picking
    def file_picked(self, path):
        self.picked_file = path or None
        if self.view_index == GRAPH:
            self.fill_inspector()

    def prim_picked(self, path):
        if self.viewport:
            self.viewport.select(path)
        if self.view_index == SCENE:
            self.fill_inspector()

    def picked_in_viewport(self, path):
        if path:
            self.scene.select(path)
        else:
            self.scene.deselect()                    # a click on empty space

    def set_variant(self, prim_path, vset, value):
        if not self.stage or not value:
            return
        prim = self.stage.GetPrimAtPath(prim_path)
        if not prim:
            return
        with Usd.EditContext(self.stage, self.stage.GetSessionLayer()):
            prim.GetVariantSets().GetVariantSet(vset).SetVariantSelection(value)
        self.session_changed()                      # the selection stays what it was: no highlight

    def reset_variants(self):
        if self.stage:
            self.stage.GetSessionLayer().Clear()
            self.write_view()                        # turned off and isolated aren't variants: they stay
            self.session_changed()

    def session_changed(self, keep=None):
        """A variant was shown or reset: the tree, the variants and the view follow; nothing is written."""
        self.scene.set_stage(self.stage, keep=keep, check_kinds=not self.is_fragment())
        self.variants.set_stage(self.stage)
        if self.viewport:
            self.viewport.refresh()               # bounds too: usdview's cache doesn't see a variant change
        self.fill_inspector()

    def show_checks(self):
        self.set_view(EDIT)
        self.detailsRequested.emit(True)

    def set_history(self, back, forward):
        self.back_btn.setEnabled(back)
        self.fwd_btn.setEnabled(forward)

    def close_renderer(self):
        if self.proxy:
            self.proxy.shut()
        if self.viewport:
            self.viewport.close_renderer()
