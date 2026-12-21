"""The Scene view: the prim hierarchy a file composes into, styled like Houdini's Scene Graph Tree.

Each prim carries the icon Solaris gives its type; on an Xform, a Scope or a typeless prim with a kind, the
kind's stars stand in. The name says how the prim arrives, as Houdini 22's Scene Graph Tree does. Colour says
what it is: light blue an instanceable prim, dark blue a prim inside an instance, yellow a loaded payload and
orange an unloaded one, green another composition arc (a reference, inherit or specialize). Bold and italic
say whether a payload is loaded: bold when it is, bold italic when not. They stack, so an instance with an
unloaded payload is bold italic light blue. A deactivated prim is italic. A kind the
model hierarchy doesn't allow shows red, as "! kind", in the Kind column. Rows alternate in shade, and the
Type, Children and Kind columns take the name's colour, as in Houdini. Variant sets show as pills with their
selection.

Legend, like Houdini's Show Legend, lists what the colours and styles mean under the tree.

Each row has Houdini's power button and isolate star. Both are viewer state, owned by the stage and kept in
its session layer for this session only, as visibility, so the tree keeps every prim: off hides the prim,
the stars hide everything that leads to no starred prim. Clicking them doesn't pick the row.

A file opens the way usd-refgraph opens it: everything expanded, except materials (over their shaders) and
any component below the top of the stage. An asset opens whole; a set or shot opens as its list of assets.
"""
from PySide6.QtCore import QEvent, QObject, QRect, QSettings, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFont, QFontMetrics
from PySide6.QtWidgets import (QComboBox, QHBoxLayout, QHeaderView, QLabel, QPushButton, QSizePolicy, QStyle,
                               QStyledItemDelegate,
                               QStyleOptionViewItem, QTreeWidget,
                               QTreeWidgetItem, QVBoxLayout, QWidget)

from pxr import Sdf, Usd

import theme

FLAGS = Qt.UserRole + 1        # [(icon name, text, tooltip, greyed)]: the variant pills after the name
PATH = Qt.UserRole
COLUMNS = ["Scene Graph Path", "Primitive Type", "Children", "Kind"]
SCENE_FONT_PX = 12          # compact, like Houdini's: deep names fit
SCENE_ROW_H = 20
SCENE_ICON = 14
SCENE_INDENT = 20         # a child's arrow sits right under its parent's icon (measured, with no padding left of the icon)
TYPE_COL, COUNT_COL, KIND_COL = 1, 2, 3
ACTIVE_COL, STAR_COL = 4, 5      # Houdini's power button and isolate star: viewer only, never written
TOGGLE_COLS = (ACTIVE_COL, STAR_COL)
KIND = Qt.UserRole + 3
MODEL_KINDS = ("component", "group", "assembly")


def invalid_kind(prim, kind):
    """Why prim's kind breaks USD's model hierarchy, or "" when it doesn't."""
    if kind not in MODEL_KINDS:
        return ""
    parent = prim.GetParent()
    if not parent or parent.IsPseudoRoot() or Usd.ModelAPI(parent).IsGroup():
        return ""
    if Usd.ModelAPI(parent).GetKind() == "component":
        return f"A {kind} inside a component is not a model: a component holds no models."
    return (f"Its parent, {parent.GetName()}, is not a group, so this {kind} is not a model: "
            "the model hierarchy has to run unbroken from the top down.")


class FlagDelegate(QStyledItemDelegate):
    """Paints a prim row: its icon and name, then its flags right after the name (Houdini icons, and the
    variant pill with its selection). When the row is narrow, pills drop their text first, then the name
    gives way."""

    def _flag_widths(self, flags, fm, compact):
        return [18 if (compact or not t) else 12 + 9 + fm.horizontalAdvance(t) + 12 for _, t, _, _ in flags]

    def paint(self, p, option, index):
        flags = index.data(FLAGS) or []
        opt = QStyleOptionViewItem(option)
        self.initStyleOption(opt, index)
        f = QFont(option.font)
        f.setPixelSize(11)
        fm = QFontMetrics(f)
        r = option.rect
        name_w = super().sizeHint(option, index).width() + 4     # what the icon and name take, as Qt lays them
        compact = False
        widths = self._flag_widths(flags, fm, False)
        if flags and name_w + sum(widths) > r.width():
            compact = True
            widths = self._flag_widths(flags, fm, True)
        flags_w = sum(widths) + (4 if flags else 0)
        name_area = max(40, min(name_w, r.width() - flags_w))
        if option.state & QStyle.State_Selected:
            p.fillRect(r, QColor(theme.ACCENT))
        elif option.state & QStyle.State_MouseOver:
            p.fillRect(r, QColor(theme.BG3))
        elif option.features & QStyleOptionViewItem.Alternate:
            p.fillRect(r, QColor(theme.SCENE_ROW_ALT))
        opt.rect = QRect(r.x(), r.y(), name_area, r.height())
        opt.state &= ~QStyle.State_HasFocus
        super().paint(p, opt, index)
        x = r.x() + name_area
        cy = r.center().y()
        p.save()
        p.setFont(f)
        for (name, text, _tip, grey), w in zip(flags, widths):
            if x + w > r.right() + 2:
                break
            p.setOpacity(0.35 if grey else 1.0)
            if text and not compact:
                p.setPen(Qt.NoPen)
                p.setBrush(QColor(theme.BG4))
                p.drawRoundedRect(QRect(x, cy - 8, w - 4, 16), 8, 8)
                theme.houdini_icon(name).paint(p, x + 5, cy - 6, 12, 12)
                p.setPen(QColor(theme.FG1))
                p.drawText(QRect(x + 21, cy - 8, w - 25, 16), Qt.AlignVCenter | Qt.AlignLeft, text)
            else:
                theme.houdini_icon(name).paint(p, x, cy - 7, 14, 14)
            x += w
        p.restore()

    def sizeHint(self, option, index):
        size = super().sizeHint(option, index)
        return QSize(size.width(), SCENE_ROW_H)

    def helpEvent(self, event, view, option, index):
        flags = index.data(FLAGS) or []
        if flags:
            from PySide6.QtWidgets import QToolTip
            QToolTip.showText(event.globalPos(), index.data(Qt.ToolTipRole) + "\n\n" +
                              "\n".join(t for _, _, t, _ in flags), view)
            return True
        return super().helpEvent(event, view, option, index)


# The legend: (colour, label, bold, italic, tooltip), in three columns as Houdini lays its out
LEGEND = ((theme.SCENE_PAYLOAD, "Loaded payload", True, False, "A prim with a payload, loaded"),
          (theme.SCENE_PAYLOAD_UNLOADED, "Unloaded payload", True, True, "A prim with a payload, not loaded"),
          (theme.SCENE_INSTANCE, "Instanceable", False, False, "An instanceable prim, sharing a prototype"),
          (theme.SCENE_PROXY, "Inside an instance", False, False, "An instance proxy: read-only"),
          (theme.SCENE_ARC, "Other arc", False, False, "A reference, inherit or specialize"),
          (theme.FG3, "Class", False, False, "A class prim"),
          (theme.FG1, "Deactivated", False, True, "A deactivated prim"),
          (theme.SCENE_INVALID, "! Invalid kind", True, False,
           "In the Kind column: a kind that breaks the model hierarchy"))


def legend_widget():
    from PySide6.QtWidgets import QGridLayout
    w = QWidget(objectName="legend")
    g = QGridLayout(w)
    g.setContentsMargins(2, 4, 2, 0)
    g.setHorizontalSpacing(14)
    g.setVerticalSpacing(3)
    rows = (len(LEGEND) + 2) // 3
    for i, (colour, text, bold, italic, tip) in enumerate(LEGEND):
        style = f"color:{colour};" + ("font-weight:600;" if bold else "") + ("font-style:italic;" if italic else "")
        lab = QLabel(f"<span style='color:{colour}'>■</span>&nbsp;&nbsp;<span style='{style}'>{text}</span>")
        lab.setStyleSheet(f"font-size: {SCENE_FONT_PX - 1}px;")
        lab.setToolTip(tip)
        g.addWidget(lab, i % rows, i // rows)
    g.setColumnStretch(3, 1)
    return w


class EmptyClick(QObject):
    """Calls cleared() when a press in a tree lands on no row."""

    def __init__(self, tree, cleared):
        super().__init__(tree)
        self.tree, self.cleared = tree, cleared
        tree.viewport().installEventFilter(self)

    def eventFilter(self, obj, event):
        if event.type() == QEvent.MouseButtonPress and self.tree.itemAt(event.position().toPoint()) is None:
            self.cleared()
            return True
        return False


class ToggleClick(QObject):
    """A click on a row's power button or star toggles it, without picking the row."""

    def __init__(self, tree, toggled):
        super().__init__(tree)
        self.tree, self.toggled = tree, toggled
        tree.viewport().installEventFilter(self)

    def eventFilter(self, obj, event):
        if event.type() not in (QEvent.MouseButtonPress, QEvent.MouseButtonRelease, QEvent.MouseButtonDblClick):
            return False
        pos = event.position().toPoint()
        it = self.tree.itemAt(pos)
        col = self.tree.columnAt(pos.x())
        if it is None or col not in TOGGLE_COLS:
            return False
        if event.type() == QEvent.MouseButtonPress and event.button() == Qt.LeftButton and it.data(col, PATH):
            self.toggled(col, it.data(col, PATH))
        return True


class SceneView(QWidget):
    """primSelected(path or "") when a prim is picked; payloadsChanged(bool) when the toggle flips;
    activeToggled(path) and starToggled(path) from the power buttons and stars; viewCleared(column) when
    the power or star header is clicked, to clear that column.
    off and stars are the paths turned off and isolated: the stage owns them, the tree draws them."""

    primSelected = Signal(str)
    payloadsChanged = Signal(bool)
    activeToggled = Signal(str)
    starToggled = Signal(str)
    viewCleared = Signal(int)          # the column whose header was clicked: every power button, or every star

    def __init__(self):
        super().__init__()
        self.stage = None
        self.items = {}
        self.expanded = {}                       # per root layer: paths left open, kept across rebuilds
        self.off, self.stars = set(), set()
        v = QVBoxLayout(self)
        v.setContentsMargins(12, 8, 12, 8)
        v.setSpacing(6)
        bar = QHBoxLayout()
        bar.setSpacing(6)
        bar.addStretch()
        self.payloads = QPushButton("Payloads", objectName="toggle")
        self.payloads.setCheckable(True)
        self.payloads.setChecked(True)
        self.payloads.setToolTip("Load payloads. Off is faster on a heavy shot; an unloaded payload's name is italic.")
        self.payloads.toggled.connect(self.payloadsChanged.emit)
        bar.addWidget(self.payloads)
        for text, fn in (("Expand all", self.expand_all), ("Collapse all", self.collapse_all)):
            b = QPushButton(text, objectName="ghost")
            b.clicked.connect(fn)
            bar.addWidget(b)
        self.legend_btn = QPushButton("Legend", objectName="toggle")
        self.legend_btn.setCheckable(True)
        self.legend_btn.setToolTip("What the colours and styles in the tree mean")
        bar.addWidget(self.legend_btn)
        v.addLayout(bar)
        self.tree = QTreeWidget(objectName="scene")
        self.tree.setColumnCount(len(COLUMNS) + len(TOGGLE_COLS))
        self.tree.setHeaderLabels(COLUMNS + [""] * len(TOGGLE_COLS))
        hi = self.tree.headerItem()
        hi.setIcon(ACTIVE_COL, theme.toggle_icon("power", True))
        hi.setToolTip(ACTIVE_COL, "Turn prims off: hidden in the viewport only, never in a file.\n"
                                  "Click here to turn every prim back on.")
        hi.setIcon(STAR_COL, theme.toggle_icon("star", True))
        hi.setToolTip(STAR_COL, "Isolate: the viewport shows only starred prims. Star as many as you like.\n"
                                "Click here to clear every star.")
        f = QFont(self.tree.font())
        f.setPixelSize(SCENE_FONT_PX)
        self.tree.setFont(f)
        self.tree.setIconSize(QSize(SCENE_ICON, SCENE_ICON))
        head = self.tree.header()
        head.setStretchLastSection(False)
        head.setSectionResizeMode(0, QHeaderView.Stretch)
        for c, w in ((TYPE_COL, 66), (COUNT_COL, 38), (KIND_COL, 82)):        # narrow: the names get the room
            head.setSectionResizeMode(c, QHeaderView.Interactive)
            self.tree.setColumnWidth(c, w)
        for c in TOGGLE_COLS:
            head.setSectionResizeMode(c, QHeaderView.Fixed)
            self.tree.setColumnWidth(c, 22)
        head.setSectionsClickable(True)                          # the power and star headers clear their column
        head.sectionClicked.connect(lambda c: c in TOGGLE_COLS and self.viewCleared.emit(c))
        head.setContextMenuPolicy(Qt.CustomContextMenu)          # right-click: show or hide the columns
        head.customContextMenuRequested.connect(self._column_menu)
        hidden = QSettings("Myreze", "Workbench").value("scene/hidden_columns", []) or []
        for c in range(1, len(COLUMNS)):
            self.tree.setColumnHidden(c, COLUMNS[c] in hidden)
        self.tree.setAlternatingRowColors(True)
        self.tree.setIndentation(SCENE_INDENT)
        self.tree.setUniformRowHeights(True)
        self.tree.setItemDelegateForColumn(0, FlagDelegate(self.tree))
        self.tree.setMouseTracking(True)
        self.tree.currentItemChanged.connect(self._current)
        self._empty_click = EmptyClick(self.tree, self.deselect)
        self._toggle_click = ToggleClick(self.tree, lambda col, path: (self.activeToggled if col == ACTIVE_COL
                                                                       else self.starToggled).emit(path))
        v.addWidget(self.tree, 1)
        self.legend = legend_widget()
        v.addWidget(self.legend)
        shown = QSettings("Myreze", "Workbench").value("scene/legend", False) in (True, "true")
        self.legend_btn.setChecked(shown)
        self.legend.setVisible(shown)
        self.legend_btn.toggled.connect(self._show_legend)

    def _show_legend(self, on):
        self.legend.setVisible(on)
        QSettings("Myreze", "Workbench").setValue("scene/legend", on)

    def _column_menu(self, pos):
        from PySide6.QtWidgets import QMenu
        menu = QMenu(self)
        for c in range(1, len(COLUMNS)):
            a = menu.addAction(COLUMNS[c])
            a.setCheckable(True)
            a.setChecked(not self.tree.isColumnHidden(c))
            a.toggled.connect(lambda on, c=c: self._show_column(c, on))
        menu.exec(self.tree.header().mapToGlobal(pos))

    def _show_column(self, c, on):
        self.tree.setColumnHidden(c, not on)
        QSettings("Myreze", "Workbench").setValue(
            "scene/hidden_columns", [COLUMNS[i] for i in range(1, len(COLUMNS)) if self.tree.isColumnHidden(i)])

    # ------------------------------------------------------------------ fill
    def set_stage(self, stage, keep=None, check_kinds=True):
        """Show stage's prims. keep is a prim path to select again, if it's still there. check_kinds marks
        kinds that break the model hierarchy; off for a fragment, whose /Root carries no kind by design,
        so only the entity it lands in has a hierarchy to check."""
        self.check_kinds = check_kinds
        root_key = stage.GetRootLayer().identifier if stage else None
        if self.stage is not None and self.items:     # a prim turned off takes its children's state along
            gone = self.expanded.get(self._root_key, set()) - set(self.items)
            self.expanded[self._root_key] = {p for p, it in self.items.items() if it.isExpanded()} | gone
        self.stage = stage
        self._root_key = root_key
        cur = self.tree.currentItem()
        keep = keep or (cur.data(0, PATH) if cur else None)
        self.tree.blockSignals(True)
        self.tree.clear()
        self.items = {}
        if stage is None:
            self.tree.blockSignals(False)
            return
        n = 0
        for top in stage.GetPseudoRoot().GetAllChildren():
            n += self._add(top, None)
        opened = self.expanded.get(root_key)
        if opened is not None:
            for path, it in self.items.items():
                it.setExpanded(path in opened)
        else:
            self.open_initial()
        self.tree.blockSignals(False)
        default = ("/" + stage.GetRootLayer().defaultPrim) if stage.GetRootLayer().defaultPrim else None
        target = keep if keep in self.items else None
        if target:
            self.tree.setCurrentItem(self.items[target])
            self.tree.scrollToItem(self.items[target])
        elif default in self.items:
            self.tree.scrollToItem(self.items[default])
        unloaded = sum(1 for p in stage.Traverse(Usd.PrimAllPrimsPredicate) if p.HasAuthoredPayloads() and not p.IsLoaded())
        self.payloads.setToolTip(f"Load payloads. Off is faster on a heavy shot. {n} prims"
                                 + (f", {unloaded} payload{'' if unloaded == 1 else 's'} not loaded" if unloaded else ""))

    def _toggles(self, it):
        path = it.data(ACTIVE_COL, PATH)
        if not path:
            return
        off = path in self.off
        it.setIcon(ACTIVE_COL, theme.toggle_icon("power", not off))
        it.setToolTip(ACTIVE_COL, "Turned off in the viewport. Click to turn it back on." if off else
                      "Click to hide it in the viewport. The tree and the files don't change.")
        starred = path in self.stars
        it.setIcon(STAR_COL, theme.toggle_icon("star", starred))
        it.setToolTip(STAR_COL, "Isolated. Click to stop isolating it." if starred else
                      "Click to isolate it: the viewport shows only starred prims.")

    def refresh_toggles(self):
        """The power buttons and stars, redrawn in place: the rows, scroll and selection stay."""
        for it in self.items.values():
            self._toggles(it)

    def _is_material(self, it):
        return it.data(0, Qt.UserRole + 2) == "Material"

    def open_initial(self):
        """Open the tree as usd-refgraph does: everything, except materials and components below the top
        of the stage, and nothing inside those. An asset opens whole; a set opens as its list of assets."""
        def visit(it, top):
            closed = self._is_material(it) or (not top and it.data(0, KIND) == "component")
            it.setExpanded(not closed and it.childCount() > 0)
            if not closed:
                for i in range(it.childCount()):
                    visit(it.child(i), False)
        for i in range(self.tree.topLevelItemCount()):
            visit(self.tree.topLevelItem(i), True)

    def _add(self, prim, parent):
        type_name = prim.GetTypeName()
        kind = Usd.ModelAPI(prim).GetKind()
        pred = Usd.TraverseInstanceProxies(Usd.PrimAllPrimsPredicate) if prim.IsInstance() else Usd.PrimAllPrimsPredicate
        children = list(prim.GetFilteredChildren(pred) if prim.IsInstance() else prim.GetAllChildren())
        bad_kind = invalid_kind(prim, kind) if getattr(self, "check_kinds", True) else ""
        it = QTreeWidgetItem([prim.GetName(), type_name, str(len(children)) if children else "",
                              (f"! {kind}" if bad_kind else kind)])
        it.setTextAlignment(COUNT_COL, Qt.AlignRight | Qt.AlignVCenter)
        it.setData(0, PATH, str(prim.GetPath()))
        it.setData(0, Qt.UserRole + 2, type_name)
        it.setData(0, KIND, kind)
        it.setIcon(0, theme.houdini_icon(theme.prim_icon_name(type_name, kind)))
        f = QFont(self.tree.font())                 # the item's own font is the app's, not the tree's
        spec = prim.GetSpecifier()
        arrives, colour = [], None
        payload = prim.HasAuthoredPayloads()
        loaded = prim.IsLoaded()
        if prim.IsInstanceProxy():
            arrives.append("inside an instance: read-only, overrides here are ignored")
            colour = theme.SCENE_PROXY
        elif prim.IsInstance():
            arrives.append("instanceable, sharing a prototype")
            colour = theme.SCENE_INSTANCE
        elif payload:
            colour = theme.SCENE_PAYLOAD if loaded else theme.SCENE_PAYLOAD_UNLOADED
        elif prim.HasAuthoredReferences() or prim.HasAuthoredInherits() or prim.HasAuthoredSpecializes():
            arrives.append("reference" if prim.HasAuthoredReferences() else "inherit or specialize")
            colour = theme.SCENE_ARC
        elif spec == Sdf.SpecifierClass:
            arrives.append("class")
            colour = theme.FG3
        if payload:                                    # bold and italic say loaded or not, on any colour
            arrives.append("payload, loaded" if loaded else "payload, not loaded")
            f.setBold(True)
            f.setItalic(not loaded)
        if prim.IsInstanceProxy() and not loaded:
            f.setItalic(True)
        if not prim.IsActive():
            arrives.append("deactivated")
            f.setItalic(True)
        for c in range(len(COLUMNS)):
            it.setFont(c, f)
            if colour:
                it.setForeground(c, QColor(colour))
            elif c:
                it.setForeground(c, QColor(theme.FG2))
        if bad_kind:
            it.setForeground(KIND_COL, QColor(theme.SCENE_INVALID))
            bold = QFont(f)
            bold.setBold(True)
            it.setFont(KIND_COL, bold)
            it.setToolTip(KIND_COL, bad_kind)
        flags = []
        vsets = prim.GetVariantSets()
        for name in vsets.GetNames():
            sel = vsets.GetVariantSet(name).GetVariantSelection()
            flags.append(("LOP__setvariant", f"{name} = {sel}" if sel else name,
                          f"Variant set {name}, {sel or 'nothing'} selected", False))
        if flags:
            it.setData(0, FLAGS, flags)
        tip = [str(prim.GetPath()), type_name or "(typeless)"]
        if kind:
            tip.append(f"kind {kind}")
        tip += arrives
        if spec == Sdf.SpecifierOver:
            tip.append("over: adds opinions to a prim defined elsewhere")
        if not prim.IsActive():
            tip.append("deactivated")
        it.setToolTip(0, "\n".join(tip))
        if not prim.IsInstanceProxy():           # inside an instance nothing can be changed: no buttons
            it.setData(ACTIVE_COL, PATH, str(prim.GetPath()))
            it.setData(STAR_COL, PATH, str(prim.GetPath()))
            self._toggles(it)
        (parent.addChild(it) if parent is not None else self.tree.addTopLevelItem(it))
        self.items[str(prim.GetPath())] = it
        n = 1
        for c in children:
            n += self._add(c, it)
        return n

    # ------------------------------------------------------------------ actions
    def expand_all(self):
        for it in self.items.values():
            if not self._is_material(it):
                it.setExpanded(True)

    def open_default(self):
        self.open_initial()

    def collapse_all(self):
        for it in self.items.values():
            it.setExpanded(False)
        for i in range(self.tree.topLevelItemCount()):
            self.tree.topLevelItem(i).setExpanded(True)

    def select(self, path):
        it = self.items.get(path)
        if it:
            self.tree.setCurrentItem(it)
            self.tree.scrollToItem(it)

    def deselect(self):
        """Nothing picked: the tree, the details panel and the viewport's highlight all clear."""
        self.tree.clearSelection()
        self.tree.setCurrentItem(None)          # emits primSelected("") through currentItemChanged

    def current_path(self):
        it = self.tree.currentItem()
        return it.data(0, PATH) if it else ""

    def _current(self, item, _prev):
        self.primSelected.emit(item.data(0, PATH) if item else "")


# ---------------------------------------------------------------------------------------- variants
class VariantsPanel(QWidget):
    """Every variant set in the stage, to explore: a menu and ‹ › steps per set. Choices go into the session
    layer: they change what you see, never a file. chosen(prim, set, value); reset() puts every choice back
    to what the files say."""

    chosen = Signal(str, str, str)
    reset = Signal()
    LIMIT = 150

    def __init__(self):
        super().__init__()
        from PySide6.QtWidgets import QGridLayout, QLineEdit, QScrollArea, QFrame
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 6, 0, 0)
        v.setSpacing(4)
        head = QHBoxLayout()
        self.title = QLabel("Variants", objectName="cardTitle")
        head.addWidget(self.title)
        head.addStretch()
        self.reset_btn = QPushButton("Reset", objectName="ghost")
        self.reset_btn.setToolTip("Back to the selections the files make")
        self.reset_btn.clicked.connect(self.reset.emit)
        head.addWidget(self.reset_btn)
        v.addLayout(head)
        self.title.setToolTip("For looking only: nothing is saved. To keep a choice, set it in Compose")
        self.filter = QLineEdit(placeholderText="Filter prims or sets")
        self.filter.setClearButtonEnabled(True)
        self.filter.textChanged.connect(lambda _t: self._fill())
        v.addWidget(self.filter)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.NoFrame)
        self.scroll.setStyleSheet("QScrollArea, QScrollArea > QWidget > QWidget { background: transparent; }")
        v.addWidget(self.scroll, 1)
        self._grid_cls = QGridLayout
        self.rows = []
        self.stage = None

    def set_stage(self, stage):
        self.stage = stage
        self.rows = []
        if stage is not None:
            session = stage.GetSessionLayer()
            pred = Usd.TraverseInstanceProxies(Usd.PrimDefaultPredicate)
            for prim in stage.Traverse(pred):
                vsets = prim.GetVariantSets()
                for name in vsets.GetNames():
                    vs = vsets.GetVariantSet(name)
                    spec = session.GetPrimAtPath(prim.GetPath())
                    mine = bool(spec and name in spec.variantSelections)
                    self.rows.append((str(prim.GetPath()), prim.GetName(), name, vs.GetVariantNames(),
                                      vs.GetVariantSelection(), mine, prim.IsInstanceProxy()))
        n = len(self.rows)
        changed = sum(1 for r in self.rows if r[5])
        self.reset_btn.setEnabled(changed > 0)
        self.filter.setVisible(n > 8)
        self._fill()

    def _fill(self):
        body = QWidget()
        grid = self._grid_cls(body)
        grid.setContentsMargins(0, 0, 4, 0)
        grid.setHorizontalSpacing(6)
        grid.setVerticalSpacing(4)
        words = self.filter.text().lower().split()
        shown = 0
        for path, name, vset, names, sel, mine, proxy in self.rows:
            if words and not all(w in f"{path} {vset}".lower() for w in words):
                continue
            if shown >= self.LIMIT:
                more = QLabel("…", objectName="hint")
                more.setToolTip(f"Only the first {self.LIMIT} are listed: filter to narrow it down")
                grid.addWidget(more, shown, 0, 1, 5)
                break
            label = QLabel(f"{name} <span style='color:{theme.FG3}'>{vset}</span>")
            label.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
            label.setMinimumWidth(60)
            label.setToolTip(f"{path}\nvariant set {vset}" + ("\n(inside an instance)" if proxy else ""))
            mark = QLabel("●" if mine else "")
            mark.setStyleSheet(f"color: {theme.ACCENT};")
            mark.setToolTip("Changed here (session only)" if mine else "")
            mark.setFixedWidth(10)
            combo = QComboBox()
            combo.addItems(names)
            combo.setCurrentText(sel)
            combo.setMinimumWidth(110)
            combo.setMaximumWidth(170)
            combo.currentTextChanged.connect(lambda value, p=path, s=vset: self.chosen.emit(p, s, value))
            prev = QPushButton("‹", objectName="ghost")
            nxt = QPushButton("›", objectName="ghost")
            for b, step in ((prev, -1), (nxt, 1)):
                b.setFixedWidth(26)
                b.setToolTip("Previous variant" if step < 0 else "Next variant")
                b.setEnabled(len(names) > 1)
                b.clicked.connect(lambda _=False, p=path, s=vset, ns=names, c=combo, d=step:
                                  self.chosen.emit(p, s, ns[(ns.index(c.currentText()) + d) % len(ns)]
                                                   if c.currentText() in ns else ns[0]))
            grid.addWidget(mark, shown, 0)
            grid.addWidget(label, shown, 1)
            grid.addWidget(combo, shown, 2)
            grid.addWidget(prev, shown, 3)
            grid.addWidget(nxt, shown, 4)
            shown += 1
        grid.setColumnStretch(1, 1)
        grid.setRowStretch(max(shown, 1) + 1, 1)
        self.scroll.setWidget(body)
