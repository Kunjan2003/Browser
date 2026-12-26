"""Encrypted sync through any folder the user already shares between devices, such as OneDrive or Google Drive.

Every item carries the time it last changed. The newest change wins, and removals are kept as markers so
that an older copy on another device cannot bring an item back.
"""
import base64
import json
import os
import tempfile
from pathlib import Path

from vault import Box, now

FILE = "traceleaf-sync.json"
SHARED_SETTINGS = ("engines", "engine")


def merge(*states):
    merged = {}
    for state in states:
        for kind, items in state.items():
            target = merged.setdefault(kind, {})
            for key, item in items.items():
                old = target.get(key)
                if old is None or (item["t"], json.dumps(item, sort_keys=True)) > (old["t"], json.dumps(old, sort_keys=True)):
                    target[key] = item
    return merged


def collect(journal, vault, device, tabs):
    changes = journal.changes()
    bookmarks = {row["url"]: {"t": "", "gone": False, "value": row["title"]} for row in journal.bookmarks()}
    for (kind, key), (when, gone) in changes.items():
        if kind == "bookmark":
            if gone:
                bookmarks[key] = {"t": when, "gone": True, "value": ""}
            elif key in bookmarks:
                bookmarks[key]["t"] = when
    settings = {key: {"t": changes.get(("setting", key), ("",))[0], "gone": False, "value": journal.setting(key)}
                for key in SHARED_SETTINGS if journal.setting(key) is not None}
    return {"bookmarks": bookmarks, "settings": settings, "logins": dict(vault.items["logins"]),
            "tabs": {device: {"t": now(), "gone": False, "value": tabs}}}


def apply(state, journal, vault):
    for url, item in state.get("bookmarks", {}).items():
        journal.put_bookmark(url, item["value"], item["gone"], item["t"])
    for key, item in state.get("settings", {}).items():
        if key in SHARED_SETTINGS:
            journal.set_setting(key, item["value"], item["t"])
    vault.items["logins"] = state.get("logins", {})
    vault.save()


def run(folder, password, journal, vault, device, tabs, box=None):
    """Merge this device with the shared file. Returns (state, box); keep the box to skip key derivation."""
    path = Path(folder) / FILE
    remote = {}
    if path.exists():
        sealed = json.loads(path.read_text("utf-8"))
        if not isinstance(sealed, dict) or not {"v", "salt", "cost", "nonce", "data"} <= set(sealed):
            raise ValueError("That is not a Traceleaf sync file.")
        if box is None or base64.b64encode(box.salt).decode() != sealed["salt"]:
            box, remote = Box.unlock(password, sealed)
        else:
            remote = box.open(sealed)
    elif box is None:
        box = Box(password)
    state = merge(remote, collect(journal, vault, device, tabs))
    fd, temporary = tempfile.mkstemp(dir=folder, prefix=".traceleaf-")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as out:
            json.dump(box.seal(state), out)
        os.replace(temporary, path)
    finally:
        Path(temporary).unlink(missing_ok=True)
    apply(state, journal, vault)
    return state, box
