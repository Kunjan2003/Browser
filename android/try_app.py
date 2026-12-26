"""Drive the app on an emulator against dummy pages served from this computer (10.0.2.2 on the emulator)."""
import re
import subprocess
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

APP = "io.github.kunjan2003.traceleaf"
SITE = "http://10.0.2.2:8099"


class Site(BaseHTTPRequestHandler):
    def do_GET(self):
        name = self.path.strip("/") or "home"
        data = f"<title>{name}</title><meta name=viewport content='width=device-width'><h1>Dummy page {name}</h1><script>document.write('<p>script ran</p>')</script>".encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *args):
        pass


def adb(*args):
    return subprocess.run(["adb", *args], capture_output=True, text=True, timeout=90).stdout


def screen():
    adb("shell", "uiautomator", "dump", "/sdcard/ui.xml")
    return adb("shell", "cat", "/sdcard/ui.xml")


def wait(text, seconds=90):
    end = time.time() + seconds
    while time.time() < end:
        found = screen()
        if text in found:
            print("ok:", text)
            return found
        time.sleep(2)
    raise SystemExit(f"Not on screen: {text}\n{found[:3000]}\n--- crashes\n{adb('logcat', '-d', '-b', 'crash')}"
                     f"\n--- exits\n{adb('shell', 'dumpsys', 'activity', 'exit-info', APP)[:4000]}"
                     f"\n--- activity\n{adb('logcat', '-d', '-b', 'events', '-t', '80')}")


def tap(label):
    match = re.search(rf'<node [^>]*(?:text|content-desc)="{re.escape(label)}"[^>]*bounds="\[(\d+),(\d+)\]\[(\d+),(\d+)\]"', wait(label))
    x1, y1, x2, y2 = map(int, match.groups())
    adb("shell", "input", "tap", str((x1 + x2) // 2), str((y1 + y2) // 2))


def view(path):
    adb("shell", "am", "start", "-a", "android.intent.action.VIEW", "-d", SITE + path, APP)


threading.Thread(target=ThreadingHTTPServer(("", 8099), Site).serve_forever, daemon=True).start()
print(adb("install", "-r", "android/app/build/outputs/apk/debug/app-debug.apk"))
adb("shell", "am", "start", "-n", APP + "/.MainActivity")
wait("Your field desk.")
tap("Search engine")
wait("Google   @g")
tap("Google   @g")
wait('text="Google"')
view("/first")
wait("Dummy page first")
wait("script ran")
view("/second")
wait("Dummy page second")
tap("Tabs")
wait("● second")
tap("first")
wait("Dummy page first")
tap("Menu")
tap("Bookmark this page")
tap("Menu")
tap("Bookmarks")
wait(SITE + "/first")
adb("shell", "input", "keyevent", "BACK")
# Tabs and the chosen engine survive a restart.
for attempt in range(5):
    adb("shell", "input", "keyevent", "HOME")
    time.sleep(3)
    adb("shell", "am", "force-stop", APP)
    time.sleep(2)
    adb("shell", "am", "start", "-n", APP + "/.MainActivity")
    wait("Dummy page first")
    wait('text="Google"')
    time.sleep(3)
    wait("Dummy page first", 10)
print("Android app works.")
