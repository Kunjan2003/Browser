"""Passwords and API keys, encrypted with a master password that is never stored."""
import base64
import csv
import io
import json
import os
from datetime import datetime, timezone
from urllib.parse import urlsplit

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.scrypt import Scrypt

COST = 2 ** 17


class WrongPassword(Exception):
    pass


def now():
    return datetime.now(timezone.utc).isoformat()


def origin_of(url):
    """Scheme, host and port. Logins are only ever offered to the exact same origin."""
    parts = urlsplit(url)
    try:
        port = parts.port
    except ValueError:
        return ""
    if parts.scheme not in ("http", "https") or not parts.hostname:
        return ""
    host = f"[{parts.hostname}]" if ":" in parts.hostname else parts.hostname
    default = {"http": 80, "https": 443}[parts.scheme]
    return f"{parts.scheme}://{host}" + (f":{port}" if port and port != default else "")


class Box:
    """AES-256-GCM with a key derived from a password by scrypt."""
    def __init__(self, password, salt=None, cost=None):
        self.salt, self.cost = salt or os.urandom(16), cost or COST
        if not 2 ** 14 <= self.cost <= 2 ** 20:
            raise ValueError("Unsupported encryption settings")
        self.cipher = AESGCM(Scrypt(salt=self.salt, length=32, n=self.cost, r=8, p=1).derive(password.encode()))

    def seal(self, value):
        nonce = os.urandom(12)
        data = self.cipher.encrypt(nonce, json.dumps(value).encode(), b"traceleaf-1")
        pack = lambda raw: base64.b64encode(raw).decode()
        return {"v": 1, "salt": pack(self.salt), "cost": self.cost, "nonce": pack(nonce), "data": pack(data)}

    def open(self, sealed):
        try:
            return json.loads(self.cipher.decrypt(base64.b64decode(sealed["nonce"]),
                                                  base64.b64decode(sealed["data"]), b"traceleaf-1"))
        except InvalidTag:
            raise WrongPassword("The password is wrong or the data was changed.") from None

    @classmethod
    def unlock(cls, password, sealed):
        box = cls(password, base64.b64decode(sealed["salt"]), sealed["cost"])
        return box, box.open(sealed)


class Vault:
    def __init__(self, journal):
        self.journal = journal
        self.box = self.items = None

    @property
    def exists(self):
        return self.journal.setting("vault") is not None

    @property
    def unlocked(self):
        return self.box is not None

    def create(self, password):
        if self.exists:
            raise ValueError("A vault already exists.")
        self.box, self.items = Box(password), {"logins": {}, "keys": {}}
        self.save()

    def unlock(self, password):
        self.box, self.items = Box.unlock(password, self.journal.setting("vault"))

    def lock(self):
        self.box = self.items = None

    def save(self):
        self.journal.set_setting("vault", self.box.seal(self.items))

    def reset(self):
        self.lock()
        self.journal.set_setting("vault", None)

    def put(self, url, user, password):
        origin = origin_of(url)
        if not origin or not password:
            return False
        self.items["logins"][json.dumps([origin, user])] = {"password": password, "t": now(), "gone": False}
        self.save()
        return True

    def delete(self, origin, user):
        self.items["logins"][json.dumps([origin, user])] = {"password": "", "t": now(), "gone": True}
        self.save()

    def logins(self, url=None):
        wanted = origin_of(url) if url else None
        found = [(*json.loads(key), item["password"]) for key, item in self.items["logins"].items() if not item["gone"]]
        return sorted(row for row in found if url is None or row[0] == wanted)

    def key(self, name, value=None):
        if value is not None:
            self.items["keys"][name] = value
            self.save()
        return self.items["keys"].get(name, "")

    def import_csv(self, text):
        """Read the CSV that Chrome, Edge, Brave and Firefox export."""
        added = 0
        for row in csv.DictReader(io.StringIO(text.lstrip("\ufeff"))):
            row = {(key or "").strip().lower(): value or "" for key, value in row.items() if isinstance(value, (str, type(None)))}
            origin = origin_of(row.get("url", ""))
            if origin and row.get("password"):
                self.items["logins"][json.dumps([origin, row.get("username", "")])] = {
                    "password": row["password"], "t": now(), "gone": False}
                added += 1
        self.save()
        return added
