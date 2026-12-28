import sqlite3
import sys

import shiboken6
from pathlib import Path
from urllib.parse import parse_qs

from PySide6.QtCore import (
    QByteArray, QBuffer, QIODevice, QLockFile, QPoint, QSize, QStandardPaths, QStringListModel, Qt, QTimer, QUrl,
)
from PySide6.QtGui import QColor, QDesktopServices, QIcon, QKeySequence, QPixmap, QShortcut
from PySide6.QtWebEngineCore import (
    QWebEnginePage, QWebEnginePermission, QWebEngineProfile, QWebEngineProfileBuilder, QWebEngineSettings,
)
from PySide6.QtWebEngineWidgets import QWebEngineView
from PySide6.QtWidgets import (
    QApplication, QCompleter, QDialog, QDialogButtonBox, QFileDialog, QHBoxLayout, QLabel, QLineEdit,
    QListWidget, QListWidgetItem, QMainWindow, QMenu, QMessageBox, QPlainTextEdit,
    QProgressBar, QPushButton, QSizePolicy, QSplitter, QVBoxLayout, QWidget,
)

from blocker import Blocker
from extras import Extras, build_menus
from dialogs import ClearDialog, DownloadsDialog, HistoryDialog, SettingsDialog
from journal import Journal
from player import VideoHost, self_check
from start import StartPage
from vault import Vault
from widgets import CLOSE, TabArea, Toast, icon
from search import (
    ASSISTANTS, COMPARE, DEFAULT, ENGINES, REFUSED, search_url, site_url, split_keyword,
)

ASSETS = Path(__file__).resolve().parent / "assets"
LOCAL = {name: QUrl.fromLocalFile(str(ASSETS / (name + ".html"))) for name in ("home", "desk", "order")}
HOME = LOCAL["home"]
STYLE = """
QMainWindow, QWidget#shell {background:#f7f9f7}
QWidget {font-family:"Segoe UI",Arial,sans-serif; font-size:14px; color:#1d2a24}
QWidget#strip {background:#dde5e0} QWidget#strip[private="true"] {background:#3d2a5c}
QWidget#bar {background:#f7f9f7;border-bottom:1px solid #dbe2dd} QWidget#bar[private="true"] {background:#ece6f4}
QPushButton {background:#ffffff;border:1px solid #cfd8d2;border-radius:8px;padding:7px 12px}
QPushButton:hover {background:#eaf2ed} QPushButton:pressed {background:#d8e6de} QPushButton:disabled {color:#93a099}
QPushButton#flat {background:transparent;border:0;border-radius:8px;padding:7px 8px} QPushButton#flat:hover {background:#e1eae5}
QPushButton#primary {background:#1f6b4f;color:white;border:0;font-weight:600}
QLineEdit,QPlainTextEdit,QComboBox {background:#ffffff;border:1px solid #cfd8d2;border-radius:8px;padding:7px;selection-background-color:#1f6b4f}
QLineEdit:focus {border:2px solid #1f6b4f;padding:6px}
QLineEdit#address {background:#e9eeeb;border:2px solid transparent;border-radius:18px;padding:7px 10px;font-size:15px}
QLineEdit#address:focus {background:#ffffff;border:2px solid #1f6b4f}
QTabBar {background:transparent}
QTabBar::tab {background:transparent;color:#33423a;padding:8px 8px 8px 10px;margin:6px 1px 0 1px;width:190px;text-align:left;border-top-left-radius:10px;border-top-right-radius:10px}
QTabBar::tab:hover {background:#cfdad4} QTabBar::tab:selected {background:#f7f9f7;color:#14201a}
QTabBar[private="true"]::tab:!selected {color:#e6dcf5} QTabBar[private="true"]::tab:selected {background:#ece6f4}
QTabBar::close-button {image:url("CLOSE");width:14px;height:14px;border-radius:7px;margin-right:4px;subcontrol-position:right} QTabBar::close-button:hover {background:#b9c8c0}
QListWidget {background:#ffffff;border:1px solid #dbe2dd;border-radius:8px}
QListWidget::item {padding:8px;border-radius:6px} QListWidget::item:selected {background:#dcebe3;color:#14201a} QListWidget::item:hover {background:#eef4f0}
QMenu {background:#ffffff;border:1px solid #cfd8d2;padding:6px} QMenu::item {padding:7px 28px 7px 12px;border-radius:6px} QMenu::item:selected {background:#e1ede6;color:#14201a}
QMenu::separator {height:1px;background:#e2e8e4;margin:5px 8px}
QLabel#heading {font:600 20px "Segoe UI"} QLabel#toast {background:#1d2a24;color:#ffffff;border-radius:10px;padding:10px 16px}
QProgressBar#loading {background:transparent;border:0} QProgressBar#loading::chunk {background:#1f6b4f}
QSplitter::handle {background:#dbe2dd} QToolTip {color:#14201a;background:#ffffff;border:1px solid #cfd8d2}
""".replace("CLOSE", CLOSE)


def display_url(url):
    if url.isLocalFile():
        for key, page in LOCAL.items():
            if url.toLocalFile() == page.toLocalFile():
                alias = QUrl("traceleaf://" + key)
                if url.hasQuery():
                    alias.setQuery(url.query())
                if url.hasFragment():
                    alias.setFragment(url.fragment())
                return alias.toString()
    visible = QUrl(url)
    if visible.password():
        visible.setPassword(None)
    return visible.toString()


def address_url(text, template=ENGINES[0][2]):
    """Turn address-bar text into a page URL, a search URL, or None when it is refused."""
    text = text.strip()
    if not text:
        return None
    if text.startswith("traceleaf://"):
        alias = QUrl(text)
        if alias.host() in LOCAL and alias.path() in ("", "/"):
            mapped = QUrl(LOCAL[alias.host()])
            if alias.hasQuery():
                mapped.setQuery(alias.query())
            if alias.hasFragment():
                mapped.setFragment(alias.fragment())
            return mapped
        return None
    url = site_url(text)
    if url is not None:
        return url if url.isValid() and url.host() else None
    if REFUSED.match(text):
        return None
    return search_url(template, text)


class BrowserPage(QWebEnginePage):
    def __init__(self, profile, parent, browser):
        super().__init__(profile, parent)
        self.browser = browser
        self.reader = False  # set just before a reading-mode article is loaded

    def acceptNavigationRequest(self, url, kind, main_frame):
        if url.isLocalFile():
            home = HOME.toLocalFile()
            if main_frame and url.toLocalFile() == home == self.url().toLocalFile() and url.hasQuery():
                # The start page search box. Websites cannot open local files, so they cannot reach this.
                query = parse_qs(url.query(QUrl.ComponentFormattingOption.FullyEncoded))
                name, value = next(((name, values[0]) for name, values in query.items()), ("", ""))
                QTimer.singleShot(0, self, lambda: self.browser.home_action(name, value))
                return False
            return any(url.toLocalFile() == local.toLocalFile() for local in LOCAL.values())
        scheme = url.scheme()
        if main_frame and scheme == "data" and self.reader:
            self.reader = False
            return True
        if main_frame and scheme in ("http", "https"):
            # Reading mode switches scripts off; the next real page needs them.
            self.settings().setAttribute(QWebEngineSettings.WebAttribute.JavascriptEnabled, True)
        if scheme in ("https", "http") or url == QUrl("about:blank"):
            return True
        if scheme in ("mailto", "tel"):
            if kind == QWebEnginePage.NavigationType.NavigationTypeLinkClicked:
                QDesktopServices.openUrl(url)
            return False
        # Embedded frames legitimately use these; a whole tab may not.
        return not main_frame and scheme in ("about", "data", "blob", "chrome-extension")


class BrowserView(QWebEngineView):
    def __init__(self, browser):
        super().__init__()
        self.browser = browser
        self.query = ""

    def contextMenuEvent(self, event):
        request = self.lastContextMenuRequest()
        menu = self.createStandardContextMenu()
        menu.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        menu.addSeparator()
        if request and request.linkUrl().scheme() in ("http", "https"):
            link = QUrl(request.linkUrl())
            menu.addAction("Open link in split view", lambda: self.browser.open_split(link))
        if request and request.selectedText().strip():
            text = request.selectedText().strip()
            name = self.browser.engine()[0]
            menu.addAction(f"Search {name} for the selected text",
                           lambda: self.browser.search_tab(self.browser.engine(), text))
        menu.addAction("Inspect page", self.browser.devtools)
        menu.popup(event.globalPos())


class Browser(VideoHost, StartPage, Extras, QMainWindow):
    def __init__(self, directory, profile, root=None):
        super().__init__()
        self.profile = profile
        self.root = root or self  # private windows share the main window's bookmarks and settings
        self.private = root is not None
        self.journal = root.journal if root else Journal(directory)
        self.directory = Path(directory) if directory else root.directory
        self.vault = root.vault if root else Vault(self.journal)
        self.sync_box, self.other_devices, self.ai_panel = None, {}, None
        self.toast = Toast(self)
        self.fetching, self.failed = set(), {}  # home page downloads
        self.services = False    # background downloads run only in the real program
        self.windows = []        # private windows opened from this one
        self.closed = []         # recently closed tab addresses
        self.printing = {}       # view -> what to do once its PDF is written
        self.prompts = []        # open permission questions
        self.tools_windows = {}  # view -> developer tools window
        self.builtin = list(ENGINES)
        self.blocker = Blocker(profile)
        if root:
            self.blocker.engine = root.blocker.engine
        profile.setUrlRequestInterceptor(self.blocker)
        self.setup_scripts()
        self.setup_video()
        self.resize(1220, 800)
        self.setWindowTitle("Traceleaf")
        self.setStyleSheet(STYLE)
        self.shell = QWidget(objectName="shell")
        self.setCentralWidget(self.shell)
        layout = QVBoxLayout(self.shell)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        self.bar = bar = QWidget(objectName="bar")
        tools = QHBoxLayout(bar)
        tools.setContentsMargins(8, 6, 8, 6)
        tools.setSpacing(4)
        self.tabs = TabArea()
        self.strip = QWidget(objectName="strip")
        strip = QHBoxLayout(self.strip)
        strip.setContentsMargins(8, 0, 8, 0)
        strip.setSpacing(4)
        strip.addWidget(self.tabs.tabBar())
        for part in (self.strip, bar, self.tabs.tabBar()):
            part.setProperty("private", self.private)
        layout.addWidget(self.strip)
        layout.addWidget(bar)

        def button(picture, tip, func, row=tools):
            btn = QPushButton(objectName="flat")
            if picture:
                btn.setIcon(icon(picture, "#ffffff" if self.private and row is not tools else "#2b3a33"))
                btn.setIconSize(QSize(20, 20))
            btn.setToolTip(tip)
            btn.setAccessibleName(tip)
            btn.clicked.connect(func)
            row.addWidget(btn)
            return btn

        button("plus", "New tab (Ctrl+T)", self.new_tab, strip)
        strip.addStretch(1)
        self.back = button("back", "Back", lambda: self.view().back())
        self.forward = button("forward", "Forward", lambda: self.view().forward())
        self.reload_button = button("reload", "Reload", self.reload_or_stop)
        button("home", "Home", lambda: self.view().setUrl(HOME))
        self.engine_button = button("", "Choose a search engine", self.engine_menu)
        self.address = QLineEdit(placeholderText="Search or enter an address", objectName="address")
        self.security = self.address.addAction(icon("search"), QLineEdit.ActionPosition.LeadingPosition)
        self.security.triggered.connect(self.show_security)
        self.address.setAccessibleName("Address or search")
        self.address.returnPressed.connect(self.navigate)
        self.suggestions = QStringListModel(self)
        completer = QCompleter(self.suggestions, self)
        completer.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        completer.setCompletionMode(QCompleter.CompletionMode.UnfilteredPopupCompletion)
        completer.activated.connect(lambda text: self.go(text))
        self.address.setCompleter(completer)
        self.address.textEdited.connect(self.suggest)
        tools.addWidget(self.address, 1)
        self.video_button = button("video", "Play this page's video in our player", self.play_video)
        self.video_button.hide()
        self.star = button("", "Bookmark this page (Ctrl+D)", self.bookmark)
        self.star.setStyleSheet("font-size:19px;padding:2px 8px")
        self.saved = button("bookmarks", "Bookmarks", self.bookmark_menu)
        button("download", "Downloads (Ctrl+J)", self.show_downloads)
        button("ai", "AI assistant", self.show_ai)
        self.menu_button = button("menu", "Menu", self.main_menu)
        self.loading = QProgressBar(objectName="loading", textVisible=False)
        self.loading.setFixedHeight(3)
        layout.addWidget(self.loading)
        self.marks = QWidget(objectName="bar")
        self.mark_row = QHBoxLayout(self.marks)
        self.mark_row.setContentsMargins(8, 2, 8, 2)
        self.mark_row.setSpacing(2)
        layout.addWidget(self.marks)
        self.split = QSplitter(Qt.Orientation.Horizontal)
        layout.addWidget(self.split, 1)
        layout.addWidget(self.build_find_bar())
        self.side_tabs = QListWidget()
        self.side_tabs.setAccessibleName("Tabs")
        self.side_tabs.currentRowChanged.connect(lambda row: row >= 0 and self.tabs.setCurrentIndex(row))
        self.side_tabs.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.side_tabs.customContextMenuRequested.connect(
            lambda pos: self.tab_menu(self.side_tabs.indexAt(pos).row(), self.side_tabs.mapToGlobal(pos)))
        self.split.addWidget(self.side_tabs)
        self.tabs.switched.connect(self.tab_switched)
        self.tabs.tabCloseRequested.connect(self.close_tab)
        self.tabs.tabBar().tabMoved.connect(lambda *_: self.sync_side())
        self.tabs.tabBar().setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.tabs.tabBar().customContextMenuRequested.connect(
            lambda pos: self.tab_menu(self.tabs.tabBar().tabAt(pos), self.tabs.tabBar().mapToGlobal(pos)))
        self.split.addWidget(self.tabs)
        self.split.addWidget(self.build_side_page())
        self.panel = QWidget()
        panel = QVBoxLayout(self.panel)
        panel.setContentsMargins(15, 20, 15, 14)
        panel.setSpacing(10)
        panel.addWidget(QLabel("Evidence trail", objectName="heading"))
        hint = QLabel("Capture the current view and add a note at each step.")
        hint.setWordWrap(True)
        panel.addWidget(hint)
        self.capture_button = QPushButton("Capture step", objectName="primary")
        self.capture_button.clicked.connect(self.capture)
        panel.addWidget(self.capture_button)
        self.steps = QListWidget()
        self.steps.setAccessibleName("Captured steps")
        self.steps.itemDoubleClicked.connect(self.inspect_step)
        panel.addWidget(self.steps, 1)
        actions = QHBoxLayout()
        self.inspect = QPushButton("View step")
        self.inspect.clicked.connect(self.inspect_step)
        actions.addWidget(self.inspect)
        self.remove = QPushButton("Remove")
        self.remove.clicked.connect(self.remove_step)
        actions.addWidget(self.remove)
        panel.addLayout(actions)
        self.export_button = QPushButton("Export trail…")
        self.export_button.clicked.connect(self.export_dialog)
        panel.addWidget(self.export_button)
        self.steps.currentItemChanged.connect(self.selection_changed)
        self.split.addWidget(self.panel)
        self.split.setSizes([200, 920, 460, 285])
        self.split.setStretchFactor(1, 1)
        self.profile.downloadRequested.connect(self.download)
        self.downloads = DownloadsDialog(self)
        self.shortcuts = []
        for key, action in {
            "Ctrl+L": self.focus_address, "Ctrl+T": self.new_tab,
            "Ctrl+W": lambda: self.close_tab(self.tabs.currentIndex()),
            "Ctrl+R": lambda: self.view().reload(), "Alt+Left": lambda: self.view().back(),
            "Alt+Right": lambda: self.view().forward(), "Ctrl+D": self.bookmark,
            "Ctrl+Shift+S": self.capture, "Ctrl+Shift+T": self.reopen_tab, "Ctrl+Shift+N": self.private_window,
            "Ctrl+Tab": lambda: self.step_tab(1), "Ctrl+Shift+Tab": lambda: self.step_tab(-1),
            "Ctrl+F": self.open_find, "Ctrl+H": self.show_history, "Ctrl+J": self.show_downloads,
            "Ctrl+P": self.save_pdf, "Ctrl+=": lambda: self.zoom(0.1), "Ctrl++": lambda: self.zoom(0.1),
            "Ctrl+-": lambda: self.zoom(-0.1), "Ctrl+0": lambda: self.zoom(None),
            "Ctrl+Shift+Del": self.clear_data, "F5": lambda: self.view().reload(),
            "Ctrl+Shift+L": self.fill_login, "F9": self.reader, "F11": self.toggle_fullscreen, "F12": self.devtools, "Esc": self.escape,
        }.items():
            shortcut = QShortcut(QKeySequence(key), self)
            shortcut.activated.connect(action)
            self.shortcuts.append(shortcut)
        self.refresh_steps()
        self.panel.setVisible(not self.private and self.pref("trail", False))
        self.apply_settings()
        saved = [] if self.private or not self.pref("restore", True) else self.pref("session", [])
        saved = [(item, None) if isinstance(item, str) else item for item in saved]
        tabs = [(address_url(url), group) for url, group in saved]
        tabs = [(url, group) for url, group in tabs if url is not None]
        for url, group in tabs or [(HOME, None)]:
            self.add_tab(url).group = group
        if tabs:
            self.tabs.setCurrentIndex(min(self.pref("session_tab", 0), len(tabs) - 1))
            self.show_groups()
            if self.view().group:
                self.collapse_group(self.view().group, False)
        if not self.private:
            # Saved regularly so tabs come back after a crash or power cut.
            self.autosave = QTimer(self, interval=30000)
            self.autosave.timeout.connect(self.save_session)
            self.autosave.start()

    def statusBar(self):
        return self.toast

    # Settings and search

    def pref(self, key, default=None):
        return self.journal.setting(key, default)

    def engines(self):
        return self.builtin + [tuple(engine) for engine in self.pref("engines", [])]

    def engine(self):
        chosen = self.pref("engine", DEFAULT)
        return next((engine for engine in self.engines() if engine[0] == chosen), self.builtin[0])

    def apply_settings(self):
        self.engine_button.setText(self.engine()[0] + " ▾")
        self.blocker.enabled = self.pref("block", True)
        self.profile.settings().setAttribute(QWebEngineSettings.WebAttribute.ForceDarkMode, self.pref("dark", False))
        vertical = self.pref("vertical", False)
        self.side_tabs.setVisible(vertical)
        self.strip.setVisible(not vertical)
        self.sync_side()
        self.refresh_marks()
        self.refresh_home()

    def go(self, text, view=None):
        """Open an address or run a search. '@yt cats' picks an engine for one search."""
        view = view or self.view()
        if text.strip().startswith("@"):
            found = split_keyword(text, self.engines())
            if found:
                engine, query = found
                view.query = query
                view.setUrl(search_url(engine[2], query))
                return True
        url = address_url(text, self.engine()[2])
        if url is None:
            self.statusBar().showMessage("Enter a web address or a search phrase.", 4000)
            return False
        view.query = text.strip() if url == search_url(self.engine()[2], text.strip()) else ""
        view.setUrl(url)
        return True

    def search_tab(self, engine, query):
        view = self.add_tab(search_url(engine[2], query))
        view.query = query
        return view

    def pending_query(self):
        text = self.address.text().strip()
        if self.address.isModified() and text:
            return "" if site_url(text) is not None else text
        return self.view().query

    def pick_engine(self, engine):
        query = self.pending_query()
        self.journal.set_setting("engine", engine[0])
        self.engine_button.setText(engine[0] + " ▾")
        if query:
            self.view().query = query
            self.address.setModified(False)
            self.view().setUrl(search_url(engine[2], query))

    def compare_search(self):
        query = self.pending_query()
        if not query:
            self.statusBar().showMessage("Type a search first, then compare it.", 4000)
            return
        for engine in self.engines():
            if engine[0] in COMPARE:
                self.search_tab(engine, query)

    def engine_menu(self):
        menu = QMenu(self)
        group, current = None, self.engine()[0]
        target = menu
        for engine in self.engines():
            if engine[3] != group:
                group = engine[3]
                target = menu if group in ("Web", "Mine") else menu.addMenu({"AI": "AI search", "Sites": "Search one site"}.get(group, group))
                if group == "Mine":
                    menu.addSection("Your engines")
            action = target.addAction(f"{engine[0]}\t@{engine[1]}", lambda chosen=engine: self.pick_engine(chosen))
            action.setCheckable(True)
            action.setChecked(engine[0] == current)
        menu.addSeparator()
        menu.addAction("Search " + ", ".join(COMPARE), self.compare_search)
        menu.addAction("Add your own engine…", self.show_settings)
        menu.exec(self.engine_button.mapToGlobal(self.engine_button.rect().bottomLeft()))

    def suggest(self, text):
        # Local only: nothing you type is sent anywhere until you press Enter.
        found = []
        if text.strip() and not text.startswith("@"):
            words = text.lower().split()
            found = [row["url"] for row in self.journal.bookmarks()
                     if all(word in (row["url"] + " " + row["title"]).lower() for word in words)]
            found += [row["url"] for row in self.journal.history(text, 12)]
        self.suggestions.setStringList(list(dict.fromkeys(found))[:10])

    # Menus and windows

    def main_menu(self):
        menu = QMenu(self)
        entries = [
            ("New tab\tCtrl+T", self.new_tab), ("New private window\tCtrl+Shift+N", self.private_window),
            ("Reopen closed tab\tCtrl+Shift+T", self.reopen_tab), None,
            ("History\tCtrl+H", self.show_history), ("Downloads\tCtrl+J", self.show_downloads),
            ("Clear browsing data…\tCtrl+Shift+Del", self.clear_data), None,
            ("Find in page\tCtrl+F", self.open_find), ("Save page as PDF…\tCtrl+P", self.save_pdf),
            ("Zoom in\tCtrl++", lambda: self.zoom(0.1)), ("Zoom out\tCtrl+-", lambda: self.zoom(-0.1)),
            ("Evidence trail", self.toggle_panel), ("Full screen\tF11", self.toggle_fullscreen), ("Developer tools\tF12", self.devtools), None,
            ("Split view", lambda: self.open_split(self.view().url())),
        ]
        for entry in entries:
            if entry is None:
                menu.addSeparator()
            else:
                menu.addAction(*entry)
        assistants = menu.addMenu("AI assistant beside this page")
        for name, address in ASSISTANTS.items():
            assistants.addAction(name, lambda target=address: self.open_split(QUrl(target)))
        host = self.view().url().host()
        if host and self.blocker.enabled:
            menu.addSeparator()
            action = menu.addAction(f"Block trackers on {host} ({self.blocker.blocked.get(host, 0)} blocked)",
                                    lambda: self.toggle_blocking(host))
            action.setCheckable(True)
            action.setChecked(host not in self.blocker.allowed)
        menu.addSeparator()
        build_menus(self, menu)
        menu.addSeparator()
        menu.addAction("Settings…", self.show_settings)
        corner = self.menu_button.mapToGlobal(self.menu_button.rect().bottomRight())
        menu.exec(corner - QPoint(menu.sizeHint().width(), 0))

    def toggle_blocking(self, host):
        self.blocker.allowed ^= {host}
        self.view().reload()

    def show_history(self):
        HistoryDialog(self).exec()

    def show_downloads(self):
        self.downloads.show()
        self.downloads.raise_()

    def show_settings(self):
        SettingsDialog(self).exec()

    def clear_data(self):
        ClearDialog(self).exec()

    def private_window(self):
        app = QApplication.instance()
        profile = QWebEngineProfile(app)  # no storage name: nothing is written to disk
        window = Browser(None, profile, root=self.root)
        self.root.windows.append(window)
        window.show()
        return window

    def devtools(self):
        view = self.view()
        if view not in self.tools_windows:
            tools = QWebEngineView()
            tools.setPage(QWebEnginePage(self.profile, tools))
            tools.page().setInspectedPage(view.page())
            tools.setWindowTitle("Developer tools")
            tools.resize(900, 600)
            self.tools_windows[view] = tools
        self.tools_windows[view].show()
        self.tools_windows[view].raise_()

    def closeEvent(self, event):
        if self.printing:
            self.printing = dict.fromkeys(self.printing, self.close)
            self.statusBar().showMessage("Finishing the PDF, then closing.")
            event.ignore()
            return
        if self.private:
            # Dropping the profile discards this window's cookies and site data.
            QTimer.singleShot(0, self.root, lambda: self.root.discard(self))
        else:
            self.save_session()
        if self.player and self.player.view:
            self.player.close_player()
        for tools in self.tools_windows.values():
            tools.close()
        super().closeEvent(event)

    def discard(self, window):
        if window in self.windows:
            self.windows.remove(window)
            window.dispose()

    def dispose(self):
        """Delete pages before their profiles, as Qt WebEngine requires."""
        for window in self.windows:
            window.dispose()
        for tools in self.tools_windows.values():
            shiboken6.delete(tools)
        profile = self.profile
        shiboken6.delete(self)
        shiboken6.delete(profile)

    def save_session(self):
        views = [self.tabs.widget(i) for i in range(self.tabs.count())]
        self.journal.set_setting("session", [[display_url(view.url()) or "traceleaf://home", view.group] for view in views])
        self.journal.set_setting("session_tab", self.tabs.currentIndex())

    # Find, zoom, full screen, PDF

    def build_find_bar(self):
        self.find_bar = QWidget(objectName="bar")
        row = QHBoxLayout(self.find_bar)
        self.find_text = QLineEdit(placeholderText="Find in page")
        self.find_text.textChanged.connect(lambda _: self.find())
        self.find_text.returnPressed.connect(self.find)
        row.addWidget(self.find_text, 1)
        self.find_count = QLabel()
        row.addWidget(self.find_count)
        for label, tip, action in (("↑", "Previous match", lambda: self.find(True)),
                                   ("↓", "Next match", lambda: self.find()), ("✕", "Close find", self.close_find)):
            button = QPushButton(label)
            button.setToolTip(tip)
            button.setAccessibleName(tip)
            button.clicked.connect(action)
            row.addWidget(button)
        self.find_bar.hide()
        return self.find_bar

    def open_find(self):
        self.find_bar.show()
        self.find_text.setFocus()
        self.find_text.selectAll()

    def find(self, backward=False):
        flags = QWebEnginePage.FindFlag.FindBackward if backward else QWebEnginePage.FindFlag(0)
        self.view().findText(self.find_text.text(), flags)
        if not self.find_text.text():
            self.find_count.clear()

    def found(self, view, result):
        if view is self.view() and self.find_text.text():
            total = result.numberOfMatches()
            self.find_count.setText(f"{result.activeMatch()} of {total}" if total else "No matches")

    def close_find(self):
        self.view().findText("")
        self.find_bar.hide()
        self.view().setFocus()

    def escape(self):
        if self.player and self.player.view is self.view() and not self.player.popped:
            self.player.escape()
        elif self.find_bar.isVisible():
            self.close_find()
        elif self.isFullScreen():
            self.view().triggerPageAction(QWebEnginePage.WebAction.ExitFullScreen)
            self.set_fullscreen(False)
        elif self.address.hasFocus():
            self.address.setModified(False)
            self.sync()
            self.view().setFocus()
        else:
            self.view().stop()

    def zoom(self, change):
        view = self.view()
        view.setZoomFactor(1.0 if change is None else min(5.0, max(0.25, view.zoomFactor() + change)))
        self.statusBar().showMessage(f"Zoom {round(view.zoomFactor() * 100)}%", 2000)

    def toggle_fullscreen(self):
        self.set_fullscreen(not self.isFullScreen())

    def set_fullscreen(self, on, video=False):
        self.bar.setVisible(not on)
        self.marks.setVisible(not on and self.mark_row.count() > 1)
        self.loading.setVisible(not on)
        self.strip.setVisible(not on and not self.pref("vertical", False))
        self.side_tabs.setVisible(not on and self.pref("vertical", False))
        if on:
            if not self.isFullScreen():
                self.before_full = (self.panel.isVisible(), self.side_page.isVisible(), self.isMaximized())
            self.panel.hide()
            if self.ai_panel:
                self.ai_panel.hide()
            if video:
                self.side_page.hide()
            self.showFullScreen()
        elif self.isFullScreen():
            panel, side, maximized = self.before_full
            self.panel.setVisible(panel)
            self.side_page.setVisible(side)
            self.showMaximized() if maximized else self.showNormal()

    def page_fullscreen(self, view, request):
        if view is not self.view():
            request.reject()
            return
        request.accept()
        self.set_fullscreen(request.toggleOn(), video=True)

    def save_pdf(self):
        name = "".join(c if c.isalnum() or c in " -_" else " " for c in self.view().title()).strip()[:80] or "page"
        path, _ = QFileDialog.getSaveFileName(self, "Save page as PDF", name + ".pdf", "PDF (*.pdf)")
        if path and self.view() not in self.printing:
            self.printing[self.view()] = None
            self.view().page().printToPdf(path)

    def pdf_done(self, view, path, ok):
        self.statusBar().showMessage(f"Saved {path}" if ok else "The PDF could not be saved.", 6000)
        # Qt WebEngine can crash if a page is deleted while it prints, so closing waits for this.
        then = self.printing.pop(view, None)
        if then:
            QTimer.singleShot(0, self, then)

    # Split view

    def build_side_page(self):
        self.side_page = QWidget()
        layout = QVBoxLayout(self.side_page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        bar = QWidget(objectName="bar")
        row = QHBoxLayout(bar)
        self.side_address = QLineEdit(placeholderText="Search or enter a URL")
        self.side_address.setAccessibleName("Split view address or search")
        self.side_address.returnPressed.connect(lambda: self.go(self.side_address.text(), self.side_view))
        row.addWidget(self.side_address, 1)
        for label, tip, action in (("←", "Back in split view", lambda: self.side_view.back()),
                                   ("Open as tab", "Move this page to a tab", self.side_to_tab),
                                   ("✕", "Close split view", self.close_split)):
            button = QPushButton(label)
            button.setToolTip(tip)
            button.setAccessibleName(tip)
            button.clicked.connect(action)
            row.addWidget(button)
        layout.addWidget(bar)
        self.side_layout = layout
        self.side_view = None
        self.side_page.hide()
        return self.side_page

    def open_split(self, url):
        if self.side_view is None:
            self.side_view = self.make_view()
            self.side_layout.addWidget(self.side_view, 1)
        self.side_view.setUrl(url)
        self.side_page.show()

    def side_to_tab(self):
        url = self.side_view.url()
        self.close_split()
        self.add_tab(url)

    def close_split(self):
        # Remove the page so its audio and scripts stop.
        old, self.side_view = self.side_view, None
        self.side_page.hide()
        if old is not None:
            old.deleteLater()

    # Tabs

    def view(self):
        return self.tabs.currentWidget()

    def focus_address(self):
        self.address.setFocus()
        self.address.selectAll()

    def new_tab(self):
        self.add_tab(HOME)
        self.focus_address()

    def make_view(self):
        view = BrowserView(self)
        page = BrowserPage(self.profile, view, self)
        view.setPage(page)
        page.setBackgroundColor(QColor("white"))  # what websites expect
        page.settings().setAttribute(QWebEngineSettings.WebAttribute.LocalContentCanAccessRemoteUrls, False)
        for ability in ("FullScreenSupportEnabled", "PluginsEnabled", "PdfViewerEnabled", "ScreenCaptureEnabled"):
            page.settings().setAttribute(QWebEngineSettings.WebAttribute[ability], True)
        self.setup_page(view, page)
        page.newWindowRequested.connect(self.open_popup)
        page.permissionRequested.connect(self.ask_permission)
        page.fullScreenRequested.connect(lambda request: self.page_fullscreen(view, request))
        page.findTextFinished.connect(lambda result: self.found(view, result))
        page.recentlyAudibleChanged.connect(lambda _: self.set_tab_title(view, view.title()))
        page.audioMutedChanged.connect(lambda _: self.set_tab_title(view, view.title()))
        page.printRequested.connect(self.save_pdf)
        page.pdfPrintingFinished.connect(lambda path, ok: self.pdf_done(view, path, ok))
        page.certificateError.connect(lambda error: self.statusBar().showMessage(
            f"Blocked {error.url().host()}: its security certificate is not valid.", 8000))
        view.loadStarted.connect(lambda: self.progress(view, 5))
        view.loadProgress.connect(lambda value: self.progress(view, value))
        view.renderProcessTerminated.connect(lambda status, _: self.crashed(view, status))
        view.titleChanged.connect(lambda title: self.set_tab_title(view, title))
        view.iconChanged.connect(lambda icon: self.set_tab_icon(view, icon))
        view.urlChanged.connect(lambda _: self.address_changed(view))
        view.loadFinished.connect(lambda ok: self.finished(view, ok))
        return view

    def add_tab(self, url=None):
        view = self.make_view()
        index = self.tabs.addTab(view, "New tab")
        self.tabs.setCurrentIndex(index)
        self.sync_side()
        if url is not None:
            view.setUrl(url)
        return view

    def crashed(self, view, status):
        if view in self.printing:
            self.pdf_done(view, "", False)
        if status != QWebEnginePage.RenderProcessTerminationStatus.NormalTerminationStatus:
            self.statusBar().showMessage("A page stopped working. Press Ctrl+R to reload it.", 15000)

    def ask_permission(self, permission):
        permission = QWebEnginePermission(permission)
        kinds = QWebEnginePermission.PermissionType
        wants = {kinds.MediaAudioCapture: "use your microphone", kinds.MediaVideoCapture: "use your camera",
                 kinds.MediaAudioVideoCapture: "use your camera and microphone",
                 kinds.DesktopVideoCapture: "see your screen",
                 kinds.DesktopAudioVideoCapture: "see your screen and hear its audio",
                 kinds.Geolocation: "know your location", kinds.Notifications: "show notifications",
                 kinds.ClipboardReadWrite: "read your clipboard", kinds.MouseLock: "hide your mouse pointer",
                 kinds.LocalFontsAccess: "see the fonts on this computer"}.get(permission.permissionType())
        if wants is None:
            permission.deny()
            return
        box = QMessageBox(QMessageBox.Icon.Question, "Site permission",
                          f"{permission.origin().host()} wants to {wants}.", parent=self)
        box.setTextFormat(Qt.TextFormat.PlainText)
        allow = box.addButton("Allow", QMessageBox.ButtonRole.AcceptRole)
        block = box.addButton("Block", QMessageBox.ButtonRole.RejectRole)
        box.setDefaultButton(block)
        box.setEscapeButton(block)

        def answered(*_):
            permission.grant() if box.clickedButton() is allow else permission.deny()
            self.prompts.remove(box)
            box.deleteLater()

        self.prompts.append(box)
        box.finished.connect(answered)
        box.open()

    def open_popup(self, request):
        if request.isUserInitiated():
            request.openIn(self.add_tab().page())
        else:
            self.statusBar().showMessage("Pop-up blocked: " + request.requestedUrl().host(), 5000)

    def step_tab(self, by):
        index = self.tabs.currentIndex()
        for _ in range(self.tabs.count()):
            index = (index + by) % self.tabs.count()
            if self.tabs.isTabVisible(index):
                self.tabs.setCurrentIndex(index)
                return

    def tab_menu(self, index, position):
        if index < 0:
            return
        view = self.tabs.widget(index)
        menu = QMenu(self)
        menu.addAction("Reload", view.reload)
        menu.addAction("Duplicate", lambda: self.add_tab(view.url()))
        menu.addAction("Open in split view", lambda: self.open_split(view.url()))
        muted = view.page().isAudioMuted()
        menu.addAction("Unmute" if muted else "Mute", lambda: view.page().setAudioMuted(not muted))
        self.group_menu(menu, view)
        menu.addSeparator()
        menu.addAction("Close", lambda: self.close_tab(self.tabs.indexOf(view)))
        menu.addAction("Close other tabs", lambda: self.close_others(view))
        menu.exec(position)

    def close_others(self, keep):
        for index in reversed(range(self.tabs.count())):
            if self.tabs.widget(index) is not keep:
                self.close_tab(index)

    def reopen_tab(self):
        if self.closed:
            self.add_tab(self.closed.pop())

    def close_tab(self, index):
        if index < 0:
            return
        old = self.tabs.widget(index)
        if old in self.printing:
            self.printing[old] = lambda: self.close_tab(self.tabs.indexOf(old))
            self.statusBar().showMessage("Finishing the PDF, then closing the tab.")
            return
        self.left_page(old)
        if self.player and self.player.view is old:
            self.player.close_player()
        if old.url().scheme() in ("http", "https"):
            self.closed = self.closed[-24:] + [old.url()]
        tools = self.tools_windows.pop(old, None)
        if tools is not None:
            tools.close()
            tools.deleteLater()
        self.tabs.removeTab(index)
        old.deleteLater()
        if not self.tabs.count():
            self.new_tab()
        self.sync_side()

    def sync_side(self):
        self.side_tabs.blockSignals(True)
        self.side_tabs.clear()
        for index in range(self.tabs.count()):
            item = QListWidgetItem(self.tabs.tabIcon(index), self.tabs.tabText(index).replace("&&", "&"))
            item.setToolTip(self.tabs.tabToolTip(index))
            self.side_tabs.addItem(item)
            item.setHidden(not self.tabs.isTabVisible(index))
        self.side_tabs.setCurrentRow(self.tabs.currentIndex())
        self.side_tabs.blockSignals(False)

    def set_tab_icon(self, view, picture):
        index = self.tabs.indexOf(view)
        self.keep_icon(view, picture)
        if index >= 0:
            self.tabs.setTabIcon(index, picture)
            self.sync_side()

    def recordable(self, view):
        return not self.private and view.url().scheme() in ("http", "https")

    def address_changed(self, view):
        self.left_page(view)
        self.show_video_button()
        if view.url() != HOME and getattr(view, "was_home", False) and view in self.tabs.views:
            self.tabs.setTabIcon(self.tabs.indexOf(view), QIcon())
        view.was_home = view.url() == HOME
        if view is self.side_view:
            self.side_address.setText("" if view.url() == HOME else display_url(view.url()))
        elif view is self.view():
            self.sync()

    def set_tab_title(self, view, title):
        index = self.tabs.indexOf(view)
        if index >= 0:
            page = view.page()
            sound = "▶ " if getattr(view, "in_player", False) else "🔇 " if page.isAudioMuted() else "🔊 " if page.recentlyAudible() else ""
            group = self.pref("groups", {}).get(view.group)
            badge = f"{group['colour']} {view.group}: ".replace("&", "&&") if group else ""
            self.tabs.setTabText(index, sound + badge + (title or "New tab")[:32].replace("&", "&&"))
            self.tabs.setTabToolTip(index, title)
            self.sync_side()
            if view is self.view():
                self.setWindowTitle((title or "New tab") + " · Traceleaf")

        if self.recordable(view) and title:
            self.journal.retitle(display_url(view.url()), title)

    def progress(self, view, value):
        if view is self.view():
            busy = 0 < value < 100
            self.loading.setValue(value if busy else 0)
            self.reload_button.setIcon(icon("stop" if busy else "reload"))
            self.reload_button.setToolTip("Stop" if busy else "Reload")

    def reload_or_stop(self):
        self.view().stop() if self.view().page().isLoading() else self.view().reload()

    def show_security(self):
        url = self.view().url()
        self.statusBar().showMessage({"https": f"The connection to {url.host()} is encrypted.",
                                      "http": f"The connection to {url.host()} is not encrypted. Do not enter passwords here."}.get(
                                          url.scheme(), "This page is part of Traceleaf."))

    def refresh_marks(self):
        """The bookmarks bar, shown once there is something to put on it."""
        while self.mark_row.count():
            old = self.mark_row.takeAt(0).widget()
            if old:
                old.deleteLater()
        rows = [row for row in self.journal.bookmarks() if row["url"].startswith("http")][:12] if self.pref("marks", True) else []
        for row in rows:
            title = row["title"] or row["url"]
            btn = QPushButton((title[:20] + "…" if len(title) > 21 else title).replace("&", "&&"), objectName="flat")
            btn.setToolTip(f"{title}\n{row['url']}")
            btn.setIcon(self.site_icon(QUrl(row["url"]).host()) or icon("bookmarks", "#6a7a72"))
            btn.clicked.connect(lambda _=False, target=row["url"]: self.go(target))
            btn.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)
            self.mark_row.addWidget(btn)
        self.mark_row.addStretch(1)
        self.marks.setVisible(bool(rows))

    def navigate(self):
        if self.go(self.address.text()):
            self.address.setModified(False)
            self.view().setFocus()

    def finished(self, view, ok):
        self.progress(view, 100)
        if view.url() == HOME:
            self.set_tab_icon(view, icon("home", "#1f6b4f"))
            self.fill_home(view)
        if ok and self.recordable(view):
            self.journal.visit(display_url(view.url()), view.title())
        if view is self.view():
            self.sync()
            if not ok:
                self.statusBar().showMessage("Page did not finish loading. Check the address or reload.", 5000)

    def tab_switched(self, *_):
        self.address.setModified(False)
        self.sync()
        self.side_tabs.blockSignals(True)
        self.side_tabs.setCurrentRow(self.tabs.currentIndex())
        self.side_tabs.blockSignals(False)
        self.place_player()
        if self.view():
            self.show_video_button()
            self.progress(self.view(), self.view().page().isLoading() and 50)
        if self.find_bar.isVisible():
            self.close_find()

    def sync(self, *_):
        view = self.view()
        if view is None:
            return
        url = display_url(view.url())
        # Keep what the user is typing when a page finishes loading underneath.
        if not (self.address.hasFocus() and self.address.isModified()):
            self.address.setText("" if view.url() == HOME else url)
        self.setWindowTitle((view.title() or "New tab") + " · Traceleaf" + (" (private)" if self.private else ""))
        scheme = "home" if view.url() == HOME else view.url().scheme()
        self.security.setIcon(icon({"https": "lock", "http": "warning"}.get(scheme, "search"), "#b5561c" if scheme == "http" else "#5b6962"))
        self.security.setToolTip({"https": "Encrypted connection", "http": "Not encrypted"}.get(scheme, "Search"))
        self.back.setEnabled(view.history().canGoBack())
        self.forward.setEnabled(view.history().canGoForward())
        self.star.setText("★" if any(row["url"] == url for row in self.journal.bookmarks()) else "☆")

    def bookmark(self):
        view = self.view()
        if view.url().isEmpty():
            return
        try:
            added = self.journal.toggle_bookmark(display_url(view.url()), view.title())
            self.sync()
            self.refresh_marks()
            self.statusBar().showMessage("Bookmark saved" if added else "Bookmark removed", 2500)
        except sqlite3.Error as error:
            QMessageBox.warning(self, "Bookmark", str(error))

    def bookmark_menu(self):
        menu = QMenu(self)
        for row in self.journal.bookmarks():
            action = menu.addAction((row["title"] or row["url"]).replace("&", "&&"))
            action.setData(row["url"])
        if menu.isEmpty():
            menu.addAction("No saved bookmarks").setEnabled(False)
        chosen = menu.exec(self.saved.mapToGlobal(self.saved.rect().bottomLeft()))
        if chosen and chosen.data():
            url = address_url(chosen.data())
            if url is not None:
                self.view().setUrl(url)

    def toggle_panel(self):
        self.panel.setVisible(self.panel.isHidden())
        self.journal.set_setting("trail", not self.panel.isHidden())

    def capture(self):
        view = self.view()
        if not view or view.url().isEmpty():
            return
        title, url = view.title() or "Untitled", display_url(view.url())
        data = QByteArray()
        output = QBuffer(data)
        output.open(QIODevice.OpenModeFlag.WriteOnly)
        if not view.grab().save(output, "PNG"):
            QMessageBox.warning(self, "Capture", "The page image could not be captured.")
            return
        dialog = QDialog(self)
        dialog.setWindowTitle("Capture step")
        form = QVBoxLayout(dialog)
        form.addWidget(QLabel("Describe this step"))
        note = QPlainTextEdit(placeholderText="What did you expect? What did you observe?")
        form.addWidget(note)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        form.addWidget(buttons)
        dialog.resize(440, 210)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            try:
                self.journal.capture(title, url, note.toPlainText().strip(), bytes(data))
                self.panel.show()
                self.refresh_steps()
                self.steps.setCurrentRow(self.steps.count() - 1)
            except sqlite3.Error as error:
                QMessageBox.warning(self, "Capture", str(error))

    def refresh_steps(self):
        self.steps.clear()
        for index, step in enumerate(self.journal.steps(), 1):
            item = QListWidgetItem(f"{index:02}   {step['title']}")
            item.setToolTip(step["note"] or step["url"])
            item.setData(Qt.ItemDataRole.UserRole, step["id"])
            self.steps.addItem(item)
        self.export_button.setEnabled(self.steps.count() > 0)
        self.selection_changed()

    def selection_changed(self, *_):
        selected = self.steps.currentItem() is not None
        self.inspect.setEnabled(selected)
        self.remove.setEnabled(selected)

    def selected_id(self):
        return self.steps.currentItem().data(Qt.ItemDataRole.UserRole)

    def inspect_step(self, *_):
        if self.steps.currentItem() is None:
            return
        step = self.journal.db.execute("SELECT * FROM checkpoints WHERE id=?", (self.selected_id(),)).fetchone()
        dialog = QDialog(self)
        dialog.setWindowTitle(step["title"])
        layout = QVBoxLayout(dialog)
        image = QPixmap()
        image.loadFromData(step["png"], "PNG")
        preview = QLabel()
        preview.setPixmap(image.scaled(680, 360, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation))
        layout.addWidget(preview)
        details = QPlainTextEdit()
        details.setReadOnly(True)
        details.setPlainText(f"{step['url']}\n{step['created']}\n\n{step['note']}")
        layout.addWidget(details)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.rejected.connect(dialog.reject)
        layout.addWidget(buttons)
        dialog.exec()

    def remove_step(self):
        if self.steps.currentItem() is None:
            return
        if QMessageBox.question(self, "Remove step", "Remove the selected capture from this trail?") == QMessageBox.StandardButton.Yes:
            try:
                self.journal.remove(self.selected_id())
                self.refresh_steps()
            except sqlite3.Error as error:
                QMessageBox.warning(self, "Remove step", str(error))

    def export_dialog(self):
        path, _ = QFileDialog.getSaveFileName(self, "Export trail", "traceleaf-trail.zip", "ZIP archive (*.zip)")
        if path:
            try:
                self.journal.export(path)
                self.statusBar().showMessage("Trail exported. Unzip it and open index.html.", 6000)
            except (OSError, sqlite3.Error) as error:
                QMessageBox.warning(self, "Export failed", str(error))

    def download(self, request):
        name = Path(request.suggestedFileName()).name
        folder = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.DownloadLocation)
        destination, _ = QFileDialog.getSaveFileName(self, "Save download", str(Path(folder) / name))
        if not destination:
            request.cancel()
            return
        path = Path(destination)
        request.setDownloadDirectory(str(path.parent))
        request.setDownloadFileName(path.name)
        self.downloads.add(request, path)
        self.statusBar().showMessage(f"Downloading {path.name}. Press Ctrl+J to see progress.", 5000)
        request.accept()


def main():
    app = QApplication(sys.argv)
    app.setApplicationName("Traceleaf")
    if len(sys.argv) == 4 and sys.argv[1] == "--check-player":
        self_check(sys.argv[2], sys.argv[3])
        return 0
    directory = Path(QStandardPaths.writableLocation(QStandardPaths.StandardLocation.AppLocalDataLocation))
    directory.mkdir(parents=True, exist_ok=True)
    lock = QLockFile(str(directory / "profile.lock"))
    if not lock.tryLock(0):
        QMessageBox.information(None, "Traceleaf", "This profile is already open or unavailable.")
        return 1
    builder = QWebEngineProfileBuilder()
    builder.setPersistentStoragePath(str(directory / "sites"))
    builder.setCachePath(str(directory / "cache"))
    profile = builder.createProfile("traceleaf", app)
    window = Browser(directory, profile)
    window.showMaximized()
    window.start_services()
    result = app.exec()
    journal = window.journal
    window.dispose()
    journal.db.close()
    return result


if __name__ == "__main__":
    sys.exit(main())
