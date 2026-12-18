"""The Source view: a layer as text, highlighted, with its asset paths as links (as usd-refgraph's Source tab).

For an editor it shows exactly what Save will write; for a .usda on disk, the file as it is; a binary
.usdc is shown converted to text, with a note saying so. Ctrl+click an @asset path@ to open that file.
"""
import os
import re

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor, QFont, QSyntaxHighlighter, QTextCharFormat, QTextCursor
from PySide6.QtWidgets import QApplication, QHBoxLayout, QLabel, QPlainTextEdit, QPushButton, QVBoxLayout, QWidget

import theme

ASSET = re.compile(r"@([^@]+)@")


def _fmt(colour, bold=False, italic=False, underline=False):
    f = QTextCharFormat()
    f.setForeground(QColor(colour))
    if bold:
        f.setFontWeight(QFont.DemiBold)
    f.setFontItalic(italic)
    f.setFontUnderline(underline)
    return f


class UsdaHighlighter(QSyntaxHighlighter):
    RULES = [
        (re.compile(r"\b(def|over|class)\b"), _fmt("#ff7ab2", bold=True)),
        (re.compile(r"\b(prepend|append|add|delete|reorder|uniform|custom)\b"), _fmt("#ff7ab2")),
        (re.compile(r"\b(subLayers|references|payload|payloads|inherits|specializes|variantSets|variants|"
                    r"variantSet|instanceable|kind|active|defaultPrim)\b"), _fmt("#dabaff", bold=True)),
        (re.compile(r"\b(rel|token|string|asset|float|double|int|bool|half|float3|double3|point3f|normal3f|"
                    r"color3f|texCoord2f|matrix4d|quatf|vector3f|int\[\]|float\[\]|token\[\]|"
                    r"[A-Za-z]+[23]?[fdh]?\[\])\b"), _fmt("#5dd8ff")),
        (re.compile(r"-?\b\d+(\.\d+)?([eE][-+]?\d+)?\b"), _fmt("#d0bf69")),
        (re.compile(r"\"[^\"]*\""), _fmt("#fc6a5d")),
        (re.compile(r"<[^>\s]*>"), _fmt("#67b7a4")),
        (re.compile(r"@[^@]*@"), _fmt(theme.ACCENT_HOVER, underline=True)),
        (re.compile(r"#.*$"), _fmt("#7f8c98", italic=True)),
    ]

    def highlightBlock(self, text):
        for rx, fmt in self.RULES:
            for m in rx.finditer(text):
                self.setFormat(m.start(), m.end() - m.start(), fmt)


class Editor(QPlainTextEdit):
    def __init__(self, owner):
        super().__init__()
        self.owner = owner
        self.setReadOnly(True)
        self.setMouseTracking(True)

    def asset_at(self, pos):
        c = self.cursorForPosition(pos)
        line = c.block().text()
        col = c.positionInBlock()
        for m in ASSET.finditer(line):
            if m.start() <= col <= m.end():
                return m.group(1)
        return None

    def mouseMoveEvent(self, ev):
        over = self.asset_at(ev.position().toPoint()) and ev.modifiers() & Qt.ControlModifier
        self.viewport().setCursor(Qt.PointingHandCursor if over else Qt.IBeamCursor)
        super().mouseMoveEvent(ev)

    def mousePressEvent(self, ev):
        if ev.modifiers() & Qt.ControlModifier:
            a = self.asset_at(ev.position().toPoint())
            if a:
                self.owner.follow(a)
                return
        super().mousePressEvent(ev)


class SourceView(QWidget):
    """openRequested(path) when an asset path is Ctrl+clicked."""

    openRequested = Signal(str)

    def __init__(self):
        super().__init__()
        self.path = None
        v = QVBoxLayout(self)
        v.setContentsMargins(12, 8, 12, 8)
        v.setSpacing(6)
        bar = QHBoxLayout()
        self.note = QLabel("", objectName="hint")
        bar.addWidget(self.note, 1)
        self.wrap = QPushButton("Wrap", objectName="toggle")
        self.wrap.setCheckable(True)
        self.wrap.toggled.connect(lambda on: self.text.setLineWrapMode(QPlainTextEdit.WidgetWidth if on else QPlainTextEdit.NoWrap))
        copy = QPushButton("Copy", objectName="ghost")
        copy.clicked.connect(lambda: QApplication.clipboard().setText(self.text.toPlainText()))
        bar.addWidget(self.wrap)
        bar.addWidget(copy)
        v.addLayout(bar)
        self.text = Editor(self)
        self.text.setFont(theme.mono_font(12))
        self.text.setLineWrapMode(QPlainTextEdit.NoWrap)
        self.highlighter = UsdaHighlighter(self.text.document())
        self.text.setToolTip("Ctrl+click an @asset path@ to open it")
        v.addWidget(self.text, 1)

    def set_text(self, path, text, note=""):
        same = self.path == path
        bar = self.text.verticalScrollBar().value() if same else 0
        self.path = path
        self.text.setPlainText(text)
        self.text.verticalScrollBar().setValue(bar)
        self.note.setText(note)
        self.note.setVisible(bool(note))
        if not same:
            self.text.moveCursor(QTextCursor.Start)

    def follow(self, written):
        if not self.path:
            return
        target = written if os.path.isabs(written) else os.path.normpath(os.path.join(os.path.dirname(self.path), written))
        self.openRequested.emit(target)
