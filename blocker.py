"""Ad and tracker blocking with EasyList-format filters, plus a short list that works before the first download."""
import os
import urllib.request
from pathlib import Path

import adblock
from PySide6.QtWebEngineCore import QWebEngineUrlRequestInfo, QWebEngineUrlRequestInterceptor

from media import kind_of

LISTS = {"EasyList (ads)": "https://easylist.to/easylist/easylist.txt",
         "EasyPrivacy (trackers)": "https://easylist.to/easylist/easyprivacy.txt",
         "IndianList (Indian sites)": "https://easylist-downloads.adblockplus.org/indianlist.txt"}
STARTER = """
doubleclick.net googlesyndication.com googleadservices.com google-analytics.com googletagservices.com
adservice.google.com scorecardresearch.com quantserve.com quantcount.com criteo.com criteo.net
taboola.com outbrain.com adnxs.com rubiconproject.com pubmatic.com openx.net casalemedia.com
amazon-adsystem.com adsrvr.org adform.net smartadserver.com moatads.com bidswitch.net 3lift.com
sharethrough.com media.net zedo.com popads.net propellerads.com adroll.com bluekai.com demdex.net
everesttech.net krxd.net rlcdn.com crwdcntrl.net mathtag.com agkn.com tapad.com id5-sync.com
hotjar.com mouseflow.com fullstory.com clarity.ms mixpanel.com amplitude.com segment.io
chartbeat.com chartbeat.net parsely.com mc.yandex.ru analytics.tiktok.com
px.ads.linkedin.com ads-twitter.com analytics.twitter.com bat.bing.com
""".split()
Kind = QWebEngineUrlRequestInfo.ResourceType
KINDS = {Kind.ResourceTypeSubFrame: "sub_frame", Kind.ResourceTypeStylesheet: "stylesheet",
         Kind.ResourceTypeScript: "script", Kind.ResourceTypeImage: "image", Kind.ResourceTypeFontResource: "font",
         Kind.ResourceTypeObject: "object", Kind.ResourceTypeMedia: "media", Kind.ResourceTypeXhr: "xmlhttprequest",
         Kind.ResourceTypePing: "ping", Kind.ResourceTypeFavicon: "image", Kind.ResourceTypeWebSocket: "websocket",
         Kind.ResourceTypeCspReport: "csp_report"}


def build(texts):
    rules = adblock.FilterSet()
    rules.add_filter_list("\n".join(f"||{name}^$third-party" for name in STARTER))
    for text in texts:
        rules.add_filter_list(text)
    return adblock.Engine(rules)


def update(folder, lists=None):
    """Download every list. A list that fails keeps its previous copy; returns the names that failed."""
    folder, failed = Path(folder), []
    folder.mkdir(parents=True, exist_ok=True)
    for number, (name, url) in enumerate((lists or LISTS).items()):
        try:
            request = urllib.request.Request(url, headers={"User-Agent": "Traceleaf"})
            with urllib.request.urlopen(request, timeout=60) as reply:
                text = reply.read(40 * 1024 * 1024).decode("utf-8", "replace")
            if not text.lstrip("\ufeff").startswith(("[Adblock", "!")):
                raise ValueError("not a filter list")
            part = folder / f"{number}.part"
            part.write_text(text, "utf-8")
            os.replace(part, folder / f"{number}.txt")
        except (OSError, ValueError):
            failed.append(name)
    return failed


def load(folder):
    return build([path.read_text("utf-8") for path in sorted(Path(folder).glob("*.txt"))])


class Blocker(QWebEngineUrlRequestInterceptor):
    starter = None

    def __init__(self, parent=None):
        super().__init__(parent)
        Blocker.starter = Blocker.starter or build([])
        self.engine = Blocker.starter
        self.enabled = True
        self.found = None     # called with each video a page asks for
        self.allowed = set()  # page hosts where blocking is switched off
        self.blocked = {}     # page host -> requests blocked this session

    def should_block(self, url, page_url, page_host, kind="other"):
        if not self.enabled or page_host in self.allowed or not page_host:
            return False
        return self.engine.check_network_urls(url, page_url, kind).matched

    def page_rules(self, url, host):
        """Ad boxes to hide on this site, or None when blocking is off here."""
        if not self.enabled or host in self.allowed:
            return None
        found = self.engine.url_cosmetic_resources(url)
        return {"hide": sorted(found.hide_selectors), "generichide": found.generichide}

    def box_rules(self, url, host, classes, ids):
        """General ad-box rules that match class names and ids seen on the page."""
        if not self.enabled or host in self.allowed:
            return []
        exceptions = self.engine.url_cosmetic_resources(url).exceptions
        return sorted(self.engine.hidden_class_id_selectors(classes, ids, exceptions))

    def interceptRequest(self, info):
        if info.resourceType() == Kind.ResourceTypeMainFrame or info.requestUrl().scheme() not in ("http", "https", "ws", "wss"):
            return
        page = info.firstPartyUrl()
        if self.should_block(info.requestUrl().toString(), page.toString(), page.host(), KINDS.get(info.resourceType(), "other")):
            info.block(True)
            self.blocked[page.host()] = self.blocked.get(page.host(), 0) + 1
            return
        kind = kind_of(info.requestUrl().toString(), info.resourceType() == Kind.ResourceTypeMedia)
        if kind and self.found:
            self.found(page, bytes(info.requestUrl().toEncoded().data()).decode(), kind, info.initiator().toString())
