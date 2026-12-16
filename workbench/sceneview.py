"""The Scene view: the prim hierarchy a file composes into, in Houdini's visual language (as usd-refgraph).

Each prim carries the icon Solaris's Scene Graph Tree gives its type; on an Xform, a Scope or a typeless
prim with a kind, the kind's stars stand in. Flags say what is authored on the prim: Houdini's Reference
and Set Variant icons (with the selection), the payload icon (greyed while unloaded) and the instance
icon. Overs are italic, classes grey, deactivated prims struck through. Connector lines run from each
open prim down to its children. Materials stay closed over their shaders until opened.
"""
from PySide6.QtCore import QRect, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFont, QFontMetrics
from PySide6.QtWidgets import (QComboBox, QHBoxLayout, QLabel, QPushButton, QSizePolicy, QStyle, QStyledItemDelegate,
                               QStyleOptionViewItem, QTreeWidget,
                               QTreeWidgetItem, QVBoxLayout, QWidget)

from pxr import Sdf, Usd

import theme

FLAGS = Qt.UserRole + 1        # [(icon name, text, tooltip, greyed)]
PATH = Qt.UserRole


class FlagDelegate(QStyledItemDelegate):
    """Paints a prim row: its icon and name, then its flags right after the name (Houdini icons, and the
    variant pill with its selection). When the row is narrow, pills drop their text first, then the name
    gives way."""

    def _flag_widths(self, flags, fm, compact):
        return [18 if (compact or not t) else 14 + 4 + fm.horizontalAdvance(t) + 14 for _, t, _, _ in flags]

    def paint(self, p, option, index):
        flags = index.data(FLAGS) or []
        opt = QStyleOptionViewItem(option)
        self.initStyleOption(opt, index)
        f = QFont(option.font)
        f.setPixelSize(11)
        fm = QFontMetrics(f)
        r = option.rect
        name_w = 24 + QFontMetrics(opt.font).horizontalAdvance(opt.text) + 10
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
                p.drawRoundedRect(QRect(x, cy - 9, w - 4, 18), 9, 9)
                theme.houdini_icon(name).paint(p, x + 5, cy - 7, 14, 14)
                p.setPen(QColor(theme.FG1))
                p.drawText(QRect(x + 23, cy - 9, w - 27, 18), Qt.AlignVCenter | Qt.AlignLeft, text)
            else:
                theme.houdini_icon(name).paint(p, x, cy - 7, 14, 14)
            x += w
        p.restore()

    def sizeHint(self, option, index):
        size = super().sizeHint(option, index)
        return QSize(size.width(), max(size.height(), 24))

    def helpEvent(self, event, view, option, index):
        flags = index.data(FLAGS) or []
        if flags:
            from PySide6.QtWidgets import QToolTip
            QToolTip.showText(event.globalPos(), index.data(Qt.ToolTipRole) + "\n\n" +
                              "\n".join(t for _, _, t, _ in flags), view)
            return True
        return super().helpEvent(event, view, option, index)


class SceneView(QWidget):
    """primSelected(path or "") when a prim is picked; payloadsChanged(bool) when the toggle flips."""

    primSelected = Signal(str)
    payloadsChanged = Signal(bool)

    def __init__(self):
        super().__init__()
        self.stage = None
        self.items = {}
        self.expanded = {}                       # per root layer: paths left open, kept across rebuilds
        v = QVBoxLayout(self)
        v.setContentsMargins(12, 8, 12, 8)
        v.setSpacing(6)
        bar = QHBoxLayout()
        bar.setSpacing(6)
        self.count = QLabel(objectName="cardTitle")
        bar.addWidget(self.count)
        bar.addStretch()
        self.payloads = QPushButton("Payloads", objectName="toggle")
        self.payloads.setCheckable(True)
        self.payloads.setChecked(True)
        self.payloads.setToolTip("Load payloads. Off is faster on a heavy shot; unloaded payloads show a grey flag.")
        self.payloads.toggled.connect(self.payloadsChanged.emit)
        bar.addWidget(self.payloads)
        for text, fn in (("Expand all", self.expand_all), ("Collapse all", self.collapse_all)):
            b = QPushButton(text, objectName="ghost")
            b.clicked.connect(fn)
            bar.addWidget(b)
        v.addLayout(bar)
        self.tree = QTreeWidget(objectName="scene")
        self.tree.setHeaderHidden(True)
        self.tree.setColumnCount(1)
        self.tree.setIndentation(16)
        self.tree.setUniformRowHeights(True)
        self.tree.setItemDelegateForColumn(0, FlagDelegate(self.tree))
        self.tree.setMouseTracking(True)
        self.tree.currentItemChanged.connect(self._current)
        v.addWidget(self.tree, 1)
        self.note = QLabel("", objectName="hint", wordWrap=True)
        v.addWidget(self.note)

    # ------------------------------------------------------------------ fill
    def set_stage(self, stage, keep=None):
        """Show stage's prims. keep is a prim path to select again, if it's still there."""
        root_key = stage.GetRootLayer().identifier if stage else None
        if self.stage is not None and self.items:
            self.expanded[self._root_key] = {p for p, it in self.items.items() if it.isExpanded()}
        self.stage = stage
        self._root_key = root_key
        cur = self.tree.currentItem()
        keep = keep or (cur.data(0, PATH) if cur else None)
        self.tree.blockSignals(True)
        self.tree.clear()
        self.items = {}
        if stage is None:
            self.count.setText("")
            self.tree.blockSignals(False)
            return
        n = 0
        for top in stage.GetPseudoRoot().GetAllChildren():
            n += self._add(top, None)
        self.count.setText(f"{n} prim{'' if n == 1 else 's'}")
        opened = self.expanded.get(root_key)
        for path, it in self.items.items():
            if opened is not None:
                it.setExpanded(path in opened)
            else:                                      # first time: all open, except materials over shaders
                it.setExpanded(not self._is_material(it) and n < 3000)
        self.tree.blockSignals(False)
        default = ("/" + stage.GetRootLayer().defaultPrim) if stage.GetRootLayer().defaultPrim else None
        target = keep if keep in self.items else None
        if target:
            self.tree.setCurrentItem(self.items[target])
            self.tree.scrollToItem(self.items[target])
        elif default in self.items:
            self.tree.scrollToItem(self.items[default])
        unloaded = sum(1 for p in stage.Traverse(Usd.PrimAllPrimsPredicate) if p.HasAuthoredPayloads() and not p.IsLoaded())
        self.note.setText(f"{unloaded} payload{'' if unloaded == 1 else 's'} not loaded." if unloaded else "")

    def _is_material(self, it):
        return it.data(0, Qt.UserRole + 2) == "Material"

    def _add(self, prim, parent):
        type_name = prim.GetTypeName()
        kind = Usd.ModelAPI(prim).GetKind()
        it = QTreeWidgetItem([prim.GetName()])
        it.setData(0, PATH, str(prim.GetPath()))
        it.setData(0, Qt.UserRole + 2, type_name)
        it.setIcon(0, theme.houdini_icon(theme.prim_icon_name(type_name, kind)))
        f = it.font(0)
        spec = prim.GetSpecifier()
        if spec == Sdf.SpecifierOver:
            f.setItalic(True)
        if not prim.IsActive():
            f.setStrikeOut(True)
        it.setFont(0, f)
        if spec == Sdf.SpecifierClass or not prim.IsActive() or prim.IsInstanceProxy():
            it.setForeground(0, QColor(theme.FG3))
        flags = []
        vsets = prim.GetVariantSets()
        for name in vsets.GetNames():
            sel = vsets.GetVariantSet(name).GetVariantSelection()
            flags.append(("LOP__setvariant", f"{name} = {sel}" if sel else name,
                          f"Variant set {name}, {sel or 'nothing'} selected", False))
        if prim.HasAuthoredReferences():
            flags.append(("LOP__reference", "", "Has an authored reference", False))
        if prim.HasAuthoredPayloads():
            loaded = prim.IsLoaded()
            flags.append(("SCENEGRAPH__payloads", "", "Has a payload" + ("" if loaded else ", not loaded"), not loaded))
        if prim.IsInstance():
            flags.append(("SCENEGRAPH__primtype__instances", "", "Instanceable, sharing one prototype", False))
        if flags:
            it.setData(0, FLAGS, flags)
        tip = [str(prim.GetPath()), type_name or "(typeless)"]
        if kind:
            tip.append(f"kind {kind}")
        if spec == Sdf.SpecifierOver:
            tip.append("over: adds opinions to a prim defined elsewhere")
        if not prim.IsActive():
            tip.append("deactivated")
        it.setToolTip(0, "\n".join(tip))
        (parent.addChild(it) if parent is not None else self.tree.addTopLevelItem(it))
        self.items[str(prim.GetPath())] = it
        n = 1
        pred = Usd.TraverseInstanceProxies(Usd.PrimAllPrimsPredicate) if prim.IsInstance() else Usd.PrimAllPrimsPredicate
        children = prim.GetFilteredChildren(pred) if prim.IsInstance() else prim.GetAllChildren()
        for c in children:
            n += self._add(c, it)
        return n

    # ------------------------------------------------------------------ actions
    def expand_all(self):
        for it in self.items.values():
            if not self._is_material(it):
                it.setExpanded(True)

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
        self.hint = QLabel("For looking only: nothing is saved. To keep a choice, set it in Compose.",
                           objectName="hint", wordWrap=True)
        v.addWidget(self.hint)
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
        self.title.setText(f"Variants  {n}" if n else "Variants")
        self.reset_btn.setEnabled(changed > 0)
        self.reset_btn.setText(f"Reset {changed}" if changed else "Reset")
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
                more = QLabel("More than this; filter to narrow it down.", objectName="hint")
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
        if not self.rows:
            grid.addWidget(QLabel("This stage has no variant sets.", objectName="hint"), 0, 0, 1, 5)
        grid.setColumnStretch(1, 1)
        grid.setRowStretch(max(shown, 1) + 1, 1)
        self.scroll.setWidget(body)
