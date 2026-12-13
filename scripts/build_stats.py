#!/usr/bin/env python3
"""
Mediathek-Kino: Kennzahlen für die Statistikseite → data/stats.json (wenige KB).

Liest data/films.json, data/series.json, data/hoerspiele.json und data/hoerspiel/<id>.json
(Dauer der Hörspielfolgen steht nur in den Details). Läuft im Daten-Workflow nach den
anderen Bauschritten; lokal einfach aufrufen.
"""

import json
import time
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
OUT = DATA / "stats.json"
CHANNELS = {"ARTE.DE": "ARTE", "ARTE.FR": "ARTE", "3Sat": "3sat", "ZDF-tivi": "ZDFtivi"}


def ch(c):
    return CHANNELS.get(c, c)


def top(counter, n=10, other=True):
    """[(label, value)], Rest als „Sonstige“ zusammengefasst."""
    items = counter.most_common()
    head = items[:n]
    rest = sum(v for _, v in items[n:])
    return [[k, v] for k, v in head] + ([["Sonstige", rest]] if other and rest else [])


MIN_VOTES = 1000   # „schlechtester Film“ nur unter Filmen mit genug IMDb-Stimmen (sonst gewinnt ein Nischenfilm)
MIN_VOTES_SERIES = 0   # Serien: alle erfassten Serien zählen (Wunsch Heiko, 2026-12-13)


def film_pick(f):
    if not f:
        return None
    return {"id": f["tmdb_id"], "title": f["title"], "year": f.get("year"), "poster": f.get("poster"),
            "imdb": f.get("imdb_rating"), "minutes": f.get("runtime")}


def live(o, now):
    return not (o.get("until") and o["until"] < now)


def films(now):
    fs = json.loads((DATA / "films.json").read_text())["films"]
    fs = [f for f in fs if any(live(o, now) for o in f["offers"])]
    by_ch, genres, countries, decades, ratings = Counter(), Counter(), Counter(), Counter(), Counter()
    for f in fs:
        for c in {ch(o["channel"]) for o in f["offers"] if live(o, now)}:
            by_ch[c] += 1
        genres.update(f.get("genres") or [])
        countries.update(f.get("countries") or [])
        if f.get("year"):
            decades[f"{f['year'] // 10 * 10}er"] += 1
        r = f.get("imdb_rating")
        if r is not None:
            ratings[min(9.0, max(5.0, int(r * 2) / 2))] += 1
    rated = [f for f in fs if f.get("imdb_rating") is not None]
    trusted = [f for f in rated if (f.get("imdb_votes") or 0) >= MIN_VOTES] or rated
    best = sorted(rated, key=lambda f: (-f["imdb_rating"], -(f.get("imdb_votes") or 0)))[:5]
    with_year = [f for f in fs if f.get("year")]
    timed = [f for f in fs if f.get("runtime")]
    return {
        "count": len(fs),
        "minutes": sum(f.get("runtime") or 0 for f in fs),
        "by_channel": top(by_ch, 12),
        "genres": top(genres, 10, other=False),
        "countries": top(countries, 10),
        "decades": sorted([[k, v] for k, v in decades.items()], key=lambda x: x[0]),
        "imdb": [[f"{k:.1f}".replace(".", ","), ratings[k]] for k in [x / 2 for x in range(10, 19)]],
        "picks": {
            "best": film_pick(max(trusted, key=lambda f: (f["imdb_rating"], f.get("imdb_votes") or 0), default=None)),
            "worst": film_pick(min(trusted, key=lambda f: (f["imdb_rating"], -(f.get("imdb_votes") or 0)), default=None)),
            "oldest": film_pick(min(with_year, key=lambda f: f["year"], default=None)),
            "longest": film_pick(max(timed, key=lambda f: f["runtime"], default=None)),
        },
        "best": [film_pick(f) for f in best],
    }


def series(now):
    ss = json.loads((DATA / "series.json").read_text())["series"]
    by_ch, countries, genres = Counter(), Counter(), Counter()
    eps_total, minutes, complete = 0, 0, 0
    biggest = []
    for s in ss:
        eps = [e for e in s["episodes"] if any(live(o, now) for o in e["offers"])]
        if not eps:
            continue
        eps_total += len(eps)
        biggest.append({"title": s["title"], "episodes": len(eps), "id": s["tmdb_id"], "poster": s.get("poster"),
                        "year": s.get("year"), "imdb": s.get("imdb_rating"), "votes": s.get("imdb_votes") or 0})
        for e in eps:
            o = next(o for o in e["offers"] if live(o, now))
            minutes += o.get("duration") or 0
            for c in {ch(o["channel"]) for o in e["offers"] if live(o, now)}:
                by_ch[c] += 1
        countries.update(s.get("countries") or [])
        genres.update(s.get("genres") or [])
        for k, d in (s.get("season_dates") or {}).items():
            n = d.get("episodes")
            have = {e["e"] for e in eps if (e.get("s") or 0) == int(k)}
            if int(k) and n and all(i in have for i in range(1, n + 1)):
                complete += 1
    rated = [x for x in biggest if x["imdb"] is not None]
    trusted = [x for x in rated if x["votes"] >= MIN_VOTES_SERIES] or rated
    return {
        "count": len(biggest),
        "episodes": eps_total,
        "minutes": minutes,
        "complete_seasons": complete,
        "by_channel": top(by_ch, 10),
        "countries": top(countries, 10),
        "genres": top(genres, 10, other=False),
        "picks": {
            "best": max(trusted, key=lambda x: (x["imdb"], x["votes"]), default=None),
            "worst": min(trusted, key=lambda x: (x["imdb"], -x["votes"]), default=None),
            "oldest": min((x for x in biggest if x["year"]), key=lambda x: x["year"], default=None),
            "longest": max(biggest, key=lambda x: x["episodes"], default=None),
        },
        "biggest": sorted(biggest, key=lambda x: -x["episodes"])[:5],
    }


def hoerspiele(now):
    ws = json.loads((DATA / "hoerspiele.json").read_text())["works"]
    by_sender, genres = Counter(), Counter()
    minutes, eps_total, mp3, new_eps = 0, 0, 0, 0
    biggest, longest_ep = [], None
    for w in ws:
        p = DATA / "hoerspiel" / f"{w['id']}.json"
        if not p.exists():
            continue
        d = json.loads(p.read_text())
        parts = d["parts"]
        m = sum(x.get("duration") or 0 for x in parts)
        minutes += m
        eps_total += len(parts)
        mp3 += sum(1 for x in parts if x.get("mp3"))
        new_eps += w.get("new_eps") or 0
        by_sender[w["sender"]] += len(parts)
        if w.get("genre"):
            genres[w["genre"]] += 1
        biggest.append({"title": w["title"], "episodes": len(parts), "id": w["id"], "image": w.get("image"), "sender": w["sender"]})
        for x in parts:
            if not longest_ep or (x.get("duration") or 0) > longest_ep["minutes"]:
                longest_ep = {"title": x["title"], "series": w["title"], "minutes": x.get("duration") or 0, "id": w["id"],
                              "image": x.get("image") or w.get("image"), "sender": w["sender"]}
    return {
        "count": len(biggest),
        "episodes": eps_total,
        "minutes": minutes,
        "mp3": mp3,
        "new_eps": new_eps,
        "new_series": sum(1 for w in ws if w.get("new_series")),
        "by_sender": top(by_sender, 10),
        "genres": top(genres, 10, other=False),
        "biggest": sorted(biggest, key=lambda x: -x["episodes"])[:5],
        "longest_episode": longest_ep,
    }


def main():
    now = time.time()
    out = {"generated": datetime.now(timezone.utc).isoformat(timespec="seconds"),
           "films": films(now), "series": series(now), "hoerspiele": hoerspiele(now)}
    OUT.write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")))
    print(f"Statistik → {OUT.relative_to(ROOT)} ({OUT.stat().st_size // 1024} KB)")


if __name__ == "__main__":
    main()
