"""History, downloads, settings and clear-data windows."""
from pathlib import Path

import shiboken6
from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWebEngineCore import QWebEngineDownloadRequest
from PySide6.QtWidgets import (
    QAbstractItemView, QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFormLayout, QHBoxLayout, QLabel,
    QLineEdit, QListWidget, QListWidgetItem, QMessageBox, QProgressBar, QPushButton, QScrollArea,
    QVBoxLayout, QWidget,
)

from search import valid_template

State = QWebEngineDownloadRequest.DownloadState


class HistoryDialog(QDialog):
    def __init__(self, browser):
        super().__init__(browser)
        self.browser = browser
        self.setWindowTitle("History")
        self.resize(720, 520)
        layout = QVBoxLayout(self)
        self.filter = QLineEdit(placeholderText="Search history")
        self.filter.textChanged.connect(self.refresh)
        layout.addWidget(self.filter)
        self.list = QListWidget()
        self.list.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.list.itemActivated.connect(self.open)
        layout.addWidget(self.list, 1)
        row = QHBoxLayout()
        for label, action in (("Remove selected", self.remove), ("Clear browsing data…", self.clear)):
            button = QPushButton(label)
            button.setAutoDefault(False)
            button.clicked.connect(action)
            row.addWidget(button)
        layout.addLayout(row)
        self.refresh()

    def refresh(self, *_):
        self.list.clear()
        for row in self.browser.journal.history(self.filter.text()):
            item = QListWidgetItem(f"{row['title'] or row['url']}\n{row['last'][:16].replace('T', ' ')} UTC   {row['url'][:120]}")
            item.setData(Qt.ItemDataRole.UserRole, row["url"])
            item.setToolTip(row["url"])
            self.list.addItem(item)

    def open(self, item):
        self.browser.add_tab(QUrl(item.data(Qt.ItemDataRole.UserRole)))
        self.accept()

    def remove(self):
        self.browser.journal.forget([item.data(Qt.ItemDataRole.UserRole) for item in self.list.selectedItems()])
        self.refresh()

    def clear(self):
        ClearDialog(self.browser).exec()
        self.refresh()


class ClearDialog(QDialog):
    def __init__(self, browser):
        super().__init__(browser)
        self.browser = browser
        self.setWindowTitle("Clear browsing data")
        layout = QVBoxLayout(self)
        layout.addWidget(QLabel("This cannot be undone. Clearing cookies signs you out of websites."))
        self.history = QCheckBox("Browsing history", checked=True)
        self.cookies = QCheckBox("Cookies")
        self.cache = QCheckBox("Cached images and files", checked=True)
        for box in (self.history, self.cookies, self.cache):
            layout.addWidget(box)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Cancel)
        buttons.addButton("Clear", QDialogButtonBox.ButtonRole.AcceptRole)
        buttons.accepted.connect(self.apply)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def apply(self):
        if self.history.isChecked():
            self.browser.journal.forget()
            self.browser.profile.clearAllVisitedLinks()
            self.browser.closed.clear()
            self.browser.seen.clear()
        if self.cookies.isChecked():
            self.browser.profile.cookieStore().deleteAllCookies()
            self.browser.cookies.clear()
        if self.cache.isChecked():
            self.browser.profile.clearHttpCache()
        self.accept()


class DownloadsDialog(QDialog):
    def __init__(self, browser):
        super().__init__(browser)
        self.setWindowTitle("Downloads")
        self.resize(560, 380)
        layout = QVBoxLayout(self)
        self.empty = QLabel("Files you download in this session appear here.")
        layout.addWidget(self.empty)
        area = QScrollArea(widgetResizable=True)
        body = QWidget()
        self.rows = QVBoxLayout(body)
        self.rows.addStretch(1)
        area.setWidget(body)
        layout.addWidget(area, 1)

    def add(self, request, path):
        self.empty.hide()
        row = QWidget()
        box = QVBoxLayout(row)
        label = QLabel(path.name)
        label.setTextFormat(Qt.TextFormat.PlainText)
        box.addWidget(label)
        bar = QProgressBar()
        box.addWidget(bar)
        buttons = QHBoxLayout()
        cancel, show = QPushButton("Cancel"), QPushButton("Show folder")
        cancel.clicked.connect(request.cancel)
        show.clicked.connect(lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(Path(path).parent))))
        buttons.addWidget(cancel)
        buttons.addWidget(show)
        box.addLayout(buttons)
        self.rows.insertWidget(0, row)

        def update(*_):
            if not shiboken6.isValid(bar):
                return  # the window closed while the file was still arriving
            total, got = request.totalBytes(), request.receivedBytes()
            bar.setRange(0, 100 if total > 0 else 0)
            if total > 0:
                bar.setValue(int(got * 100 / total))
            state = request.state()
            if state in (State.DownloadCompleted, State.DownloadCancelled, State.DownloadInterrupted):
                cancel.setEnabled(False)
                bar.setRange(0, 100)
                bar.setValue(100 if state == State.DownloadCompleted else 0)
                result = {State.DownloadCompleted: "complete", State.DownloadCancelled: "cancelled"}.get(
                    state, "failed: " + request.interruptReasonString())
                label.setText(f"{path.name} · {result}")

        request.receivedBytesChanged.connect(update)
        request.stateChanged.connect(update)
        update()


class SettingsDialog(QDialog):
    def __init__(self, browser):
        super().__init__(browser)
        self.browser = browser
        self.setWindowTitle("Settings")
        self.resize(560, 480)
        layout = QVBoxLayout(self)
        form = QFormLayout()
        self.default = QComboBox()
        form.addRow("Default search engine", self.default)
        layout.addLayout(form)
        self.restore = QCheckBox("Reopen my tabs when Traceleaf starts", checked=browser.pref("restore", True))
        self.block = QCheckBox("Block common ads and trackers", checked=browser.pref("block", True))
        self.dark = QCheckBox("Force dark mode on web pages", checked=browser.pref("dark", False))
        self.vertical = QCheckBox("Show tabs vertically", checked=browser.pref("vertical", False))
        self.updates = QCheckBox("Check for new versions every day", checked=browser.pref("updates", True))
        self.own_player = QCheckBox("Play website videos in the Traceleaf player", checked=browser.pref("own_player", True))
        self.marks = QCheckBox("Show the bookmarks bar", checked=browser.pref("marks", True))
        for box in (self.restore, self.own_player, self.block, self.dark, self.vertical, self.marks, self.updates):
            layout.addWidget(box)
        layout.addWidget(QLabel("Your own search engines. Use %s where the search words go."))
        self.custom = [list(engine) for engine in browser.pref("engines", [])]
        self.list = QListWidget()
        layout.addWidget(self.list, 1)
        row = QHBoxLayout()
        self.name = QLineEdit(placeholderText="Name")
        self.keyword = QLineEdit(placeholderText="Keyword")
        self.template = QLineEdit(placeholderText="https://example.com/search?q=%s")
        row.addWidget(self.name, 2)
        row.addWidget(self.keyword, 1)
        row.addWidget(self.template, 4)
        layout.addLayout(row)
        actions = QHBoxLayout()
        for label, action in (("Add engine", self.add), ("Remove selected engine", self.remove)):
            button = QPushButton(label)
            button.setAutoDefault(False)
            button.clicked.connect(action)
            actions.addWidget(button)
        layout.addLayout(actions)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.apply)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self.refresh(browser.engine()[0])

    def refresh(self, chosen):
        self.list.clear()
        self.list.addItems([f"{name}   @{key}   {url}" for name, key, url, _ in self.custom])
        self.default.clear()
        self.default.addItems([engine[0] for engine in self.browser.builtin + self.custom])
        self.default.setCurrentIndex(max(0, self.default.findText(chosen)))

    def add(self):
        name, key = self.name.text().strip(), self.keyword.text().strip().lstrip("@").lower()
        template = self.template.text().strip()
        taken = self.browser.builtin + self.custom
        problem = None
        if not name or not key or " " in key:
            problem = "Enter a name and a one-word keyword."
        elif any(name == engine[0] or key == engine[1] for engine in taken):
            problem = "That name or keyword is already used."
        elif not valid_template(template):
            problem = "The address must start with http:// or https:// and contain %s once, after the site name."
        if problem:
            QMessageBox.warning(self, "Search engine", problem)
            return
        self.custom.append([name, key, template, "Mine"])
        for field in (self.name, self.keyword, self.template):
            field.clear()
        self.refresh(self.default.currentText())

    def remove(self):
        if self.list.currentRow() >= 0:
            del self.custom[self.list.currentRow()]
            self.refresh(self.default.currentText())

    def apply(self):
        journal = self.browser.journal
        for key, value in {"engines": self.custom, "engine": self.default.currentText(),
                           "restore": self.restore.isChecked(), "block": self.block.isChecked(), "updates": self.updates.isChecked(), "marks": self.marks.isChecked(), "own_player": self.own_player.isChecked(),
                           "dark": self.dark.isChecked(), "vertical": self.vertical.isChecked()}.items():
            journal.set_setting(key, value)
        self.browser.apply_settings()
        self.accept()
