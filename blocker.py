"""A small built-in tracker and ad blocker. It covers common networks, not a full filter list."""
from PySide6.QtWebEngineCore import QWebEngineUrlRequestInfo, QWebEngineUrlRequestInterceptor

BLOCKED = frozenset("""
doubleclick.net googlesyndication.com googleadservices.com google-analytics.com googletagservices.com
adservice.google.com scorecardresearch.com quantserve.com quantcount.com criteo.com criteo.net
taboola.com outbrain.com adnxs.com rubiconproject.com pubmatic.com openx.net casalemedia.com
amazon-adsystem.com adsrvr.org adform.net smartadserver.com moatads.com bidswitch.net 3lift.com
sharethrough.com media.net zedo.com popads.net propellerads.com adroll.com bluekai.com demdex.net
everesttech.net krxd.net rlcdn.com crwdcntrl.net mathtag.com agkn.com tapad.com id5-sync.com
hotjar.com mouseflow.com fullstory.com clarity.ms mixpanel.com amplitude.com segment.io
chartbeat.com chartbeat.net parsely.com mc.yandex.ru analytics.tiktok.com
ads.linkedin.com px.ads.linkedin.com ads-twitter.com analytics.twitter.com bat.bing.com
""".split())


def suffixes(host):
    parts = host.lower().rstrip(".").split(".")
    return [".".join(parts[i:]) for i in range(len(parts) - 1)]


class Blocker(QWebEngineUrlRequestInterceptor):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.enabled = True
        self.allowed = set()  # page hosts where blocking is switched off
        self.blocked = {}     # page host -> requests blocked this session
        self.domains = BLOCKED

    def should_block(self, target, page):
        if not self.enabled or page in self.allowed:
            return False
        match = next((name for name in suffixes(target) if name in self.domains), None)
        # A blocked company's own site still works when you visit it directly.
        return match is not None and match not in suffixes(page)

    def interceptRequest(self, info):
        if info.resourceType() == QWebEngineUrlRequestInfo.ResourceType.ResourceTypeMainFrame:
            return
        page = info.firstPartyUrl().host()
        if self.should_block(info.requestUrl().host(), page):
            info.block(True)
            self.blocked[page] = self.blocked.get(page, 0) + 1
