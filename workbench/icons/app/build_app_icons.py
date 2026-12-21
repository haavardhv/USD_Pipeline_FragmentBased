"""Draws the app icons: the Myreze logo standing on a stack of USD layers. The workbench is indigo; the
render queue is amber with a play badge. The layers are our own drawing, not the OpenUSD logo (its licence
gives no right to the trademarks).

Each app gets an .svg (the full drawing) and an .ico (16 to 256 px). Up to 32 px the .ico uses a simpler
drawing with one layer and a bigger logo, so it stays readable in the title bar.

    python build_app_icons.py        with the workbench's Python; rewrites the files beside it
"""
import os
import struct

from PySide6.QtCore import QBuffer, QByteArray, QIODevice, QRectF, Qt
from PySide6.QtGui import QGuiApplication, QImage, QPainter
from PySide6.QtSvg import QSvgRenderer

HERE = os.path.dirname(os.path.abspath(__file__))
TILE, WHITE = "#1b1c24", "#ffffff"
APPS = {"workbench": ("#7f8bff", "#4a55b8", False),      # top layer, bottom layer, play badge
        "render_queue": ("#ffae3b", "#b8621a", True)}
SIZES = (16, 20, 24, 32, 40, 48, 64, 128, 256)
SIMPLE_UP_TO = 32
# The Myreze logo, from MyrezeLogo3DReady_Black.svg: 978 units wide, centred on 512, 511
LOGO = (
    "M989.01,478.72L769.07,223.08c-9.26-10.58-22.48-16.31-36.14-16.31h-116.8 c-10.14,0-18.95,6.17-22.48,15.87"
    "l-72.73,189.97c-1.32,4.41-5.29,6.61-8.82,6.61c-3.53,0-7.49-2.2-9.26-6.61l-72.28-189.97 c-3.53-9.7-12.34-"
    "15.87-22.48-15.87H290.84c-14.1,0-26.89,5.73-36.14,16.31L35.2,478.28c-15.43,17.63-18.07,48.48,7.49,67 L32"
    "3.9,750.23c3.97,3.09,10.58,2.2,13.22-2.2c14.1-21.6,8.82-42.31-1.32-55.1c0-0.44-121.21-163.96-121.21-163."
    "96 c-8.82-10.58-8.82-26.45,0.44-37.02l66.11-74.49c9.7-11.46,26.45-7.49,30.85,5.29l149.86,379.49c3.09,9.2"
    "6,11.9,14.99,21.6,14.99 h29.09l29.97-0.44c9.7,0,18.07-6.17,21.6-14.99l149.86-379.05c4.85-13.22,21.6-16.3"
    "1,30.85-5.29l65.67,74.05 c9.26,10.58,9.26,26.45,0.44,37.02L689.73,692.49c-10.14,12.78-15.87,33.5-1.76,55"
    ".54c3.09,4.41,9.26,5.29,13.22,2.2L982.4,545.28 C997.82,533.38,1010.61,505.17,989.01,478.72z")


def logo(cx, cy, width, fill, outline=0):
    s = width / 978
    line = f' stroke="{fill}" stroke-width="{outline / s:.1f}" stroke-linejoin="round"' if outline else ""
    return (f'<path transform="translate({cx} {cy}) scale({s:.5f}) translate(-512 -511)" d="{LOGO}" '
            f'fill="{fill}"{line}/>')


def layer(cy, fill, half_w, half_h, gap):
    return (f'<path d="M128 {cy - half_h}L{128 + half_w} {cy}L128 {cy + half_h}L{128 - half_w} {cy}Z" '
            f'fill="{fill}" stroke="{TILE}" stroke-width="{gap}" stroke-linejoin="round"/>')


def badge(cx, cy, r):
    left, right, half = cx - r * .32, cx + r * .55, r * .5
    return (f'<circle cx="{cx}" cy="{cy}" r="{r + 9}" fill="{TILE}"/>'
            f'<circle cx="{cx}" cy="{cy}" r="{r}" fill="{WHITE}"/>'
            f'<path d="M{left:.1f} {cy - half:.1f}L{right:.1f} {cy}L{left:.1f} {cy + half:.1f}Z" fill="{TILE}"/>')


def draw(top, bottom, play, simple):
    if simple:
        body = layer(176, top, 112, 56, 14) + logo(128, 92, 200, TILE, 22) + logo(128, 92, 200, WHITE)
    else:
        body = (layer(184, bottom, 104, 50, 9) + layer(152, top, 104, 50, 9)
                + logo(128, 92, 164, TILE, 18) + logo(128, 92, 164, WHITE))
    if play:
        body += badge(200, 200, 46 if simple else 34)
    return ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 256 256">'
            f'<rect x="4" y="4" width="248" height="248" rx="54" fill="{TILE}"/>{body}</svg>\n')


def png(svg, size):
    im = QImage(size, size, QImage.Format_ARGB32_Premultiplied)
    im.fill(Qt.transparent)
    p = QPainter(im)
    p.setRenderHint(QPainter.Antialiasing)
    QSvgRenderer(QByteArray(svg.encode())).render(p, QRectF(0, 0, size, size))
    p.end()
    buf = QBuffer()
    buf.open(QIODevice.WriteOnly)
    im.save(buf, "PNG")
    return bytes(buf.data())


def ico(images):
    """An .ico holding PNG images: [(size, data)]."""
    head, at = struct.pack("<HHH", 0, 1, len(images)), 6 + 16 * len(images)
    for size, data in images:
        head += struct.pack("<BBBBHHII", size % 256, size % 256, 0, 0, 1, 32, len(data), at)
        at += len(data)
    return head + b"".join(data for _, data in images)


def main():
    app = QGuiApplication.instance() or QGuiApplication([])  # noqa: F841
    for name, look in APPS.items():
        full, simple = draw(*look, False), draw(*look, True)
        with open(os.path.join(HERE, name + ".svg"), "w", encoding="utf-8", newline="\n") as f:
            f.write(full)
        with open(os.path.join(HERE, name + ".ico"), "wb") as f:
            f.write(ico([(s, png(simple if s <= SIMPLE_UP_TO else full, s)) for s in SIZES]))
        print("wrote", name)


if __name__ == "__main__":
    main()
