"""Browser features built on the separate modules: passwords, sync, groups, reader, AI, extensions and updates."""
import json
import platform
import subprocess
import sys
import tempfile
from html import escape
from pathlib import Path

from PySide6.QtCore import QFile, QIODevice, QObject, QTimer, Qt, QUrl, Slot
from PySide6.QtGui import QDesktopServices
from PySide6.QtWebChannel import QWebChannel
from PySide6.QtWebEngineCore import QWebEnginePage, QWebEngineScript, QWebEngineSettings, QWebEngineWebAuthUxRequest
from PySide6.QtWebEngineWidgets import QWebEngineView
from PySide6.QtWidgets import (
    QApplication, QComboBox, QDialog, QDialogButtonBox, QDockWidget, QFileDialog, QFormLayout, QHBoxLayout,
    QInputDialog, QLabel, QLineEdit, QListWidget, QListWidgetItem, QMessageBox, QPlainTextEdit, QPushButton,
    QVBoxLayout, QWidget,
)

import ai
import blocker
import jobs
import sync
import updates
from transfer import read_bookmarks, write_bookmarks
from vault import WrongPassword, origin_of
from version import VERSION

ROOT = Path(__file__).resolve().parent
WORLD = QWebEngineScript.ScriptWorldId.ApplicationWorld  # page scripts cannot see or change this world
COLOURS = ("🔵", "🟢", "🟠", "🟣", "🔴", "🟡")
# A page has one channel to the browser, so its scripts share it through this promise, whichever runs first.
SHARED = """window.traceleafBridge ||= (() => { let done; const bridge = new Promise(r => done = r); bridge.done = done; return bridge; })();
"""
WATCH = SHARED + """if (window.qt && qt.webChannelTransport) new QWebChannel(qt.webChannelTransport, channel => {
  traceleafBridge.done(channel);
  // Hide ad boxes: this site's rules at once, then general rules for the class names and ids actually in use.
  const started = then => {  // this script can run before the page has its first element
    if (document.documentElement) return then();
    new MutationObserver((_, watch) => { if (document.documentElement) { watch.disconnect(); then(); } }).observe(document, {childList: true});
  };
  channel.objects.logins.adRules(location.href, answer => started(() => {
    const rules = JSON.parse(answer);
    if (!rules) return;
    const style = document.createElement("style"), seen = new Set();
    (document.head || document.documentElement).append(style);
    // One rule each, so a selector this engine does not know cannot cancel the others.
    const hide = list => { for (const selector of list) try { style.sheet.insertRule(selector + "{display:none!important}") } catch {} };
    hide(rules.hide);
    if (rules.generichide) return;
    let waiting = 0;
    const scan = () => {
      waiting = 0;
      const classes = [], ids = [];
      for (const e of document.querySelectorAll("[class],[id]")) {
        if (e.id && !seen.has("#" + e.id)) { seen.add("#" + e.id); ids.push(e.id); }
        for (const name of e.classList) if (!seen.has("." + name)) { seen.add("." + name); classes.push(name); }
      }
      if (classes.length || ids.length)
        channel.objects.logins.adBoxes(location.href, JSON.stringify([classes, ids]), found => hide(JSON.parse(found)));
    };
    new MutationObserver(() => { waiting ||= setTimeout(scan, 100); }).observe(document, {subtree: true, childList: true});
    scan();
  }));
  let last = "";
  const report = () => {
    const secrets = [...document.querySelectorAll("input[type=password]")].filter(e => e.value);
    if (!secrets.length || new Set(secrets.map(e => e.value)).size !== 1) return;
    const names = [...document.querySelectorAll("input")].filter(e => ["text", "email", "tel"].includes(e.type) && e.value
      && (e.compareDocumentPosition(secrets[0]) & Node.DOCUMENT_POSITION_FOLLOWING));
    const user = names.length ? names[names.length - 1].value : "", key = JSON.stringify([user, secrets[0].value]);
    if (key !== last) { last = key; channel.objects.logins.entered(location.origin, user, secrets[0].value); }
  };
  addEventListener("submit", report, true);
  addEventListener("click", e => e.target.closest?.("button,input[type=submit],[role=button]") && report(), true);
  addEventListener("keydown", e => e.key === "Enter" && e.target.type === "password" && report(), true);
});"""
VIDEOS = SHARED + """(() => {
  // Only the main page can reach the browser, so a frame passes its news up to it.
  let send = info => top.postMessage({traceleafVideo: info}, "*");
  const alone = window === top && document.contentType.startsWith("video/");
  const broken = video => Boolean(video.error) || video.networkState === 3;
  const tell = video => {
    if (!(video instanceof HTMLVideoElement)) return;
    const name = s => s.getAttribute("label") || s.getAttribute("res") || s.getAttribute("size") || "";
    const listed = [...video.querySelectorAll("source")].map(s => [name(s), s.src]);
    send({failed: broken(video), alone, muted: video.muted || !video.volume, time: video.currentTime || 0, page: location.href,
      length: Number.isFinite(video.duration) ? video.duration : 0, wide: video.clientWidth >= 240 && video.clientHeight >= 130,
      gesture: navigator.userActivation.hasBeenActive, sources: listed.length ? listed : video.currentSrc ? [["", video.currentSrc]] : []});
  };
  const listen = () => {
    addEventListener("playing", e => tell(e.target), true);
    addEventListener("volumechange", e => e.target.paused === false && tell(e.target), true);
    addEventListener("error", e => tell(e.target.tagName === "SOURCE" ? e.target.parentElement : e.target), true);
    // A video this engine cannot decode fails before anyone presses play, so notice the press itself.
    addEventListener("play", e => e.target instanceof HTMLVideoElement && broken(e.target) && tell(e.target), true);
    addEventListener("click", e => { for (const video of document.querySelectorAll("video")) {
      const box = video.getBoundingClientRect();
      if (broken(video) && e.clientX >= box.left && e.clientX <= box.right && e.clientY >= box.top && e.clientY <= box.bottom) return tell(video);
    } }, true);
    for (const video of document.querySelectorAll("video")) if (broken(video) || !video.paused && video.readyState > 2) tell(video);
  };
  if (window !== top) return listen();
  traceleafBridge.then(channel => {
    send = info => channel.objects.logins.video(JSON.stringify(info));
    addEventListener("message", e => {
      const info = e.data?.traceleafVideo;
      if (info && e.source !== window) send({...info, alone: false, gesture: navigator.userActivation.hasBeenActive});
    });
    listen();
  });
})();"""
FILL = """(() => { const [user, secret] = %s, set = (e, v) => {
    Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value").set.call(e, v);
    for (const name of ["input", "change"]) e.dispatchEvent(new Event(name, {bubbles: true})); };
  const box = [...document.querySelectorAll("input[type=password]")].find(e => e.offsetParent && !e.disabled);
  const names = [...document.querySelectorAll("input")].filter(e => ["text", "email", "tel"].includes(e.type) && e.offsetParent
    && !e.disabled && (!box || (e.compareDocumentPosition(box) & Node.DOCUMENT_POSITION_FOLLOWING)));
  if (user && names.length) set(names[names.length - 1], user);
  if (box) set(box, secret);
  return Boolean(box || names.length); })()"""


def resource(name):
    file = QFile(name)
    file.open(QIODevice.OpenModeFlag.ReadOnly)
    return bytes(file.readAll()).decode()


def ask(parent, title, text, yes, no="Cancel"):
    box = QMessageBox(QMessageBox.Icon.Question, title, text, parent=parent)
    box.setTextFormat(Qt.TextFormat.PlainText)
    button = box.addButton(yes, QMessageBox.ButtonRole.AcceptRole)
    box.setDefaultButton(box.addButton(no, QMessageBox.ButtonRole.RejectRole))
    box.exec()
    return box.clickedButton() is button


class LoginBridge(QObject):
    def __init__(self, page, browser):
        super().__init__(page)
        self.browser = browser

    @Slot(str, str, str)
    def entered(self, origin, user, password):
        self.browser.login_entered(origin, user, password)

    @Slot(str)
    def video(self, info):
        self.browser.video_event(self.parent(), info)

    @Slot(str, result=str)
    def adRules(self, url):
        return json.dumps(self.browser.blocker.page_rules(url, QUrl(url).host()))

    @Slot(str, str, result=str)
    def adBoxes(self, url, names):
        classes, ids = json.loads(names)
        return json.dumps(self.browser.blocker.box_rules(url, QUrl(url).host(), classes, ids))


class Extras:
    """Mixed into the main window."""

    def setup_page(self, view, page):
        view.group = None
        channel = QWebChannel(page)
        channel.registerObject("logins", LoginBridge(page, self))
        page.setWebChannel(channel, WORLD)
        page.desktopMediaRequested.connect(self.share_screen)
        page.webAuthUxRequested.connect(self.passkey)

    def setup_scripts(self):
        script = QWebEngineScript()
        script.setName("traceleaf-logins")
        script.setSourceCode(resource(":/qtwebchannel/qwebchannel.js") + "\n" + WATCH)
        script.setInjectionPoint(QWebEngineScript.InjectionPoint.DocumentCreation)
        script.setWorldId(WORLD)
        self.profile.scripts().insert(script)
        script = QWebEngineScript()  # a new object, because an inserted script still follows later changes
        script.setName("traceleaf-videos")
        script.setInjectionPoint(QWebEngineScript.InjectionPoint.DocumentReady)
        script.setWorldId(WORLD)
        script.setSourceCode(VIDEOS)
        script.setRunsOnSubFrames(True)
        self.profile.scripts().insert(script)

    def start_services(self):
        """Background work for the real program: filter lists, updates, sync, news."""
        self.services = True
        self.refresh_home()
        self.load_filters()
        self.extension_startup()
        QTimer.singleShot(5000, self, self.daily)
        self.sync_timer = QTimer(self, interval=300000)
        self.sync_timer.timeout.connect(lambda: self.sync_now(quiet=True))
        self.sync_timer.start()

    def daily(self):
        import time
        if self.pref("block", True) and time.time() - self.pref("filters_at", 0) > 4 * 86400:
            self.update_filters()
        if self.pref("updates", True) and time.time() - self.pref("update_at", 0) > 86400:
            self.journal.set_setting("update_at", time.time())
            self.check_updates(quiet=True)

    # Filter lists

    def load_filters(self):
        folder = self.root.directory / "filters"

        def done(engine, error):
            if engine is not None:
                for window in [self.root, *self.root.windows]:
                    window.blocker.engine = engine
        jobs.start(self, lambda: blocker.load(folder), done)

    def update_filters(self, lists=None):
        import time
        folder = self.root.directory / "filters"
        self.statusBar().showMessage("Updating ad-block lists…", 5000)

        def done(failed, error):
            if error or failed:
                self.statusBar().showMessage("Some ad-block lists could not be updated: " + (str(error) if error else ", ".join(failed)), 8000)
            else:
                self.journal.set_setting("filters_at", time.time())
                self.statusBar().showMessage("Ad-block lists are up to date.", 4000)
            self.load_filters()
        jobs.start(self, lambda: blocker.update(folder, lists), done)

    # Passwords

    def unlock(self):
        """Make sure the vault is open, asking for the master password when needed."""
        vault = self.root.vault
        if vault.unlocked:
            return True
        return UnlockDialog(self).exec() == QDialog.DialogCode.Accepted

    def login_entered(self, origin, user, password):
        vault = self.root.vault
        if self.private or origin_of(origin) != origin or origin in self.pref("never_save", []):
            return
        if vault.unlocked and (origin, user, password) in vault.logins(origin):
            return
        host = QUrl(origin).host()
        box = QMessageBox(QMessageBox.Icon.Question, "Save password",
                          f"Save the password for {user or 'this login'} on {host}?", parent=self)
        box.setTextFormat(Qt.TextFormat.PlainText)
        save = box.addButton("Save", QMessageBox.ButtonRole.AcceptRole)
        never = box.addButton("Never for this site", QMessageBox.ButtonRole.DestructiveRole)
        box.setEscapeButton(box.addButton("Not now", QMessageBox.ButtonRole.RejectRole))

        def answered(*_):
            choice = box.clickedButton()
            self.prompts.remove(box)
            box.deleteLater()
            if choice is save and self.unlock():
                vault.put(origin, user, password)
                self.statusBar().showMessage("Password saved.", 4000)
            elif choice is never:
                self.journal.set_setting("never_save", sorted({*self.pref("never_save", []), origin}))
        self.prompts.append(box)
        box.finished.connect(answered)
        box.open()

    def fill_login(self):
        view = self.view()
        origin = origin_of(view.url().toString())
        if not origin or not self.unlock():
            return
        found = self.root.vault.logins(origin)
        if not found:
            self.statusBar().showMessage(f"No saved login for {origin}.", 5000)
            return
        chosen = found[0]
        if len(found) > 1:
            names = [row[1] or "(no user name)" for row in found]
            name, ok = QInputDialog.getItem(self, "Fill login", "Choose an account", names, 0, False)
            if not ok:
                return
            chosen = found[names.index(name)]
        # The page may have changed while a dialog was open.
        if origin_of(view.url().toString()) == origin:
            view.page().runJavaScript(FILL % json.dumps(chosen[1:]), WORLD.value, lambda ok: self.statusBar().showMessage(
                "Login filled." if ok else "There is no login form on this page.", 4000))

    def show_passwords(self):
        if self.unlock():
            PasswordsDialog(self).exec()

    # Bookmarks in and out

    def import_bookmarks(self):
        path, _ = QFileDialog.getOpenFileName(self, "Import bookmarks", "", "Bookmark file (*.html *.htm)")
        if path:
            found = read_bookmarks(Path(path).read_text("utf-8", "replace"))
            for url, title in found:
                self.journal.put_bookmark(url, title)
            self.sync()
            self.refresh_marks()
            self.statusBar().showMessage(f"Imported {len(found)} bookmarks.", 6000)

    def export_bookmarks(self):
        path, _ = QFileDialog.getSaveFileName(self, "Export bookmarks", "traceleaf-bookmarks.html", "Bookmark file (*.html)")
        if path:
            rows = [(row["url"], row["title"]) for row in self.journal.bookmarks() if row["url"].startswith("http")]
            Path(path).write_text(write_bookmarks(rows), "utf-8")
            self.statusBar().showMessage(f"Exported {len(rows)} bookmarks.", 6000)

    # Sync

    def show_sync(self):
        if self.unlock():
            SyncDialog(self).exec()

    def sync_now(self, quiet=False):
        root = self.root
        folder = self.pref("sync_folder")
        if not folder or not root.vault.unlocked or not root.vault.key("sync"):
            if not quiet:
                self.show_sync()
            return False
        device = self.pref("device") or platform.node() or "This computer"
        tabs = [[url, title] for url, title in root.open_pages()]
        try:
            state, root.sync_box = sync.run(folder, root.vault.key("sync"), self.journal, root.vault, device, tabs, root.sync_box)
        except (OSError, ValueError, KeyError, TypeError, WrongPassword) as error:
            self.statusBar().showMessage(f"Sync did not finish: {error}", 10000)
            return False
        root.other_devices = {name: item["value"] for name, item in state["tabs"].items() if name != device}
        for window in [root, *root.windows]:
            window.apply_settings()
        self.sync()
        if not quiet:
            self.statusBar().showMessage("Sync complete.", 4000)
        return True

    def open_pages(self):
        views = [self.tabs.widget(index) for index in range(self.tabs.count())]
        pages = []
        for view in views:
            url = view.url()
            if url.scheme() in ("http", "https"):
                url.setUserInfo(None)
                pages.append((url.toString(), view.title()))
        return pages

    # Tab groups

    def set_group(self, view, name):
        view.group = name
        if name:
            groups = self.pref("groups", {})
            if name not in groups:
                groups[name] = {"colour": COLOURS[len(groups) % len(COLOURS)], "collapsed": False}
                self.journal.set_setting("groups", groups)
            mates = [i for i in range(self.tabs.count()) if self.tabs.widget(i).group == name and self.tabs.widget(i) is not view]
            if mates:
                here = self.tabs.indexOf(view)
                self.tabs.tabBar().moveTab(here, max(mates) if here < max(mates) else max(mates) + 1)
        self.set_tab_title(view, view.title())

    def new_group(self, view):
        name, ok = QInputDialog.getText(self, "New tab group", "Group name")
        name = name.strip()[:24]
        if ok and name:
            self.set_group(view, name)

    def collapse_group(self, name, collapsed):
        groups = self.pref("groups", {})
        if name not in groups:
            return
        groups[name]["collapsed"] = collapsed
        self.journal.set_setting("groups", groups)
        if collapsed and self.view().group == name:
            others = [i for i in range(self.tabs.count()) if self.tabs.widget(i).group != name and self.tabs.isTabVisible(i)]
            if others:
                self.tabs.setCurrentIndex(others[0])
            else:
                self.new_tab()
        self.show_groups()

    def show_groups(self):
        groups = self.pref("groups", {})
        for index in range(self.tabs.count()):
            self.tabs.setTabVisible(index, not groups.get(self.tabs.widget(index).group, {}).get("collapsed", False))
        self.sync_side()

    def group_menu(self, menu, view):
        groups = menu.addMenu("Move to group")
        for name, group in self.pref("groups", {}).items():
            groups.addAction(f"{group['colour']} {name}", lambda chosen=name: (self.set_group(view, chosen), self.show_groups()))
        groups.addAction("New group…", lambda: self.new_group(view))
        if view.group:
            menu.addAction("Remove from group", lambda: self.set_group(view, None))
            menu.addAction("Collapse group", lambda: self.collapse_group(view.group, True))

    # Reader

    def reader(self):
        source = self.view()
        if source.url().scheme() not in ("http", "https"):
            self.statusBar().showMessage("Reading mode works on web pages.", 4000)
            return
        code = (ROOT / "vendor" / "Readability.js").read_text("utf-8")
        address = source.url()

        def show(result):
            article = json.loads(result) if result else None
            if not article or not article.get("content"):
                self.statusBar().showMessage("No article was found on this page.", 5000)
                return
            view = self.add_tab()
            # The article is shown without scripts, so nothing from the original page can run.
            view.page().settings().setAttribute(QWebEngineSettings.WebAttribute.JavascriptEnabled, False)
            view.page().reader = True
            title, byline = escape(article["title"] or ""), escape(article.get("byline") or "")
            view.setHtml(f"""<!doctype html><meta charset="utf-8"><meta http-equiv="Content-Security-Policy"
                content="default-src 'none'; img-src http: https: data:; style-src 'unsafe-inline'"><title>{title} · Reader</title>
                <style>body{{max-width:680px;margin:48px auto;padding:0 20px;font:19px/1.7 Georgia,serif;background:#fbfaf3;color:#203830}}
                h1{{line-height:1.2}}img{{max-width:100%;height:auto}}pre{{overflow:auto}}a{{color:#246953}}</style>
                <h1>{title}</h1><p><i>{byline}</i></p>{article['content']}""", address)
        source.page().runJavaScript(
            f"(() => {{ {code}\nreturn JSON.stringify(new Readability(document.cloneNode(true)).parse()); }})()", WORLD.value, show)

    # Screen sharing and passkeys

    def share_screen(self, request):
        dialog = QDialog(self)
        dialog.setWindowTitle("Share your screen")
        layout = QVBoxLayout(dialog)
        label = QLabel(f"Choose what {self.view().url().host()} can see.")
        label.setTextFormat(Qt.TextFormat.PlainText)
        layout.addWidget(label)
        choices = QListWidget()
        for kind, model in (("Screen", request.screensModel()), ("Window", request.windowsModel())):
            for row in range(model.rowCount()):
                item = QListWidgetItem(f"{kind}: {model.index(row).data() or row + 1}")
                item.setData(Qt.ItemDataRole.UserRole, (kind, row))
                choices.addItem(item)
        layout.addWidget(choices)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Cancel)
        buttons.addButton("Share", QDialogButtonBox.ButtonRole.AcceptRole)
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        layout.addWidget(buttons)
        if dialog.exec() == QDialog.DialogCode.Accepted and choices.currentItem():
            kind, row = choices.currentItem().data(Qt.ItemDataRole.UserRole)
            if kind == "Screen":
                request.selectScreen(request.screensModel().index(row))
            else:
                request.selectWindow(request.windowsModel().index(row))
        else:
            request.cancel()

    def passkey(self, request):
        states = QWebEngineWebAuthUxRequest.WebAuthUxState

        def step(state):
            if state == states.SelectAccount:
                name, ok = QInputDialog.getItem(self, "Passkey", f"Sign in to {request.relyingPartyId()} as", request.userNames(), 0, False)
                request.setSelectedAccount(name) if ok else request.cancel()
            elif state == states.CollectPin:
                pin, ok = QInputDialog.getText(self, "Passkey", f"PIN of your security key for {request.relyingPartyId()}", QLineEdit.EchoMode.Password)
                request.setPin(pin) if ok else request.cancel()
            elif state == states.FinishTokenCollection:
                self.statusBar().showMessage("Touch your security key to continue.", 20000)
            elif state == states.RequestFailed:
                QMessageBox.warning(self, "Passkey", "The passkey was not accepted. Try again on the page.")
                request.cancel()
        request.stateChanged.connect(step)
        step(request.state())

    # Extensions

    def extensions(self):
        manager = self.root.profile.extensionManager()
        folder = manager.installPath()
        return [item for item in manager.extensions() if folder and item.path().startswith(folder)]

    def extension_startup(self):
        manager = self.root.profile.extensionManager()
        manager.installFinished.connect(self.extension_ready)
        manager.loadFinished.connect(self.extension_ready)
        for item in self.extensions():
            self.extension_ready(item)

    def extension_ready(self, item):
        if item.error():
            QMessageBox.warning(self, "Extension", item.error())
        elif item.isInstalled() and item.id() not in self.pref("extensions_off", []):
            self.root.profile.extensionManager().setExtensionEnabled(item, True)

    def show_extensions(self):
        ExtensionsDialog(self.root).exec()

    # AI

    def show_ai(self):
        if self.ai_panel is None:
            self.ai_panel = AIPanel(self)
            self.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, self.ai_panel)
        self.ai_panel.refresh()
        self.ai_panel.show()

    # Updates and other browsers

    def check_updates(self, quiet=False, api=updates.API):
        def done(update, error):
            if error or not update:
                if not quiet:
                    self.statusBar().showMessage(f"Could not check for updates: {error}" if error else f"Traceleaf {VERSION} is the newest version.", 6000)
            elif update["url"] and sys.platform == "win32" and getattr(sys, "frozen", False):
                if ask(self, "Update", f"Traceleaf {update['version']} is available. Download it and restart now?", "Update", "Later"):
                    self.install_update(update)
            elif ask(self, "Update", f"Traceleaf {update['version']} is available.", "Open download page", "Later"):
                QDesktopServices.openUrl(QUrl(updates.PAGE))
        jobs.start(self, lambda: updates.check(VERSION, api), done)

    def install_update(self, update):
        path = Path(tempfile.mkdtemp(prefix="traceleaf-")) / "Traceleaf-Setup.exe"
        self.statusBar().showMessage("Downloading the update…")

        def done(installer, error):
            if error:
                QMessageBox.warning(self, "Update", str(error))
                return
            subprocess.Popen([str(installer), "/SILENT", "/CLOSEAPPLICATIONS"])
            for window in [*self.root.windows, self.root]:
                window.close()
        jobs.start(self, lambda: updates.fetch(update, path), done)

    def open_outside(self):
        """For pages this engine cannot handle, such as H.264 video or Google sign-in."""
        if self.view().url().scheme() in ("http", "https"):
            QDesktopServices.openUrl(self.view().url())


class UnlockDialog(QDialog):
    def __init__(self, browser):
        super().__init__(browser)
        self.browser, self.vault = browser, browser.root.vault
        self.creating = not self.vault.exists
        self.setWindowTitle("Create master password" if self.creating else "Unlock passwords")
        layout = QVBoxLayout(self)
        text = QLabel("This password encrypts your saved logins and keys. It is not stored anywhere, so it cannot be recovered."
                      if self.creating else "Enter your master password.")
        text.setWordWrap(True)
        layout.addWidget(text)
        self.first = QLineEdit(placeholderText="Master password", echoMode=QLineEdit.EchoMode.Password)
        self.second = QLineEdit(placeholderText="Repeat it", echoMode=QLineEdit.EchoMode.Password)
        layout.addWidget(self.first)
        if self.creating:
            layout.addWidget(self.second)
        self.problem = QLabel()
        layout.addWidget(self.problem)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.apply)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def apply(self):
        password = self.first.text()
        if self.creating:
            if len(password) < 10:
                self.problem.setText("Use at least 10 characters.")
                return
            if password != self.second.text():
                self.problem.setText("The two passwords are different.")
                return
            self.vault.create(password)
        else:
            try:
                self.vault.unlock(password)
            except WrongPassword:
                self.problem.setText("That password is not correct.")
                self.first.selectAll()
                return
        self.accept()


class PasswordsDialog(QDialog):
    def __init__(self, browser):
        super().__init__(browser)
        self.browser, self.vault = browser, browser.root.vault
        self.setWindowTitle("Passwords")
        self.resize(620, 460)
        layout = QVBoxLayout(self)
        self.filter = QLineEdit(placeholderText="Search logins")
        self.filter.textChanged.connect(self.refresh)
        layout.addWidget(self.filter)
        self.list = QListWidget()
        layout.addWidget(self.list, 1)
        for group in ((("Copy password", self.copy), ("Show password", self.reveal), ("Delete", self.delete)),
                      (("Import CSV…", self.load), ("Lock", self.lock), ("Delete vault…", self.reset))):
            row = QHBoxLayout()
            for label, action in group:
                button = QPushButton(label)
                button.setAutoDefault(False)
                button.clicked.connect(action)
                row.addWidget(button)
            layout.addLayout(row)
        self.refresh()

    def refresh(self, *_):
        self.list.clear()
        for origin, user, password in self.vault.logins():
            if self.filter.text().lower() in (origin + " " + user).lower():
                item = QListWidgetItem(f"{user or '(no user name)'}   ·   {origin}")
                item.setData(Qt.ItemDataRole.UserRole, (origin, user, password))
                self.list.addItem(item)

    def current(self):
        item = self.list.currentItem()
        return item.data(Qt.ItemDataRole.UserRole) if item else None

    def copy(self):
        row = self.current()
        if row:
            clipboard, password = QApplication.clipboard(), row[2]
            clipboard.setText(password)
            QTimer.singleShot(30000, clipboard, lambda: clipboard.clear() if clipboard.text() == password else None)
            self.browser.statusBar().showMessage("Password copied. The clipboard clears in 30 seconds.", 6000)

    def reveal(self):
        if self.current():
            box = QMessageBox(QMessageBox.Icon.NoIcon, "Password", self.current()[2], parent=self)
            box.setTextFormat(Qt.TextFormat.PlainText)
            box.exec()

    def delete(self):
        row = self.current()
        if row and ask(self, "Delete login", f"Delete the login for {row[1] or 'this account'} on {row[0]}?", "Delete"):
            self.vault.delete(*row[:2])
            self.refresh()

    def load(self):
        path, _ = QFileDialog.getOpenFileName(self, "Import passwords", "", "CSV file (*.csv)")
        if path:
            count = self.vault.import_csv(Path(path).read_text("utf-8", "replace"))
            self.refresh()
            QMessageBox.information(self, "Import", f"Imported {count} logins. Delete the CSV file now, because it is not encrypted.")

    def lock(self):
        self.vault.lock()
        self.accept()

    def reset(self):
        if ask(self, "Delete vault", "Delete every saved login and key on this computer? This cannot be undone.", "Delete everything"):
            self.vault.reset()
            self.accept()


class SyncDialog(QDialog):
    def __init__(self, browser):
        super().__init__(browser)
        self.browser, self.vault = browser, browser.root.vault
        self.setWindowTitle("Sync")
        self.resize(540, 260)
        layout = QVBoxLayout(self)
        text = QLabel("Choose a folder that OneDrive, Google Drive or Dropbox already copies between your devices. Bookmarks, "
                      "logins, search engines and open tabs go into one encrypted file. Use the same folder and sync password on each device. "
                      "Sync runs every 5 minutes while your passwords are unlocked. History is not synced.")
        text.setWordWrap(True)
        layout.addWidget(text)
        form = QFormLayout()
        self.folder = QLineEdit(browser.pref("sync_folder") or "")
        choose = QPushButton("Choose…")
        choose.clicked.connect(lambda: self.folder.setText(QFileDialog.getExistingDirectory(self, "Sync folder") or self.folder.text()))
        row = QHBoxLayout()
        row.addWidget(self.folder, 1)
        row.addWidget(choose)
        form.addRow("Folder", row)
        self.device = QLineEdit(browser.pref("device") or platform.node())
        form.addRow("Name of this device", self.device)
        self.password = QLineEdit(self.vault.key("sync"), echoMode=QLineEdit.EchoMode.Password)
        form.addRow("Sync password", self.password)
        layout.addLayout(form)
        self.problem = QLabel()
        layout.addWidget(self.problem)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Cancel)
        buttons.addButton("Sync now", QDialogButtonBox.ButtonRole.AcceptRole)
        buttons.accepted.connect(self.apply)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def apply(self):
        folder, password = self.folder.text().strip(), self.password.text()
        if not Path(folder).is_dir() or not folder:
            self.problem.setText("Choose a folder that exists.")
        elif len(password) < 10:
            self.problem.setText("Use a sync password of at least 10 characters.")
        else:
            self.vault.key("sync", password)
            self.browser.root.sync_box = None
            self.browser.journal.set_setting("sync_folder", folder)
            self.browser.journal.set_setting("device", self.device.text().strip()[:40])
            if self.browser.sync_now():
                self.accept()
            else:
                self.problem.setText(self.browser.statusBar().currentMessage())


class ExtensionsDialog(QDialog):
    def __init__(self, browser):
        super().__init__(browser)
        self.browser = browser
        self.manager = browser.profile.extensionManager()
        self.setWindowTitle("Extensions")
        self.resize(560, 400)
        layout = QVBoxLayout(self)
        text = QLabel("Add a Manifest V3 extension from its unpacked folder or ZIP file. Not every Chrome extension works in this engine.")
        text.setWordWrap(True)
        layout.addWidget(text)
        self.list = QListWidget()
        self.list.itemChanged.connect(self.toggled)
        layout.addWidget(self.list, 1)
        row = QHBoxLayout()
        for label, action in (("Add folder…", lambda: self.add(QFileDialog.getExistingDirectory(self, "Extension folder"))),
                              ("Add ZIP…", lambda: self.add(QFileDialog.getOpenFileName(self, "Extension", "", "ZIP file (*.zip)")[0])),
                              ("Open", self.popup), ("Remove", self.remove)):
            button = QPushButton(label)
            button.setAutoDefault(False)
            button.clicked.connect(action)
            row.addWidget(button)
        layout.addLayout(row)
        for signal in (self.manager.installFinished, self.manager.uninstallFinished):
            signal.connect(self.later)
        self.refresh()

    def later(self, *_):
        QTimer.singleShot(200, self, self.refresh)

    def refresh(self):
        self.list.blockSignals(True)
        self.list.clear()
        self.items = self.browser.extensions()
        for item in self.items:
            row = QListWidgetItem(f"{item.name()}\n{item.description()}")
            row.setFlags(row.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            row.setCheckState(Qt.CheckState.Checked if item.isEnabled() else Qt.CheckState.Unchecked)
            self.list.addItem(row)
        self.list.blockSignals(False)

    def toggled(self, row):
        item, on = self.items[self.list.row(row)], row.checkState() == Qt.CheckState.Checked
        self.manager.setExtensionEnabled(item, on)
        off = set(self.browser.pref("extensions_off", []))
        self.browser.journal.set_setting("extensions_off", sorted(off - {item.id()} if on else off | {item.id()}))

    def add(self, path):
        if path and ask(self, "Add extension", "An extension can read and change the pages you visit. Add it only if you trust where it came from.", "Add"):
            self.manager.installExtension(path)

    def popup(self):
        row = self.list.currentRow()
        if row < 0 or self.items[row].actionPopupUrl().isEmpty():
            return
        view = QWebEngineView()
        view.setPage(QWebEnginePage(self.browser.profile, view))
        view.setWindowTitle(self.items[row].name())
        view.resize(420, 520)
        view.setUrl(self.items[row].actionPopupUrl())
        self.browser.tools_windows[view] = view
        view.show()

    def remove(self):
        row = self.list.currentRow()
        if row >= 0 and ask(self, "Remove extension", f"Remove {self.items[row].name()}?", "Remove"):
            self.manager.uninstallExtension(self.items[row])


class AISettings(QDialog):
    def __init__(self, browser):
        super().__init__(browser)
        self.browser = browser
        self.setWindowTitle("AI service")
        layout = QVBoxLayout(self)
        text = QLabel("Choose who answers. Online services need an API key and charge your account there. Ollama runs on this computer and needs no key.")
        text.setWordWrap(True)
        layout.addWidget(text)
        form = QFormLayout()
        config = browser.pref("ai") or ai.PRESETS["Claude (Anthropic)"]
        self.kind = QComboBox()
        self.kind.addItems(list(ai.PRESETS))
        self.url, self.model = QLineEdit(), QLineEdit()
        self.key = QLineEdit(echoMode=QLineEdit.EchoMode.Password)
        self.key.setPlaceholderText("Leave empty to keep the saved key")
        self.kind.currentTextChanged.connect(self.preset)
        self.kind.setCurrentText(config.get("preset", "Claude (Anthropic)"))
        self.url.setText(config["url"])
        self.model.setText(config["model"])
        for label, field in (("Service", self.kind), ("Address", self.url), ("Model", self.model), ("API key", self.key)):
            form.addRow(label, field)
        layout.addLayout(form)
        self.problem = QLabel()
        layout.addWidget(self.problem)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.apply)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def preset(self, name):
        self.url.setText(ai.PRESETS[name]["url"])
        self.model.setText(ai.PRESETS[name]["model"])

    def apply(self):
        config = {"preset": self.kind.currentText(), "kind": ai.PRESETS[self.kind.currentText()]["kind"],
                  "url": self.url.text().strip(), "model": self.model.text().strip()}
        if not ai.safe_service(config["url"]) or not config["model"]:
            self.problem.setText("Enter an https:// address and a model name.")
            return
        old = self.browser.pref("ai") or {}
        moved = old.get("url") not in (None, config["url"])
        config["has_key"] = bool(self.key.text()) or (bool(old.get("has_key")) and not moved)
        if self.key.text() or (moved and old.get("has_key")):
            if not self.browser.unlock():
                return
            # A key belongs to one address, so changing the address drops the old key.
            self.browser.root.vault.key("ai", self.key.text())
        self.browser.journal.set_setting("ai", config)
        self.accept()


class AIPanel(QDockWidget):
    def __init__(self, browser):
        super().__init__("AI assistant", browser)
        self.browser = browser
        self.messages, self.about, self.run, self.task = [], None, 0, None
        body = QWidget()
        layout = QVBoxLayout(body)
        self.notice = QLabel()
        self.notice.setWordWrap(True)
        layout.addWidget(self.notice)
        # Plain text, so an answer can never load images or run anything.
        self.output = QPlainTextEdit(readOnly=True)
        layout.addWidget(self.output, 1)
        self.input = QLineEdit(placeholderText="Ask about this page, or describe a task")
        self.input.returnPressed.connect(self.question)
        layout.addWidget(self.input)
        self.buttons = {}
        for group in ((("Summarise", self.summarise), ("Ask", self.question), ("Do it for me", self.act)),
                      (("Approve step", self.approve), ("Stop", self.stop), ("Settings…", self.settings))):
            row = QHBoxLayout()
            for label, action in group:
                button = self.buttons[label] = QPushButton(label)
                button.clicked.connect(lambda _=False, chosen=action: chosen())
                row.addWidget(button)
            layout.addLayout(row)
        self.setWidget(body)
        self.busy(False)

    def refresh(self):
        config = self.browser.pref("ai")
        self.notice.setText(f"Pressing a button sends this page's text to {QUrl(config['url']).host()}." if config
                            else "Choose an AI service in Settings first.")

    def busy(self, on, waiting=False):
        for name in ("Summarise", "Ask", "Do it for me"):
            self.buttons[name].setEnabled(not on)
        self.buttons["Approve step"].setEnabled(waiting)
        self.buttons["Stop"].setEnabled(on)

    def say(self, text):
        self.output.appendPlainText(text + "\n")

    def settings(self):
        AISettings(self.browser).exec()
        self.refresh()

    def ready(self):
        """Return (config, key), asking for whatever is missing."""
        if not self.browser.pref("ai") and AISettings(self.browser).exec() != QDialog.DialogCode.Accepted:
            return None
        self.refresh()
        config, key = self.browser.pref("ai"), ""
        if config.get("has_key"):
            if not self.browser.unlock():
                return None
            key = self.browser.root.vault.key("ai")
        return config, key

    def summarise(self):
        self.ask("Summarise this page: one sentence with the main point, then up to five short points.")

    def question(self):
        if self.input.text().strip() and self.buttons["Ask"].isEnabled():
            self.ask(self.input.text().strip())
            self.input.clear()

    def snapshot(self, then):
        view = self.browser.view()
        self.run += 1
        run = self.run

        def got(result):
            if run != self.run:
                return
            if not result:
                self.busy(False)
                self.say("This page could not be read.")
                return
            then(json.loads(result), view)
        view.page().runJavaScript(ai.SNAPSHOT, WORLD.value, got)

    def request(self, access, rules, messages, then):
        run = self.run

        def done(answer, error):
            if run != self.run:
                return  # stopped, or replaced by a newer request
            if error:
                self.busy(False)
                self.say(f"Problem: {error}")
            else:
                then(answer)
        jobs.start(self, lambda: ai.chat(*access, rules, messages), done)

    def ask(self, text):
        access = self.ready()
        if not access:
            return
        self.busy(True)
        self.say("You: " + text)

        def send(page, view):
            if self.about != page["url"] or not self.messages:
                self.about, self.messages = page["url"], [ai.page_message(page, text)]
            else:
                self.messages.append({"role": "user", "content": text})
            asked = list(self.messages)

            def answer(reply):
                self.messages = asked + [{"role": "assistant", "content": reply}]
                self.say(reply)
                self.busy(False)
            self.request(access, ai.READ_RULES, asked, answer)
        self.snapshot(send)

    def act(self):
        text = self.input.text().strip()
        if not text:
            self.say("Describe the task first, for example: search this site for blue shoes.")
            return
        access = self.ready()
        if access:
            self.input.clear()
            self.say("Task: " + text)
            self.task = {"text": text, "access": access, "log": [], "view": self.browser.view()}
            self.next_step()

    def next_step(self):
        self.busy(True)
        task = self.task
        if len(task["log"]) >= 20:
            self.say("Stopped after 20 steps.")
            self.stop()
            return
        if self.browser.view() is not task["view"]:
            self.say("Stopped because you changed tabs.")
            self.stop()
            return

        def choose(page, view):
            page["text"] = page["text"][:12000]
            elements = "\n".join(f"{item['i']}: {item['kind']} {item['label']}" for item in page["elements"])
            message = ai.page_message(page, f"<elements>\n{elements}\n</elements>\nSteps so far: {json.dumps(task['log'])}\nTask from the user: {task['text']}")

            def chosen(reply):
                try:
                    step = ai.parse_step(reply, page)
                except ValueError as problem:
                    self.say(f"Problem: {problem}")
                    self.stop()
                    return
                if step["action"] == "done":
                    self.say(step["answer"])
                    self.stop()
                    return
                task.update(step=step, url=page["url"])
                self.say("Next step: " + ai.describe(step, page))
                self.busy(True, waiting=True)
            self.request(task["access"], ai.ACT_RULES, [message], chosen)
        self.snapshot(choose)

    def approve(self):
        task, self_run = self.task, self.run
        view, step = task["view"], task["step"]
        self.busy(True)
        if self.browser.view() is not view or view.url().toString() != QUrl(task["url"]).toString():
            self.say("The page changed, so I am looking again.")
            self.next_step()
            return

        def acted(result):
            if self_run != self.run:
                return
            task["log"].append({key: step[key] for key in ("action", "why", "text", "url") if key in step} | {"result": result})
            QTimer.singleShot(1200, self, lambda: self.settle(self_run))
        if step["action"] == "open":
            view.setUrl(QUrl(step["url"]))
            acted("ok")
        else:
            view.page().runJavaScript(ai.ACT % json.dumps(step), WORLD.value, acted)

    def settle(self, run, tries=0):
        if run != self.run or self.task is None:
            return
        if self.task["view"].page().isLoading() and tries < 30:
            QTimer.singleShot(500, self, lambda: self.settle(run, tries + 1))
        else:
            self.next_step()

    def stop(self):
        self.run += 1
        self.task = None
        self.busy(False)


def build_menus(browser, menu):
    """Add the entries for these features to the main menu."""
    passwords = menu.addMenu("Passwords and bookmarks")
    passwords.addAction("Fill login\tCtrl+Shift+L", browser.fill_login)
    passwords.addAction("Passwords…", browser.show_passwords)
    passwords.addAction("Import bookmarks…", browser.import_bookmarks)
    passwords.addAction("Export bookmarks…", browser.export_bookmarks)
    if browser.pref("groups", {}):
        groups = menu.addMenu("Tab groups")
        for name, group in browser.pref("groups", {}).items():
            action = groups.addAction(f"{group['colour']} {name}", lambda chosen=name, shut=group["collapsed"]: browser.collapse_group(chosen, not shut))
            action.setCheckable(True)
            action.setChecked(not group["collapsed"])
    if browser.root.other_devices:
        others = menu.addMenu("Tabs on other devices")
        for name, pages in browser.root.other_devices.items():
            section = others.addMenu(name.replace("&", "&&"))
            for url, title in pages[:30]:
                target = QUrl(url)
                if target.scheme() in ("http", "https"):
                    section.addAction((title or url)[:60].replace("&", "&&"), lambda chosen=target: browser.add_tab(chosen))
    menu.addAction("Play this page's video in our player", browser.play_video)
    menu.addAction("Reading mode\tF9", browser.reader)
    menu.addAction("AI: summarise, ask or act…", browser.show_ai)
    more = menu.addMenu("More")
    for label, action in (("Extensions…", browser.show_extensions), ("Sync…", browser.show_sync),
                          ("Update ad-block lists", browser.update_filters), ("Check for updates", browser.check_updates),
                          ("Open this page in your other browser", browser.open_outside)):
        more.addAction(label, action)
