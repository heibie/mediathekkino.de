#!/usr/bin/env python3
"""
Mediathek-Kino: baut data/feed-hoerspiele.xml (RSS 2.0) aus data/hoerspiele.json + data/hoerspiel/<id>.json.

- „Neue Reihe: …“ für Reihen, die in den letzten 14 Tagen erstmals aufgetaucht sind (first_seen).
- Sonst ein Eintrag pro Reihe und „Schub“ neuer Folgen (alle Folgen innerhalb von 3 Tagen vor der
  neuesten), wie beim Serien-Feed; kommen später wieder Folgen dazu, gibt es einen neuen Eintrag.
Öffentlich erreichbar als https://mediathekkino.de/feed-hoerspiele.xml (Rewrite in .htaccess).
"""

import json
import time
from datetime import datetime, timezone
from email.utils import formatdate
from pathlib import Path
from xml.sax.saxutils import escape

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "data" / "hoerspiele.json"
DETAIL = ROOT / "data" / "hoerspiel"
OUT = ROOT / "data" / "feed-hoerspiele.xml"
SITE = "https://mediathekkino.de/"
LIMIT = 50
FRESH = 14 * 86400
BATCH = 3 * 86400
KIND = {"hoerspiel": "Hörspiel", "hoerbuch": "Hörbuch/Lesung", "kinder": "Für Kinder"}


def fmt_len(m):
    return f"{m // 60} h {m % 60} min" if m >= 90 else f"{m} min"


def item(w, now):
    d = json.loads((DETAIL / f"{w['id']}.json").read_text())
    eps = [e for e in d["parts"] if e.get("since") and e["since"] <= now]
    if not eps:
        return None
    newest = max(e["since"] for e in eps)
    if w["new_series"]:
        batch, title = eps, f"Neue Reihe: {w['title']} – {len(eps)} Folge{'n' if len(eps) != 1 else ''} · {w['sender']}"
        guid, stamp = f"mediathekkino-hoerspiel-reihe-{w['id']}", w["first_seen"]
    else:
        batch = [e for e in eps if e["since"] >= newest - BATCH and now - e["since"] < FRESH]
        if not batch:
            return None
        n = len(batch)
        title = (f"{w['title']} – {n} neue Folge{'n' if n != 1 else ''}"
                 + (f": {batch[0]['title']}" if n == 1 else "") + f" · {w['sender']}")
        stamp = newest
        guid = f"mediathekkino-hoerspiel-{w['id']}-{datetime.fromtimestamp(newest, timezone.utc):%Y%m%d}"
    link = f"{SITE}hoerspiele.html#reihe={w['id']}"
    html = []
    if w.get("image"):
        html.append(f'<p><img src="{escape(w["image"])}" alt="" width="400"></p>')
    html.append(f"<p><b>{escape(' · '.join(x for x in (KIND.get(w['kind']), w.get('genre'), w['series'], w['sender']) if x))}</b></p>")
    if d.get("text"):
        html.append(f"<p>{escape(d['text'])}</p>")
    rows = []
    for e in sorted(batch, key=lambda e: -e["since"])[:20]:
        info = " · ".join(x for x in (e.get("duration") and fmt_len(e["duration"]),
                                      e.get("until") and f"bis {datetime.fromtimestamp(e['until']):%d.%m.%Y}") if x)
        links = " · ".join(x for x in (e.get("page") and f'<a href="{escape(e["page"])}">ARD Sounds</a>',
                                       e.get("mp3") and f'<a href="{escape(e["mp3"])}">MP3</a>') if x)
        rows.append(f"<li>{escape(e['title'])}{' – ' + escape(info) if info else ''}{' – ' + links if links else ''}</li>")
    html.append("<ul>" + "".join(rows) + "</ul>")
    page = f' · <a href="{escape(d["series_page"])}">Reihe bei ARD Sounds</a>' if d.get("series_page") else ""
    html.append(f'<p><a href="{escape(link)}">Auf Mediathek-Kino ansehen</a>{page}</p>')
    enc = next((e for e in batch if e.get("mp3")), None)
    enclosure = f'\n    <enclosure url="{escape(enc["mp3"])}" type="audio/mpeg" length="0"/>' if enc else ""
    cats = "".join(f"<category>{escape(c)}</category>" for c in (KIND.get(w["kind"]), w.get("genre")) if c)
    return stamp, f"""  <item>
    <title>{escape(title)}</title>
    <link>{escape(link)}</link>
    <guid isPermaLink="false">{guid}</guid>
    <pubDate>{formatdate(stamp, usegmt=True)}</pubDate>
    {cats}{enclosure}
    <description>{escape(''.join(html))}</description>
  </item>"""


def main():
    data = json.loads(SRC.read_text())
    now = time.time()
    items = [x for x in (item(w, now) for w in data["works"] if w["new_series"] or w["new_eps"]) if x]
    items = sorted(items, key=lambda x: x[0], reverse=True)[:LIMIT]
    built = datetime.fromisoformat(data["generated"]).timestamp()
    OUT.write_text(f"""<?xml version="1.0" encoding="utf-8"?>
<rss version="2.0" xmlns:atom="http://www.w3.org/2005/Atom">
<channel>
  <title>Mediathek-Kino 🍿 Hörspiele: neue Reihen und Folgen bei ARD Sounds</title>
  <link>{SITE}hoerspiele.html</link>
  <atom:link href="{SITE}feed-hoerspiele.xml" rel="self" type="application/rss+xml"/>
  <description>Neue Hörspiel-, Hörbuch- und Kinderreihen und neue Folgen bei ARD Sounds.</description>
  <language>de-de</language>
  <lastBuildDate>{formatdate(built, usegmt=True)}</lastBuildDate>
  <ttl>360</ttl>
{chr(10).join(x[1] for x in items)}
</channel>
</rss>
""")
    print(f"Hörspiel-Feed: {len(items)} Einträge → {OUT.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
