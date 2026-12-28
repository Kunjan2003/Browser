"""Connects the home page to the browser: fills it in and carries out what is clicked on it."""
import json
import re
import time

from PySide6.QtCore import QBuffer, QByteArray, QIODevice, QUrl
from PySide6.QtGui import QIcon, QPixmap
from PySide6.QtWidgets import QInputDialog, QLineEdit

import home
import jobs
from search import site_url

TIPS = [["🔑", "Bring your passwords", "Import them from Chrome, Edge or Firefox", "passwords"],
        ["⭐", "Import bookmarks", "Use the file your old browser exports", "bookmarks"],
        ["🤖", "Ask AI about a page", "Summaries, answers and guided tasks", "ai"],
        ["🔄", "Sync your computers", "Through your own cloud folder, encrypted", "sync"]]


class StartPage:
    """Mixed into the main window."""

    def home_views(self):
        return [view for view in self.tabs.views if view.url().path().endswith("/home.html") and view.url().isLocalFile()]

    def refresh_home(self):
        for view in self.home_views():
            self.fill_home(view)

    def fill_home(self, view):
        data = {"engine": self.engine()[0], "private": self.private}
        if not self.private:
            topic = self.pref("topic", "Top")
            saved = self.pref("news", {}).get(topic, {})
            show = self.pref("show_news", True)
            waiting = "Getting today's news…" if topic in self.fetching else "News could not be loaded. Check your internet connection."
            data |= {
                "shortcuts": [[name, url, self.icon_data(QUrl(url).host())] for name, url in self.pref("shortcuts", home.SHORTCUTS)],
                "recent": [[row["title"] or row["url"], row["url"], self.icon_data(QUrl(row["url"]).host())] for row in self.recent_sites()],
                "explore": home.explore(), "tips": TIPS, "topics": list(home.FEEDS), "topic": topic, "weather": self.pref("weather"),
                "news": saved.get("items", []) if show else None, "note": "" if saved else waiting}
            if self.services and show and topic not in self.fetching and time.time() - max(saved.get("at", 0), self.failed.get(topic, 0)) > 1800:
                self.fetch_news(topic)
            report = self.pref("weather")
            if self.services and report and "weather" not in self.fetching and time.time() - max(report["at"], self.failed.get("weather", 0)) > 1800:
                self.fetch_weather(report["city"])
        view.page().runJavaScript(f"window.traceleaf && traceleaf({json.dumps(data)})")

    def recent_sites(self):
        found, hosts = [], {QUrl(url).host() for _, url in self.pref("shortcuts", home.SHORTCUTS)}
        for row in self.journal.history(limit=80):
            host = QUrl(row["url"]).host()
            if host not in hosts:
                hosts.add(host)
                found.append(row)
        return found[:4]

    def fetch_news(self, topic):
        self.fetching.add(topic)
        folder = self.directory / "news"

        def done(items, error):
            self.fetching.discard(topic)
            if items:
                saved = self.pref("news", {}) | {topic: {"at": time.time(), "items": items}}
                self.journal.set_setting("news", saved)
                if not self.fetching - {"weather"}:
                    home.tidy(folder, saved)
            else:
                self.failed[topic] = time.time()
            self.refresh_home()
        jobs.start(self, lambda: home.news(home.FEEDS[topic], folder), done)

    def fetch_weather(self, city):
        self.fetching.add("weather")

        def done(report, error):
            self.fetching.discard("weather")
            if report:
                self.journal.set_setting("weather", report)
            else:
                self.failed["weather"] = time.time()
                self.statusBar().showMessage(str(error) if isinstance(error, ValueError) else "The weather could not be loaded.")
            self.refresh_home()
        jobs.start(self, lambda: home.weather(city), done)

    def home_action(self, name, value):
        """Only the home page itself can reach this; see BrowserPage.acceptNavigationRequest."""
        if name == "q":
            self.go(value)
        elif name in ("open", "tab") and home.web(value):
            self.add_tab(QUrl(value)) if name == "tab" else self.view().setUrl(QUrl(value))
        elif name == "topic" and value in home.FEEDS:
            self.journal.set_setting("topic", value)
            self.refresh_home()
        elif name == "remove":
            self.journal.set_setting("shortcuts", [row for row in self.pref("shortcuts", home.SHORTCUTS) if row[1] != value])
            self.refresh_home()
        elif name == "do":
            action = {"news": self.toggle_news, "shortcut": self.add_shortcut, "weather": self.choose_city, "passwords": self.show_passwords,
                      "bookmarks": self.import_bookmarks, "ai": self.show_ai, "sync": self.show_sync}.get(value)
            if action:
                action()

    def toggle_news(self):
        self.journal.set_setting("show_news", not self.pref("show_news", True))
        self.refresh_home()

    def add_shortcut(self):
        text, ok = QInputDialog.getText(self, "Add shortcut", "Web address", QLineEdit.EchoMode.Normal, "")
        url = site_url(text.strip()) if ok else None
        if url is None or not url.host():
            if ok:
                self.statusBar().showMessage("Enter a web address, such as example.com.")
            return
        guess = re.sub(r"^www\.", "", url.host()).split(".")[0].capitalize()
        name, ok = QInputDialog.getText(self, "Add shortcut", "Name", QLineEdit.EchoMode.Normal, guess)
        if ok:
            rows = [row for row in self.pref("shortcuts", home.SHORTCUTS) if row[1] != url.toString()]
            self.journal.set_setting("shortcuts", rows + [[name.strip()[:40] or guess, url.toString()]])
            self.refresh_home()

    def choose_city(self):
        old = self.pref("weather") or {}
        city, ok = QInputDialog.getText(self, "Weather", "Your city (leave empty to remove the weather)", QLineEdit.EchoMode.Normal, old.get("city", ""))
        if ok and city.strip():
            self.fetch_weather(city.strip()[:60])
        elif ok:
            self.journal.set_setting("weather", None)
            for view in self.home_views():
                view.reload()

    # Site icons, kept from pages you visit

    def keep_icon(self, view, picture):
        if self.recordable(view) and not picture.isNull():
            raw, buffer = QByteArray(), QBuffer()
            buffer.setBuffer(raw)
            buffer.open(QIODevice.OpenModeFlag.WriteOnly)
            picture.pixmap(32, 32).save(buffer, "PNG")
            self.journal.set_icon(view.url().host(), bytes(raw.toBase64()).decode())

    def icon_data(self, host):
        saved = self.journal.icon(host)
        return "data:image/png;base64," + saved if saved else ""

    def site_icon(self, host):
        saved, picture = self.journal.icon(host), QPixmap()
        return QIcon(picture) if saved and picture.loadFromData(QByteArray.fromBase64(saved.encode())) else None
