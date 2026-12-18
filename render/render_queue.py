"""Render queue: render fragment-pipeline shots on this machine, with Karma (husk) or a Storm greybox
(usdrecord), and turn a greybox into an MP4 (ffmpeg).

Pick shots, pick how to render them, and queue them. Each job renders into its own version folder under
$OUTPUT with a manifest beside the frames, as the vault's Render output spec says. The logic lives in
husk_job.py; this file is the window.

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
EMBREE = "embree"                     # the renderer menu's Embree entry: a greybox through usdrecord's Embree
STATUS_COLOUR = {"queued": DIM, "running": "#0a84ff", "encoding": "#64d2ff", "done": OK, "failed": ERR,
                 "stopped": WARN}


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
    """Runs queued jobs one after another: each one's renderer, then ffmpeg if it wants a movie."""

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
            self.log.emit("Stopping.")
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
        job.movie = job.movie_error = None
        job.ocio = os.environ.get("OCIO") or hj.project_ocio(job.shot.project_root)
        folder = job.folder(v)
        try:
            os.makedirs(folder, exist_ok=True)
            if job.renderer == hj.STORM:
                job.write_session(v)
            if not job.is_test:
                job.svn = hj.svn_revision(job.shot.project_root)
                job.write_manifest(v)                  # claims the version folder before the render starts
                self.logfile = open(os.path.join(folder, job.log_name), "w", encoding="utf-8", errors="replace")
        except OSError as e:
            self._finish(job, "failed", f"Could not write to {folder}: {e}")
            return
        prog, args = job.program(v)
        self.log.emit(f"\n=== {job.shot.name} · {job.label} · "
                      f"{'test frame' if job.is_test else f'v{v:03d}'} · {job.start}-{job.end} ===")
        self.log.emit(job.command_line(v))
        if job.renderer == hj.KARMA and hj.is_steam(job.exe):
            self.log.emit(f"Steam husk: SteamAppId={hj.STEAM_APPID} is set so Steam can licence it.")
        self.changed.emit(job)

        env = QProcessEnvironment()
        for k, val in job.environment(os.environ, v).items():
            env.insert(k, val)
        p = QProcess(self)
        p.setProgram(prog)
        p.setArguments(args)
        p.setProcessEnvironment(env)
        p.setWorkingDirectory(os.path.dirname(job.exe))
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
        if err != QProcess.FailedToStart or not self.job:
            return
        job = self.job
        if job.status == "encoding":
            job.movie_error = f"ffmpeg did not start: {self.proc.errorString()}"
            self._finish(job, "done", job.movie_error + " The frames are done.")
        else:
            self._finish(job, "failed", f"{os.path.basename(job.exe)} did not start: {self.proc.errorString()}")

    def _finished(self, code, exit_status):
        if self.job is None:
            return
        self._read()
        job = self.job
        job.exit_code = code
        if self.stopping:
            status = "stopped"
        elif exit_status == QProcess.NormalExit and code == 0:
            status = "done"
        else:
            status = "failed"
        message = f"{os.path.basename(job.exe)} exited with code {code}."
        if status == "done" and job.wants_movie:
            self.log.emit(message)
            self._encode(job)
            return
        self._finish(job, status, message)

    def _encode(self, job):
        """The movie: ffmpeg over the frames just rendered, into the same version folder."""
        self.timer.stop()
        self._poll()
        ff = job.storm.ffmpeg
        if not ff or not os.path.isfile(ff):
            job.movie_error = "No ffmpeg, so no movie."
            self._finish(job, "done", job.movie_error + " The frames are done.")
            return
        fd, lst = tempfile.mkstemp(prefix="render_queue_", suffix=".ffconcat")
        os.close(fd)
        n = job.write_concat(job.run_version, lst)
        if n == 0:
            job.movie_error = "No frames on disk to make a movie from."
            self._finish(job, "done", job.movie_error)
            return
        job.status = "encoding"
        self.changed.emit(job)
        cmd = job.movie_command(job.run_version, lst, n * job.step)
        self.log.emit(subprocess.list2cmdline(cmd))
        p = QProcess(self)
        p.setProgram(cmd[0])
        p.setArguments(cmd[1:])
        p.setProcessChannelMode(QProcess.MergedChannels)
        p.readyReadStandardOutput.connect(self._read)
        p.finished.connect(lambda code, st: self._encoded(job, lst, code, st))
        p.errorOccurred.connect(self._error)
        self.proc = p
        p.start()

    def _encoded(self, job, lst, code, exit_status):
        if self.job is not job:
            return
        self._read()
        try:
            os.remove(lst)
        except OSError:
            pass
        if self.stopping:
            self._finish(job, "stopped", "Stopped while making the movie.")
        elif exit_status == QProcess.NormalExit and code == 0:
            job.movie = os.path.basename(job.movie_path(job.run_version))
            self._finish(job, "done", f"Movie written: {job.movie}")
        else:
            job.movie_error = f"ffmpeg exited with code {code}."
            self._finish(job, "done", job.movie_error + " The frames are done.")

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
        self.renderers = None                          # what usdrecord offers, once asked; None: not known
        self.probe = None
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
        self.husk_combo = self._tool_combo("husk executable (Karma)")
        self.usdrecord_combo = self._tool_combo("usdrecord (Storm greybox)")
        self.ffmpeg_combo = self._tool_combo("ffmpeg (greybox movies)")
        hb = QPushButton("Browse…", clicked=lambda: self._browse_tool(self.husk_combo, "husk"))
        ub = QPushButton("Browse…", clicked=lambda: self._browse_tool(self.usdrecord_combo, "usdrecord"))
        fb = QPushButton("Browse…", clicked=lambda: self._browse_tool(self.ffmpeg_combo, "ffmpeg"))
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
        for title, widget, button in (("Project", self.project_edit, pb), ("Output root", self.output_edit, ob)):
            lv.addWidget(section(title))
            row = QHBoxLayout()
            row.addWidget(widget, 1)
            row.addWidget(button)
            lv.addLayout(row)
        lv.addWidget(section("Tools"))
        tools = QFormLayout()
        for title, widget, button in (("husk", self.husk_combo, hb), ("usdrecord", self.usdrecord_combo, ub),
                                      ("ffmpeg", self.ffmpeg_combo, fb)):
            row = QHBoxLayout()
            row.addWidget(widget, 1)
            row.addWidget(button)
            tools.addRow(title, row)
        lv.addLayout(tools)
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
        self.renderer_combo = QComboBox()
        self.renderer_combo.addItem("Karma (husk)", hj.KARMA)
        self.renderer_combo.addItem("Storm greybox (usdrecord)", hj.STORM)
        self.renderer_combo.addItem("Embree greybox (usdrecord)", EMBREE)
        self.renderer_combo.currentIndexChanged.connect(self._renderer_changed)
        self.settings_combo = QComboBox()
        self.settings_combo.currentIndexChanged.connect(self._update_preview)
        self.purpose_combo = QComboBox()
        self.purpose_combo.addItem("Proxies", "proxy")
        self.purpose_combo.addItem("Render geometry", "render")
        self.light_combo = QComboBox()
        self.light_combo.addItem("Dome work light", "dome")
        self.light_combo.addItem("The shot's lights", "scene")
        self.light_combo.addItem("Camera light only", "camera")
        self.light_combo.addItem("The shot's lights and a camera light", "both")
        self.width_spin = QSpinBox(minimum=128, maximum=8192, singleStep=64, suffix=" px wide")
        self.width_spin.setValue(1280)
        self.complexity_combo = QComboBox()
        for c in ("low", "medium", "high", "veryhigh"):
            self.complexity_combo.addItem(c, c)
        self.movie_check = QCheckBox("Make an MP4 when the frames are done", checked=True)
        for w in (self.purpose_combo, self.light_combo, self.complexity_combo):
            w.currentIndexChanged.connect(self._update_preview)
        self.width_spin.valueChanged.connect(self._update_preview)
        self.movie_check.toggled.connect(self._update_preview)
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
        self.form = form
        form.addRow("Renderer", self.renderer_combo)
        form.addRow("Settings", self.settings_combo)
        form.addRow("", self.settings_info)
        form.addRow("Geometry", self.purpose_combo)
        form.addRow("Light", self.light_combo)
        form.addRow("Size", self.width_spin)
        form.addRow("Complexity", self.complexity_combo)
        form.addRow("", self.movie_check)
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
        self.karma_rows = [self.settings_combo, self.settings_info, self.engine_combo, self.skip_check]
        self.storm_rows = [self.purpose_combo, self.light_combo, self.width_spin, self.complexity_combo,
                           self.movie_check]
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
        lw.addWidget(section("Log"))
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
        for combo, key, finder in ((self.husk_combo, "husk", hj.find_husk),
                                   (self.usdrecord_combo, "usdrecord", hj.find_usdrecord),
                                   (self.ffmpeg_combo, "ffmpeg", hj.find_ffmpeg)):
            found = finder()
            saved = self.settings.value(key, "")
            for p in found:
                combo.addItem(p)
            if saved and saved not in found:
                combo.insertItem(0, saved)
            combo.setCurrentText(saved or (found[0] if found else ""))
            combo.currentTextChanged.connect(lambda text, k=key: self._tool_changed(k, text))
        self._restore_options()
        self._probe_usdrecord()
        self._tools_note()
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

    def _tool_combo(self, placeholder):
        c = QComboBox(editable=True)
        c.setInsertPolicy(QComboBox.NoInsert)
        c.lineEdit().setPlaceholderText(placeholder)
        return c

    def _browse_tool(self, combo, name):
        f, _ = QFileDialog.getOpenFileName(self, name, os.path.dirname(combo.currentText()),
                                           f"{name} ({name}.exe {name}.cmd {name} {name}.py);;All files (*)")
        if f:
            combo.setCurrentText(f)

    def _restore_options(self):
        """The renderer and Storm options as they were last time."""
        st = self.settings
        for combo, key in ((self.renderer_combo, "renderer"), (self.purpose_combo, "storm_purpose"),
                           (self.complexity_combo, "storm_complexity"), (self.light_combo, "storm_light")):
            i = combo.findData(st.value(key, combo.currentData()))
            combo.setCurrentIndex(max(i, 0))
        self.width_spin.setValue(int(st.value("storm_width", 1280)))
        self.movie_check.setChecked(st.value("storm_movie", "true") in (True, "true"))
        self._renderer_changed()

    def _save_options(self):
        st = self.settings
        st.setValue("renderer", self.renderer_combo.currentData())
        st.setValue("storm_purpose", self.purpose_combo.currentData())
        st.setValue("storm_complexity", self.complexity_combo.currentData())
        st.setValue("storm_light", self.light_combo.currentData())
        st.setValue("storm_width", self.width_spin.value())
        st.setValue("storm_movie", self.movie_check.isChecked())

    def _output_changed(self):
        self.settings.setValue("output", self.output_edit.text().strip())
        self._update_preview()

    def _tool_changed(self, key, text):
        self.settings.setValue(key, text.strip())
        if key == "usdrecord":
            self._probe_usdrecord()
        self._tools_note()
        self._update_preview()

    def _probe_usdrecord(self):
        """Ask usdrecord which renderers it has (its --help lists them), in the background, so a renderer this
        OpenUSD build lacks, such as Embree, can't be picked."""
        if self.probe and self.probe.state() != QProcess.NotRunning:
            self.probe.kill()
        self.renderers = None
        self._apply_renderers()
        path = self.usdrecord_combo.currentText().strip()
        if not path or not os.path.isfile(path):
            return
        prog, args = hj.usdrecord_command(path, ["--help"])
        env = QProcessEnvironment()
        base = hj.python_env(os.environ, prog) if os.path.basename(prog).lower().startswith("python") else os.environ
        for k, v in base.items():
            env.insert(k, v)
        p = QProcess(self)
        p.setProgram(prog)
        p.setArguments(args)
        p.setProcessEnvironment(env)
        p.setProcessChannelMode(QProcess.MergedChannels)
        p.finished.connect(lambda *_: self._probed(p))
        self.probe = p
        p.start()

    def _probed(self, p):
        if p is not self.probe:
            return
        text = bytes(p.readAllStandardOutput()).decode("utf-8", errors="replace")
        self.renderers = hj.usdrecord_renderers(text)
        self._apply_renderers()

    def embree_available(self):
        return self.renderers is None or "Embree" in self.renderers

    def _apply_renderers(self):
        i = self.renderer_combo.findData(EMBREE)
        item = self.renderer_combo.model().item(i) if i >= 0 else None
        if item is None:
            return
        ok = self.embree_available()
        item.setEnabled(ok)
        item.setToolTip("" if ok else "This usdrecord has no Embree: its OpenUSD was built without it "
                                      f"(it offers {', '.join(self.renderers or [])}).")
        if not ok and self.renderer_combo.currentData() == EMBREE:
            self.renderer_combo.setCurrentIndex(self.renderer_combo.findData(hj.STORM))
            self._log("This usdrecord has no Embree, so the renderer is back on Storm greybox.")
        self._tools_note()

    def _tools_note(self):
        """One line per tool that needs attention, for the renderer in use."""
        storm = self._storm()
        husk = self.husk_combo.currentText().strip()
        rec = self.usdrecord_combo.currentText().strip()
        ff = self.ffmpeg_combo.currentText().strip()
        lines = []
        if not storm:
            if not husk:
                lines.append(f"<span style='color:{ERR}'>No husk found. Browse to husk.exe in your Houdini's "
                             f"bin folder.</span>")
            elif not os.path.isfile(husk):
                lines.append(f"<span style='color:{ERR}'>husk: that file doesn't exist.</span>")
            elif hj.is_steam(husk):
                lines.append("Steam edition: Steam must be running and signed in. Run Test frame first.")
        else:
            if not rec or not os.path.isfile(rec):
                lines.append(f"<span style='color:{ERR}'>No usdrecord. Run workbench\\setup_viewport.bat, "
                             f"which installs OpenUSD with Storm, and open the render queue again.</span>")
            if self.movie_check.isChecked() and (not ff or not os.path.isfile(ff)):
                lines.append(f"<span style='color:{WARN}'>No ffmpeg, so no movie. Run setup_viewport.bat again "
                             f"(it installs ffmpeg), or browse to one.</span>")
        self.husk_note.setText("<br>".join(lines))
        self.husk_note.setVisible(bool(lines))

    def _renderer_changed(self, *_):
        storm = self._storm()
        for w in self.karma_rows:
            self.form.setRowVisible(w, not storm)
        for w in self.storm_rows:
            self.form.setRowVisible(w, storm)
        if hasattr(self, "tree"):
            self._shot_selected()                      # the shot's problems depend on the renderer
        self.extra_edit.setPlaceholderText("Extra usdrecord arguments, e.g. --enableDomeLightVisibility" if storm
                                           else "Extra husk arguments, e.g. --res 960 540 -p 16")
        self._tools_note()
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
            renderer = hj.STORM if self._storm() else hj.KARMA
            lines = [f"<span style='color:{ERR}'>✕ {p}</span>" for p in info.problems_for(renderer)]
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

    def _storm(self):
        """True for either greybox: both run usdrecord, with Storm or with Embree."""
        return self.renderer_combo.currentData() in (hj.STORM, EMBREE)

    def _make_job(self, shot, settings_name, test=False):
        storm = self._storm()
        info = self.info(shot)
        settings = None
        if not storm:
            settings = info.get(settings_name) if settings_name else None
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
        exe = (self.usdrecord_combo if storm else self.husk_combo).currentText().strip()
        output = self.output_edit.text().strip()
        if not exe or not os.path.isfile(exe):
            return None, "Pick usdrecord first (Tools, on the left)." if storm else "Pick the husk executable first."
        if not output and not test:
            return None, "Pick the output root first."
        version = None
        if not self.auto_version.isChecked() and len(self.selected_shots()) <= 1:
            version = self.version_spin.value()
        opts = None
        if storm:
            opts = hj.StormOptions(self.purpose_combo.currentData(), self.light_combo.currentData(),
                                   self.width_spin.value(), self.complexity_combo.currentData(),
                                   self.movie_check.isChecked(), self.ffmpeg_combo.currentText().strip(), shot.fps,
                                   "Embree" if self.renderer_combo.currentData() == EMBREE else "Storm")
        job = hj.Job(shot, settings, output, exe, start, end, self.step_spin.value(), version,
                     "" if storm else self.engine_combo.currentData(), self.skip_check.isChecked(),
                     self.extra_edit.text(), hj.STORM if storm else hj.KARMA, opts)
        if test:
            job.start = job.end = int(start)
            job.step, job.version = 1, 1
            job.test_dir = os.path.join(tempfile.gettempdir(), "render_queue_test", shot.name)
        return job, None

    def _update_preview(self, *_):
        if not hasattr(self, "karma_rows"):
            return                                     # still building
        self._save_options()
        shot = self.current_shot()
        storm = self._storm()
        name = self.settings_combo.currentData()
        if not shot or (not storm and not name):
            self.preview.setPlainText("")
            self.settings_info.setText("")
            self._update_buttons()
            return
        s = None if storm else self.info(shot).get(name)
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
            if storm:
                off = {"camera": ", the shot's lights off",
                       "dome": f", a white dome work light ({hj.WORKLIGHT}) instead of the shot's lights"}.get(
                    job.storm.light, "")
                if job.storm.delegate == "Embree":
                    lines.append(f"Session  {hj.SESSION}  (this render only{off}; Embree ignores materials, so "
                                 "surfaces take their display colour, with ambient occlusion)")
                else:
                    lines.append(f"Session  {hj.SESSION}  (clay on every surface{off}; this render only)")
                if job.wants_movie:
                    lines.append(f"Movie    {os.path.basename(job.movie_path(v))}  at {job.storm.fps:g} fps")
            lines += ["", "Command", job.command_line(v)]
            if len(self.selected_shots()) > 1:
                lines += ["", f"Each of the {len(self.selected_shots())} selected shots is queued with its own "
                              "range and the next free version."]
            self.preview.setPlainText("\n".join(lines))
        self._update_buttons()

    # ---------------------------------------------------------------- queue
    def _add(self, start):
        name = self.settings_combo.currentData()
        if not name and not self._storm():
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
        for c, text in enumerate([job.shot.name, job.label, frames, ver, job.status]):
            it = QTableWidgetItem(text)
            if c == 4:
                it.setForeground(QColor(STATUS_COLOUR.get(job.status, DIM)))
            self.table.setItem(r, c, it)
        bar = self.table.cellWidget(r, 5)
        bar.setValue(min(job.frames_written, job.count))
        pct = f" · {job.progress}%" if job.status == "running" and job.renderer == hj.KARMA else ""
        if job.status == "encoding":
            pct = " · making movie"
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
            if job.status in ("running", "encoding"):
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
        self.remove_btn.setEnabled(any(j.status not in ("running", "encoding") for j in sel))
        self.folder_btn.setEnabled(bool(sel))
        self.clear_btn.setEnabled(any(j.status in ("done", "failed", "stopped") for j in self.runner.jobs))
        can = bool(self.selected_shots()) and (self._storm() or bool(self.settings_combo.currentData()))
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
