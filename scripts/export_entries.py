#!/usr/bin/env python3
"""
Mediathek-Kino: schreibt pro Film und Serie eine maschinenlesbare JSON-Datei
  data/film/<tmdb-id>.json   aus data/films.json
  data/serie/<tmdb-id>.json  aus data/series.json (+ data/series-videos.json für die Videodateien)
mit allen Angaben zum Eintrag inkl. Links zu Mediathek-Seiten und Videodateien. Dazu je Bereich
eine Gesamtdatei für Apps und andere Weiterverwender, mit denselben Einträgen wie die Einzeldateien:
  data/alle-filme.json, data/alle-serien.json
  data/alle-hoerspiele.json  aus data/hoerspiel/*.json, nur mit --hoerspiele

Läuft im Deploy-Workflow vor dem rsync (die Dateien sind nicht im Git, siehe .gitignore);
lokal zum Testen einfach aufrufen. Veraltete Dateien werden gelöscht. Die Hörspiel-Details gibt es
nur im Daten-Workflow, deshalb läuft --hoerspiele dort (update.yml) und wird direkt hochgeladen.
"""

import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
SITE = "https://mediathekkino.de/"
IMG = "https://image.tmdb.org/t/p/original"
CHANNELS = {"ARTE.DE": "ARTE", "ARTE.FR": "ARTE", "3Sat": "3sat"}
FORMAT = 1   # bei inkompatiblen Änderungen am Aufbau hochzählen


def iso(ts):
    return datetime.fromtimestamp(ts, timezone.utc).isoformat(timespec="seconds") if ts else None


def img(path):
    return IMG + path if path else None


def ratings(x):
    r = {}
    if x.get("imdb_rating") is not None:
        r["imdb"] = {"rating": x["imdb_rating"], "votes": x.get("imdb_votes")}
    if x.get("tmdb_rating") is not None:
        r["tmdb"] = {"rating": x["tmdb_rating"], "votes": x.get("tmdb_votes")}
    if x.get("rt") is not None:
        r["rotten_tomatoes"] = x["rt"]
    if x.get("mc") is not None:
        r["metascore"] = x["mc"]
    return r


def trailer(x):
    t = x.get("trailer")
    if isinstance(t, dict) and t.get("yt"):
        return {"url": f"https://www.youtube.com/watch?v={t['yt']}", "name": t.get("name"), "language": t.get("lang")}
    if isinstance(t, dict) and t.get("url"):        # Serien: Trailer aus der Mediathek
        out = {"url": t["url"], "name": t.get("title"), "channel": CHANNELS.get(t.get("channel"), t.get("channel"))}
        if x.get("yt_trailer"):
            out["youtube"] = f"https://www.youtube.com/watch?v={x['yt_trailer']['yt']}"
        return out
    if x.get("yt_trailer"):
        y = x["yt_trailer"]
        return {"url": f"https://www.youtube.com/watch?v={y['yt']}", "name": y.get("name"), "language": y.get("lang")}
    return None


def common(x, kind):
    return {
        "format": FORMAT,
        "type": kind,
        "url": f"{SITE}{'serien.html#serie' if kind == 'serie' else '#film'}={x['tmdb_id']}",
        "ids": {"tmdb": x["tmdb_id"], "imdb": x.get("imdb_id")},
        "title": x["title"],
        "original_title": x.get("original_title"),
        "overview": x.get("overview"),
        "genres": x.get("genres") or [],
        "countries": x.get("countries") or [],
        "directors" if kind == "film" else "creators": x.get("directors") or [],
        "cast": x.get("cast") or [],
        "ratings": ratings(x),
        "poster": img(x.get("poster")),
        "backdrop": img(x.get("backdrop")),
        "trailer": trailer(x),
    }


def film(f, generated):
    out = common(f, "film")
    out.update({"year": f.get("year"), "runtime_min": f.get("runtime"), "fsk": f.get("fsk"),
                "tagline": f.get("tagline"), "first_seen": iso(f.get("first_seen"))})
    out["offers"] = [{
        "channel": CHANNELS.get(o["channel"], o["channel"]),
        "page": None if o.get("page_gone") else o["url"],
        "page_gone": bool(o.get("page_gone")),
        "available_from": iso(o.get("since")),
        "available_until": iso(o.get("until")),
        "geo": o.get("geo"),
        "videos": [{"label": v["label"], "url": v["url"]} for v in o.get("videos") or []],
    } for o in f["offers"] if not (o.get("until") and o["until"] < time.time())]
    out["generated"] = generated
    return out


def serie(s, videos, generated):
    out = common(s, "serie")
    out.update({"year_start": s.get("year"), "year_end": s.get("year_end"),
                "seasons_total": s.get("seasons"), "episodes_total": s.get("episodes_total"),
                "series_pages": [{"channel": CHANNELS.get(p["channel"], p["channel"]), "url": p["url"]}
                                 for p in s.get("pages") or []]})
    dates = s.get("season_dates") or {}
    seasons = {}
    for e in s["episodes"]:
        k = e.get("s") or 0
        seasons.setdefault(k, []).append({
            "season": e.get("s"), "episode": e["e"], "title": e.get("title"),
            "offers": [{
                "channel": CHANNELS.get(o["channel"], o["channel"]),
                "page": o["url"],
                "available_from": iso(o.get("since")),
                "available_until": iso(o.get("until")),
                "duration_min": o.get("duration") or None,
                "original_version": bool(o.get("ov")),
                "videos": videos.get(f"{s['tmdb_id']}|{k}|{e['e']}|{o['channel']}", []),
            } for o in e["offers"] if not (o.get("until") and o["until"] < time.time())],
        })
    out["seasons"] = []
    for k in sorted(seasons, key=lambda k: (k == 0, k)):
        eps = sorted(seasons[k], key=lambda e: e["episode"])
        d = dates.get(str(k)) or {}
        n = d.get("episodes")
        nums = {e["episode"] for e in eps}
        out["seasons"].append({
            "season": k or None,
            "first_aired": d.get("date"),
            "episodes_total": n,
            "episodes_online": len(eps),
            # komplett: alle Folgen 1…n laut TMDB in der Mediathek (wie „✓ komplett“ auf der Seite)
            "complete": bool(k and n and all(i in nums for i in range(1, n + 1))),
            "episodes": eps,
        })
    out["generated"] = generated
    return out


def write_all(kind, entries):
    d = DATA / kind
    d.mkdir(exist_ok=True)
    keep = set()
    for x in entries:
        p = d / f"{x['ids']['tmdb']}.json"
        p.write_text(json.dumps(x, ensure_ascii=False, indent=1))
        keep.add(p.name)
    for p in d.glob("*.json"):
        if p.name not in keep:
            p.unlink()
    return len(keep)


def write_bundle(name, entries, generated):
    """Gesamtdatei data/alle-<name>.json: {format, type, generated, count, entries: [Einzel-JSONs]}"""
    (DATA / f"alle-{name}.json").write_text(json.dumps(
        {"format": FORMAT, "type": name, "generated": generated, "count": len(entries), "entries": entries},
        ensure_ascii=False, separators=(",", ":")))


def hoerspiele():
    overview = json.loads((DATA / "hoerspiele.json").read_text())
    entries = [json.loads((DATA / "hoerspiel" / f"{w['id']}.json").read_text()) for w in overview["works"]]
    write_bundle("hoerspiele", entries, overview["generated"])
    print(f"Export: {len(entries)} Hörspielreihen → data/alle-hoerspiele.json")


def main():
    if "--hoerspiele" in sys.argv:
        return hoerspiele()
    films = json.loads((DATA / "films.json").read_text())
    entries = [film(f, films["generated"]) for f in films["films"]]
    n_f = write_all("film", entries)
    write_bundle("filme", entries, films["generated"])
    series = json.loads((DATA / "series.json").read_text())
    vp = DATA / "series-videos.json"
    videos = json.loads(vp.read_text()) if vp.exists() else {}
    entries = [serie(s, videos, series["generated"]) for s in series["series"]]
    n_s = write_all("serie", entries)
    write_bundle("serien", entries, series["generated"])
    print(f"Export: {n_f} Filme → data/film/, {n_s} Serien → data/serie/, dazu alle-filme.json und alle-serien.json")


if __name__ == "__main__":
    main()
