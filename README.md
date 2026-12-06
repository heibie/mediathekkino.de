# Mediathek-Kino 🍿 (mediathekkino.de)

Gut bewertete Spielfilme, die gerade in den öffentlich-rechtlichen Mediatheken laufen. Die Daten werden vollautomatisch zweimal täglich erneuert.

## Datenfluss (`scripts/build.py` → `data/films.json`)

1. **MediathekViewWeb-API**: pro Sender alle Beiträge ab 75 Minuten der letzten 180 Tage (`DAYS`), inklusive künftiger TV-Termine, die oft schon online sind.
2. **Filmauswahl**:
   - ZDF/3sat über die URL (`/film/`, `/filme/`), ARTE über das Thema „Kino/Film“, sonst Thema-Blacklist.
   - Tatort, Polizeiruf und Mehrteiler fliegen raus, ebenso Dokumentarfilme.
3. **TMDB-Abgleich**:
   - Der Titel muss exakt passen, die Laufzeit höchstens ±15 % abweichen.
   - Passt nur ein Teil des Titels, muss das Jahr oder die Besetzung aus der Beschreibung den Treffer bestätigen.
   - Bei gleichnamigen Filmen gewinnt der Treffer mit Rollennamen in der Beschreibung.
4. **Wertungen**:
   - IMDb aus dem offiziellen Dataset (`title.ratings.tsv.gz`).
   - Rotten Tomatoes, Metascore und filmdienst über Wikidata.
   - Optional OMDb.
5. **Verfügbarkeit**:
   - Das Ablaufdatum kommt von den Mediathek-Seiten (ZDF, 3sat, ARD, ORF) bzw. aus der ARTE-Player-API.
   - Bei 404 auf der Seite zählt, ob die Videodatei noch antwortet.
6. **Plausibilitätsprüfung**: Liefert MVW weniger als 200 Beiträge oder fällt die Filmzahl auf unter 50 % des letzten Laufs, bricht das Skript ab, und die alte `films.json` bleibt stehen. Mit `FORCE=1` lässt sich das übergehen.

Die Caches in `cache/` (gitignored) halten Folgeläufe bei ca. 20–60 s.

## Lokal

    cp config.local.json.example config.local.json   # TMDB-Key eintragen
    pip install -r requirements.txt
    python3 scripts/build.py

Seite: MAMP-Host `https://mediatopp:444/` (statisch: `index.html`, `assets/`, `data/films.json`).

## Betrieb (GitHub Actions → All-Inkl)

- `update.yml`: läuft um 5 und 17 Uhr UTC sowie manuell. Es baut die Daten, committet `data/films.json` und pusht mit `GH_PAT`, damit der Deploy anspringt.
- `deploy.yml`: bei jedem Push auf `main` per rsync nur `index.html`, `.htaccess`, `assets/` und `data/films.json`. CSS und JS bekommen dabei den Commit-Hash als Cache-Buster.

Benötigte Secrets:

| Secret | Inhalt |
|---|---|
| `TMDB_KEY` | TMDB-API-Key (v3) |
| `GH_PAT` | Fine-grained PAT, nur dieses Repo, Contents: Read/Write |
| `SSH_PRIVATE_KEY` | Deploy-Key für All-Inkl (wie bei rathausmuc/openbibmuc) |
| `DEPLOY_HOST`, `DEPLOY_USER`, `DEPLOY_PATH` | All-Inkl-Zugang und Zielordner der Domain |
| `OMDB_KEY` | optional, aktuellere RT-/Metacritic-Werte |

## Quellen und Lizenzen

- Programmdaten: [MediathekViewWeb](https://mediathekviewweb.de)
- Film-Infos und Poster: [TMDB](https://www.themoviedb.org). Dieses Projekt nutzt die TMDB-API, ist aber nicht von TMDB unterstützt oder zertifiziert.
- Bewertungen: IMDb (Information courtesy of IMDb, used with permission); Rotten Tomatoes, Metascore und filmdienst über [Wikidata](https://www.wikidata.org) (CC0).
