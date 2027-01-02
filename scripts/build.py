#!/usr/bin/env python3
"""
Mediathek-Kino (mediathekkino.de): baut data/films.json

1. Lange Beiträge (>= 75 min) der öffentlich-rechtlichen Sender
   MediathekViewWeb holen (pro Sender, weil die API max. 10.000 Treffer liefert)
2. Kandidaten für Spielfilme herausfiltern (Thema/Beschreibung), Varianten
   (Untertitel, OV, Audiodeskription …) zusammenfassen
3. Mit TMDB abgleichen (Titel + Jahr aus der Beschreibung + Laufzeit)
4. IMDb-Wertungen aus den offiziellen IMDb-Datasets dazu, optional OMDb
   (Rotten Tomatoes, Metacritic), wenn ein Key in config.local.json steht
5. JSON für die Seite schreiben

Caches liegen in cache/ (TMDB-Abgleich, IMDb-Dataset, OMDb).
"""
import gzip
import json
from collections import Counter
import os
import re
import sys
import time
import unicodedata
from datetime import datetime, timezone
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parent.parent
CACHE = ROOT / "cache"
OUT = ROOT / "data" / "films.json"
CACHE.mkdir(exist_ok=True)

cfg = {}
if (ROOT / "config.local.json").exists():
    cfg = json.loads((ROOT / "config.local.json").read_text())
TMDB_KEY = os.environ.get("TMDB_KEY") or cfg.get("tmdb_key")
OMDB_KEY = os.environ.get("OMDB_KEY") or cfg.get("omdb_key")
# Prüf-Proxy auf mediathekkino.de (All-Inkl, DE): GitHub-Runner stehen in den USA
# und bekommen geogesperrte Videodateien/Seiten nicht. Ohne Konfiguration direkt.
CHECK_PROXY = os.environ.get("CHECK_PROXY") or cfg.get("check_proxy")
CHECK_TOKEN = os.environ.get("CHECK_TOKEN") or cfg.get("check_token")
if not TMDB_KEY:
    sys.exit("TMDB_KEY fehlt (config.local.json oder Umgebungsvariable)")

# nur deutschsprachige Angebote (ARTE.FR/.EN/… raus)
CHANNELS = {"ARD", "ZDF", "ARTE.DE", "3Sat", "ONE", "ZDFneo", "ZDF-tivi", "BR", "SWR", "WDR",
            "NDR", "MDR", "HR", "RBB", "SR", "ORF", "SRF", "KiKA", "Radio Bremen TV"}
MIN_DURATION = 75 * 60
MIN_IMDB_VOTES = 500       # darunter gilt eine IMDb-Wertung als zu dünn
MAX_TMDB_LOOKUPS = int(os.environ.get("MAX_TMDB_LOOKUPS", "3000"))
MISS_RETRY_DAYS = 14

S = requests.Session()
S.headers["User-Agent"] = "mediathekkino.de/0.1 (+https://mediathekkino.de)"


def log(*a):
    print(*a, file=sys.stderr, flush=True)


# ── 1. MediathekViewWeb ──────────────────────────────────────────────────────
# Pro Sender alle Beiträge >= 75 min der letzten DAYS Tage, neueste zuerst
# (zusammen nur ~1.800 Einträge). Gefiltert wird danach in candidates().
DAYS = int(os.environ.get("DAYS", "180"))


FILM_TOPIC_QUERIES = ["film", "filme", "spielfilm", "spielfilme", "fernsehfilm", "kino"]


def fetch_mvw():
    cutoff = time.time() - DAYS * 86400
    seen = {}
    for ch in sorted(CHANNELS):
        off = 0
        while True:
            body = {"queries": [{"fields": ["channel"], "query": ch}],
                    "duration_min": MIN_DURATION, "future": True,
                    "sortBy": "timestamp", "sortOrder": "desc",
                    "offset": off, "size": 500}
            r = S.post("https://mediathekviewweb.de/api/query", data=json.dumps(body),
                       headers={"Content-Type": "text/plain"}, timeout=60)
            r.raise_for_status()
            res = (r.json().get("result") or {}).get("results") or []
            fresh = [x for x in res if x["timestamp"] >= cutoff]
            for x in fresh:
                if x["channel"] in CHANNELS:
                    seen[x["id"]] = x
            if len(fresh) < len(res) or len(res) < 500:
                break
            off += 500
    n_recent = len(seen)
    # Film-Themen ohne Zeitfenster: MVW führt bei Klassikern oft das Datum der
    # Erstausstrahlung bzw. des ersten Uploads (ARTE „Z“: 2005), obwohl sie
    # aktuell online sind. Ob noch verfügbar, klärt später availability().
    for q in FILM_TOPIC_QUERIES:
        off = 0
        while True:
            body = {"queries": [{"fields": ["topic"], "query": q}],
                    "duration_min": MIN_DURATION, "future": True,
                    "sortBy": "timestamp", "sortOrder": "desc",
                    "offset": off, "size": 1000}
            r = S.post("https://mediathekviewweb.de/api/query", data=json.dumps(body),
                       headers={"Content-Type": "text/plain"}, timeout=60)
            r.raise_for_status()
            res = (r.json().get("result") or {}).get("results") or []
            for x in res:
                if x["channel"] in CHANNELS:
                    seen[x["id"]] = x
            if len(res) < 1000:
                break
            off += 1000
    log(f"MVW: {n_recent} Beiträge >= {MIN_DURATION // 60} min der letzten {DAYS} Tage "
        f"+ {len(seen) - n_recent} ältere aus Film-Themen")
    return list(seen.values())


# ── 2. Kandidaten ────────────────────────────────────────────────────────────
SKIP_VARIANT = re.compile(r"audiodeskription|gebärdensprache|hörfassung|\bAD\b|\bDGS\b", re.I)
VARIANT_WORDS = r"(untertitel|original|englisch|französisch|omu|\bov\b|\bomdu\b|fassung|version|\bswe\b|\beng\b|\bfra\b)"
# Zusatz in Klammern oder hinter Bindestrich, z. B. „(Originalversion mit Untertitel)“, „ - Englisch“
# hinter Bindestrich nur eindeutige Fassungs-Angaben („– Das Original“ ist Teil des Titels)
DASH_VARIANT_WORDS = r"(untertitel|originalversion|originalfassung|originalton|englisch|französisch|\bomu\b|\bov\b)"
VARIANT = re.compile(r"\s*(\([^)]*" + VARIANT_WORDS + r"[^)]*\)|\[[^\]]*" + VARIANT_WORDS + r"[^\]]*\]|\s[-–|]\s[^-–|()]*" + DASH_VARIANT_WORDS + r"[^()]*)\s*$", re.I)


def clean_title(t):
    t = t.strip()
    for _ in range(3):
        t2 = VARIANT.sub("", t).strip()
        if t2 == t:
            break
        t = t2
    t = re.sub(r"^(spielfilm|fernsehfilm|kinofilm|film)\s*[:\-–]\s*", "", t, flags=re.I)
    # Reihen-Etikett vor dem eigentlichen Titel („Edgar Wallace: Der Frosch mit der Maske“)
    t = re.sub(r"^(bryan\s+)?edgar\s+wallace\s*[:\-–]\s*", "", t, flags=re.I)
    t = re.sub(r"\s*[\-–|]\s*(spielfilm|fernsehfilm|der film|film)$", "", t, flags=re.I)
    return t.strip(" -–")


def norm(s):
    s = unicodedata.normalize("NFKD", s.lower())
    s = "".join(c for c in s if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9]+", " ", s).strip()


YEAR = re.compile(r"\b(19[1-9]\d|20[0-3]\d)\b")


def year_hint(desc):
    """Produktionsjahr nur aus typischen Angaben wie „Spielfilm, USA 2007“ oder
    „(F/D 2019)“ – nicht irgendein Jahr aus der Handlung."""
    head = (desc or "")[:200]
    m = re.search(r"(?:spielfilm|fernsehfilm|kinofilm|film|drama|komödie|thriller|western|krimi)[^.\d]{0,40}?\b(19[1-9]\d|20[0-3]\d)\b", head, re.I)
    if m:
        return int(m.group(1))
    m = re.search(r"\b[A-ZÄÖÜ]{1,3}(?:/[A-ZÄÖÜ]{1,3})*\s*,?\s(19[1-9]\d|20[0-3]\d)\b", head)
    return int(m.group(1)) if m else None


ZDF_FAMILY = {"ZDF", "ZDFneo", "3Sat", "ZDF-tivi"}
FILM_URL = re.compile(r"^https://www\.(zdf|3sat)\.de/(video/)?(filme?|animation)/", re.I)
FILM_TOPIC = re.compile(r"film|kino|cinema|märchen", re.I)
NOT_FILM_TOPIC = re.compile(
    r"landesschau|kaffee oder tee|hier und heute|sport|nachtcaf|talk|magazin|nachrichten|tagesschau|"
    r"heute|zib|doku|reportage|konzert|gottesdienst|messe|\blive\b|show|quiz|wunderschön|der tag|"
    r"unterhaltung|im zentrum|kabarett|comedy|bundestag|plenum|debatte|wahl|gala|preisverleihung|"
    r"musikantenstadl|schlager|zirkus|fasnacht|fasching|karneval|kochen|küche|lanz|illner|maischberger|"
    r"hart aber fair|presseclub|phoenix|meine heimat|unterwegs|zu gast|aktuell|ratgeber", re.I)


# Krimireihen mit Episodentiteln, die zufällig wie Kinofilme heißen
# („Tatort – Blinder Fleck“, „Polizeiruf 110 – Abwärts“) – nie Spielfilme im Sinne der Seite
EPISODE_TOPIC = re.compile(r"^(tatort|polizeiruf)\b", re.I)
MULTIPART = re.compile(r"\(\d+/\d+\)")
# Handausschlüsse: Sendungen, die genauso heißen wie ein Kinofilm und ähnlich lang sind, aber etwas
# anderes sind. Titel (norm) → Muster in der Beschreibung; der echte Film bleibt dadurch möglich.
NOT_THE_FILM = {
    "schone bescherung": re.compile(r"trude herr|brettl-spitzen", re.I),   # Theaterstück (WDR), BR-Show
}
# Feste Zuordnung Mediathek-Seite → TMDB-ID, wenn der Abgleich bei gleichnamigen Filmen danebengreift.
# Geht dem Abgleich und seinem Cache vor.
FORCE_TMDB = {
    # Realverfilmung von 2014, nicht der gleichnamige Anime von 1989 (16859)
    "https://www.kika.de/filme/videos/kikis-kleiner-lieferservice-106": 252391,
    "https://www.zdf.de/kinder/filme/kikis-kleiner-lieferservice-100.html": 252391,
}


def is_film_candidate(x):
    ch, topic, url = x["channel"], x["topic"] or "", x["url_website"] or ""
    if EPISODE_TOPIC.search(topic) or "/tatort/" in url or MULTIPART.search(x["title"] or ""):
        return False
    wrong = NOT_THE_FILM.get(norm(clean_title(x["title"] or "")))
    if wrong and wrong.search(x["description"] or ""):
        return False
    if ch in ZDF_FAMILY:
        return bool(FILM_URL.search(url))          # ZDF/3sat sortieren Filme unter /film(e)/
    if ch == "ARTE.DE":
        return bool(FILM_TOPIC.search(topic))      # „Kino - Filme“, „Fernsehfilme und Serien - …“
    if FILM_TOPIC.search(topic) and not re.search(r"dokumentarfilm|doku", topic, re.I):
        return True
    return not NOT_FILM_TOPIC.search(topic)        # Rest entscheidet der TMDB-Abgleich


def video_label(title):
    """Sprachfassung aus dem MVW-Titel: „(Originalversion mit Untertitel)“ → „OV mit UT“."""
    m = VARIANT.search(title)
    if not m:
        return "Deutsch"
    v = m.group(0).lower()
    if "englisch" in v:
        return "Englisch"
    if "französisch" in v:
        return "Französisch"
    if "original" in v or re.search(r"\bov\b|\bomu\b", v):
        return "OV mit UT" if "untertitel" in v or "omu" in v else "OV"
    if "untertitel" in v:
        return "mit UT"
    return "Fassung"


def candidates(items):
    groups = {}
    for x in items:
        title, desc = x["title"], x["description"] or ""
        if SKIP_VARIANT.search(title) or not is_film_candidate(x) \
                or re.search(r"dokumentarfilm|/doku", (x["topic"] or "") + (x["url_website"] or ""), re.I):
            continue
        ct = clean_title(title)
        # „Titel - Fernsehfilm Deutschland 2023“ / „Titel Heimatfilm von …“
        m = re.search(r"\s*[\-–|,]?\s*\b(spielfilm|fernsehfilm|heimatfilm|kinofilm)\b.*$", ct, re.I)
        year_from_title = None
        if m and m.start() > 1:
            y = YEAR.search(m.group(0))
            year_from_title = int(y.group(1)) if y else None
            ct = ct[:m.start()].strip(" -–,")
        if len(ct) < 2 or re.search(r"sendung vom|folge \d+|teil \d+", ct, re.I):
            continue
        key = norm(ct)
        g = groups.setdefault(key, {"title": ct, "year": None, "desc": desc, "offers": {}, "duration": x["duration"]})
        g["year"] = g["year"] or year_from_title or year_hint(desc)
        if len(desc) > len(g["desc"]):
            g["desc"] = desc
        url = x["url_website"]
        o = g["offers"].get(url)
        variant = "OV/UT" if VARIANT.search(title) else None
        if not o:
            o = g["offers"][url] = {"channel": x["channel"], "url": url, "since": x["timestamp"],
                                    "duration": x["duration"], "variants": [], "videos": []}
        if variant and variant not in o["variants"]:
            o["variants"].append(variant)
        # direkte Videodatei (HD, sonst Standard) je Sprachfassung
        video = x.get("url_video_hd") or x.get("url_video")
        label = video_label(title)
        if video and not any(v["label"] == label for v in o["videos"]):
            o["videos"].append({"label": label, "url": video})
    log(f"Kandidaten: {len(groups)} Titel")
    return groups


# ── 3. TMDB ──────────────────────────────────────────────────────────────────
TMDB_CACHE = CACHE / "tmdb.json"
tmdb_cache = json.loads(TMDB_CACHE.read_text()) if TMDB_CACHE.exists() else {}


def tmdb(path, **params):
    params["api_key"] = TMDB_KEY
    for attempt in range(4):
        r = S.get(f"https://api.themoviedb.org/3{path}", params=params, timeout=30)
        if r.status_code == 429:
            time.sleep(2 + attempt * 2)
            continue
        if r.status_code == 404:
            return None
        r.raise_for_status()
        return r.json()
    return None


def title_variants(title):
    out = [title]
    for sep in (":", " - ", " – "):
        if sep in title:
            head, tail = title.split(sep, 1)
            out += [tail.strip(), head.strip()]
    return [t for t in dict.fromkeys(out) if len(t) >= 2]


GENERIC_NAMES = {"Himself", "Herself", "Self", "Narrator", "Mann", "Frau", "Polizist", "Polizistin",
                 "Arzt", "Ärztin", "Mutter", "Vater", "Junge", "Mädchen", "Kellner", "Soldat", "Voice"}


def credit_hits(d, desc):
    """Wie viele Rollen-/Darstellernamen der TMDB-Besetzung kommen in der
    Mediathek-Beschreibung vor? (z. B. „Blofeld“, „Largo“ bei Sag niemals nie)"""
    words = set(re.findall(r"\b[A-ZÄÖÜ][\wäöüß'-]{3,}\b", desc or ""))
    names = set()
    for c in ((d.get("credits") or {}).get("cast") or [])[:15]:
        for field in ("name", "character"):
            for w in re.findall(r"\b[A-ZÄÖÜ][\wäöüß'-]{3,}\b", c.get(field) or ""):
                if w not in GENERIC_NAMES:
                    names.add(w)
    return len(words & names)


def match_tmdb(g):
    """Bester TMDB-Film: Titel muss (fast) exakt passen; bestätigt wird über
    Produktionsjahr (falls in der Beschreibung) und/oder die Laufzeit."""
    year, dur = g["year"], g["duration"] / 60
    cands = {}
    partial = False
    for qi, q in enumerate(title_variants(g["title"])):
        partial = qi > 0
        res = tmdb("/search/movie", query=q, language="de-DE", include_adult="false") or {}
        nq = norm(q)
        for ci, c in enumerate((res.get("results") or [])[:8]):
            names = {norm(c.get("title") or ""), norm(c.get("original_title") or "")}
            # TMDB kennt den deutschen Verleihtitel als Alternativtitel: Suche nach
            # „Liberace – Zu viel des Guten ist wundervoll“ liefert „Liberace“
            # (kurze Titel wie „Z“ nur, wenn TMDB sie als besten Treffer liefert)
            prefix_hit = qi == 0 and any(nm and (len(nm) >= 4 or ci == 0) and nq.startswith(nm + " ")
                                         for nm in names)
            if nq not in names and not prefix_hit:
                continue
            score = 4 + min(c.get("vote_count", 0), 3000) / 1000
            cy = int((c.get("release_date") or "0000")[:4] or 0)
            if year and cy:
                score += 4 if abs(cy - year) <= 1 else (-6 if abs(cy - year) > 3 else 0)
            if score > cands.get(c["id"], (0,))[0]:
                cands[c["id"]] = (score, c)
        if cands:
            break   # voller Titel hat schon gepasst
    # Kandidaten prüfen; bei mehreren gleichnamigen Filmen (Disney-„Die Schöne und
    # das Biest“ vs. ZDF-Märchen) gewinnt, wessen Rollen-/Darstellernamen in der
    # Beschreibung vorkommen – danach der Titel-/Jahr-/Bekanntheits-Score.
    valid = []
    for score, c in sorted(cands.values(), key=lambda x: -x[0])[:4]:
        if score < 2:
            continue
        d = tmdb(f"/movie/{c['id']}", language="de-DE", append_to_response="external_ids,credits")
        if not d:
            continue
        rt = d.get("runtime") or 0
        runtime_ok = bool(rt) and abs(rt - dur) <= max(12, rt * 0.15)
        year_ok = bool(year) and abs(int((d.get("release_date") or "0")[:4] or 0) - year) <= 1
        if not (runtime_ok or (year_ok and not rt)):
            continue
        hits = credit_hits(d, g["desc"])
        # Nur ein Titelteil passt („Tatort - Schock“ → „Schock“, 1955)? Dann muss
        # das Produktionsjahr bzw. die Besetzung es bestätigen.
        if partial and not year_ok and (year or hits < 2):
            continue
        valid.append((hits, score, d))
    if not valid:
        return None
    return film_data(max(valid, key=lambda v: (min(v[0], 3), v[1]))[2])


def film_data(d):
    """TMDB-Details (/movie/{id} mit external_ids) → unsere Felder."""
    rt = d.get("runtime") or 0
    return {
        "tmdb_id": d["id"],
        "imdb_id": (d.get("external_ids") or {}).get("imdb_id") or d.get("imdb_id"),
        "title": d.get("title"),
        "original_title": d.get("original_title"),
        "year": int((d.get("release_date") or "0")[:4] or 0) or None,
        "runtime": rt or None,
        "overview": d.get("overview") or "",
        "tagline": d.get("tagline") or "",
        "genres": [x["name"] for x in d.get("genres") or []],
        "countries": [x["iso_3166_1"] for x in d.get("production_countries") or []],
        "poster": d.get("poster_path"),
        "backdrop": d.get("backdrop_path"),
        "tmdb_rating": round(d.get("vote_average") or 0, 1),
        "tmdb_votes": d.get("vote_count") or 0,
    }


def enrich_tmdb(groups):
    now = time.time()
    lookups = 0
    for key, g in groups.items():
        forced = next((FORCE_TMDB[u] for u in g["offers"] if u in FORCE_TMDB), None)
        ck = f"tmdb:{forced}" if forced else f"{key}|{g['year'] or ''}"
        c = tmdb_cache.get(ck)
        if c and (c.get("m") or now - c.get("t", 0) < MISS_RETRY_DAYS * 86400):
            g["tmdb"] = c.get("m")
            continue
        if lookups >= MAX_TMDB_LOOKUPS:
            g["tmdb"] = None
            continue
        lookups += 1
        try:
            if forced:
                d = tmdb(f"/movie/{forced}", language="de-DE", append_to_response="external_ids")
                m = film_data(d) if d else None
            else:
                m = match_tmdb(g)
        except requests.RequestException as e:
            log("TMDB-Fehler", g["title"], e)
            continue
        tmdb_cache[ck] = {"m": m, "t": now}
        g["tmdb"] = m
        if lookups % 100 == 0:
            log(f"TMDB: {lookups} Abfragen …")
            TMDB_CACHE.write_text(json.dumps(tmdb_cache, ensure_ascii=False))
    TMDB_CACHE.write_text(json.dumps(tmdb_cache, ensure_ascii=False))
    log(f"TMDB: {lookups} neue Abfragen, {sum(1 for g in groups.values() if g.get('tmdb'))} Treffer")


# FSK (Altersfreigabe Deutschland) aus TMDB release_dates – eigener Cache, 30 Tage gültig,
# damit es auch für Filme aus dem bestehenden TMDB-Abgleich-Cache nachgeladen wird.
FSK_CACHE = CACHE / "fsk.json"
FSK_VALUES = {0, 6, 12, 16, 18}


def fsk_ratings(tmdb_ids):
    c = json.loads(FSK_CACHE.read_text()) if FSK_CACHE.exists() else {}
    now = time.time()
    todo = [i for i in tmdb_ids if str(i) not in c or now - c[str(i)]["t"] > 30 * 86400]
    for n, i in enumerate(todo):
        try:
            d = tmdb(f"/movie/{i}/release_dates") or {}
        except requests.RequestException:
            continue   # nächster Lauf
        de = [rd for x in d.get("results") or [] if x.get("iso_3166_1") == "DE"
              for rd in x.get("release_dates") or [] if (rd.get("certification") or "").strip()]
        de.sort(key=lambda rd: rd.get("type") != 3)   # Kinostart bevorzugt
        val = None
        for rd in de:
            m = re.search(r"\d+", rd["certification"])
            if m and int(m.group()) in FSK_VALUES:
                val = int(m.group())
                break
        c[str(i)] = {"fsk": val, "t": now}
        if n % 100 == 99:
            FSK_CACHE.write_text(json.dumps(c))
    FSK_CACHE.write_text(json.dumps(c))
    out = {i: (c.get(str(i)) or {}).get("fsk") for i in tmdb_ids}
    log(f"FSK: {len(todo)} neue Abfragen, {sum(v is not None for v in out.values())}/{len(out)} mit Freigabe")
    return out


EXTRAS_CACHE = CACHE / "tmdb_extras.json"
TRAILER_LANGS = "de,en,fr,it,es,da,sv,no,nl,ja,ko,null"


def _pick_trailer(videos):
    """Deutsch bevorzugt, sonst englisch, sonst jede Sprache; innerhalb einer Sprache
    offizielle Trailer vor Teasern, dann der neueste."""
    vs = [v for v in videos if v.get("site") == "YouTube" and v.get("key") and v.get("type") in ("Trailer", "Teaser")]
    if not vs:
        return None
    rank = lambda v: ({"de": 0, "en": 1}.get(v.get("iso_639_1"), 2), v["type"] != "Trailer", not v.get("official"))
    vs.sort(key=rank)
    best = max([v for v in vs if rank(v) == rank(vs[0])], key=lambda v: v.get("published_at") or "")
    return {"yt": best["key"], "name": best.get("name") or "", "lang": best.get("iso_639_1")}


def tmdb_extras(tmdb_ids, kind="movie"):
    """Trailer (YouTube) + Besetzung von TMDB in einem Abruf pro Titel, Cache 14 Tage.
    → {id: {"trailer": {...}|None, "cast": [4 Namen], "directors": [...]}}
    Filme: Regie aus der Crew; Serien: „created_by“ (Erfinder) statt Regie."""
    c = json.loads(EXTRAS_CACHE.read_text()) if EXTRAS_CACHE.exists() else {}
    now = time.time()
    key = lambda i: f"{kind}:{i}"
    todo = [i for i in tmdb_ids if key(i) not in c or now - c[key(i)]["t"] > 14 * 86400]
    for n, i in enumerate(todo):
        try:
            d = tmdb(f"/{kind}/{i}", language="de-DE", append_to_response="videos,credits",
                     include_video_language=TRAILER_LANGS) or {}
        except requests.RequestException:
            continue
        cr = d.get("credits") or {}
        cast = [p["name"] for p in sorted(cr.get("cast") or [], key=lambda p: p.get("order", 99))[:4]]
        if kind == "movie":
            directors = [p["name"] for p in cr.get("crew") or [] if p.get("job") == "Director"][:2]
        else:
            directors = [p["name"] for p in d.get("created_by") or []][:2]
        c[key(i)] = {"t": now, "v": {"trailer": _pick_trailer((d.get("videos") or {}).get("results") or []),
                                     "cast": cast, "directors": directors}}
        if n % 100 == 99:
            EXTRAS_CACHE.write_text(json.dumps(c, ensure_ascii=False))
    EXTRAS_CACHE.write_text(json.dumps(c, ensure_ascii=False))
    out = {i: (c.get(key(i)) or {}).get("v") or {} for i in tmdb_ids}
    tr = [v["trailer"] for v in out.values() if v.get("trailer")]
    log(f"TMDB-Extras ({kind}): {len(todo)} neue Abfragen, {len(tr)}/{len(out)} mit Trailer "
        f"({sum(1 for t in tr if t.get('lang') == 'de')} deutsch), {sum(1 for v in out.values() if v.get('cast'))} mit Besetzung")
    return out


# ── 4. Ratings ───────────────────────────────────────────────────────────────
def imdb_ratings(ids):
    f = CACHE / "title.ratings.tsv.gz"
    if not f.exists() or time.time() - f.stat().st_mtime > 20 * 3600:
        log("IMDb-Dataset laden …")
        r = S.get("https://datasets.imdbws.com/title.ratings.tsv.gz", timeout=120)
        r.raise_for_status()
        f.write_bytes(r.content)
    out = {}
    with gzip.open(f, "rt", encoding="utf-8") as fh:
        next(fh)
        for line in fh:
            tid, _, rest = line.partition("\t")
            if tid in ids:
                rating, votes = rest.strip().split("\t")
                out[tid] = (float(rating), int(votes))
    return out


WD_CACHE = CACHE / "wikidata.json"
wd_cache = json.loads(WD_CACHE.read_text()) if WD_CACHE.exists() else {}
WD_SOURCES = {          # Wikidata-Label des „review score by“ → Feld in films.json
    "Rotten Tomatoes": "rt",
    "Metacritic": "mc",
    "Lexicon of international films": "lexikon",
}


def _wd_value(src, raw):
    """'98%' → 98, '92/100' → 92, '4.3/5' → 4.3; RT-Durchschnitt ('9.4/10') ignorieren."""
    raw = raw.strip().replace(",", ".")
    if src == "rt":
        m = re.fullmatch(r"(\d{1,3})\s*%", raw)
        return int(m.group(1)) if m else None
    m = re.fullmatch(r"(\d+(?:\.\d+)?)\s*/\s*(\d+)", raw)
    if not m:
        return None
    v, scale = float(m.group(1)), int(m.group(2))
    if src == "mc" and scale == 100:
        return int(v)
    if src == "lexikon" and scale == 5:
        return v
    return None


def wikidata_scores(imdb_ids):
    """Kritiker-/Community-Wertungen aus Wikidata (CC0, ohne Key): Rotten Tomatoes,
    Metacritic, Lexikon des internationalen Films. Pro Quelle zählt
    die neueste Angabe. Cache 7 Tage."""
    now = time.time()
    todo = [i for i in imdb_ids if i not in wd_cache or now - wd_cache[i]["t"] > 7 * 86400]
    for k in range(0, len(todo), 150):
        chunk = todo[k:k + 150]
        q = """SELECT ?imdb ?score ?byLabel ?date WHERE {
          VALUES ?imdb { %s }
          ?f wdt:P345 ?imdb; p:P444 ?st. ?st ps:P444 ?score.
          OPTIONAL { ?st pq:P447 ?by } OPTIONAL { ?st pq:P585 ?date }
          SERVICE wikibase:label { bd:serviceParam wikibase:language "en". } }""" % " ".join(f'"{i}"' for i in chunk)
        try:
            for attempt in range(4):
                r = S.get("https://query.wikidata.org/sparql", params={"query": q},
                          headers={"Accept": "application/sparql-results+json"}, timeout=90)
                if r.status_code != 429:
                    break
                # Rate-Limit: Retry-After abwarten (Sekunden), sonst wachsend
                ra = r.headers.get("Retry-After", "")
                time.sleep(min(int(ra), 120) if ra.isdigit() else 15 * (attempt + 1))
            r.raise_for_status()
            rows = r.json()["results"]["bindings"]
        except (requests.RequestException, ValueError, KeyError) as e:
            # gekürzt: die Fehlermeldung enthält sonst die komplette Query-URL
            log(f"Wikidata-Fehler (Block {k // 150 + 1}, wird beim nächsten Lauf nachgeholt):",
                f"HTTP {e.response.status_code}" if getattr(e, "response", None) is not None else type(e).__name__)
            continue
        found = {i: {} for i in chunk}
        for b in rows:
            src = WD_SOURCES.get(b.get("byLabel", {}).get("value"))
            if not src:
                continue
            v = _wd_value(src, b["score"]["value"])
            if v is None:
                continue
            date = b.get("date", {}).get("value", "")
            cur = found[b["imdb"]["value"]].get(src)
            if not cur or date > cur[1]:
                found[b["imdb"]["value"]][src] = (v, date)
        for i, d in found.items():
            wd_cache[i] = {"d": {k2: v[0] for k2, v in d.items()}, "t": now}
    WD_CACHE.write_text(json.dumps(wd_cache))
    out = {i: (wd_cache.get(i) or {}).get("d", {}) for i in imdb_ids}
    log(f"Wikidata: {len(todo)} abgefragt, {sum(1 for v in out.values() if v)}/{len(out)} mit Kritiker-Wertungen")
    return out


OMDB_CACHE = CACHE / "omdb.json"
omdb_cache = json.loads(OMDB_CACHE.read_text()) if OMDB_CACHE.exists() else {}


def omdb(imdb_id):
    if not OMDB_KEY or not imdb_id:
        return None
    c = omdb_cache.get(imdb_id)
    if c and time.time() - c["t"] < 30 * 86400:
        return c["d"]
    try:
        d = S.get("https://www.omdbapi.com/", params={"i": imdb_id, "apikey": OMDB_KEY}, timeout=20).json()
    except requests.RequestException:
        return None
    if d.get("Response") != "True":
        return None
    out = {}
    for r in d.get("Ratings") or []:
        if r["Source"] == "Rotten Tomatoes":
            out["rt"] = int(r["Value"].rstrip("%"))
        elif r["Source"] == "Metacritic":
            out["mc"] = int(r["Value"].split("/")[0])
    omdb_cache[imdb_id] = {"d": out, "t": time.time()}
    return out


# ── 5. Verfügbarkeit ─────────────────────────────────────────────────────────
# MVW kennt kein Ablaufdatum – das steht aber auf den Mediathek-Seiten bzw.
# in der ARTE-Player-API. Gecacht pro URL (cache/availability.json).
EXP_CACHE = CACHE / "availability.json"
exp_cache = json.loads(EXP_CACHE.read_text()) if EXP_CACHE.exists() else {}
BROWSER_UA = {"User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Safari/605.1.15"}


def _iso(s):
    try:
        return int(datetime.fromisoformat(s.replace("Z", "+00:00")).timestamp())
    except ValueError:
        return None


def proxy_check(mode, urls):
    """→ {url: {"status": int, "body"?: str}} über den Prüf-Proxy"""
    r = S.post(CHECK_PROXY, json={"mode": mode, "urls": urls},
               headers={"X-Check-Token": CHECK_TOKEN}, timeout=90)
    r.raise_for_status()
    return r.json()["results"]


class _Resp:
    def __init__(self, status, text):
        self.status_code, self.text = status, text

    def json(self):
        return json.loads(self.text)


def page_get(url):
    """GET direkt; bei verdächtiger Antwort (Geosperre, Fehler) über den Proxy."""
    try:
        r = S.get(url, headers=BROWSER_UA, timeout=20)
        if r.status_code in (200, 404, 410) or not CHECK_PROXY:
            return r
    except requests.RequestException:
        if not CHECK_PROXY:
            raise
    res = proxy_check("get", [url]).get(url) or {}
    if not res.get("status"):
        raise requests.RequestException(f"Proxy: keine Antwort für {url}")
    return _Resp(res["status"], res.get("body") or "")


ARTE_FIX = 1797078000   # 2026-12-12: ARTE-Geosperre/Jugendschutz galt vorher fälschlich als „weg“


def fetch_availability(url):
    """→ {"until": ts|None, "geo": "AT"|None, "gone": bool}
    „gone“: Seite gibt es nicht mehr (404/410) – MVW führt abgelaufene Filme
    teils noch wochenlang weiter, die Videodatei liegt dann oft noch auf dem CDN."""
    out = {"until": None, "geo": None, "gone": False}
    m = re.search(r"arte\.tv/(?:\w+/videos|guide/\w+)/(\d+-\d+-[A-Z])/", url)
    if m:
        r = page_get(f"https://api.arte.tv/api/player/v2/config/de/{m.group(1)}")
        if r.status_code in (404, 410):
            out["gone"] = True
            return out
        j = r.json()
        attrs = (j.get("data") or {}).get("attributes") or {}
        end = (attrs.get("rights") or {}).get("end")
        if not attrs.get("streams"):
            # ohne Streams heißt nicht immer „weg“: außerhalb DE/FR (GitHub-Runner in den USA) sperrt
            # die Geosperre, bei Jugendschutz (timeSlot, z. B. 22–6 Uhr) fehlen die Streams tagsüber.
            # Dann zählt das Rechte-Ende; sonst sind die Rechte abgelaufen.
            restr = attrs.get("restriction") or {}
            blocked = (restr.get("geoblocking") or {}).get("restrictedArea") or restr.get("timeSlot")
            if not (blocked and end and _iso(end) > time.time()):
                out["gone"] = True
                return out
        out["until"] = _iso(end) if end else None
        return out
    r = page_get(url)
    if r.status_code in (404, 410):
        out["gone"] = True
        return out
    if r.status_code != 200:
        raise requests.RequestException(f"HTTP {r.status_code}")   # nicht cachen, nächster Lauf
    html = r.text
    # 3sat lässt die Seite nach Ablauf stehen, entfernt aber den Player
    # (Paddington 2, Parasite) → wie eine tote Seite behandeln (ggf. Hidden Gem)
    # Abgelaufen, obwohl die Seite noch antwortet:
    #  · Weiterleitung auf eine allgemeine Seite (KiKA: Film → /filme)
    #  · 3sat: Seite bleibt, Player ist weg (Paddington 2, Parasite)
    #  · ARD-Mediathek: Seite bleibt, ohne Streams und ohne Ablaufdatum
    from urllib.parse import urlsplit, unquote
    p0 = unquote(urlsplit(url).path).rstrip("/")
    p1 = unquote(urlsplit(getattr(r, "url", url) or url).path).rstrip("/")
    if p1 != p0 and p0.startswith(p1 + "/"):      # Weiterleitung auf eine übergeordnete Seite
        out["gone"] = True
        return out
    if "3sat.de/" in url and "zdfplayer-jsb" not in html:
        out["gone"] = True
        return out
    if "ardmediathek.de/" in url and '"streams"' not in html and "availableToDateTime" not in html:
        out["gone"] = True
        return out
    for pat in (r'Verfügbar bis <time dateTime="([^"]+)"',          # ZDF
                r'"availableToDateTime":"([^"]+)"',                 # ARD
                r'"expires":"([^"]+)"'):                            # ORF
        m = re.search(pat, html)
        if m:
            out["until"] = _iso(m.group(1))
            break
    else:
        m = re.search(r"Verfügbar bis:.{0,400}?(\d\d)\.(\d\d)\.(\d{4})", html, re.S)  # 3sat
        if m:
            d, mo, y = m.groups()
            out["until"] = int(datetime(int(y), int(mo), int(d), 23, 59, tzinfo=timezone.utc).timestamp())
    m = re.search(r'"regionsAllowed":"([A-Z,]+)"', html)
    if m:
        out["geo"] = m.group(1)
    return out


def availability(urls):
    from concurrent.futures import ThreadPoolExecutor
    now = time.time()
    # Seiten mit Ablaufdatum 3 Tage cachen, tote Seiten 2 Tage; ohne Datum bei jedem Lauf neu prüfen
    todo = [u for u in urls if u not in exp_cache
            or now - exp_cache[u]["t"] > (3 * 86400 if exp_cache[u].get("until")
                                          else 2 * 86400 if exp_cache[u].get("gone") else 0)
            or ("arte.tv" in u and exp_cache[u].get("gone") and exp_cache[u]["t"] < ARTE_FIX)]

    def one(u):
        try:
            return u, fetch_availability(u)
        except (requests.RequestException, ValueError):
            return u, None
    with ThreadPoolExecutor(max_workers=6) as ex:
        for u, a in ex.map(one, todo):
            if a is not None:
                exp_cache[u] = {**a, "t": now}
    EXP_CACHE.write_text(json.dumps(exp_cache))
    log(f"Verfügbarkeit: {len(todo)} Seiten geprüft, {sum(1 for u in urls if (exp_cache.get(u) or {}).get('until'))}/{len(urls)} mit Ablaufdatum, "
        f"{sum(1 for u in urls if (exp_cache.get(u) or {}).get('gone'))} nicht mehr online")
    return {u: exp_cache.get(u) or {} for u in urls}


def files_alive(urls):
    """Antwortet die Videodatei (HEAD, notfalls GET mit Range) noch mit 2xx?"""
    from concurrent.futures import ThreadPoolExecutor

    def one(u):
        try:
            r = S.head(u, headers=BROWSER_UA, timeout=15, allow_redirects=True)
            if r.status_code in (403, 405):
                r = S.get(u, headers={**BROWSER_UA, "Range": "bytes=0-0"}, timeout=15, stream=True)
                r.close()
            return u, 200 <= r.status_code < 300
        except requests.RequestException:
            return u, False
    urls = sorted(set(urls))
    codes = {}
    if CHECK_PROXY:
        def batch(chunk):
            try:
                return {u: (v.get("status") or 0) for u, v in proxy_check("head", chunk).items()}
            except (requests.RequestException, ValueError, KeyError) as e:
                log(f"  Proxy-Fehler: {e}")
                return {u: None for u in chunk}      # unbekannt ≠ tot
        chunks = [urls[i:i + 60] for i in range(0, len(urls), 60)]
        with ThreadPoolExecutor(max_workers=3) as ex:
            for part in ex.map(batch, chunks):
                codes.update(part)
        unknown = [u for u, c in codes.items() if c is None]
        if len(unknown) > len(urls) / 2:
            raise SystemExit(f"Abbruch: Prüf-Proxy für {len(unknown)}/{len(urls)} Dateien ohne Antwort")
        res = {u: (c is None or 200 <= c < 300) for u, c in codes.items()}
        fails = Counter(c for c in codes.values() if c is not None and not 200 <= c < 300)
        log(f"Videodateien bei toten Seiten (über Prüf-Proxy): {sum(res.values())}/{len(res)} noch abrufbar"
            + (f", Fehlercodes {dict(fails)}" if fails else ""))
        return res
    with ThreadPoolExecutor(max_workers=8) as ex:
        res = dict(ex.map(one, urls))
    log(f"Videodateien bei toten Seiten: {sum(res.values())}/{len(res)} noch abrufbar")
    return res


# ── 6. Ausgabe ───────────────────────────────────────────────────────────────
def main():
    items = fetch_mvw()
    if len(items) < 200 and not os.environ.get("FORCE"):
        sys.exit(f"Abbruch: MVW lieferte nur {len(items)} Beiträge – vermutlich gestört")
    groups = candidates(items)
    enrich_tmdb(groups)

    # gleiche TMDB-ID aus verschiedenen Titeln zusammenführen
    films = {}
    for g in groups.values():
        m = g.get("tmdb")
        if not m:
            continue
        if "Dokumentarfilm" in (m.get("genres") or []):
            continue   # nur Spielfilme
        f = films.setdefault(m["tmdb_id"], {**m, "offers": {}})
        for o in g["offers"].values():
            f["offers"][o["url"]] = o
    ids = {f["imdb_id"] for f in films.values() if f.get("imdb_id")}
    ratings = imdb_ratings(ids)
    critics = wikidata_scores(sorted(ids))

    avail = availability(sorted({u for f in films.values() for u in f["offers"]}))
    now = time.time()
    # Mediathek-Seite weg? Dann zählt, ob die Videodatei selbst noch abrufbar ist.
    gone_videos = [v["url"] for f in films.values() for o in f["offers"].values()
                   if (avail.get(o["url"]) or {}).get("gone") for v in o["videos"]]
    alive = files_alive(gone_videos)

    out = []
    for f in films.values():
        r = ratings.get(f.get("imdb_id"))
        f["imdb_rating"], f["imdb_votes"] = (r if r else (None, 0))
        if f["imdb_votes"] < MIN_IMDB_VOTES and f["tmdb_votes"] < 100:
            continue  # zu unbekannt für eine belastbare Wertung
        f.update(critics.get(f.get("imdb_id")) or {})
        o = omdb(f.get("imdb_id"))      # optional, überschreibt RT/MC mit aktuellerem Wert
        if o:
            f.update(o)
        offers = []
        for o in sorted(f["offers"].values(), key=lambda o: -o["since"]):
            a = avail.get(o["url"]) or {}
            videos = sorted(o["videos"], key=lambda v: v["label"] != "Deutsch")
            if a.get("until") and a["until"] < now:
                continue   # laut Mediathek abgelaufen
            if a.get("gone"):
                videos = [v for v in videos if alive.get(v["url"])]
                if not videos:
                    continue   # Seite und Datei weg
            offers.append({"channel": o["channel"], "url": o["url"], "since": o["since"],
                           "until": a.get("until"), "geo": a.get("geo"), "variants": o["variants"],
                           "page_gone": bool(a.get("gone")), "videos": videos})
        if not offers:
            continue
        f["offers"] = offers
        f["since"] = max(o["since"] for o in offers)
        out.append(f)

    if OMDB_KEY:
        OMDB_CACHE.write_text(json.dumps(omdb_cache, ensure_ascii=False))

    fsk = fsk_ratings([f["tmdb_id"] for f in out])
    for f in out:
        if fsk.get(f["tmdb_id"]) is not None:
            f["fsk"] = fsk[f["tmdb_id"]]
    ex = tmdb_extras([f["tmdb_id"] for f in out])
    for f in out:
        x = ex.get(f["tmdb_id"]) or {}
        for k in ("trailer", "cast", "directors"):
            if x.get(k):
                f[k] = x[k]

    def score(f):
        return f["imdb_rating"] if f["imdb_rating"] is not None else f["tmdb_rating"] - 0.3
    out.sort(key=lambda f: (-score(f), -f["imdb_votes"]))

    # Plausibilitätsprüfung: lieber den alten Stand stehen lassen als eine
    # halb leere Seite ausliefern (MVW/TMDB kurz weg, Formatänderung …)
    if OUT.exists() and not os.environ.get("FORCE"):
        prev = json.loads(OUT.read_text()).get("count", 0)
        if prev and len(out) < prev * 0.5:
            sys.exit(f"Abbruch: nur {len(out)} Filme statt zuletzt {prev} – films.json bleibt unverändert "
                     f"(mit FORCE=1 erzwingen)")

    # „first_seen“: wann der Film zum ersten Mal in unseren Daten auftauchte. Die Sortierung
    # „neu“ nimmt das spätere aus Mediathek-Datum und first_seen, sonst landen Filme mit altem
    # MVW-Zeitstempel (z. B. 2021 hochgeladen, erst jetzt gefunden) ganz hinten. Filme, die schon
    # beim Start der Seite drin waren, bekommen min(Mediathek-Datum, Start) – einmal festgeschrieben,
    # denn der MVW-Zeitstempel wackelt (neu hochgeladene Datei) und würde sonst Sortierung und
    # Feed-GUID verschieben (Feedreader zeigen den Film dann erneut als neu).
    LAUNCH = 1796546323  # wie in assets/app.js und scripts/feed.py
    if OUT.exists():
        prev_films = {f["tmdb_id"]: f for f in json.loads(OUT.read_text()).get("films", [])}
        now_ts = int(time.time())
        for f in out:
            p = prev_films.get(f["tmdb_id"])
            if not p:
                f["first_seen"] = now_ts
            else:
                f["first_seen"] = p.get("first_seen") or min(p["since"], LAUNCH)

    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text(json.dumps({
        "generated": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "count": len(out),
        "films": out,
    }, ensure_ascii=False, separators=(",", ":")))
    log(f"Fertig: {len(out)} Filme → {OUT.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
