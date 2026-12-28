"""Local bookmarks, history, settings, open tabs and one working trail in a single SQLite file."""
import json
import os
import sqlite3
import tempfile
from datetime import datetime, timezone
from html import escape
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED


class Journal:
    def __init__(self, directory):
        directory = Path(directory)
        directory.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(directory / "journal.sqlite")
        self.db.row_factory = sqlite3.Row
        self.db.executescript("""
            CREATE TABLE IF NOT EXISTS bookmarks(url TEXT PRIMARY KEY, title TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS checkpoints(
                id INTEGER PRIMARY KEY, title TEXT NOT NULL, url TEXT NOT NULL,
                note TEXT NOT NULL, created TEXT NOT NULL, png BLOB NOT NULL
            );
            CREATE TABLE IF NOT EXISTS history(
                url TEXT PRIMARY KEY, title TEXT NOT NULL, visits INTEGER NOT NULL, last TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY, value TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS icons(host TEXT PRIMARY KEY, png TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS changes(
                kind TEXT NOT NULL, key TEXT NOT NULL, changed TEXT NOT NULL, gone INTEGER NOT NULL,
                PRIMARY KEY(kind, key)
            );
        """)

    def setting(self, key, default=None):
        row = self.db.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
        return json.loads(row["value"]) if row else default

    def set_setting(self, key, value, when=None):
        with self.db:
            self.db.execute("INSERT OR REPLACE INTO settings VALUES(?,?)", (key, json.dumps(value)))
            self.mark("setting", key, False, when)

    def mark(self, kind, key, gone, when=None):
        """Note when something changed, so that sync can tell which copy is newer."""
        when = datetime.now(timezone.utc).isoformat() if when is None else when
        self.db.execute("INSERT OR REPLACE INTO changes VALUES(?,?,?,?)", (kind, key, when, gone))

    def changes(self):
        return {(row["kind"], row["key"]): (row["changed"], bool(row["gone"]))
                for row in self.db.execute("SELECT * FROM changes")}

    def put_bookmark(self, url, title, gone=False, when=None):
        with self.db:
            if gone:
                self.db.execute("DELETE FROM bookmarks WHERE url=?", (url,))
            else:
                self.db.execute("INSERT OR REPLACE INTO bookmarks VALUES(?,?)", (url, title))
            self.mark("bookmark", url, gone, when)

    def visit(self, url, title):
        with self.db:
            self.db.execute("""INSERT INTO history VALUES(?,?,1,?) ON CONFLICT(url) DO UPDATE
                SET title=excluded.title, visits=visits+1, last=excluded.last""",
                            (url, title, datetime.now(timezone.utc).isoformat()))

    def retitle(self, url, title):
        with self.db:
            self.db.execute("UPDATE history SET title=? WHERE url=?", (title, url))

    def history(self, text="", limit=500):
        words = text.split()
        where = " AND ".join(["instr(lower(url || ' ' || title), ?)"] * len(words)) or "1"
        return self.db.execute(f"SELECT * FROM history WHERE {where} ORDER BY last DESC LIMIT ?",
                               [word.lower() for word in words] + [limit]).fetchall()

    def set_icon(self, host, png):
        if host and self.icon(host) != png:
            with self.db:
                self.db.execute("INSERT OR REPLACE INTO icons VALUES(?,?)", (host, png))

    def icon(self, host):
        row = self.db.execute("SELECT png FROM icons WHERE host=?", (host,)).fetchone()
        return row["png"] if row else ""

    def forget(self, urls=None):
        with self.db:
            if urls is None:
                self.db.execute("DELETE FROM history")
                self.db.execute("DELETE FROM icons")  # they show which sites were visited
            else:
                self.db.executemany("DELETE FROM history WHERE url=?", [(url,) for url in urls])

    def bookmarks(self):
        return self.db.execute("SELECT url, title FROM bookmarks ORDER BY title, url").fetchall()

    def toggle_bookmark(self, url, title):
        with self.db:
            if self.db.execute("DELETE FROM bookmarks WHERE url=?", (url,)).rowcount:
                self.mark("bookmark", url, True)
                return False
            self.db.execute("INSERT INTO bookmarks VALUES(?,?)", (url, title))
            self.mark("bookmark", url, False)
            return True

    def capture(self, title, url, note, png):
        with self.db:
            self.db.execute("INSERT INTO checkpoints(title,url,note,created,png) VALUES(?,?,?,?,?)",
                            (title, url, note, datetime.now(timezone.utc).isoformat(timespec="seconds"), png))

    def steps(self):
        return self.db.execute("SELECT id,title,url,note,created FROM checkpoints ORDER BY id").fetchall()

    def remove(self, step_id):
        with self.db:
            self.db.execute("DELETE FROM checkpoints WHERE id=?", (step_id,))

    def export(self, destination):
        destination = Path(destination)
        fd, tmp = tempfile.mkstemp(dir=destination.parent)
        os.close(fd)
        try:
            cards, records = [], []
            with ZipFile(tmp, "w", ZIP_DEFLATED) as out:
                for index, row in enumerate(self.db.execute("SELECT * FROM checkpoints ORDER BY id"), 1):
                    name = f"images/step-{index:03}.png"
                    record = {key: row[key] for key in ("title", "url", "note", "created")}
                    records.append(dict(record, image=name))
                    out.writestr(name, row["png"])
                    fields = {key: escape(value) for key, value in record.items()}
                    cards.append(f"""<article><small>STEP {index:02} · {fields['created']}</small>
                        <h2>{fields['title']}</h2><code>{fields['url']}</code>
                        <p>{fields['note']}</p><img src="{name}" alt="Captured viewport"></article>""")
                out.writestr("trail.json", json.dumps(records, indent=2, ensure_ascii=False))
                out.writestr("index.html", """<!doctype html><html lang="en"><meta charset="utf-8">
                    <meta name="viewport" content="width=device-width,initial-scale=1">
                    <meta http-equiv="Content-Security-Policy" content="default-src 'none'; img-src 'self'; style-src 'unsafe-inline'">
                    <title>Traceleaf trail</title><style>body{background:#f3f5ec;color:#203830;
                    max-width:940px;margin:48px auto;padding:0 20px;font:16px system-ui}
                    article{background:white;border:1px solid #cbd6c5;border-radius:12px;padding:24px;margin:20px 0}
                    img{width:100%;height:auto}small{color:#456355}p{white-space:pre-wrap}
                    h2,p,code{overflow-wrap:anywhere}</style><h1>Traceleaf trail</h1>""" + "".join(cards))
            os.replace(tmp, destination)
        finally:
            Path(tmp).unlink(missing_ok=True)
