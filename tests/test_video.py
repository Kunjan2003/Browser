"""The built-in player, against dummy video pages. Needs small test videos, which PyAV makes here."""
import tempfile
import threading
import unittest
from contextlib import suppress
from fractions import Fraction
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch
from urllib.parse import urlsplit

import av
from PySide6.QtCore import QEventLoop, QPoint, Qt, QTimer
from PySide6.QtMultimedia import QMediaPlayer
from PySide6.QtNetwork import QNetworkCookie
from PySide6.QtTest import QTest
from PySide6.QtWebEngineCore import QWebEngineProfile
from PySide6.QtWidgets import QFileDialog

import media
from browser import Browser
from player import SaveJob, State, clock
from test_browser import js

FILES = {}


def encoder():
    for name in ("libx264", "libopenh264", "h264_mf", "mpeg4"):
        with suppress(Exception):
            av.codec.Codec(name, "w")
            return name


def make(path, height, seconds=20, **options):
    """A clip whose colour shows its quality: 360p is red and 720p is green."""
    with av.open(str(path), "w", options=options) as out:
        video = out.add_stream(encoder(), rate=10)
        video.width, video.height, video.pix_fmt = height * 16 // 9, height, "yuv420p"
        video.gop_size, video.max_b_frames = 10, 0
        frame = av.VideoFrame(video.width, height, "rgb24")
        image = bytes((200, 20, 20) if height == 360 else (20, 180, 20))
        frame.planes[0].update((image * video.width).ljust(frame.planes[0].line_size, b"\0") * height)
        for number in range(seconds * 10):
            still = frame.reformat(format="yuv420p")
            still.pts, still.time_base = number, Fraction(1, 10)
            out.mux(video.encode(still))
        out.mux(video.encode())


def wait(check, seconds=15, state=None):
    """Like until, but with the normal event loop, which video needs."""
    loop, ticks = QEventLoop(), QTimer(interval=30)
    ticks.timeout.connect(lambda: check() and loop.quit())
    QTimer.singleShot(seconds * 1000, loop, loop.quit)
    ticks.start()
    loop.exec()
    ticks.stop()  # a failed test keeps this timer alive, and it must not touch a window that is gone
    if not check():
        raise AssertionError("Timed out: " + (state() if state else ""))


def pause(ms):
    loop = QEventLoop()
    QTimer.singleShot(ms, loop.quit)
    loop.exec()


class Site(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    asked = []

    def do_GET(self):
        path = urlsplit(self.path).path
        Site.asked.append((path, dict(self.headers)))
        pages = {
            "/file": "<title>File page</title><video id=v controls width=640 height=360><source src=/a360.mp4 label=360p><source src=/a720.mp4 label=720p></video>",
            "/stream": "<title>Stream page</title><button id=b>Play</button><script>b.onclick=()=>fetch('/hls/master.m3u8')</script>",
            "/framed": "<title>Framed page</title><iframe src=/file width=700 height=420></iframe>",
            "/advert": "<title>Advert page</title><video id=v muted autoplay width=640 height=360 src=/a360.mp4></video>",
            "/next": "<title>Next page</title>"}
        extra = {}
        if path in pages:
            data, kind, extra = pages[path].encode(), "text/html", {"Set-Cookie": "pass=yes; Path=/"}
        elif path.endswith(".mp4") and path[1:] in FILES and "pass=yes" not in self.headers.get("Cookie", ""):
            data, kind = b"sign in first", "text/plain"
            return self.send(403, data, kind)
        elif path == "/jump.mp4":
            return self.send(302, b"", "text/plain", {"Location": f"http://localhost:{self.server.server_port}/elsewhere"})
        elif path[1:] in FILES:
            data = FILES[path[1:]]
            kind = "application/vnd.apple.mpegurl" if path.endswith("m3u8") else "application/dash+xml" if path.endswith("mpd") else "video/mp4"
        else:
            return self.send(404, b"missing", "text/plain")
        span = self.headers.get("Range")
        if span and kind == "video/mp4":
            start, _, end = span.removeprefix("bytes=").partition("-")
            start, end = int(start), min(int(end or len(data) - 1), len(data) - 1)
            return self.send(206, data[start:end + 1], kind, {"Content-Range": f"bytes {start}-{end}/{len(data)}"})
        self.send(200, data, kind, extra)

    def send(self, status, data, kind, extra=None):
        with suppress(ConnectionError):
            self.send_response(status)
            for name, value in {"Content-Type": kind, "Content-Length": str(len(data)), "Accept-Ranges": "bytes", **(extra or {})}.items():
                self.send_header(name, value)
            self.end_headers()
            self.wfile.write(data)

    def log_message(self, *args):
        pass


class VideoTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.made = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        folder = Path(cls.made.name)
        for height in (360, 720):
            make(folder / f"a{height}.mp4", height)
            (folder / f"h{height}").mkdir()
            make(folder / f"h{height}" / "v.m3u8", height, hls_time="4", hls_list_size="0")
            for path in (folder / f"h{height}").iterdir():
                FILES[f"hls/{path.name.replace('v', f'v{height}_')}"] = path.read_bytes().replace(b"\nv", b"\nv%d_" % height) if path.suffix == ".m3u8" else path.read_bytes()
            FILES[f"a{height}.mp4"] = (folder / f"a{height}.mp4").read_bytes()
        FILES["hls/master.m3u8"] = (b"#EXTM3U\n#EXT-X-STREAM-INF:BANDWIDTH=300000,RESOLUTION=640x360\nv360_.m3u8\n"
                                    b"#EXT-X-STREAM-INF:BANDWIDTH=900000,RESOLUTION=1280x720\nv720_.m3u8\n")
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), Site)
        cls.server.daemon_threads = True
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()
        cls.site = f"http://127.0.0.1:{cls.server.server_port}"

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.made.cleanup()

    def setUp(self):
        Site.asked.clear()
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def window(self):
        win = Browser(self.root / "p", QWebEngineProfile())
        win.resize(1000, 700)
        win.show()
        self.addCleanup(self.finish, win)
        return win

    def finish(self, win):
        win.close()
        db = win.journal.db
        win.dispose()
        db.close()

    def visit(self, win, path, title):
        win.go(self.site + path)
        wait(lambda: win.view().title() == title and not win.view().page().isLoading())

    def click(self, win, x, y):
        """A real click, so the page sees that the user acted."""
        target = win.view().focusProxy() or win.view()
        for _ in range(20):  # a click before the page is on screen is ignored
            QTest.mouseClick(target, Qt.MouseButton.LeftButton, pos=QPoint(x, y))
            pause(150)
            if win.player or js(win.view(), "navigator.userActivation.hasBeenActive"):
                return
        self.fail("The page never noticed the click")

    def shown_height(self, player):
        frame = player.screen_area.videoSink().videoFrame()
        return frame.height() if frame.isValid() else 0

    def test_file_page_opens_in_our_player(self):
        win = self.window()
        self.visit(win, "/file", "File page")
        self.click(win, 5, 500)
        js(win.view(), "document.querySelector('video').play().catch(()=>0);1")
        wait(lambda: win.player and win.player.isVisible() and win.player.engine.position() > 500, state=lambda: str((win.seen, js(win.view(), "JSON.stringify([navigator.userActivation.hasBeenActive, "
             "document.querySelector('video').error?.code, document.querySelector('video').networkState, document.querySelector('video').paused])"), win.statusBar().text(),
             win.player and (win.player.engine.position(), win.player.engine.errorString(), str(win.player.engine.mediaStatus())))))
        player = win.player
        self.assertFalse(win.split.isVisible())
        self.assertEqual([quality.label for quality in player.video.qualities], ["720p", "360p"])
        wait(lambda: self.shown_height(player) == 720)
        self.assertTrue(win.view().page().isAudioMuted())
        player.engine.setPosition(9000)
        wait(lambda: player.engine.position() > 9200)
        player.pick(player.video.qualities[1])
        wait(lambda: self.shown_height(player) == 360 and player.engine.position() > 9000)
        self.assertLess(player.engine.position(), 14000, "the same moment, not the start")
        # The player belongs to its tab.
        win.new_tab()
        self.assertTrue(win.split.isVisible() and not player.isVisible())
        win.tabs.setCurrentIndex(0)
        self.assertTrue(player.isVisible())
        QTest.keyClick(player, Qt.Key.Key_Space)
        wait(lambda: player.engine.playbackState() == QMediaPlayer.PlaybackState.PausedState)
        win.escape()
        self.assertTrue(win.split.isVisible() and not player.isVisible())
        self.assertFalse(win.view().page().isAudioMuted())
        js(win.view(), "document.querySelector('video').play().catch(()=>0);1")
        pause(1500)
        self.assertFalse(player.isVisible(), "going back to the page is respected")

    def test_stream_quality_and_download(self):
        win = self.window()
        self.visit(win, "/stream", "Stream page")
        self.assertFalse(win.video_button.isVisible())
        js(win.view(), "b.click();1")
        wait(win.video_button.isVisible)
        win.play_video()
        wait(lambda: win.player and self.shown_height(win.player) == 720)
        player = win.player
        self.assertEqual([quality.height for quality in player.video.qualities], [720, 360])
        self.assertEqual(clock(player.engine.duration()), "0:20")
        target = self.root / "saved.mp4"
        with patch.object(QFileDialog, "getSaveFileName", return_value=(str(target), "")) as asked:
            job = player.save(player.video.qualities[1])
        self.assertIn("Stream page 360p.mp4", asked.call_args[0][2])
        wait(lambda: job.state() != State.DownloadInProgress)
        self.assertEqual((job.state(), job.interruptReasonString()), (State.DownloadCompleted, ""))
        with av.open(str(target)) as saved:
            self.assertEqual(saved.streams.video[0].height, 360)
            self.assertAlmostEqual(saved.duration / 1e6, 20, delta=0.5)
        self.assertFalse(Path(str(target) + ".part").exists())
        self.visit(win, "/next", "Next page")
        self.assertFalse(player.isVisible(), "leaving the page closes the player")

    def test_video_inside_a_frame(self):
        win = self.window()
        self.visit(win, "/framed", "Framed page")
        pause(700)
        self.click(win, 350, 200)
        wait(lambda: win.player and win.player.isVisible() and win.player.engine.position() > 200)

    def test_adverts_and_setting(self):
        win = self.window()
        self.visit(win, "/advert", "Advert page")
        pause(1500)
        self.assertIsNone(win.player, "silent videos that start by themselves stay on the page")
        win.journal.set_setting("own_player", False)
        self.visit(win, "/file", "File page")
        self.click(win, 5, 500)
        js(win.view(), "document.querySelector('video').play().catch(()=>0);1")
        pause(1500)
        self.assertIsNone(win.player)
        win.play_video()
        wait(lambda: win.player and win.player.isVisible())

    def test_pop_out_and_close_tab(self):
        win = self.window()
        self.visit(win, "/file", "File page")
        win.play_video()
        wait(lambda: win.player and win.player.engine.position() > 300)
        self.assertFalse(win.split.isVisible())
        win.player.engine.setPosition(8000)
        wait(lambda: win.player.engine.position() > 8200)
        for popped in (True, False, True, False):
            win.player.toggle_pop()
            player = win.player
            self.assertEqual((player.isWindow(), win.split.isVisible(), player.isVisible()), (popped, popped, True))
            wait(lambda: self.shown_height(player) == 720 and player.engine.position() > 8000)
        win.close_tab(0)
        self.assertFalse(player.isVisible())
        self.assertEqual(player.engine.playbackState(), QMediaPlayer.PlaybackState.StoppedState)

    def test_closing_the_popped_out_window(self):
        win = self.window()
        self.visit(win, "/file", "File page")
        win.play_video()
        wait(lambda: win.player and win.player.engine.position() > 300)
        win.player.toggle_pop()
        win.player.close()
        self.assertIsNone(win.player)
        self.assertFalse(win.view().page().isAudioMuted())
        win.play_video()
        wait(lambda: win.player and win.player.isVisible() and not win.player.isWindow() and win.player.engine.position() > 300)

    def test_own_player_sites(self):
        win = self.window()
        from PySide6.QtCore import QUrl
        win.media_found(QUrl("https://www.youtube.com/watch?v=x"), "https://r1.googlevideo.com/videoplayback", "file")
        win.media_found(QUrl("https://blog.example/"), "https://r1.googlevideo.com/videoplayback", "file")
        self.assertEqual(win.seen, [])
        self.assertFalse(media.on_site("notyoutube.com"))

    def session(self, page="/file"):
        relay = media.Relay()
        self.addCleanup(relay.server.shutdown)
        return relay, relay.add(media.Session(self.site + page, "Dummy agent"))

    def test_protected_and_live(self):
        relay, session = self.session()
        plain = "#EXTM3U\n#EXTINF:4,\nx.ts\n#EXT-X-ENDLIST\n"
        read = lambda text: media.read_hls(relay, session, "T", text, self.site + "/hls/x.m3u8")
        self.assertTrue(read(plain).can_save)
        self.assertTrue(read(plain.replace("#EXT-X-ENDLIST\n", "")).live)
        locked = read(plain.replace("#EXTINF", '#EXT-X-KEY:METHOD=AES-128,URI="k"\n#EXTINF'))
        self.assertTrue(locked.locked and not locked.can_save)
        for key in ('METHOD=SAMPLE-AES,URI="skd://x",KEYFORMAT="com.apple.streamingkeydelivery"', 'METHOD=SAMPLE-AES-CTR,URI="data:x"'):
            with self.assertRaises(media.Protected):
                read(plain.replace("#EXTINF", f"#EXT-X-KEY:{key}\n#EXTINF"))
        with self.assertRaises(media.Protected):
            media.read_dash(relay, session, "T", "<MPD><ContentProtection/></MPD>", self.site)

    def test_dash_becomes_a_playlist(self):
        relay, session = self.session()
        text = """<MPD xmlns="urn:mpeg:dash:schema:mpd:2011" type="static" mediaPresentationDuration="PT1M9.5S"><BaseURL>v/</BaseURL><Period>
            <AdaptationSet mimeType="video/mp4"><SegmentTemplate timescale="10" initialization="$RepresentationID$/i.mp4" media="$RepresentationID$/$Number%03d$.m4s" startNumber="5">
            <SegmentTimeline><S t="0" d="300" r="1"/><S d="95"/></SegmentTimeline></SegmentTemplate>
            <Representation id="lo" bandwidth="1" width="640" height="360"/><Representation id="hi" bandwidth="2" width="1280" height="720"/></AdaptationSet>
            <AdaptationSet contentType="audio"><Representation id="s" mimeType="audio/mp4" bandwidth="1"><SegmentTemplate duration="20" timescale="1" media="s-$Time$.m4s"/></Representation></AdaptationSet></Period></MPD>"""
        video = media.read_dash(relay, session, "T", text, self.site + "/x/m.mpd")
        self.assertEqual([quality.height for quality in video.qualities], [720, 360])
        made = "\n".join(session.made.values())
        found = {media.base64.urlsafe_b64decode(part).decode().removeprefix(self.site) for part in media.re.findall(r"/u/([^/]+)/", made)}
        self.assertEqual({name for name in found if "/hi/" in name}, {"/x/v/hi/i.mp4", "/x/v/hi/005.m4s", "/x/v/hi/006.m4s", "/x/v/hi/007.m4s"})
        self.assertEqual({name for name in found if "/s-" in name}, {f"/x/v/s-{at}.m4s" for at in (0, 20, 40, 60)})
        self.assertIn("#EXTINF:9.50000,", made)

    def test_relay_is_private(self):
        import urllib.error
        import urllib.request
        relay, session = self.session()
        link = relay.link(session, self.site + "/hls/master.m3u8")
        text = urllib.request.urlopen(link).read().decode()
        self.assertNotIn("\nv360", text)
        self.assertEqual(text.count(relay.base), 2)
        for bad in (link.replace(relay.secret, "guess"), relay.base + "/x/u/y/z", relay.base):
            with self.assertRaises(urllib.error.HTTPError):
                urllib.request.urlopen(bad)
        with self.assertRaises(ValueError):
            session.open("file:///etc/passwd")
        headers = Site.asked[-1][1]
        self.assertEqual((headers["Referer"], headers["User-Agent"]), (self.site + "/file", "Dummy agent"))

    def test_cookies_stay_home(self):
        relay, session = self.session()

        class Jar:
            def header(self, url):
                return "pass=yes" if "127.0.0.1" in url else ""
        session.cookies = Jar()
        with suppress(OSError):
            session.open(self.site + "/jump.mp4")
        path, headers = Site.asked[-1]
        self.assertEqual(path, "/elsewhere")
        self.assertNotIn("Cookie", headers)
        self.assertEqual(headers["Referer"], self.site + "/")

    def test_which_cookies_are_sent(self):
        class Store:
            cookieAdded = type("Signal", (), {"connect": lambda *_: None})()
            loadAllCookies = lambda self: None
        jar = media.Cookies(Store())
        for text, domain in (("a=1; Path=/", "shop.example"), ("b=2; Path=/video", ".shop.example"), ("c=3; Path=/; Secure", "shop.example"),
                             ("d=4; Path=/; Expires=Wed, 01 Jan 2020 00:00:00 GMT", "shop.example")):
            cookie = QNetworkCookie.parseCookies(text.encode())[0]
            cookie.setDomain(domain)
            jar.add(cookie)
        self.assertEqual(jar.header("http://shop.example/video/x"), "a=1; b=2")
        self.assertEqual(jar.header("https://cdn.shop.example/video"), "b=2")
        self.assertEqual(jar.header("https://shop.example/videos"), "a=1; c=3")
        self.assertEqual(jar.header("https://notshop.example/video"), "")
        jar.clear()
        self.assertEqual(jar.header("http://shop.example/"), "")

    def test_failed_and_stopped_downloads_leave_nothing(self):
        target = self.root / "x.mp4"
        win = self.window()
        job = SaveJob(win, self.site + "/missing.mp4", "file", target)
        wait(lambda: job.state() == State.DownloadInterrupted)
        self.assertIn("404", job.interruptReasonString())
        self.assertFalse(media.save(self.site + "/hls/v360_.m3u8", "hls", target, lambda *_: None, lambda: True))
        self.assertEqual([path.name for path in self.root.iterdir() if path.name.startswith("x.mp4")], [])

    def test_names(self):
        self.assertEqual(media.file_name('A/B: "C"? <x>\n', ".mp4"), "A B C x.mp4")
        self.assertEqual(media.file_name("???", ".mp4"), "video.mp4")
        self.assertEqual(media.kind_of("https://x/a.M3U8?t=1"), "hls")
        self.assertIsNone(media.kind_of("https://x/seg1.ts", True))
        self.assertIsNone(media.kind_of("https://x/app.js"))


if __name__ == "__main__":
    unittest.main()
