"""Interface parts: tabs above the toolbar, drawn icons and short messages."""
import json
from pathlib import Path

from PySide6.QtCore import QByteArray, QEvent, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QIcon, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import QLabel, QStackedWidget, QTabBar

SHAPES = json.loads((Path(__file__).resolve().parent / "assets" / "icons.json").read_text("utf-8"))  # shared with the Android app
CLOSE = (Path(__file__).resolve().parent / "assets" / "close.png").as_posix()


def icon(name, colour="#2b3a33"):
    result = QIcon()
    for mode, stroke in ((QIcon.Mode.Normal, colour), (QIcon.Mode.Disabled, "#a9b3ad")):
        width = 3 if name == "menu" else 1.9
        svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="{stroke}" stroke-width="{width}" '
               f'stroke-linecap="round" stroke-linejoin="round"><path d="{SHAPES[name]}"/></svg>')
        picture = QPixmap(60, 60)
        picture.fill(Qt.GlobalColor.transparent)
        painter = QPainter(picture)
        QSvgRenderer(QByteArray(svg.encode())).render(painter)
        painter.end()
        result.addPixmap(picture, mode)
    return result


class TabArea(QStackedWidget):
    """Pages with a separate tab bar, so the bar can sit above the toolbar as it does in other browsers."""
    switched = Signal(int)
    tabCloseRequested = Signal(int)

    def __init__(self):
        super().__init__()
        self.views = []
        self.bar = QTabBar(movable=True, tabsClosable=True, expanding=False, documentMode=True, drawBase=False,
                           elideMode=Qt.TextElideMode.ElideRight, iconSize=QSize(16, 16))
        self.bar.currentChanged.connect(self.show_tab)
        self.bar.tabMoved.connect(lambda start, end: self.views.insert(end, self.views.pop(start)))
        self.bar.tabCloseRequested.connect(self.tabCloseRequested)
        for name in ("setTabText", "setTabIcon", "setTabToolTip", "tabText", "tabIcon", "tabToolTip", "setTabVisible", "isTabVisible"):
            setattr(self, name, getattr(self.bar, name))

    def show_tab(self, index):
        if 0 <= index < len(self.views):
            super().setCurrentWidget(self.views[index])
        self.switched.emit(index)

    def addTab(self, view, title):
        self.views.append(view)
        self.addWidget(view)
        return self.bar.addTab(title)

    def removeTab(self, index):
        view = self.views.pop(index)
        self.bar.removeTab(index)
        self.removeWidget(view)
        if self.views:
            super().setCurrentWidget(self.views[self.bar.currentIndex()])

    def tabBar(self):
        return self.bar

    def count(self):
        return len(self.views)

    def widget(self, index):
        return self.views[index] if 0 <= index < len(self.views) else None

    def indexOf(self, view):
        return self.views.index(view) if view in self.views else -1

    def currentIndex(self):
        return self.bar.currentIndex()

    def currentWidget(self):
        return self.widget(self.bar.currentIndex())

    def setCurrentIndex(self, index):
        self.bar.setCurrentIndex(index)

    def setCurrentWidget(self, view):
        self.bar.setCurrentIndex(self.indexOf(view))


class Toast(QLabel):
    """A short message over the bottom corner of the window, in place of a permanent status bar."""
    def __init__(self, window):
        super().__init__(window, objectName="toast")
        self.setTextFormat(Qt.TextFormat.PlainText)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.timer = QTimer(self, singleShot=True)
        self.timer.timeout.connect(self.hide)
        window.installEventFilter(self)
        self.hide()

    def showMessage(self, text, time=6000):
        self.setText(text)
        self.place()
        self.show()
        self.raise_()
        self.timer.start(time or 6000)

    def currentMessage(self):
        return self.text() if self.timer.isActive() else ""

    def place(self):
        self.adjustSize()
        self.resize(min(self.width(), self.parent().width() - 32), self.height())
        self.move(16, self.parent().height() - self.height() - 16)

    def eventFilter(self, _, event):
        if event.type() == QEvent.Type.Resize:
            self.place()
        return False
