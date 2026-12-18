"""The workbench's editors: one per kind of file, each a panel in the workbench window.

  EntityEditor     an asset, set or shot: the ordered fragment list, landings, set, frame range, variants
  FrontDoorEditor  a fragment's front door, from its data files
  FileView         anything else (data files, textures, files outside a project): nothing to edit

Each editor keeps its model, its unsaved state and its own Save and Revert. What it would write is
offered to the workbench's shared pane through the Document interface: checks(), text() and
preview(), so the pane's checks, graph, prims, viewport and file text show the unsaved version.
Nothing is written until Save.
"""
import datetime
import os

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QColor, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QAbstractItemView, QApplication, QComboBox, QDialog, QDialogButtonBox, QDoubleSpinBox, QFormLayout, QFrame,
    QCheckBox, QGroupBox, QHBoxLayout, QHeaderView, QLabel, QLineEdit, QListWidget, QMessageBox, QPushButton,
    QSplitter, QTableWidget, QTableWidgetItem, QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget)

from entity_model import Entity, Project
from fragment_model import PURPOSES, FrontDoor

import theme  # noqa: E402

LEVEL = {k: (sym, QColor(c)) for k, (sym, c) in theme.LEVEL.items()}
STYLE = ""                       # the look lives in theme.py


def ask_new_entity(folder):
    """Dialog for a new entity in folder. Returns an Entity, or None."""
    project = Project.containing(folder)
    folder = os.path.abspath(folder)
    tier = project.tier_of(os.path.join(folder, "x.usda"))
    rel = project.rel(folder)
    if not tier or rel.split("/")[0] == project.fragments_dir:
        raise ValueError(f"New entities are made inside assets/, sets/ or shots/, not in {rel}.")
    if tier == "set" and rel != "sets":
        raise ValueError("Sets live directly in sets/.")
    if tier == "shot" and len(rel.split("/")) > 2:
        raise ValueError("Shots live in shots/<sequence>/.")
    seq = rel.split("/")[1] if tier == "shot" and len(rel.split("/")) == 2 else ""
    example = {"asset": "env-arch", "set": "set-courtyard", "shot": f"{seq or 'kilo'}-0010"}[tier]

    d = QDialog()
    d.setWindowTitle("New entity")
    lay = QVBoxLayout(d)
    head = QLabel(f"New {tier} in <b>{rel}</b>")
    lay.addWidget(head)
    name = QLineEdit(f"{seq}-" if seq else "")
    name.setPlaceholderText(example)
    lay.addWidget(name)
    msg = QLabel()
    msg.setWordWrap(True)
    msg.setObjectName("hint")
    lay.addWidget(msg)
    box = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
    lay.addWidget(box)
    box.accepted.connect(d.accept)
    box.rejected.connect(d.reject)
    result = {}

    def target(n):
        if tier == "shot" and not seq:                     # in shots/: the sequence folder comes from the name
            return os.path.join(folder, n.split("-")[0])
        return folder

    def update():
        n = name.text().strip()
        result.clear()
        ok = False
        if not n:
            msg.setText(f"For example {example}.")
        else:
            e = Entity.new(target(n), n)
            probs = e.name_problems()
            if os.path.exists(e.path):
                msg.setText(f"{project.rel(e.path)} already exists.")
            elif any(l == "error" for l, _ in probs):
                msg.setText(" ".join(m for _, m in probs))
            else:
                note = ("Note: " + " ".join(m for _, m in probs) + " ") if probs else ""
                msg.setText(note + f"Will be written to {project.rel(e.path)} when you save.")
                result["e"], ok = e, True
        box.button(QDialogButtonBox.Ok).setEnabled(ok)

    name.textChanged.connect(update)
    update()
    d.resize(460, 160)
    return result.get("e") if d.exec() == QDialog.Accepted else None


class Document(QWidget):
    """What the workbench needs from an editor."""
    updated = Signal()          # checks, text or preview changed (after a short pause in editing)
    stateChanged = Signal()     # the unsaved flag or the name changed
    saved = Signal(str)         # path written
    openRequested = Signal(str)  # a file or fragment folder to open in the workbench
    editable = True

    def __init__(self):
        super().__init__()
        self.dirty = False
        self._checks = []
        self._text = ""

    path = ""
    title = ""
    label = ""

    @property
    def project(self):
        return None

    def checks(self):
        """[(level, message)] from the last refresh."""
        return self._checks

    def text(self):
        """The file as Save would write it."""
        return self._text

    def preview(self, load=False):
        """(stage, layer) composed in memory as Save would write it, or None to read the file on disk."""
        return None

    def maybe_close(self):
        """Ask about unsaved changes. True if the editor may close."""
        if not self.dirty:
            return True
        r = QMessageBox.question(self, "Unsaved changes", f"Save {self.title} before closing?",
                                 QMessageBox.Save | QMessageBox.Discard | QMessageBox.Cancel)
        if r == QMessageBox.Cancel:
            return False
        if r == QMessageBox.Save:
            self.save()
            return not self.dirty
        return True

    def save(self):
        pass

    def make_chrome(self):
        """Labels and buttons the editor keeps its state in. The workbench's top bar shows them, so they
        aren't laid out here."""
        self.title_label = QLabel(self)
        self.chip = QLabel(self)
        self.subtitle = QLabel(self)
        self.status = QLabel(self)
        self.revert_btn = QPushButton("Revert", self)
        self.revert_btn.clicked.connect(self.revert)
        self.save_btn = QPushButton("Save", self)
        self.save_btn.clicked.connect(self.save)
        for w in (self.title_label, self.chip, self.subtitle, self.status, self.revert_btn, self.save_btn):
            w.hide()

    def summary(self):
        """One line about the file, for the top bar."""
        return self.subtitle.text() if hasattr(self, "subtitle") else ""

    def save_state(self):
        """(can save, level, message) for the top bar: level is "error", "warning" or ""."""
        if not self.editable:
            return False, "", ""
        msg = self.status.text()
        errors = any(lvl == "error" for lvl, _ in self._checks)
        warnings = any(lvl == "warning" for lvl, _ in self._checks)
        return self.save_btn.isEnabled(), "error" if errors else "warning" if warnings else "", msg

    def revert(self):
        pass

    def set_dirty(self, on):
        if on != self.dirty:
            self.dirty = on
            self.stateChanged.emit()


class EntityEditor(Document):
    def __init__(self, entity):
        super().__init__()
        self.e = entity
        self.dirty = not os.path.exists(entity.path)
        self.variant_rows = []
        self.timer = QTimer(self, singleShot=True, interval=150)
        self.timer.timeout.connect(self.refresh_outputs)
        self.build()
        self.load_into_widgets()

    # ------------------------------------------------------------------ layout
    def build(self):
        v = QVBoxLayout(self)
        v.setContentsMargins(14, 12, 10, 10)
        self.make_chrome()

        split = QSplitter(Qt.Horizontal)
        v.addWidget(split, 1)

        # fragment library
        lib = QWidget()
        lv = QVBoxLayout(lib)
        lv.setContentsMargins(0, 0, 6, 0)
        lv.addWidget(theme.section("Fragment library"))
        self.filter = QLineEdit(placeholderText="Filter fragments")
        self.filter.textChanged.connect(self.fill_library)
        lv.addWidget(self.filter)
        self.lib = QTreeWidget()
        self.lib.setHeaderLabels(["Fragment", "Arc"])
        self.lib.header().setSectionResizeMode(0, QHeaderView.Stretch)
        self.lib.header().setSectionResizeMode(1, QHeaderView.ResizeToContents)
        self.lib.header().setStretchLastSection(False)
        self.lib.itemDoubleClicked.connect(lambda *_: self.add_selected())
        self.lib.currentItemChanged.connect(self.show_fragment)
        lv.addWidget(self.lib, 1)
        self.detail = QLabel(wordWrap=True, objectName="hint")
        self.detail.setTextInteractionFlags(Qt.TextSelectableByMouse)
        lv.addWidget(self.detail)
        add = QPushButton("Add to composition  →")
        add.clicked.connect(self.add_selected)
        lv.addWidget(add)
        split.addWidget(lib)

        # composition
        mid = QWidget()
        mv = QVBoxLayout(mid)
        mv.setContentsMargins(6, 0, 6, 0)
        mv.addWidget(theme.section("Composition"))
        hint = QLabel("Strongest first. Order matters between sublayers, and between fragments landing on the same prim.",
                      wordWrap=True, objectName="hint")
        mv.addWidget(hint)
        self.table = QTableWidget(0, 6)
        self.table.setHorizontalHeaderLabels(["#", "Type", "Fragment", "Arc", "Lands on", "Instanced"])
        self.table.verticalHeader().hide()
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SingleSelection)
        hh = self.table.horizontalHeader()
        for c, mode in enumerate([QHeaderView.ResizeToContents] * 2 + [QHeaderView.Stretch] + [QHeaderView.ResizeToContents] * 3):
            hh.setSectionResizeMode(c, mode)
        self.table.itemChanged.connect(self.landing_edited)
        mv.addWidget(self.table, 2)
        row = QHBoxLayout()
        for text, fn in [("↑ Stronger", lambda: self.move(-1)), ("↓ Weaker", lambda: self.move(1)), ("Remove", self.remove)]:
            b = QPushButton(text)
            b.clicked.connect(fn)
            row.addWidget(b)
        row.addStretch()
        mv.addLayout(row)

        self.timing = QGroupBox("Shot" if self.e.tier == "shot" else "Timing")
        form = QFormLayout(self.timing)
        self.set_combo = QComboBox()
        self.set_combo.currentIndexChanged.connect(self.set_changed)
        self.start = QDoubleSpinBox(decimals=0, maximum=1e6, minimum=-1e6)
        self.end = QDoubleSpinBox(decimals=0, maximum=1e6, minimum=-1e6)
        self.fps = QDoubleSpinBox(decimals=3, maximum=1000, minimum=1)
        for w in (self.start, self.end, self.fps):
            w.valueChanged.connect(self.timing_changed)
        self.slot_combos = {}
        for t in self.e.project.slots(self.e.tier):     # a shot's camera: exactly one, on a fixed landing
            c = QComboBox()
            c.activated.connect(lambda _i, t=t: self.slot_changed(t))   # activated: picking the same one re-lands it
            where = self.e.project.types.get(t, {}).get("lands", {}).get(self.e.tier, "")
            c.setToolTip(f"The {self.e.tier}'s one {t} fragment. It lands on {where}.")
            self.slot_combos[t] = c
        if self.e.tier == "shot":
            form.addRow("Set (weakest)", self.set_combo)
            for t, c in self.slot_combos.items():
                form.addRow(t.capitalize(), c)
            form.addRow("First frame", self.start)
            form.addRow("Last frame", self.end)
        form.addRow("Frames per second", self.fps)
        mv.addWidget(self.timing)

        self.vgroup = QGroupBox("Variant selections")
        vg = QVBoxLayout(self.vgroup)
        self.vtable = QTableWidget(0, 3)
        self.vtable.setHorizontalHeaderLabels(["Prim", "Variant set", "Selection"])
        self.vtable.verticalHeader().hide()
        self.vtable.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        self.vtable.setEditTriggers(QAbstractItemView.NoEditTriggers)
        vg.addWidget(self.vtable)
        mv.addWidget(self.vgroup, 1)
        split.addWidget(mid)

        split.setSizes([340, 560])

        QShortcut(QKeySequence.Delete, self.table, activated=self.remove)

    # ------------------------------------------------------------------ fill
    def load_into_widgets(self):
        e = self.e
        self.title_label.setText(e.name)
        self.chip.setText(e.tier)
        self.fill_library()
        self.fill_table()
        for w, val in ((self.start, e.start), (self.end, e.end), (self.fps, e.fps)):
            w.blockSignals(True)
            w.setValue(val)
            w.blockSignals(False)
        self.set_combo.blockSignals(True)
        self.set_combo.clear()
        self.set_combo.addItem("(no set)", "")
        for s in e.project.sets():
            self.set_combo.addItem(os.path.splitext(os.path.basename(s))[0], s)
        i = self.set_combo.findData(e.set_path) if e.set_path else 0
        if e.set_path and i < 0:
            self.set_combo.addItem(e.project.rel(e.set_path) + " (missing)", e.set_path)
            i = self.set_combo.count() - 1
        self.set_combo.setCurrentIndex(i)
        self.set_combo.blockSignals(False)
        self.fill_slots()
        self.variant_rows = None
        self.changed(initial=True)

    def fill_slots(self):
        """Each slot's menu: every fragment of its type, and the one the entity holds."""
        e = self.e
        for t, combo in self.slot_combos.items():
            combo.blockSignals(True)
            combo.clear()
            combo.addItem(f"(no {t})", "")
            for f in e.project.fragments():
                if f.type == t:
                    combo.addItem(f.name, f.path)
            x = e.slot(t)
            i = combo.findData(x.fragment) if x else 0
            if x and i < 0:
                combo.addItem(e.project.rel(x.fragment) + " (missing)", x.fragment)
                i = combo.count() - 1
            combo.setCurrentIndex(i)
            combo.blockSignals(False)

    def slot_changed(self, ftype):
        path = self.slot_combos[ftype].currentData() or ""
        f = self.e.project.fragment_at(path) if path else None
        if path and not f:
            return                                  # a missing fragment stays as it is
        self.e.set_slot(ftype, f)
        self.fill_table()
        self.changed()

    def fill_library(self):
        allowed = [t for t in self.e.project.types_for(self.e.tier) if t not in self.e.project.slots(self.e.tier)]
        text = self.filter.text().strip().lower()
        self.lib.clear()
        groups = {}
        for f in self.e.project.fragments():
            if f.type not in allowed or (text and text not in f.key):
                continue
            g = groups.get(f.type)
            if not g:
                g = groups[f.type] = QTreeWidgetItem(self.lib, [f.type, ""])
                g.setFlags(Qt.ItemIsEnabled)
                g.setExpanded(True)
                font = g.font(0)
                font.setBold(True)
                g.setFont(0, font)
            it = QTreeWidgetItem(g, [f.name, f.arc])
            it.setData(0, Qt.UserRole, f.path)
        for ftype, name, folder, data in self.e.project.unassembled():
            if ftype not in allowed or (text and text not in f"{ftype}/{name}"):
                continue
            g = groups.get(ftype)
            if not g:
                g = groups[ftype] = QTreeWidgetItem(self.lib, [ftype, ""])
                g.setFlags(Qt.ItemIsEnabled)
                g.setExpanded(True)
                font = g.font(0)
                font.setBold(True)
                g.setFont(0, font)
            it = QTreeWidgetItem(g, [name, "assemble first"])
            it.setData(0, Qt.UserRole + 1, folder)
            for c in (0, 1):
                it.setForeground(c, QColor(theme.FG3))
            it.setToolTip(0, f"{len(data)} data file(s) and no front door yet. Double-click to assemble.")
        for t in allowed:
            if t not in groups and not text:
                g = QTreeWidgetItem(self.lib, [f"{t}  (none yet)", ""])
                g.setFlags(Qt.NoItemFlags)

    def show_fragment(self, item, *_):
        folder = item.data(0, Qt.UserRole + 1) if item else None
        if folder:
            name, ftype = os.path.basename(folder), os.path.basename(os.path.dirname(folder))
            files = next((d for t, n, fo, d in self.e.project.unassembled() if fo == folder), [])
            self.detail.setText(f"<b>{ftype}/{name}</b> isn't assembled yet: {', '.join(files) or 'no data files'}, "
                                f"and no front door. An entity brings a {ftype} in through its front door, "
                                f"{name}_{ftype}.usda, which Assemble writes. Double-click to assemble it now.")
            return
        path = item.data(0, Qt.UserRole) if item else None
        f = self.e.project.fragment_at(path) if path else None
        if not f:
            self.detail.setText("")
            return
        bits = [f"<b>{f.key}</b>", f"arc: {f.arc}"]
        if f.base:
            bits.append(f"written against: {f.base}")
        if f.variants:
            bits.append("variants: " + "; ".join(f"{k} = {', '.join(v)}" for k, v in f.variants.items()))
        if f.source:
            bits.append(f"from: {f.source}")
        if f.status:
            bits.append(f"status: {f.status}")
        self.detail.setText("<br>".join(bits))

    def fill_table(self, select=None):
        e = self.e
        listed = e.listed_entries()                 # a slot (the shot's camera) is picked under Shot, not listed
        self.table.blockSignals(True)
        self.table.setRowCount(len(listed))
        for r, x in enumerate(listed):
            f = e.fragment(x)
            cells = [str(r + 1), f.type if f else "?", f.name if f else e.project.rel(x.fragment), x.arc,
                     x.landing if x.arc == "reference" else "(sublayer)"]
            pattern = e.project.types.get(f.type, {}).get("lands", {}).get(e.tier, "") if f else ""
            for c, val in enumerate(cells):
                it = QTableWidgetItem(val)
                editable = c == 4 and x.arc == "reference" and (e.tier != "asset" or "{Name}" in (pattern or ""))
                it.setFlags(Qt.ItemIsSelectable | Qt.ItemIsEnabled | (Qt.ItemIsEditable if editable else Qt.NoItemFlags))
                if c == 4 and editable:
                    it.setToolTip("Double-click to change where this fragment lands")
                self.table.setItem(r, c, it)
            inst = QTableWidgetItem("")
            if x.arc == "reference" and x.landing and x.landing != "/Root":
                inst.setFlags(Qt.ItemIsSelectable | Qt.ItemIsEnabled | Qt.ItemIsUserCheckable)
                inst.setCheckState(Qt.Checked if e.instanceable.get(x.landing) else Qt.Unchecked)
                inst.setToolTip("Instanceable: every entity that uses this fragment here shares one copy")
            else:
                inst.setFlags(Qt.ItemIsSelectable | Qt.ItemIsEnabled)
            self.table.setItem(r, 5, inst)
        self.table.blockSignals(False)
        if select is not None and 0 <= select < len(listed):
            self.table.selectRow(select)
        self.fill_slots()

    def fill_variants(self, found):
        """found: [(prim, set, [variants], current)] from the composed preview."""
        key = [(p, s, tuple(vs)) for p, s, vs, _ in found]
        if key == self.variant_rows:
            return
        self.variant_rows = key
        self.vtable.setRowCount(len(found))
        for r, (prim, vset, names, _cur) in enumerate(found):
            self.vtable.setItem(r, 0, QTableWidgetItem(prim))
            self.vtable.setItem(r, 1, QTableWidgetItem(vset))
            combo = QComboBox()
            combo.addItem("(fragment default)", "")
            for n in names:
                combo.addItem(n, n)
            chosen = self.e.variants.get(prim, {}).get(vset, "")
            combo.setCurrentIndex(max(0, combo.findData(chosen)))
            combo.currentIndexChanged.connect(lambda _i, p=prim, s=vset, c=combo: self.variant_changed(p, s, c.currentData()))
            self.vtable.setCellWidget(r, 2, combo)
            self.vtable.setColumnWidth(2, max(self.vtable.columnWidth(2), combo.sizeHint().width() + 8))
        self.vgroup.setTitle(f"Variant selections ({len(found)})" if found else "Variant selections (none offered)")

    # ------------------------------------------------------------------ edits
    def selected_row(self):
        rows = self.table.selectionModel().selectedRows()
        return rows[0].row() if rows else -1

    def add_selected(self):
        item = self.lib.currentItem()
        folder = item.data(0, Qt.UserRole + 1) if item else None
        if folder:
            return self.assemble_folder(folder)
        path = item.data(0, Qt.UserRole) if item else None
        f = self.e.project.fragment_at(path) if path else None
        if not f:
            return
        self.e.add(f)
        self.fill_table(select=len(self.e.listed_entries()) - 1)
        self.changed()

    def assemble_folder(self, folder):
        """Write the front door of a fragment that has only data files, after asking. When the assembler
        has something to settle (an error, or a default it had to guess), open it there instead."""
        name, ftype = os.path.basename(folder), os.path.basename(os.path.dirname(folder))
        try:
            fd = FrontDoor.open(folder)
        except Exception as ex:
            QMessageBox.warning(self, "Assemble", f"Can't assemble {ftype}/{name}: {ex}")
            return
        fd.compute_extents()
        problems = [m for lvl, m in fd.check(compose=False) if lvl == "error"]
        if problems or fd.guessed_defaults:
            why = "; ".join(problems) if problems else \
                f"pick the default for {', '.join(sorted(fd.guessed_defaults))}"
            if QMessageBox.question(self, "Assemble", f"{ftype}/{name} needs a decision before its front door "
                                    f"can be written: {why}.\n\nOpen it in the assembler?",
                                    QMessageBox.Open | QMessageBox.Cancel) == QMessageBox.Open:
                self.openRequested.emit(folder)
            return
        if QMessageBox.question(self, "Assemble", f"Write {os.path.basename(fd.path)}, the front door of "
                                f"{ftype}/{name}, from {len(fd.used())} data file(s)?",
                                QMessageBox.Yes | QMessageBox.Cancel) != QMessageBox.Yes:
            return
        try:
            fd.save()
        except Exception as ex:
            QMessageBox.warning(self, "Assemble", str(ex))
            return
        self.e.project.fragments(refresh=True)
        self.fill_library()
        for i in range(self.lib.topLevelItemCount()):
            g = self.lib.topLevelItem(i)
            for j in range(g.childCount()):
                if os.path.normcase(g.child(j).data(0, Qt.UserRole) or "") == os.path.normcase(fd.path):
                    self.lib.setCurrentItem(g.child(j))

    def move(self, d):
        r = self.selected_row()
        if r < 0:
            return
        self.fill_table(select=self.e.move(r, d))
        self.changed()

    def remove(self):
        r = self.selected_row()
        if r < 0:
            return
        del self.e.entries[r]
        self.fill_table(select=min(r, len(self.e.listed_entries()) - 1))
        self.changed()

    def landing_edited(self, item):
        x = self.e.entries[item.row()]
        if item.column() == 4:
            new = item.text().strip()
            if self.e.instanceable.pop(x.landing, None):
                self.e.instanceable[new] = True
            x.landing = new
            self.fill_table(select=item.row())
        elif item.column() == 5:
            if item.checkState() == Qt.Checked:
                self.e.instanceable[x.landing] = True
            else:
                self.e.instanceable.pop(x.landing, None)
        else:
            return
        self.changed()

    def set_changed(self, _i):
        self.e.set_path = self.set_combo.currentData() or ""
        self.changed()

    def timing_changed(self, *_):
        self.e.start, self.e.end, self.e.fps = self.start.value(), self.end.value(), self.fps.value()
        self.changed()

    def variant_changed(self, prim, vset, value):
        sels = self.e.variants.setdefault(prim, {})
        if value:
            sels[vset] = value
        else:
            sels.pop(vset, None)
            if not sels:
                self.e.variants.pop(prim, None)
        self.changed()

    def changed(self, initial=False):
        if not initial:
            self.set_dirty(True)
        self.timer.start()

    # ------------------------------------------------------------------ outputs
    def refresh_outputs(self):
        e = self.e
        checks = e.check()
        self._checks = checks
        try:
            self._text = e.text()
        except Exception as ex:
            self._text = f"Could not write the file: {ex}"
        found = []
        if not any(l == "error" and "Could not compose" in m for l, m in checks):
            try:
                stage, _layer = e.compose()
                found = e.variant_sets(stage)
            except Exception:
                found = []
        self.fill_variants(found)
        errors = sum(1 for l, _ in checks if l == "error")
        warnings = sum(1 for l, _ in checks if l == "warning")
        self.save_btn.setEnabled(self.dirty and errors == 0)
        self.revert_btn.setEnabled(self.dirty)
        where = e.project.rel(e.path)
        state = "new, not saved yet" if not os.path.exists(e.path) else ("unsaved changes" if self.dirty else "saved")
        n = len(e.entries)
        self.subtitle.setText(f"{where}   ·   {n} fragment{'' if n == 1 else 's'}   ·   {state}")
        self.status.setText(f"Fix the {'error' if errors == 1 else f'{errors} errors'} in Checks to save." if errors else
                            ("" if not warnings else f"{warnings} warning{'' if warnings == 1 else 's'} in Checks."))
        self.updated.emit()

    def save(self):
        if not self.save_btn.isEnabled():
            return
        try:
            self.e.save()
        except Exception as ex:
            QMessageBox.critical(self, "Not saved", str(ex))
            return
        self.set_dirty(False)
        self.e.project.fragments(refresh=True)
        self.refresh_outputs()
        self.status.setText(f"Saved {datetime.datetime.now():%H:%M:%S}")
        self.saved.emit(self.e.path)

    def revert(self):
        if os.path.exists(self.e.path):
            self.e = Entity.load(self.e.path)
        else:
            self.e = Entity.new(os.path.dirname(self.e.path), self.e.name)
        self.set_dirty(False)
        self.load_into_widgets()

    # ------------------------------------------------------------------ document
    @property
    def path(self):
        return self.e.path

    @property
    def title(self):
        return self.e.name

    @property
    def label(self):
        return self.e.tier

    @property
    def project(self):
        return self.e.project

    def preview(self, load=False):
        return self.e.compose(load=load)


class FrontDoorEditor(Document):
    """One row per data file: is it used, which variant it belongs to, its purpose, where it lands.
    Prefilled from the existing front door, else metadata, else the filename. Every field can change."""
    COLS = ["Use", "File", "Variant set", "Variant", "Purpose", "Lands on", "Filled from"]

    def __init__(self, fd):
        super().__init__()
        self.fd = fd
        self.dirty = not os.path.exists(fd.path)
        self.timer = QTimer(self, singleShot=True, interval=150)
        self.timer.timeout.connect(self.refresh_outputs)
        self.build()
        self.load_into_widgets()

    def build(self):
        v = QVBoxLayout(self)
        v.setContentsMargins(14, 12, 10, 10)
        self.make_chrome()
        split = QSplitter(Qt.Horizontal)
        v.addWidget(split, 1)

        left = QWidget()
        lv = QVBoxLayout(left)
        lv.setContentsMargins(0, 0, 6, 0)
        lv.addWidget(theme.section("Data files"))
        if self.fd.on_root:
            how = (f"Each used file is one whole {self.fd.type}, {'referenced' if self.fd.arc == 'reference' else 'payloaded'} "
                   f"onto /Root inside its variant of {self.fd.rule.get('set') or 'the variant set'}.")
        else:
            how = "Each used file becomes a payload on the prim it lands on, inside its variant."
        lv.addWidget(QLabel(how + " Double-click a cell to change it.", wordWrap=True, objectName="hint"))
        self.table = QTableWidget(0, len(self.COLS))
        self.table.setHorizontalHeaderLabels(self.COLS)
        self.table.verticalHeader().hide()
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        hh = self.table.horizontalHeader()
        for c in range(len(self.COLS)):
            hh.setSectionResizeMode(c, QHeaderView.Stretch if c == 1 else QHeaderView.ResizeToContents)
        self.table.setColumnHidden(4, not self.fd.purposes)        # only geo has purposes
        self.table.setColumnHidden(5, self.fd.on_root)             # a look lands on /Root, always
        self.table.itemChanged.connect(self.cell_edited)
        lv.addWidget(self.table, 3)

        self.defaults_box = QGroupBox("Default variants")
        self.defaults_form = QFormLayout(self.defaults_box)
        lv.addWidget(self.defaults_box)

        ext = QGroupBox("Bounds (extentsHint)")
        ev = QVBoxLayout(ext)
        self.extents_label = QLabel(wordWrap=True, objectName="hint")
        self.extents_label.setTextInteractionFlags(Qt.TextSelectableByMouse)
        ev.addWidget(self.extents_label)
        b = QPushButton("Recompute from the geometry")
        b.clicked.connect(self.recompute)
        ev.addWidget(b)
        lv.addWidget(ext)
        ext.setVisible(self.fd.bounds)

        self.unmanaged_box = QGroupBox("Opinions the assembler doesn't manage")
        uv = QVBoxLayout(self.unmanaged_box)
        self.keep = QCheckBox()
        self.keep.toggled.connect(self.keep_toggled)
        uv.addWidget(self.keep)
        self.unmanaged_list = QListWidget()
        self.unmanaged_list.setMaximumHeight(110)
        uv.addWidget(self.unmanaged_list)
        lv.addWidget(self.unmanaged_box)
        split.addWidget(left)


    def load_into_widgets(self):
        fd = self.fd
        self.title_label.setText(f"{fd.name}")
        self.chip.setText(f"{fd.type} fragment")
        self.fill_table()
        self.keep.blockSignals(True)
        self.keep.setChecked(fd.keep_unmanaged)
        self.keep.blockSignals(False)
        self.unmanaged_list.clear()
        for u in fd.unmanaged:
            self.unmanaged_list.addItem(u.label())
        n = len(fd.unmanaged)
        self.keep.setText(f"Keep these {n} opinions in the new front door" if n else "None in the current front door")
        self.keep.setEnabled(bool(n))
        self.unmanaged_box.setVisible(bool(n))
        self.changed(initial=True)

    def fill_table(self):
        fd = self.fd
        self.table.blockSignals(True)
        self.table.setRowCount(len(fd.files))
        for r, f in enumerate(fd.files):
            use = QTableWidgetItem("")
            use.setFlags(Qt.ItemIsEnabled | Qt.ItemIsUserCheckable | Qt.ItemIsSelectable)
            use.setCheckState(Qt.Checked if f.use else Qt.Unchecked)
            self.table.setItem(r, 0, use)
            name = QTableWidgetItem(f.name)
            name.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable)
            name.setToolTip(f"default prim: {f.default_prim or '(none)'}\nmetadata: "
                            + ", ".join(f"{k}={f.meta[k]}" for k in ("variant_set", "variant", "purpose") if k in f.meta))
            self.table.setItem(r, 1, name)
            for c, val in ((2, f.variant_set), (3, f.variant), (5, f.lands_on)):
                it = QTableWidgetItem(val)
                it.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable | Qt.ItemIsEditable)
                self.table.setItem(r, c, it)
            combo = QComboBox()
            for p in ("",) + PURPOSES:
                combo.addItem(p or "(none)", p)
            combo.setCurrentIndex(max(0, combo.findData(f.purpose)))
            combo.currentIndexChanged.connect(lambda _i, row=r, c=combo: self.purpose_changed(row, c.currentData()))
            self.table.setCellWidget(r, 4, combo)
            self.table.setColumnWidth(4, max(self.table.columnWidth(4), combo.sizeHint().width() + 8))
            src = QTableWidgetItem(f.source or "nothing to go on")
            src.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable)
            if f.source in ("filename", "") or "not in" in f.source:
                src.setForeground(LEVEL["warning"][1])
            self.table.setItem(r, 6, src)
        self.table.blockSignals(False)

    def fill_defaults(self):
        while self.defaults_form.rowCount():
            self.defaults_form.removeRow(0)
        sets = self.fd.variant_sets()
        for vs, variants in sorted(sets.items()):
            combo = QComboBox()
            for name in sorted(variants):
                combo.addItem(name, name)
            combo.setCurrentIndex(max(0, combo.findData(self.fd.defaults.get(vs))))
            combo.currentIndexChanged.connect(lambda _i, s=vs, c=combo: self.default_changed(s, c.currentData()))
            self.defaults_form.addRow(vs, combo)
        self.defaults_box.setVisible(bool(sets))

    def fill_extents(self):
        lines = []
        for k in self.fd.extent_keys():
            label = f"{k[0]} = {k[1]}" if k[0] else "fragment"
            val = self.fd.extents.get(k)
            if not val:
                lines.append(f"{label}: missing")
                continue
            pairs = [(val[i], val[i + 1]) for i in range(0, len(val) - 1, 2)]
            names = ["default", "render", "proxy", "guide"]
            shown = [f"{names[i]} {tuple(round(x, 3) for x in a)} – {tuple(round(x, 3) for x in b)}"
                     for i, (a, b) in enumerate(pairs) if a[0] <= b[0]]
            lines.append(f"{label}: " + ("; ".join(shown) or "empty"))
        self.extents_label.setText("\n".join(lines) or "No data files are used.")

    # ------------------------------------------------------------------ edits
    def cell_edited(self, item):
        f = self.fd.files[item.row()]
        c = item.column()
        if c == 0:
            f.use = item.checkState() == Qt.Checked
        elif c in (2, 3, 5):
            setattr(f, {2: "variant_set", 3: "variant", 5: "lands_on"}[c], item.text().strip())
            f.source = "manual"
            self.table.blockSignals(True)
            self.table.item(item.row(), 6).setText("manual")
            self.table.item(item.row(), 6).setForeground(self.table.palette().text().color())
            self.table.blockSignals(False)
        else:
            return
        self.changed()

    def purpose_changed(self, row, value):
        f = self.fd.files[row]
        f.purpose, f.source = value, "manual"
        if self.fd.bounds:                   # where a geo or scatter file lands follows from its purpose
            f.lands_on = self.fd.default_lands(f)
            self.table.blockSignals(True)
            if self.table.item(row, 5):
                self.table.item(row, 5).setText(f.lands_on or "/Root")
            self.table.blockSignals(False)
        self.changed()

    def default_changed(self, vs, value):
        self.fd.defaults[vs] = value
        self.fd.guessed_defaults.discard(vs)
        self.changed()

    def keep_toggled(self, on):
        self.fd.keep_unmanaged = on
        self.changed()

    def recompute(self):
        try:
            QApplication.setOverrideCursor(Qt.WaitCursor)
            self.fd.compute_extents()
        except Exception as ex:
            QMessageBox.warning(self, "Bounds", f"Could not compute the bounds: {ex}")
        finally:
            QApplication.restoreOverrideCursor()
        self.changed()

    def changed(self, initial=False):
        if not initial:
            self.set_dirty(True)
        self.timer.start()

    # ------------------------------------------------------------------ outputs
    def refresh_outputs(self):
        fd = self.fd
        self.fd._pick_defaults()
        self.fill_defaults()
        self.fill_extents()
        checks = fd.check()
        self._checks = checks
        try:
            self._text = fd.text()
        except Exception as ex:
            self._text = f"Could not write the front door: {ex}"
        errors = sum(1 for l, _ in checks if l == "error")
        warnings = sum(1 for l, _ in checks if l == "warning")
        self.save_btn.setEnabled(self.dirty and errors == 0)
        self.revert_btn.setEnabled(self.dirty)
        used = len(fd.used())
        state = "no front door yet" if not os.path.exists(fd.path) else ("unsaved changes" if self.dirty else "saved")
        self.subtitle.setText(f"{fd.project.rel(fd.folder)}/   ·   {used} of {len(fd.files)} data files used   ·   {state}")
        self.status.setText(f"Fix the {'error' if errors == 1 else f'{errors} errors'} in Checks to save." if errors else
                            ("" if not warnings else f"{warnings} warning{'' if warnings == 1 else 's'} in Checks."))
        self.updated.emit()

    def save(self):
        if not self.save_btn.isEnabled():
            return
        try:
            self.fd.save()
        except Exception as ex:
            QMessageBox.critical(self, "Not saved", str(ex))
            return
        self.set_dirty(False)
        self.refresh_outputs()
        self.status.setText(f"Saved {datetime.datetime.now():%H:%M:%S}")
        self.saved.emit(self.fd.path)

    def revert(self):
        self.fd = FrontDoor.open(self.fd.folder)
        self.set_dirty(not os.path.exists(self.fd.path))
        self.load_into_widgets()

    # ------------------------------------------------------------------ document
    @property
    def path(self):
        return self.fd.path

    @property
    def title(self):
        return f"{self.fd.type}/{self.fd.name}"

    @property
    def label(self):
        return f"{self.fd.type} fragment"

    @property
    def project(self):
        return self.fd.project

    def preview(self, load=False):
        return self.fd.compose(load=load)

    def maybe_close(self):
        if self.dirty and not os.path.exists(self.fd.path) and not self.fd.used():
            return True                              # a new front door with nothing in it: nothing to lose
        return super().maybe_close()



class FileView(Document):
    """A file with nothing to edit here: a fragment's data file, a texture, a layer outside a project.
    The workbench's pane shows everything about it."""
    editable = False

    def __init__(self, path, project=None, node=None):
        super().__init__()
        self._path = os.path.normpath(os.path.abspath(path))
        self._project = project
        self.node = node
        rel = project.rel(path) if project and not os.path.relpath(path, project.root).startswith("..") else path
        self._summary = rel
        why = {"data": "A fragment's data file. The fragment ROP writes it in Houdini, and the assembler brings it "
                       "into the front door. There's nothing to edit here.",
               "texture": "A texture, written by the texture ROP. Relationships shows which materials use it.",
               "external": "A file outside the project's content folder. The pane shows what it uses.",
               "front door": "A fragment's front door.",
               "fragment": "A single-file fragment: this file is the fragment's data, published by the fragment "
                           "ROP in Houdini. There's no front door to assemble; whatever uses it (a binding, a "
                           "material, a set) references this file directly. Graph, Scene and Source show it as it is.",
               "entity": "An entity file the composer couldn't open; the status bar says why."}
        kind = node.kind if node else "file"
        v = QVBoxLayout(self)
        v.setContentsMargins(24, 20, 24, 20)
        card = QFrame(objectName="card")
        cv = QVBoxLayout(card)
        cv.setContentsMargins(20, 16, 20, 18)
        cv.setSpacing(8)
        cv.addWidget(theme.section("Read-only"))
        note = QLabel(why.get(kind, "Nothing to edit here. The pane on the right shows what it uses, what uses it, "
                                    "its prims and its text."), wordWrap=True)
        cv.addWidget(note)
        facts = QFormLayout()
        facts.setHorizontalSpacing(16)
        facts.setVerticalSpacing(4)
        info = dict(node.info) if node else {}
        rows = [("kind", node.label if node else "file"), ("where", rel)]
        if "size" in info:
            size = float(info["size"])
            for unit in ("B", "KB", "MB", "GB"):
                if size < 1024 or unit == "GB":
                    break
                size /= 1024
            rows.append(("size", f"{size:.0f} {unit}" if unit == "B" else f"{size:.1f} {unit}"))
        for k in ("status", "artist", "comment", "fragment_source", "hip_file", "rop_path"):
            if info.get(k):
                rows.append((k.replace("_", " "), str(info[k])))
        for k, val in rows:
            lab = QLabel(k, objectName="hint")
            value = QLabel(val, wordWrap=True)
            value.setTextInteractionFlags(Qt.TextSelectableByMouse)
            facts.addRow(lab, value)
        cv.addLayout(facts)
        v.addWidget(card)
        v.addStretch()

    def summary(self):
        return self._summary

    @property
    def path(self):
        return self._path

    @property
    def title(self):
        return os.path.basename(self._path)

    @property
    def label(self):
        return self.node.label if self.node else "file"

    @property
    def project(self):
        return self._project

    def maybe_close(self):
        return True


