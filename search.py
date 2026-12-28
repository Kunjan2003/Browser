"""Search engines and address-bar parsing. %s in a template is the encoded query."""
import ipaddress
import json
import re
from pathlib import Path
from urllib.parse import quote_plus

from PySide6.QtCore import QUrl

# name, @keyword, template, group
ENGINES = [tuple(row) for row in json.loads((Path(__file__).resolve().parent / "assets" / "engines.json").read_text("utf-8"))]
DEFAULT = "DuckDuckGo"
SHARED = json.loads((Path(__file__).resolve().parent / "assets" / "home.json").read_text("utf-8"))
COMPARE = SHARED["compare"]
ASSISTANTS = dict(SHARED["assistants"])
REFUSED = re.compile(r"^(javascript|data|file|blob|vbscript|about|chrome|view-source|traceleaf):|^[a-z][a-z0-9+.-]*://", re.I)


def search_url(template, query):
    return QUrl(template.replace("%s", quote_plus(query)))


def valid_template(template):
    return template.count("%s") == 1 and bool(re.match(r"^https?://[^\s/%]+/", template))


def split_keyword(text, engines):
    """Return (engine, query) for '@yt lofi beats', otherwise None."""
    match = re.match(r"^@(\S+)\s+(.+)$", text.strip(), re.S)
    if match:
        for engine in engines:
            if engine[1] == match[1].lower():
                return engine, match[2].strip()
    return None


def site_url(text):
    """Return a QUrl when the text is an address, None when it is a search phrase."""
    if re.match(r"^https?://", text, re.I):
        return QUrl(text)
    if re.search(r"\s", text):
        return None
    if re.match(r"^localhost(?:[:/?#]|$)|^\[::1\](?:[:/?#]|$)", text, re.I):
        return QUrl("http://" + text)
    host = re.match(r"^([^\s/:?#@]+\.[^\s/:?#@]+?)\.?(?::\d+)?(?:[/?#].*)?$", text)
    if not host:
        return None
    try:
        address = ipaddress.IPv4Address(host[1])
        # Routers and development servers on a private network rarely have TLS.
        return QUrl(("http://" if address.is_private else "https://") + text)
    except ValueError:
        if host[1].rpartition(".")[2].isdigit():
            return None  # 3.14 is a number, not a host
    return QUrl("https://" + text)
