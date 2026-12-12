#!/usr/bin/env python3
"""
Mediathek-Kino: baut data/feed-serien.xml (RSS 2.0) aus data/series.json.

Ein Eintrag pro Serie und „Schub“ neuer Folgen: alle Folgen, die innerhalb von 3 Tagen vor der
neuesten online gegangen sind. Kommen später wieder Folgen dazu, gibt es einen neuen Eintrag
(neue guid). Reihenfolge wie die Sortierung „neu“ auf der Serienseite; Folgen, die erst
künftig online gehen, zählen noch nicht. Alte Staffeln sind als „wieder online“ markiert.
Öffentlich erreichbar als https://mediathekkino.de/feed-serien.xml (Rewrite in .htaccess).
"""

import json
import time
from datetime import date, datetime, timezone
from email.utils import formatdate
from pathlib import Path
from xml.sax.saxutils import escape

from feed import IMG, SITE, ch_name, day, num

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "data" / "series.json"
OUT = ROOT / "data" / "feed-serien.xml"
LIMIT = 50
BATCH = 3 * 86400       # Folgen innerhalb von 3 Tagen gelten als ein Schub
RERUN_DAYS = 365        # Staffel älter als ein Jahr → „wieder online“ (wie in assets/serien.js)


def live(o, now):
    return not (o.get("until") and o["until"] < now) and o.get("since") and o["since"] <= now


def ep_since(e, now):
    return min((o["since"] for o in e["offers"] if live(o, now)), default=0)


def ranges(nums):
    """[1,2,3,5] → '1–3, 5'"""
    out, nums = [], sorted(set(nums))
    for n in nums:
        if out and n == out[-1][1] + 1:
            out[-1][1] = n
        else:
            out.append([n, n])
    return ", ".join(f"{a}–{b}" if b > a + 1 else (f"{a}, {b}" if b > a else f"{a}") for a, b in out)


def is_rerun(s, season, now):
    d = (s.get("season_dates") or {}).get(str(season), {}).get("date")
    if d:
        return (now - datetime.fromisoformat(d).replace(tzinfo=timezone.utc).timestamp()) > RERUN_DAYS * 86400
    return bool(s.get("year") and s["year"] < date.today().year - 1)


def item(s, now):
    eps = [e for e in s["episodes"] if any(live(o, now) for o in e["offers"])]
    newest = max(ep_since(e, now) for e in eps)
    batch = [e for e in eps if ep_since(e, now) >= newest - BATCH]
    seasons = {}
    for e in batch:
        seasons.setdefault(e.get("s") or 1, []).append(e["e"])
    rerun = all(is_rerun(s, k, now) for k in seasons)
    what = "; ".join(f"Staffel {k}, Folge{'n' if len(v) > 1 else ''} {ranges(v)}"
                     for k, v in sorted(seasons.items(), reverse=True))
    channels = ", ".join(dict.fromkeys(ch_name(o["channel"]) for e in batch for o in e["offers"] if live(o, now)))
    rating = s.get("imdb_rating")
    n = len(batch)
    st = ", ".join(str(k) for k in sorted(seasons, reverse=True))
    title = (f"{s['title']} – {n} Folge{'n' if n != 1 else ''} {'wieder online' if rerun else 'neu'}"
             f" (Staffel {st}) · {channels}"
             + (f" · IMDb {num(rating)}" if rating else ""))
    link = f"{SITE}serien.html#serie={s['tmdb_id']}"

    years = f"{s['year']}–{s['year_end']}" if s.get("year_end") and s["year_end"] != s.get("year") else str(s.get("year") or "")
    meta = [years, f"{s['seasons']} Staffel{'n' if (s.get('seasons') or 0) != 1 else ''}" if s.get("seasons") else "",
            ", ".join((s.get("genres") or [])[:3]), "/".join(s.get("countries") or [])]
    scores = []
    if rating:
        scores.append(f"IMDb {num(rating)}")
    if s.get("tmdb_rating"):
        scores.append(f"TMDB {num(s['tmdb_rating'])}")

    html = []
    if s.get("poster"):
        html.append(f'<p><img src="{IMG}{escape(s["poster"])}" alt="Plakat {escape(s["title"])}" width="342"></p>')
    html.append(f"<p><b>{escape(' · '.join(m for m in meta if m))}</b><br>{escape(' · '.join(scores))}</p>")
    if s.get("overview"):
        html.append(f"<p>{escape(s['overview'])}</p>")
    rows = []
    for e in sorted(batch, key=lambda e: (-(e.get("s") or 1), e["e"])):
        o = next(o for o in e["offers"] if live(o, now))
        label = f"S{(e.get('s') or 1):02d}E{e['e']:02d}" + (f" {e['title']}" if e.get("title") else "")
        note = f" (bis {day(o['until'])})" if o.get("until") else ""
        rows.append(f'<a href="{escape(o["url"])}">▶ {escape(label)}</a> – {escape(ch_name(o["channel"]))}{escape(note)}')
    html.append(f"<p><b>{escape(what)}{' (Wiederholung)' if rerun else ''}</b><br>" + "<br>".join(rows) + "</p>")
    total = len(eps)
    more = [f"{total} Folge{'n' if total != 1 else ''} insgesamt online"]
    for p in s.get("pages") or []:
        more.append(f'<a href="{escape(p["url"])}">Serie in der {escape(p["label"])}</a>')
    html.append("<p>" + " · ".join(more) + "</p>")
    ids = [f'<a href="https://www.themoviedb.org/tv/{s["tmdb_id"]}">TMDB {s["tmdb_id"]}</a>']
    if s.get("imdb_id"):
        ids.append(f'<a href="https://www.imdb.com/title/{escape(s["imdb_id"])}/">IMDb {escape(s["imdb_id"])}</a>')
    html.append(f'<p><a href="{escape(link)}">Auf Mediathek-Kino ansehen</a> · {" · ".join(ids)}</p>')

    ext = [f"<mk:tmdb>{s['tmdb_id']}</mk:tmdb>"]
    if s.get("imdb_id"):
        ext.append(f"<mk:imdb>{escape(s['imdb_id'])}</mk:imdb>")
    cats = "".join(f"<category>{escape(g)}</category>" for g in s.get("genres") or [])
    stamp = datetime.fromtimestamp(newest, timezone.utc).strftime("%Y%m%d")
    return newest, f"""  <item>
    <title>{escape(title)}</title>
    <link>{escape(link)}</link>
    <guid isPermaLink="false">mediathekkino-serie-{s['tmdb_id']}-{stamp}</guid>
    <pubDate>{formatdate(newest, usegmt=True)}</pubDate>
    {cats}
    {''.join(ext)}
    <description>{escape(''.join(html))}</description>
  </item>"""


def main():
    data = json.loads(SRC.read_text())
    now = time.time()
    series = [s for s in data["series"] if any(live(o, now) for e in s["episodes"] for o in e["offers"])]
    items = sorted((item(s, now) for s in series), key=lambda x: x[0], reverse=True)[:LIMIT]
    built = datetime.fromisoformat(data["generated"]).timestamp()
    OUT.write_text(f"""<?xml version="1.0" encoding="utf-8"?>
<rss version="2.0" xmlns:atom="http://www.w3.org/2005/Atom" xmlns:mk="https://mediathekkino.de/ns/feed">
<channel>
  <title>Mediathek-Kino 🍿 Serien: neue Folgen in den Mediatheken</title>
  <link>{SITE}serien.html</link>
  <atom:link href="{SITE}feed-serien.xml" rel="self" type="application/rss+xml"/>
  <description>Gut bewertete Serien mit neuen Folgen in den Mediatheken von ARD, ZDF, ARTE, 3sat &amp; Co. – mit IMDb- und TMDB-Wertungen.</description>
  <language>de-de</language>
  <lastBuildDate>{formatdate(built, usegmt=True)}</lastBuildDate>
  <ttl>360</ttl>
{chr(10).join(x[1] for x in items)}
</channel>
</rss>
""")
    print(f"Serien-Feed: {len(items)} Einträge → {OUT.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
