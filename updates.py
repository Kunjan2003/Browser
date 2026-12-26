"""Look for a newer release on GitHub and, on Windows, install it after the user agrees."""
import hashlib
import json
import re
import urllib.error
import urllib.request

API = "https://api.github.com/repos/Kunjan2003/Browser/releases/latest"
PAGE = "https://github.com/Kunjan2003/Browser/releases"
LIMIT = 600 * 1024 * 1024


def number(version):
    match = re.fullmatch(r"v?(\d+)\.(\d+)\.(\d+)", version.strip())
    return tuple(map(int, match.groups())) if match else None


def check(current, api=API):
    """Return {version, url, digest} for a newer release with a verifiable installer, or None."""
    request = urllib.request.Request(api, headers={"Accept": "application/vnd.github+json", "User-Agent": "Traceleaf"})
    try:
        with urllib.request.urlopen(request, timeout=20) as reply:
            release = json.load(reply)
    except urllib.error.HTTPError as error:
        if error.code == 404:
            return None  # nothing released yet
        raise
    latest = number(release.get("tag_name", ""))
    if latest is None or latest <= number(current):
        return None
    installer = next((asset for asset in release.get("assets", []) if asset["name"].endswith("-Setup.exe")
                      and re.fullmatch(r"sha256:[0-9a-f]{64}", asset.get("digest") or "")), None)
    return {"version": ".".join(map(str, latest)), "url": installer and installer["browser_download_url"],
            "digest": installer and installer["digest"][7:]}


def fetch(update, path):
    """Download the installer and refuse it unless it matches the published checksum."""
    seen, size = hashlib.sha256(), 0
    with urllib.request.urlopen(update["url"], timeout=60) as reply, open(path, "wb") as out:
        while chunk := reply.read(1 << 20):
            size += len(chunk)
            if size > LIMIT:
                raise ValueError("The update is larger than expected.")
            seen.update(chunk)
            out.write(chunk)
    if seen.hexdigest() != update["digest"]:
        path.unlink()
        raise ValueError("The update did not match its published checksum, so it was deleted.")
    return path
