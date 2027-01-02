#!/usr/bin/env python3
"""
Mediathek-Kino – Hörspiele: baut data/hoerspiele.json aus der ARD-Sounds-API (ehem. ARD Audiothek).

Quelle: inoffizielle, offene GraphQL-Schnittstelle https://api.ardaudiothek.de/graphql
(PostGraphile; zu große Abfragen enden mit 413 → pro Reihe in 50er-Seiten).

- Reihen aus den Kategorien Hörspiel, Hörbuch und Für Kinder (erzählende Reihen), Reihen ohne
  Kategorie mit „Hörspiel“ im Titel/Teaser und EXTRA_SETS – siehe sets(). Reine Podcasts über
  Hörspiele/Fernsehen (NON_FICTION) bleiben draußen.
- Dazu die Reihen von redaktionellen Seiten auf ardsounds.de (PAGES): Rubriken Hörspiel/Hörbuch (Block
  „Alle Podcasts dieser Rubrik“) und kuratierte Sammlungen – fängt Lesungen und Serien ohne Kategorie und
  ohne Schlagwort ab (z. B. MDR-KULTUR-Romanlesungen).
- Ein Eintrag pro Reihe (wie ARD Sounds selbst gruppiert), Folgen ggf. nach Staffel; Trailer u. ä. raus.
  Die Folgentitel landen in der Liste („eps“), damit die Suche einzelne Hörspiele findet.
- Art: Hörspiel, Hörbuch/Lesung oder Für Kinder (classify), Genre aus dem Reihentitel (GENRES).
- Mitwirkende (Von/Autor, Regie, Mit, Bearbeitung, Musik) und Produktion aus dem Beschreibungstext,
  dazu der Link in die ARD Hörspieldatenbank, falls angegeben.
- endDate der API ist unzuverlässig (oft überschritten, Datei noch da): Folgen mit überschrittenem
  Datum werden per HEAD auf die MP3 geprüft; erst wenn die weg ist, fliegt die Folge raus.
"""

import json
import re
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "data" / "hoerspiele.json"
DETAIL = ROOT / "data" / "hoerspiel"
STATE = ROOT / "data" / "hoerspiele-state.json"          # Gedächtnis zwischen den Läufen (im Git)
CANDIDATES = ROOT / "data" / "hoerspiele-kandidaten.json"  # Grenzfälle für ein GitHub-Issue (nicht im Git)
FRESH = 14 * 86400        # „Neue Reihe“ / „Neue Folge“
HEAD_RECHECK = 3 * 86400  # überfällige MP3s höchstens alle 3 Tage erneut prüfen
# Schlagwörter an Folgen, die auf Hörspiel/Hörbuch deuten (Erkennung neuer, nicht einsortierter Reihen)
KW = re.compile(r"hörspiel|hörbuch|lesung|hörspielserie", re.I)
LIEST = re.compile(r"\S \bliest\b \S", re.I)   # Folgentitel „X liest „Y“ …“ (Lesungen ohne Schlagwort)
# automatisch aufnehmen nur bei echtem Hörspiel-Schlagwort („Hörbuch“ steht auch an Buchkritiken)
KW_AUTO = re.compile(r"^(die )?hörspiel(e|serie)?$", re.I)
AUTO_SHARE = 0.5          # Anteil so verschlagworteter Folgen, ab dem eine Reihe automatisch aufgenommen wird
AUTO_MIN = 5              # … und erst ab so vielen Folgen (kleinere Reihen beim nächsten Lauf erneut prüfen)
API = "https://api.ardaudiothek.de/graphql"
CATEGORY = "42914712"            # „Hörspiel“
PAGE = 50
IMG_WIDTH = 400
EP_IMG_WIDTH = 160      # Folgenbild klein (Anzeige ~56 px, 2×/3× scharf)

# Reihen ohne Hörspiele (Podcasts über Hörspiel/TV, Kunst)
NON_FICTION = {"Tatort. Der Podcast", "Neues aus Büttenwarder – der Podcast", "artmix.galerie"}
# Hörbuch/Lesung statt Hörspiel (nach Reihentitel)
KIND = re.compile(r"hörbuch|lesen|lesung|kurz und gut|klassiker der weltliteratur|reisegeschichten|"
                  r"märchen der brüder grimm|buchgefühl", re.I)
# MDR-KULTUR-Lesungen einzelner Romane (Reihentitel „Autor: Werk“ ohne „Hörspiel“)
MDR_READINGS = {"MDR KULTUR"}
GENRES = [
    (re.compile(r"tatort|krimi|kein mucks|stahnke|polizeiruf|van dusen|auf der spur|sherlock|babylon berlin|pfefferkörner|blender|crime|mord", re.I), "Krimi"),
    (re.compile(r"knallhart|thriller|monos", re.I), "Thriller"),
    (re.compile(r"portal|science|human minded|hologrammatica|neongrau|cyberpunk|das war morgen|mars", re.I), "Science-Fiction"),
    (re.compile(r"nothing serious|comedy|lost in neulich|büttenwarder", re.I), "Comedy"),
    (re.compile(r"große geschichten|literatur|kult!|kafka|orlando|fontane|effi briest|brontë|austen|flaubert", re.I), "Literatur"),
    (re.compile(r"saal 101|doku|brd noir|guter rat|fallada", re.I), "Doku-Drama"),
    (re.compile(r"niederdeutsch", re.I), "Plattdeutsch"),
    (re.compile(r"märchen|weihnacht", re.I), "Märchen"),
    (re.compile(r"fantasy|erdsee|nibelungen|grëul|belles", re.I), "Fantasy"),
    (re.compile(r"mystery|grusel|horror|phantom|hexe|dämonen|forever club", re.I), "Mystery & Grusel"),
]
SEASON = re.compile(r"\(S(\d+)/F\d+\)|Staffel\s*(\d+)", re.I)
# Serienfolgen: „Der wahre Name (S1/F1)“; Zusatzmaterial ohne eigenen Wert
SE = re.compile(r"\s*\(S\d+/F\d+\)\s*$")
SKIP = re.compile(r"^\s*(Trailer|Podcast-Tipp|Bonus|Teaser|Neue .*Staffel)\b", re.I)

S = requests.Session()
S.headers["User-Agent"] = "Mediathek-Kino (+https://mediathekkino.de/daten.html)"


def log(*a):
    print(*a, flush=True)


def gql(query, variables=None):
    for attempt in range(3):
        try:
            r = S.post(API, json={"query": query, "variables": variables or {}}, timeout=60)
            d = r.json()
            if d.get("errors"):
                raise RuntimeError(d["errors"][0].get("message"))
            return d["data"]
        except (requests.RequestException, ValueError, RuntimeError) as e:
            if attempt == 2:
                raise
            log("API-Fehler, neuer Versuch:", e)
            time.sleep(3)


# Reihen ohne passende Kategorie, die trotzdem dazugehören (von Hand gepflegt)
EXTRA_SETS = {"16621741": "hoerspiel",   # Hologrammatica (Deutschlandfunk)
              "16623977": "hoerbuch",    # Die Odyssee erzählt von Meike Rötzer
              "11370393": "hoerbuch"}    # Christine Wunnicke: „Selig & Boggs“ (MDR KULTUR, in keiner Rubrik)
# aus „Für Kinder“ nur erzählende Reihen (keine Quiz-, Nachrichten-, Wissens- oder Musik-Podcasts)
KIDS_FICTION = re.compile(r"hörspiel|geschichte|märchen|ohrenbär|betthupferl|pumuckl|krümel|sandmännchen|"
                          r"gute nacht mit der maus|maus zum hören|magisches tagebuch|camp in der wildnis|"
                          r"mission to mars|abenteuer|das geheimnis|adventskalender|unzertrennlich|zeithüpf", re.I)
SET_FIELDS = "id title synopsis sharingUrl image { url1X1 } numberOfElements publicationService { title }"


# Redaktionelle Seiten auf ardsounds.de → (nur dieser Block | None = alle Blöcke, Art | None = classify).
# Jede Reihe, die dort einmal auftaucht, wird dauerhaft aufgenommen (state["discovered"], via pages()).
# Die GraphQL-API kennt diese Seiten nicht: Webseite (Next.js-JSON) → weitere Teaser-Seiten über die
# Playout-API → Sendungs-URN (bei Folgen-Teasern von der Folgenseite) → programSets.coreId.
# Bei den Rubriken nur „Alle Podcasts dieser Rubrik“: die übrigen Blöcke mischen Buch-Talks, Dokus u. ä. bei.
PAGES = {"/rubrik/hoerspiel-112/": ("Alle Podcasts dieser Rubrik", None),
         "/rubrik/hoerbuch-108/": ("Alle Podcasts dieser Rubrik", "hoerbuch"),
         "/sammlung/hoerbuecher-entdecken-102/": (None, "hoerbuch"),
         "/sammlung/premium-hoerspiele-102/": (None, "hoerspiel"),
         "/sammlung/hoerspielklassiker-fuer-kinder-114/": (None, "kinder")}
PLAYOUT = "https://api.ard.de/playout-api/v2/widgets/"
# Reihen, die die Schlagwort-Erkennung nie aufnehmen soll (von Hand gepflegt, z. B. nach Issue-Prüfung)
BLOCK_SETS = {"13325511"}   # Tigerenten Club – Die Hör-Spiel-Show (Quizshow, als Hörspiel verschlagwortet)


def sets(state):
    """Alle Reihen aus mehreren Quellen, je mit Herkunft (bestimmt später die Art):
    1. Spalte editorialCategoryId = Hörspiel (so war es im ersten Wurf – erfasst nur einen Teil),
    2. Kategorie-Zuordnung über die Verknüpfungstabelle (Hörspiel, Hörbuch, Für Kinder),
    3. Reihen ganz ohne Kategorie, die im Titel/Teaser „Hörspiel“ sagen (z. B. Babylon Berlin, Erdsee)
       oder im Titel „… liest …“/„Hörbuch“ (MDR-Lesungen wie „Katharina Thalbach liest …“),
    4. EXTRA_SETS."""
    out = {}

    def add(nodes, src):
        for n in nodes:
            if n["title"] in NON_FICTION or not (n.get("numberOfElements") or 0) and src != "extra":
                continue
            out.setdefault(n["id"], {**n, "src": set()})["src"].add(src)

    d = gql("""query($c: String!) { programSets(filter: {editorialCategoryId: {equalTo: $c}}, first: 500) {
        nodes { %s } } }""" % SET_FIELDS, {"c": CATEGORY})
    add(d["programSets"]["nodes"], "hoerspiel")
    for sid, src in (("hoerspiel-102", "hoerspiel"), ("hoerbuch-104", "hoerbuch"), ("fuer-kinder-100", "kinder")):
        off = 0
        while True:
            d = gql("""query($s: String!, $o: Int) { editorialCategoryBySophoraId(sophoraId: $s) {
                programSets(first: 100, offset: $o) { nodes { %s } } } }""" % SET_FIELDS, {"s": sid, "o": off})
            n = d["editorialCategoryBySophoraId"]["programSets"]["nodes"]
            add([x for x in n if src != "kinder" or KIDS_FICTION.search(x["title"])], src)
            if len(n) < 100:
                break
            off += 100
    off = 0
    while True:
        d = gql("""query($o: Int) { programSets(filter: {editorialCategoryId: {isNull: true}, numberOfElements: {greaterThan: 0},
            or: [{title: {includesInsensitive: "hörspiel"}}, {synopsis: {includesInsensitive: "hörspiel"}},
                {title: {includesInsensitive: " liest "}}, {title: {includesInsensitive: "hörbuch"}}]},
            first: 100, offset: $o) { nodes { %s } } }""" % SET_FIELDS, {"o": off})
        n = d["programSets"]["nodes"]
        add(n, "ohne")
        if len(n) < 100:
            break
        off += 100
    extra = {**{k: (v or {}).get("force") for k, v in state.get("discovered", {}).items()}, **EXTRA_SETS}
    d = gql("query($ids: [String!]!) { programSetsByIdsList(ids: $ids) { %s } }" % SET_FIELDS, {"ids": list(extra)})
    for n in d.get("programSetsByIdsList") or []:
        add([n], "extra" if n["id"] in EXTRA_SETS else "auto")
        if n["id"] in out:      # Reihen ohne Folgen (alles abgelaufen) nimmt add() nicht auf
            out[n["id"]]["force"] = extra.get(n["id"])
    return [x for x in out.values() if x["id"] not in BLOCK_SETS]


def pages(state, known):
    """Reihen von den redaktionellen Seiten (PAGES) in state["discovered"] übernehmen.
    Teaser-Ziel → Reihen-ID wird in state["page_targets"] gemerkt (jede Folgenseite nur einmal laden)."""
    disc = state.setdefault("discovered", {})
    targets = state.setdefault("page_targets", {})
    state.pop("collection_eps", None)
    for path, (only, kind) in PAGES.items():
        try:
            h = S.get("https://www.ardsounds.de" + path, timeout=60).text
            data = json.loads(re.search(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', h, re.S).group(1))
            widgets = data["props"]["pageProps"]["initialData"]["widgets"]
        except Exception as e:      # Seite umgebaut o. ä. – kein Grund, den ganzen Lauf abzubrechen
            log(f"Seite {path} nicht lesbar:", e)
            continue
        seen, new = 0, 0
        for w in widgets:
            if only and w.get("title") != only:
                continue
            tz, paging, n = list(w.get("teasers") or []), w.get("teaserPaging") or {}, 1
            try:
                while paging and n * paging.get("pageSize", 24) < paging.get("count", 0) and n < 20:
                    d = S.get(f"{PLAYOUT}{w['id']}?embedded=all&teaserPageNumber={n}", timeout=60,
                              headers={"X-ARD-User-Agent": "AS Web/4.8.4"}).json()
                    tz += d.get("teasers") or []
                    n += 1
            except (requests.RequestException, ValueError) as e:
                log(f"Seite {path}: Blättern abgebrochen:", e)
            for t in tz:
                tg = t.get("target") or {}
                pid, url = tg.get("pageId") or "", tg.get("url") or ""
                if t.get("teaserType") not in ("showTeaser", "episodeTeaser") or not pid:
                    continue
                seen += 1
                if pid not in targets:
                    urns = [pid] if pid.startswith("urn:ard:show:") else []
                    if not urns:
                        try:
                            urns = list(dict.fromkeys(re.findall(r"urn:ard:show:[0-9a-f]+",
                                                                 S.get("https://www.ardsounds.de" + url, timeout=60).text)))
                        except requests.RequestException as e:
                            log(f"Seite {path}: {url} nicht ladbar:", e)
                            continue
                    sid = None
                    for urn in urns:
                        nodes = gql("""query($u: String!) { programSets(filter: {coreId: {equalTo: $u}}, first: 1) {
                            nodes { id } } }""", {"u": urn})["programSets"]["nodes"]
                        if nodes:
                            sid = nodes[0]["id"]
                            break
                    targets[pid] = sid
                sid = targets[pid]
                if sid and sid not in known and sid not in disc and sid not in BLOCK_SETS:
                    title = (t.get("show") or {}).get("title") or t.get("title") or ""
                    if title in NON_FICTION:
                        continue
                    k = kind if not (kind == "hoerbuch" and "hörspiel" in title.lower()) else None
                    disc[sid] = {"title": title, "found": int(time.time()), "via": path, "force": k}
                    new += 1
                    log(f"Neue Reihe von {path}: {title}")
        log(f"Seite {path}: {seen} Einträge, {new} neue Reihen")


def discover(state, known):
    """Neue Reihen ohne Kategorie finden: alle seit dem letzten Lauf veröffentlichten Folgen (quer über
    ARD Sounds) nach Hörspiel-/Hörbuch-Schlagwörtern durchsehen. Trifft eine Folge aus einer unbekannten
    Reihe, wird die ganze Reihe geprüft: sind mindestens AUTO_SHARE ihrer Folgen so verschlagwortet
    (oder nennen sich „Hörspiel“), wird sie aufgenommen (state["discovered"]); sonst Grenzfall → Issue."""
    since = state.get("last_scan") or (time.time() - 3 * 86400)
    since_iso = datetime.fromtimestamp(since - 3600, timezone.utc).isoformat()
    hits, off = {}, 0
    while True:
        d = gql("""query($s: Datetime!, $o: Int) { items(filter: {publishDate: {greaterThan: $s}, isPublished: {equalTo: true}},
            orderBy: PUBLISH_DATE_DESC, first: 100, offset: $o) { nodes { title keywords programSet { id title } } } }""",
                {"s": since_iso, "o": off})
        n = d["items"]["nodes"]
        for i in n:
            ps = i.get("programSet") or {}
            kws = [k for k in (i.get("keywords") or []) if isinstance(k, str)]
            if ps.get("id") and ps["id"] not in known and ps["id"] not in BLOCK_SETS and (any(KW.search(k) for k in kws) or LIEST.search(i["title"] or "")):
                hits.setdefault(ps["id"], {"title": ps["title"], "example": i["title"]})
        if len(n) < 100 or off > 5000:
            break
        off += 100
    pending = state.setdefault("pending", {})
    for sid, h in pending.items():
        if sid not in known:
            hits.setdefault(sid, h)
    reported = set(state.setdefault("reported", []))
    candidates = []
    for sid, h in list(hits.items()):
        d = gql("""query($id: ID!) { programSet(id: $id) { title sharingUrl items(filter: {isPublished: {equalTo: true}}, first: 30) {
            nodes { keywords description } } } }""", {"id": sid})
        ps = d.get("programSet") or {}
        its = (ps.get("items") or {}).get("nodes") or []
        tagged = sum(1 for i in its if any(KW_AUTO.match(k.strip()) for k in (i.get("keywords") or []) if isinstance(k, str)))
        share = tagged / len(its) if its else 0
        if share >= AUTO_SHARE and len(its) < AUTO_MIN:
            pending[sid] = h        # noch zu wenige Folgen – beim nächsten Lauf erneut ansehen
            continue
        pending.pop(sid, None)
        if share >= AUTO_SHARE:
            state.setdefault("discovered", {})[sid] = {"title": ps.get("title"), "found": int(time.time()), "share": round(share, 2)}
            log(f"Neue Reihe automatisch aufgenommen: {ps.get('title')} ({tagged}/{len(its)} Folgen verschlagwortet)")
        elif sid not in reported:
            candidates.append({"id": sid, "title": ps.get("title") or h["title"], "url": ps.get("sharingUrl"),
                               "example": h["example"], "tagged": tagged, "items": len(its)})
            reported.add(sid)
    state["reported"] = sorted(reported)
    state["last_scan"] = int(time.time())
    CANDIDATES.write_text(json.dumps(candidates, ensure_ascii=False, indent=1))
    log(f"Schlagwort-Erkennung: {len(hits)} unbekannte Reihen mit Treffern, {len(candidates)} Grenzfälle")


ITEM_FIELDS = """id title titleClean groupId episodeNumber duration publishDate firstPublishDate endDate
    synopsis description sharingUrl itemType group { title } image { url1X1 } audios { downloadUrl url mimeType }"""


def items(set_id):
    out, off = [], 0
    while True:
        d = gql("""query($id: ID!, $o: Int) { programSet(id: $id) {
            items(filter: {isPublished: {equalTo: true}}, first: %d, offset: $o) { nodes { %s } } } }""" % (PAGE, ITEM_FIELDS),
                {"id": set_id, "o": off})
        n = ((d.get("programSet") or {}).get("items") or {}).get("nodes") or []
        out += n
        if len(n) < PAGE:
            return out
        off += PAGE


def ts(s):
    return int(datetime.fromisoformat(s).timestamp()) if s else None


def mp3(i):
    for a in i.get("audios") or []:
        u = a.get("downloadUrl") or a.get("url")
        if u and "mp3" in (a.get("mimeType") or "mp3"):
            return u
    return None


CREDIT_KEYS = [("von", r"(?:Von|Autor(?:in)?|Text|Buch)"), ("bearbeitung", r"(?:Bearbeitung|Hörspielbearbeitung|Fassung)"),
               ("regie", r"Regie"), ("mit", r"(?:Mit|Mitwirkende|Sprecher(?:in)?|Es (?:liest|lesen))"),
               ("musik", r"(?:Musik|Komposition)"), ("uebersetzung", r"Übersetzung")]


def credits(desc):
    """Mitwirkende aus dem Beschreibungstext (Zeilen „Regie: …“, „Mit …“, „Von …“)."""
    text = (desc or "").replace("\r", "")
    # „Bearbeitung und Regie: X“ / „Regie und Bearbeitung: X“ → beide Rollen
    text = re.sub(r"^\s*(Bearbeitung|Regie)\s+und\s+(Bearbeitung|Regie)\s*:\s*(.+)$",
                  lambda m: f"{m.group(1)}: {m.group(3)}\n{m.group(2)}: {m.group(3)}", text, flags=re.M)
    out = {}
    for key, rx in CREDIT_KEYS:
        m = re.search(rf"^\s*{rx}\s*:?\s+(.+?)\s*$", text, re.M)
        if not m:
            continue
        v = m.group(1)
        # „Regie: Gabriele Bigott rbb 2007“ → Produktionsangabe abschneiden
        v = re.sub(r"\s+[A-Za-zÄÖÜäöü/]{2,}\s+(19|20)\d\d\b.*$", "", v)
        v = re.sub(r"\s*u\.\s*(v\.\s*)?a\.?$", "", v).strip(" .")
        names = [n.strip() for n in re.split(r",\s*|\s+und\s+", v) if n.strip()]
        if names and len(v) < 300:
            out[key] = names[:8] if key == "mit" else names[:3]
    prod = re.search(r"^\s*(?:Produktion:\s*)?((?:[A-Za-zÄÖÜäöü]+(?:/| und | & ))*[A-Za-zÄÖÜäöü]{2,})\s+((?:19|20)\d\d)\b", text, re.M)
    year = re.search(r"\b((?:19|20)\d\d)\b", prod.group(0)).group(1) if prod else None
    dra = re.search(r"https?://hoerspiele\.dra\.de/\S+", text)
    return out, (int(year) if year else None), (dra.group(0).rstrip(").,") if dra else None)


def classify(s):
    t = s["title"]
    src = s.get("src") or set()
    kid = re.search(r"für kinder|kinderhörspiel|für minis|ab \d+ jahren|kinderbuch", (t + " " + (s.get("synopsis") or "")), re.I)
    if s.get("force"):
        kind = s["force"]
    elif "kinder" in src or kid:
        kind = "kinder"
    elif KIND.search(t) or (src == {"hoerbuch"} and "hörspiel" not in t.lower()) \
            or (s["publicationService"]["title"] in MDR_READINGS and "hörspiel" not in t.lower()):
        kind = "hoerbuch"
    else:
        kind = "hoerspiel"
    genre = next((g for rx, g in GENRES if rx.search(t)), None)
    return kind, genre


GENERIC = re.compile(r"^(hörspiel|krimi hörspiel|lesungen|hörspielzeit|kurz und gut|niederdeutsches hörspiel|das niederdeutsche hörspiel)$", re.I)


def series_title(t):
    """„Kein Mucks! – Der Krimi-Podcast mit …“ → „Kein Mucks!“; „Jane Eyre - WDR 5 Hörbuch“ → „Jane Eyre“."""
    short = re.split(r"\s+[-–|]\s+", t)[0].strip()
    # Untertitel stand innerhalb der Anführungszeichen (Anja Rützel: "Schlafende Hunde – Berühmte …") → schließen
    for o, c in (('"', '"'), ("„", "“"), ("»", "«")):
        if (short.count(o) - short.count(c) == 1) if o != c else short.count(o) % 2:
            short += c
    return short if len(short) >= 3 else t


def build_reihe(s, its):
    """Eine ganze Reihe als ein Eintrag (wie eine Serie): Folgen, nach Staffel gruppiert, falls vorhanden."""
    kind, genre = classify(s)
    eps = []
    for i in its:
        if i.get("itemType") == "EXTRA" or SKIP.match(i["title"]):
            continue
        gt = (i.get("group") or {}).get("title") or ""
        m = SEASON.search(i["title"]) or SEASON.search(gt)
        season = int(m.group(1) or m.group(2)) if m else None
        eps.append({
            "id": i["id"],
            "season": season,
            "n": i.get("episodeNumber") or None,
            "title": SE.sub("", i["title"]).strip(),
            "duration": round((i.get("duration") or 0) / 60),
            "page": i.get("sharingUrl"),
            "mp3": mp3(i),
            "since": ts(i.get("publishDate")),
            "until": ts(i.get("endDate")),
            "first_aired": ts(i.get("firstPublishDate")),
            "image": ((i.get("image") or {}).get("url1X1") or "").replace("{width}", str(EP_IMG_WIDTH)) or None,
            "_desc": i.get("description"),
        })
    if not eps:
        return []
    if any(e["season"] for e in eps):
        eps.sort(key=lambda e: (e["season"] or 0, e["n"] or 0, e["since"] or 0))
    else:
        eps.sort(key=lambda e: -(e["since"] or 0))
    cr, year, dra = credits(eps[0]["_desc"] if any(e["season"] for e in eps) else eps[-1]["_desc"])
    img = ((s.get("image") or {}).get("url1X1") or "").replace("{width}", str(IMG_WIDTH)) or None
    set_img = ((s.get("image") or {}).get("url1X1") or "").split("?")[0]
    for e in eps:
        e.pop("_desc")
        # eigenes Folgenbild nur speichern, wenn es nicht das Reihenbild ist
        if e["image"] and e["image"].split("?")[0] == set_img:
            e["image"] = None
    return [{
        "id": "r" + s["id"],
        "type": "reihe",
        # generische Reihennamen („Hörspiel“, „Lesungen“) mit Sender, sonst nicht unterscheidbar
        "title": series_title(s["title"]) + (f" ({s['publicationService']['title']})"
                                             if len(series_title(s["title"]).split()) <= 2 and GENERIC.search(series_title(s["title"])) else ""),
        "series": s["title"],
        "series_id": s["id"],
        "series_page": s.get("sharingUrl"),
        "sender": s["publicationService"]["title"],
        "kind": kind,
        "genre": genre,
        "image": img,
        "text": (s.get("synopsis") or "").strip(),
        # Mitwirkende nur bei durchgehenden Serien (Staffeln); Sammelreihen haben je Folge andere
        "credits": cr if any(e["season"] for e in eps) else {},
        "production_year": None,
        "dra": None,
        "parts_total": None,
        "parts": eps,
    }]


def check_expired(works, state):
    """Folgen mit überschrittenem endDate: MP3 noch da? (HEAD) – sonst raus.
    Ergebnisse werden in state["heads"] gemerkt und erst nach HEAD_RECHECK erneut geprüft."""
    now = time.time()
    heads = state.setdefault("heads", {})
    overdue = [p for w in works for p in w["parts"] if p["until"] and p["until"] < now]
    todo = []
    for p in overdue:
        h = heads.get(p["mp3"] or "")
        if h and now - h[0] < HEAD_RECHECK:
            p["_ok"] = h[1]
        else:
            todo.append(p)

    def alive(p):
        if not p["mp3"]:
            return p, False
        try:
            r = S.head(p["mp3"], allow_redirects=True, timeout=15)
            return p, r.status_code < 400
        except requests.RequestException:
            return p, True           # im Zweifel behalten, nächster Lauf prüft erneut
    gone = set()
    with ThreadPoolExecutor(max_workers=8) as ex:
        for p, ok in ex.map(alive, todo):
            if p["mp3"]:
                heads[p["mp3"]] = [int(now), ok]
            p["_ok"] = ok
    for p in overdue:
        if p.pop("_ok"):
            p["until"] = None    # Datum der API stimmt nicht, Datei ist noch da
        else:
            gone.add(id(p))
    for w in works:
        w["parts"] = [p for p in w["parts"] if id(p) not in gone]
    live_urls = {p["mp3"] for p in overdue}
    for u in [u for u in heads if u not in live_urls]:
        del heads[u]
    log(f"Ablaufdatum überschritten: {len(overdue)} Folgen, davon {len(todo)} neu geprüft, {len(gone)} wirklich weg")
    return [w for w in works if w["parts"]]


def finish(w):
    ps = w["parts"]
    w["duration"] = sum(p["duration"] for p in ps)
    w["since"] = max(p["since"] or 0 for p in ps) or None
    w["first_aired"] = min((p["first_aired"] for p in ps if p["first_aired"]), default=None)
    us = [p["until"] for p in ps if p["until"]]
    w["until"] = min(us) if us else None
    nums = {p["n"] for p in ps if p["n"]}
    w["complete"] = bool(w["parts_total"] and all(n in nums for n in range(1, w["parts_total"] + 1)))
    if not w["production_year"] and w["first_aired"]:
        w["production_year"] = None
    return w


def main():
    state = json.loads(STATE.read_text()) if STATE.exists() else {}
    ss = sets(state)
    pages(state, {x["id"] for x in ss})
    discover(state, {x["id"] for x in ss} | set(state.get("discovered", {})))
    if any(k not in {x["id"] for x in ss} for k in state.get("discovered", {})):
        ss = sets(state)      # frisch entdeckte Reihen gleich mitnehmen
    log(f"Reihen: {len(ss)} (" + ", ".join(f"{k}: {sum(1 for x in ss if k in x['src'])}" for k in ("hoerspiel", "hoerbuch", "kinder", "ohne", "extra")) + ")")
    works = []
    for s in ss:
        its = [i for i in items(s["id"]) if mp3(i) or i.get("sharingUrl")]
        if its:
            works += build_reihe(s, its)
    log(f"Werke: {len(works)} aus {sum(len(w['parts']) for w in works)} Folgen")
    works = [finish(w) for w in check_expired(works, state)]
    # first_seen pro Reihe: beim ersten Sichten = älteste online stehende Folge (so ist eine schon länger
    # laufende Reihe, die wir nur später entdecken, keine „Neue Reihe“). Danach fest gemerkt.
    seen = state.setdefault("sets", {})
    now = time.time()
    for w in works:
        if w["series_id"] not in seen:
            seen[w["series_id"]] = min((p["since"] for p in w["parts"] if p["since"]), default=int(now))
        w["first_seen"] = seen[w["series_id"]]
        w["new_eps"] = sum(1 for p in w["parts"] if p["since"] and p["since"] <= now and now - p["since"] < FRESH)
        w["new_series"] = now - w["first_seen"] < FRESH
    works.sort(key=lambda w: -(w["since"] or 0))
    generated = datetime.now(timezone.utc).isoformat(timespec="seconds")
    # Detail pro Titel (wird beim Anklicken geladen, zugleich das maschinenlesbare JSON pro Eintrag)
    DETAIL.mkdir(exist_ok=True)
    keep = set()
    for w in works:
        f = DETAIL / f"{w['id']}.json"
        f.write_text(json.dumps({"format": 1, "type": "hoerspiel", "url": f"https://mediathekkino.de/hoerspiele.html#reihe={w['id']}",
                                 **w, "generated": generated}, ensure_ascii=False, indent=1))
        keep.add(f.name)
    for f in DETAIL.glob("*.json"):
        if f.name not in keep:
            f.unlink()
    # schlanke Liste für Seite und Filter
    LIST_KEYS = ("id", "title", "series", "sender", "kind", "genre", "image", "since", "until",
                 "first_seen", "new_eps", "new_series")
    slim = [{**{k: w[k] for k in LIST_KEYS}, "n_parts": len(w["parts"]), "von": (w["credits"].get("von") or [None])[0],
             "names": " ".join(n for v in w["credits"].values() for n in v),
             # alle Folgentitel, damit die Suche einzelne Hörspiele in Sammelreihen findet
             "eps": " | ".join(p["title"] for p in w["parts"])} for w in works]
    OUT.write_text(json.dumps({"generated": generated, "count": len(works), "works": slim}, ensure_ascii=False, separators=(",", ":")))
    STATE.write_text(json.dumps(state, ensure_ascii=False, indent=0, sort_keys=True))
    kinds = {k: sum(1 for w in works if w["kind"] == k) for k in ("hoerspiel", "hoerbuch", "kinder")}
    log(f"Fertig: {len(works)} Reihen ({kinds['hoerspiel']} Hörspiele, {kinds['hoerbuch']} Hörbücher/Lesungen, {kinds['kinder']} für Kinder), "
        f"{sum(len(w['parts']) for w in works)} Folgen → {OUT.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
