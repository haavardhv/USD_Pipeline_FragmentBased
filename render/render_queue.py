"""Render queue: render fragment-pipeline shots with husk on this machine.

Pick shots, pick one of the render settings they sublayer, and queue them. Each job renders into its own
version folder under $OUTPUT with a manifest beside the frames, as the vault's Render output spec says.
The logic lives in husk_job.py; this file is the window.

    python render_queue.py [project root or shot file]
"""
import os
import subprocess
import sys
import tempfile

from PySide6.QtCore import QObject, QProcess, QProcessEnvironment, QSettings, Qt, QTimer, Signal
from PySide6.QtGui import QAction, QColor, QFontDatabase, QKeySequence
from PySide6.QtWidgets import (QAbstractItemView, QApplication, QCheckBox, QComboBox, QFileDialog, QFormLayout,
                               QHBoxLayout, QHeaderView, QLabel, QLineEdit, QMainWindow, QMessageBox,
                               QPlainTextEdit, QProgressBar, QPushButton, QSpinBox, QSplitter, QTableWidget,
                               QTableWidgetItem, QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget)

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import husk_job as hj  # noqa: E402

try:                                                   # the workbench's look, when it sits beside us
    sys.path.insert(0, os.path.join(os.path.dirname(HERE), "workbench"))
    import theme  # noqa: E402
except Exception:                                      # noqa: BLE001
    theme = None

ERR, WARN, OK, DIM = "#ff453a", "#ffd60a", "#30d158", "#98989f"
STATUS_COLOUR = {"queued": DIM, "running": "#0a84ff", "done": OK, "failed": ERR, "stopped": WARN}


def mono():
    if theme:
        return theme.mono_font(12)
    f = QFontDatabase.systemFont(QFontDatabase.FixedFont)
    f.setPointSize(9)
    return f


def section(text):
    if theme:
        return theme.section(text)
    lab = QLabel(text.upper())
    lab.setStyleSheet(f"color:{DIM}; font-size:11px; font-weight:600; margin-top:6px;")
    return lab


class VersionSpin(QSpinBox):
    """v001, not v1."""

    def textFromValue(self, v):
        return f"v{v:03d}"

    def valueFromText(self, text):
        digits = "".join(c for c in text if c.isdigit())
        return int(digits) if digits else 1


def open_folder(path):
    if not os.path.isdir(path):
        return
    if os.name == "nt":
        os.startfile(path)                             # noqa: S606
    else:
        subprocess.Popen(["xdg-open", path])


# -------------------------------------------------------------------------------------------- runner
class Runner(QObject):
    """Runs queued jobs one after another, each in its own husk process."""

    changed = Signal(object)          # a job's status, progress or frame count changed
    log = Signal(str)
    idle = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.jobs = []
        self.job = None
        self.proc = None
        self.stopping = False
        self.logfile = None
        self.timer = QTimer(self, interval=2000, timeout=self._poll)

    @property
    def running(self):
        return self.job is not None

    def start(self):
        if not self.running:
            self.stopping = False
            self._next()

    def stop(self):
        if self.proc and self.proc.state() != QProcess.NotRunning:
            self.stopping = True
            self.log.emit("Stopping husk.")
            self.proc.kill()

    def _next(self):
        job = next((j for j in self.jobs if j.status == "queued"), None)
        if job is None:
            self.idle.emit()
            return
        self._run(job)

    def _run(self, job):
        self.job = job
        v = job.resolved_version()
        job.run_version = v
        job.status, job.started, job.finished, job.exit_code = "running", hj.now(), None, None
        job.frames_written, job.progress = 0, 0
        job.ocio = os.environ.get("OCIO") or hj.project_ocio(job.shot.project_root)
        folder = job.folder(v)
        try:
            os.makedirs(folder, exist_ok=True)
            if not job.is_test:
                job.svn = hj.svn_revision(job.shot.project_root)
                job.write_manifest(v)                  # claims the version folder before husk starts
                self.logfile = open(os.path.join(folder, hj.LOG), "w", encoding="utf-8", errors="replace")
        except OSError as e:
            self._finish(job, "failed", f"Could not write to {folder}: {e}")
            return
        args = job.args(v)
        self.log.emit(f"\n=== {job.shot.name} · {job.settings.name} · "
                      f"{'test frame' if job.is_test else f'v{v:03d}'} · {job.start}-{job.end} ===")
        self.log.emit(job.command_line(v))
        if hj.is_steam(job.husk):
            self.log.emit(f"Steam husk: SteamAppId={hj.STEAM_APPID} is set so Steam can licence it.")
        self.changed.emit(job)

        env = QProcessEnvironment()
        for k, val in hj.husk_env(os.environ, job.husk, job.shot.project_root, job.output_root, job.ocio).items():
            env.insert(k, val)
        p = QProcess(self)
        p.setProgram(job.husk)
        p.setArguments(args)
        p.setProcessEnvironment(env)
        p.setWorkingDirectory(os.path.dirname(job.husk))
        p.setProcessChannelMode(QProcess.MergedChannels)
        p.readyReadStandardOutput.connect(self._read)
        p.finished.connect(self._finished)
        p.errorOccurred.connect(self._error)
        self.proc = p
        p.start()
        self.timer.start()

    def _read(self):
        text = bytes(self.proc.readAllStandardOutput()).decode("utf-8", errors="replace")
        if self.logfile:
            self.logfile.write(text)
            self.logfile.flush()
        for line in text.splitlines():
            pct = hj.parse_progress(line)
            if pct is not None and self.job:
                self.job.progress = pct
                self.changed.emit(self.job)
            if line.strip():
                self.log.emit(line.rstrip())

    def _poll(self):
        if self.job and self.job.run_version is not None:
            n = self.job.count_written(self.job.run_version)
            if n != self.job.frames_written:
                self.job.frames_written = n
                self.changed.emit(self.job)

    def _error(self, err):
        if err == QProcess.FailedToStart and self.job:
            self._finish(self.job, "failed", f"husk did not start: {self.proc.errorString()}")

    def _finished(self, code, exit_status):
        if self.job is None:
            return
        self._read()
        self.job.exit_code = code
        if self.stopping:
            status = "stopped"
        elif exit_status == QProcess.NormalExit and code == 0:
            status = "done"
        else:
            status = "failed"
        self._finish(self.job, status, f"husk exited with code {code}.")

    def _finish(self, job, status, message):
        self.timer.stop()
        self._poll()
        job.status, job.finished = status, hj.now()
        self.log.emit(message)
        if job.run_version is not None and not job.is_test:
            try:
                job.write_manifest(job.run_version)
            except OSError as e:
                self.log.emit(f"Could not update the manifest: {e}")
        if job.is_test and status == "done":
            self.log.emit(f"Test frame written to {job.test_dir}")
        if self.logfile:
            self.logfile.close()
            self.logfile = None
        self.changed.emit(job)
        self.job, self.proc = None, None
        if self.stopping:
            self.stopping = False
            self.idle.emit()
        else:
            QTimer.singleShot(0, self._next)


# -------------------------------------------------------------------------------------------- window
class Window(QMainWindow):
    def __init__(self, start_path=None, settings=None):
        super().__init__()
        self.setWindowTitle("Render queue")
        self.settings = settings or QSettings("Myreze", "RenderQueue")
        self.project_root = None
        self.shots = []
        self.info_cache = {}
        self.runner = Runner(self)
        self.runner.changed.connect(self._job_changed)
        self.runner.log.connect(self._log)
        self.runner.idle.connect(self._update_buttons)
        self._build()
        self._restore(start_path)

    # ---------------------------------------------------------------- layout
    def _build(self):
        # left: where things are, and the shots
        self.project_edit = QLineEdit(placeholderText="Project root (the folder with fragment_types.json)")
        self.project_edit.editingFinished.connect(lambda: self.set_project(self.project_edit.text()))
        pb = QPushButton("Browse…", clicked=self._browse_project)
        self.output_edit = QLineEdit(placeholderText="$OUTPUT: where frames go")
        self.output_edit.editingFinished.connect(self._output_changed)
        ob = QPushButton("Browse…", clicked=self._browse_output)
        self.husk_combo = QComboBox(editable=True)
        self.husk_combo.setInsertPolicy(QComboBox.NoInsert)
        self.husk_combo.lineEdit().setPlaceholderText("husk executable")
        self.husk_combo.currentTextChanged.connect(self._husk_changed)
        hb = QPushButton("Browse…", clicked=self._browse_husk)
        self.husk_note = QLabel(wordWrap=True)
        self.husk_note.setStyleSheet(f"color:{DIM};")

        self.tree = QTreeWidget()
        self.tree.setHeaderLabels(["Shot", "Frames", "fps"])
        self.tree.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.tree.header().setSectionResizeMode(0, QHeaderView.Stretch)
        self.tree.itemSelectionChanged.connect(self._shot_selected)
        rb = QPushButton("Refresh", clicked=self.refresh)

        left = QWidget()
        lv = QVBoxLayout(left)
        lv.setContentsMargins(8, 8, 4, 8)
        for title, widget, button in (("Project", self.project_edit, pb), ("Output root", self.output_edit, ob),
                                      ("husk", self.husk_combo, hb)):
            lv.addWidget(section(title))
            row = QHBoxLayout()
            row.addWidget(widget, 1)
            row.addWidget(button)
            lv.addLayout(row)
        lv.addWidget(self.husk_note)
        head = QHBoxLayout()
        head.addWidget(section("Shots"))
        head.addStretch()
        head.addWidget(rb)
        lv.addLayout(head)
        lv.addWidget(self.tree, 1)

        # right: what to render
        self.shot_label = QLabel(wordWrap=True)
        self.problems = QLabel(wordWrap=True)
        self.settings_combo = QComboBox()
        self.settings_combo.currentIndexChanged.connect(self._update_preview)
        self.settings_info = QLabel(wordWrap=True, alignment=Qt.AlignLeft | Qt.AlignTop)
        self.settings_info.setStyleSheet(f"color:{DIM};")
        self.use_range = QCheckBox("The shot's range", checked=True, toggled=self._range_toggled)
        self.start_spin, self.end_spin, self.step_spin = (QSpinBox(), QSpinBox(), QSpinBox())
        for s in (self.start_spin, self.end_spin):
            s.setRange(-100000, 1000000)
        self.step_spin.setRange(1, 1000)
        for s in (self.start_spin, self.end_spin, self.step_spin):
            s.valueChanged.connect(self._update_preview)
        self.auto_version = QCheckBox("Next free", checked=True, toggled=self._version_toggled)
        self.version_spin = VersionSpin(minimum=1, maximum=999, enabled=False)
        self.version_spin.valueChanged.connect(self._update_preview)
        self.engine_combo = QComboBox()
        self.engine_combo.addItem("From the render settings", "")
        self.engine_combo.addItem("XPU", "xpu")
        self.engine_combo.addItem("CPU", "cpu")
        self.engine_combo.currentIndexChanged.connect(self._update_preview)
        self.skip_check = QCheckBox("Skip frames already on disk (resume into a version)")
        self.skip_check.toggled.connect(self._update_preview)
        self.extra_edit = QLineEdit(placeholderText="Extra husk arguments, e.g. --res 960 540 -p 16")
        self.extra_edit.textChanged.connect(self._update_preview)
        self.preview = QPlainTextEdit(readOnly=True)
        self.preview.setFont(mono())
        self.preview.setLineWrapMode(QPlainTextEdit.WidgetWidth)

        self.test_btn = QPushButton("Test frame", clicked=self._test_frame,
                                    toolTip="Render the first frame of the current shot into a temporary folder,\n"
                                            "to check that husk starts and is licensed.")
        self.add_btn = QPushButton("Add to queue", clicked=lambda: self._add(start=False))
        self.render_btn = QPushButton("Render", clicked=lambda: self._add(start=True))
        self.render_btn.setDefault(True)

        right = QWidget()
        rv = QVBoxLayout(right)
        rv.setContentsMargins(4, 8, 8, 8)
        rv.addWidget(section("Shot"))
        rv.addWidget(self.shot_label)
        rv.addWidget(self.problems)
        rv.addWidget(section("Render"))
        form = QFormLayout()
        form.addRow("Settings", self.settings_combo)
        form.addRow("", self.settings_info)
        frames = QHBoxLayout()
        frames.addWidget(self.use_range)
        for lab, w in (("from", self.start_spin), ("to", self.end_spin), ("step", self.step_spin)):
            frames.addWidget(QLabel(lab))
            frames.addWidget(w)
        frames.addStretch()
        form.addRow("Frames", frames)
        ver = QHBoxLayout()
        ver.addWidget(self.auto_version)
        ver.addWidget(self.version_spin)
        ver.addStretch()
        form.addRow("Version", ver)
        form.addRow("Engine", self.engine_combo)
        form.addRow("", self.skip_check)
        form.addRow("Extra", self.extra_edit)
        rv.addLayout(form)
        rv.addWidget(section("Output and command"))
        rv.addWidget(self.preview, 1)
        buttons = QHBoxLayout()
        buttons.addWidget(self.test_btn)
        buttons.addStretch()
        buttons.addWidget(self.add_btn)
        buttons.addWidget(self.render_btn)
        rv.addLayout(buttons)

        # bottom: the queue and the log
        self.table = QTableWidget(0, 6)
        self.table.setHorizontalHeaderLabels(["Shot", "Settings", "Frames", "Version", "Status", "Progress"])
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.verticalHeader().hide()
        self.table.horizontalHeader().setSectionResizeMode(5, QHeaderView.Stretch)
        self.table.itemSelectionChanged.connect(self._update_buttons)
        self.table.doubleClicked.connect(self._open_job_folder)
        self.start_btn = QPushButton("Start", clicked=self.runner.start)
        self.stop_btn = QPushButton("Stop", clicked=self.runner.stop)
        self.remove_btn = QPushButton("Remove", clicked=self._remove)
        self.clear_btn = QPushButton("Clear finished", clicked=self._clear_finished)
        self.folder_btn = QPushButton("Open folder", clicked=self._open_job_folder)
        self.log_view = QPlainTextEdit(readOnly=True)
        self.log_view.setFont(mono())
        self.log_view.setMaximumBlockCount(20000)

        queue = QWidget()
        qv = QVBoxLayout(queue)
        qv.setContentsMargins(8, 4, 8, 8)
        qh = QHBoxLayout()
        qh.addWidget(section("Queue"))
        qh.addStretch()
        for b in (self.start_btn, self.stop_btn, self.remove_btn, self.clear_btn, self.folder_btn):
            qh.addWidget(b)
        qv.addLayout(qh)
        qv.addWidget(self.table)
        logw = QWidget()
        lw = QVBoxLayout(logw)
        lw.setContentsMargins(8, 4, 8, 8)
        lw.addWidget(section("husk output"))
        lw.addWidget(self.log_view)

        top = QSplitter(Qt.Horizontal)
        top.addWidget(left)
        top.addWidget(right)
        top.setSizes([380, 620])
        bottom = QSplitter(Qt.Horizontal)
        bottom.addWidget(queue)
        bottom.addWidget(logw)
        bottom.setSizes([560, 440])
        self.split = QSplitter(Qt.Vertical)
        self.split.addWidget(top)
        self.split.addWidget(bottom)
        self.split.setSizes([560, 300])
        self.setCentralWidget(self.split)
        self.resize(1200, 860)

        refresh = QAction("Refresh", self, shortcut=QKeySequence.Refresh, triggered=self.refresh)
        self.addAction(refresh)
        self._update_buttons()

    def _restore(self, start_path):
        geo = self.settings.value("geometry")
        if geo is not None:
            self.restoreGeometry(geo)
        self.output_edit.setText(self.settings.value("output", "") or os.environ.get("OUTPUT", ""))
        found = hj.find_husk()
        saved = self.settings.value("husk", "")
        for p in found:
            self.husk_combo.addItem(p)
        if saved and saved not in found:
            self.husk_combo.insertItem(0, saved)
        self.husk_combo.setCurrentText(saved or (found[0] if found else ""))
        self._husk_changed(self.husk_combo.currentText())
        pick = None
        path = start_path or self.settings.value("project", "") or os.environ.get("PROJECT", "")
        if start_path and os.path.isfile(start_path):
            pick = os.path.abspath(start_path)
        if path:
            self.set_project(path, select=pick)

    def closeEvent(self, e):
        if self.runner.running:
            if QMessageBox.question(self, "Render queue", "A render is running. Stop it and quit?") != \
                    QMessageBox.Yes:
                e.ignore()
                return
            self.runner.stop()
            if self.runner.proc:
                self.runner.proc.waitForFinished(5000)
        self.settings.setValue("geometry", self.saveGeometry())
        super().closeEvent(e)

    # ---------------------------------------------------------------- project, output, husk
    def _browse_project(self):
        d = QFileDialog.getExistingDirectory(self, "Project root", self.project_edit.text())
        if d:
            self.set_project(d)

    def _browse_output(self):
        d = QFileDialog.getExistingDirectory(self, "Output root", self.output_edit.text())
        if d:
            self.output_edit.setText(d)
            self._output_changed()

    def _browse_husk(self):
        f, _ = QFileDialog.getOpenFileName(self, "husk", os.path.dirname(self.husk_combo.currentText()),
                                           "husk (husk.exe husk);;All files (*)")
        if f:
            self.husk_combo.setCurrentText(f)

    def _output_changed(self):
        self.settings.setValue("output", self.output_edit.text().strip())
        self._update_preview()

    def _husk_changed(self, text):
        self.settings.setValue("husk", text.strip())
        if not text.strip():
            self.husk_note.setText(f"<span style='color:{ERR}'>No husk found. Browse to husk.exe in your "
                                   f"Houdini's bin folder.</span>")
        elif not os.path.isfile(text.strip()):
            self.husk_note.setText(f"<span style='color:{ERR}'>That file doesn't exist.</span>")
        elif hj.is_steam(text):
            self.husk_note.setText("Steam edition: Steam must be running and signed in. Run Test frame first.")
        else:
            self.husk_note.setText("")
        self._update_preview()

    def set_project(self, path, select=None):
        path = (path or "").strip()
        if not path:
            return
        try:
            root = hj.find_project_root(path)
        except ValueError as e:
            self.project_edit.setText(path)
            self._log(str(e))
            self.tree.clear()
            return
        self.project_root = root
        self.project_edit.setText(root)
        self.settings.setValue("project", root)
        self.refresh(select=select)

    def refresh(self, select=None):
        if not self.project_root:
            return
        keep = select and [select] or [s.path for s in self.selected_shots()]
        self.info_cache.clear()
        self.shots = hj.list_shots(self.project_root)
        self.tree.clear()
        folders = {s.folder for s in self.shots}
        groups = {}
        for s in self.shots:
            key = f"{s.folder} / {s.sequence}" if len(folders) > 1 else s.sequence
            if key not in groups:
                groups[key] = QTreeWidgetItem(self.tree, [key])
                groups[key].setFlags(groups[key].flags() & ~Qt.ItemIsSelectable)
                groups[key].setExpanded(True)
            rng = f"{s.start:g}–{s.end:g}" if s.start is not None and s.end is not None else "no range"
            it = QTreeWidgetItem(groups[key], [s.name, rng, f"{s.fps:g}" if s.fps else ""])
            it.setData(0, Qt.UserRole, s)
            if s.start is None:
                it.setForeground(1, QColor(WARN))
            if os.path.normcase(s.path) in {os.path.normcase(k) for k in keep}:
                it.setSelected(True)
        if not self.shots:
            self._log(f"No shots under {os.path.join(self.project_root, 'content', '*', 'shots')}.")
        self._shot_selected()

    # ---------------------------------------------------------------- selection and preview
    def selected_shots(self):
        return [it.data(0, Qt.UserRole) for it in self.tree.selectedItems() if it.data(0, Qt.UserRole)]

    def current_shot(self):
        it = self.tree.currentItem()
        s = it.data(0, Qt.UserRole) if it else None
        if s in self.selected_shots():
            return s
        sel = self.selected_shots()
        return sel[0] if sel else None

    def info(self, shot):
        if shot.path not in self.info_cache:
            try:
                self.info_cache[shot.path] = hj.read_render_info(shot.path)
            except Exception as e:                     # noqa: BLE001
                self.info_cache[shot.path] = hj.RenderInfo([], False, [f"Could not open the shot: {e}"])
        return self.info_cache[shot.path]

    def _shot_selected(self):
        shot = self.current_shot()
        sel = self.selected_shots()
        keep = self.settings_combo.currentText()
        self.settings_combo.blockSignals(True)
        self.settings_combo.clear()
        if not shot:
            self.shot_label.setText(f"<span style='color:{DIM}'>Select one or more shots.</span>")
            self.problems.setText("")
        else:
            info = self.info(shot)
            more = f" (and {len(sel) - 1} more selected)" if len(sel) > 1 else ""
            rng = f"{shot.start:g}–{shot.end:g}" if shot.start is not None else "no frame range in the shot"
            self.shot_label.setText(f"<b>{shot.name}</b>{more}<br><span style='color:{DIM}'>{shot.rel}"
                                    f" · {rng}</span>")
            lines = [f"<span style='color:{ERR}'>✕ {p}</span>" for p in info.problems]
            if info.camera_ok:
                lines.insert(0, f"<span style='color:{OK}'>✓ Camera at {hj.SHOT_CAMERA}</span>")
            self.problems.setText("<br>".join(lines))
            for s in info.settings:
                self.settings_combo.addItem(s.name, s.name)
            i = self.settings_combo.findText(keep)
            self.settings_combo.setCurrentIndex(i if i >= 0 else 0)
            if self.use_range.isChecked() and shot.start is not None:
                self._set_range(shot)
        self.settings_combo.blockSignals(False)
        self.version_spin.setEnabled(not self.auto_version.isChecked() and len(sel) <= 1)
        self._update_preview()

    def _set_range(self, shot):
        for spin, v in ((self.start_spin, shot.start), (self.end_spin, shot.end)):
            spin.blockSignals(True)
            spin.setValue(int(v))
            spin.blockSignals(False)

    def _range_toggled(self, on):
        for s in (self.start_spin, self.end_spin):
            s.setEnabled(not on)
        shot = self.current_shot()
        if on and shot and shot.start is not None:
            self._set_range(shot)
        self._update_preview()

    def _version_toggled(self, on):
        self.version_spin.setEnabled(not on and len(self.selected_shots()) <= 1)
        self._update_preview()

    def _make_job(self, shot, settings_name, test=False):
        info = self.info(shot)
        settings = info.get(settings_name)
        if settings is None:
            return None, f"{shot.name} has no render settings named {settings_name}."
        if not settings.products:
            return None, f"{shot.name}: {settings.path} has no render products."
        if not info.camera_ok:
            return None, f"{shot.name} has no camera at {hj.SHOT_CAMERA}."
        if self.use_range.isChecked():
            if shot.start is None or shot.end is None:
                return None, f"{shot.name} has no frame range: set it in the workbench, or untick the shot's range."
            start, end = shot.start, shot.end
        else:
            start, end = self.start_spin.value(), self.end_spin.value()
        if end < start:
            return None, "The last frame comes before the first."
        husk = self.husk_combo.currentText().strip()
        output = self.output_edit.text().strip()
        if not husk or not os.path.isfile(husk):
            return None, "Pick the husk executable first."
        if not output and not test:
            return None, "Pick the output root first."
        version = None
        if not self.auto_version.isChecked() and len(self.selected_shots()) <= 1:
            version = self.version_spin.value()
        job = hj.Job(shot, settings, output, husk, start, end, self.step_spin.value(), version,
                     self.engine_combo.currentData(), self.skip_check.isChecked(), self.extra_edit.text())
        if test:
            job.start = job.end = int(start)
            job.step, job.version = 1, 1
            job.test_dir = os.path.join(tempfile.gettempdir(), "render_queue_test", shot.name)
        return job, None

    def _update_preview(self, *_):
        shot = self.current_shot()
        name = self.settings_combo.currentData()
        if not shot or not name:
            self.preview.setPlainText("")
            self.settings_info.setText("")
            self._update_buttons()
            return
        s = self.info(shot).get(name)
        if s:
            res = f"{s.resolution[0]}×{s.resolution[1]}" if s.resolution else "resolution not set"
            prods = "; ".join(f"{p.name} ({', '.join(p.vars) or 'no vars'})" for p in s.products) or "no products"
            self.settings_info.setText(f"{s.path} · {res} · camera {s.camera or 'not set'}<br>{prods}")
        job, err = self._make_job(shot, name)
        if err:
            self.preview.setPlainText(err)
        else:
            v = job.resolved_version()
            if self.auto_version.isChecked():
                self.version_spin.blockSignals(True)
                self.version_spin.setValue(v)
                self.version_spin.blockSignals(False)
            folder = job.folder(v)
            lines = [f"Folder   {folder}"]
            if os.path.isdir(folder) and os.listdir(folder) and not job.skip_existing:
                lines.append(f"         v{v:03d} already holds files: they will be overwritten.")
            lines += [f"File     {os.path.basename(o)}" for o in job.outputs(v)]
            lines += ["", "Command", job.command_line(v)]
            if len(self.selected_shots()) > 1:
                lines += ["", f"Each of the {len(self.selected_shots())} selected shots is queued with its own "
                              "range and the next free version."]
            self.preview.setPlainText("\n".join(lines))
        self._update_buttons()

    # ---------------------------------------------------------------- queue
    def _add(self, start):
        name = self.settings_combo.currentData()
        if not name:
            self._log("Pick render settings first.")
            return
        added = 0
        for shot in self.selected_shots():
            job, err = self._make_job(shot, name)
            if err:
                self._log(err)
                continue
            self.runner.jobs.append(job)
            self._add_row(job)
            added += 1
        if added and start:
            self.runner.start()
        self._update_buttons()

    def _test_frame(self):
        shot = self.current_shot()
        job, err = self._make_job(shot, self.settings_combo.currentData(), test=True) if shot else (None, "")
        if err or not job:
            self._log(err or "Select a shot first.")
            return
        self.runner.jobs.append(job)
        self._add_row(job)
        self.runner.start()
        self._update_buttons()

    def _add_row(self, job):
        r = self.table.rowCount()
        self.table.insertRow(r)
        bar = QProgressBar(textVisible=True)
        bar.setRange(0, job.count)
        self.table.setCellWidget(r, 5, bar)
        self._fill_row(r, job)

    def _row_of(self, job):
        return self.runner.jobs.index(job) if job in self.runner.jobs else -1

    def _fill_row(self, r, job):
        if job.is_test:
            ver = "test"
        elif job.run_version is not None:
            ver = f"v{job.run_version:03d}"
        else:
            ver = f"v{job.version:03d}" if job.version else "next"
        frames = f"{job.start}–{job.end}" + (f" ×{job.step}" if job.step > 1 else "")
        for c, text in enumerate([job.shot.name, job.settings.name, frames, ver, job.status]):
            it = QTableWidgetItem(text)
            if c == 4:
                it.setForeground(QColor(STATUS_COLOUR.get(job.status, DIM)))
            self.table.setItem(r, c, it)
        bar = self.table.cellWidget(r, 5)
        bar.setValue(min(job.frames_written, job.count))
        pct = f" · {job.progress}%" if job.status == "running" else ""
        bar.setFormat(f"{job.frames_written}/{job.count} frames{pct}")

    def _job_changed(self, job):
        r = self._row_of(job)
        if r >= 0:
            self._fill_row(r, job)
        self._update_buttons()
        if job.status in ("done", "failed", "stopped") and not job.is_test:
            self._update_preview()                     # the next free version has moved on

    def _selected_jobs(self):
        rows = sorted({i.row() for i in self.table.selectedIndexes()})
        return [self.runner.jobs[r] for r in rows if r < len(self.runner.jobs)]

    def _remove(self):
        for job in self._selected_jobs():
            if job.status == "running":
                continue
            r = self._row_of(job)
            self.runner.jobs.pop(r)
            self.table.removeRow(r)
        self._update_buttons()

    def _clear_finished(self):
        for job in [j for j in self.runner.jobs if j.status in ("done", "failed", "stopped")]:
            r = self._row_of(job)
            self.runner.jobs.pop(r)
            self.table.removeRow(r)
        self._update_buttons()

    def _open_job_folder(self, *_):
        jobs = self._selected_jobs()
        if jobs:
            j = jobs[0]
            open_folder(j.folder(j.run_version) if j.run_version is not None or j.is_test
                        else hj.shot_output_dir(j.output_root, j.shot))

    def _update_buttons(self):
        queued = any(j.status == "queued" for j in self.runner.jobs)
        self.start_btn.setEnabled(queued and not self.runner.running)
        self.stop_btn.setEnabled(self.runner.running)
        sel = self._selected_jobs()
        self.remove_btn.setEnabled(any(j.status != "running" for j in sel))
        self.folder_btn.setEnabled(bool(sel))
        self.clear_btn.setEnabled(any(j.status in ("done", "failed", "stopped") for j in self.runner.jobs))
        can = bool(self.selected_shots()) and bool(self.settings_combo.currentData())
        self.add_btn.setEnabled(can)
        self.render_btn.setEnabled(can)
        self.test_btn.setEnabled(can and not self.runner.running)

    def _log(self, text):
        self.log_view.appendPlainText(text)


def main():
    app = QApplication(sys.argv)
    app.setApplicationName("Render queue")
    if theme:
        theme.apply(app)
    w = Window(sys.argv[1] if len(sys.argv) > 1 else None)
    w.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
