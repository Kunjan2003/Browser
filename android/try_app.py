"""Drive the app on an emulator against dummy pages served from this computer (localhost on the emulator, through adb reverse)."""
import base64
import io
import json
import os
import re
import subprocess
import sys
import tempfile
import threading
import time
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import sync  # noqa: E402  the desktop app's own code, to prove that both read the same file
from vault import Box  # noqa: E402

APP = "io.github.kunjan2003.traceleaf"
SITE = "http://localhost:8099"
FILES = Path(tempfile.mkdtemp())
SHOTS = Path("shots")
RECEIVED = []
PAGES = {
    "login": "<form method=post action=/welcome><input id=user name=user autocomplete=username><input id=pass name=pass type=password><button id=go>Sign in</button></form>",
    "ads": "<p>Real story here</p><div class='dummy-ad'>AD BOX SHOWN</div><p id=t></p><script src=/ads/tracker.js></script>",
    "article": "<nav>Site menu links</nav><article><h1>Mango harvest breaks record</h1><p class=byline>By Asha Dummy</p>" + "<p>Farmers in the dummy valley picked more mangoes this year than ever before, and the packing sheds stayed open all night to keep up with them.</p>" * 8 + "</article>",
    "video": "<video id=v src=/clip.mp4 style='width:100%;height:220px'></video><button onclick='v.play()'>Play it</button>",
    "stream": "<button onclick=\"fetch('/master.m3u8').then(() => document.getElementById('s').textContent = 'Stream asked for')\">Start stream</button><p id=s></p>",
    "files": "<a href=/dummy-report.csv>Get report</a><p><button onclick=\"const a = document.createElement('a'); a.href = window.URL.createObjectURL(new Blob(['made here'], {type: 'text/plain'})); a.download = 'made.txt'; a.click()\">Make file</button>",
    "shop": "<input id=words aria-label='Search the shop'><button onclick=\"document.getElementById('r').textContent = 'Results for ' + words.value\">Find</button><p id=r></p>",
}


class Site(BaseHTTPRequestHandler):
    def reply(self, data, kind="text/html", status=200, extra=()):
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(data)))
        for header in extra:
            self.send_header(*header)
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        name = self.path.partition("?")[0].strip("/") or "home"
        file = FILES / name
        if file.is_file():
            data, asked = file.read_bytes(), re.fullmatch(r"bytes=(\d+)-(\d*)", self.headers.get("Range", ""))
            kind = {".mp4": "video/mp4", ".m3u8": "application/vnd.apple.mpegurl", ".ts": "video/mp2t"}[file.suffix]
            if asked:
                start, end = int(asked[1]), int(asked[2] or len(data) - 1)
                return self.reply(data[start:end + 1], kind, 206, [("Content-Range", f"bytes {start}-{end}/{len(data)}")])
            return self.reply(data, kind)
        if name == "dummy-report.csv":
            return self.reply(b"name,amount\nmango,3\n", "text/csv", extra=[("Content-Disposition", "attachment; filename=dummy-report.csv")])
        if name == "ads/tracker.js":
            return self.reply(b"document.getElementById('t').textContent = 'TRACKER RAN'", "text/javascript")
        body = PAGES.get(name, f"<h1>Dummy page {name}</h1><script>document.write('<p>script ran</p>')</script>")
        self.reply(f"<!doctype html><title>{name}</title><meta name=viewport content='width=device-width'>{body}".encode())

    def do_POST(self):
        data = self.rfile.read(int(self.headers["Content-Length"])).decode()
        if self.path.endswith("/chat/completions"):
            messages = json.loads(data)["messages"]
            if "operate a web page" in messages[0]["content"]:
                done = messages[-1]["content"].count('"result"')
                elements = messages[-1]["content"]
                box, button = (re.search(rf"^(\d+): \S+ {label}$", elements, re.M) for label in ("Search the shop", "Find"))
                step = [{"action": "type", "i": int(box[1]), "text": "mango", "why": "to search"}, {"action": "click", "i": int(button[1]), "why": "to start"},
                        {"action": "done", "answer": "The shop was searched."}][done]
                answer = json.dumps(step)
            else:
                answer = "Dummy summary of " + ("the mango page." if "mangoes" in messages[-1]["content"] else "something else.")
            return self.reply(json.dumps({"choices": [{"message": {"content": answer}}]}).encode(), "application/json")
        RECEIVED.append(data)
        self.reply(b"<title>welcome</title><h1>Welcome in</h1>")

    def log_message(self, *args):
        pass


def adb(*args, binary=False):
    return subprocess.run(["adb", *args], capture_output=True, text=not binary, timeout=120).stdout


def screen():
    adb("shell", "rm", "-f", "/sdcard/ui.xml")
    adb("shell", "uiautomator", "dump", "/sdcard/ui.xml")
    found = adb("shell", "cat", "/sdcard/ui.xml")
    if "t responding" in found and "Traceleaf" not in found:  # the slow emulator's own home screen
        at = place(found, "Wait", "text")
        if at:
            adb("shell", "input", "tap", *map(str, at))
    return found


def stop(why, found=""):
    shot("failed")
    texts = re.findall(r'(?:text|content-desc)="([^"]+)"', found)
    raise SystemExit(f"{why}\n--- on screen: {texts[:120]}\n--- app log\n" + "\n".join(adb("logcat", "-d", "-s", "Traceleaf", "AndroidRuntime:E", "chromium").splitlines()[-60:])
                     + f"\n--- crashes\n{adb('logcat', '-d', '-b', 'crash')[-5000:]}\n--- exits\n{adb('shell', 'dumpsys', 'activity', 'exit-info', APP)[:1500]}")


def refresh(found):
    """The emulator sometimes shows a page without describing it to the test; loading it again helps."""
    at = place(found, "Reload", "content-desc")
    if at:
        print("reloading", flush=True)
        adb("shell", "input", "tap", *map(str, at))
    return at


def wait(text, seconds=60, gone=False):
    end, found, tries = time.time() + seconds, "", 0
    while time.time() < end:
        found, tries = screen(), tries + 1
        if tries % 8 == 0:
            refresh(found)
        if found and (text.lower() in found.lower()) != gone:
            print("ok:", "no" if gone else "", text, flush=True)
            return found
        time.sleep(1)
    stop(f"{'Still' if gone else 'Not'} on screen: {text}", found)


def place(found, label, attribute):
    match = re.search(rf'<node [^>]*{attribute}="{re.escape(label)}"[^>]*bounds="\[(\d+),(\d+)\]\[(\d+),(\d+)\]"', found, re.I)
    if match:
        x1, y1, x2, y2 = map(int, match.groups())
        if x2 > x1 and y2 > y1:
            return (x1 + x2) // 2, (y1 + y2) // 2


def tap(label, attribute="(?:text|content-desc|hint)", seconds=45):
    label = label.replace("&", "&amp;")
    end, found, tries = time.time() + seconds, "", 0
    while time.time() < end:
        found, tries = screen(), tries + 1
        at = place(found, label, attribute)
        if at:
            print("tap:", label, flush=True)
            adb("shell", "input", "tap", *map(str, at))
            time.sleep(0.7)
            return
        if tries % 6 == 0 and refresh(found):
            time.sleep(3)
        elif tries % 3 == 0:  # it may be further down in a long panel
            adb("shell", "input", "swipe", "540", "2000", "540", "1300", "300")
        time.sleep(1)
    stop(f"Nothing to tap: {label}", found)


def tap_field(number):
    """Tap a field of the page by its order, since not every web engine tells Android the names of fields."""
    page = wait("Sign in").partition('class="android.webkit.WebView"')[2]
    x1, y1, x2, y2 = map(int, re.findall(r'class="android.widget.EditText"[^>]*bounds="\[(\d+),(\d+)\]\[(\d+),(\d+)\]"', page)[number])
    adb("shell", "input", "tap", str((x1 + x2) // 2), str((y1 + y2) // 2))
    time.sleep(0.7)


def write(text):
    adb("shell", "input", "text", text.replace(" ", "%s"))
    time.sleep(0.5)


def back():
    adb("shell", "input", "keyevent", "BACK")
    time.sleep(0.7)


def menu(item):
    tap("Menu")
    tap(item)


def view(path):
    adb("shell", "am", "start", "-a", "android.intent.action.VIEW", "-d", SITE + path, APP)


def shot(name):
    """Keep a picture; with PRINT_SHOTS also put a small copy in the log, for those who can only read that."""
    data = adb("exec-out", "screencap", "-p", binary=True)
    SHOTS.mkdir(exist_ok=True)
    (SHOTS / f"{name}.png").write_bytes(data)
    from PIL import Image
    picture = Image.open(io.BytesIO(data)).convert("RGB")
    if os.environ.get("PRINT_SHOTS"):
        small, out = picture.resize((360, picture.height * 360 // picture.width)), io.BytesIO()
        small.save(out, "JPEG", quality=55)
        print(f"SHOT {name} {base64.b64encode(out.getvalue()).decode()}", flush=True)
    return picture


def logged(text, seconds=60):
    end = time.time() + seconds
    while time.time() < end:
        line = next((line for line in adb("logcat", "-d", "-s", "Traceleaf").splitlines() if text in line), None)
        if line:
            print("ok:", line, flush=True)
            return line
        time.sleep(2)
    stop(f"Not in the log: {text}")


def ffmpeg(*args):
    subprocess.run(["ffmpeg", "-loglevel", "error", "-y", *map(str, args)], check=True)


# Dummy videos: one file, and one stream with two qualities.
for height in (720, 360):
    ffmpeg("-f", "lavfi", "-i", f"testsrc=size={height * 16 // 9}x{height}:rate=25:duration=16", "-f", "lavfi", "-i", "sine=duration=16", "-c:v", "libx264", "-preset", "veryfast",
           "-pix_fmt", "yuv420p", "-g", "50", "-c:a", "aac", "-movflags", "+faststart", FILES / f"{height}.mp4")
    ffmpeg("-i", FILES / f"{height}.mp4", "-c", "copy", "-hls_time", "4", "-hls_playlist_type", "vod", "-hls_segment_filename", FILES / f"{height}-%02d.ts", FILES / f"{height}.m3u8")
(FILES / "720.mp4").rename(FILES / "clip.mp4")
(FILES / "master.m3u8").write_text("#EXTM3U\n#EXT-X-STREAM-INF:BANDWIDTH=900000,RESOLUTION=640x360\n360.m3u8\n#EXT-X-STREAM-INF:BANDWIDTH=2500000,RESOLUTION=1280x720\n720.m3u8\n")
threading.Thread(target=ThreadingHTTPServer(("", 8099), Site).serve_forever, daemon=True).start()

print(adb("install", "-r", "-g", "android/app/build/outputs/apk/debug/app-debug.apk"))
adb("shell", "settings", "put", "secure", "immersive_mode_confirmations", "confirmed")
adb("shell", "settings", "put", "global", "hide_error_dialogs", "1")
adb("reverse", "tcp:8099", "tcp:8099")
engine = re.findall(r"Current WebView package.*?, ([\d.]+)\)", adb("shell", "dumpsys", "webviewupdate"))[0]
print("web engine", engine)
adb("shell", f"run-as {APP} sh -c 'mkdir -p files/filters && echo \"! dummy list\" > files/filters/9.txt && echo \"/ads/tracker.js\" >> files/filters/9.txt && echo \"##.dummy-ad\" >> files/filters/9.txt'")

print("== Home page")
adb("shell", "am", "start", "-n", APP + "/.MainActivity")
wait("Explore today")
wait("Add shortcut")
time.sleep(8)  # news arrives, when there is internet
shot("home")

print("== Search engines")
tap("Search engine")
tap("Google   @g")
wait('text="Google"')

print("== Tabs, bookmarks, split view")
view("/first")
wait("Dummy page first")
wait("script ran")
view("/second")
wait("Dummy page second")
tap("Tabs")
wait("● second")
shot("tabs")
tap("first")
wait("Dummy page first")
tap("Bookmark this page")
wait("Remove bookmark")
menu("Bookmarks")
wait(SITE + "/first")
back()
menu("Split view")
tap("second")
found = wait("Dummy page second")
if "Dummy page first" not in found:
    stop("Split view does not show both pages", found)
shot("split")
menu("Close split")

tap("Tabs")
tap("Options for second")
tap("New group")
tap("Group name")
write("Fruit")
back()
tap("OK")
tap("Tabs")
wait("Fruit (1)")
back()

print("== Downloads")
view("/files")
tap("Get report")
tap("Download")
time.sleep(4)
tap("Make file")
tap("Download")
time.sleep(4)
menu("Downloads")
found = wait("dummy-report.csv")
wait("Complete")
back()
if "mango,3" not in adb("shell", "cat", "/sdcard/Download/dummy-report.csv") or "made here" not in adb("shell", "cat /sdcard/Download/*.txt"):
    stop("The downloads are not right: " + adb("shell", "ls", "/sdcard/Download"))

print("== Ad blocking")
view("/ads")
found = wait("Real story here")
if "AD BOX SHOWN" in found or "TRACKER RAN" in found:
    stop("Ads were not blocked", found)
tap("Menu")
wait("Block ads on localhost (1 blocked)")
shot("menu")
back()

print("== Passwords")
view("/login")
tap_field(0)
write("asha")
tap_field(1)
write("dummy-Pass-1")
back()
tap("Sign in")
tap("Save")
tap("Master password")
write("mango tree 42")
tap("Repeat it")
write("mango tree 42")
back()
tap("Create")
time.sleep(8)
menu("Passwords")
wait("1 saved login,")
shot("passwords")
back()
view("/login")
wait("Sign in")
menu("Fill login")
wait('text="asha"')
tap("Sign in")
wait("Welcome in")
if RECEIVED[-1] != "user=asha&pass=dummy-Pass-1":
    stop(f"The filled login was wrong: {RECEIVED}")

print("== Reading mode")
view("/article")
wait("Mango harvest")
menu("Reading mode")
wait("Asha Dummy")
wait("Site menu links", 15, gone=True)
shot("reader")
back()

print("== AI with a dummy service")
menu("AI assistant")
tap("AI settings")
tap("Service: Claude (Anthropic)")
tap("Other OpenAI-compatible service")
tap("https://", "text")
adb("shell", "input", "keyevent", "123", *["67"] * 12)
write(SITE + "/v1")
tap("Model")
write("dummy")
back()
tap("Save service")
view("/article")
wait("Mango harvest")
tap("Summarise")
wait("Dummy summary of the mango page.")
shot("ai")
view("/shop")
wait('text="Find"')
tap("Ask about this page, or describe a task")
write("find mango")
back()
tap("Do it for me")
wait("Next step: Type “mango”")
tap("Approve step")
wait("Next step: Click “Find”")
tap("Approve step")
wait("The shop was searched.")
wait("Results for mango")
tap("Close AI assistant")

print("== Video player")  # the screen can only be read once a video has ended, since its clock keeps changing before that
view("/video")
tap("Play it")
time.sleep(6)
if len(shot("player").resize((60, 130)).getcolors(10000)) < 60:
    stop("The player shows no picture")
tap("Pop out", seconds=60)
time.sleep(3)
popped = "pinned" in adb("shell", "dumpsys", "activity", "activities").lower()
found = wait("Play it")  # the page is usable again beside the small window
print("popped out:", popped)
shot("popout")
if not popped:
    stop("The player did not pop out", found)
view("/stream")
tap("Start stream")
wait("Stream asked for")
tap("Play in Traceleaf player")
tap("Quality 720p", seconds=60)
tap("360p")
time.sleep(5)
shot("player-360")
wait("Quality 360p")
tap("Download")
tap("Download 360p")
logged("Saved stream 360p.mp4", 120)
adb("pull", "/sdcard/Download/stream 360p.mp4", str(FILES / "saved.mp4"))
facts = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=codec_name,height:format=duration", "-of", "csv=p=0", FILES / "saved.mp4"], capture_output=True, text=True).stdout.split()
print("saved video:", facts)
if "h264,360" not in facts or "aac" not in facts or not 15 < float(facts[-1]) < 18:
    stop("The saved stream is not right")
back()
if "Back to page" in screen():
    tap("Back to page")

print("== Sync with the desktop app's own code")
menu("Sync")
tap("Sync password, the same on every device")
write("shared mango 42")
back()
tap("Create a new sync file")
tap("Save", seconds=60)
found = ""
for attempt in range(30):
    found = adb("shell", "cat", "/sdcard/Download/traceleaf-sync.json")
    if found.startswith("{"):
        break
    time.sleep(2)
else:
    stop("No sync file was written", screen())
box, state = Box.unlock("shared mango 42", json.loads(found))
print("desktop reads:", list(state["bookmarks"]), list(state["logins"]), state["settings"]["engine"]["value"], list(state["tabs"]))
if SITE + "/first" not in state["bookmarks"] or state["settings"]["engine"]["value"] != "Google" or not any("asha" in key for key in state["logins"]):
    stop("The desktop app cannot read what the phone wrote")
stamp = sync.now()
state = sync.merge(state, {"bookmarks": {"https://desktop.example/": {"t": stamp, "gone": False, "value": "From my computer"}},
                           "tabs": {"Dummy PC": {"t": stamp, "gone": False, "value": [["https://pc.example/", "Open on the PC"]]}}})
(FILES / "traceleaf-sync.json").write_text(json.dumps(box.seal(state)))
# Written into the same file, as a cloud folder's own app does; replacing it confuses the emulator's Downloads app.
adb("push", str(FILES / "traceleaf-sync.json"), "/data/local/tmp/sync.json")
adb("shell", "cat /data/local/tmp/sync.json > /sdcard/Download/traceleaf-sync.json")
menu("Sync")
tap("Sync now")
wait("From my computer")  # on the bookmarks bar
menu("Other devices")
wait("Open on the PC")
back()

print("== Evidence trail")
view("/second")
wait("Dummy page second")
menu("Evidence trail")
tap("Capture this page")
tap("What did you expect? What did you observe?")
write("dummy note")
back()
tap("Save step")
menu("Evidence trail")
wait("dummy note")
tap("Export trail")
tap("Save", seconds=60)
time.sleep(5)
adb("pull", "/sdcard/Download/traceleaf-trail.zip", str(FILES / "trail.zip"))
with zipfile.ZipFile(FILES / "trail.zip") as report:
    print("trail:", report.namelist(), report.read("trail.json").decode())
    if "dummy note" not in report.read("index.html").decode() or len(report.read("images/step-001.png")) < 5000:
        stop("The exported trail is not right")

print("== Private tab")
menu("Private tab")
time.sleep(3)
found = screen()
if "Private window" in found:
    view("/first")
    print("ok: private tab opened")
    tap("Tabs")
    shot("private")
    tap("Close Private tab")
    back()
elif int(re.search(r"\d+", engine)[0]) > 125:
    stop("Private tabs should work here", found)
else:
    print("private tabs: not offered by this emulator's old web engine")

print("== Tabs and the chosen engine survive a restart")
view("/first")
wait("Dummy page first")
for attempt in range(3):
    adb("shell", "input", "keyevent", "HOME")
    time.sleep(3)
    adb("shell", "am", "force-stop", APP)
    time.sleep(2)
    adb("shell", "am", "start", "-n", APP + "/.MainActivity")
    wait("Dummy page first")
    wait('text="Google"')
print("Android app works.")
