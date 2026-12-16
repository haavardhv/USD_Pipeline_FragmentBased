"""The Graph view: what a file uses (or what uses it) as a tree, drawn the way usd-refgraph draws it.

Files flow left to right. Every file gets one tree parent, the layer that first brings it in, and sits
inside that parent's vertical band, so a subtree is a contiguous run of rows. Arcs leave a card's right
edge, run to a trunk in the gutter (one trunk per arc kind, sublayers first) and turn into each child.
A file brought in by more than one layer is drawn once, with a "2×" badge; its other arcs land on their
own entry points beside the main one.

Colour says one thing: a card's tint is its tier (asset, set, shot, in their Houdini LOP colours). Lines
say the other: every arc is the same grey, told apart by its rhythm (sublayer solid, reference long
dashes, payload short dashes, texture a faint stipple). A missing file turns its line red.

Fragments can be folded away (the Fragments toggle, off): then the graph shows entities, and the opened
file's own first level (a set's light rig and placements, an asset's geo and look). What sits between two
entities is folded into one wire, whose tooltip names what it runs through. Clicking an entity unfolds it:
everything it pulls in, down to the next entities, which stay folded until they're clicked too. One entity
is unfolded at a time: unfolding another folds the previous one, unless the new one sits inside it.
"""

import math
import time

from PySide6.QtCore import QElapsedTimer, QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter, QPainterPath, QPen, QPixmap, QTransform
from PySide6.QtWidgets import (QGraphicsItem, QGraphicsPathItem, QGraphicsScene, QGraphicsView, QHBoxLayout,
                               QLabel, QPushButton, QVBoxLayout, QWidget)

import theme
from dependency_model import key

NODE_W, NODE_H = 232, 46
GAP_X, GAP_Y = 128, 16
BUS_BASE, BUS_LANE, CORNER = 34, 12, 9
CROSS_STANDOFF, SUBTREE_GAP, PORT_STEP, PORT_MAX = 24, 14, 6, 2


def kind_rank(kind):
    return theme.ARC_ORDER.index(kind) if kind in theme.ARC_ORDER else len(theme.ARC_ORDER)


# ---------------------------------------------------------------------------------------- layout
class Wire:
    """One drawn arc: a (from, to, kind) pair, with every Edge it stands for."""

    def __init__(self, i, a, b, kind, edges):
        self.id, self.a, self.b, self.kind, self.edges = i, a, b, kind, edges
        self.via = []                     # names of the folded files the wire runs through
        self.tree = False
        self.bus = BUS_BASE
        self.port = 0


def layout(ids, wires, root):
    """{id: (x, y)} and the wires with their trunks and ports set. A port of usd-refgraph's layout.ts."""
    column = {i: 0 for i in ids}
    for _ in range(max(1, len(ids))):
        changed = False
        for w in wires:
            if column[w.b] < column[w.a] + 1 and w.b != root:
                column[w.b] = column[w.a] + 1
                changed = True
        if not changed:
            break
    column[root] = 0

    incoming = {}
    for w in wires:
        incoming.setdefault(w.b, []).append(w)
    parent_wire, children = {}, {i: [] for i in ids}
    for i in ids:
        if i == root or i not in incoming:
            continue
        cands = incoming[i]
        chosen = next((w for w in cands if column[w.a] == column[i] - 1), cands[0])
        chosen.tree = True
        parent_wire[i] = chosen
        children[chosen.a].append(i)
    for lst in children.values():
        lst.sort(key=lambda c: kind_rank(parent_wire[c].kind))

    rows, cursor = {}, [0.0]

    def place(i, guard):
        if i in rows:
            return rows[i]
        if i in guard:
            return cursor[0]
        guard.add(i)
        kids = children.get(i, [])
        if not kids:
            rows[i] = cursor[0]
            cursor[0] += NODE_H + GAP_Y
            return rows[i]
        pos = [place(k, guard) for k in kids]
        if len(kids) > 1:
            cursor[0] += SUBTREE_GAP
        rows[i] = (min(pos) + max(pos)) / 2
        return rows[i]
    place(root, set())
    for i in ids:
        place(i, set())

    pos = {i: (column[i] * (NODE_W + GAP_X), rows[i]) for i in ids}

    # trunks: one lane per arc kind per parent, tree arcs first, in the order the children are stacked
    by_parent = {}
    for w in wires:
        by_parent.setdefault(w.a, []).append(w)
    for group in by_parent.values():
        keys = sorted({(0 if w.tree else 1, kind_rank(w.kind)) for w in group})
        index = {k: n for n, k in enumerate(keys)}
        for w in group:
            w.bus = BUS_BASE + index[(0 if w.tree else 1, kind_rank(w.kind))] * BUS_LANE

    # ports: cross links land beside the centre line, on the side they come from
    by_target = {}
    for w in wires:
        if w.tree:
            continue
        (ax, ay), (bx, by) = pos[w.a], pos[w.b]
        bus_x = min(ax + NODE_W + w.bus, bx - 12)
        by_target.setdefault(w.b, []).append((w, ay < by, bus_x))
    for lst in by_target.values():
        for above in (True, False):
            side = sorted((e for e in lst if e[1] == above), key=lambda e: e[2])
            for n, (w, _, _) in enumerate(side):
                w.port = min(n + 1, PORT_MAX)
    return pos


def pipe_path(a, b, bus, port):
    """The orthogonal path from card a to card b (top-left corners), with rounded elbows."""
    x1, y1 = a[0] + NODE_W, a[1] + NODE_H / 2
    x2 = b[0]
    side = -1 if y1 < b[1] + NODE_H / 2 else 1
    y2 = b[1] + NODE_H / 2 + side * port * PORT_STEP
    if b[0] > a[0]:
        if abs(y1 - y2) < 0.5:
            pts = [(x1, y1), (x2, y2)]
        else:
            bx = min(x1 + bus, x2 - 12)
            pts = [(x1, y1), (bx, y1), (bx, y2), (x2, y2)]
    else:
        lane = min(a[1], b[1]) - 38
        pts = [(x1, y1), (x1 + CROSS_STANDOFF, y1), (x1 + CROSS_STANDOFF, lane), (x2 - CROSS_STANDOFF, lane),
               (x2 - CROSS_STANDOFF, y2), (x2, y2)]
    path = QPainterPath(QPointF(*pts[0]))
    for i in range(1, len(pts) - 1):
        (px, py), (hx, hy), (nx, ny) = pts[i - 1], pts[i], pts[i + 1]
        il = max(1e-6, ((hx - px) ** 2 + (hy - py) ** 2) ** .5)
        ol = max(1e-6, ((nx - hx) ** 2 + (ny - hy) ** 2) ** .5)
        r = min(CORNER, il / 2, ol / 2)
        path.lineTo(hx - (hx - px) / il * r, hy - (hy - py) / il * r)
        path.quadTo(hx, hy, hx + (nx - hx) / ol * r, hy + (ny - hy) / ol * r)
    path.lineTo(*pts[-1])
    return path


# ---------------------------------------------------------------------------------------- items
class Card(QGraphicsItem):
    def __init__(self, node, is_root, fan, view):
        super().__init__()
        self.node, self.is_root, self.fan, self.view = node, is_root, fan, view
        self.wires = []
        self.lit = self.dim = False
        self.folded = 0                   # files it pulls in that are folded away; 0: nothing to unfold
        self.unfolded = False
        self.setFlag(QGraphicsItem.ItemIsSelectable)
        self.setAcceptHoverEvents(True)
        self.setCursor(Qt.PointingHandCursor)
        info = node.info
        tip = [node.path, node.label + (f" · {info['status'].replace('_', ' ')}" if info.get("status") else "")]
        if not node.exists:
            tip.append("Missing on disk")
        if node.error:
            tip.append("Could not be read: " + node.error)
        tip.append("Click for details, double-click to open it here. Drag to move it with what hangs off it "
                   "(Alt: it alone).")
        self.setToolTip("\n".join(tip))

    @property
    def tier(self):
        return theme.TIER_COLOUR.get(self.node.type) if self.node.kind == "entity" else None

    def boundingRect(self):
        return QRectF(-8, -8, NODE_W + 16, NODE_H + 16)

    def paint(self, p, option, widget=None):
        n = self.node
        missing = not n.exists or bool(n.error)
        assembly = n.kind in ("entity", "front door", "fragment")
        block = n.kind in ("data", "texture")
        sel = self.isSelected()
        p.setRenderHint(QPainter.Antialiasing)
        p.setOpacity(0.16 if self.dim else 1.0)
        r = QRectF(0.5, 0.5, NODE_W - 1, NODE_H - 1)
        hover = self.lit and not sel
        if missing:
            fill = theme.mix(theme.DANGER, theme.BG2, 0.09)
            pen = QPen(theme.mix(theme.DANGER, theme.BG2, 0.55), 1, Qt.DashLine)
        elif self.tier:
            fill = theme.mix(self.tier, theme.BG2, 0.42 if hover else 0.38)
            pen = QPen(QColor(theme.FG) if sel else (QColor(self.tier) if hover else
                                                       theme.mix(self.tier, theme.LINE_STRONG, 0.75)), 2 if sel else 1)
        else:
            fill = QColor(theme.BG3 if (self.is_root or hover) else theme.BG2)
            edge = theme.ACCENT if sel else (theme.FG3 if (hover or assembly) else theme.LINE_STRONG)
            pen = QPen(QColor(edge), 2 if sel else 1)
        if self.is_root and not sel and not missing:
            pen.setWidthF(2)
        p.setPen(pen)
        p.setBrush(fill)
        p.drawRoundedRect(r, 9, 9)

        # role glyph: the fragment type's Houdini icon, or the tier's mark for an entity
        x = 10
        icon = None
        if n.kind in ("front door", "fragment", "data") and n.type in theme.FRAGMENT_ICON:
            icon = theme.houdini_icon(theme.FRAGMENT_ICON[n.type])
        elif n.kind == "entity":
            icon = theme.houdini_icon({"asset": "SCENEGRAPH__kind__component", "set": "SCENEGRAPH__kind__assembly",
                                       "shot": "SCENEGRAPH__primtype__camera"}.get(n.type, "COMMON__usd"))
        elif n.kind == "texture":
            icon = theme.houdini_icon("SCENEGRAPH__primtype__shader")
        if icon is not None:
            icon.paint(p, int(x), 9, 14, 14)
        f = QFont(p.font())
        f.setPixelSize(12)
        f.setWeight(QFont.DemiBold if assembly else QFont.Normal)
        f.setStrikeOut(missing)
        p.setFont(f)
        name_col = theme.DANGER if missing else (theme.FG if (assembly or self.tier) else
                                                 (theme.FG2 if block else theme.FG1))
        p.setPen(QColor(name_col))
        p.drawText(QRectF(30, 6, NODE_W - 52, 18), Qt.AlignLeft | Qt.AlignVCenter,
                   QFontMetrics(f).elidedText(n.name, Qt.ElideMiddle, NODE_W - 52))
        f.setStrikeOut(False)
        f.setWeight(QFont.Normal)
        f.setPixelSize(10)
        p.setFont(f)
        sub = n.label
        if n.unsaved:
            sub += " · unsaved"
        elif not n.exists:
            sub = "missing"
        elif n.error:
            sub = "unreadable"
        if n.info.get("artist"):
            sub += f" · {n.info['artist']}"
        p.setPen(QColor(theme.FG1 if self.tier else theme.FG3))
        room = NODE_W - 52 - (34 if (self.folded or self.unfolded) else 0)
        p.drawText(QRectF(30, 24, room, 16), Qt.AlignLeft | Qt.AlignVCenter,
                   QFontMetrics(f).elidedText(sub, Qt.ElideRight, room))
        if self.folded or self.unfolded:          # the fold control: ▸ and how many files are folded, or ▾
            p.setPen(QColor(theme.FG))
            p.drawText(QRectF(NODE_W - 58, 24, 36, 16), Qt.AlignRight | Qt.AlignVCenter,
                       "▾" if self.unfolded else f"▸ {self.folded}")
        status = n.info.get("status")
        if status and not missing:
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(theme.status_colour(status)))
            p.drawEllipse(QRectF(NODE_W - 17, NODE_H / 2 - 4, 8, 8))
        if self.fan > 1:
            f.setPixelSize(10)
            f.setWeight(QFont.DemiBold)
            p.setFont(f)
            badge = QRectF(NODE_W - 16, -7, 24, 17)
            p.setPen(QPen(QColor(theme.LINE_STRONG), 1))
            p.setBrush(QColor(theme.BG4))
            p.drawRoundedRect(badge, 8.5, 8.5)
            p.setPen(QColor(theme.FG2))
            p.drawText(badge, Qt.AlignCenter, f"{self.fan}×")

    def hoverEnterEvent(self, ev):
        self.view.light(self)

    def hoverLeaveEvent(self, ev):
        self.view.light(None)

    # usd-refgraph's cards: a press that doesn't move is a click (pick it, and fold or unfold an entity);
    # one that moves drags the card with everything hanging off it, Alt for the card alone.
    def mousePressEvent(self, ev):
        if ev.button() != Qt.LeftButton:
            return ev.ignore()
        self._press = ev.screenPos()
        self._dragging = False
        moving = [self] if ev.modifiers() & Qt.AltModifier else self.view.subtree(self)
        self._origins = [(c, QPointF(c.pos())) for c in moving]
        ev.accept()

    def mouseMoveEvent(self, ev):
        if not hasattr(self, "_press"):
            return
        d = ev.screenPos() - self._press
        if not self._dragging and math.hypot(d.x(), d.y()) < 4:
            return
        self._dragging = True
        s = self.view.canvas.camera.scale
        for c, origin in self._origins:
            c.setPos(origin + QPointF(d.x() / s, d.y() / s))
        self.view.reroute({key(c.node.path) for c, _o in self._origins})

    def mouseReleaseEvent(self, ev):
        if getattr(self, "_dragging", True) or ev.button() != Qt.LeftButton:
            return
        self.scene().clearSelection()
        self.setSelected(True)
        if self.folded or self.unfolded:
            k = key(self.node.path)                 # after this event: the redraw replaces this item
            QTimer.singleShot(0, lambda: self.view.toggle_fold(k))

    def mouseDoubleClickEvent(self, ev):
        self.view.activated.emit(self.node.path)


class WireItem(QGraphicsPathItem):
    def __init__(self, wire, pos, nodes):
        super().__init__(pipe_path(pos[wire.a], pos[wire.b], wire.bus, wire.port))
        self.wire = wire
        width, dash, self.base_opacity = theme.ARC_STROKE.get(wire.kind, theme.ARC_STROKE["unknown"])
        self.missing = not nodes[wire.b].exists or bool(nodes[wire.b].error)
        self.pen_ = QPen(QColor(theme.DANGER if self.missing else theme.EDGE), width)
        self.pen_.setCapStyle(Qt.RoundCap)
        self.pen_.setJoinStyle(Qt.RoundJoin)
        if dash:
            self.pen_.setDashPattern([d / width for d in dash])
        self.setPen(self.pen_)
        self.setOpacity(0.9 if self.missing else self.base_opacity)
        self.setZValue(-1)
        sites = sorted({e.site or "(layer)" for e in wire.edges})
        via = (f"through {', '.join(wire.via[:6])}{' …' if len(wire.via) > 6 else ''}, folded\n"
               if wire.via else "")
        self.setToolTip(f"{theme.ARC_LABEL.get(wire.kind, wire.kind)}, {via}authored at:\n"
                        + "\n".join(sites[:12]) + ("\n…" if len(sites) > 12 else ""))

    def set_state(self, lit, dim):
        pen = QPen(self.pen_)
        if lit and not self.missing:
            pen.setColor(QColor(theme.EDGE_LIT))
        self.setPen(pen)
        self.setOpacity(0.07 if dim else (1.0 if lit else (0.9 if self.missing else self.base_opacity)))
        self.setZValue(0 if lit else -1)


def arc_sample(kind, width=30):
    """A short sample of an arc kind's line, for the chips and the inspector."""
    pm = QPixmap(width * 2, 12)
    pm.setDevicePixelRatio(2)
    pm.fill(Qt.transparent)
    w, dash, op = theme.ARC_STROKE.get(kind, theme.ARC_STROKE["unknown"])
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    pen = QPen(QColor(theme.FG2), w)
    pen.setCapStyle(Qt.RoundCap)
    if dash:
        pen.setDashPattern([d / w for d in dash])
    p.setPen(pen)
    p.drawLine(QPointF(1, 3), QPointF(width - 1, 3))
    p.end()
    return pm


# ---------------------------------------------------------------------------------------- view
MIN_ZOOM, MAX_ZOOM = 0.12, 2.6          # usd-refgraph's limits


def clamp_zoom(s):
    return min(MAX_ZOOM, max(MIN_ZOOM, s))


class Camera:
    """usd-refgraph's camera (camera.ts), ported. The view is (x, y, scale): a world point p is drawn at
    p * scale + (x, y). The live value is the only value, so grabbing the graph mid-motion starts from
    where it is. Motion is a critically damped spring, re-targetable at any frame, and a released pan
    carries its velocity on and eases to rest, like a scroll view."""
    RESPONSE = 0.4
    DECELERATION = 0.995
    MIN_GLIDE_SPEED = 220.0

    def __init__(self, apply):
        self.x = self.y = 0.0
        self.scale = 1.0
        self.vx = self.vy = self.vs = 0.0
        self.target = None
        self.omega = 2 * math.pi / self.RESPONSE
        self.apply = apply
        self.timer = QTimer()
        self.timer.setInterval(16)
        self.timer.timeout.connect(self._tick)
        self.clock = QElapsedTimer()

    def set(self, x=None, y=None, scale=None):
        """Jump there, and stop any motion."""
        self.halt()
        self.x = self.x if x is None else x
        self.y = self.y if y is None else y
        self.scale = self.scale if scale is None else scale
        self.apply(self)

    def halt(self):
        self.target = None
        self.vx = self.vy = self.vs = 0.0
        self.timer.stop()

    def animate_to(self, x, y, scale, response=RESPONSE, vx=None, vy=None):
        """Spring from the live value to (x, y, scale)."""
        self.omega = 2 * math.pi / response
        if vx is not None:
            self.vx = vx
        if vy is not None:
            self.vy = vy
        self.target = (x, y, scale)
        if not self.timer.isActive():
            self.clock.start()
            self.timer.start()

    def glide(self, vx, vy, bound=None):
        """Carry a released pan on: aim where the throw would stop, starting at the pointer's speed."""
        if math.hypot(vx, vy) < self.MIN_GLIDE_SPEED:
            return
        project = lambda v: (v / 1000) * self.DECELERATION / (1 - self.DECELERATION)
        land = (self.x + project(vx), self.y + project(vy), self.scale)
        if bound:
            land = bound(land)
        self.animate_to(*land, response=0.55, vx=vx, vy=vy)

    @staticmethod
    def _step(value, velocity, target, omega, dt):
        """One frame of a critically damped spring, solved exactly."""
        offset = value - target
        decay = math.exp(-omega * dt)
        drift = velocity + omega * offset
        return target + (offset + drift * dt) * decay, (velocity - omega * drift * dt) * decay

    def _tick(self):
        dt = min(self.clock.restart() / 1000.0, 1 / 30)
        if self.target is None:
            self.timer.stop()
            return
        tx, ty, ts = self.target
        self.x, self.vx = self._step(self.x, self.vx, tx, self.omega, dt)
        self.y, self.vy = self._step(self.y, self.vy, ty, self.omega, dt)
        self.scale, self.vs = self._step(self.scale, self.vs, ts, self.omega, dt)
        if abs(tx - self.x) < 0.05 and abs(ty - self.y) < 0.05 and abs(ts - self.scale) < 0.0002 \
                and math.hypot(self.vx, self.vy) < 1:
            self.x, self.y, self.scale = tx, ty, ts
            self.halt()
        self.apply(self)


class VelocityTracker:
    """The pointer's velocity at release, from its last ~100 ms of moves."""

    def __init__(self):
        self.samples = []

    def add(self, x, y):
        t = time.monotonic()
        self.samples.append((x, y, t))
        while len(self.samples) > 2 and t - self.samples[0][2] > 0.1:
            self.samples.pop(0)

    def velocity(self):
        if len(self.samples) < 2 or time.monotonic() - self.samples[-1][2] > 0.06:
            return 0.0, 0.0
        (x0, y0, t0), (x1, y1, t1) = self.samples[0], self.samples[-1]
        dt = t1 - t0
        return ((x1 - x0) / dt, (y1 - y0) / dt) if dt > 0 else (0.0, 0.0)


class World(QGraphicsItem):
    """The one item the camera moves: every card and wire is its child, as in usd-refgraph, where the
    camera transforms one element holding the graph."""

    def boundingRect(self):
        return QRectF()

    def paint(self, *a):
        pass


class Canvas(QGraphicsView):
    """Navigates like usd-refgraph: drag empty space (left or middle button) to pan, 1:1, and let go to
    glide; the wheel zooms about the pointer, Shift+wheel pans; F fits, + and - zoom, 0 is 100 %."""

    def __init__(self, owner):
        super().__init__()
        self.owner = owner
        self.setScene(QGraphicsScene(self))
        self.setRenderHints(QPainter.Antialiasing | QPainter.TextAntialiasing)
        self.setDragMode(QGraphicsView.NoDrag)
        self.setTransformationAnchor(QGraphicsView.NoAnchor)
        self.setResizeAnchor(QGraphicsView.NoAnchor)
        self.setAlignment(Qt.AlignLeft | Qt.AlignTop)
        self.setViewportUpdateMode(QGraphicsView.FullViewportUpdate)
        self.setFrameShape(QGraphicsView.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setFocusPolicy(Qt.StrongFocus)
        self.camera = Camera(self.apply)
        self.world = None
        self.new_world()
        self.auto_fit = True
        self.pan = None

    def new_world(self):
        self.world = World()
        self.world.setFlag(QGraphicsItem.ItemHasNoContents)
        self.scene().addItem(self.world)
        self.apply(self.camera)

    def apply(self, cam):
        if self.world is not None:
            self.world.setTransform(QTransform(cam.scale, 0, 0, cam.scale, cam.x, cam.y))
        self.viewport().update()
        self.owner.zoom_changed(cam.scale)

    def drawBackground(self, p, rect):
        """usd-refgraph's dot grid, 26 world units apart, moving and scaling with the graph."""
        p.fillRect(rect, QColor(theme.BG))
        size = 26 * self.camera.scale
        while size < 12:
            size *= 2
        if size > 160:
            return
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(theme.LINE))
        x0 = self.camera.x % size
        y0 = self.camera.y % size
        y = y0 + math.floor((rect.top() - y0) / size) * size
        while y < rect.bottom():
            x = x0 + math.floor((rect.left() - x0) / size) * size
            while x < rect.right():
                p.drawEllipse(QPointF(x, y), 1.0, 1.0)
                x += size
            y += size

    # ------------------------------------------------------------------ pointer
    def card_at(self, pos):
        return next((i for i in self.items(pos) if isinstance(i, Card)), None)

    def mousePressEvent(self, ev):
        self.setFocus()
        b = ev.button()
        if b == Qt.LeftButton and self.card_at(ev.position().toPoint()) is not None:
            self.camera.halt()
            return super().mousePressEvent(ev)              # the card: click, fold or drag it
        if b in (Qt.LeftButton, Qt.MiddleButton):
            self.camera.halt()                              # grab it mid-flight, from where it is
            p = ev.position()
            self.pan = {"start": p, "origin": (self.camera.x, self.camera.y), "moved": False,
                        "track": VelocityTracker()}
            self.pan["track"].add(p.x(), p.y())
            self.viewport().setCursor(Qt.ClosedHandCursor)
            ev.accept()
            return
        super().mousePressEvent(ev)

    def mouseMoveEvent(self, ev):
        if self.pan is None:
            return super().mouseMoveEvent(ev)
        p = ev.position()
        d = p - self.pan["start"]
        self.pan["track"].add(p.x(), p.y())
        if not self.pan["moved"] and math.hypot(d.x(), d.y()) < 3:
            return
        self.pan["moved"] = True
        ox, oy = self.pan["origin"]
        self.camera.set(x=ox + d.x(), y=oy + d.y())
        self.auto_fit = False

    def mouseReleaseEvent(self, ev):
        if self.pan is None:
            return super().mouseReleaseEvent(ev)
        pan, self.pan = self.pan, None
        self.viewport().unsetCursor()
        if pan["moved"]:
            vx, vy = pan["track"].velocity()
            self.camera.glide(vx, vy, self.owner.keep_on_stage)
        elif ev.button() == Qt.LeftButton:
            self.scene().clearSelection()                   # a click on empty space: nothing picked

    def wheelEvent(self, ev):
        self.auto_fit = False
        ad, pd = ev.angleDelta(), ev.pixelDelta()
        if ev.modifiers() & Qt.ShiftModifier and not ev.modifiers() & Qt.ControlModifier:
            dx = pd.x() or ad.x() / 1.2
            dy = pd.y() or ad.y() / 1.2
            self.camera.set(x=self.camera.x + dx, y=self.camera.y + dy)
            return
        delta = pd.y() if not pd.isNull() else ad.y() / 1.2     # a notch is 120 here, ~100 px in a browser
        p = ev.position()
        self.owner.zoom_at(p.x(), p.y(), self.camera.scale * math.exp(delta * 0.0016))

    def resizeEvent(self, ev):
        super().resizeEvent(ev)
        self.setSceneRect(QRectF(0, 0, self.viewport().width(), self.viewport().height()))
        self.owner.place_overlays()
        if self.auto_fit:
            self.owner.frame()

    def keyPressEvent(self, ev):
        k = ev.key()
        if k == Qt.Key_F:
            self.owner.fit_all()
        elif k in (Qt.Key_Plus, Qt.Key_Equal):
            self.owner.zoom_by(1.25)
        elif k == Qt.Key_Minus:
            self.owner.zoom_by(0.8)
        elif k == Qt.Key_0:
            self.owner.reset_zoom()
        else:
            super().keyPressEvent(ev)


class GraphView(QWidget):
    """selected(path or "") when a card is picked; activated(path) on double-click."""

    selected = Signal(str)
    activated = Signal(str)
    READABLE = 0.85

    def __init__(self):
        super().__init__()
        self.graph = None
        self.path = None
        self.cards = {}
        self.wire_items = []
        self.isolate = None
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)
        bar = QHBoxLayout()
        bar.setContentsMargins(12, 8, 12, 8)
        bar.setSpacing(6)
        self.dir_btns = {}
        for name, label in (("down", "What it uses"), ("up", "What uses it")):
            b = QPushButton(label, objectName="seg")
            b.setCheckable(True)
            b.clicked.connect(lambda _=False, n=name: self.set_direction(n))
            bar.addWidget(b)
            self.dir_btns[name] = b
        self.dir_btns["down"].setChecked(True)
        bar.addSpacing(12)
        self.toggles = {}
        self.unfolded = set()
        for name, label, on in (("fragments", "Fragments", False), ("texture", "Textures", True),
                                ("missing", "Missing", False)):
            b = QPushButton(label, objectName="toggle")
            if name == "fragments":
                b.setToolTip("Show every fragment and data file. Off: entities, and the opened file's own "
                             "fragments; click an entity to unfold what it pulls in")
            b.setCheckable(True)
            b.setChecked(on)
            b.clicked.connect(self.redraw)
            bar.addWidget(b)
            self.toggles[name] = b
        bar.addSpacing(12)
        self.chips = {}
        for kind in ("sublayer", "reference", "payload", "asset"):
            b = QPushButton(theme.ARC_LABEL[kind], objectName="chip")
            b.setIcon(arc_sample(kind))
            b.setCheckable(True)
            b.setToolTip(f"Show only what {theme.ARC_LABEL[kind]} arcs bring in, with the path to each")
            b.clicked.connect(lambda _=False, k=kind: self.toggle_isolate(k))
            bar.addWidget(b)
            self.chips[kind] = b
        bar.addStretch()
        v.addLayout(bar)
        self.canvas = Canvas(self)
        self.canvas.scene().selectionChanged.connect(self.selection_changed)
        v.addWidget(self.canvas, 1)

        self.legend = QLabel(self.canvas, objectName="overlay")
        self.zoom = QWidget(self.canvas, objectName="overlayBox")
        z = QHBoxLayout(self.zoom)
        z.setContentsMargins(3, 3, 3, 3)
        z.setSpacing(2)
        self.zoom_label = None
        for text, tip, fn in (("−", "Zoom out (−)", lambda: self.zoom_by(0.8)),
                              ("100%", "Back to 100 % (0)", self.reset_zoom),
                              ("+", "Zoom in (+)", lambda: self.zoom_by(1.25)),
                              ("Fit", "Frame everything (F)", self.fit_all)):
            b = QPushButton(text, objectName="ghost")
            b.setToolTip(tip)
            b.clicked.connect(fn)
            z.addWidget(b)
            if text == "100%":
                b.setMinimumWidth(52)
                self.zoom_label = b
        self.direction = "down"

    # ------------------------------------------------------------------ data
    def display(self, graph, path):
        """Draw path's graph. Keeps the direction, toggles and isolation the user chose."""
        same = self.path is not None and key(self.path) == key(path) and self.graph is graph
        self.graph, self.path = graph, path
        if not same:
            self.canvas.auto_fit = True
            self.unfolded = set()
        self.redraw()

    def set_direction(self, name):
        if name == "up" and not self.graph.indexed:
            self.owner_index()
        self.direction = name
        for n, b in self.dir_btns.items():
            b.setChecked(n == name)
        self.canvas.auto_fit = True
        self.redraw()

    def owner_index(self):
        """Overridden by the stage: builds the project index with a progress dialog."""
        self.graph.build_index()

    def toggle_isolate(self, kind):
        self.isolate = None if self.isolate == kind else kind
        for k, b in self.chips.items():
            b.setChecked(k == self.isolate)
        self.redraw()

    def redraw(self):
        if not self.graph or not self.path:
            return
        g = self.graph
        skip = set()
        if not self.toggles["texture"].isChecked():
            skip.add("texture")
        root = key(self.path)
        g.node(self.path)
        far, edges = g.walk(self.path, self.direction, None, skip)
        # in "what uses it" the tree runs from the file to its users
        kids = {}
        for e in edges:
            a, b = (e.src, e.dst) if self.direction == "down" else (e.dst, e.src)
            kids.setdefault(a, []).append((b, e))
        self.folded_count = {}
        self._kids = kids
        if self.toggles["fragments"].isChecked():
            pairs, via = {}, {}
            self.foldable = set()
            for a, out in kids.items():
                for b, e in out:
                    pairs.setdefault((a, b, e.arc), []).append(e)
        else:
            shown = self.shown_when_folded(root, far, kids)
            pairs, via = self.fold(shown, kids)
            far = {k: d for k, d in far.items() if k in shown}
        wires = [Wire(i, a, b, kind, es) for i, ((a, b, kind), es) in enumerate(pairs.items())]
        for w in wires:
            w.via = sorted(self.graph.nodes[k].name for k in via.get((w.a, w.b, w.kind), ()))
        counts = {}
        for w in wires:
            counts[w.kind] = counts.get(w.kind, 0) + 1
        for k, b in self.chips.items():
            b.setText(f"{theme.ARC_LABEL[k]}  {counts.get(k, 0)}")
            b.setVisible(counts.get(k, 0) > 0 or self.isolate == k)
        ids = list(far)
        nodes = g.nodes
        missing = [i for i in ids if not nodes[i].exists or nodes[i].error]
        self.toggles["missing"].setText(f"Missing  {len(missing)}" if missing else "Missing")

        keep = None
        if self.isolate or self.toggles["missing"].isChecked():
            parent = {}
            frontier = [root]
            seen = {root}
            adj = {}
            for w in wires:
                adj.setdefault(w.a, []).append(w)
            while frontier:
                nxt = []
                for a in frontier:
                    for w in adj.get(a, []):
                        if w.b not in seen:
                            seen.add(w.b)
                            parent[w.b] = a
                            nxt.append(w.b)
                frontier = nxt
            targets = set()
            if self.isolate:
                targets |= {w.b for w in wires if w.kind == self.isolate}
            if self.toggles["missing"].isChecked():
                targets = (targets & set(missing)) if self.isolate else set(missing)
            keep = {root}
            for t in targets:
                while t is not None and t not in keep:
                    keep.add(t)
                    t = parent.get(t)
            ids = [i for i in ids if i in keep]
            wires = [w for w in wires if w.a in keep and w.b in keep]

        pos = layout(ids, wires, root)
        fan = {}
        for w in wires:
            fan[w.b] = fan.get(w.b, 0) + 1

        prev = self.selected_path()
        scene = self.canvas.scene()
        scene.blockSignals(True)
        scene.clear()
        self.canvas.new_world()
        world = self.canvas.world
        self.cards = {}
        self.tree_kids = {}
        for w in wires:
            if w.tree:
                self.tree_kids.setdefault(w.a, []).append(w.b)
        for i in ids:
            c = Card(nodes[i], i == root, fan.get(i, 0), self)
            c.folded = self.folded_count.get(i, 0)
            c.unfolded = i in self.unfolded and i in self.foldable
            if c.folded or c.unfolded:
                c.setToolTip(c.toolTip().replace("Click for details", "Click to " + (
                    "fold what it pulls in" if c.unfolded else f"unfold the {c.folded} files it pulls in")))
            c.setPos(*pos[i])
            c.setParentItem(world)
            self.cards[i] = c
        self.wire_items = []
        for w in wires:
            it = WireItem(w, pos, nodes)
            it.setParentItem(world)
            self.wire_items.append(it)
            self.cards[w.a].wires.append(it)
            self.cards[w.b].wires.append(it)
        if prev and key(prev) in self.cards:
            self.cards[key(prev)].setSelected(True)
        scene.blockSignals(False)

        depth = max((p[0] for p in pos.values()), default=0) / (NODE_W + GAP_X)
        tiers = "   ".join(f"<span style='color:{c}'>■</span> {t}" for t, c in theme.TIER_COLOUR.items())
        what = "files" if self.direction == "down" else "files that use it"
        self.legend.setText(f"{tiers}     {len(ids)} {what} · {int(depth)} deep")
        self.legend.adjustSize()
        self.place_overlays()
        self.frame()
        self.selected.emit(self.selected_path() or "")     # the inspector follows, e.g. after "what uses it"

    # ------------------------------------------------------------------ camera
    def graph_rect(self):
        """The cards' bounds, in world units."""
        r = QRectF()
        for c in self.cards.values():
            r = r.united(QRectF(c.pos(), QPointF(c.pos().x() + NODE_W, c.pos().y() + NODE_H)))
        return r

    def fitted(self, readable=False):
        """The camera that frames the graph in the view (usd-refgraph's fit: 64 px in, at most 115 %).
        readable: a graph too big to read whole starts on the opened file instead, at a readable size."""
        r = self.graph_rect()
        vw, vh = max(1, self.canvas.viewport().width()), max(1, self.canvas.viewport().height())
        pad = 64
        s = clamp_zoom(min((vw - 2 * pad) / max(r.width(), 1), (vh - 2 * pad) / max(r.height(), 1), 1.15))
        root = self.cards.get(key(self.path)) if self.path else None
        if readable and s < self.READABLE and root is not None:
            s = self.READABLE
            return pad - root.pos().x() * s, vh / 2 - (root.pos().y() + NODE_H / 2) * s, s
        return (vw - r.width() * s) / 2 - r.x() * s, (vh - r.height() * s) / 2 - r.y() * s, s

    def frame(self):
        """On opening a file, and while nobody has moved the view: frame it, at once."""
        if not self.canvas.auto_fit or not self.cards:
            return
        x, y, s = self.fitted(readable=True)
        self.canvas.camera.set(x=x, y=y, scale=s)
        self.canvas.auto_fit = True

    def fit_all(self):
        if self.cards:
            self.canvas.camera.animate_to(*self.fitted())
        self.canvas.auto_fit = False

    def visible_centre(self):
        return self.canvas.viewport().width() / 2, self.canvas.viewport().height() / 2

    def zoomed_about(self, px, py, target):
        """The camera that keeps the view point (px, py) still while zooming to target."""
        cam = self.canvas.camera
        s = clamp_zoom(target)
        ratio = s / cam.scale
        return px - (px - cam.x) * ratio, py - (py - cam.y) * ratio, s

    def zoom_at(self, px, py, target):
        """The wheel: about the pointer, at once, so it tracks the hand."""
        x, y, s = self.zoomed_about(px, py, target)
        self.canvas.camera.set(x=x, y=y, scale=s)
        self.canvas.auto_fit = False

    def zoom_by(self, f):
        """The buttons and keys: about the centre, springing there."""
        self.canvas.camera.animate_to(*self.zoomed_about(*self.visible_centre(), self.canvas.camera.scale * f),
                                      response=0.3)
        self.canvas.auto_fit = False

    def reset_zoom(self):
        self.canvas.camera.animate_to(*self.zoomed_about(*self.visible_centre(), 1.0), response=0.3)
        self.canvas.auto_fit = False

    def keep_on_stage(self, land):
        """Where a thrown pan may land: anywhere that leaves a 96 px strip of the graph on screen."""
        x, y, s = land
        r = self.graph_rect()
        vw, vh = self.canvas.viewport().width(), self.canvas.viewport().height()
        keep = 96
        left, top = r.x() * s, r.y() * s
        x = min(vw - keep - left, max(keep - left - r.width() * s, x))
        y = min(vh - keep - top, max(keep - top - r.height() * s, y))
        return x, y, s

    def zoom_changed(self, scale):
        if getattr(self, "zoom_label", None) is not None:
            self.zoom_label.setText(f"{round(scale * 100)}%")

    def place_overlays(self):
        m = 14
        self.legend.move(m, self.canvas.height() - self.legend.height() - m)
        self.zoom.adjustSize()
        self.zoom.move(self.canvas.width() - self.zoom.width() - m, self.canvas.height() - self.zoom.height() - m)

    # ------------------------------------------------------------------ interaction
    def light(self, card):
        """Hover: light everything the card reaches and everything that reaches it; dim the rest."""
        if card is None:
            for c in self.cards.values():
                c.lit = c.dim = False
                c.update()
            for w in self.wire_items:
                w.set_state(False, False)
            return
        down, up = {}, {}
        for w in self.wire_items:
            down.setdefault(w.wire.a, []).append(w)
            up.setdefault(w.wire.b, []).append(w)
        start = key(card.node.path)
        reach, lit_wires = {start}, set()
        for adj, end in ((down, "b"), (up, "a")):
            todo = [start]
            seen = {start}
            while todo:
                n = todo.pop()
                for w in adj.get(n, []):
                    lit_wires.add(id(w))
                    o = getattr(w.wire, end)
                    if o not in seen:
                        seen.add(o)
                        todo.append(o)
            reach |= seen
        for k, c in self.cards.items():
            c.lit = k in reach
            c.dim = k not in reach
            c.update()
        for w in self.wire_items:
            w.set_state(id(w) in lit_wires, id(w) not in lit_wires)

    # ------------------------------------------------------------------ folding
    def own_content(self, start, kids, stop):
        """What start pulls in, down to (not through) the nodes stop() says to stop at."""
        out, todo = set(), [start]
        while todo:
            n = todo.pop()
            for b, _e in kids.get(n, ()):
                if b not in out and b != start:
                    out.add(b)
                    if not stop(b):
                        todo.append(b)
        return out

    def shown_when_folded(self, root, far, kids):
        """With fragments folded: the root, its first level, every entity, and all that unfolded entities
        (and an unfolded root) pull in. Sets folded_count and foldable for the cards."""
        nodes = self.graph.nodes
        is_entity = lambda k: nodes[k].kind == "entity"
        shown = {root} | {k for k in far if is_entity(k)} | {b for b, _e in kids.get(root, ())}
        self.foldable = {k for k in shown if is_entity(k) or k == root}
        for k in list(self.foldable):
            if k in self.unfolded:
                shown |= self.own_content(k, kids, is_entity)
        for k in self.foldable:
            hidden = self.own_content(k, kids, is_entity) - shown
            if hidden:
                self.folded_count[k] = len(hidden)
        return shown

    def fold(self, shown, kids):
        """Wires between shown nodes, each running through the folded ones in between: ({(a, b, arc):
        [Edge]}, {(a, b, arc): {folded keys}}). The arc is the last one, how b itself is brought in."""
        pairs, via = {}, {}
        for a in shown:
            todo, seen = [(b, e, ()) for b, e in kids.get(a, ())], set()
            while todo:
                b, e, through = todo.pop()
                if b in shown:
                    k = (a, b, e.arc)
                    pairs.setdefault(k, []).append(e)
                    via.setdefault(k, set()).update(through)
                    continue
                if b in seen:
                    continue
                seen.add(b)
                todo += [(c, e2, through + (b,)) for c, e2 in kids.get(b, ())]
        return pairs, via

    def toggle_fold(self, k):
        """Unfold or fold an entity, keeping it where it is on screen. One unfolds at a time: unfolding an
        entity folds every other one, except those it sits inside (so you can unfold your way down)."""
        before = QPointF(self.cards[k].pos()) if k in self.cards else None
        if k in self.unfolded:
            self.unfolded.discard(k)
        else:
            kids, nodes = getattr(self, "_kids", {}), self.graph.nodes
            is_entity = lambda n: nodes[n].kind == "entity"
            inside, keep = {k}, set()
            grew = True
            while grew:                               # the unfolded entities k sits inside, all the way up
                grew = False
                for u in self.unfolded - keep:
                    if self.own_content(u, kids, is_entity) & inside:
                        keep.add(u)
                        inside.add(u)
                        grew = True
            self.unfolded = keep | {k}
        self.canvas.auto_fit = False
        self.redraw()
        if before is not None and k in self.cards:
            d = self.cards[k].pos() - before
            cam = self.canvas.camera
            cam.set(x=cam.x - d.x() * cam.scale, y=cam.y - d.y() * cam.scale)

    def subtree(self, card):
        """A card and everything hanging off it in the tree, as usd-refgraph drags them."""
        out, todo = [], [key(card.node.path)]
        seen = set()
        while todo:
            k = todo.pop()
            if k in seen or k not in self.cards:
                continue
            seen.add(k)
            out.append(self.cards[k])
            todo += self.tree_kids.get(k, [])
        return out

    def reroute(self, moved):
        """Redraw the wires touching cards that just moved."""
        for it in self.wire_items:
            w = it.wire
            if w.a in moved or w.b in moved:
                a, b = self.cards[w.a].pos(), self.cards[w.b].pos()
                it.setPath(pipe_path((a.x(), a.y()), (b.x(), b.y()), w.bus, w.port))

    def selected_path(self):
        try:
            sel = [i for i in self.canvas.scene().selectedItems() if isinstance(i, Card)]
        except RuntimeError:
            return None
        return sel[0].node.path if sel else None

    def selection_changed(self):
        self.selected.emit(self.selected_path() or "")
