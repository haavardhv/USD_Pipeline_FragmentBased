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

# surfaces, darkest first
BG = "#121214"          # window, behind everything
BG1 = "#1c1c1e"         # panels
BG2 = "#232326"         # inputs, lists
BG3 = "#2c2c2e"         # hover, raised
BG4 = "#3a3a3c"         # pressed, selected tab
LINE = "#2e2e32"
LINE_STRONG = "#3d3d42"
FG = "#ffffff"
FG1 = "#e5e5ea"         # body text
FG2 = "#98989f"         # secondary text
FG3 = "#6c6c72"         # hints
ACCENT = "#0a84ff"
ACCENT_HOVER = "#409cff"
ACCENT_SOFT = "#0f2f52"
DANGER = "#ff453a"
WARN = "#ffd60a"
OK = "#30d158"

# Tiers take the colours their LOP networks carry in Houdini, as in usd-refgraph, so a file reads as the
# same kind here as in /stage. Colour means two things only: tier (on cards) and status (on dots).
TIER_COLOUR = {"asset": "#524294", "set": "#4d861d", "shot": "#ffb900"}
EDGE = "#636366"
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
SCENE_ROW_ALT = "#26262a"       # every other row, as Houdini's tree alternates them
RAIL = "#4a4a4f"                # tree connector lines
STATUS_COLOUR = {"placeholder": "#ff9f0a", "production_ready": "#0a84ff", "locked": "#30d158"}
STATUS_UNKNOWN = "#636366"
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
GROUPING_TYPES = {"", "Xform", "Scope"}
LEVEL = {"error": ("✕", DANGER), "warning": ("!", WARN), "ok": ("✓", OK)}

FONT_FAMILIES = ["Segoe UI Variable Text", "Segoe UI", "Inter", "SF Pro Text", "Helvetica Neue", "Arial"]
MONO_FAMILIES = ["Cascadia Mono", "Consolas", "SF Mono", "Menlo", "DejaVu Sans Mono"]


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
        "branch-closed": f'<svg xmlns="http://www.w3.org/2000/svg" width="12" height="12"><path d="M4.5 3l3 3-3 3" '
                         f'fill="none" stroke="{FG2}" stroke-width="1.4" stroke-linecap="round" '
                         f'stroke-linejoin="round"/></svg>',
        "branch-open": f'<svg xmlns="http://www.w3.org/2000/svg" width="12" height="12"><path d="M3 4.5l3 3 3-3" '
                       f'fill="none" stroke="{FG2}" stroke-width="1.4" stroke-linecap="round" '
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
QMainWindow, QDialog {{ background: {BG}; }}
QToolTip {{ background: {BG3}; color: {FG1}; border: 1px solid {LINE_STRONG}; border-radius: 6px; padding: 6px 8px; }}

/* text roles */
QLabel#title {{ font-size: 17px; font-weight: 600; color: {FG}; }}
QLabel#subtitle {{ color: {FG2}; }}
QLabel#hint {{ color: {FG3}; font-size: 12px; }}
QLabel#section {{ color: {FG2}; font-size: 11px; font-weight: 600; letter-spacing: 0.6px; padding: 4px 0 2px 0; }}
QLabel#placeholder {{ color: {FG2}; font-size: 13px; }}
QLabel#legend {{ color: {FG2}; font-size: 11px; }}
QLabel#chip {{ background: {BG3}; color: {FG1}; border-radius: 9px; padding: 1px 9px; font-size: 11px; font-weight: 600; }}
QLabel#statuschip {{ border-radius: 9px; padding: 1px 9px; font-size: 11px; font-weight: 600; }}
QLabel#welcomeTitle {{ font-size: 24px; font-weight: 650; color: {FG}; }}
QLabel#lead {{ color: {FG2}; font-size: 13px; }}
QLabel#cardTitle {{ font-size: 13px; font-weight: 600; color: {FG}; }}
QLabel#project {{ font-size: 13px; font-weight: 600; color: {FG}; }}
QLabel#saveState {{ color: {FG2}; font-size: 12px; }}
QLabel#saveState[level="error"] {{ color: {DANGER}; }}
QLabel#saveState[level="warning"] {{ color: {WARN}; }}

/* surfaces */
QFrame#topbar {{ background: {BG1}; border-bottom: 1px solid {LINE}; }}
QFrame#card {{ background: {BG1}; border: 1px solid {LINE}; border-radius: 12px; }}
QWidget#sidebar, QWidget#pane {{ background: {BG1}; }}
QWidget#docs, QStackedWidget#middle {{ background: {BG}; }}
QSplitter::handle {{ background: {LINE}; }}
QSplitter::handle:horizontal {{ width: 1px; }}
QSplitter::handle:vertical {{ height: 1px; }}
QStatusBar {{ background: {BG1}; color: {FG3}; border-top: 1px solid {LINE}; font-size: 11px; }}
QStatusBar QLabel {{ color: {FG3}; font-size: 11px; }}

/* buttons */
QPushButton {{ background: {BG3}; color: {FG1}; border: 1px solid {LINE_STRONG}; border-radius: 7px; padding: 5px 12px; min-height: 18px; }}
QPushButton:hover {{ background: {BG4}; }}
QPushButton:pressed {{ background: {LINE_STRONG}; }}
QPushButton:disabled {{ color: {FG3}; background: {BG2}; border-color: {LINE}; }}
QPushButton#primary {{ background: {ACCENT}; color: #ffffff; border: none; font-weight: 600; padding: 6px 18px; }}
QPushButton#primary:hover {{ background: {ACCENT_HOVER}; }}
QPushButton#primary:disabled {{ background: {BG3}; color: {FG3}; }}
QPushButton#ghost {{ background: transparent; border: none; color: {FG2}; padding: 5px 10px; }}
QPushButton#ghost:hover {{ background: {BG3}; color: {FG}; }}
QPushButton#ghost:disabled {{ color: {FG3}; background: transparent; }}
QPushButton#search {{ background: {BG2}; border: 1px solid {LINE}; color: {FG3}; text-align: left; padding: 5px 10px; }}
QPushButton#search:hover {{ border-color: {LINE_STRONG}; color: {FG2}; }}
QPushButton#recent {{ background: transparent; border: none; text-align: left; padding: 6px 8px; border-radius: 7px; }}
QPushButton#recent:hover {{ background: {BG3}; }}

/* inputs */
QLineEdit, QPlainTextEdit {{ background: {BG2}; border: 1px solid {LINE}; border-radius: 7px; padding: 5px 8px;
    selection-background-color: {ACCENT}; selection-color: #ffffff; }}
QLineEdit:focus {{ border-color: {ACCENT}; }}
QPlainTextEdit {{ padding: 6px; border-radius: 8px; }}
QComboBox, QSpinBox, QDoubleSpinBox {{ background: {BG2}; border: 1px solid {LINE}; border-radius: 7px; padding: 3px 8px; min-height: 20px; }}
QComboBox:hover, QSpinBox:hover, QDoubleSpinBox:hover {{ border-color: {LINE_STRONG}; }}
QComboBox:focus, QSpinBox:focus, QDoubleSpinBox:focus {{ border-color: {ACCENT}; }}
QComboBox::drop-down {{ border: none; width: 20px; }}
QComboBox::down-arrow {{ image: url({i['down']}); width: 10px; height: 10px; }}
QComboBox QAbstractItemView {{ background: {BG3}; border: 1px solid {LINE_STRONG}; selection-background-color: {ACCENT}; outline: none; padding: 4px; }}
QSpinBox::up-button, QDoubleSpinBox::up-button, QSpinBox::down-button, QDoubleSpinBox::down-button {{ border: none; width: 16px; background: transparent; }}
QSpinBox::up-arrow, QDoubleSpinBox::up-arrow {{ image: url({i['up']}); width: 10px; height: 10px; }}
QSpinBox::down-arrow, QDoubleSpinBox::down-arrow {{ image: url({i['down']}); width: 10px; height: 10px; }}
QCheckBox {{ spacing: 7px; color: {FG1}; }}
QCheckBox::indicator {{ width: 16px; height: 16px; border-radius: 5px; border: 1px solid {LINE_STRONG}; background: {BG2}; }}
QCheckBox::indicator:hover {{ border-color: {FG3}; }}
QCheckBox::indicator:checked {{ background: {ACCENT}; border-color: {ACCENT}; image: url({i['check']}); }}
QCheckBox:disabled {{ color: {FG3}; }}

/* lists, trees, tables */
QTreeView, QListView, QTableView {{ background: {BG2}; alternate-background-color: {BG2}; border: 1px solid {LINE};
    border-radius: 8px; selection-background-color: {ACCENT}; selection-color: #ffffff; outline: none; }}
QTreeView::item, QListView::item {{ padding: 3px 2px; border: none; }}
QTreeView::item:hover, QListView::item:hover {{ background: {BG3}; }}
QTreeView::item:selected, QListView::item:selected {{ background: {ACCENT}; color: #ffffff; }}
QTableView {{ gridline-color: {LINE}; }}
QTableView::item {{ padding: 2px 4px; }}
QTableView::item:selected {{ background: {ACCENT}; color: #ffffff; }}
QTableView QComboBox {{ padding: 0px 4px; border-radius: 5px; min-height: 0px; background: {BG3}; border: none; }}
QTreeView::branch:has-children:closed {{ image: url({i['branch-closed']}); }}
QTreeView::branch:has-children:open {{ image: url({i['branch-open']}); }}
QTreeWidget#browser {{ background: transparent; border: none; }}
QTreeWidget#browser::item {{ padding: 2px 2px; border-radius: 5px; }}
QListWidget#checks {{ background: transparent; border: none; }}
QListWidget#checks::item {{ padding: 5px 6px; border-radius: 6px; }}
QListWidget#checks::item:selected {{ background: {BG3}; color: {FG1}; }}
QHeaderView {{ background: transparent; }}
QHeaderView::section {{ background: {BG1}; color: {FG2}; border: none; border-bottom: 1px solid {LINE};
    padding: 4px 6px; font-size: 11px; font-weight: 600; }}
QTableCornerButton::section {{ background: {BG1}; border: none; }}

/* group boxes as quiet cards */
QGroupBox {{ background: {BG1}; border: 1px solid {LINE}; border-radius: 10px; margin-top: 18px; padding: 10px 8px 8px 8px;
    font-weight: 600; color: {FG2}; }}
QGroupBox::title {{ subcontrol-origin: margin; left: 4px; padding: 0 2px; color: {FG2}; font-size: 11px; }}

/* document tabs: quiet, with an accent underline */
QTabBar#doctabs {{ background: {BG1}; border-bottom: 1px solid {LINE}; }}
QTabBar#doctabs::tab {{ background: transparent; color: {FG2}; padding: 8px 10px 8px 12px; border: none;
    border-bottom: 2px solid transparent; margin-right: 1px; }}
QTabBar#doctabs::tab:hover {{ color: {FG}; background: {BG2}; }}
QTabBar#doctabs::tab:selected {{ color: {FG}; background: {BG}; border-bottom: 2px solid {ACCENT}; }}
QTabBar::close-button {{ image: url({i['close']}); subcontrol-position: right; margin-left: 4px; }}
QTabBar::close-button:hover {{ image: url({i['close-hover']}); }}

/* pane tabs: a segmented control */
QTabWidget#segmented::pane {{ border: none; top: 6px; }}
QTabWidget#segmented > QTabBar {{ qproperty-drawBase: 0; }}
QTabWidget#segmented > QTabBar::tab {{ background: {BG3}; color: {FG2}; border: none; padding: 5px 14px; margin: 0;
    font-weight: 500; }}
QTabWidget#segmented > QTabBar::tab:first {{ border-top-left-radius: 8px; border-bottom-left-radius: 8px; }}
QTabWidget#segmented > QTabBar::tab:last {{ border-top-right-radius: 8px; border-bottom-right-radius: 8px; }}
QTabWidget#segmented > QTabBar::tab:hover {{ color: {FG}; }}
QTabWidget#segmented > QTabBar::tab:selected {{ background: {BG4}; color: {FG}; }}
QTabWidget#segmented > QTabBar::tab:disabled {{ color: {FG3}; }}

/* the stage: header, view switch, views */
QWidget#centre, QWidget#stage, QStackedWidget#views {{ background: {BG}; }}
QFrame#stageHeader, QFrame#viewSwitch {{ background: {BG}; }}
QPushButton#segment {{ background: {BG2}; color: {FG2}; border: 1px solid {LINE}; border-radius: 0; padding: 5px 12px;
    font-weight: 500; }}
QPushButton#segment:first {{ border-top-left-radius: 8px; border-bottom-left-radius: 8px; }}
QPushButton#segment:hover {{ color: {FG}; background: {BG3}; }}
QPushButton#segment:checked {{ background: {BG4}; color: {FG}; border-color: {LINE_STRONG}; }}
QPushButton#segment:disabled {{ color: {FG3}; background: {BG}; }}
QPushButton#segment[level="error"] {{ color: {DANGER}; }}

/* graph toolbar and overlays */
QPushButton#seg, QPushButton#toggle, QPushButton#chip {{ background: {BG2}; color: {FG2}; border: 1px solid {LINE};
    border-radius: 13px; padding: 3px 11px; min-height: 18px; font-size: 12px; }}
QPushButton#seg:hover, QPushButton#toggle:hover, QPushButton#chip:hover {{ color: {FG}; border-color: {LINE_STRONG}; }}
QPushButton#seg:checked, QPushButton#toggle:checked {{ background: {BG4}; color: {FG}; border-color: {LINE_STRONG}; }}
QPushButton#chip:checked {{ background: {ACCENT_SOFT}; color: {FG}; border-color: {ACCENT}; }}
QLabel#overlay {{ background: rgba(28, 28, 30, 0.86); color: {FG2}; border: 1px solid {LINE}; border-radius: 9px;
    padding: 5px 10px; font-size: 11px; }}
QWidget#overlayBox {{ background: rgba(28, 28, 30, 0.86); border: 1px solid {LINE}; border-radius: 10px; }}
QPushButton#link {{ background: transparent; border: none; color: {ACCENT_HOVER}; padding: 4px 8px; font-weight: 600; }}
QPushButton#link:hover {{ background: {BG3}; }}

/* inspector */
QWidget#inspector, QWidget#inspectorBody {{ background: {BG1}; }}
QLabel#inspectorTitle {{ font-size: 15px; font-weight: 600; color: {FG}; }}
QLabel#inspectorSection {{ font-size: 12px; font-weight: 600; color: {FG2}; }}
QLabel#mono {{ font-family: "Cascadia Mono", Consolas, monospace; font-size: 11px; color: {FG3}; }}
QListWidget#rows {{ background: {BG2}; border: 1px solid {LINE}; border-radius: 10px; padding: 2px; }}

/* scene tree: Houdini icons, connector lines */
QTreeWidget#scene {{ background: {BG1}; alternate-background-color: {SCENE_ROW_ALT}; border: 1px solid {LINE};
                     border-radius: 10px; padding: 4px; }}
QTreeWidget#scene QHeaderView::section {{ background: {BG1}; color: {FG3}; padding: 2px 6px; border: none;
                                          border-bottom: 1px solid {LINE}; border-right: 1px solid {LINE}; }}
QTreeWidget#scene::item {{ padding: 0px 2px; border-radius: 0; }}
QTreeWidget#scene::branch:has-siblings:!adjoins-item {{ border-image: url({i['vline']}) 0; }}
QTreeWidget#scene::branch:has-siblings:adjoins-item {{ border-image: url({i['branch-more']}) 0; }}
QTreeWidget#scene::branch:!has-children:!has-siblings:adjoins-item {{ border-image: url({i['branch-end']}) 0; }}
QTreeWidget#scene::branch:has-children:!has-siblings:closed,
QTreeWidget#scene::branch:closed:has-children:has-siblings {{ border-image: none; image: url({i['branch-closed']}); }}
QTreeWidget#scene::branch:open:has-children:!has-siblings,
QTreeWidget#scene::branch:open:has-children:has-siblings {{ border-image: none; image: url({i['branch-open']}); }}

/* scroll bars: thin, no arrows */
QScrollBar:vertical {{ background: transparent; width: 10px; margin: 2px; }}
QScrollBar:horizontal {{ background: transparent; height: 10px; margin: 2px; }}
QScrollBar::handle {{ background: {BG4}; border-radius: 3px; min-height: 24px; min-width: 24px; }}
QScrollBar::handle:hover {{ background: {FG3}; }}
QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}

QMenu {{ background: {BG3}; border: 1px solid {LINE_STRONG}; border-radius: 8px; padding: 4px; }}
QMenu::item {{ padding: 5px 18px 5px 12px; border-radius: 5px; }}
QMenu::item:selected {{ background: {ACCENT}; color: #ffffff; }}
QMenu::separator {{ height: 1px; background: {LINE_STRONG}; margin: 4px 6px; }}
QProgressBar {{ background: {BG3}; border: none; border-radius: 3px; height: 6px; text-align: center; color: transparent; }}
QProgressBar::chunk {{ background: {ACCENT}; border-radius: 3px; }}

/* the viewport's header and navigation buttons, after Blender's */
QFrame#vpHeader {{ background: {BG1}; border: none; border-bottom: 1px solid {LINE}; }}
QToolButton#vp {{ background: transparent; border: none; border-radius: 5px; padding: 3px 6px; color: {FG1}; }}
QToolButton#vp:hover {{ background: {BG3}; color: {FG}; }}
QToolButton#vp:checked, QToolButton#vp:pressed {{ background: {BG4}; color: {FG}; }}
QToolButton#vp:disabled {{ color: {FG3}; }}
QToolButton#vp[popup="true"] {{ padding-right: 17px; }}
QToolButton#vp::menu-indicator {{ image: url({i["down"]}); subcontrol-origin: padding; subcontrol-position: right center;
    right: 5px; width: 9px; height: 9px; }}
QToolButton#vpArrow {{ background: transparent; border: none; border-radius: 4px; padding: 3px 2px; }}
QToolButton#vpArrow:hover {{ background: {BG3}; }}
QToolButton#vpArrow::menu-indicator {{ image: url({i["down"]}); subcontrol-position: center; width: 9px; height: 9px; }}
QFrame#vpGroup {{ background: {BG2}; border: 1px solid {LINE}; border-radius: 6px; }}
QFrame#vpGroup QToolButton#vp {{ border-radius: 4px; padding: 3px 5px; }}
QFrame#vpGroup QToolButton#vp:checked {{ background: {ACCENT_SOFT}; }}
QToolButton#gizmo {{ background: rgba(28, 28, 30, 190); border: none; border-radius: 15px; }}
QToolButton#gizmo:hover {{ background: rgba(72, 72, 76, 220); }}
QToolButton#gizmo:checked {{ background: {ACCENT_SOFT}; }}
QSpinBox#vpFrame {{ min-width: 56px; padding: 2px 4px; }}

/* the timeline under the viewport */
QFrame#timeline {{ background: {BG1}; border: none; border-top: 1px solid {LINE}; }}
QFrame#timeline QSpinBox {{ min-width: 50px; max-width: 50px; padding: 2px 2px; }}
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
    f.setPixelSize(13)
    f.setHintingPreference(QFont.PreferNoHinting)
    app.setFont(f)
    app.setStyleSheet(stylesheet())
    app.setProperty("mz_theme", True)


# ---------------------------------------------------------------------------------------- widgets
def section(text):
    """A small uppercase label over a group of controls."""
    return QLabel(text.upper(), objectName="section")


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
