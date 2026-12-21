"""The Create proxy panel: the settings, beside the viewport, which shows the proxy they make.

Nothing is written into the project until Save. Each change is built into a temporary folder by
proxy_worker.py, in a process of its own; the preview stage lands the render file and that proxy where the
fragment's front door will (/Root/Geo/Render, /Root/Geo/Proxy), so the viewport's purpose menu compares
them. Save publishes the very file that was previewed.
"""
import dataclasses
import json
import math
import os
import shutil
import subprocess
import sys
import tempfile

from PySide6.QtCore import QObject, QProcess, Qt, QTimer, Signal
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDoubleSpinBox, QFormLayout, QHBoxLayout, QLabel, QProgressBar,
                               QPushButton, QSlider, QSpinBox, QVBoxLayout, QWidget)

from pxr import Sdf, Usd, UsdGeom

import proxy
import proxy_mesh
import theme

HERE = os.path.dirname(os.path.abspath(__file__))


class Builder(QObject):
    """One worker process. ask() replaces whatever it's building; done(id, stats) and failed(id, why) answer."""

    done = Signal(int, dict)
    failed = Signal(int, str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.process = None
        self.busy = 0                                # the id it's building, 0 when idle
        self.last = 0

    def ask(self, render, out, settings):
        if self.busy:
            self.stop()
        if self.process is None:
            self._start()
        self.last += 1
        self.busy = self.last
        job = {"id": self.busy, "render": render, "out": out, "settings": dataclasses.asdict(settings)}
        self.process.write((json.dumps(job) + "\n").encode("utf-8"))
        return self.busy

    def _start(self):
        exe = sys.executable
        if os.path.basename(exe).lower() == "pythonw.exe":      # no console, and no standard output to read
            exe = os.path.join(os.path.dirname(exe), "python.exe")
        p = QProcess(self)
        p.setProcessChannelMode(QProcess.SeparateChannels)
        p.readyReadStandardOutput.connect(self._read)
        p.finished.connect(lambda *_a, p=p: self._ended(p))
        p.errorOccurred.connect(lambda e, p=p: self._ended(p) if e == QProcess.FailedToStart else None)
        self.process = p
        p.start(exe, [os.path.join(HERE, "proxy_worker.py")])

    def _read(self):
        while self.process is not None and self.process.canReadLine():
            line = bytes(self.process.readLine()).decode("utf-8", "replace").strip()
            if not line.startswith("@@"):
                continue                             # something a library printed
            reply = json.loads(line[2:])
            if reply["id"] != self.busy:
                continue
            self.busy = 0
            if "error" in reply:
                self.failed.emit(reply["id"], reply["error"])
            else:
                self.done.emit(reply["id"], reply["stats"])

    def _ended(self, p):
        if p is not self.process:
            return                                   # one we stopped
        said = bytes(p.readAllStandardError()).decode("utf-8", "replace").strip().splitlines()
        self.process = None
        job, self.busy = self.busy, 0
        if job:
            self.failed.emit(job, said[-1] if said else "The proxy builder stopped.")

    def stop(self):
        """End the process now, with the Blender it may have started."""
        p, self.process, self.busy = self.process, None, 0
        if p is None or p.state() == QProcess.NotRunning:
            return
        if sys.platform == "win32" and p.processId():
            subprocess.run(["taskkill", "/T", "/F", "/PID", str(p.processId())], stdin=subprocess.DEVNULL,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                           creationflags=subprocess.CREATE_NO_WINDOW)
        else:
            p.kill()
        p.waitForFinished(2000)
        p.deleteLater()


class ProxyPanel(QWidget):
    """previewed(): the preview stage changed. fileChosen(render): another of the render files is wanted.
    saveRequested([render]): save these. closed(): Cancel."""

    previewed = Signal()
    fileChosen = Signal(str)
    saveRequested = Signal(list)
    closed = Signal()

    def __init__(self, renders):
        super().__init__()
        self.renders = list(renders)
        self.current = self.renders[0]
        self.folder = tempfile.mkdtemp(prefix="mz-proxy-")
        self.built = {}                              # render: (what it was built from, file, stats)
        self.asked = None                            # (id, render, what, file) being built
        self.queue = []                              # Save: the files still to build
        self.saving = []
        self.count = 0
        self.stage = None
        self.shown = None                            # the proxy file the stage shows
        self.error = ""
        self.builder = Builder(self)
        self.builder.done.connect(self._done)
        self.builder.failed.connect(self._failed)
        self.timer = QTimer(self, singleShot=True, interval=250)
        self.timer.timeout.connect(self.build)

        v = QVBoxLayout(self)
        v.setContentsMargins(12, 8, 12, 10)
        v.setSpacing(6)
        head = QHBoxLayout()
        head.addWidget(QLabel("Create proxy", objectName="cardTitle"))
        head.addStretch()
        v.addLayout(head)
        form = QFormLayout()
        form.setHorizontalSpacing(12)
        form.setVerticalSpacing(5)
        self.form = form
        self.file = QComboBox()
        for r in self.renders:
            self.file.addItem(os.path.basename(r), r)
        self.file.setToolTip("The render file previewed. The settings are for all of them")
        self.file.activated.connect(lambda i: self.fileChosen.emit(self.renders[i]))
        if len(self.renders) > 1:
            form.addRow("File", self.file)

        self.method = QComboBox()
        for key, name in proxy.METHODS.items():
            self.method.addItem(name, key)
        for i, tip in enumerate((
                "Collapse edges until Keep is reached: triangles, close to the shape at any count",
                "New, even quads over the shape, with Blender's QuadriFlow. Takes seconds to a minute on a heavy mesh",
                "Take subdivision levels back out: four quads become one. Exact on a mesh that was subdivided; on any "
                "other it's approximate, and removes less")):
            self.method.setItemData(i, tip, Qt.ToolTipRole)
        if not proxy_mesh.blender():
            item = self.method.model().item(1)
            item.setEnabled(False)
            item.setToolTip("Needs Blender: none was found in Program Files\\Blender Foundation. MZ_BLENDER can name one")
        form.addRow("Method", self.method)

        self.keep = QDoubleSpinBox(minimum=0.1, maximum=100, value=10, decimals=1, singleStep=1, suffix=" %")
        self.keep.setKeyboardTracking(False)
        self.keep.setToolTip("The share of the render file's triangles to keep. A quad counts as two")
        self.slide = QSlider(Qt.Horizontal, minimum=0, maximum=300, value=200)    # 0.1 to 100 %, in decades
        self.slide.setToolTip(self.keep.toolTip())
        row = QWidget()
        h = QHBoxLayout(row)
        h.setContentsMargins(0, 0, 0, 0)
        h.addWidget(self.slide, 1)
        h.addWidget(self.keep)
        self.keep_row = row
        form.addRow("Keep", row)
        self.levels = QSpinBox(minimum=1, maximum=6, value=1)
        self.levels.setKeyboardTracking(False)
        self.levels.setToolTip("How many levels of subdivision to take out: each leaves about a quarter of the quads")
        form.addRow("Levels", self.levels)
        self.sharp = QCheckBox("Follow sharp edges")
        self.sharp.setToolTip("Quads line up with the shape's sharp edges, so corners stay corners")
        form.addRow("", self.sharp)
        self.borders = QCheckBox("Keep open edges in place")
        self.borders.setToolTip("For open meshes, like a cloth or a terrain patch: their outline stays put")
        form.addRow("", self.borders)
        self.merge = QCheckBox("One mesh for the whole file", checked=True)
        self.merge.setToolTip("On: every mesh becomes one ProxyMesh under /Root: the lightest to draw.\n"
                              "Off: the render file's hierarchy is kept, each mesh made lighter in place")
        form.addRow("", self.merge)

        self.normals = QComboBox()
        for key, name in proxy.NORMALS.items():
            self.normals.addItem(name, key)
        self.normals.setItemData(0, "Every face flat: no normals are written, the lightest file", Qt.ToolTipRole)
        self.normals.setItemData(1, "Shaded round, except over edges sharper than the angle", Qt.ToolTipRole)
        self.angle = QSpinBox(minimum=0, maximum=180, value=60, suffix="°")
        self.angle.setKeyboardTracking(False)
        self.angle.setToolTip("Edges that turn more than this stay sharp. 180° smooths everything")
        row = QWidget()
        h = QHBoxLayout(row)
        h.setContentsMargins(0, 0, 0, 0)
        h.addWidget(self.normals, 1)
        h.addWidget(self.angle)
        form.addRow("Normals", row)
        v.addLayout(form)

        self.result = QLabel("", objectName="hint", wordWrap=True)
        v.addWidget(self.result)
        self.progress = QProgressBar(minimum=0, maximum=0)
        self.progress.setFixedHeight(5)
        keep_room = self.progress.sizePolicy()
        keep_room.setRetainSizeWhenHidden(True)      # nothing below it moves as a build starts and ends
        self.progress.setSizePolicy(keep_room)
        v.addWidget(self.progress)
        row = QHBoxLayout()
        row.addStretch()
        self.cancel = QPushButton("Cancel", objectName="ghost")
        self.cancel.clicked.connect(self.closed.emit)
        row.addWidget(self.cancel)
        self.save_all = QPushButton("Save all")
        self.save_all.setToolTip("Every render file's proxy, with these settings")
        self.save_all.clicked.connect(lambda: self.save(self.renders))
        self.save_all.setVisible(len(self.renders) > 1)
        row.addWidget(self.save_all)
        self.save_btn = QPushButton("Save", objectName="primary")
        self.save_btn.clicked.connect(lambda: self.save([self.current]))
        row.addWidget(self.save_btn)
        v.addLayout(row)
        v.addStretch()

        self.slide.valueChanged.connect(self._slid)
        self.keep.valueChanged.connect(self._typed)
        self.method.currentIndexChanged.connect(self.changed)
        self.levels.valueChanged.connect(self.changed)
        self.normals.currentIndexChanged.connect(self.changed)
        self.angle.valueChanged.connect(self.changed)
        for c in (self.sharp, self.borders, self.merge):
            c.toggled.connect(self.changed)
        self.update_state()

    # ------------------------------------------------------------------ settings
    def settings(self):
        method = self.method.currentData()
        # only what the method uses, so a setting it ignores doesn't build the same proxy again
        return proxy.Settings(method=method, merge=self.merge.isChecked(),
                              keep=round(self.keep.value() / 100.0, 6) if method != "unsubdivide" else 0.1,
                              levels=self.levels.value() if method == "unsubdivide" else 1,
                              borders=self.borders.isChecked() and method != "unsubdivide",
                              sharp=self.sharp.isChecked() and method == "quads",
                              normals=self.normals.currentData(),
                              angle=float(self.angle.value()) if self.normals.currentData() == "smooth" else 60.0)

    def _slid(self, v):
        self.keep.blockSignals(True)
        self.keep.setValue(0.1 * 10 ** (v / 100.0))
        self.keep.blockSignals(False)
        self.changed()

    def _typed(self, v):
        self.slide.blockSignals(True)
        self.slide.setValue(round(100 * math.log10(v / 0.1)))
        self.slide.blockSignals(False)
        self.changed()

    def changed(self, *_):
        self.error = ""
        self.queue, self.saving = [], []             # a change while saving calls the rest of it off
        self.timer.start()
        self.update_state()

    def what(self, render):
        """What a build of render is made from: the settings, and the file as it is on disk now."""
        try:
            st = os.stat(render)
            return self.settings(), st.st_mtime_ns, st.st_size
        except OSError:
            return self.settings(), 0, 0

    def fresh(self, render):
        b = self.built.get(render)
        return b if b and b[0] == self.what(render) else None

    def show_file(self, render):
        """Another of the render files: preview that one."""
        self.current = render
        self.file.setCurrentIndex(self.renders.index(render))
        self.error = ""
        self.stage = self.shown = None
        self.build()

    # ------------------------------------------------------------------ building
    def build(self, render=None):
        render = render or self.current
        self.timer.stop()
        if self.fresh(render):
            if self.asked:                           # what's being built isn't wanted any more
                self.builder.stop()
                self.asked = None
            self._show()
            return
        if self.asked and self.asked[1:3] == (render, self.what(render)):
            return
        self.count += 1
        out = os.path.join(self.folder, f"{self.count}.usdc")    # a new name each time: USD holds the old one open
        what = self.what(render)
        self.asked = (self.builder.ask(render, out, what[0]), render, what, out)
        self.update_state()

    def _done(self, job, stats):
        if not self.asked or job != self.asked[0]:
            return
        _id, render, what, out = self.asked
        self.asked = None
        self.built[render] = (what, out, stats)
        if render == self.current:
            self._show()
        self.update_state()
        self._save_next()

    def _failed(self, job, why):
        if not self.asked or job != self.asked[0]:
            return
        render = self.asked[1]
        self.asked = None
        self.queue, self.saving = [], []
        self.error = (f"{os.path.basename(render)}: " if render != self.current else "") + why
        self.update_state()

    def _show(self):
        b = self.built.get(self.current)
        if b and b[1] != self.shown:
            stage = self.preview_stage()
            stage.GetPrimAtPath("/Root/Geo/Proxy").GetReferences().SetReferences([Sdf.Reference(b[1])])
            self.shown = b[1]
            self.previewed.emit()
        self.update_state()

    def preview_stage(self):
        """The render file and the proxy, landed as the front door lands them. In memory only."""
        if self.stage is None:
            s = Usd.Stage.CreateInMemory("create-proxy.usda")
            src = Sdf.Layer.FindOrOpen(self.current)
            for k in ("upAxis", "metersPerUnit", "framesPerSecond", "timeCodesPerSecond", "startTimeCode", "endTimeCode"):
                if src.pseudoRoot.HasInfo(k):
                    s.GetRootLayer().pseudoRoot.SetInfo(k, src.pseudoRoot.GetInfo(k))
            s.SetDefaultPrim(UsdGeom.Xform.Define(s, "/Root").GetPrim())
            UsdGeom.Scope.Define(s, "/Root/Geo")
            for name, purpose in (("Render", UsdGeom.Tokens.render), ("Proxy", UsdGeom.Tokens.proxy)):
                UsdGeom.Scope.Define(s, f"/Root/Geo/{name}").CreatePurposeAttr(purpose)
            s.GetPrimAtPath("/Root/Geo/Render").GetReferences().AddReference(self.current)
            self.stage, self.shown = s, None
        return self.stage

    # ------------------------------------------------------------------ saving
    def save(self, renders):
        self.saving, self.queue = list(renders), list(renders)
        self._save_next()

    def _save_next(self):
        """Build what Save still needs, one file at a time; then hand them over."""
        if not self.saving:
            return
        self.queue = [r for r in self.queue if not self.fresh(r)]
        if self.queue:
            self.build(self.queue[0])
            self.update_state()
            return
        ready, self.saving = self.saving, []
        self.update_state()
        self.saveRequested.emit(ready)

    # ------------------------------------------------------------------ state
    def update_state(self):
        method = self.method.currentData()
        self.form.setRowVisible(self.keep_row, method != "unsubdivide")
        self.form.setRowVisible(self.levels, method == "unsubdivide")
        self.form.setRowVisible(self.sharp, method == "quads")
        self.form.setRowVisible(self.borders, method != "unsubdivide")
        self.angle.setVisible(self.normals.currentData() == "smooth")
        busy = bool(self.asked) or self.timer.isActive()
        self.progress.setVisible(busy)
        path = proxy.proxy_path(self.current)
        there = os.path.exists(path)
        self.save_btn.setText("Replace" if there else "Save")
        self.save_btn.setToolTip(("Replaces " if there else "Writes ") + os.path.basename(path))
        self.save_btn.setEnabled(not self.saving and bool(self.fresh(self.current)))
        self.save_all.setEnabled(not self.saving)
        b = self.built.get(self.current)
        if self.error:
            self.result.setText(f"<span style='color:{theme.WARN}'>{self.error}</span>")
            self.result.setToolTip("")
        elif b:
            s = b[2]
            text = f"{s['before']:,} → {s['after']:,} triangles"
            if s["faces"] != s["after"]:
                text += f", {s['faces']:,} faces"
            marks = []
            if not s["exact"]:
                marks.append("approximate")
            if s["refused"]:
                marks.append(f"{s['refused']} not remeshed")
            if marks:
                text += f" · <span style='color:{theme.WARN}'>{', '.join(marks)}</span>"
            self.result.setText(text)
            self.result.setToolTip(proxy.report(s, b[0][0]))
        else:
            self.result.setText("")

    def shut(self):
        """Stop building and drop the previews."""
        self.timer.stop()
        self.asked, self.saving, self.queue = None, [], []
        self.builder.stop()
        self.stage = None
        shutil.rmtree(self.folder, ignore_errors=True)
