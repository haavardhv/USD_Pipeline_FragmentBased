"""Render queue: render fragment-pipeline shots on this machine, with Karma (husk) or as a greybox (Storm,
through usdrecord), and turn a greybox into an MP4 (ffmpeg).

Pick shots, pick how to render them, and queue them. Each job renders into its own version folder under
$OUTPUT with a manifest beside the frames, as the vault's Render output spec says. A greybox shows a live
preview of one frame while you set it up. The logic lives in husk_job.py; this file is the window.

    python render_queue.py [project root or shot file]
"""
import os
import subprocess
import sys
import tempfile
import time

from PySide6.QtCore import QObject, QProcess, QProcessEnvironment, QSettings, Qt, QTimer, Signal
import json

from PySide6.QtGui import (QAction, QColor, QFontDatabase, QImage, QImageReader, QKeySequence, QPainter,
                           QPainterPath, QPen, QPixmap)
from PySide6.QtWidgets import (QAbstractItemView, QApplication, QButtonGroup, QCheckBox, QComboBox, QDialog,
                               QDialogButtonBox, QFileDialog, QFormLayout, QFrame, QHBoxLayout, QHeaderView, QLabel,
                               QLineEdit, QMainWindow, QMessageBox, QPlainTextEdit, QProgressBar, QPushButton,
                               QSizePolicy, QSlider, QSpinBox, QSplitter, QTableWidget, QTableWidgetItem, QToolButton,
                               QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget)

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import husk_job as hj  # noqa: E402

try:                                                   # the workbench's look, when it sits beside us
    sys.path.insert(0, os.path.join(os.path.dirname(HERE), "workbench"))
    import theme  # noqa: E402
except Exception:                                      # noqa: BLE001
    theme = None

ERR, WARN, OK, DIM, ACCENT = "#ff453a", "#ffd60a", "#30d158", "#98989f", "#0a84ff"
STATUS_COLOUR = {"queued": DIM, "running": ACCENT, "encoding": "#64d2ff", "done": OK, "failed": ERR,
                 "stopped": WARN}
PREVIEW_WIDTH = 640                   # the greybox preview renders this wide, whatever the job's size
SEGMENT_CSS = f"""
QPushButton[segment="true"] {{ padding: 4px 14px; border-radius: 0; }}
QPushButton[segment="true"][first="true"] {{ border-top-left-radius: 6px; border-bottom-left-radius: 6px; }}
QPushButton[segment="true"][last="true"] {{ border-top-right-radius: 6px; border-bottom-right-radius: 6px; }}
QPushButton[segment="true"]:checked {{ background: {ACCENT}; color: white; }}
"""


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


def dim(text=""):
    lab = QLabel(text, wordWrap=True)
    lab.setStyleSheet(f"color:{DIM};")
    return lab


class Segmented(QWidget):
    """A row of buttons where exactly one is on: the conventional control for two or three choices."""

    changed = Signal(object)

    def __init__(self, choices, parent=None):
        super().__init__(parent)
        self.group = QButtonGroup(self, exclusive=True)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        self.buttons = {}
        for i, (label, data) in enumerate(choices):
            b = QPushButton(label, checkable=True)
            b.setProperty("segment", True)
            b.setProperty("first", i == 0)
            b.setProperty("last", i == len(choices) - 1)
            b.setStyleSheet(SEGMENT_CSS)
            self.group.addButton(b)
            self.buttons[data] = b
            lay.addWidget(b)
            b.toggled.connect(lambda on, d=data: on and self.changed.emit(d))
        lay.addStretch()
        next(iter(self.buttons.values())).setChecked(True)

    def value(self):
        return next(d for d, b in self.buttons.items() if b.isChecked())

    def set_value(self, data):
        if data in self.buttons:
            self.buttons[data].setChecked(True)


class Collapsible(QWidget):
    """A header you click to show or hide what's under it."""

    def __init__(self, title, body, open_=False, parent=None):
        super().__init__(parent)
        self.toggle = QToolButton(text=title, checkable=True, checked=open_)
        self.toggle.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        self.toggle.setArrowType(Qt.DownArrow if open_ else Qt.RightArrow)
        self.toggle.setStyleSheet("QToolButton { border: none; color: %s; font-weight: 600; }" % DIM)
        self.body = body
        body.setVisible(open_)
        self.toggle.toggled.connect(self._toggled)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(self.toggle)
        lay.addWidget(body)

    def _toggled(self, on):
        self.toggle.setArrowType(Qt.DownArrow if on else Qt.RightArrow)
        self.body.setVisible(on)


STEPS = ((1, "Every frame"), (2, "Every 2nd frame"), (3, "Every 3rd frame"), (4, "Every 4th frame"),
         (5, "Every 5th frame"), (10, "Every 10th frame"))


def theme_images(app, force=False):
    """The theme draws its ticks and arrows from SVG files. Where Qt can't read SVG (no image plugin for it in
    this environment), checkboxes show no tick and combo and spin boxes no arrow, so fields read as plain text.
    Then draw the same marks as PNGs and point the stylesheet at those instead."""
    if not theme or (not force and b"svg" in [bytes(f) for f in QImageReader.supportedImageFormats()]):
        return None
    d = os.path.join(tempfile.gettempdir(), "mz-render-queue-theme")
    os.makedirs(d, exist_ok=True)
    grey, white = QColor(getattr(theme, "FG2", "#a3a6a9")), QColor("#ffffff")

    def draw(name, size, points, colour, width):
        img = QImage(size * 2, size * 2, QImage.Format_ARGB32)         # twice the size, for high-DPI screens
        img.fill(Qt.transparent)
        p = QPainter(img)
        p.setRenderHint(QPainter.Antialiasing)
        pen = QPen(colour, width * 2)
        pen.setCapStyle(Qt.RoundCap)
        pen.setJoinStyle(Qt.RoundJoin)
        p.setPen(pen)
        path = QPainterPath()
        path.moveTo(points[0][0] * 2, points[0][1] * 2)
        for x, y in points[1:]:
            path.lineTo(x * 2, y * 2)
        p.drawPath(path)
        p.end()
        out = os.path.join(d, name + ".png")
        img.save(out)
        return out.replace(os.sep, "/")

    i = {"down": draw("down", 10, [(2, 3.5), (5, 6.5), (8, 3.5)], grey, 1.4),
         "up": draw("up", 10, [(2, 6.5), (5, 3.5), (8, 6.5)], grey, 1.4),
         "check": draw("check", 16, [(4, 8.5), (6.6, 11), (12, 5.5)], white, 1.8),
         "closed": draw("branch-closed", 12, [(5, 3.7), (7.3, 6), (5, 8.3)], grey, 1),
         "open": draw("branch-open", 12, [(3.7, 5), (6, 7.3), (8.3, 5)], grey, 1)}
    app.setStyleSheet(app.styleSheet() + f"""
QComboBox::down-arrow {{ image: url({i['down']}); width: 9px; height: 9px; }}
QSpinBox::up-arrow, QDoubleSpinBox::up-arrow {{ image: url({i['up']}); width: 9px; height: 9px; }}
QSpinBox::down-arrow, QDoubleSpinBox::down-arrow {{ image: url({i['down']}); width: 9px; height: 9px; }}
QCheckBox::indicator:checked {{ image: url({i['check']}); }}
QTreeView::branch:has-children:closed {{ image: url({i['closed']}); }}
QTreeView::branch:has-children:open {{ image: url({i['open']}); }}
""")
    return i


def readable(name):
    """A filename with its frame token as ####, however the renderer spells it."""
    for token in hj.FRAME_TOKEN.values():
        name = name.replace(token, "####")
    return name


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


# ------------------------------------------------------------------------------------------- preview
class GreyboxPreview(QWidget):
    """One frame of the greybox, rendered by the same usdrecord path as the real render, small, and again
    whenever what it depends on changes. A request that arrives while one renders replaces the next one."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.image = QLabel(alignment=Qt.AlignCenter)
        self.image.setMinimumHeight(180)
        self.image.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.image.setStyleSheet("background: #0e0e10; border-radius: 6px;")
        self.slider = QSlider(Qt.Horizontal)
        self.frame_spin = QSpinBox(minimum=-100000, maximum=1000000)
        self.slider.valueChanged.connect(self.frame_spin.setValue)
        self.frame_spin.valueChanged.connect(self.slider.setValue)
        self.status = dim()
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(self.image, 1)
        row = QHBoxLayout()
        row.addWidget(QLabel("Frame"))
        row.addWidget(self.slider, 1)
        row.addWidget(self.frame_spin)
        lay.addLayout(row)
        lay.addWidget(self.status)
        self.pixmap = None
        self.proc = None
        self.pending = None
        self.running_job = None
        self.started = 0.0
        self.timer = QTimer(self, singleShot=True, interval=350, timeout=self._start)

    def frame(self):
        return self.frame_spin.value()

    def set_range(self, start, end):
        keep = self.frame()
        for w in (self.slider, self.frame_spin):
            w.blockSignals(True)
            w.setRange(int(start), int(end))
        v = keep if start <= keep <= end else int(start)
        self.slider.setValue(v)
        self.frame_spin.setValue(v)
        for w in (self.slider, self.frame_spin):
            w.blockSignals(False)

    def clear(self, message=""):
        self.pending = None
        self.timer.stop()
        self.image.clear()
        self.pixmap = None
        self.image.setText(message)
        self.status.setText("")

    def request(self, job):
        """Render this one-frame job soon, replacing any request not started yet."""
        self.pending = job
        self.timer.start()

    def _start(self):
        if self.pending is None:
            return
        if self.proc and self.proc.state() != QProcess.NotRunning:
            self.timer.start()                         # let the one running finish, then take the newest
            return
        job, self.pending = self.pending, None
        try:
            os.makedirs(job.test_dir, exist_ok=True)
            for n in os.listdir(job.test_dir):
                if n.endswith(".png"):
                    os.remove(os.path.join(job.test_dir, n))
            job.write_session(1)
        except OSError as e:
            self.status.setText(f"<span style='color:{ERR}'>Could not prepare the preview: {e}</span>")
            return
        prog, args = job.program(1)
        env = QProcessEnvironment()
        for k, v in job.environment(os.environ, 1).items():
            env.insert(k, v)
        p = QProcess(self)
        p.setProgram(prog)
        p.setArguments(args)
        p.setProcessEnvironment(env)
        p.setProcessChannelMode(QProcess.MergedChannels)
        p.finished.connect(lambda code, st, p=p, job=job: self._done(p, job, code, st))
        p.errorOccurred.connect(lambda err, p=p, job=job: err == QProcess.FailedToStart and
                                self._done(p, job, -1, QProcess.CrashExit))
        self.proc, self.running_job, self.started = p, job, time.monotonic()
        self.status.setText(f"Rendering frame {job.start}…")
        p.start()

    def _done(self, p, job, code, exit_status):
        if p is not self.proc:
            return
        self.proc = None
        out = bytes(p.readAllStandardOutput()).decode("utf-8", errors="replace").strip()
        path = job.outputs(1)[0].replace(hj.FRAME_TOKEN[hj.STORM], f"{job.start:04d}")
        if exit_status == QProcess.NormalExit and code == 0 and os.path.isfile(path):
            self.pixmap = QPixmap(path)
            self._show()
            self.status.setText(f"Frame {job.start} · {time.monotonic() - self.started:.1f} s · "
                                f"{PREVIEW_WIDTH} px preview")
        else:
            last = out.splitlines()[-1] if out else f"exit code {code}"
            self.status.setText(f"<span style='color:{ERR}'>The preview didn't render: {last}</span>")
        if self.pending is not None:
            self.timer.start()

    def _show(self):
        if self.pixmap and not self.pixmap.isNull():
            self.image.setPixmap(self.pixmap.scaled(self.image.size(), Qt.KeepAspectRatio, Qt.SmoothTransformation))

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._show()

    def stop(self):
        self.pending = None
        self.timer.stop()
        if self.proc and self.proc.state() != QProcess.NotRunning:
            self.proc.kill()
            self.proc.waitForFinished(3000)


# ---------------------------------------------------------------------------------------------- tools
class ToolsDialog(QDialog):
    """Where husk, usdrecord and ffmpeg are. Each is found by itself; this is for when it isn't."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Tools")
        self.setMinimumWidth(620)
        self.combos = {}
        form = QFormLayout()
        for key, what in (("husk", "Karma renders (Houdini's bin folder)"),
                          ("usdrecord", "greyboxes (the workbench's viewport environment)"),
                          ("ffmpeg", "greybox movies (the workbench's viewport environment)")):
            c = QComboBox(editable=True)
            c.setInsertPolicy(QComboBox.NoInsert)
            c.lineEdit().setPlaceholderText(f"{key}, for {what}")
            b = QPushButton("Browse…", clicked=lambda _=False, c=c, k=key: self._browse(c, k))
            row = QHBoxLayout()
            row.addWidget(c, 1)
            row.addWidget(b)
            form.addRow(key, row)
            self.combos[key] = c
        self.note = dim("Each is found by itself: husk in $HFS, your Steam libraries or SideFX installs; usdrecord and "
                        "ffmpeg in the workbench's viewport environment or on PATH. Pick another one here if needed.")
        buttons = QDialogButtonBox(QDialogButtonBox.Close)
        buttons.rejected.connect(self.accept)
        lay = QVBoxLayout(self)
        lay.addLayout(form)
        lay.addWidget(self.note)
        lay.addWidget(buttons)

    def _browse(self, combo, name):
        f, _ = QFileDialog.getOpenFileName(self, name, os.path.dirname(combo.currentText()),
                                           f"{name} ({name}.exe {name}.cmd {name} {name}.py);;All files (*)")
        if f:
            combo.setCurrentText(f)


# -------------------------------------------------------------------------------------------- window
class Window(QMainWindow):
    def __init__(self, start_path=None, settings=None):
        super().__init__()
        self.setWindowTitle("Render queue")
        self.settings = settings or QSettings("Myreze", "RenderQueue")
        self.project_root = None
        self.shots = []
        self.info_cache = {}
        self.building = True
        self.runner = Runner(self)
        self.runner.changed.connect(self._job_changed)
        self.runner.log.connect(self._log)
        self.runner.idle.connect(self._update_buttons)
        self.tools = ToolsDialog(self)
        self.husk_combo = self.tools.combos["husk"]
        self.usdrecord_combo = self.tools.combos["usdrecord"]
        self.ffmpeg_combo = self.tools.combos["ffmpeg"]
        self._build()
        self._restore(start_path)
        self.building = False
        self._shot_selected()

    # ---------------------------------------------------------------- layout
    def _build(self):
        # left: where things are, and the shots
        self.project_edit = QLineEdit(placeholderText="The folder with fragment_types.json")
        self.project_edit.editingFinished.connect(lambda: self.set_project(self.project_edit.text()))
        self.output_edit = QLineEdit(placeholderText="$OUTPUT: where frames go")
        self.output_edit.editingFinished.connect(self._output_changed)
        self.tree = QTreeWidget()
        self.tree.setHeaderLabels(["Shot", "Frames", "fps"])
        self.tree.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.tree.header().setSectionResizeMode(0, QHeaderView.Stretch)
        self.tree.itemSelectionChanged.connect(self._shot_selected)
        self.tools_note = QLabel(wordWrap=True, openExternalLinks=False)
        self.tools_note.linkActivated.connect(lambda _: self.tools.exec())

        left = QWidget()
        lv = QVBoxLayout(left)
        lv.setContentsMargins(10, 8, 4, 8)
        for title, edit, browse in (("Project", self.project_edit, self._browse_project),
                                    ("Output", self.output_edit, self._browse_output)):
            lv.addWidget(section(title))
            row = QHBoxLayout()
            row.addWidget(edit, 1)
            row.addWidget(QPushButton("Browse…", clicked=browse))
            lv.addLayout(row)
        head = QHBoxLayout()
        head.addWidget(section("Shots"))
        head.addStretch()
        head.addWidget(QPushButton("Refresh", clicked=self.refresh, toolTip="Read the shots again (F5)"))
        lv.addLayout(head)
        lv.addWidget(self.tree, 1)
        foot = QHBoxLayout()
        foot.addWidget(self.tools_note, 1)
        foot.addWidget(QPushButton("Tools…", clicked=self.tools.exec,
                                   toolTip="Where husk, usdrecord and ffmpeg are"))
        lv.addLayout(foot)

        # right: what to render
        self.shot_label = QLabel(wordWrap=True)
        self.problems = QLabel(wordWrap=True)
        self.renderer = Segmented([("Karma", hj.KARMA), ("Greybox", hj.STORM)])
        self.renderer.changed.connect(self._renderer_changed)

        self.settings_combo = QComboBox()
        self.settings_combo.currentIndexChanged.connect(self._update_summary)
        self.settings_info = dim()
        self.light = Segmented([("Dome work light", "dome"), ("The shot's lights", "scene")])
        self.light.changed.connect(self._greybox_changed)
        self.size_combo = QComboBox()
        for w in hj.SIZES:
            self.size_combo.addItem(str(w), w)
        self.size_combo.setCurrentIndex(hj.SIZES.index(1920))
        self.size_combo.setMinimumWidth(160)
        self.size_combo.currentIndexChanged.connect(self._update_summary)
        self.proxies_check = QCheckBox("Draw proxies instead of render geometry (faster)")
        self.proxies_check.toggled.connect(self._greybox_changed)
        self.movie_check = QCheckBox("Make an MP4 when the frames are done", checked=True)
        self.movie_check.toggled.connect(self._update_summary)

        self.use_range = QCheckBox("Shot range", checked=True, toggled=self._range_toggled)
        self.start_spin, self.end_spin = QSpinBox(), QSpinBox()
        for s in (self.start_spin, self.end_spin):
            s.setRange(-100000, 1000000)
            s.setEnabled(False)
            s.valueChanged.connect(self._frames_changed)
        self.step_combo = QComboBox()
        for n, label in STEPS:
            self.step_combo.addItem(label, n)
        self.step_combo.currentIndexChanged.connect(self._frames_changed)
        self.version_combo = QComboBox(toolTip="The next free version, or one already on disk to render into again")
        self.version_combo.setMinimumWidth(160)
        self.version_combo.currentIndexChanged.connect(self._update_summary)

        self.engine_combo = QComboBox()
        self.engine_combo.addItem("From the render settings", "")
        self.engine_combo.addItem("XPU", "xpu")
        self.engine_combo.addItem("CPU", "cpu")
        self.engine_combo.currentIndexChanged.connect(self._update_summary)
        self.skip_check = QCheckBox("Skip frames already on disk (resume a version)")
        self.skip_check.toggled.connect(self._update_summary)
        self.extra_edit = QLineEdit()
        self.extra_edit.textChanged.connect(self._update_summary)

        self.preview = GreyboxPreview()
        self.preview.frame_spin.valueChanged.connect(self._greybox_changed)
        self.summary = QLabel(wordWrap=True, textInteractionFlags=Qt.TextSelectableByMouse)
        self.command = QPlainTextEdit(readOnly=True)
        self.command.setFont(mono())
        self.command.setMaximumHeight(90)

        self.test_btn = QPushButton("Test frame", clicked=self._test_frame,
                                    toolTip="Render the shot's first frame into a temporary folder,\n"
                                            "to check that husk starts and is licensed.")
        self.add_btn = QPushButton("Add to queue", clicked=lambda: self._add(start=False))
        self.render_btn = QPushButton("Render", clicked=lambda: self._add(start=True))
        self.render_btn.setDefault(True)

        form = QFormLayout()
        form.setLabelAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.form = form
        form.addRow("Renderer", self.renderer)
        form.addRow("Settings", self.settings_combo)
        form.addRow("", self.settings_info)
        form.addRow("Light", self.light)
        form.addRow("Size", self._left(self.size_combo))
        form.addRow("", self.proxies_check)
        form.addRow("", self.movie_check)
        frames = QHBoxLayout()
        frames.addWidget(self.use_range)
        frames.addWidget(self.start_spin)
        frames.addWidget(QLabel("–"))
        frames.addWidget(self.end_spin)
        frames.addWidget(self.step_combo)
        frames.addStretch()
        form.addRow("Frames", frames)
        form.addRow("Version", self._left(self.version_combo))

        adv = QWidget()
        af = QFormLayout(adv)
        af.setContentsMargins(0, 0, 0, 0)
        af.setLabelAlignment(Qt.AlignRight | Qt.AlignVCenter)
        af.addRow("Engine", self.engine_combo)
        af.addRow("", self.skip_check)
        af.addRow("Arguments", self.extra_edit)
        self.adv_form = af
        self.advanced = Collapsible("Advanced", adv)
        cmd = QWidget()
        cl = QVBoxLayout(cmd)
        cl.setContentsMargins(0, 0, 0, 0)
        cl.addWidget(self.command)
        self.command_box = Collapsible("Command", cmd)

        right = QWidget()
        rv = QVBoxLayout(right)
        rv.setContentsMargins(6, 8, 10, 8)
        rv.addWidget(section("Shot"))
        rv.addWidget(self.shot_label)
        rv.addWidget(self.problems)
        rv.addSpacing(4)
        rv.addLayout(form)
        rv.addWidget(self.advanced)
        rv.addWidget(self.preview, 1)
        self.spacer = QWidget()
        self.spacer.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Expanding)
        rv.addWidget(self.spacer, 1)
        line = QFrame(frameShape=QFrame.HLine)
        line.setStyleSheet("color: #2e2e32;")
        rv.addWidget(line)
        rv.addWidget(self.summary)
        rv.addWidget(self.command_box)
        buttons = QHBoxLayout()
        buttons.addWidget(self.test_btn)
        buttons.addStretch()
        buttons.addWidget(self.add_btn)
        buttons.addWidget(self.render_btn)
        rv.addLayout(buttons)

        # bottom: the queue and the log
        self.table = QTableWidget(0, 6)
        self.table.setHorizontalHeaderLabels(["Shot", "Render", "Frames", "Version", "Status", "Progress"])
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
        qv.setContentsMargins(10, 4, 6, 8)
        qh = QHBoxLayout()
        qh.addWidget(section("Queue"))
        qh.addStretch()
        for b in (self.start_btn, self.stop_btn, self.remove_btn, self.clear_btn, self.folder_btn):
            qh.addWidget(b)
        qv.addLayout(qh)
        qv.addWidget(self.table)
        logw = QWidget()
        lw = QVBoxLayout(logw)
        lw.setContentsMargins(6, 4, 10, 8)
        lw.addWidget(section("Log"))
        lw.addWidget(self.log_view)

        top = QSplitter(Qt.Horizontal)
        top.addWidget(left)
        top.addWidget(right)
        top.setSizes([360, 640])
        bottom = QSplitter(Qt.Horizontal)
        bottom.addWidget(queue)
        bottom.addWidget(logw)
        bottom.setSizes([600, 400])
        self.split = QSplitter(Qt.Vertical)
        self.split.addWidget(top)
        self.split.addWidget(bottom)
        self.split.setSizes([620, 260])
        self.setCentralWidget(self.split)
        self.resize(1200, 900)

        self.addAction(QAction("Refresh", self, shortcut=QKeySequence.Refresh, triggered=self.refresh))

    @staticmethod
    def _left(widget):
        """A control at its own width, at the left of its form row."""
        box = QWidget()
        lay = QHBoxLayout(box)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(widget)
        lay.addStretch()
        box.setProperty("inner", widget)
        return box

    def _restore(self, start_path):
        st = self.settings
        geo = st.value("geometry")
        if geo is not None:
            self.restoreGeometry(geo)
        self.output_edit.setText(st.value("output", "") or os.environ.get("OUTPUT", ""))
        for key, finder in (("husk", hj.find_husk), ("usdrecord", hj.find_usdrecord), ("ffmpeg", hj.find_ffmpeg)):
            combo = self.tools.combos[key]
            found = finder()
            saved = st.value(key, "")
            for p in found:
                combo.addItem(p)
            if saved and saved not in found:
                combo.insertItem(0, saved)
            combo.setCurrentText(saved or (found[0] if found else ""))
            combo.currentTextChanged.connect(lambda text, k=key: self._tool_changed(k, text))
        self.renderer.set_value(st.value("renderer", hj.KARMA))
        light = st.value("storm_light", "dome")
        self.light.set_value(light if light in hj.LIGHTS else "dome")
        w = int(st.value("storm_width", 1920))
        self.size_combo.setCurrentIndex(hj.SIZES.index(w) if w in hj.SIZES else hj.SIZES.index(1920))
        self.proxies_check.setChecked(st.value("storm_purpose", "render") == "proxy")
        self.movie_check.setChecked(st.value("storm_movie", "true") in (True, "true"))
        self._renderer_changed()
        pick = os.path.abspath(start_path) if start_path and os.path.isfile(start_path) else None
        path = start_path or st.value("project", "") or os.environ.get("PROJECT", "")
        if path:
            self.set_project(path, select=pick)

    def _save_options(self):
        st = self.settings
        st.setValue("renderer", self.renderer.value())
        st.setValue("storm_light", self.light.value())
        st.setValue("storm_width", self.size_combo.currentData())
        st.setValue("storm_purpose", "proxy" if self.proxies_check.isChecked() else "render")
        st.setValue("storm_movie", self.movie_check.isChecked())

    def closeEvent(self, e):
        if self.runner.running:
            if QMessageBox.question(self, "Render queue", "A render is running. Stop it and quit?") != \
                    QMessageBox.Yes:
                e.ignore()
                return
            self.runner.stop()
            if self.runner.proc:
                self.runner.proc.waitForFinished(5000)
        self.preview.stop()
        self.settings.setValue("geometry", self.saveGeometry())
        super().closeEvent(e)

    # ---------------------------------------------------------------- project, output, tools
    def _browse_project(self):
        d = QFileDialog.getExistingDirectory(self, "Project root", self.project_edit.text())
        if d:
            self.set_project(d)

    def _browse_output(self):
        d = QFileDialog.getExistingDirectory(self, "Output root", self.output_edit.text())
        if d:
            self.output_edit.setText(d)
            self._output_changed()

    def _output_changed(self):
        self.settings.setValue("output", self.output_edit.text().strip())
        self._versions()
        self._update_summary()

    def _tool_changed(self, key, text):
        self.settings.setValue(key, text.strip())
        self._tools_note()
        self._update_summary()
        self._greybox_changed()

    def _tools_note(self):
        """A line on the left only when the renderer in use is missing a tool, with a link to Tools."""
        storm = self._storm()
        husk = self.husk_combo.currentText().strip()
        rec = self.usdrecord_combo.currentText().strip()
        ff = self.ffmpeg_combo.currentText().strip()
        line, colour = "", ERR
        if not storm and (not husk or not os.path.isfile(husk)):
            line = "husk wasn't found."
        elif not storm and hj.is_steam(husk):
            line, colour = "Houdini from Steam: Steam must be running. Try Test frame first.", DIM
        elif storm and (not rec or not os.path.isfile(rec)):
            line = "usdrecord wasn't found: run workbench\\setup_viewport.bat."
        elif storm and self.movie_check.isChecked() and (not ff or not os.path.isfile(ff)):
            line, colour = "ffmpeg wasn't found, so no movie.", WARN
        link = "" if colour == DIM else " <a href='tools' style='color:#409cff'>Tools…</a>"
        self.tools_note.setText(f"<span style='color:{colour}'>{line}</span>{link}" if line else "")

    def _renderer_changed(self, *_):
        storm = self._storm()
        for w in (self.settings_combo, self.settings_info):
            self.form.setRowVisible(w, not storm)
        for w in (self.light, self.size_combo.parentWidget(), self.proxies_check, self.movie_check):
            self.form.setRowVisible(w, storm)
        for w in (self.engine_combo, self.skip_check):
            self.adv_form.setRowVisible(w, not storm)
        self.extra_edit.setPlaceholderText("Extra usdrecord arguments" if storm
                                           else "Extra husk arguments, e.g. --res 960 540 -p 16")
        self.preview.setVisible(storm)
        self.spacer.setVisible(not storm)
        self.test_btn.setVisible(not storm)
        self._tools_note()
        if not self.building:
            self._shot_selected()                      # the shot's problems depend on the renderer

    def _storm(self):
        return self.renderer.value() == hj.STORM

    # ---------------------------------------------------------------- shots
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
        self.tree.blockSignals(True)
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
                self.tree.setCurrentItem(it)
        self.tree.blockSignals(False)
        if not self.shots:
            self._log(f"No shots under {os.path.join(self.project_root, 'content', '*', 'shots')}.")
        self._shot_selected()

    def selected_shots(self):
        return [it.data(0, Qt.UserRole) for it in self.tree.selectedItems() if it.data(0, Qt.UserRole)]

    def current_shot(self):
        it = self.tree.currentItem()
        s = it.data(0, Qt.UserRole) if it else None
        sel = self.selected_shots()
        return s if s in sel else (sel[0] if sel else None)

    def info(self, shot):
        if shot.path not in self.info_cache:
            try:
                self.info_cache[shot.path] = hj.read_render_info(shot.path)
            except Exception as e:                     # noqa: BLE001
                self.info_cache[shot.path] = hj.RenderInfo([], False, [f"Could not open the shot: {e}"])
        return self.info_cache[shot.path]

    def _shot_selected(self):
        if self.building:
            return
        shot = self.current_shot()
        sel = self.selected_shots()
        keep = self.settings_combo.currentText()
        self.settings_combo.blockSignals(True)
        self.settings_combo.clear()
        if not shot:
            self.shot_label.setText(f"<span style='color:{DIM}'>Select one or more shots on the left.</span>")
            self.problems.setText("")
        else:
            info = self.info(shot)
            more = f"  <span style='color:{DIM}'>and {len(sel) - 1} more</span>" if len(sel) > 1 else ""
            rng = f"{shot.start:g}–{shot.end:g}" if shot.start is not None else "no frame range"
            fps = f" · {shot.fps:g} fps" if shot.fps else ""
            self.shot_label.setText(f"<b>{shot.name}</b>{more}<br><span style='color:{DIM}'>{shot.rel} · "
                                    f"{rng}{fps}</span>")
            problems = info.problems_for(hj.STORM if self._storm() else hj.KARMA)
            self.problems.setText("<br>".join(f"<span style='color:{ERR}'>✕ {p}</span>" for p in problems))
            self.problems.setVisible(bool(problems))
            for s in info.settings:
                self.settings_combo.addItem(s.name, s.name)
            i = self.settings_combo.findText(keep)
            self.settings_combo.setCurrentIndex(i if i >= 0 else 0)
            if self.use_range.isChecked() and shot.start is not None:
                self._set_range(shot.start, shot.end)
            self._size_labels(info.camera_aspect)
        self.settings_combo.blockSignals(False)
        self._versions()
        self._update_summary()
        self._preview_range()
        self._greybox_changed()

    def _size_labels(self, aspect):
        for i, w in enumerate(hj.SIZES):
            h = hj.height_for(w, aspect)
            self.size_combo.setItemText(i, f"{w} × {h}" if h else f"{w} wide")

    def _set_range(self, start, end):
        for spin, v in ((self.start_spin, start), (self.end_spin, end)):
            spin.blockSignals(True)
            spin.setValue(int(v))
            spin.blockSignals(False)

    def _range_toggled(self, on):
        for s in (self.start_spin, self.end_spin):
            s.setEnabled(not on)
        shot = self.current_shot()
        if on and shot and shot.start is not None:
            self._set_range(shot.start, shot.end)
        self._frames_changed()

    def _frames_changed(self, *_):
        self._update_summary()
        self._preview_range()

    def _preview_range(self):
        self.preview.set_range(self.start_spin.value(), max(self.start_spin.value(), self.end_spin.value()))

    # ---------------------------------------------------------------- jobs
    def _make_job(self, shot, settings_name, test=False, preview=False):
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
                return None, f"{shot.name} has no frame range: set it in the workbench, or untick Shot range."
            start, end = shot.start, shot.end
        else:
            start, end = self.start_spin.value(), self.end_spin.value()
        if end < start:
            return None, "The last frame comes before the first."
        exe = (self.usdrecord_combo if storm else self.husk_combo).currentText().strip()
        output = self.output_edit.text().strip()
        if not exe or not os.path.isfile(exe):
            return None, ("usdrecord wasn't found (Tools…)." if storm else "husk wasn't found (Tools…).")
        if not output and not (test or preview):
            return None, "Pick the output folder first."
        version = self.version_combo.currentData() or None
        if len(self.selected_shots()) > 1:
            version = None
        opts = None
        if storm:
            opts = hj.StormOptions("proxy" if self.proxies_check.isChecked() else "render", self.light.value(),
                                   self.size_combo.currentData(), "low", self.movie_check.isChecked(),
                                   self.ffmpeg_combo.currentText().strip(), shot.fps)
        job = hj.Job(shot, settings, output, exe, start, end, self.step_combo.currentData(), version,
                     "" if storm else self.engine_combo.currentData(), self.skip_check.isChecked(),
                     self.extra_edit.text(), hj.STORM if storm else hj.KARMA, opts)
        if test or preview:
            frame = self.preview.frame() if preview else int(start)
            job.start = job.end = frame
            job.step, job.version = 1, 1
            kind = "render_queue_preview" if preview else "render_queue_test"
            job.test_dir = os.path.join(tempfile.gettempdir(), kind, shot.name)
            if preview:
                job.storm.width, job.storm.movie = PREVIEW_WIDTH, False
        return job, None

    def _greybox_changed(self, *_):
        """Whatever the preview shows changed: render it again."""
        if self.building:
            return
        self._save_options()
        self._update_summary()
        if not self._storm():
            return
        shot = self.current_shot()
        if not shot:
            self.preview.clear("Select a shot to see a preview.")
            return
        job, err = self._make_job(shot, None, preview=True)
        if err:
            self.preview.clear(err)
            return
        self.preview.request(job)

    def _update_summary(self, *_):
        if self.building:
            return
        self._save_options()
        self._tools_note()
        shot = self.current_shot()
        sel = self.selected_shots()
        storm = self._storm()
        name = self.settings_combo.currentData()
        self.settings_info.setText("")
        if shot and not storm and name:
            s = self.info(shot).get(name)
            if s:
                res = f"{s.resolution[0]} × {s.resolution[1]}" if s.resolution else "resolution not set"
                prods = ", ".join(f"{p.name} ({len(p.vars)} AOV{'s' if len(p.vars) != 1 else ''})"
                                  for p in s.products) or "no products"
                self.settings_info.setText(f"{res} · {prods}")
        job, err = self._make_job(shot, name) if shot and (storm or name) else (None, "")
        if not job:
            self.summary.setText(f"<span style='color:{ERR}'>{err}</span>" if err else "")
            self.command.setPlainText("")
        else:
            v = job.resolved_version()
            folder = job.folder(v)
            files = job.outputs(v)
            lines = [f"<b>v{v:03d}</b> <span style='color:{DIM}'>→ {folder}</span>",
                     f"<span style='color:{DIM}'>{readable(os.path.basename(files[0]))}"
                     + (f" and {len(files) - 1} more" if len(files) > 1 else "")
                     + (f" · {os.path.basename(job.movie_path(v))}" if job.wants_movie else "") + "</span>"]
            if os.path.isdir(folder) and os.listdir(folder) and not job.skip_existing:
                lines.append(f"<span style='color:{WARN}'>v{v:03d} already has files: they will be "
                             f"overwritten.</span>")
            if len(sel) > 1:
                lines.append(f"<span style='color:{DIM}'>Each of the {len(sel)} shots gets its own range and "
                             f"next free version.</span>")
            self.summary.setText("<br>".join(lines))
            self.command.setPlainText(job.command_line(v))
        self._update_buttons()

    def output_root(self):
        return self.output_edit.text().strip()

    def _versions(self):
        """The Version menu: the next free version, then the ones on disk for this shot, newest first, each with
        what its manifest says, to render into again. Several shots selected: each takes its next free one."""
        shot = self.current_shot()
        sel = self.selected_shots()
        keep = self.version_combo.currentData()
        out = self.output_root()
        self.version_combo.blockSignals(True)
        self.version_combo.clear()
        if not shot or len(sel) > 1 or not out:
            self.version_combo.addItem("Next free" + (" for each shot" if len(sel) > 1 else ""), 0)
        else:
            self.version_combo.addItem(f"Next free (v{hj.next_version(out, shot):03d})", 0)
            for v in reversed(hj.existing_versions(out, shot)):
                self.version_combo.addItem(f"v{v:03d} · {self._version_note(hj.version_dir(out, shot, v))}", v)
        i = self.version_combo.findData(keep)
        self.version_combo.setCurrentIndex(i if i >= 0 else 0)
        self.version_combo.setEnabled(len(sel) <= 1)
        self.version_combo.blockSignals(False)

    @staticmethod
    def _version_note(folder):
        try:
            with open(os.path.join(folder, hj.MANIFEST), encoding="utf-8") as f:
                m = json.load(f)
        except (OSError, ValueError):
            return "no manifest"
        what = "greybox" if m.get("renderer") == hj.STORM else (m.get("render_settings") or "").rsplit("/", 1)[-1]
        return f"{what or 'render'}, {m.get('frames_written', 0)} frames, {m.get('status', '?')}"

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
        if job.status in ("running", "done", "failed", "stopped") and not job.is_test:
            self._versions()                           # the next free version has moved on
            self._update_summary()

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
        if not hasattr(self, "table"):
            return
        queued = any(j.status == "queued" for j in self.runner.jobs)
        self.start_btn.setEnabled(queued and not self.runner.running)
        self.stop_btn.setEnabled(self.runner.running)
        sel = self._selected_jobs()
        self.remove_btn.setEnabled(any(j.status not in ("running", "encoding") for j in sel))
        self.folder_btn.setEnabled(bool(sel))
        self.clear_btn.setEnabled(any(j.status in ("done", "failed", "stopped") for j in self.runner.jobs))
        n = len(self.selected_shots())
        can = n > 0 and (self._storm() or bool(self.settings_combo.currentData()))
        self.add_btn.setEnabled(can)
        self.render_btn.setEnabled(can)
        self.render_btn.setText(f"Render {n} shots" if n > 1 else "Render")
        self.add_btn.setText(f"Add {n} to queue" if n > 1 else "Add to queue")
        self.test_btn.setEnabled(can and not self.runner.running)

    def _log(self, text):
        self.log_view.appendPlainText(text)


def main():
    app = QApplication(sys.argv)
    app.setApplicationName("Render queue")
    if theme:
        theme.apply(app)
        theme_images(app)
    w = Window(sys.argv[1] if len(sys.argv) > 1 else None)
    w.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
