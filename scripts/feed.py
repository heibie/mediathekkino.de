#!/usr/bin/env python3
"""
Mediathek-Kino: baut data/feed.xml (RSS 2.0) aus data/films.json.

Enthält die neuesten Filme, die gerade in einer Mediathek stehen oder als Datei noch abrufbar
sind (Hidden Gems, im Titel mit 💎), nichts Abgelaufenes, in derselben Reihenfolge wie die
Sortierung „neu“ auf der Seite.
Öffentlich erreichbar als https://mediathekkino.de/feed.xml (Rewrite in .htaccess).
"""

import json
import re
import time
from urllib.parse import quote
from datetime import datetime, timezone
from email.utils import formatdate
from pathlib import Path
from xml.sax.saxutils import escape

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "data" / "films.json"
OUT = ROOT / "data" / "feed.xml"
SITE = "https://mediathekkino.de/"
IMG = "https://image.tmdb.org/t/p/w342"
LIMIT = 50
# Start der Seite (erster Datenlauf auf GitHub) – wie LAUNCH in assets/app.js
LAUNCH = 1796546323

CHANNELS = {"ARTE.DE": "ARTE", "ARTE.FR": "ARTE", "3Sat": "3sat", "KiKA": "KiKA"}


def ch_name(c):
    return CHANNELS.get(c, c)


def fresh(f):
    """wie fresh() in assets/app.js"""
    return f.get("first_seen") or min(f["since"], LAUNCH)


def day(ts):
    return datetime.fromtimestamp(ts, timezone.utc).astimezone().strftime("%d.%m.%Y")


def num(x):
    return f"{x:.1f}".replace(".", ",")


def live(o, now):
    return not (o.get("until") and o["until"] < now)


def is_hls(url):
    return bool(re.search(r"\.m3u8(\?|$)|/manifest/", url))


def item(f, now):
    offers = [o for o in f["offers"] if live(o, now)]
    # wie auf der Seite: gibt es ein Mediathek-Angebot, zählen nur die; sonst Hidden Gem (nur Datei)
    gem = all(o.get("page_gone") for o in offers)
    if not gem:
        offers = [o for o in offers if not o.get("page_gone")]
    channels = ", ".join(dict.fromkeys(ch_name(o["channel"]) for o in offers))
    rating = f.get("imdb_rating")
    head = f"{f['title']} ({f['year']})" if f.get("year") else f["title"]
    title = ("💎 " if gem else "") + f"{head} – {channels}" + (f" · IMDb {num(rating)}" if rating else "")
    link = f"{SITE}#film={f['tmdb_id']}"

    meta = [str(f["year"]) if f.get("year") else "", f"{f['runtime']} min" if f.get("runtime") else "",
            ", ".join((f.get("genres") or [])[:3]), "/".join(f.get("countries") or []),
            f"FSK {f['fsk']}" if f.get("fsk") is not None else ""]
    scores = []
    if rating:
        scores.append(f"IMDb {num(rating)}")
    if f.get("tmdb_rating"):
        scores.append(f"TMDB {num(f['tmdb_rating'])}")
    if f.get("rt") is not None:
        scores.append(f"Rotten Tomatoes {f['rt']} %")
    if f.get("mc") is not None:
        scores.append(f"Metascore {f['mc']}")

    html = []
    if f.get("poster"):
        html.append(f'<p><img src="{IMG}{escape(f["poster"])}" alt="Filmplakat {escape(f["title"])}" width="342"></p>')
    html.append(f"<p><b>{escape(' · '.join(m for m in meta if m))}</b><br>{escape(' · '.join(scores))}</p>")
    if f.get("overview"):
        html.append(f"<p>{escape(f['overview'])}</p>")
    links = []
    for o in offers:
        note = f" (bis {day(o['until'])})" if o.get("until") else ""
        if not o.get("page_gone"):
            links.append(f'<a href="{escape(o["url"])}">▶ {escape(ch_name(o["channel"]))}</a>{escape(note)}')
            continue
        # Hidden Gem: Seite weg, Datei noch da
        files = [f'<a href="{escape(v["url"])}">{escape(v["label"])}{" (Stream)" if is_hls(v["url"]) else ""}</a>'
                 for v in o.get("videos") or []]
        if any(is_hls(v["url"]) for v in o.get("videos") or []):
            q = quote(f"!{o['channel'].lower()} {f['title']}")
            files.append(f'<a href="https://mediathekviewweb.de/#query={q}">▶ MediathekViewWeb</a>')
        links.append(f"💎 {escape(ch_name(o['channel']))}: nicht mehr in der Mediathek, Datei noch abrufbar{escape(note)}"
                     + ("<br>⬇ " + " · ".join(files) if files else ""))
    html.append("<p>" + "<br>".join(links) + "</p>")
    ids = [f'<a href="https://www.themoviedb.org/movie/{f["tmdb_id"]}">TMDB {f["tmdb_id"]}</a>']
    if f.get("imdb_id"):
        ids.append(f'<a href="https://www.imdb.com/title/{escape(f["imdb_id"])}/">IMDb {escape(f["imdb_id"])}</a>')
    html.append(f'<p><a href="{escape(link)}">Auf Mediathek-Kino ansehen</a> · {" · ".join(ids)}</p>')

    # maschinenlesbare Felder im eigenen Namensraum (mk:), z. B. für Abgleiche mit Plex/Trakt
    ext = [f"<mk:tmdb>{f['tmdb_id']}</mk:tmdb>"]
    if f.get("imdb_id"):
        ext.append(f"<mk:imdb>{escape(f['imdb_id'])}</mk:imdb>")
    if f.get("fsk") is not None:
        ext.append(f"<mk:fsk>{f['fsk']}</mk:fsk>")

    cats = "".join(f"<category>{escape(g)}</category>" for g in f.get("genres") or [])
    return f"""  <item>
    <title>{escape(title)}</title>
    <link>{escape(link)}</link>
    <guid isPermaLink="false">mediathekkino-{f['tmdb_id']}-{fresh(f)}</guid>
    <pubDate>{formatdate(fresh(f), usegmt=True)}</pubDate>
    {cats}
    {''.join(ext)}
    <description>{escape(''.join(html))}</description>
  </item>"""


def main():
    data = json.loads(SRC.read_text())
    now = time.time()
    films = [f for f in data["films"] if any(live(o, now) for o in f["offers"])]
    films.sort(key=fresh, reverse=True)
    films = films[:LIMIT]
    built = datetime.fromisoformat(data["generated"]).timestamp()
    items = "\n".join(item(f, now) for f in films)
    OUT.write_text(f"""<?xml version="1.0" encoding="utf-8"?>
<rss version="2.0" xmlns:atom="http://www.w3.org/2005/Atom" xmlns:mk="https://mediathekkino.de/ns/feed">
<channel>
  <title>Mediathek-Kino 🍿 Neu in den Mediatheken</title>
  <link>{SITE}</link>
  <atom:link href="{SITE}feed.xml" rel="self" type="application/rss+xml"/>
  <description>Spielfilme, die neu in den Mediatheken von ARD, ZDF, ARTE, 3sat &amp; Co. stehen – mit IMDb- und TMDB-Wertungen.</description>
  <language>de-de</language>
  <lastBuildDate>{formatdate(built, usegmt=True)}</lastBuildDate>
  <ttl>360</ttl>
{items}
</channel>
</rss>
""")
    print(f"Feed: {len(films)} Einträge → {OUT.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
