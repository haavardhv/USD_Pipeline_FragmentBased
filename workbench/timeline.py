"""The timeline under the viewport: play, scrub and step through a stage's frames.

Laid out like Cinema 4D's timeline: the frame ruler across the whole width, and under it the transport on the
left and the frame, the playback range and the frame rate (with the playback options) on the right. It knows nothing about USD:
the viewport hands it the stage's range and frame rate, and the frames that hold time samples for what is
picked or looked through (drawn as keys on the ruler). It hands back each frame to draw (frameChanged).

Playback is real time by default: when drawing can't keep up, frames are skipped so a shot still plays at its
own speed, and the readout shows how fast the view really draws. Every Frame draws each frame instead, however
long that takes. The playback range is for looking only: it starts as the stage's range and is never saved.

Keys, as in Blender: Space plays, Shift+Space plays backwards, Left and Right step, Shift+Left and Shift+Right
go to the first and last frame, Up and Down jump to the next and previous key. The viewport binds them.
"""
import bisect

from PySide6.QtCore import QElapsedTimer, QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QActionGroup, QColor, QFont, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import QFrame, QHBoxLayout, QMenu, QSpinBox, QToolButton, QVBoxLayout, QWidget

import theme

# Ruler label steps, smallest first: the first whose labels don't crowd is used.
STEPS = (1, 2, 5, 10, 20, 25, 50, 100, 200, 250, 500, 1000, 2000, 2500, 5000, 10000, 20000, 50000)


class Ruler(QWidget):
    """The frames of the playback range, with the keys and the current frame. Click or drag to scrub, wheel to
    step."""

    scrubbed = Signal(int)
    scrubStarted = Signal()
    PAD = 20                      # room at each end, so the first and last frame's marker fits

    def __init__(self, parent=None):
        super().__init__(parent)
        self.start = self.end = self.frame = 1
        self.keys = []
        self.setMinimumWidth(160)
        self.setFixedHeight(26)
        self.setFocusPolicy(Qt.ClickFocus)    # a click puts focus in the viewport, so its keys work

    def set_state(self, start, end, frame, keys):
        self.start, self.end, self.frame, self.keys = start, end, frame, keys
        self.update()

    # ------------------------------------------------------------------ geometry
    def x_of(self, f):
        w = self.width() - 2 * self.PAD
        if self.end <= self.start:
            return self.PAD + w / 2
        return self.PAD + (f - self.start) / (self.end - self.start) * w

    def frame_at(self, x):
        if self.end <= self.start:
            return self.start
        w = max(1, self.width() - 2 * self.PAD)
        f = self.start + (x - self.PAD) / w * (self.end - self.start)
        return int(round(min(max(f, self.start), self.end)))

    def steps(self, label_w):
        """(label step, tick step) in frames for the current width."""
        ppf = (self.width() - 2 * self.PAD) / max(1, self.end - self.start)
        step = next((s for s in STEPS if s * ppf >= label_w), STEPS[-1])
        ticks = [s for s in STEPS if step % s == 0 and s * ppf >= 6]
        return step, (min(ticks) if ticks else step)

    # ------------------------------------------------------------------ drawing
    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        body = QRectF(self.PAD - 10, 2, self.width() - 2 * self.PAD + 20, self.height() - 4)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(theme.BG2))
        p.drawRoundedRect(body, 5, 5)

        font = QFont(self.font())
        font.setPixelSize(10)
        p.setFont(font)
        fm = p.fontMetrics()
        widest = max(fm.horizontalAdvance(str(self.start)), fm.horizontalAdvance(str(self.end)))
        step, tick = self.steps(widest + 16)
        top, bottom = body.top(), body.bottom()

        first = -(-self.start // tick) * tick                  # the first multiple of tick in range
        p.setPen(QPen(QColor(theme.LINE_STRONG), 1))
        for f in range(first, self.end + 1, tick):
            x = round(self.x_of(f)) + 0.5
            h = 8 if f % step == 0 else 4
            p.drawLine(QPointF(x, bottom - h), QPointF(x, bottom - 1))

        p.setPen(QColor(theme.FG3))
        first = -(-self.start // step) * step
        for f in range(first, self.end + 1, step):
            x = self.x_of(f)
            p.drawText(QRectF(x - 40, top + 1, 80, 13), Qt.AlignHCenter | Qt.AlignTop, str(f))

        if self.keys:
            p.setPen(QPen(QColor(theme.BG), 1))
            p.setBrush(QColor(theme.WARN))
            lo = bisect.bisect_left(self.keys, self.start)
            hi = bisect.bisect_right(self.keys, self.end)
            y, r = bottom - 9, 3.5
            last = None
            for k in self.keys[lo:hi]:
                x = self.x_of(k)
                if last is not None and x - last < 2:            # dense samples: one diamond per 2 pixels
                    continue
                last = x
                p.drawPolygon(QPolygonF([QPointF(x, y - r), QPointF(x + r, y), QPointF(x, y + r), QPointF(x - r, y)]))

        if self.start <= self.frame <= self.end:
            x = self.x_of(self.frame)
            p.setPen(QPen(QColor(theme.ACCENT), 1.5))
            p.drawLine(QPointF(x, top + 13), QPointF(x, bottom))
            text = str(self.frame)
            w = fm.horizontalAdvance(text) + 10
            box = QRectF(min(max(x - w / 2, 0), self.width() - w), top, w, 14)
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(theme.ACCENT))
            p.drawRoundedRect(box, 4, 4)
            p.setPen(QColor(theme.FG))
            p.drawText(box, Qt.AlignCenter, text)
        p.end()

    # ------------------------------------------------------------------ scrubbing
    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            self.scrubStarted.emit()
            self.scrubbed.emit(self.frame_at(e.position().x()))

    def mouseMoveEvent(self, e):
        if e.buttons() & Qt.LeftButton:
            self.scrubbed.emit(self.frame_at(e.position().x()))

    def wheelEvent(self, e):
        d = e.angleDelta().y() or e.angleDelta().x()
        if d:
            self.scrubStarted.emit()
            self.scrubbed.emit(min(max(self.frame + (1 if d > 0 else -1), self.start), self.end))


def _button(icon, tip, slot, checkable=False):
    b = QToolButton(objectName="vp")
    b.setIcon(theme.ui_icon(icon))
    b.setToolTip(tip)
    b.setCheckable(checkable)
    b.setFocusPolicy(Qt.NoFocus)
    b.clicked.connect(lambda _=False: slot())
    return b


def _spin(name, tip):
    s = QSpinBox(objectName=name, minimum=-100000, maximum=100000)
    s.setToolTip(tip)
    s.setKeyboardTracking(False)          # typing 1048 doesn't visit 1, 10 and 104 on the way
    s.setFocusPolicy(Qt.ClickFocus)
    s.setButtonSymbols(QSpinBox.NoButtons)
    s.setAlignment(Qt.AlignCenter)
    return s


class Timeline(QFrame):
    """frameChanged(frame, draw_now): the frame to show. draw_now is True when playing Every Frame, so the
    view draws it before the next one comes."""

    frameChanged = Signal(int, bool)

    def __init__(self, parent=None):
        super().__init__(parent, objectName="timeline")
        self.stage_range = (0, 0)
        self.start = self.end = self.frame = 0
        self.fps = 24.0
        self.direction = 0                     # 1 playing, -1 playing backwards, 0 stopped
        self.keys = []
        self.clock = QElapsedTimer()
        self.anchor = 0                        # the frame playback started from, for real time
        self.draws = []                        # when the view drew, while playing (ms on the clock)
        self.timer = QTimer(self)
        self.timer.setTimerType(Qt.PreciseTimer)
        self.timer.timeout.connect(self._tick)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(6, 3, 6, 3)
        outer.setSpacing(2)
        self.ruler = Ruler()
        self.ruler.scrubStarted.connect(self.stop)
        self.ruler.scrubbed.connect(self.set_frame)
        outer.addWidget(self.ruler)
        h = QHBoxLayout()
        h.setSpacing(4)
        outer.addLayout(h)

        self.b_start = _button("to_start", "First frame (Shift+Left)", self.to_start)
        self.b_prev = _button("step_back", "Previous frame (Left)", lambda: self.step(-1))
        self.b_back = _button("play_back", "Play backwards (Shift+Space)", lambda: self.toggle(-1), True)
        self.b_play = _button("play", "Play (Space)", lambda: self.toggle(1), True)
        self.b_next = _button("step_fwd", "Next frame (Right)", lambda: self.step(1))
        self.b_end = _button("to_end", "Last frame (Shift+Right)", self.to_end)
        transport = QFrame(objectName="vpGroup")
        t = QHBoxLayout(transport)
        t.setContentsMargins(2, 1, 2, 1)
        t.setSpacing(1)
        for b in (self.b_start, self.b_prev, self.b_back, self.b_play, self.b_next, self.b_end):
            t.addWidget(b)
        h.addWidget(transport)
        h.addStretch(1)

        self.frame_box = _spin("vpFrame", "The frame shown")
        self.frame_box.valueChanged.connect(self.set_frame)
        h.addWidget(self.frame_box)
        h.addSpacing(8)
        self.start_box = _spin("tlRange", "First frame to play. For looking only: it starts as the stage's range "
                                          "and is never saved")
        self.end_box = _spin("tlRange", "Last frame to play. For looking only: it starts as the stage's range "
                                        "and is never saved")
        self.start_box.valueChanged.connect(lambda v: self._range_edited(v, None))
        self.end_box.valueChanged.connect(lambda v: self._range_edited(None, v))
        h.addWidget(self.start_box)
        h.addWidget(self.end_box)

        menu = QMenu(self)
        menu.setToolTipsVisible(True)
        mode = QActionGroup(self)
        self.a_realtime = menu.addAction("Real Time")
        self.a_realtime.setToolTip("Play at the stage's frame rate, skipping frames when drawing can't keep up")
        self.a_every = menu.addAction("Every Frame")
        self.a_every.setToolTip("Draw every frame, however long that takes")
        for a in (self.a_realtime, self.a_every):
            a.setCheckable(True)
            mode.addAction(a)
            a.toggled.connect(self._mode_changed)
        self.a_realtime.setChecked(True)
        menu.addSeparator()
        self.a_loop = menu.addAction("Loop")
        self.a_loop.setCheckable(True)
        self.a_loop.setChecked(True)
        menu.addSeparator()
        self.a_reset = menu.addAction("Reset Range to Stage", self.reset_range)
        self.rate = QToolButton(objectName="vp")
        self.rate.setMenu(menu)
        self.rate.setPopupMode(QToolButton.InstantPopup)
        self.rate.setProperty("popup", True)
        self.rate.setFocusPolicy(Qt.NoFocus)
        h.addWidget(self.rate)
        self._show_rate()
        self.hide()

    # ------------------------------------------------------------------ the stage
    def set_range(self, start, end, fps, keep=False):
        """The stage's range and frame rate. With keep (the same stage, recomposed), a playback range and
        frame chosen here stay, as long as the stage's range hasn't changed."""
        end = max(start, end)
        same = keep and (start, end) == self.stage_range
        self.stage_range = (start, end)
        self.fps = fps if fps and fps > 0 else 24.0
        if same:
            self._apply_range(self.start, self.end, emit=False)
        else:
            self.stop()
            self._apply_range(start, end, emit=False)
            self.set_frame(start, emit=False)
        if self.direction:
            self._restart_clock()
        self._show_rate()

    def set_keys(self, keys, what=""):
        """Frames holding time samples for what is picked or looked through, drawn on the ruler."""
        self.keys = sorted(set(keys))
        self.ruler.setToolTip(f"Keys: the time samples of {what}" if what and self.keys else
                              "Click or drag to scrub, wheel to step")
        self._sync_ruler()

    def reset_range(self):
        self._apply_range(*self.stage_range)

    # ------------------------------------------------------------------ frames
    def set_frame(self, f, draw_now=False, emit=True):
        f = int(min(max(f, self.start), self.end))
        changed = f != self.frame
        self.frame = f
        if self.frame_box.value() != f:
            self.frame_box.blockSignals(True)
            self.frame_box.setValue(f)
            self.frame_box.blockSignals(False)
        self._sync_ruler()
        if changed and emit:
            self.frameChanged.emit(f, draw_now)

    def step(self, d):
        if self.isVisible():
            self.stop()
            self.set_frame(self.frame + d)

    def to_start(self):
        if self.isVisible():
            self.stop()
            self.set_frame(self.start)

    def to_end(self):
        if self.isVisible():
            self.stop()
            self.set_frame(self.end)

    def jump_key(self, d):
        """To the next (d = 1) or previous (d = -1) key in the playback range."""
        if not self.isVisible() or not self.keys:
            return
        if d > 0:
            i = bisect.bisect_right(self.keys, self.frame)
            target = self.keys[i] if i < len(self.keys) else None
        else:
            i = bisect.bisect_left(self.keys, self.frame) - 1
            target = self.keys[i] if i >= 0 else None
        if target is not None and self.start <= target <= self.end:
            self.stop()
            self.set_frame(int(round(target)))

    # ------------------------------------------------------------------ playback
    def toggle(self, direction=1):
        if self.direction == direction:
            self.stop()
        else:
            self.play(direction)

    def play(self, direction=1):
        if not self.isVisible() or self.end <= self.start:
            return
        if direction > 0 and self.frame >= self.end:            # from the end, play starts over
            self.set_frame(self.start)
        elif direction < 0 and self.frame <= self.start:
            self.set_frame(self.end)
        self.direction = direction
        self._restart_clock()
        self.timer.start()
        self._sync_buttons()

    def stop(self):
        was = self.direction
        self.timer.stop()
        self.direction = 0
        self.draws = []
        if was:
            self._sync_buttons()
            self._show_rate()

    @property
    def playing(self):
        return self.direction != 0

    def note_drawn(self):
        """The view drew a frame: count it for the readout of how fast playback really is."""
        if not self.direction:
            return
        now = self.clock.elapsed()
        self.draws.append(now)
        while self.draws and now - self.draws[0] > 1000:
            self.draws.pop(0)
        if len(self.draws) > 2 and now - getattr(self, "_shown_at", -1000) >= 250:
            self._shown_at = now
            span = (self.draws[-1] - self.draws[0]) / 1000.0
            if span > 0:
                self._show_rate((len(self.draws) - 1) / span)

    def _restart_clock(self):
        self.clock.restart()
        self.anchor = self.frame
        self.draws = []
        self._shown_at = -1000
        realtime = self.a_realtime.isChecked()
        # Real time looks at the clock twice a frame, so a frame is never shown much late.
        self.timer.setInterval(max(1, int(1000.0 / self.fps / (2 if realtime else 1))))

    def _tick(self):
        length = self.end - self.start + 1
        if self.a_realtime.isChecked():
            f = self.anchor + self.direction * int(self.clock.elapsed() * self.fps / 1000.0)
        else:
            f = self.frame + self.direction
        if f > self.end or f < self.start:
            if not self.a_loop.isChecked():
                self.set_frame(self.end if self.direction > 0 else self.start)
                self.stop()
                return
            f = self.start + (f - self.start) % length
        if f != self.frame:
            self.set_frame(f, draw_now=not self.a_realtime.isChecked())

    def _mode_changed(self, *_):
        if self.direction:
            self._restart_clock()

    # ------------------------------------------------------------------ range
    def _range_edited(self, start, end):
        s = self.start_box.value() if start is None else start
        e = self.end_box.value() if end is None else end
        if s > e:                               # dragging one past the other moves both
            s, e = (s, s) if start is not None else (e, e)
        self._apply_range(s, e)

    def _apply_range(self, start, end, emit=True):
        self.start, self.end = start, max(start, end)
        for box, v in ((self.start_box, self.start), (self.end_box, self.end)):
            box.blockSignals(True)
            box.setValue(v)
            box.blockSignals(False)
        self.frame_box.blockSignals(True)
        self.frame_box.setRange(self.start, self.end)
        self.frame_box.blockSignals(False)
        changed = (self.start, self.end) != self.stage_range
        for box in (self.start_box, self.end_box):
            box.setProperty("changed", changed)
            box.style().unpolish(box)
            box.style().polish(box)
        self.a_reset.setEnabled(changed)
        self.set_frame(self.frame, emit=emit)   # clamped into the new range
        if self.direction:
            self._restart_clock()

    # ------------------------------------------------------------------ looks
    def _sync_ruler(self):
        self.ruler.set_state(self.start, self.end, self.frame, self.keys)

    def _sync_buttons(self):
        for b, d, icon in ((self.b_play, 1, "play"), (self.b_back, -1, "play_back")):
            b.setChecked(self.direction == d)
            b.setIcon(theme.ui_icon("pause" if self.direction == d else icon))

    def _show_rate(self, measured=None):
        if measured is None:
            self.rate.setText(f"{self.fps:g} fps")
            self.rate.setStyleSheet("")
            self.rate.setToolTip("The stage's frame rate. Playback options: Real Time or Every Frame, Loop, "
                                 "and the range")
        else:
            slow = measured < self.fps * 0.9
            self.rate.setText(f"{measured:.1f} fps")
            self.rate.setStyleSheet(f"color: {theme.WARN};" if slow else "")
            self.rate.setToolTip(f"Drawing {measured:.1f} frames a second, of the stage's {self.fps:g}"
                                 + (": frames are being skipped" if slow and self.a_realtime.isChecked() else ""))

    def hideEvent(self, e):                    # another view, or another file: playback stops
        self.stop()
        super().hideEvent(e)
