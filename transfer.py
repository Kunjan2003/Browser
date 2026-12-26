"""Bookmark files that every major browser can read and write."""
from html import escape
from html.parser import HTMLParser
from urllib.parse import urlsplit


class _Bookmarks(HTMLParser):
    def __init__(self):
        super().__init__()
        self.found, self.url, self.text = [], None, []

    def handle_starttag(self, tag, attrs):
        if tag == "a":
            self.finish()
            self.url, self.text = dict(attrs).get("href") or "", []

    def handle_data(self, data):
        if self.url is not None:
            self.text.append(data)

    def handle_endtag(self, tag):
        if tag == "a":
            self.finish()

    def finish(self):
        if self.url:
            try:
                parts = urlsplit(self.url)
                usable = parts.scheme in ("http", "https") and parts.hostname
            except ValueError:
                usable = False
            if usable:
                self.found.append((self.url, " ".join("".join(self.text).split()) or self.url))
        self.url = None


def read_bookmarks(html):
    parser = _Bookmarks()
    parser.feed(html)
    parser.finish()
    return parser.found


def write_bookmarks(rows):
    lines = [f'    <DT><A HREF="{escape(url)}">{escape(title)}</A>' for url, title in rows]
    return ("<!DOCTYPE NETSCAPE-Bookmark-file-1>\n<META HTTP-EQUIV=\"Content-Type\" CONTENT=\"text/html; charset=UTF-8\">\n"
            "<TITLE>Bookmarks</TITLE>\n<H1>Bookmarks</H1>\n<DL><p>\n" + "\n".join(lines) + "\n</DL><p>\n")
