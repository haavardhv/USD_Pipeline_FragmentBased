"""The workbench's look: one dark palette, one stylesheet, and the colours that carry meaning.

Modelled on the usd-viewer's side panel: near-black surfaces in steps, one blue accent, rounded
controls, small uppercase section labels, and the same status colours (amber placeholder, blue
production ready, green locked). Every colour the tools use comes from here.
"""
import os
import re
import tempfile

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QFont, QIcon, QPainter, QPalette, QPixmap
from PySide6.QtWidgets import QLabel

# Surfaces and text after Cinema 4D 2026: neutral greys, dark strips and fields, mid-grey panels, and one
# muted indigo for what's active or selected. Darkest first.
BG = "#1c1c1c"          # strips: title bars, headers, the window behind the panels
BG1 = "#2b2b2b"         # panels
BG2 = "#1f1f1f"         # fields: inputs, lists, tables
BG3 = "#3a3a3a"         # hover, raised
BG4 = "#4a4a4a"         # buttons, pressed, inactive tab
LINE = "#353535"
LINE_STRONG = "#444444"
FG = "#f2f2f2"
FG1 = "#d6d7d9"         # body text
FG2 = "#a3a6a9"         # secondary text
FG3 = "#74777b"         # dim
ACCENT = "#565d99"      # C4D's indigo: the active tab, the selection
ACCENT_HOVER = "#6a71b0"
ACCENT_SOFT = "#373b5e"
DANGER = "#ff453a"
WARN = "#ffd60a"
OK = "#30d158"

# Tiers take the colours their LOP networks carry in Houdini, as in usd-refgraph, so a file reads as the
# same kind here as in /stage. Colour means two things only: tier (on cards) and status (on dots).
TIER_COLOUR = {"asset": "#524294", "set": "#4d861d", "shot": "#ffb900"}
EDGE = "#6a6a6a"
EDGE_LIT = "#e5e5ea"
TYPE_COLOUR = {"geo": "#30d158", "binding": "#ffd60a", "mtl": "#ff375f", "nodegraph": "#bf5af2",
               "placement": "#64d2ff", "lightrig": "#ff9f0a", "camera": "#a1a1aa", "edit": "#ac8e68",
               "scatter": "#5ac8a8"}
TEXTURE_COLOUR = "#8e8e93"
# The scene tree speaks Houdini's Scene Graph Tree: a prim's name says how it arrives.
SCENE_PAYLOAD = "#efb85c"       # a loaded payload (bold)
SCENE_PAYLOAD_UNLOADED = "#cc7430"   # an unloaded payload (bold italic)
SCENE_ARC = "#7dcc7e"           # other composition arcs: references, inherits, specializes
SCENE_INSTANCE = "#8fc6f3"      # an instanceable prim
SCENE_PROXY = "#6d8de0"         # inside an instance (an instance proxy)
SCENE_INVALID = "#ff5a36"       # a kind the model hierarchy doesn't allow
SCENE_ROW_ALT = "#303030"       # every other row, as Houdini's tree alternates them
RAIL = "#4a4a4a"                # tree connector lines
STATUS_COLOUR = {"placeholder": "#ff9f0a", "production_ready": "#0a84ff", "locked": "#30d158"}
STATUS_UNKNOWN = "#6a6a6a"
ARC_COLOUR = {"sublayer": EDGE, "reference": EDGE, "payload": EDGE, "asset": EDGE}
# Arcs are told apart by the rhythm of the line, never by colour (usd-refgraph's rule):
# (width, dash pattern in pixels or None for solid, opacity)
ARC_STROKE = {"sublayer": (2.4, None, 0.9), "reference": (1.6, (11, 5), 0.8), "payload": (1.6, (4, 4), 0.8),
              "clip": (1.8, (9, 3, 1.5, 3), 0.8), "asset": (1.0, (1, 3.5), 0.55), "unknown": (1.3, (2, 2), 0.75)}
ARC_ORDER = ["sublayer", "reference", "payload", "clip", "asset", "unknown"]
ARC_LABEL = {"sublayer": "sublayer", "reference": "reference", "payload": "payload", "clip": "value clip",
             "asset": "texture", "unknown": "other"}

# Houdini's own icons (SideFX artwork, copied from usd-refgraph; studio use under the Houdini licence)
HOUDINI_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "icons", "houdini")
FRAGMENT_ICON = {"geo": "SCENEGRAPH__primtype__mesh", "binding": "SCENEGRAPH__primtype__geomsubset",
                 "mtl": "SCENEGRAPH__primtype__material", "nodegraph": "SCENEGRAPH__primtype__nodegraph",
                 "placement": "SCENEGRAPH__kind__assembly", "lightrig": "SCENEGRAPH__primtype__light",
                 "camera": "SCENEGRAPH__primtype__camera", "edit": "COMMON__usd",
                 "scatter": "SCENEGRAPH__primtype__pointinstancer"}
ARC_ICON = {"root": "COMMON__usd", "sublayer": "LOP__sublayer", "reference": "LOP__reference",
            "payload": "SCENEGRAPH__payloads", "variant": "LOP__setvariant"}
APP_ICON_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "icons", "app")
GROUPING_TYPES = {"", "Xform", "Scope"}
LEVEL = {"error": ("✕", DANGER), "warning": ("!", WARN), "ok": ("✓", OK)}

FONT_FAMILIES = ["Segoe UI Variable Text", "Segoe UI", "Inter", "SF Pro Text", "Helvetica Neue", "Arial"]
MONO_FAMILIES = ["Cascadia Mono", "Consolas", "SF Mono", "Menlo", "DejaVu Sans Mono"]


def set_app_icon(app, name):
    """The app's icon (icons/app/<name>.ico) on its windows and in the taskbar. Call it before the first window:
    without an id of its own, Windows groups the app with every other pythonw and shows Python's icon."""
    if os.name == "nt":
        try:
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("Myreze." + name)
        except (AttributeError, OSError):
            pass
    app.setWindowIcon(QIcon(os.path.join(APP_ICON_DIR, name + ".ico")))


_houdini_cache = {}


def houdini_icon(name):
    """A Houdini icon by file name (SCENEGRAPH__primtype__mesh), or the question mark if there's none."""
    if name not in _houdini_cache:
        path = os.path.join(HOUDINI_DIR, name + ".svg")
        if not os.path.exists(path):
            path = os.path.join(HOUDINI_DIR, "SCENEGRAPH__primtype__unknown.svg")
        _houdini_cache[name] = QIcon(path) if os.path.exists(path) else QIcon()
    return _houdini_cache[name]


def prim_icon_name(type_name, kind):
    """The one icon a prim row shows: on a container (Xform, Scope, typeless) its kind's stars, else its type's."""
    if type_name in GROUPING_TYPES and kind:
        k = f"SCENEGRAPH__kind__{kind.lower()}"
        if os.path.exists(os.path.join(HOUDINI_DIR, k + ".svg")):
            return k
    if not type_name:
        return "SCENEGRAPH__primtype__"
    base = re.sub(r"_\d+$", "", type_name).lower()
    for name in (f"SCENEGRAPH__primtype__{base}", f"SCENEGRAPH__{base}"):
        if os.path.exists(os.path.join(HOUDINI_DIR, name + ".svg")):
            return name
    return "SCENEGRAPH__primtype__unknown"


def mix(a, b, t):
    """Colour a mixed with b: t of a, 1 - t of b (like CSS color-mix)."""
    a, b = QColor(a), QColor(b)
    return QColor(int(a.red() * t + b.red() * (1 - t)), int(a.green() * t + b.green() * (1 - t)),
                  int(a.blue() * t + b.blue() * (1 - t)))


def status_colour(status):
    return STATUS_COLOUR.get(status, STATUS_UNKNOWN)


def mono_font(px=12):
    f = QFont()
    f.setFamilies(MONO_FAMILIES)
    f.setStyleHint(QFont.Monospace)
    f.setPixelSize(px)
    return f


# ---------------------------------------------------------------------------------------- icons
_icon_cache = {}


def dot_icon(colour, hollow=False, size=12, square=False):
    """A small coloured marker for trees and tabs."""
    k = (colour, hollow, size, square)
    if k not in _icon_cache:
        pm = QPixmap(size * 2, size * 2)              # drawn at 2x for high-DPI screens
        pm.setDevicePixelRatio(2)
        pm.fill(Qt.transparent)
        p = QPainter(pm)
        p.setRenderHint(QPainter.Antialiasing)
        c = QColor(colour)
        p.setPen(c if hollow else Qt.NoPen)
        p.setBrush(Qt.NoBrush if hollow else c)
        r = size * 0.62
        o = (size - r) / 2
        if square:
            p.drawRoundedRect(o, o, r, r, 2, 2)
        else:
            p.drawEllipse(o, o, r, r)
        p.end()
        _icon_cache[k] = QIcon(pm)
    return _icon_cache[k]


TOGGLE_ON = "#e8c22e"            # the power button of an active prim, as in Houdini
TOGGLE_DIM = "#55555b"           # a toggle that is off
STAR_ON = "#f4f4f6"              # an isolated prim's star
_TOGGLES = {
    "power": '<svg xmlns="http://www.w3.org/2000/svg" width="16" height="16"><path d="M5.1 4.7a4.9 4.9 0 1 0 5.8 0" '
             'fill="none" stroke="C" stroke-width="1.7" stroke-linecap="round"/><path d="M8 2.4v5.2" stroke="C" '
             'stroke-width="1.7" stroke-linecap="round"/></svg>',
    "star": '<svg xmlns="http://www.w3.org/2000/svg" width="16" height="16"><polygon points="8.00,2.00 9.65,6.33 14.28,6.56 10.66,9.47 11.88,13.94 8.00,11.40 4.12,13.94 5.34,9.47 1.72,6.56 6.35,6.33" '
            'fill="F" stroke="C" stroke-width="1.1" stroke-linejoin="round"/></svg>',
}


def toggle_icon(name, on):
    """The Scene tree's power button (turn a prim off) and star (isolate it): bright when on, dim when off."""
    k = ("toggle", name, on)
    if k not in _icon_cache:
        from PySide6.QtCore import QByteArray
        from PySide6.QtSvg import QSvgRenderer
        colour = (TOGGLE_ON if name == "power" else STAR_ON) if on else TOGGLE_DIM
        fill = colour if (on and name == "star") else "none"
        svg = _TOGGLES[name].replace('"C"', f'"{colour}"').replace('"F"', f'"{fill}"')
        r = QSvgRenderer(QByteArray(svg.encode()))
        icon = QIcon()
        for px in (16, 32):
            pm = QPixmap(px, px)
            pm.fill(Qt.transparent)
            pa = QPainter(pm)
            pa.setRenderHint(QPainter.Antialiasing)
            r.render(pa)
            pa.end()
            for mode in (QIcon.Normal, QIcon.Selected, QIcon.Active):
                icon.addPixmap(pm, mode)
        _icon_cache[k] = icon
    return _icon_cache[k]


UI_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "icons", "ui")


def ui_icon(name):
    """A line icon of the viewport and header (icons/ui/<name>.svg, drawn with currentColor): the text
    colour normally, white when hovered or checked, dim when disabled."""
    k = ("ui", name)
    if k not in _icon_cache:
        from PySide6.QtCore import QByteArray
        from PySide6.QtSvg import QSvgRenderer
        try:
            with open(os.path.join(UI_DIR, name + ".svg"), encoding="utf-8") as f:
                svg = f.read()
        except OSError:
            _icon_cache[k] = QIcon()
            return _icon_cache[k]
        icon = QIcon()
        for mode, state, colour in ((QIcon.Normal, QIcon.Off, FG1), (QIcon.Normal, QIcon.On, FG),
                                    (QIcon.Active, QIcon.Off, FG), (QIcon.Active, QIcon.On, FG),
                                    (QIcon.Selected, QIcon.On, FG), (QIcon.Disabled, QIcon.Off, FG3)):
            r = QSvgRenderer(QByteArray(svg.replace("currentColor", colour).encode()))
            for px in (16, 32, 48):
                pm = QPixmap(px, px)
                pm.fill(Qt.transparent)
                p = QPainter(pm)
                p.setRenderHint(QPainter.Antialiasing)
                r.render(p)
                p.end()
                icon.addPixmap(pm, mode, state)
        _icon_cache[k] = icon
    return _icon_cache[k]


def _svg_files():
    """Small SVGs the stylesheet points at (Qt stylesheets take images only from files)."""
    d = os.path.join(tempfile.gettempdir(), "mz-workbench-theme")
    os.makedirs(d, exist_ok=True)
    files = {
        "close": f'<svg xmlns="http://www.w3.org/2000/svg" width="16" height="16"><path d="M5 5l6 6M11 5l-6 6" '
                 f'stroke="{FG2}" stroke-width="1.5" stroke-linecap="round"/></svg>',
        "close-hover": f'<svg xmlns="http://www.w3.org/2000/svg" width="16" height="16"><rect width="16" height="16" '
                       f'rx="4" fill="{BG4}"/><path d="M5 5l6 6M11 5l-6 6" stroke="{FG}" stroke-width="1.5" '
                       f'stroke-linecap="round"/></svg>',
        "check": '<svg xmlns="http://www.w3.org/2000/svg" width="16" height="16"><path d="M4 8.5l2.6 2.5L12 5.5" '
                 'fill="none" stroke="#ffffff" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/></svg>',
        "down": f'<svg xmlns="http://www.w3.org/2000/svg" width="10" height="10"><path d="M2 3.5l3 3 3-3" fill="none" '
                f'stroke="{FG2}" stroke-width="1.4" stroke-linecap="round" stroke-linejoin="round"/></svg>',
        "up": f'<svg xmlns="http://www.w3.org/2000/svg" width="10" height="10"><path d="M2 6.5l3-3 3 3" fill="none" '
              f'stroke="{FG2}" stroke-width="1.4" stroke-linecap="round" stroke-linejoin="round"/></svg>',
        # The tree's arrows: thin and small, as Houdini's and C4D's (a 1.4 px stroke read as bold, more so scaled)
        "branch-closed": f'<svg xmlns="http://www.w3.org/2000/svg" width="12" height="12"><path d="M5 3.7l2.3 2.3L5 8.3" '
                         f'fill="none" stroke="{FG2}" stroke-width="1" stroke-linecap="round" '
                         f'stroke-linejoin="round"/></svg>',
        "branch-open": f'<svg xmlns="http://www.w3.org/2000/svg" width="12" height="12"><path d="M3.7 5l2.3 2.3L8.3 5" '
                       f'fill="none" stroke="{FG2}" stroke-width="1" stroke-linecap="round" '
                       f'stroke-linejoin="round"/></svg>',
        "vline": f'<svg xmlns="http://www.w3.org/2000/svg" width="16" height="24" viewBox="0 0 16 24" '
                 f'preserveAspectRatio="none"><path d="M8 0V24" stroke="{RAIL}" stroke-width="1"/></svg>',
        "branch-more": f'<svg xmlns="http://www.w3.org/2000/svg" width="16" height="24" viewBox="0 0 16 24" '
                       f'preserveAspectRatio="none"><path d="M8 0V24M8 12H15" stroke="{RAIL}" stroke-width="1" '
                       f'fill="none"/></svg>',
        "branch-end": f'<svg xmlns="http://www.w3.org/2000/svg" width="16" height="24" viewBox="0 0 16 24" '
                      f'preserveAspectRatio="none"><path d="M8 0V8Q8 12 12 12H15" stroke="{RAIL}" stroke-width="1" '
                      f'fill="none"/></svg>',
    }
    out = {}
    for name, svg in files.items():
        path = os.path.join(d, name + ".svg")
        try:
            with open(path, "w", encoding="utf-8") as f:
                f.write(svg)
        except OSError:
            pass
        out[name] = path.replace(os.sep, "/")
    return out


def stylesheet():
    i = _svg_files()
    return f"""
* {{ outline: none; }}
QWidget {{ color: {FG1}; }}
QMainWindow, QDialog {{ background: {BG1}; }}
QToolTip {{ background: {BG}; color: {FG1}; border: 1px solid {LINE_STRONG}; border-radius: 3px; padding: 4px 6px; }}

/* text roles */
QLabel#title {{ font-size: 14px; font-weight: 600; color: {FG}; }}
QLabel#subtitle {{ color: {FG2}; }}
QLabel#hint {{ color: {FG3}; }}
QLabel#section {{ color: {FG1}; font-weight: 600; padding: 4px 0 2px 0; }}
QLabel#placeholder {{ color: {FG2}; }}
QLabel#legend {{ color: {FG2}; font-size: 11px; }}
QLabel#chip {{ background: {BG4}; color: {FG1}; border-radius: 3px; padding: 0px 6px; font-size: 11px; }}
QLabel#statuschip {{ border-radius: 3px; padding: 0px 6px; font-size: 11px; font-weight: 600; }}
QLabel#welcomeTitle {{ font-size: 20px; font-weight: 600; color: {FG}; }}
QLabel#lead {{ color: {FG2}; }}
QLabel#cardTitle {{ font-weight: 600; color: {FG}; }}
QLabel#project {{ font-weight: 600; color: {FG}; }}
QLabel#saveState {{ font-weight: 600; border-radius: 3px; padding: 1px 6px; }}
QLabel#saveState[level="error"] {{ color: {DANGER}; background: rgba(255, 69, 58, 0.14); }}
QLabel#saveState[level="warning"] {{ color: {WARN}; background: rgba(255, 214, 10, 0.12); }}

/* surfaces */
QFrame#topbar {{ background: {BG}; border-bottom: 1px solid {LINE}; }}
QFrame#card {{ background: {BG1}; border: 1px solid {LINE}; border-radius: 3px; }}
QWidget#sidebar, QWidget#pane {{ background: {BG1}; }}
QWidget#docs, QStackedWidget#middle {{ background: {BG1}; }}
QSplitter::handle {{ background: {BG}; }}
QSplitter::handle:horizontal {{ width: 2px; }}
QSplitter::handle:vertical {{ height: 2px; }}
QStatusBar {{ background: #181818; color: {FG3}; border-top: 1px solid {BG}; font-size: 11px; }}
QStatusBar QLabel {{ color: {FG3}; font-size: 11px; }}

/* buttons: flat grey, square-ish */
QPushButton {{ background: {BG4}; color: {FG1}; border: none; border-radius: 3px; padding: 3px 10px; min-height: 16px; }}
QPushButton:hover {{ background: #555555; color: {FG}; }}
QPushButton:pressed {{ background: {BG3}; }}
QPushButton:disabled {{ color: {FG3}; background: {BG3}; }}
QPushButton#primary {{ background: {ACCENT}; color: #ffffff; font-weight: 600; padding: 3px 14px; }}
QPushButton#primary:hover {{ background: {ACCENT_HOVER}; }}
QPushButton#primary:disabled {{ background: {BG3}; color: {FG3}; }}
QPushButton#ghost {{ background: transparent; color: {FG2}; padding: 3px 8px; }}
QPushButton#ghost:hover {{ background: {BG3}; color: {FG}; }}
QPushButton#ghost:disabled {{ color: {FG3}; background: transparent; }}
QPushButton#search {{ background: {BG2}; color: {FG3}; text-align: left; padding: 4px 8px; }}
QPushButton#search:hover {{ color: {FG2}; background: {BG2}; }}
QPushButton#recent {{ background: transparent; text-align: left; padding: 4px 6px; }}
QPushButton#recent:hover {{ background: {BG3}; }}

/* fields: darker than the panel, no frame until focused */
QLineEdit, QPlainTextEdit {{ background: {BG2}; border: 1px solid {BG2}; border-radius: 3px; padding: 3px 6px;
    selection-background-color: {ACCENT}; selection-color: #ffffff; }}
QLineEdit:focus {{ border-color: {ACCENT}; }}
QPlainTextEdit {{ padding: 4px; }}
QComboBox, QSpinBox, QDoubleSpinBox {{ background: {BG2}; border: 1px solid {BG2}; border-radius: 3px; padding: 1px 6px; min-height: 18px; }}
QComboBox:hover, QSpinBox:hover, QDoubleSpinBox:hover {{ border-color: {LINE_STRONG}; }}
QComboBox:focus, QSpinBox:focus, QDoubleSpinBox:focus {{ border-color: {ACCENT}; }}
QComboBox::drop-down {{ border: none; width: 18px; }}
QComboBox::down-arrow {{ image: url({i['down']}); width: 9px; height: 9px; }}
QComboBox QAbstractItemView {{ background: {BG}; border: 1px solid {LINE_STRONG}; selection-background-color: {ACCENT}; outline: none; padding: 2px; }}
QSpinBox::up-button, QDoubleSpinBox::up-button, QSpinBox::down-button, QDoubleSpinBox::down-button {{ border: none; width: 14px; background: transparent; }}
QSpinBox::up-arrow, QDoubleSpinBox::up-arrow {{ image: url({i['up']}); width: 9px; height: 9px; }}
QSpinBox::down-arrow, QDoubleSpinBox::down-arrow {{ image: url({i['down']}); width: 9px; height: 9px; }}
QCheckBox {{ spacing: 6px; color: {FG1}; }}
QCheckBox::indicator {{ width: 13px; height: 13px; border-radius: 2px; border: 1px solid {LINE_STRONG}; background: {BG2}; }}
QCheckBox::indicator:hover {{ border-color: {FG3}; }}
QCheckBox::indicator:checked {{ background: {ACCENT}; border-color: {ACCENT}; image: url({i['check']}); }}
QCheckBox:disabled {{ color: {FG3}; }}

/* lists, trees, tables: the panel's grey, dense rows, indigo selection */
QTreeView, QListView, QTableView {{ background: {BG1}; alternate-background-color: {SCENE_ROW_ALT}; border: none;
    selection-background-color: {ACCENT}; selection-color: #ffffff; outline: none; }}
QTreeView::item, QListView::item {{ padding: 1px 2px; border: none; }}
QTreeView::item:hover, QListView::item:hover {{ background: {BG3}; }}
QTreeView::item:selected, QListView::item:selected {{ background: {ACCENT}; color: #ffffff; }}
QTableView {{ gridline-color: {LINE}; }}
QTableView::item {{ padding: 1px 4px; }}
QTableView::item:selected {{ background: {ACCENT}; color: #ffffff; }}
QTableView QComboBox {{ padding: 0px 4px; border-radius: 2px; min-height: 0px; min-width: 66px; background: {BG2}; border: none; }}
QTreeView::branch:has-children:closed {{ image: url({i['branch-closed']}); }}
QTreeView::branch:has-children:open {{ image: url({i['branch-open']}); }}
QTreeWidget#browser {{ background: transparent; border: none; }}
QTreeWidget#browser::item {{ padding: 1px 2px; }}
QListWidget#checks {{ background: transparent; border: none; }}
QListWidget#checks::item {{ padding: 3px 4px; }}
QListWidget#checks::item:selected {{ background: {BG3}; color: {FG1}; }}
QHeaderView {{ background: {BG}; }}
QHeaderView::section {{ background: {BG}; color: {FG2}; border: none; border-right: 1px solid {BG1};
    padding: 2px 6px; font-size: 11px; }}
QTableCornerButton::section {{ background: {BG}; border: none; }}

/* groups: a bold title over a hairline, as C4D's attribute groups, not boxes */
QGroupBox {{ background: transparent; border: none; border-top: 1px solid {LINE}; margin-top: 16px; padding: 8px 0 0 0;
    font-weight: 600; color: {FG1}; }}
QGroupBox::title {{ subcontrol-origin: margin; left: 0px; padding: 0 4px 0 0; color: {FG1}; }}

/* document tabs: C4D's browser-like tabs on a dark strip */
QTabBar#doctabs {{ background: {BG}; }}
QTabBar#doctabs::tab {{ background: transparent; color: {FG2}; padding: 5px 10px; border: none; margin-right: 1px;
    border-top-left-radius: 3px; border-top-right-radius: 3px; }}
QTabBar#doctabs::tab:hover {{ color: {FG}; background: {BG3}; }}
QTabBar#doctabs::tab:selected {{ color: {FG}; background: {BG1}; }}
QTabBar::close-button {{ image: url({i['close']}); subcontrol-position: right; margin-left: 4px; }}
QTabBar::close-button:hover {{ image: url({i['close-hover']}); }}

/* pane tabs: C4D's attribute tabs, small pills */
QTabWidget#segmented::pane {{ border: none; top: 4px; }}
QTabWidget#segmented > QTabBar {{ qproperty-drawBase: 0; }}
QTabWidget#segmented > QTabBar::tab {{ background: {BG4}; color: {FG1}; border: none; padding: 2px 10px; margin-right: 2px;
    border-radius: 3px; }}
QTabWidget#segmented > QTabBar::tab:hover {{ color: {FG}; }}
QTabWidget#segmented > QTabBar::tab:selected {{ background: {ACCENT}; color: #ffffff; }}
QTabWidget#segmented > QTabBar::tab:disabled {{ color: {FG3}; }}

/* the stage: a dark header strip, the view tabs, the views on the panel grey */
QWidget#centre, QWidget#stage, QStackedWidget#views {{ background: {BG1}; }}
QFrame#stageHeader {{ background: {BG}; }}
QFrame#viewSwitch {{ background: {BG}; border-bottom: 1px solid {BG}; }}
QPushButton#segment {{ background: {BG4}; color: {FG1}; border: none; border-radius: 3px; padding: 2px 12px;
    margin-right: 2px; }}
QPushButton#segment:hover {{ color: {FG}; background: #555555; }}
QPushButton#segment:checked {{ background: {ACCENT}; color: #ffffff; }}
QPushButton#segment:disabled {{ color: {FG3}; background: {BG3}; }}

/* graph toolbar and overlays */
QPushButton#seg, QPushButton#toggle, QPushButton#chip {{ background: {BG4}; color: {FG1}; border: none;
    border-radius: 3px; padding: 2px 9px; min-height: 16px; }}
QPushButton#seg:hover, QPushButton#toggle:hover, QPushButton#chip:hover {{ color: {FG}; background: #555555; }}
QPushButton#seg:checked, QPushButton#toggle:checked, QPushButton#chip:checked {{ background: {ACCENT}; color: #ffffff; }}
QLabel#overlay {{ background: rgba(28, 28, 28, 0.9); color: {FG2}; border-radius: 3px; padding: 3px 8px; font-size: 11px; }}
QWidget#overlayBox {{ background: rgba(28, 28, 28, 0.9); border-radius: 3px; }}
QPushButton#link {{ background: transparent; color: {ACCENT_HOVER}; padding: 3px 6px; font-weight: 600; }}
QPushButton#link:hover {{ background: {BG3}; }}

/* inspector: C4D's attribute manager */
QWidget#inspector, QWidget#inspectorBody {{ background: {BG1}; }}
QLabel#inspectorTitle {{ font-size: 13px; font-weight: 600; color: {FG}; }}
QLabel#inspectorSection {{ font-weight: 600; color: {FG1}; padding-top: 2px; border-top: 1px solid {LINE}; }}
QLabel#mono {{ font-family: "Cascadia Mono", Consolas, monospace; font-size: 11px; color: {FG3}; }}
QListWidget#rows {{ background: {BG2}; border: none; border-radius: 3px; padding: 1px; }}

/* scene tree: Houdini icons, connector lines */
QTreeWidget#scene {{ background: {BG1}; alternate-background-color: {SCENE_ROW_ALT}; border: none; padding: 0px; }}
QTreeWidget#scene QHeaderView::section {{ background: {BG}; color: {FG2}; padding: 1px 6px; border: none;
                                          border-right: 1px solid {BG1}; }}
QTreeWidget#scene::item {{ padding: 0px 2px 0px 0px; border-radius: 0; }}
QTreeWidget#scene::branch:has-siblings:!adjoins-item {{ border-image: url({i['vline']}) 0; }}
QTreeWidget#scene::branch:has-siblings:adjoins-item {{ border-image: url({i['branch-more']}) 0; }}
QTreeWidget#scene::branch:!has-children:!has-siblings:adjoins-item {{ border-image: url({i['branch-end']}) 0; }}
QTreeWidget#scene::branch:has-children:!has-siblings:closed,
QTreeWidget#scene::branch:closed:has-children:has-siblings {{ border-image: none; image: url({i['branch-closed']}); }}
QTreeWidget#scene::branch:open:has-children:!has-siblings,
QTreeWidget#scene::branch:open:has-children:has-siblings {{ border-image: none; image: url({i['branch-open']}); }}

/* scroll bars: thin, no arrows */
QScrollBar:vertical {{ background: transparent; width: 8px; margin: 1px; }}
QScrollBar:horizontal {{ background: transparent; height: 8px; margin: 1px; }}
QScrollBar::handle {{ background: {BG4}; border-radius: 3px; min-height: 24px; min-width: 24px; }}
QScrollBar::handle:hover {{ background: {FG3}; }}
QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}

QMenu {{ background: {BG}; border: 1px solid {LINE_STRONG}; border-radius: 3px; padding: 3px; }}
QMenu::item {{ padding: 3px 18px 3px 10px; border-radius: 2px; }}
QMenu::item:selected {{ background: {ACCENT}; color: #ffffff; }}
QMenu::item:disabled {{ color: {FG3}; }}
QMenu::separator {{ height: 1px; background: {LINE_STRONG}; margin: 3px 4px; }}
QProgressBar {{ background: {BG2}; border: none; border-radius: 2px; height: 5px; text-align: center; color: transparent; }}
QProgressBar::chunk {{ background: {ACCENT}; border-radius: 2px; }}

/* the viewport's header and navigation buttons */
QFrame#vpHeader {{ background: {BG}; border: none; }}
QToolButton#vp {{ background: transparent; border: none; border-radius: 3px; padding: 2px 5px; color: {FG1}; }}
QToolButton#vp:hover {{ background: {BG3}; color: {FG}; }}
QToolButton#vp:checked, QToolButton#vp:pressed {{ background: {ACCENT}; color: #ffffff; }}
QToolButton#vp:disabled {{ color: {FG3}; }}
QToolButton#vp[popup="true"] {{ padding-right: 16px; }}
QToolButton#vp[popup="true"]:checked, QToolButton#vp[popup="true"]:pressed {{ background: {BG3}; }}
QToolButton#vp::menu-indicator {{ image: url({i["down"]}); subcontrol-origin: padding; subcontrol-position: right center;
    right: 4px; width: 8px; height: 8px; }}
QToolButton#vpArrow {{ background: transparent; border: none; border-radius: 3px; padding: 2px 1px; }}
QToolButton#vpArrow:hover {{ background: {BG3}; }}
QToolButton#vpArrow::menu-indicator {{ image: url({i["down"]}); subcontrol-position: center; width: 8px; height: 8px; }}
QFrame#vpGroup {{ background: transparent; border: none; }}
QFrame#vpGroup QToolButton#vp {{ border-radius: 3px; padding: 2px 4px; }}
QToolButton#gizmo {{ background: rgba(28, 28, 28, 200); border: none; border-radius: 3px; }}
QToolButton#gizmo:hover {{ background: rgba(74, 74, 74, 230); }}
QToolButton#gizmo:checked {{ background: {ACCENT}; }}
QSpinBox#vpFrame {{ min-width: 50px; padding: 1px 4px; }}

/* the timeline under the viewport */
QFrame#timeline {{ background: {BG}; border: none; }}
QFrame#timeline QSpinBox {{ min-width: 48px; max-width: 48px; padding: 1px 2px; }}
QSpinBox#tlRange {{ color: {FG2}; }}
QSpinBox#tlRange[changed="true"] {{ color: {WARN}; }}
"""


def palette():
    p = QPalette()
    roles = {
        QPalette.Window: BG, QPalette.WindowText: FG1, QPalette.Base: BG2, QPalette.AlternateBase: BG2,
        QPalette.ToolTipBase: BG3, QPalette.ToolTipText: FG1, QPalette.Text: FG1, QPalette.Button: BG3,
        QPalette.ButtonText: FG1, QPalette.BrightText: FG, QPalette.Highlight: ACCENT,
        QPalette.HighlightedText: "#ffffff", QPalette.Link: ACCENT_HOVER, QPalette.PlaceholderText: FG3,
        QPalette.Mid: LINE_STRONG, QPalette.Dark: BG, QPalette.Light: BG4, QPalette.Shadow: "#000000",
    }
    for role, colour in roles.items():
        p.setColor(role, QColor(colour))
    for role in (QPalette.Text, QPalette.WindowText, QPalette.ButtonText):
        p.setColor(QPalette.Disabled, role, QColor(FG3))
    return p


def apply(app):
    """Style the whole application. Safe to call more than once."""
    if app.property("mz_theme"):
        return
    app.setStyle("Fusion")
    app.setPalette(palette())
    f = QFont()
    f.setFamilies(FONT_FAMILIES)
    f.setPixelSize(12)
    f.setHintingPreference(QFont.PreferNoHinting)
    app.setFont(f)
    app.setStyleSheet(stylesheet())
    app.setProperty("mz_theme", True)


# ---------------------------------------------------------------------------------------- widgets
def section(text):
    """A group's title, as C4D titles its attribute groups: bold, in plain case."""
    return QLabel(text, objectName="section")


def status_chip(status):
    """A pill showing a file's pipeline status, coloured as in the viewer."""
    lab = QLabel(objectName="statuschip")
    set_status_chip(lab, status)
    return lab


def set_status_chip(lab, status):
    if not status:
        lab.hide()
        return
    c = QColor(status_colour(status))
    lab.setText(status.replace("_", " "))
    lab.setStyleSheet(f"background: rgba({c.red()},{c.green()},{c.blue()},0.18); color: {c.name()};")
    lab.show()
