import faulthandler
import json
import os
from contextlib import suppress
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile

import shiboken6
from PySide6.QtCore import Qt, QTimer, QUrl
from PySide6.QtGui import QImage
from PySide6.QtTest import QTest
from PySide6.QtWebEngineCore import QWebEngineProfile
from PySide6.QtWidgets import QApplication, QDialogButtonBox, QFileDialog, QMessageBox, QPlainTextEdit

from browser import HOME, Browser, address_url, display_url
from blocker import Blocker, build
from dialogs import SettingsDialog
from journal import Journal
from search import ENGINES, search_url, split_keyword, valid_template

app = QApplication.instance() or QApplication([])
if os.environ.get("TEST_LIMIT"):  # on the build machine, say where a stuck test is instead of waiting for ever
    faulthandler.dump_traceback_later(int(os.environ["TEST_LIMIT"]), exit=True)


def until(check, timeout=8):
    start = time.monotonic()
    while time.monotonic() - start < timeout:
        app.processEvents()
        if check():
            return
        QTest.qWait(20)
    raise AssertionError("Timed out waiting for browser state")


def js(view, code):
    result = []
    view.page().runJavaScript(code, 0, result.append)
    until(lambda: bool(result))
    return result[0]


class HTTPFixture(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path == "/sample.txt":
            data = b"Fictional order TL-1042"
            self.send_response(200)
            self.send_header("Content-Disposition", "attachment; filename=sample.txt")
            self.send_header("Content-Type", "text/plain")
        elif self.path == "/frames":
            data = b"""<title>Frames</title><script>window.r={}; onmessage=e=>r[e.data]=1</script>
                <iframe srcdoc="<script>parent.postMessage('srcdoc','*')</script>"></iframe>
                <iframe src="data:text/html,<script>parent.postMessage('data','*')</script>"></iframe>
                <script>let f=document.createElement('iframe');f.src=URL.createObjectURL(new Blob(
                ["<script>parent.postMessage('blob','*')<\\/script>"],{type:'text/html'}));document.body.append(f)</script>"""
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
        elif self.path == "/cookie":
            data = b"<title>Cookie</title>"
            self.send_response(200)
            self.send_header("Set-Cookie", "secret=1")
            self.send_header("Content-Type", "text/html")
        else:
            data = b'<title>Fixture</title><h1>Local test server</h1><a href="/sample.txt">Download</a>'
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
        self.end_headers()
        with suppress(BrokenPipeError, ConnectionResetError):
            self.wfile.write(data)

    def log_message(self, *args):
        pass


class BrowserTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), HTTPFixture)
        cls.worker = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.worker.start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.worker.join()

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.profile = QWebEngineProfile()
        self.win = Browser(self.root, self.profile)
        self.win.show()
        until(lambda: self.win.view().title() == "Home")

    def tearDown(self):
        self.win.close()
        journal = self.win.journal
        self.win.dispose()
        journal.db.close()
        app.processEvents()

    def enter(self, address):
        self.win.address.setText(address)
        QTest.keyClick(self.win.address, Qt.Key.Key_Return)

    def test_launch_and_fixture(self):
        page = self.win.view()
        self.assertTrue(js(page, "Boolean(document.querySelector('#search'))"))
        self.enter("traceleaf://desk")
        until(lambda: page.title() == "Dispatch desk")
        until(lambda: js(page, "document.querySelectorAll('tbody tr').length") == 3)
        js(page, "filter.value='1042';filter.dispatchEvent(new Event('input'))")
        self.assertEqual(js(page, "document.querySelector('#count').textContent"), "1 order")
        js(page, "document.querySelector('tbody a').click()")
        until(lambda: page.title() == "TL-1042")
        details = js(page, "document.querySelector('#detail').innerText")
        self.assertIn("₹1,250", details)
        self.assertIn("₹1,350", details)
        self.assertEqual(self.win.address.text(), "traceleaf://order?id=TL-1042")

    def test_http_tabs_history_reload(self):
        url = f"http://127.0.0.1:{self.server.server_port}/"
        page = self.win.view()
        self.enter(url)
        until(lambda: page.title() == "Fixture" and self.win.back.isEnabled())
        self.assertIn("Local test server", js(page, "document.body.innerText"))
        self.win.new_tab()
        until(lambda: self.win.view().title() == "Home")
        self.win.tabs.setCurrentIndex(0)
        self.assertEqual(self.win.address.text(), url)
        self.win.back.click()
        until(lambda: page.title() == "Home" and self.win.forward.isEnabled())
        self.win.forward.click()
        until(lambda: page.title() == "Fixture")
        loaded = []
        page.loadFinished.connect(loaded.append)
        page.reload()
        until(lambda: loaded == [True])
        self.win.close_tab(0)
        self.win.close_tab(0)
        self.assertEqual(self.win.tabs.count(), 1)
        until(lambda: self.win.view().title() == "Home")

    def test_saved_bookmarks(self):
        self.win.star.click()
        db = Journal(self.root)
        try:
            self.assertEqual(db.bookmarks()[0]["url"], "traceleaf://home")
            self.win.star.click()
            self.assertFalse(db.bookmarks())
        finally:
            db.db.close()

    def test_capture_and_export(self):
        note = "Expected ₹1,250. Observed ₹1,350. <dummy>"
        self.enter("traceleaf://order?id=TL-1042")
        until(lambda: self.win.view().title() == "TL-1042")
        QTest.qWait(350)

        def save_note():
            dialog = app.activeModalWidget()
            dialog.findChild(QPlainTextEdit).setPlainText(note)
            dialog.findChild(QDialogButtonBox).button(QDialogButtonBox.StandardButton.Save).click()

        QTimer.singleShot(60, save_note)
        self.win.capture_button.click()
        self.assertEqual(self.win.steps.count(), 1)
        path = self.root / "test.zip"
        with patch.object(QFileDialog, "getSaveFileName", return_value=(str(path), "")):
            self.win.export_button.click()
        with ZipFile(path) as archive:
            record, = json.loads(archive.read("trail.json"))
            self.assertEqual(record["note"], note)
            self.assertEqual(record["url"], "traceleaf://order?id=TL-1042")
            self.assertIn(b"&lt;dummy&gt;", archive.read("index.html"))
            image = QImage.fromData(archive.read(record["image"]))
            self.assertGreater(image.width(), 400)
            colors = {image.pixelColor(x,y).name() for x in range(0,image.width(),5)
                      for y in range(0,image.height(),5)}
            self.assertGreater(len(colors), 6, "Screenshot should contain rendered page content")

    def test_download(self):
        url = f"http://127.0.0.1:{self.server.server_port}/"
        self.enter(url)
        until(lambda: self.win.view().title() == "Fixture")
        path = self.root / "saved.txt"
        with patch.object(QFileDialog, "getSaveFileName", return_value=(str(path), "")):
            js(self.win.view(), "document.querySelector('a').click()")
            until(lambda: path.exists() and path.read_bytes() == b"Fictional order TL-1042")

    def test_review_cancel_remove_and_reopen(self):
        # The simulated user can cancel a capture without changing the trail.
        QTimer.singleShot(60, lambda: app.activeModalWidget().reject())
        self.win.capture_button.click()
        self.assertEqual(self.win.steps.count(), 0)
        for title in ("Dispatch desk", "TL-1042"):
            QTimer.singleShot(60, lambda: app.activeModalWidget().accept())
            self.win.capture_button.click()
            self.enter("traceleaf://desk" if title == "Dispatch desk" else "traceleaf://order?id=TL-1042")
            until(lambda: self.win.view().title() == title)
        second = Journal(self.root)
        try:
            self.assertEqual([step["title"] for step in second.steps()], ["Home", "Dispatch desk"])
        finally:
            second.db.close()
        self.win.steps.setCurrentRow(0)
        QTimer.singleShot(60, lambda: app.activeModalWidget().reject())
        self.win.inspect.click()
        with patch.object(QMessageBox, "question", return_value=QMessageBox.StandardButton.Yes):
            self.win.remove.click()
        self.assertEqual(self.win.steps.count(), 1)
        self.assertEqual(self.win.journal.steps()[0]["title"], "Dispatch desk")

    def test_user_link_opens_new_tab(self):
        self.enter(f"http://127.0.0.1:{self.server.server_port}/")
        until(lambda: self.win.view().title() == "Fixture")
        page = self.win.view()
        js(page, """let link=document.querySelector('a'); link.href='/child';
                  link.target='_blank';link.textContent='Open child';link.focus()""")
        QTest.keyClick(page.focusProxy(), Qt.Key.Key_Return)
        until(lambda: self.win.tabs.count() == 2 and self.win.view().url().path() == "/child")
        self.assertEqual(page.url().path(), "/")

    def base(self, path="/"):
        return f"http://127.0.0.1:{self.server.server_port}{path}"

    def visit(self, path="/", title="Fixture"):
        self.enter(self.base(path))
        until(lambda: self.win.view().title() == title)
        self.ready()

    def ready(self):
        # A title arrives before the rest of the page has loaded.
        until(lambda: js(self.win.view(), "document.readyState") == "complete")

    def test_search_phrases_and_numbers(self):
        google = ENGINES[1][2]
        for raw in ("site:github.com qt", "define:entropy", "python: sort a list", "3.14", "c++ & c#"):
            with self.subTest(raw=raw):
                self.assertEqual(address_url(raw, google), search_url(google, raw))
        self.assertEqual(address_url("192.168.1.1").toString(), "http://192.168.1.1")
        self.assertIn("c%2B%2B+%26+c%23", bytes(address_url("c++ & c#", google).toEncoded()).decode())

    def test_every_engine(self):
        self.assertEqual(len({e[0] for e in ENGINES}), len(ENGINES))
        self.assertEqual(len({e[1] for e in ENGINES}), len(ENGINES))
        for name, key, template, _ in ENGINES:
            with self.subTest(engine=name):
                self.assertTrue(valid_template(template))
                engine, query = split_keyword(f"@{key} lofi beats", ENGINES)
                self.assertEqual((engine[0], query), (name, "lofi beats"))
                self.assertIn("lofi+beats", bytes(search_url(template, query).toEncoded()).decode())

    def test_custom_engine_and_switching(self):
        settings = SettingsDialog(self.win)
        settings.name.setText("Local")
        settings.keyword.setText("loc")
        settings.template.setText(self.base("/find?q=%s"))
        settings.add()
        settings.default.setCurrentText("Local")
        settings.apply()
        self.assertEqual(self.win.engine()[0], "Local")
        self.enter("two words")
        until(lambda: self.win.view().url().path() == "/find")
        self.assertEqual(self.win.view().query, "two words")
        self.enter("@loc again")
        until(lambda: js(self.win.view(), "location.search") == "?q=again")
        # The start page search box uses the same engine and keeps symbols.
        self.win.view().setUrl(HOME)
        until(lambda: self.win.view().title() == "Home")
        until(lambda: js(self.win.view(), "Boolean(document.querySelector('#q'))"))
        js(self.win.view(), "q.value='c++ & c';search.requestSubmit();1")
        until(lambda: self.win.view().query == "c++ & c" and self.win.view().url().path() == "/find")
        with patch.object(QMessageBox, "warning") as warned:
            settings.name.setText("Bad")
            settings.keyword.setText("bad")
            settings.template.setText("javascript:%s")
            settings.add()
            self.assertTrue(warned.called)

    def test_site_cannot_use_start_page_search(self):
        self.visit()
        js(self.win.view(), f"location.href='{HOME.toString()}?q=x';1")
        QTest.qWait(300)
        self.assertEqual(self.win.view().title(), "Fixture")

    def test_embedded_frames(self):
        self.visit("/frames", "Frames")
        until(lambda: js(self.win.view(), "Object.keys(r).sort().join()") == "blob,data,srcdoc")

    def test_history_suggestions_and_clearing(self):
        self.visit()
        until(lambda: len(self.win.journal.history()) == 1)
        self.assertEqual(self.win.journal.history("fixt")[0]["url"], self.base())
        self.assertFalse(self.win.journal.history("missing"))
        self.win.suggest("fixture")
        self.assertEqual(self.win.suggestions.stringList(), [self.base()])
        self.win.journal.forget()
        self.assertFalse(self.win.journal.history())

    def test_reopen_and_restore_session(self):
        self.visit()
        self.win.close_tab(0)
        self.win.reopen_tab()
        until(lambda: self.win.view().title() == "Fixture")
        self.win.save_session()
        again = Browser(self.root, QWebEngineProfile())
        self.assertEqual(again.tabs.count(), self.win.tabs.count())
        until(lambda: again.view().title() == "Fixture")
        db = again.journal.db
        again.dispose()
        db.close()

    def test_private_window(self):
        window = self.win.private_window()
        until(lambda: window.view().title() == "Home")
        window.go(self.base("/cookie"))
        until(lambda: window.view().title() == "Cookie")
        self.assertEqual(js(window.view(), "document.cookie"), "secret=1")
        self.assertTrue(window.profile.isOffTheRecord())
        self.assertFalse(self.win.journal.history())
        self.visit()
        self.assertEqual(js(self.win.view(), "document.cookie"), "")
        window.close()
        until(lambda: not self.win.windows)
        self.assertFalse(shiboken6.isValid(window))

    def test_blocker(self):
        blocker = Blocker()
        news = ("https://news.example/", "news.example", "script")
        self.assertTrue(blocker.should_block("https://stats.g.doubleclick.net/x.js", *news))
        self.assertFalse(blocker.should_block("https://notdoubleclick.net/x.js", *news))
        self.assertFalse(blocker.should_block("https://www.hotjar.com/x.js", "https://hotjar.com/", "hotjar.com", "script"))
        blocker.allowed.add("news.example")
        self.assertFalse(blocker.should_block("https://doubleclick.net/x.js", *news))
        # The same rule stops a real request: "tracker.localhost" plays the tracker here.
        self.win.blocker.engine = build(["||tracker.localhost^"])
        self.visit()
        js(self.win.view(), f"""window.out='';fetch('http://tracker.localhost:{self.server.server_port}/',
            {{mode:'no-cors'}}).then(()=>out='loaded',()=>out='blocked');1""")
        until(lambda: js(self.win.view(), "out") != "")
        self.assertEqual(js(self.win.view(), "out"), "blocked")
        self.assertEqual(self.win.blocker.blocked["127.0.0.1"], 1)

    def test_find_zoom_pdf(self):
        self.visit()
        self.win.open_find()
        self.win.find_text.setText("server")
        until(lambda: self.win.find_count.text() == "1 of 1")
        self.win.close_find()
        self.win.zoom(0.1)
        self.assertAlmostEqual(self.win.view().zoomFactor(), 1.1)
        path = self.root / "page.pdf"
        with patch.object(QFileDialog, "getSaveFileName", return_value=(str(path), "")):
            self.win.save_pdf()
        self.win.close()
        self.assertTrue(self.win.isVisible(), "closing waits for the PDF")
        until(lambda: not self.win.isVisible())
        self.assertTrue(path.read_bytes().startswith(b"%PDF"))

    def test_split_view_and_vertical_tabs(self):
        self.win.open_split(QUrl(self.base()))
        until(lambda: self.win.side_view.title() == "Fixture")
        self.assertEqual(self.win.view().title(), "Home")
        self.win.side_to_tab()
        until(lambda: self.win.view().title() == "Fixture")
        self.assertIsNone(self.win.side_view)
        self.win.journal.set_setting("vertical", True)
        self.win.apply_settings()
        self.assertTrue(self.win.side_tabs.isVisible())
        self.assertEqual(self.win.side_tabs.count(), 2)
        self.win.side_tabs.setCurrentRow(0)
        self.assertEqual(self.win.tabs.currentIndex(), 0)

    def test_permission_prompt(self):
        self.visit()
        js(self.win.view(), "window.p='';Notification.requestPermission().then(x=>p=x);1")
        until(lambda: bool(self.win.prompts))
        self.assertIn("127.0.0.1 wants to show notifications", self.win.prompts[0].text())
        next(b for b in self.win.prompts[0].buttons() if b.text() == "Allow").click()
        until(lambda: js(self.win.view(), "p") == "granted")
        self.assertFalse(self.win.prompts)

    def test_video_fullscreen(self):
        self.visit()
        self.assertTrue(js(self.win.view(), "document.fullscreenEnabled"))
        self.win.set_fullscreen(True)
        self.assertFalse(self.win.bar.isVisible())
        self.win.escape()
        self.assertTrue(self.win.bar.isVisible())

    def test_typing_survives_page_load(self):
        self.win.activateWindow()
        self.win.address.setFocus()
        until(self.win.address.hasFocus)
        QTest.keyClicks(self.win.address, "half typed")
        self.win.finished(self.win.view(), True)
        self.assertEqual(self.win.address.text(), "half typed")

    def test_real_launch_and_restore(self):
        # Starts the program itself, as the launcher does, in a separate process.
        script = """import sys, browser
from PySide6.QtCore import QStandardPaths, QTimer
QStandardPaths.writableLocation = lambda _: sys.argv[1]
start = browser.Browser.__init__
def begin(window, *args, **kwargs):
    start(window, *args, **kwargs)
    print("tabs", window.tabs.count(), flush=True)
    window.add_tab(browser.LOCAL["desk"])
    QTimer.singleShot(800, window.close)
browser.Browser.__init__ = begin
sys.exit(browser.main())"""
        for tabs in (1, 2):
            done = subprocess.run([sys.executable, "-c", script, str(self.root / "launch")], timeout=60,
                                  cwd=Path(__file__).resolve().parent.parent, capture_output=True, text=True)
            self.assertEqual(done.returncode, 0, done.stderr)
            self.assertIn(f"tabs {tabs}", done.stdout)

    def test_address_rules(self):
        cases = {"example.org": "https://example.org", "localhost:8000/a": "http://localhost:8000/a",
                 "two words": "https://duckduckgo.com/?q=two+words",
                 "traceleaf://desk": "traceleaf://desk"}
        for raw, expected in cases.items():
            with self.subTest(raw=raw):
                self.assertEqual(display_url(address_url(raw)), expected)
        for raw in ["", "file:///private", "javascript:alert(1)", "traceleaf://unknown", "https://"]:
            self.assertIsNone(address_url(raw))
