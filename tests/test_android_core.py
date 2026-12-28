"""The Android app's logic must give the same answers as the desktop app's. Needs a Java compiler and org.json."""
import json
import os
import shutil
import subprocess
import tempfile
import threading
import unittest
from datetime import date
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import adblock

import ai
import home
import media
import sync
import transfer
import vault
from browser import address_url
from search import ENGINES, search_url, split_keyword, valid_template

ROOT = Path(__file__).resolve().parent.parent
JAR = os.environ.get("ORG_JSON_JAR", "/usr/share/java/com.android.json-android-10.0.0.jar")
LIST = """[Adblock Plus 2.0]
! comment
||ads.example^
||cdn.example/banner.$image,third-party
@@||ads.example/ok.js
/adframe/*
-advert-$script,domain=news.example|~sport.news.example
|https://exact.example/a|
||wild.example/*/track^
.com/ads.js?
||case.example/Path$match-case
||first.example^$~third-party
/^https?:\\/\\/[a-z]{8}\\.example\\/x/$script
||skip.example^$redirect=noop.js
@@||quiet.example^$generichide
&ad_slot=
||num.example^$xmlhttprequest,websocket
||not.example^$~image
shop.example,mall.example##.promo
~safe.example##.sponsor
##.ad-box
###ad-top
##.ad-box > .inner
##a[href^="https://click."]
shop.example#@#.ad-box
news.example#?#.x:-abp-has(.y)
"""


@unittest.skipUnless(shutil.which("javac") and Path(JAR).exists(), "needs javac and org.json")
class AndroidCoreTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        core = ROOT / "android/app/src/main/java/io/github/kunjan2003/traceleaf/core"
        subprocess.run(["javac", "-nowarn", "-encoding", "UTF-8", "-cp", JAR, "-d", cls.tmp.name, *map(str, core.glob("*.java")), str(ROOT / "android/check/Check.java")],
                       check=True, capture_output=True)
        cls.java = subprocess.Popen(["java", "-Xmx700m", "-Dfile.encoding=UTF-8", "-cp", cls.tmp.name + os.pathsep + JAR, "Check"], stdin=subprocess.PIPE,
                                    stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, encoding="utf-8")

    @classmethod
    def tearDownClass(cls):
        cls.java.stdin.close()
        cls.java.wait(10)
        cls.java.stdout.close()
        cls.tmp.cleanup()

    def raw(self, what, *data):
        self.java.stdin.write(json.dumps([what, list(data)]) + "\n")
        self.java.stdin.flush()
        return json.loads(self.java.stdout.readline())

    def ask(self, what, *data):
        reply = self.raw(what, *data)
        self.assertIn("ok", reply, (what, reply))
        return reply["ok"]

    def test_address_bar(self):
        for text in ("two words", "example.org", "https://a.example/?q=1", "localhost:8000/x", "192.168.1.1", "172.20.1.1:81/a", "8.8.8.8", "3.14", "1.2.3", "999.1.1.1",
                     "site:github.com qt", "define:entropy", "c++ & c# 100%", "javascript:alert(1)", "file:///etc/passwd", "data:text/html,x", "about:blank", "ftp://x.example",
                     "@yt lofi beats", "@YT Cats", "@nobody hello", "@g", "ગુજરાતી સમાચાર", "node.js", "a@b.example", "[::1]:80", "https://", "x.example/a b", "~tilde*star", "",
                     "example.org.", "chrome://settings", "10.0.0.1", "0.0.0.0", "01.2.3.4", "what is node.js?"):
            found = split_keyword(text, ENGINES)
            url = search_url(found[0][2], found[1]) if found else address_url(text, ENGINES[1][2])
            answer = self.ask("resolve", text, ENGINES)
            same = lambda value: bytes(vault_url(value).toEncoded()).decode() if value else None
            self.assertEqual(same(answer), bytes(url.toEncoded()).decode() if url is not None else None, text)
        for template in ("https://a.example/?q=%s", "javascript:%s", "https://%s/", "https://a.example/%s/%s", "http://a.example/%s"):
            self.assertEqual(self.ask("template", template), valid_template(template), template)

    def test_encryption_both_ways(self):
        value = {"logins": {'["https://a.example", "ગુ"]': {"password": "p\"\\é😀", "t": "x", "gone": False}}, "keys": {}}
        for password in ("correct horse 42", "પાસવર્ડ 12345"):
            for cost in (2 ** 14, 2 ** 17):
                self.assertEqual(self.ask("open", password, vault.Box(password, cost=cost).seal(value)), value)
                self.assertEqual(vault.Box.unlock(password, self.ask("seal", password, cost, value))[1], value)
        self.assertIn("WrongPassword", self.raw("open", "wrong", vault.Box("right", cost=2 ** 14).seal(value))["error"])

    def test_logins(self):
        for url in ("https://bank.example/login?x=1", "http://a.example:80/", "https://a.example:8443", "file:///x", "https://U:p@B.example/", "javascript:1", "https://", "https://a.example/a b|c", ""):
            self.assertEqual(self.ask("origin", url), vault.origin_of(url), url)
        text = '\ufeffname,url,username,password,note\nShop,https://shop.example/in,ravi,"p,w""1",\nTwo,https://b.example,,x,"a\nb"\nApp,android://x@app/,a,b,\nEmpty,https://e.example/,x,,\n'
        box = vault.Vault(None)
        box.items, box.save = {"logins": {}, "keys": {}}, lambda: None
        count = box.import_csv(text)
        found = self.ask("vault", text)
        self.assertEqual((found["count"], found["rows"], sorted(found["keys"])), (count, [list(row) for row in box.logins()], sorted(box.items["logins"])))

    def test_sync_rules(self):
        item = lambda when, value, gone=False: {"t": when, "gone": gone, "value": value}
        one = {"bookmarks": {"a": item("1", "A"), "b": item("2", "B"), "c": item("", "é")}, "settings": {"engines": item("5", [["X", "x", "u", "Mine"]])}}
        two = {"bookmarks": {"a": item("2", "", True), "b": item("1", "old"), "c": item("", "z")}, "logins": {"k": {"password": "p", "t": "1", "gone": False}}, "tabs": {}}
        self.assertEqual(self.ask("merge", one, two), sync.merge(one, two))
        self.assertEqual(self.ask("merge", two, one), sync.merge(two, one))
        for value in ({"b": [1, True, None, "é\n\"\\/😀"], "a": {"z": 1, "y": ""}}, "x", [[]]):
            self.assertEqual(self.ask("json", value), json.dumps(value, sort_keys=True))

    def test_bookmark_files(self):
        rows = [["https://a.example/?x=1&y=2", 'Tea & "Snacks" <1> \'q\''], ["https://b.example/", "ગુજરાતી"]]
        self.assertEqual(self.ask("write_bookmarks", rows), transfer.write_bookmarks(rows))
        chrome = """<DL><p><DT><H3>Bar</H3><DL><p><DT><A HREF="https://c.example/" ICON="data:x">C <b>site</b> &#39;x&#39;</A>
            <DT><A HREF="javascript:alert(1)">Bad</A><DT><A HREF="https://e.example/"></A><DT><A HREF="file:///x">Local</A></DL></DL>"""
        for text in (transfer.write_bookmarks(rows), chrome):
            self.assertEqual(self.ask("read_bookmarks", text), [list(row) for row in transfer.read_bookmarks(text)])

    def compare_filters(self, text, urls, pages):
        rules = adblock.FilterSet()
        rules.add_filter_list(text)
        engine = adblock.Engine(rules)
        self.ask("lists", text)
        asks = [[url, page, kind] for url in urls for page in pages for kind in ("script", "image", "xmlhttprequest", "subdocument")]
        names = {"subdocument": "sub_frame"}
        ours = self.ask("blocks", *asks)
        theirs = [engine.check_network_urls(url, page, names.get(kind, kind)).matched for url, page, kind in asks]
        return engine, [(ask, mine, right) for ask, mine, right in zip(asks, ours, theirs) if mine != right], len(asks)

    def test_ad_rules(self):
        urls = ["https://ads.example/x.js", "https://sub.ads.example/ok.png", "https://ads.example/ok.js", "https://notads.example/", "https://cdn.example/banner.png",
                "https://x.example/adframe/1", "https://y.example/big-advert-1.js", "https://exact.example/a", "https://exact.example/ab", "https://wild.example/a/b/track?x",
                "https://wild.example/track", "https://z.com/ads.js?1", "https://case.example/Path", "https://case.example/path", "https://first.example/x",
                "https://abcdefgh.example/x", "https://skip.example/x", "https://q.example/?a=1&ad_slot=2", "https://num.example/x", "https://not.example/x", "https://plain.example/app.js"]
        pages = ["https://news.example/", "https://sport.news.example/a", "https://first.example/", "https://cdn.example/"]
        engine, different, _ = self.compare_filters(LIST, urls, pages)
        self.assertEqual(different, [])
        for page in ("https://shop.example/", "https://news.example/", "https://quiet.example/", "https://safe.example/", "https://a.mall.example/"):
            found = engine.url_cosmetic_resources(page)
            self.assertEqual(self.ask("hidden", page), sorted(found.hide_selectors), page)
            if not found.generichide:
                self.assertEqual(self.ask("boxes", page, ["ad-box", "sponsor", "other"], ["ad-top"]),
                                 sorted(set(engine.hidden_class_id_selectors(["ad-box", "sponsor", "other"], ["ad-top"], found.exceptions))), page)

    def test_streams(self):
        base = "https://v.example/a/master.m3u8?t=1"
        master = ('#EXTM3U\n#EXT-X-MEDIA:TYPE=AUDIO,GROUP-ID="a",NAME="M",URI="s/a.m3u8"\n#EXT-X-MEDIA:TYPE=SUBTITLES,GROUP-ID="t",NAME="E",URI="t.m3u8"\n'
                  '#EXT-X-STREAM-INF:BANDWIDTH=1,RESOLUTION=640x360,AUDIO="a",SUBTITLES="t"\nlo.m3u8\n#EXT-X-STREAM-INF:BANDWIDTH=2,RESOLUTION=640x360,AUDIO="a"\nmid.m3u8\n'
                  '#EXT-X-STREAM-INF:BANDWIDTH=9,RESOLUTION=1920x1080,AUDIO="a"\n/hi.m3u8\n#EXT-X-STREAM-INF:BANDWIDTH=1,CODECS="mp4a"\nsound.m3u8\n')
        plain = "#EXTM3U\n#EXTINF:4,\nx.ts\n#EXT-X-ENDLIST\n"
        self.assertEqual(self.ask("sample", master, base), "https://v.example/a/lo.m3u8")
        video = self.ask("hls", master, base, plain)
        self.assertEqual([row[:2] for row in video["qualities"]], [["1080p", 1080], ["360p", 360]])
        self.assertIn('URI="https://v.example/a/s/a.m3u8"', video["qualities"][1][2])
        self.assertTrue(video["qualities"][1][2].endswith("https://v.example/a/mid.m3u8\n"))
        self.assertNotIn("SUBTITLES", video["qualities"][1][2])
        self.assertTrue(self.ask("hls", plain.replace("#EXT-X-ENDLIST\n", ""), base, None)["live"])
        self.assertTrue(self.ask("hls", plain.replace("#EXTINF", '#EXT-X-KEY:METHOD=AES-128,URI="k"\n#EXTINF'), base, None)["locked"])
        self.assertIn("Protected", self.raw("hls", plain.replace("#EXTINF", '#EXT-X-KEY:METHOD=SAMPLE-AES,URI="k"\n#EXTINF'), base, None)["error"])
        mpd = """<?xml version="1.0"?><MPD xmlns="urn:mpeg:dash:schema:mpd:2011" type="static"><Period><AdaptationSet mimeType="video/mp4"><SegmentTemplate media="$Number$.m4s"/>
            <Representation id="lo" bandwidth="1" height="360"/><Representation id="hi" bandwidth="2" height="720"/></AdaptationSet>
            <AdaptationSet contentType="audio"><Representation id="s" bandwidth="1"/></AdaptationSet></Period></MPD>"""
        video = self.ask("dash", mpd, "https://v.example/d/m.mpd")
        self.assertEqual([row[1] for row in video["qualities"]], [720, 360])
        made = home.ET.fromstring(video["qualities"][0][2])
        self.assertEqual([node.get("id") for node in made.iter(media.MPD + "Representation")], ["hi", "s"])
        self.assertEqual(made.find(media.MPD + "BaseURL").text, "https://v.example/d/m.mpd")
        self.assertIn("Protected", self.raw("dash", mpd.replace("<Period>", "<Period><ContentProtection/>"), base)["error"])
        for url, seen in (("https://x/a.M3U8?t=1", False), ("https://x/a.mpd", False), ("https://x/v?id=1", True), ("https://x/seg1.ts", True), ("https://x/app.js", False), ("https://x/s.mp3", True)):
            self.assertEqual(self.ask("kind", url, seen), str(media.kind_of(url, seen)).replace("None", "null"))
        for title in ('A/B: "C"? <x>\n', "???", " .hidden. ", "ગુજરાતી વિડિઓ"):
            self.assertEqual(self.ask("name", title), media.file_name(title, ".mp4"))
        for host in ("m.youtube.com", "notyoutube.com", "netflix.com", "a.example"):
            self.assertEqual(self.ask("own", host), media.on_site(host))

    def test_home_page_data(self):
        rss = """<?xml version="1.0"?><rss xmlns:media="http://search.yahoo.com/mrss/"><channel><title>Feed</title>
            <item><title>Dummy &amp;amp; first &lt;b&gt;story&lt;/b&gt;</title><link>https://n.example/1</link><description>&lt;p&gt;Short  text&lt;/p&gt;</description>
            <pubDate>Mon, 28 Dec 2026 06:00:00 GMT</pubDate><media:content width="90" url="https://n.example/s.png"/><media:thumbnail width="240" url="https://n.example/ace/standard/240/t.png"/></item>
            <item><title><![CDATA[Two’s]]></title><link>https://n.example/2</link><pubDate>Mon, 28 Dec 2026 11:30:00 +0530</pubDate></item>
            <item><title>Bad link</title><link>javascript:alert(1)</link></item></channel></rss>"""
        self.assertEqual(self.ask("feed", rss), [dict(row, when=int(row["when"])) for row in home.read_feed(rss.encode(), "Dummy")])
        self.assertIn("Unsafe", self.raw("feed", '<!DOCTYPE x [<!ENTITY a "b">]><rss/>')["error"])
        for day in (date(2026, 12, 28), date(2027, 1, 1), date(2027, 1, 2)):
            self.assertEqual(self.ask("explore", home.EXPLORE, day.toordinal(), f"{day:%B}_{day.day}"), home.explore(day))

    def test_ai(self):
        page = {"url": "https://a.example/é", "title": 'T "q"', "text": "body", "elements": [{"i": 0, "kind": "button", "label": "Go"}, {"i": 1, "kind": "input:text", "label": ""}]}
        self.assertEqual(self.ask("rules"), [ai.READ_RULES, ai.ACT_RULES, list(media.OWN_PLAYER_ONLY)])
        self.assertEqual(self.ask("page", page, "Hi"), ai.page_message(page, "Hi"))
        for text in ('Sure: {"action":"click","i":0,"why":"w"}', '{"action":"type","i":1,"text":"x"}', '{"action":"scroll"}', '{"action":"open","url":"https://b.example"}', '{"action":"done","answer":"ok"}',
                     "no", '{"action":"click","i":5}', '{"action":"click","i":true}', '{"action":"open","url":"file:///etc"}', '{"action":"type","i":0}', '{"action":"run"}', "[1]", '{"action":"click","i":-1}'):
            try:
                step = ai.parse_step(text, page)
            except ValueError as error:
                self.assertIn(str(error), self.raw("step", text, page)["error"], text)
            else:
                self.assertEqual(self.ask("step", text, page), step)
                if step["action"] != "done":
                    self.assertEqual(self.ask("describe", step, page), ai.describe(step, page))

    def test_services(self):
        class Service(BaseHTTPRequestHandler):
            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                if self.headers.get("x-api-key") == "good":
                    return self.reply(200, {"content": [{"type": "text", "text": "Claude: " + body["messages"][-1]["content"]}], "stop_reason": "end_turn"})
                if self.headers.get("Authorization") == "Bearer good":
                    return self.reply(200, {"choices": [{"message": {"content": body["messages"][0]["role"]}}]})
                self.reply(401, {"error": {"message": "invalid key"}})

            def do_GET(self):
                self.reply(200, {"results": [{"name": "Rajkot", "latitude": 22.3, "longitude": 70.8}], "current": {"temperature_2m": 24.4, "weather_code": 0},
                                 "daily": {"temperature_2m_max": [29.1], "temperature_2m_min": [13.6]}})

            def reply(self, status, value):
                data = json.dumps(value).encode()
                self.send_response(status)
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def log_message(self, *args):
                pass
        server = ThreadingHTTPServer(("127.0.0.1", 0), Service)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        site = f"http://127.0.0.1:{server.server_port}"
        say = [{"role": "user", "content": "hello"}]
        self.assertEqual(self.ask("chat", {"kind": "anthropic", "url": site, "model": "m"}, "good", "rules", say), "Claude: hello")
        self.assertEqual(self.ask("chat", {"kind": "openai", "url": site + "/v1/", "model": "m"}, "good", "rules", say), "system")
        self.assertIn("401: invalid key", self.raw("chat", {"kind": "anthropic", "url": site, "model": "m"}, "bad", "", say)["error"])
        self.assertIn("https", self.raw("chat", {"kind": "openai", "url": "http://ai.example", "model": "m"}, "good", "", say)["error"])
        sky = {str(code): list(look) for code, look in home.SKY.items()}
        found = self.ask("weather", "Rajkot", sky, site + "/p", site + "/f")
        self.assertEqual({key: value for key, value in found.items() if key != "at"}, {key: value for key, value in home.weather("Rajkot", site + "/p", site + "/f").items() if key != "at"})


def vault_url(text):
    from PySide6.QtCore import QUrl
    return QUrl(text)


if __name__ == "__main__":
    unittest.main()
