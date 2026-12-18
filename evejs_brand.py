"""The original EveJS application artwork and launcher wordmark."""
from pathlib import Path
from PyQt6.QtGui import QIcon, QPen, QColor, QPainter


def install(app):
    from window_controls import install as install_frames
    install_frames(app)
    app.setWindowIcon(QIcon(str(Path(__file__).resolve().parent / "assets/logo.png")))


def paint_wordmark(p, x, middle, accent, scale=1):
    p.save()
    try:
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.translate(float(x), float(middle))
        p.scale(scale, scale)
        p.translate(-4, -19)
        p.setPen(QPen(QColor("#edf6ff"), 2.3))
        for left in (4,46):
            for y in (13,19,25):
                p.drawLine(left,y,left+16,y)
        p.drawLine(24,13,32,25)
        p.drawLine(32,25,40,13)
        p.setPen(QPen(QColor(accent), 2.3))
        for segment in [(68,13,81,13),(81,13,81,25),(81,25,68,25),(88,13,102,13),
                        (88,13,88,19),(88,19,102,19),(102,19,102,25),(88,25,102,25)]:
            p.drawLine(*segment)
    finally:
        p.restore()
