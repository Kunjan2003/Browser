"""Interface parts: tabs above the toolbar, drawn icons and short messages."""
from pathlib import Path

from PySide6.QtCore import QByteArray, QEvent, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QIcon, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import QLabel, QStackedWidget, QTabBar

SHAPES = {
    "back": "M19 12H5M11 6l-6 6 6 6", "forward": "M5 12h14M13 6l6 6-6 6", "reload": "M20 11a8 8 0 1 0-2.3 6.3M20 4v7h-7",
    "stop": "M6 6l12 12M18 6L6 18", "home": "M4 11l8-7 8 7M6 10v10h12V10M10 20v-6h4v6", "plus": "M12 5v14M5 12h14",
    "menu": "M12 5h.01M12 12h.01M12 19h.01", "bookmarks": "M6 4h12v17l-6-4-6 4z", "lock": "M6 11h12v9H6zM8.5 11V8a3.5 3.5 0 0 1 7 0v3",
    "warning": "M12 4l9 16H3zM12 10v4M12 17h.01", "search": "M11 4a7 7 0 1 0 0 14 7 7 0 0 0 0-14zM16 16l5 5", "ai": "M12 3l2 6 6 2-6 2-2 6-2-6-6-2 6-2zM19 16v5M16.5 18.500h5",
    "play": "M8 5l11 7-11 7z", "pause": "M8 5v14M16 5v14", "sound": "M4 9v6h4l5 4V5L8 9zM16.500 8.500a5 5 0 0 1 0 7M19 6a9 9 0 0 1 0 12",
    "mute": "M4 9v6h4l5 4V5L8 9zM17 9l5 6M22 9l-5 6", "full": "M4 9V4h5M15 4h5v5M20 15v5h-5M9 20H4v-5", "video": "M3 5h18v14H3zM10 9l5 3-5 3z",
    "split": "M4 5h16v14H4zM12 5v14", "download": "M12 4v11M7 11l5 5 5-5M5 20h14",
}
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
