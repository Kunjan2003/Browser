"""Search engines and address-bar parsing. %s in a template is the encoded query."""
import ipaddress
import re
from urllib.parse import quote_plus

from PySide6.QtCore import QUrl

# name, @keyword, template, group
ENGINES = [
    ("DuckDuckGo", "d", "https://duckduckgo.com/?q=%s", "Web"),
    ("Google", "g", "https://www.google.com/search?q=%s", "Web"),
    ("Bing", "b", "https://www.bing.com/search?q=%s", "Web"),
    ("Brave Search", "br", "https://search.brave.com/search?q=%s", "Web"),
    ("Yahoo", "y", "https://search.yahoo.com/search?p=%s", "Web"),
    ("Startpage", "sp", "https://www.startpage.com/sp/search?query=%s", "Web"),
    ("Ecosia", "e", "https://www.ecosia.org/search?q=%s", "Web"),
    ("Qwant", "q", "https://www.qwant.com/?q=%s", "Web"),
    ("Mojeek", "m", "https://www.mojeek.com/search?q=%s", "Web"),
    ("Swisscows", "sw", "https://swisscows.com/en/web?query=%s", "Web"),
    ("Kagi", "k", "https://kagi.com/search?q=%s", "Web"),
    ("Yandex", "ya", "https://yandex.com/search/?text=%s", "Web"),
    ("Baidu", "bd", "https://www.baidu.com/s?wd=%s", "Web"),
    ("Naver", "n", "https://search.naver.com/search.naver?query=%s", "Web"),
    ("Perplexity", "p", "https://www.perplexity.ai/search?q=%s", "AI"),
    ("ChatGPT", "gpt", "https://chatgpt.com/?q=%s", "AI"),
    ("Google AI Mode", "ai", "https://www.google.com/search?udm=50&q=%s", "AI"),
    ("YouTube", "yt", "https://www.youtube.com/results?search_query=%s", "Sites"),
    ("Wikipedia", "w", "https://en.wikipedia.org/w/index.php?search=%s", "Sites"),
    ("Google Images", "gi", "https://www.google.com/search?udm=2&q=%s", "Sites"),
    ("Google Maps", "map", "https://www.google.com/maps/search/%s", "Sites"),
    ("Google Scholar", "gs", "https://scholar.google.com/scholar?q=%s", "Sites"),
    ("GitHub", "gh", "https://github.com/search?q=%s", "Sites"),
    ("Stack Overflow", "so", "https://stackoverflow.com/search?q=%s", "Sites"),
    ("Reddit", "r", "https://www.reddit.com/search/?q=%s", "Sites"),
    ("Amazon India", "az", "https://www.amazon.in/s?k=%s", "Sites"),
    ("Flipkart", "fk", "https://www.flipkart.com/search?q=%s", "Sites"),
]
DEFAULT = "DuckDuckGo"
COMPARE = ("Google", "Bing", "DuckDuckGo", "Brave Search")
ASSISTANTS = {"ChatGPT": "https://chatgpt.com/", "Claude": "https://claude.ai/",
              "Gemini": "https://gemini.google.com/", "Perplexity": "https://www.perplexity.ai/",
              "Copilot": "https://copilot.microsoft.com/"}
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
