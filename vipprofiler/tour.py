"""Short tour for the first start. It darkens the window and shows one part after the other."""
from PySide6.QtCore import QEvent, QPoint, QRect, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from . import theme as T


class Tour(QWidget):
    finished = Signal()

    def __init__(self, window, steps):
        """steps: list of (function returning the widgets to show, title, text)."""
        super().__init__(window)
        self.win, self.steps, self.k = window, steps, 0
        self.hole = QRect()
        self.setFocusPolicy(Qt.StrongFocus)
        self.card = QFrame(self)
        T.paint_bg(self.card, T.BG3, f"border: 1px solid {T.ACCENT}; border-radius: 6px;")
        self.card.setFixedWidth(340)
        v = QVBoxLayout(self.card)
        v.setContentsMargins(18, 14, 14, 12)
        v.setSpacing(6)
        self.title = QLabel()
        self.title.setStyleSheet(f"font-size: 11.5pt; font-weight: 600; color: {T.TEXT_HI};")
        self.text = QLabel()
        self.text.setWordWrap(True)
        self.text.setStyleSheet(f"font-size: 9.5pt; color: {T.TEXT};")
        v.addWidget(self.title)
        v.addWidget(self.text)
        v.addSpacing(6)
        h = QHBoxLayout()
        self.count = QLabel()
        self.count.setStyleSheet(f"color: {T.MUTED};")
        h.addWidget(self.count)
        h.addStretch()
        self.skip = QPushButton("Skip")
        self.back = QPushButton("Back")
        self.next = QPushButton("Next")
        self.next.setStyleSheet(f"QPushButton {{ background: {T.ACCENT}; border-color: {T.ACCENT}; color: white; }}"
                                f"QPushButton:hover {{ background: {T.ACCENT_HI}; }}")
        for b, fn in ((self.skip, self.end), (self.back, lambda: self.go(self.k - 1)),
                      (self.next, lambda: self.go(self.k + 1))):
            b.setCursor(Qt.PointingHandCursor)
            b.setFocusPolicy(Qt.NoFocus)
            b.clicked.connect(fn)
            h.addWidget(b)
        v.addLayout(h)
        window.installEventFilter(self)
        self.setGeometry(window.rect())
        self.show()
        self.raise_()
        self.setFocus()
        self.go(0)

    def go(self, k):
        if k >= len(self.steps):
            self.end()
            return
        self.k = max(0, k)
        fn, title, text = self.steps[self.k]
        self.title.setText(title)
        self.text.setText(text)
        self.count.setText(f"{self.k + 1} / {len(self.steps)}")
        self.back.setVisible(self.k > 0)
        last = self.k == len(self.steps) - 1
        self.skip.setVisible(not last)
        self.next.setText("Done" if last else "Next")
        self.widgets = fn()
        self.place()

    def place(self):
        r = QRect()
        for w in self.widgets:
            r = r.united(QRect(w.mapTo(self.win, QPoint(0, 0)), w.size()))
        self.hole = r.adjusted(-6, -6, 6, 6).intersected(self.rect().adjusted(3, 3, -3, -3))
        self.text.setFixedHeight(self.text.heightForWidth(self.card.width() - 34) + 2)
        self.card.layout().activate()
        self.card.resize(self.card.width(), self.card.sizeHint().height())
        cw, ch, gap = self.card.width(), self.card.height(), 16
        h, area = self.hole, self.rect().adjusted(12, 12, -12, -12)
        if h.right() + gap + cw < area.right():              # right of the part
            x, y = h.right() + gap, h.top()
        elif h.left() - gap - cw > area.left():              # left of it
            x, y = h.left() - gap - cw, h.center().y() - ch // 2
        else:                                                # a big part: inside, centred
            x, y = h.center().x() - cw // 2, h.center().y() - ch // 2
        self.card.move(max(area.left(), min(x, area.right() - cw)), max(area.top(), min(y, area.bottom() - ch)))
        self.update()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        path = QPainterPath()
        path.addRect(QRectF(self.rect()))
        hole = QPainterPath()
        hole.addRoundedRect(QRectF(self.hole), 6, 6)
        p.fillPath(path.subtracted(hole), QColor(0, 0, 0, 165))
        p.setPen(QPen(QColor(T.ACCENT), 1.5))
        p.setBrush(Qt.NoBrush)
        p.drawRoundedRect(QRectF(self.hole), 6, 6)

    def mousePressEvent(self, e):
        e.accept()                       # the window below does not react during the tour

    def wheelEvent(self, e):
        e.accept()

    def event(self, e):
        if e.type() == QEvent.ShortcutOverride:      # Esc, arrows… belong to the tour, not to the window
            e.accept()
            return True
        return super().event(e)

    def keyPressEvent(self, e):
        if e.key() == Qt.Key_Escape:
            self.end()
        elif e.key() in (Qt.Key_Return, Qt.Key_Enter, Qt.Key_Right, Qt.Key_Space):
            self.go(self.k + 1)
        elif e.key() == Qt.Key_Left:
            self.go(self.k - 1)
        e.accept()

    def eventFilter(self, obj, ev):
        if ev.type() == QEvent.Resize and obj is self.win:
            self.setGeometry(self.win.rect())
            self.place()
        return False

    def end(self):
        self.win.removeEventFilter(self)
        self.hide()
        self.finished.emit()
        self.deleteLater()
