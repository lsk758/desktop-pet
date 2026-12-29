# -*- coding: utf-8 -*-
"""对话气泡：跟随桌宠头顶显示短句，自动消失，不抢焦点、不拦截鼠标。"""
from __future__ import annotations

from PySide6.QtCore import QPointF, QRect, QRectF, Qt, QTimer
from PySide6.QtGui import (
    QColor,
    QFont,
    QFontMetrics,
    QGuiApplication,
    QPainter,
    QPainterPath,
    QPen,
    QPolygonF,
)
from PySide6.QtWidgets import QWidget


class SpeechBubble(QWidget):
    TAIL = 9          # 底部小尖角高度
    PAD_X = 15
    PAD_Y = 10
    RADIUS = 14
    MAX_TEXT_W = 220

    def __init__(self) -> None:
        super().__init__(
            None,
            Qt.FramelessWindowHint
            | Qt.Tool
            | Qt.WindowStaysOnTopHint
            | Qt.WindowDoesNotAcceptFocus
            | Qt.WindowTransparentForInput,
        )
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WA_ShowWithoutActivating, True)
        self.setAttribute(Qt.WA_TransparentForMouseEvents, True)

        self._text = ""
        self._anchor = QRect()
        self._font = QFont("Microsoft YaHei UI", 10)
        self._hide_timer = QTimer(self)
        self._hide_timer.setSingleShot(True)
        self._hide_timer.timeout.connect(self.hide_now)

    # ------------------------------------------------------------------ API
    def say(self, text: str, duration_ms: int, anchor: QRect) -> None:
        """在 anchor（桌宠窗口矩形）上方显示 text，duration_ms 后自动隐藏。"""
        self._text = text
        metrics = QFontMetrics(self._font)
        bounds = metrics.boundingRect(
            QRect(0, 0, self.MAX_TEXT_W, 2000), Qt.TextWordWrap | Qt.AlignCenter, text
        )
        text_w = min(self.MAX_TEXT_W, max(bounds.width(), 24))
        text_h = bounds.height()
        w = text_w + self.PAD_X * 2
        h = text_h + self.PAD_Y * 2 + self.TAIL
        self.resize(int(w), int(h))
        self.follow(anchor)
        self.update()
        self.show()
        self.raise_()
        self._hide_timer.start(max(1200, int(duration_ms)))

    def follow(self, anchor: QRect) -> None:
        """跟随桌宠矩形重新定位（气泡在头顶，超出屏幕上沿时改到下方）。"""
        self._anchor = QRect(anchor)
        screen = QGuiApplication.screenAt(anchor.center()) or QGuiApplication.primaryScreen()
        geo = screen.availableGeometry()
        x = anchor.center().x() - self.width() // 2
        x = max(geo.left() + 4, min(geo.right() - self.width() - 4, x))
        y = anchor.top() - self.height() + 2
        if y < geo.top() + 4:
            y = anchor.bottom() - 2
        self.move(int(x), int(y))

    def hide_now(self) -> None:
        self._hide_timer.stop()
        self.hide()

    # ---------------------------------------------------------------- paint
    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing, True)

        w, h = self.width(), self.height()
        body_h = h - self.TAIL

        body = QPainterPath()
        body.addRoundedRect(QRectF(1.5, 1.5, w - 3, body_h - 2.5), self.RADIUS, self.RADIUS)

        cx = w / 2
        tail = QPolygonF(
            [
                QPointF(cx - 8, body_h - 4),
                QPointF(cx + 8, body_h - 4),
                QPointF(cx, h - 1.5),
            ]
        )
        tail_path = QPainterPath()
        tail_path.addPolygon(tail)
        tail_path.closeSubpath()
        shape = body.united(tail_path)

        painter.setPen(QPen(QColor("#5E86A6"), 2))
        painter.setBrush(QColor(252, 253, 255, 250))
        painter.drawPath(shape)

        painter.setPen(QColor("#2B3A4A"))
        painter.setFont(self._font)
        text_rect = QRect(
            self.PAD_X,
            self.PAD_Y,
            w - self.PAD_X * 2,
            h - self.TAIL - self.PAD_Y * 2,
        )
        painter.drawText(text_rect, int(Qt.AlignCenter | Qt.TextWordWrap), self._text)
        painter.end()