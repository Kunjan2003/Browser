"""What the home page shows: shortcuts, recent sites, daily picks, news and weather."""
import hashlib
import json
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timezone
from email.utils import parsedate_to_datetime
from html import unescape
import re

BBC, HINDU = "https://feeds.bbci.co.uk/", "https://www.thehindu.com/"
FEEDS = {
    "Top": [("BBC News", BBC + "news/rss.xml"), ("The Hindu", HINDU + "news/feeder/default.rss")],
    "India": [("The Hindu", HINDU + "news/national/feeder/default.rss"), ("BBC News", BBC + "news/world/asia/india/rss.xml")],
    "Technology": [("BBC News", BBC + "news/technology/rss.xml"), ("The Hindu", HINDU + "sci-tech/technology/feeder/default.rss")],
    "Business": [("BBC News", BBC + "news/business/rss.xml"), ("The Hindu", HINDU + "business/feeder/default.rss")],
    "Sport": [("BBC Sport", BBC + "sport/rss.xml"), ("The Hindu", HINDU + "sport/feeder/default.rss")],
    "Science": [("BBC News", BBC + "news/science_and_environment/rss.xml"), ("The Hindu", HINDU + "sci-tech/science/feeder/default.rss")],
    "Entertainment": [("BBC News", BBC + "news/entertainment_and_arts/rss.xml"), ("The Hindu", HINDU + "entertainment/feeder/default.rss")],
}
SHORTCUTS = [["YouTube", "https://www.youtube.com/"], ["Gmail", "https://mail.google.com/"], ["WhatsApp", "https://web.whatsapp.com/"],
             ["Maps", "https://www.google.com/maps"], ["Wikipedia", "https://www.wikipedia.org/"], ["ChatGPT", "https://chatgpt.com/"],
             ["Amazon", "https://www.amazon.in/"], ["GitHub", "https://github.com/"]]
EXPLORE = [
    ["🔭", "Picture of the day from space", "NASA's daily photo, explained by an astronomer", "https://apod.nasa.gov/apod/astropix.html"],
    ["🎲", "A random Wikipedia article", "Learn something you did not plan to", "https://en.wikipedia.org/wiki/Special:Random"],
    ["📅", "On this day", "What happened today in history", "https://en.wikipedia.org/wiki/Special:MyPage"],
    ["🌍", "Google Earth", "Fly anywhere on the planet", "https://earth.google.com/web/"],
    ["🎨", "Google Arts & Culture", "Walk through museums from home", "https://artsandculture.google.com/"],
    ["📻", "Radio Garden", "Spin a globe and hear live radio", "https://radio.garden/"],
    ["📚", "Project Gutenberg", "Thousands of free classic books", "https://www.gutenberg.org/"],
    ["🧮", "Khan Academy", "Free lessons in maths, science and more", "https://www.khanacademy.org/"],
    ["🧪", "PhET simulations", "Play with physics and chemistry", "https://phet.colorado.edu/"],
    ["♟️", "Lichess", "Free chess with no ads", "https://lichess.org/"],
    ["📈", "Our World in Data", "Big questions answered with charts", "https://ourworldindata.org/"],
    ["🗺️", "OpenStreetMap", "The map that anyone can edit", "https://www.openstreetmap.org/"],
    ["💻", "freeCodeCamp", "Learn to code for free", "https://www.freecodecamp.org/"],
    ["🌦️", "Windy", "Live wind, rain and storm maps", "https://www.windy.com/"],
    ["🎬", "Internet Archive", "Old films, games, music and websites", "https://archive.org/"],
    ["🎓", "NPTEL", "Free courses from the IITs", "https://nptel.ac.in/"],
    ["🧠", "Quick, Draw!", "Can a computer guess your doodle?", "https://quickdraw.withgoogle.com/"],
    ["🚀", "Hacker News", "What programmers are reading today", "https://news.ycombinator.com/"],
]
MEDIA = "{http://search.yahoo.com/mrss/}"
SKY = {0: ("☀️", "Clear"), 1: ("🌤️", "Mostly clear"), 2: ("⛅", "Partly cloudy"), 3: ("☁️", "Cloudy"), 45: ("🌫️", "Fog"), 48: ("🌫️", "Fog"),
       **dict.fromkeys((51, 53, 55, 56, 57), ("🌦️", "Drizzle")), **dict.fromkeys((61, 63, 65, 66, 67, 80, 81, 82), ("🌧️", "Rain")),
       **dict.fromkeys((71, 73, 75, 77, 85, 86), ("🌨️", "Snow")), **dict.fromkeys((95, 96, 99), ("⛈️", "Thunderstorm"))}


def explore(day=None):
    """Six picks that change every day and do not repeat until the list has been used up."""
    start = (day or date.today()).toordinal() * 6
    picks = [EXPLORE[(start + step) % len(EXPLORE)] for step in range(6)]
    today = day or date.today()
    return [[*pick[:3], f"https://en.wikipedia.org/wiki/{today:%B}_{today.day}"] if pick[1] == "On this day" else pick for pick in picks]


def get(url, limit=3 * 1024 * 1024):
    request = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 Traceleaf"})
    with urllib.request.urlopen(request, timeout=15) as reply:
        return reply.read(limit)


def web(url):
    return isinstance(url, str) and url.startswith(("https://", "http://"))


def read_feed(data, source):
    if b"<!ENTITY" in data:
        raise ValueError("Unsafe feed")
    items = []
    for item in ET.fromstring(data.strip()).iter("item"):
        title, link = unescape((item.findtext("title") or "").strip()), (item.findtext("link") or "").strip()
        if not title or not web(link):
            continue
        pictures = [(int(node.get("width") or 0) if (node.get("width") or "0").isdigit() else 0, node.get("url"))
                    for name in ("thumbnail", "content") for node in item.iter(MEDIA + name) if web(node.get("url"))]
        try:
            when = parsedate_to_datetime(item.findtext("pubDate") or "")
            when = (when if when.tzinfo else when.replace(tzinfo=timezone.utc)).timestamp()
        except ValueError:
            when = 0
        about = re.sub(r"\s+", " ", re.sub(r"<[^>]*>", " ", unescape(item.findtext("description") or ""))).strip()
        picture = max(pictures, default=(0, ""))[1].replace("/ace/standard/240/", "/ace/standard/480/")
        items.append({"title": title[:200], "link": link, "source": source, "image": picture, "when": when, "about": about[:180]})
    return items


def keep_picture(url, folder):
    """Save a story's picture and return its file name, or nothing when it is missing or not a picture."""
    name = hashlib.sha256(url.encode()).hexdigest()[:32]
    path = folder / name
    if not path.exists():
        try:
            data = get(url, 2 * 1024 * 1024)
        except (OSError, ValueError):
            return ""
        if not (data.startswith((b"\xff\xd8\xff", b"\x89PNG", b"GIF8")) or data[:4] == b"RIFF" and data[8:12] == b"WEBP"):
            return ""
        path.write_bytes(data)
    return path.as_uri()


def tidy(folder, topics):
    """Delete pictures that no saved story uses."""
    used = {item["image"].rpartition("/")[2] for topic in topics.values() for item in topic["items"]}
    for path in folder.glob("*"):
        if path.name not in used:
            path.unlink(missing_ok=True)


def news(feeds, folder):
    """Newest stories from every source that answered, taking turns so no source crowds out the rest."""
    folder.mkdir(parents=True, exist_ok=True)
    def one(feed):
        try:
            return sorted(read_feed(get(feed[1]), feed[0]), key=lambda item: -item["when"])[:16]
        except (OSError, ValueError, ET.ParseError):
            return []
    with ThreadPoolExecutor(4) as pool:
        lists = list(pool.map(one, feeds))
    if not any(lists):
        raise OSError("No news source could be reached.")
    mixed, seen = [], set()
    for row in range(16):
        for items in lists:
            if row < len(items) and items[row]["link"] not in seen:
                seen.add(items[row]["link"])
                mixed.append(items[row])
    mixed = mixed[:24]
    with ThreadPoolExecutor(8) as pool:
        for item, picture in zip(mixed, pool.map(lambda item: item["image"] and keep_picture(item["image"], folder), mixed)):
            item["image"] = picture
    return mixed


def weather(city, places="https://geocoding-api.open-meteo.com/v1/search", forecast="https://api.open-meteo.com/v1/forecast"):
    found = json.loads(get(places + "?" + urllib.parse.urlencode({"name": city, "count": 1}))).get("results")
    if not found:
        raise ValueError(f"No place called {city} was found.")
    query = {"latitude": found[0]["latitude"], "longitude": found[0]["longitude"], "current": "temperature_2m,weather_code",
             "daily": "temperature_2m_max,temperature_2m_min", "timezone": "auto", "forecast_days": 1}
    data = json.loads(get(forecast + "?" + urllib.parse.urlencode(query)))
    icon, text = SKY.get(data["current"]["weather_code"], ("🌡️", ""))
    return {"city": found[0]["name"], "now": round(data["current"]["temperature_2m"]), "icon": icon, "text": text,
            "high": round(data["daily"]["temperature_2m_max"][0]), "low": round(data["daily"]["temperature_2m_min"][0]),
            "at": datetime.now(timezone.utc).timestamp()}
