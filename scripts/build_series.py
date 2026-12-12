#!/usr/bin/env python3
"""Mediathek-Kino – Serien

Baut data/series.json: fiktionale Serien aus den ÖR-Mediatheken mit belastbarer
IMDb- bzw. TMDB-Wertung, eine Karte pro Serie mit den abrufbaren Folgen.

1. MediathekViewWeb: pro Sender alle Beiträge von 18 bis 100 min der letzten DAYS
   Tage, davon nur die mit Folgen-Kennung im Titel („(S01/E05)“, „Folge 5“,
   „Episode 5“, „(3/8)“).
2. Gruppieren nach Serienname (MVW-Thema; bei ARTE steht er im Titel vor „(n/m)“).
3. TMDB-Abgleich über /search/tv (exakter Name/Originalname, auch ohne
   Untertitel/„Staffel n“). Mehrere gleichnamige Serien → die, deren deutsche
   Folgentitel am besten zu den MVW-Titeln passen.
4. Nicht-Fiktionales raus (TMDB-Genres Doku, Reality, Talk, News, Soap, Kids).
5. Zweiter MVW-Durchlauf pro gefundener Serie ohne Zeitfenster (ältere Folgen,
   die noch online sind).
6. IMDb-Wertung aus dem Dataset (gilt für die ganze Serie, nicht pro Staffel).

Nutzt die Hilfsfunktionen aus build.py (TMDB-Key, Session, IMDb-Dataset).
"""
import base64
import json
import os
import re
import sys
import time
import unicodedata
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(__file__))
from build import (BROWSER_UA, CACHE, CHANNELS, ROOT, S, _iso, availability,  # noqa: E402
                   imdb_ratings, log, page_get, tmdb, tmdb_extras)

OUT = ROOT / "data" / "series.json"
VIDEOS_OUT = ROOT / "data" / "series-videos.json"   # Videodateien je Folge/Sender, für die JSON-Exporte
DAYS = int(os.environ.get("SERIES_DAYS", "365"))  # MVW behält bei Wiederholungen das alte Datum (z. B. The Rookie)
MIN_DUR, MAX_DUR = 18 * 60, 100 * 60
MIN_EPISODES = 2
MIN_IMDB_VOTES = 250        # Serien haben weniger Stimmen als Filme (Filme: 500)
MIN_TMDB_VOTES = 100
# neue deutschsprachige Produktionen haben auf IMDb anfangs kaum Stimmen (z. B. „Nine to Five –
# Das Amt“: 134) – für Serien aus DE/AT/CH mit Start in den letzten 2 Jahren reichen 100
MIN_IMDB_VOTES_NEW_DACH = 100
DACH = {"DE", "AT", "CH"}
# Von Hand ausgeschlossen (TMDB-ID): richtig zugeordnet, gehört aber nicht in die Serienliste
EXCLUDE_TMDB = {
    33466,   # „Alice im Wunderland“ (2009): Zweiteiler, eher ein Film (ORF)
}
NONFICTION = {99, 10763, 10764, 10766, 10767, 10762}   # Doku, News, Reality, Soap, Talk, Kids

SKIP_VARIANT = re.compile(r"audiodeskription|gebärdensprache|hörfassung|\bAD\b|\bDGS\b", re.I)
OV_HINT = re.compile(r"originalversion|originalfassung|\bomu\b|\bov\b|englisch|französisch", re.I)
SXE = re.compile(r"\(?\bS(\d{1,2})\s*/?\s*E(\d{1,3})\b\)?", re.I)
FOLGE = re.compile(r"\b(?:Folge|Episode)\s*(\d{1,4})\b", re.I)
NM = re.compile(r"\((\d{1,3})/(\d{1,3})\)")
STAFFEL = re.compile(r"\bStaffel\s*(\d{1,2})\b", re.I)


def is_variant(x):
    """Audiodeskription/Gebärdensprache: im Titel – oder nur in der ARD-Adresse (Base64-ID)."""
    if SKIP_VARIANT.search(x.get("title") or ""):
        return True
    u = x.get("url_website") or ""
    if "ardmediathek.de/" in u:
        try:
            dec = base64.urlsafe_b64decode(u.rstrip("/").split("/")[-1] + "==").decode("utf-8", "ignore")
        except ValueError:
            return False
        return bool(re.search(r"audiodeskription|gebaerdensprache|gebärdensprache", dec, re.I))
    return False


def norm(s):
    s = unicodedata.normalize("NFKD", (s or "").lower()).replace("ß", "ss")
    return re.sub(r"[^a-z0-9]", "", s)


def mvw_query(queries, size=1000, max_pages=30, cutoff=None):
    out, off = [], 0
    for _ in range(max_pages):
        body = {"queries": queries, "duration_min": MIN_DUR, "duration_max": MAX_DUR,
                "future": True, "sortBy": "timestamp", "sortOrder": "desc",
                "offset": off, "size": size}
        for attempt in range(3):
            try:
                r = S.post("https://mediathekviewweb.de/api/query", data=json.dumps(body),
                           headers={"Content-Type": "text/plain"}, timeout=90)
                r.raise_for_status()
                break
            except requests_errors() as e:
                if attempt == 2:
                    raise
                log("MVW-Fehler, neuer Versuch:", e)
                time.sleep(3)
        res = (r.json().get("result") or {}).get("results") or []
        fresh = [x for x in res if cutoff is None or x["timestamp"] >= cutoff]
        out += [x for x in fresh if x["channel"] in CHANNELS]
        if len(fresh) < len(res) or len(res) < size:
            break
        off += size
    return out


def requests_errors():
    import requests
    return (requests.RequestException,)


# ── Folgen erkennen ──────────────────────────────────────────────────────────
def parse_episode(x):
    """→ (Serienname, Staffel, Folge, Folgentitel) oder None, wenn keine Serienfolge."""
    t, topic = x["title"] or "", x["topic"] or ""
    m_sxe, m_folge, m_nm = SXE.search(t), FOLGE.search(t), NM.search(t)
    if not (m_sxe or m_folge or m_nm):
        return None
    if x["channel"] == "ARTE.DE" and topic.startswith("Fernsehfilme und Serien"):
        m = re.match(r"(.+?)\s*\(\d+/\d+\)", t)
        if not m:
            return None
        name = m.group(1).strip(" -–:")
        rest = t[m.end():]
    else:
        name = topic
        rest = t
    season = None
    ms = STAFFEL.search(topic) or STAFFEL.search(t)
    name = STAFFEL.sub("", name).strip(" -–:,")
    if ms:
        season = int(ms.group(1))
    if m_sxe:
        season, ep = int(m_sxe.group(1)), int(m_sxe.group(2))
    elif m_folge:
        ep = int(m_folge.group(1))
    else:
        ep = int(m_nm.group(1))
    # Folgentitel: Kennungen und Varianten-Klammern entfernen
    et = SXE.sub("", rest)
    et = FOLGE.sub("", et)
    et = NM.sub("", et)
    et = STAFFEL.sub("", et)
    et = re.sub(r"\((?:[^)]*(?:untertitel|original|fassung|version|englisch|französisch)[^)]*)\)", "", et, flags=re.I)
    et = re.sub(r"\s{2,}", " ", et).strip(" -–:,|")
    if norm(et) == norm(name):
        et = ""
    return name, season, ep, et


def collect():
    cutoff = time.time() - DAYS * 86400
    items = {}
    for ch in sorted(CHANNELS):
        res = mvw_query([{"fields": ["channel"], "query": ch}], cutoff=cutoff)
        for x in res:
            items[x["id"]] = x
        log(f"  {ch}: {len(res)}")
    log(f"MVW: {len(items)} Beiträge 18–100 min der letzten {DAYS} Tage")
    return items


def group(items):
    groups = {}
    for x in items.values():
        if is_variant(x):
            continue
        p = parse_episode(x)
        if not p:
            continue
        name, season, ep, et = p
        if len(norm(name)) < 2:
            continue
        g = groups.setdefault(norm(name), {"name": name, "items": {}})
        g["items"][x["id"]] = (x, season, ep, et)
    return groups


# ── TMDB ─────────────────────────────────────────────────────────────────────
TV_CACHE = CACHE / "tmdb_tv.json"
tv_cache = json.loads(TV_CACHE.read_text()) if TV_CACHE.exists() else {}


def cached(key, fn, max_age=14 * 86400):
    c = tv_cache.get(key)
    if c and time.time() - c["t"] < max_age:
        return c["v"]
    v = fn()
    tv_cache[key] = {"t": time.time(), "v": v}
    return v


def name_variants(name):
    vs = [name]
    for sep in (" - ", " – ", ": "):
        if sep in name:
            vs.append(name.split(sep)[0])
    vs.append(re.sub(r"\s*\(\d{4}\)$", "", name))
    out = []
    for v in vs:
        v = v.strip()
        if v and v not in out:
            out.append(v)
    return out


def season_titles(tv_id, season):
    d = cached(f"season:{tv_id}:{season}", lambda: tmdb(f"/tv/{tv_id}/season/{season}", language="de-DE"))
    return {norm(e.get("name")) for e in (d or {}).get("episodes", []) if e.get("name")}


def match_tv(g):
    names = name_variants(g["name"])
    cands = {}
    for n in names:
        r = cached(f"search:{n.lower()}", lambda n=n: tmdb("/search/tv", query=n, language="de-DE"))
        for c in (r or {}).get("results", [])[:10]:
            if norm(n) in (norm(c.get("name")), norm(c.get("original_name"))):
                cands.setdefault(c["id"], c)
        if cands:
            break
    if not cands:
        return None
    cands = list(cands.values())
    durs = sorted((x["duration"] or 0) / 60 for (x, *_rest) in g["items"].values())
    mvw_min = durs[len(durs) // 2] if durs else None

    def runtime_off(c):
        """Abweichung der Folgenlänge MVW ↔ TMDB in Prozent (None = TMDB weiß es nicht)."""
        d = details(c["id"]) or {}
        # last_episode_to_air ist verlässlicher (episode_run_time ist teils Unsinn, z. B. „Kafka“: 268)
        rt = (d.get("last_episode_to_air") or {}).get("runtime") or (d.get("episode_run_time") or [None])[0]
        if not rt or not mvw_min:
            return None
        return abs(mvw_min - rt) / max(rt, 1)

    def runtime_fits(c):
        # Sender schneiden Folgen oft anders (90-min-Folge als 2 × 45 min oder umgekehrt) → Faktor 2 erlaubt
        off = runtime_off(c)
        if off is None:
            return True
        d = details(c["id"]) or {}
        rt = (d.get("last_episode_to_air") or {}).get("runtime") or (d.get("episode_run_time") or [None])[0]
        # Zeichentrick mit langen Folgen ist fast immer eine Namensgleichheit (ARTE „Blood“ ↔ Anime „Blood+“)
        if 16 in (c.get("genre_ids") or []) and mvw_min and mvw_min > 35:
            return False
        return any(abs(mvw_min - r) / r <= 0.45 for r in (rt, rt * 2, rt / 2))

    cands = [c for c in cands if runtime_fits(c)]
    if not cands:
        return None
    if g.get("year") and len(cands) > 1:
        near = [c for c in cands if (c.get("first_air_date") or "")[:4].isdigit()
                and abs(int(c["first_air_date"][:4]) - g["year"]) <= 3]
        cands = near or cands
    if len(cands) > 1:
        # gleichnamige Serien: Folgentitel der gesehenen Staffeln vergleichen, dann Folgenlänge
        eps = [(s, et) for (_, s, _, et) in g["items"].values() if et]
        seasons = sorted({s or 1 for s, _ in eps})[:3] or [1]
        titles = {norm(et) for _, et in eps}

        def overlap(c):
            st = set()
            for s in seasons:
                st |= season_titles(c["id"], s)
            return len(titles & st)
        cands = sorted(cands, key=lambda c: (overlap(c), -(runtime_off(c) if runtime_off(c) is not None else 0.3),
                                             c.get("vote_count") or 0), reverse=True)
    return cands[0]


def details(tv_id):
    return cached(f"tv:{tv_id}", lambda: tmdb(f"/tv/{tv_id}", language="de-DE",
                                              append_to_response="external_ids"), max_age=7 * 86400)


# ── Verfügbarkeit über die Serien-Übersicht der Mediathek ───────────────────
# ZDF/ZDFneo: Übersichtsseite (Next.js-Daten im HTML) je Staffel mit ?staffel=N,
#             pro Folge sharingUrl + visibleTo.
# ARD (inkl. ONE und Dritte): page-gateway „grouping“ der Serie, alle Staffeln in einem Abruf,
#             pro Folge id + availableTo.
# Folgen, die dort fehlen, sind offline – sofern die Übersicht vollständig war; sonst und bei
# allen anderen Sendern (ARTE, ORF, 3sat, SRF) die Einzelprüfung aus build.py.
ZDF_BASE = re.compile(r"^(https://www\.zdf\.de/video/serien/[^/?#]+)/[^/?#]+")
_zdf_cache, _ard_cache = {}, {}


def _zdf_html(url):
    r = page_get(url)
    if r.status_code != 200:
        return None
    return r.text.replace('\\"', '"')


def zdf_overview(base):
    """→ ({folgen-url: until-ts|None}, vollständig) oder None, wenn die Übersicht nichts hergibt."""
    if base in _zdf_cache:
        return _zdf_cache[base]
    res = None
    try:
        h = _zdf_html(base)
        if h:
            seasons = sorted({int(a or b) for a, b in re.findall(
                r'"number":(\d+),"title":"Staffel \d+"|"title":"Staffel \d+","number":(\d+)', h)})
            pages = [h] + [p for p in (_zdf_html(f"{base}?staffel={n}") for n in seasons) if p]
            eps, by_se, complete = {}, {}, True
            years = re.findall(r'"productionYear":(\d{4})', "".join(pages))
            for h in pages:
                complete = complete and 'hasNextPage":true' not in h
                for m in re.finditer(r'"sharingUrl":"(https://www\.zdf\.de/video/[^"]+)"', h):
                    if not m.group(1).startswith(base + "/"):
                        continue
                    seg = h[m.end():m.end() + 6000]
                    nxt = seg.find('"sharingUrl"')
                    seg = seg if nxt < 0 else seg[:nxt]
                    vt = re.search(r'"visibleTo":"([^"]+)"', seg)
                    eps[m.group(1)] = _iso(vt.group(1)) if vt else eps.get(m.group(1))
                    ei = re.search(r'"seasonNumber":(\d+),"episodeNumber":(\d+)', seg)
                    ee = re.search(r'"episodeNumber":(\d+)', seg)
                    vf = re.search(r'"visibleFrom":"([^"]+)"', seg)
                    tt = re.search(r'"title":"([^"]+)"', h[max(0, m.start() - 400):m.start()])
                    hit = {"url": m.group(1), "until": eps[m.group(1)], "title": tt.group(1) if tt else "",
                           "duration": None, "since": _iso(vf.group(1)) if vf else None}
                    if ei:
                        by_se.setdefault((int(ei.group(1)), int(ei.group(2))), hit)
                    elif ee:      # Retro-Serien ohne Staffeln (z. B. „Patrik Pacard“)
                        by_se.setdefault((1, int(ee.group(1))), hit)
            res = (eps, complete, by_se, sorted({int(y) for y in years})) if eps else None
    except Exception as e:      # Übersicht kaputt → Einzelprüfung
        log("ZDF-Übersicht", base, e)
    _zdf_cache[base] = res
    return res


# Themenseiten des ZDF mit Serien, die MVW kaum führt (alte Serien ohne Folgenkennung im Titel).
# Nur Serien (collectionType *SERIES*), keine Filme.
ZDF_SERIES_PAGES = ["https://www.zdf.de/themenseite-retro-102"]


def zdf_page_series(url):
    h = _zdf_html(url) or ""
    out = {}
    for m in re.finditer(r'"title":"([^"]{2,80})"[^{}]{0,400}?"canonical":"([a-z0-9-]+)","collectionType":"[A-Z_]*SERIES"', h):
        out.setdefault(m.group(2), m.group(1))
    for m in re.finditer(r'"canonical":"([a-z0-9-]+)","collectionType":"[A-Z_]*SERIES"', h):
        if m.group(1) not in out:
            t = re.findall(r'"title":"([^"]{2,80})"', h[max(0, m.start() - 600):m.start()])
            if t:
                out[m.group(1)] = t[-1]
    return [(t, f"https://www.zdf.de/video/serien/{c}") for c, t in out.items()]


ARD_API = "https://api.ardmediathek.de/page-gateway/pages/ard"


def ard_show(ids):
    for vid in ids[:4]:
        try:
            r = S.get(f"{ARD_API}/item/{vid}", headers=BROWSER_UA, timeout=30)
            if r.status_code != 200:
                continue
            show = (r.json().get("widgets") or [{}])[0].get("show") or {}
            if show.get("id"):
                return show["id"]
        except Exception:
            continue
    return None


def ard_overview(show_id):
    if show_id in _ard_cache:
        return _ard_cache[show_id]
    res = None
    try:
        r = S.get(f"{ARD_API}/grouping/{show_id}", params={"seasoned": "true"}, headers=BROWSER_UA, timeout=30)
        if r.status_code == 200:
            widgets = r.json().get("widgets") or []
            seasonal = [w for w in widgets if (w.get("title") or "").startswith("Staffel")]
            eps, by_se = {}, {}
            for w in widgets:
                variant = re.search(r"audiodeskription|gebärden|originalversion|\bomu\b|\bov\b", w.get("title") or "", re.I)
                for t in w.get("teasers") or []:
                    if not t.get("id"):
                        continue
                    until = _iso(t["availableTo"]) if t.get("availableTo") else None
                    eps[t["id"]] = until
                    m = SXE.search(t.get("longTitle") or t.get("mediumTitle") or "")
                    if m and not variant:
                        title = re.sub(r"\s*\(S\d+/E\d+\)|^Folge \d+:?\s*|\s*·\s*Staffel \d+.*$", "",
                                       t.get("longTitle") or "").strip(" |-")
                        by_se.setdefault((int(m.group(1)), int(m.group(2))),
                                         {"url": f"https://www.ardmediathek.de/video/{t['id']}", "until": until,
                                          "title": title, "duration": round((t.get("duration") or 0) / 60) or None})
            check = seasonal or widgets
            complete = all(len(w.get("teasers") or []) >= ((w.get("pagination") or {}).get("totalElements") or 0)
                           for w in check)
            res = (eps, complete, by_se, []) if eps else None
    except Exception as e:
        log("ARD-Übersicht", show_id, e)
    _ard_cache[show_id] = res
    return res


def strip_series_name(title, s):
    for n in {s.get("mvw_name"), s.get("title")} - {None}:
        title = re.sub(r"^" + re.escape(n) + r"\s*[:\-–|]\s*", "", title or "", flags=re.I)
    return title.strip()


def add_missing(s, by_se, channel):
    """Folgen, die nur in der Mediathek-Übersicht stehen (MVW kennt nicht alle), ergänzen."""
    have = {(e["s"] or 1, e["e"]) for e in s["episodes"]}
    n = 0
    for (sn, en), hit in by_se.items():
        if (sn, en) in have:
            continue
        s["episodes"].append({"s": sn, "e": en, "title": hit["title"], "offers": [
            {"channel": channel, "url": hit["url"], "since": hit.get("since"), "duration": hit["duration"],
             "ov": False, "until": hit["until"]}]})
        n += 1
    s["episodes"].sort(key=lambda e: (e["s"] or 0, e["e"]))
    return n


def check_availability(series):
    """Setzt offer.until, wirft Offline-Folgen raus, sammelt Übersichtsseiten pro Sender."""
    now = time.time()
    single = []                     # (offer) für die Einzelprüfung
    stats = {"overview": 0, "gone": 0, "single": 0, "added": 0}
    for s in series:
        pages = {}
        offers = [(e, o) for e in s["episodes"] for o in e["offers"]]
        # ZDF
        bases = {ZDF_BASE.match(o["url"] or "").group(1) for _, o in offers if ZDF_BASE.match(o["url"] or "")}
        for base in bases | set(s.pop("zdf_bases", [])):
            ov = zdf_overview(base)
            mine = [(e, o) for e, o in offers if (o["url"] or "").startswith(base + "/")]
            zch = mine[0][1]["channel"] if mine else "ZDF"
            if ov:
                pages.setdefault(base, {"channel": zch, "url": base, "label": "ZDF-Mediathek"})
            for e, o in mine:
                if ov and o["url"] in ov[0]:
                    o["until"] = ov[0][o["url"]]
                    stats["overview"] += 1
                elif ov and (e["s"] or 1, e["e"]) in ov[2]:
                    hit = ov[2][(e["s"] or 1, e["e"])]
                    o["url"], o["until"] = hit["url"], hit["until"]
                    stats["overview"] += 1
                elif ov and ov[1]:
                    o["gone"] = True
                else:
                    single.append(o)
            if ov:
                stats["added"] += add_missing(s, ov[2], zch)
        # ARD
        ard_eo = [(e, o) for e, o in offers if "ardmediathek.de/" in (o["url"] or "")]
        ard = [o for _, o in ard_eo]
        if ard:
            ids = [o["url"].rstrip("/").split("/")[-1] for o in ard]
            sid = ard_show(ids)
            ov = ard_overview(sid) if sid else None
            if ov:
                pages.setdefault(sid, {"channel": ard[0]["channel"], "url": f"https://www.ardmediathek.de/serie/{sid}",
                                       "label": "ARD-Mediathek"})
            for (e, o), vid in zip(ard_eo, ids):
                if ov and vid in ov[0]:
                    o["until"] = ov[0][vid]
                    stats["overview"] += 1
                elif ov and (e["s"] or 1, e["e"]) in ov[2]:
                    hit = ov[2][(e["s"] or 1, e["e"])]
                    o["url"], o["until"] = hit["url"], hit["until"]
                    stats["overview"] += 1
                elif ov and ov[1]:
                    o["gone"] = True
                else:
                    single.append(o)
            if ov:
                stats["added"] += add_missing(s, ov[2], ard[0]["channel"])
        single += [o for _, o in offers if "until" not in o and not o.get("gone") and o not in single
                   and not ZDF_BASE.match(o["url"] or "") and "ardmediathek.de/" not in (o["url"] or "")]
        s["pages"] = list(pages.values())
    # Einzelprüfung (Cache aus build.py: cache/availability.json)
    urls = sorted({o["url"] for o in single if o["url"]})
    stats["single"] = len(urls)
    av = availability(urls) if urls else {}
    for o in single:
        a = av.get(o["url"]) or {}
        if a.get("gone"):
            o["gone"] = True
        else:
            o["until"] = a.get("until")
            if a.get("geo"):
                o["geo"] = a["geo"]
    # aufräumen: Offline-Folgen und abgelaufene raus
    for s in series:
        for e in s["episodes"]:
            seen = set()     # nach dem Umbiegen auf Übersichts-Links können zwei Sender dieselbe Seite haben
            e["offers"] = [o for o in e["offers"] if not o.pop("gone", False) and not (o.get("until") and o["until"] < now)
                           and not (o["url"] in seen or seen.add(o["url"]))]
        before = len(s["episodes"])
        s["episodes"] = [e for e in s["episodes"] if e["offers"]]
        stats["gone"] += before - len(s["episodes"])
        for e in s["episodes"]:      # „Die Rosenheim-Cops : Liebe bis zum Ende“ → „Liebe bis zum Ende“
            e["title"] = strip_series_name(e["title"], s)
        s["channels"] = sorted({o["channel"] for e in s["episodes"] for o in e["offers"]})
        s["since"] = max((o["since"] for e in s["episodes"] for o in e["offers"] if o["since"]), default=None)
    log(f"Verfügbarkeit: {stats['overview']} Angebote über Serien-Übersichten, {stats['single']} einzeln geprüft, "
        f"{stats['gone']} Folgen offline, {stats['added']} Folgen aus den Übersichten ergänzt")
    return [s for s in series if s["episodes"]]


# ── Trailer ──────────────────────────────────────────────────────────────────
def find_trailer(name):
    """Neuester Trailer der Serie bei MVW (direkte MP4 vom Sender, keine Stream-Playlist)."""
    body = {"queries": [{"fields": ["topic", "title"], "query": name}, {"fields": ["title"], "query": "trailer"}],
            "duration_max": 600, "future": True, "sortBy": "timestamp", "sortOrder": "desc", "size": 30}
    try:
        r = S.post("https://mediathekviewweb.de/api/query", data=json.dumps(body),
                   headers={"Content-Type": "text/plain"}, timeout=60)
        res = (r.json().get("result") or {}).get("results") or []
    except Exception:
        return None
    for x in res:
        u = x.get("url_video") or ""
        if (x["channel"] not in CHANNELS or "trailer" not in (x["title"] or "").lower() or is_variant(x)
                or not u.startswith("https://") or re.search(r"\.m3u8|/manifest", u)):
            continue
        # Thema = Serienname; Titeltreffer nur bei langen Namen als ganzes Wort
        # (sonst „Mum“ → „Neues von den Mumins“, „Time“ → „Mai time is now“)
        if norm(x["topic"]) != norm(name) and not (
                len(norm(name)) >= 8 and re.search(r"(?<!\w)" + re.escape(name) + r"(?!\w)", x["title"] or "", re.I)):
            continue
        try:
            h = S.head(u, timeout=15, allow_redirects=True)
            if h.status_code not in (200, 206):
                continue
        except Exception:
            continue
        return {"url": u, "title": x["title"], "channel": x["channel"], "duration": x["duration"]}
    return None


def season_poster(d, eps):
    """Plakat der neuesten Staffel, die in der Mediathek steht – passt zu dem, was man sieht
    (z. B. „Hubert ohne Staller“: Serienplakat zeigt noch „Hubert und Staller“)."""
    posters = {x["season_number"]: x.get("poster_path") for x in (d or {}).get("seasons") or []}
    for n in sorted({e["s"] for e in eps if e.get("s")}, reverse=True):
        if posters.get(n):
            return posters[n]
    return None


def add_extras(series):
    """Besetzung + Erfinder von TMDB; YouTube-Trailer nur, wenn es keinen aus der Mediathek gibt."""
    ex = tmdb_extras([s["tmdb_id"] for s in series], kind="tv")
    for s in series:
        x = ex.get(s["tmdb_id"]) or {}
        s["cast"], s["directors"] = x.get("cast") or [], x.get("directors") or []
        s["yt_trailer"] = None if s.get("trailer") else x.get("trailer")


def season_dates(d):
    return {str(x["season_number"]): {"date": x["air_date"], "episodes": x.get("episode_count")}
            for x in (d or {}).get("seasons") or [] if x.get("air_date") and x.get("season_number")}


# ── Ausgabe ──────────────────────────────────────────────────────────────────
def build_episodes(g):
    """Folgen zusammenfassen: gleiche (Staffel, Folge) über Sender/Varianten hinweg."""
    eps = {}
    for x, season, ep, et in g["items"].values():
        key = (season or 0, ep)
        e = eps.setdefault(key, {"s": season, "e": ep, "title": et, "offers": {}})
        if et and (not e["title"] or len(et) < len(e["title"])):
            e["title"] = et
        ch = x["channel"]
        o = e["offers"].get(ch)
        is_ov = bool(OV_HINT.search(x["title"] or ""))
        if o is None:
            o = e["offers"][ch] = {"channel": ch, "url": x["url_website"], "since": x["timestamp"],
                                   "duration": round((x["duration"] or 0) / 60), "ov": False, "videos": []}
        # Videodatei (für die JSON-Exporte, nicht fürs Frontend – landet in series-videos.json)
        video = x.get("url_video_hd") or x.get("url_video")
        label = "OV" if is_ov else "Deutsch"
        if video and not any(v["label"] == label for v in o["videos"]):
            o["videos"].append({"label": label, "url": video})
        if is_ov:
            o["ov"] = True
        else:
            o["url"] = x["url_website"] or o["url"]
            o["since"] = min(o["since"], x["timestamp"])
    out = []
    for (s, n), e in sorted(eps.items()):
        e["offers"] = sorted(e["offers"].values(), key=lambda o: o["channel"])
        out.append(e)
    return out


def main():
    items = collect()
    groups = group(items)
    groups = {k: g for k, g in groups.items()
              if len({(s, e) for (_, s, e, _) in g["items"].values()}) >= MIN_EPISODES}
    log(f"Serien-Kandidaten mit >= {MIN_EPISODES} Folgen: {len(groups)}")

    matched = []
    for k, g in sorted(groups.items(), key=lambda kv: -len(kv[1]["items"])):
        c = match_tv(g)
        if not c:
            continue
        if NONFICTION & set(c.get("genre_ids") or []) or c["id"] in EXCLUDE_TMDB:
            continue
        matched.append((g, c))
    log(f"TMDB: {len(matched)} fiktionale Serien zugeordnet")

    # gleiche TMDB-Serie unter mehreren Namen (z. B. „Charité“ + „Charité 1961“) zusammenlegen
    by_id = {}
    for g, c in matched:
        if c["id"] in by_id:
            by_id[c["id"]][0]["items"].update(g["items"])
        else:
            by_id[c["id"]] = (g, c)

    # Serien von ZDF-Themenseiten (Retro): Folgen kommen aus der ZDF-Übersicht
    n_retro = 0
    for page in ZDF_SERIES_PAGES:
        for title, base in zdf_page_series(page):
            g = {"name": title, "items": {}, "zdf_bases": [base], "curated": True}
            ov = zdf_overview(base)
            if ov and ov[3]:
                g["year"] = ov[3][0]      # frühestes Produktionsjahr, z. B. „Anna“ 1987 statt der ital. „Anna“ 2021
            c = match_tv(g)
            if not c or NONFICTION & set(c.get("genre_ids") or []):
                log("  Themenseite, nicht zugeordnet:", title)
                continue
            if c["id"] in by_id:
                by_id[c["id"]][0].setdefault("zdf_bases", []).append(base)
                by_id[c["id"]][0]["curated"] = True
            else:
                by_id[c["id"]] = (g, c)
                n_retro += 1
    log(f"ZDF-Themenseiten: {n_retro} zusätzliche Serien")

    # Details + IMDb
    rows = []
    for tv_id, (g, c) in by_id.items():
        d = details(tv_id) or {}
        rows.append((g, c, d))
    ratings = imdb_ratings({(d.get("external_ids") or {}).get("imdb_id") for _, _, d in rows} - {None})

    # zweiter Durchlauf: ältere Folgen ohne Zeitfenster für die, die es in die Liste schaffen
    series = []
    for g, c, d in rows:
        tv_id = c["id"]
        imdb_id = (d.get("external_ids") or {}).get("imdb_id")
        ir, iv = ratings.get(imdb_id, (None, 0))
        tv_votes = d.get("vote_count") or 0
        # redaktionell ausgewählte Serien (ZDF-Retro-Seite) ohne Mindeststimmen
        dach_new = (bool(DACH & set(d.get("origin_country") or []))
                    and (d.get("first_air_date") or "0")[:4] >= str(datetime.now().year - 2))
        min_imdb = MIN_IMDB_VOTES_NEW_DACH if dach_new else MIN_IMDB_VOTES
        if not (iv >= min_imdb or tv_votes >= MIN_TMDB_VOTES or g.get("curated")):
            continue
        # Zweiteiler sind eher Filme als Serien (Aufschneider, Sturm kommt auf, The Miniaturist …)
        if 0 < (d.get("number_of_episodes") or 0) <= 2:
            continue
        for x in mvw_query([{"fields": ["topic", "title"], "query": g["name"]}], max_pages=5):
            if x["id"] in g["items"] or is_variant(x):
                continue
            p = parse_episode(x)
            if p and norm(p[0]) == norm(g["name"]):
                g["items"][x["id"]] = (x, *p[1:])
        eps = build_episodes(g)
        channels = sorted({o["channel"] for e in eps for o in e["offers"]})
        first = d.get("first_air_date") or ""
        last = d.get("last_air_date") or ""
        series.append({
            "tmdb_id": c["id"],
            "imdb_id": imdb_id,
            "title": d.get("name") or g["name"],
            "mvw_name": g["name"],
            "original_title": d.get("original_name"),
            "year": int(first[:4]) if first[:4].isdigit() else None,
            "year_end": int(last[:4]) if last[:4].isdigit() and d.get("status") in ("Ended", "Canceled") else None,
            "seasons": d.get("number_of_seasons"),
            "episodes_total": d.get("number_of_episodes"),
            # Serien von der ZDF-Retro-Seite bekommen zusätzlich das Genre „Retro“ (Filter-Chip)
            "genres": [x["name"] for x in d.get("genres", [])] + (["Retro"] if g.get("curated") else []),
            "countries": d.get("origin_country") or [],
            "overview": d.get("overview") or c.get("overview") or "",
            "poster": season_poster(d, eps) or d.get("poster_path") or c.get("poster_path"),
            "backdrop": d.get("backdrop_path") or c.get("backdrop_path"),
            "tmdb_rating": round(d.get("vote_average") or 0, 1),
            "tmdb_votes": tv_votes,
            "imdb_rating": ir,
            "imdb_votes": iv,
            "channels": channels,
            "since": max((o["since"] for e in eps for o in e["offers"]), default=None),
            "episodes": eps,
            # Erstausstrahlung pro Staffel (TMDB), Schlüssel = Staffelnummer als String
            "season_dates": season_dates(d),
            "zdf_bases": g.get("zdf_bases") or [],
        })
    TV_CACHE.write_text(json.dumps(tv_cache, ensure_ascii=False))
    series = check_availability(series)
    for s in series:
        s["trailer"] = find_trailer(s["mvw_name"])
    log(f"Trailer: {sum(1 for s in series if s['trailer'])} von {len(series)} Serien")
    add_extras(series)
    series.sort(key=lambda s: -(s["imdb_rating"] or s["tmdb_rating"] - 0.3))
    # Videodateien in eine eigene Datei auslagern (series.json lädt das Frontend komplett)
    videos = {}
    for sr in series:
        for e in sr["episodes"]:
            for o in e["offers"]:
                v = o.pop("videos", None)
                if v:
                    videos[f"{sr['tmdb_id']}|{e.get('s') or 0}|{e['e']}|{o['channel']}"] = v
    VIDEOS_OUT.write_text(json.dumps(videos, ensure_ascii=False, separators=(",", ":")))
    OUT.write_text(json.dumps({"generated": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                               "count": len(series), "series": series}, ensure_ascii=False))
    log(f"Fertig: {len(series)} Serien, {sum(len(s['episodes']) for s in series)} Folgen → {OUT.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
