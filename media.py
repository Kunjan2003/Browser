"""Finds the video a page is playing, serves it to the built-in player and saves it.

A relay on this computer fetches the video the way the page would (same referring page, cookies and browser name),
because the player itself cannot send those. DRM is never touched, and encrypted streams can be watched but not saved.
"""
import base64
import http.server
import os
import re
import secrets
import threading
import time
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urljoin, urlsplit

FILES = (".mp4", ".webm", ".m4v", ".mov", ".ogv", ".mkv")
PARTS = {"ts", "aac", "m4s", "mp4", "m4a", "m4v", "vtt", "mp3", "ac3", "ec3", "m3u8", "mpd", "webm", "mov", "ogv", "mkv", "key"}
OWN_PLAYER_ONLY = ("youtube.com", "youtube-nocookie.com", "youtu.be", "googlevideo.com", "netflix.com", "primevideo.com",
                   "hotstar.com", "jiohotstar.com", "disneyplus.com", "spotify.com")
MPD = "{urn:mpeg:dash:schema:mpd:2011}"


def on_site(host, sites=OWN_PLAYER_ONLY):
    return any(host == site or host.endswith("." + site) for site in sites)


def kind_of(url, is_media=False):
    """'hls', 'dash', 'file' or None for an address the page asked for."""
    path = urlsplit(url).path.lower()
    if path.endswith(".m3u8"):
        return "hls"
    if path.endswith(".mpd"):
        return "dash"
    return "file" if is_media and not path.endswith((".mp3", ".m4a", ".aac", ".ogg", ".oga", ".wav", ".flac", ".opus", ".ts", ".m4s")) else None


class Protected(Exception):
    pass


class Cookies:
    """A copy of the browser's cookies, so the relay can send each one only where it belongs.

    The engine announces a cookie that is set again with the same value only as removed, so removals are not
    trusted: a cookie stays until it expires, is replaced, or the user clears browsing data."""
    def __init__(self, store):
        self.kept, self.lock = {}, threading.Lock()
        store.cookieAdded.connect(self.add)
        store.loadAllCookies()

    def add(self, cookie):
        until = cookie.expirationDate()
        key = cookie.domain(), cookie.path() or "/", bytes(cookie.name().data())
        with self.lock:
            self.kept[key] = (bytes(cookie.value().data()), cookie.isSecure(), until.toSecsSinceEpoch() if until.isValid() else 0)

    def clear(self):
        with self.lock:
            self.kept.clear()

    def header(self, url):
        parts = urlsplit(url)
        host, path, found = parts.hostname or "", parts.path or "/", []
        with self.lock:
            for (domain, scope, name), (value, secure, until) in self.kept.items():
                fits = host == domain or domain.startswith(".") and (host == domain[1:] or host.endswith(domain))
                inside = path == scope or path.startswith(scope if scope.endswith("/") else scope + "/")
                if fits and inside and (not secure or parts.scheme == "https") and (not until or until > time.time()):
                    found.append(name + b"=" + value)
        return b"; ".join(found).decode("latin-1")


class Session:
    """How to ask for one page's videos."""
    def __init__(self, page, agent="", cookies=None):
        self.page, self.agent, self.cookies = page, agent, cookies
        self.id, self.made, self.used = secrets.token_urlsafe(12), {}, time.time()

    def headers(self, url):
        here, there = urlsplit(self.page), urlsplit(url)
        origin = f"{here.scheme}://{here.netloc}"
        same = (here.scheme, here.netloc) == (there.scheme, there.netloc)
        found = {"User-Agent": self.agent or "Mozilla/5.0", "Accept": "*/*"}
        if here.scheme == "http" or there.scheme == "https":
            found["Referer"] = self.page.split("#")[0] if same else origin + "/"
        if not same:
            found["Origin"] = origin
        cookies = self.cookies.header(url) if self.cookies else ""
        return found | ({"Cookie": cookies} if cookies else {})

    def open(self, url, span=None):
        if urlsplit(url).scheme not in ("http", "https"):
            raise ValueError("Not a web address")
        session = self

        class Follow(urllib.request.HTTPRedirectHandler):
            def redirect_request(self, request, *rest):
                new = super().redirect_request(request, *rest)
                if new:
                    # Work the headers out again, so cookies never travel to another site.
                    for name in ("Cookie", "Referer", "Origin"):
                        new.remove_header(name)
                    for name, value in session.headers(new.full_url).items():
                        new.add_header(name, value)
                return new
        request = urllib.request.Request(url, headers=self.headers(url) | ({"Range": span} if span else {}))
        return urllib.request.build_opener(Follow).open(request, timeout=30)

    def text(self, url):
        with self.open(url) as reply:
            return reply.read(4 * 1024 * 1024).decode("utf-8", "replace"), reply.geturl()


def is_playlist(kind, url):
    return "mpegurl" in (kind or "").lower() or urlsplit(url).path.lower().endswith(".m3u8")


def attributes(line):
    return {name: value.strip('"') for name, value in re.findall(r'([A-Z0-9-]+)=("[^"]*"|[^",]*)', line.partition(":")[2])}


class Relay:
    """Serves videos to the player on this computer only, at addresses that cannot be guessed."""
    def __init__(self):
        self.secret, self.sessions = secrets.token_urlsafe(24), {}
        relay = self

        class Handler(http.server.BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def do_GET(self):
                relay.answer(self)

            do_HEAD = do_GET

            def log_message(self, *args):
                pass
        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.server.daemon_threads = True
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.base = f"http://127.0.0.1:{self.server.server_port}/{self.secret}"

    def add(self, session):
        for old in [key for key, item in self.sessions.items() if time.time() - item.used > 6 * 3600]:
            del self.sessions[old]
        self.sessions[session.id] = session
        return session

    def link(self, session, url):
        name = urlsplit(url).path.rpartition("/")[2]
        ending = name.rpartition(".")[2].lower()
        safe = base64.urlsafe_b64encode(url.encode()).decode()
        return f"{self.base}/{session.id}/u/{safe}/v.{ending if ending in PARTS else 'ts'}"

    def text_link(self, session, text, ending):
        name = secrets.token_hex(6)
        session.made[name] = text
        return f"{self.base}/{session.id}/t/{name}/v.{ending}"

    def rewrite(self, session, text, base):
        """Point every address inside a playlist back at the relay."""
        lines = []
        for line in text.splitlines():
            if line.startswith("#"):
                line = re.sub(r'URI="([^"]+)"', lambda match: f'URI="{self.link(session, urljoin(base, match[1]))}"', line)
            elif line.strip():
                line = self.link(session, urljoin(base, line.strip()))
            lines.append(line)
        return "\n".join(lines) + "\n"

    def answer(self, handler):
        try:
            _, secret, name, kind, value, _ = handler.path.split("/", 5)
            session = self.sessions[name] if secrets.compare_digest(secret, self.secret) else None
            session.used = time.time()
            if kind == "t":
                return self.send(handler, session.made[value].encode(), "application/vnd.apple.mpegurl")
            url = base64.urlsafe_b64decode(value).decode()
        except (ValueError, KeyError, AttributeError):
            return handler.send_error(404)
        try:
            with session.open(url, handler.headers.get("Range")) as reply:
                if is_playlist(reply.headers.get("Content-Type"), reply.geturl()):
                    text = reply.read(4 * 1024 * 1024).decode("utf-8", "replace")
                    return self.send(handler, self.rewrite(session, text, reply.geturl()).encode(), "application/vnd.apple.mpegurl")
                handler.send_response(reply.status)
                for header in ("Content-Type", "Content-Length", "Content-Range", "Accept-Ranges"):
                    if reply.headers.get(header):
                        handler.send_header(header, reply.headers[header])
                if not reply.headers.get("Content-Length"):
                    handler.close_connection = True
                handler.send_header("Connection", "close" if handler.close_connection else "keep-alive")
                handler.end_headers()
                if handler.command == "GET":
                    while part := reply.read(65536):
                        handler.wfile.write(part)
        except urllib.error.HTTPError as error:
            handler.send_error(error.code)
        except (OSError, ValueError):
            handler.close_connection = True

    @staticmethod
    def send(handler, data, kind):
        handler.send_response(200)
        handler.send_header("Content-Type", kind)
        handler.send_header("Content-Length", str(len(data)))
        handler.end_headers()
        if handler.command == "GET":
            handler.wfile.write(data)


@dataclass
class Quality:
    label: str
    play: str        # relay address for the player
    height: int = 0


@dataclass
class Video:
    title: str
    kind: str
    qualities: list = field(default_factory=list)
    live: bool = False
    locked: bool = False  # encrypted: watch only

    @property
    def can_save(self):
        return not self.live and not self.locked

    def best(self, limit=1080):
        fits = [quality for quality in self.qualities if quality.height <= limit]
        return max(fits, key=lambda quality: quality.height) if fits else self.qualities[-1]


def check_playlist(video, text):
    for line in text.splitlines():
        if line.startswith(("#EXT-X-KEY", "#EXT-X-SESSION-KEY")):
            key = attributes(line)
            if key.get("METHOD", "NONE") != "NONE":
                if key["METHOD"] != "AES-128" or key.get("KEYFORMAT", "identity") != "identity":
                    raise Protected("This video is protected by DRM, so it plays only on its own site.")
                video.locked = True
    video.live = "#EXT-X-ENDLIST" not in text


def read_hls(relay, session, title, text, base):
    video, lines = Video(title, "hls"), [line.strip() for line in text.splitlines() if line.strip()]
    if not lines or not lines[0].lstrip("\ufeff").startswith("#EXTM3U"):
        raise ValueError("That is not a video playlist.")
    choices = {}
    for number, line in enumerate(lines[:-1]):
        if line.startswith("#EXT-X-STREAM-INF"):
            info = attributes(line)
            uri = next((later for later in lines[number + 1:] if not later.startswith("#")), None)
            height = int(re.sub(r".*x", "", info.get("RESOLUTION", "0")) or 0)
            rate = int(info.get("BANDWIDTH", "0") or 0)
            if uri and rate >= choices.get(height, (-1,))[0]:
                choices[height] = (rate, line, uri, info.get("AUDIO"))
    if not choices:
        check_playlist(video, text)
        video.qualities.append(Quality("Original", relay.link(session, base)))
        return video
    if len(choices) > 1:
        choices.pop(0, None)  # a sound-only version
    check_playlist(video, session.text(urljoin(base, next(iter(choices.values()))[2]))[0])
    for height, (rate, line, uri, group) in sorted(choices.items(), reverse=True):
        # A playlist holding one quality and its sound, since the player would otherwise choose by itself.
        sound = [item for item in lines if group and item.startswith("#EXT-X-MEDIA:") and attributes(item).get("TYPE") == "AUDIO"
                 and attributes(item).get("GROUP-ID") == group]
        plain = re.sub(r',(SUBTITLES|CLOSED-CAPTIONS|VIDEO)=("[^"]*"|[^",]*)', "", line)
        made = relay.rewrite(session, "\n".join(["#EXTM3U", "#EXT-X-VERSION:7", *sound, plain, uri]), base)
        video.qualities.append(Quality(f"{height}p" if height else "Original", relay.text_link(session, made, "m3u8"), height))
    return video


def seconds(text):
    match = re.fullmatch(r"P(?:(\d+)D)?T?(?:(\d+)H)?(?:(\d+)M)?(?:([\d.]+)S)?", text or "")
    return sum(float(value or 0) * size for value, size in zip(match.groups(), (86400, 3600, 60, 1))) if match else 0


def dash_playlist(part, item, base, length):
    """One DASH version rewritten as an HLS playlist, which is what the player understands."""
    template = item.find(MPD + "SegmentTemplate")
    template = part.find(MPD + "SegmentTemplate") if template is None else template
    names = {"RepresentationID": item.get("id", ""), "Bandwidth": item.get("bandwidth", "0")}

    def fill(pattern, **values):
        def swap(match):
            value = (names | values).get(match[1], "")
            return f"{int(value):0{match[2]}d}" if match[2] else str(value)
        return urljoin(base, re.sub(r"\$(\w+)(?:%0(\d+)d)?\$", swap, pattern).replace("$$", "$"))
    pieces, start = [], None
    if template is None:
        listed = item.find(MPD + "SegmentList")
        if listed is None:
            pieces = [(length, base)]
        else:
            first = listed.find(MPD + "Initialization")
            start = urljoin(base, first.get("sourceURL")) if first is not None and first.get("sourceURL") else None
            each = float(listed.get("duration", 0)) / float(listed.get("timescale", 1))
            pieces = [(each, urljoin(base, node.get("media", ""))) for node in listed.findall(MPD + "SegmentURL")]
    else:
        scale, number = float(template.get("timescale", 1)), int(template.get("startNumber", 1))
        start = fill(template.get("initialization")) if template.get("initialization") else None
        times = template.find(MPD + "SegmentTimeline")
        if times is not None:
            at = 0
            for node in times.findall(MPD + "S"):
                at, size, again = int(node.get("t", at)), int(node.get("d")), int(node.get("r", 0))
                if again < 0:
                    again = max(0, int((length * scale - at) / size + 0.999) - 1)
                for _ in range(min(again + 1, 50000 - len(pieces))):
                    pieces.append((size / scale, fill(template.get("media"), Number=number, Time=at)))
                    at, number = at + size, number + 1
        else:
            each = float(template.get("duration", 0)) / scale
            if each <= 0:
                raise ValueError("This stream's layout is not supported.")
            for step in range(min(int(length / each + 0.999), 50000)):
                pieces.append((each, fill(template.get("media"), Number=number + step, Time=int(step * each * scale))))
    longest = int(max(size for size, _ in pieces) + 1)
    lines = ["#EXTM3U", "#EXT-X-VERSION:7", f"#EXT-X-TARGETDURATION:{longest}", "#EXT-X-MEDIA-SEQUENCE:0", "#EXT-X-PLAYLIST-TYPE:VOD"]
    lines += [f'#EXT-X-MAP:URI="{start}"'] if start else []
    for size, url in pieces:
        lines += [f"#EXTINF:{size:.5f},", url]
    return "\n".join(lines + ["#EXT-X-ENDLIST"])


def read_dash(relay, session, title, text, base):
    if "<!ENTITY" in text:
        raise ValueError("Unsafe playlist")
    if "ContentProtection" in text:
        raise Protected("This video is protected by DRM, so it plays only on its own site.")
    root = ET.fromstring(text)
    if root.get("type") == "dynamic":
        raise ValueError("Live video of this kind plays only on its own site.")
    periods = root.findall(MPD + "Period")
    if len(periods) != 1:
        raise ValueError("This stream's layout is not supported.")

    def under(node, folder):
        place = node.find(MPD + "BaseURL")
        return urljoin(folder, (place.text or "").strip()) if place is not None else folder
    length = seconds(periods[0].get("duration") or root.get("mediaPresentationDuration"))
    folder, best = under(periods[0], under(root, base)), {"video": {}, "audio": {}}
    for part in periods[0].findall(MPD + "AdaptationSet"):
        for item in part.findall(MPD + "Representation"):
            what = " ".join(filter(None, (item.get("mimeType"), part.get("mimeType"), part.get("contentType"))))
            kind = next((name for name in best if name in what), None)
            if kind:
                height, rate = int(item.get("height") or part.get("height") or 0) if kind == "video" else 0, int(item.get("bandwidth") or 0)
                if rate >= best[kind].get(height, (-1,))[0]:
                    best[kind][height] = (rate, part, item)
    if not best["video"]:
        raise ValueError("No video was found in this playlist.")

    def link(choice):
        _, part, item = choice
        made = dash_playlist(part, item, under(item, under(part, folder)), length)
        return relay.text_link(session, relay.rewrite(session, made, base), "m3u8")
    video, sound = Video(title, "dash"), ""
    if best["audio"]:
        sound = f'#EXT-X-MEDIA:TYPE=AUDIO,GROUP-ID="a",NAME="Main",DEFAULT=YES,AUTOSELECT=YES,URI="{link(best["audio"][0])}"\n'
    for height, choice in sorted(best["video"].items(), reverse=True):
        size = f",RESOLUTION={choice[2].get('width') or height * 16 // 9}x{height}" if height else ""
        group = ',AUDIO="a"' if sound else ""
        made = f"#EXTM3U\n{sound}#EXT-X-STREAM-INF:BANDWIDTH={max(choice[0], 1)}{size}{group}\n{link(choice)}\n"
        video.qualities.append(Quality(f"{height}p" if height else "Original", relay.text_link(session, made, "m3u8"), height))
    return video


def resolve(relay, session, title, seen, sources=()):
    """Turn what the page asked for into one playable video. seen is [(kind, url)], oldest first."""
    files = [(label, url) for label, url in sources if kind_of(url, True) == "file"]
    if files:
        video = Video(title, "file")
        for label, url in dict((url, (label, url)) for label, url in files).values():
            size = re.search(r"(?<!\d)(\d{3,4})p?(?!\d)", label) or re.search(r"(?<!\d)(\d{3,4})p(?![a-z0-9])", urlsplit(url).path)
            height = int(size[1]) if size and 100 <= int(size[1]) <= 4320 else 0
            video.qualities.append(Quality(f"{height}p" if height else label or "Original", relay.link(session, url), height))
        video.qualities.sort(key=lambda quality: -quality.height)
        return video
    seen = [(kind_of(url), url) for _, url in sources if kind_of(url)] + list(seen)
    playlists, problem = [item for item in seen if item[0] in ("hls", "dash")], None
    fallback = None
    for kind, url in list(dict.fromkeys(reversed(playlists)))[:8]:
        try:
            text, base = session.text(url)
            video = (read_hls if kind == "hls" else read_dash)(relay, session, title, text, base)
        except Protected:
            raise
        except (OSError, ValueError, ET.ParseError) as error:
            problem = error
            continue
        if kind == "dash" or "#EXT-X-STREAM-INF" in text:
            return video
        fallback = fallback or video  # one quality's own playlist; keep looking for the full one
    if fallback:
        return fallback
    direct = [url for kind, url in seen if kind == "file"]
    if direct:
        return Video(title, "file", [Quality("Original", relay.link(session, direct[-1]))])
    raise ValueError(str(problem) if problem else "No video was found on this page.")


def file_name(title, ending):
    name = re.sub(r"\s+", " ", re.sub(r'[<>:"/\\|?*\x00-\x1f]', " ", title)).strip(" .")[:100]
    return (name or "video") + ending


def save(address, kind, path, report, stopped):
    """Write the video to path. report(done, total) shows progress; returns False when it was stopped."""
    path, part = Path(path), Path(str(path) + ".part")
    try:
        if kind == "file":
            with urllib.request.urlopen(address, timeout=60) as reply, open(part, "wb") as out:
                total, done = int(reply.headers.get("Content-Length") or 0), 0
                while data := reply.read(1 << 18):
                    if stopped():
                        return False
                    out.write(data)
                    done += len(data)
                    report(done, total)
                if total and done != total:
                    raise OSError("The connection was lost.")
        elif not remux(address, part, report, stopped):
            return False
        os.replace(part, path)
        return True
    finally:
        part.unlink(missing_ok=True)


def remux(address, part, report, stopped):
    """Join a stream's pieces into one MP4 without re-encoding, so quality is unchanged."""
    import av
    with av.open(address, timeout=60) as source, av.open(str(part), "w", format="mp4", options={"movflags": "+faststart"}) as out:
        chosen = [stream for stream in (source.streams.best("video"), source.streams.best("audio")) if stream]
        if not chosen:
            raise ValueError("The stream holds no video.")
        copies = {stream.index: out.add_stream_from_template(stream) for stream in chosen}
        total = (source.duration or 0) / 1000000
        first = None
        for packet in source.demux(chosen):
            if stopped():
                return False
            if packet.dts is None:
                continue
            at = float(packet.dts * packet.time_base)
            first = at if first is None else min(first, at)
            packet.stream = copies[packet.stream.index]
            out.mux(packet)
            report(min(at - first, total), total)
    return True
