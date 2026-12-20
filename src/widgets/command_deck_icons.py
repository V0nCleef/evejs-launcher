"""Deep Signal command deck glyphs at a common stroke weight and grid."""
from math import pi, sin, cos

from PyQt6.QtCore import QPointF, QRectF, Qt
from PyQt6.QtGui import QColor, QIcon, QPainter, QPainterPath, QPen, QPixmap, QPolygonF


def _draw(painter, name):
    def line(*points):
        painter.drawPolyline(QPolygonF([QPointF(x, y) for x, y in points]))

    def circle(x, y, radius):
        painter.drawEllipse(QPointF(x, y), radius, radius)

    def arc(x, y, width, height, start, sweep):
        painter.drawArc(QRectF(x, y, width, height), int(start * 16), int(sweep * 16))

    if name == "home":
        line((3, 11), (12, 3), (21, 11), (19, 11), (19, 21), (5, 21), (5, 11))
        line((10, 21), (10, 14), (14, 14), (14, 21))
    elif name == "characters":
        for x, dx in ((4, 1), (20, -1)):
            for y, dy in ((4, 1), (20, -1)):
                line((x + 4 * dx, y), (x, y), (x, y + 4 * dy))
        painter.drawPoint(QPointF(9, 10))
        painter.drawPoint(QPointF(15, 10))
        arc(8.5, 9, 7, 7, 210, 120)
    elif name == "living_universe":
        painter.save()
        painter.translate(12, 12)
        painter.rotate(-42)
        arc(-10, -5.5, 20, 11, 22, 303)
        circle(9.6, -1, 1.6)
        painter.restore()
        circle(12, 12, 2.2)
        arc(5, 5, 14, 14, 60, 64)
        arc(5, 5, 14, 14, 235, 47)
    elif name == "save_migration":
        line((9, 20), (3.5, 20), (2.5, 19), (2.5, 5.5), (3.5, 4.5),
             (8.5, 4.5), (11, 7.5), (20, 7.5), (21.5, 9), (21.5, 11))
        arc(11, 11.5, 9, 8, 8, 154)
        line((18, 12.8), (20, 15), (22, 13))
        arc(11, 14, 9, 8, 188, 154)
        line((13, 20.7), (11, 18.5), (9, 20.5))
    elif name == "mods":
        for x, y in ((12, 7), (7, 16), (17, 16)):
            points = [(x + 4.2 * cos(pi / 6 + i * pi / 3),
                       y + 4.2 * sin(pi / 6 + i * pi / 3)) for i in range(6)]
            line(*points, points[0])
            line(points[0], (x, y), points[2])
            line((x, y), points[4])
    elif name == "tools":
        tool = QPainterPath(QPointF(14, 3.2))
        tool.cubicTo(11.1, 4.2, 10.4, 7.6, 11.5, 10)
        tool.lineTo(3.4, 18.2)
        tool.cubicTo(1.7, 20, 4, 22.4, 5.8, 20.7)
        tool.lineTo(14, 12.5)
        tool.cubicTo(17.1, 14, 20.8, 11.4, 20.7, 7.9)
        tool.lineTo(17.4, 9.3)
        tool.lineTo(14.7, 6.4)
        tool.lineTo(15.9, 3)
        tool.closeSubpath()
        painter.drawPath(tool)
    elif name == "settings":
        for y, x in ((6, 9), (12, 16), (18, 7)):
            line((3, y), (x - 2, y))
            line((x + 2, y), (21, y))
            line((x - 2, y - 2), (x + 2, y - 2), (x + 2, y + 2),
                 (x - 2, y + 2), (x - 2, y - 2))


def command_icon(name):
    icon = QIcon()
    for state, color in ((QIcon.State.Off, "#B7C9D6"), (QIcon.State.On, "#0BD2E8")):
        for density in (1, 2):
            pixmap = QPixmap(24 * density, 24 * density)
            pixmap.fill(Qt.GlobalColor.transparent)
            pixmap.setDevicePixelRatio(density)
            painter = QPainter(pixmap)
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            pen = QPen(QColor(color), 1.6, cap=Qt.PenCapStyle.RoundCap, join=Qt.PenJoinStyle.RoundJoin)
            painter.setPen(pen)
            _draw(painter, name)
            painter.end()
            icon.addPixmap(pixmap, QIcon.Mode.Normal, state)
    return icon
