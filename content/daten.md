---
title: Daten & FAQ
description: Woher die Daten bei Mediathek-Kino kommen, wie Filme ausgewählt und bewertet werden und wie oft die Liste aktualisiert wird.
lede: Daten & FAQ
---

<!--
  Pflege-Hinweise (dieser Kommentar erscheint nicht auf der Seite):
  #   = Seitenüberschrift          ##  = Abschnitt
  ### = FAQ-Frage (aufklappbar, alles bis zur nächsten Überschrift ist die Antwort; die erste ist offen)
        Sprungmarke für Links: {#name} ans Ende der Frage, sonst wird sie aus dem Fragetext gebildet
  Der erste Absatz nach der Seitenüberschrift wird als Einleitung hervorgehoben.
  HTML ist erlaubt. Externe Links öffnen automatisch in einem neuen Tab.
-->

# Daten und FAQ

Die Liste der Filme wird vollautomatisch zusammengestellt: Programmdaten der öffentlich-rechtlichen Mediatheken werden mit der TMDB abgeglichen und um Bewertungen von weiteren Filmdatenbanken, wie z. B. der IMDB und Rotten Tomatoes ergänzt. Es gibt keine redaktionelle Auswahl. Mehr Infos zur Idee auch [hier im Blog](https://bielinski.de/2026/12/mediathek-kino/).

<p class="stand-note" id="stand">Datenstand wird geladen …</p>

## Datenquellen & Lizenzen

| Quelle | Wofür | Lizenz / Bedingungen |
|---|---|---|
| [MediathekViewWeb](https://mediathekviewweb.de) | Welche Filme bei welchem Sender laufen: Titel, Beschreibung, Länge, Sendedatum, Link zur Mediathek und zur Videodatei | Freie API des Projekts [MediathekView](https://mediathekview.de); Daten der Sender |
| Mediatheken von ARD, ZDF, ARTE, 3sat, ORF u. a. | „Verfügbar bis“-Datum, Geosperre, Prüfung, ob ein Film noch online ist | Öffentlich abrufbare Angaben der jeweiligen Mediathek-Seite bzw. ARTE-Player-API |
| [TMDB](https://www.themoviedb.org) | Filmzuordnung, Originaltitel, Jahr, Laufzeit, Genres, Inhaltsangabe, Plakate, TMDB-Wertung, FSK-Freigabe | [TMDB API Terms](https://www.themoviedb.org/api-terms-of-use). Dieses Projekt nutzt die TMDB-API, ist aber nicht von TMDB unterstützt oder zertifiziert. |
| [IMDb](https://www.imdb.com) | IMDb-Wertung und Anzahl der Stimmen | [IMDb Non-Commercial Datasets](https://developer.imdb.com/non-commercial-datasets/). Information courtesy of IMDb (https://www.imdb.com). Used with permission. |
| [ARD Sounds](https://www.ardsounds.de) | Hörspiele, Hörbücher und Kinderreihen: Reihen, Folgen, Beschreibungen, Bilder, Verfügbarkeit, Links zu den MP3-Dateien | Öffentlich abrufbare Programmdaten der ARD-Audioplattform (inoffizielle Schnittstelle); Inhalte von ARD und Deutschlandradio |
| [Wikidata](https://www.wikidata.org) | Rotten Tomatoes (Tomatometer), Metascore, Lexikon des internationalen Films (filmdienst) | [CC0](https://creativecommons.org/publicdomain/zero/1.0/deed.de); Werte geben den Stand bei Wikidata wieder und sind nicht immer tagesaktuell |

## Häufige Fragen

### Welche Filme kommen in die Liste?

Ein Film wird aufgenommen, wenn er

- bei einem deutschsprachigen öffentlich-rechtlichen Sender läuft (ARD und Dritte, ONE, ZDF, ZDFneo, 3sat, ARTE, KiKA, ORF, SRF),
- mindestens 75 Minuten lang ist und als Spielfilm gekennzeichnet ist (keine Dokumentarfilme, keine Tatort- oder Polizeiruf-Folgen, keine Mehrteiler),
- sich eindeutig einem Film bei TMDB zuordnen lässt: gleicher Titel, passende Laufzeit, bei Zweifeln bestätigt durch Produktionsjahr oder Besetzung,
- eine belastbare Bewertung hat: mindestens 500 Stimmen bei IMDb oder 100 bei TMDB.

Über die verschiedenen Filter könnt ihr die Filme nach Kriterien wie Bewertung, Genre, Sender oder Ablaufdatum, Hinzugefügt-Datum sortieren und filtern.

### Wie oft wird die Liste aktualisiert?

Einmal täglich, gegen 18:30 Uhr.

### Was bedeuten die Bewertungen?

- **IMDb**: Durchschnitt der Nutzerwertungen auf einer Skala von 1 bis 10, dazu die Zahl der Stimmen. Danach sortiert die Seite, wenn du „Wertung“ wählst (Standard ist „neu“).
- **TMDB**: Nutzerwertung der Filmdatenbank TMDB (1–10). Sie wird genutzt, wenn ein Film keine IMDb-Wertung hat; dann zählt sie 0,3 Punkte weniger.
- **🍅 Rotten Tomatoes**: Anteil positiver Kritiken (Tomatometer).
- **Metascore**: gewichteter Durchschnitt von Kritiken bei Metacritic (0–100); grün ab 61, gelb ab 40.
- **filmdienst**: Sterne-Wertung des Lexikons des internationalen Films (1–5).

### Was heißt „nur als Datei“?

Manche Filme stehen nicht mehr auf den Mediathek-Seiten der Sender, die Videodatei ist über MediathekViewWeb aber noch abrufbar. Sie erscheinen ganz normal in der Liste, mit dem Hinweis „nur als Datei“; statt zur Mediathek-Seite führt der Link dann direkt zur Datei.

### Kann ich eine Filterauswahl speichern oder teilen?

Ja, alle Filter stehen in der Adresszeile und lassen sich als Lesezeichen speichern oder verschicken. Beispiel: [mediathekkino.de/?imdb=7&sortierung=wertung&sender=ARTE&ov=1](./?imdb=7&sortierung=wertung&sender=ARTE&ov=1). Parameter: `imdb` (6,5 · 7 · 7,5), `sortierung` (neu · wertung · ablauf), `sender`, `genre` und `land` (Produktionsland als Ländercode, z. B. `FR`; mehrere mit Komma), `fsk` (0 · 6 · 12 · 16), `ov=1`, `suche`.

### Kann ich neue Filme abonnieren?

Ja, per RSS-Feed: [mediathekkino.de/feed.xml](feed.xml). Die Adresse in einen Feedreader eintragen. Der Feed enthält die 50 neuesten Filme mit Wertungen, Kurzbeschreibung und Links zu den Sendern und wird mit jedem Datenlauf (einmal am Tag am Abend) aktualisiert. Filme, die nur noch als Datei abrufbar sind, stehen mit dem Zusatz „(nur als Datei)“ darin, samt Links zu den Dateien. Für Abgleiche mit der eigenen Filmsammlung (z. B. Plex oder Trakt) hat jeder Eintrag zusätzlich die TMDB- und IMDb-ID und, falls bekannt, die FSK-Freigabe als eigene Felder (`mk:tmdb`, `mk:imdb`, `mk:fsk`).

Für Serien gibt es einen eigenen Feed: [mediathekkino.de/feed-serien.xml](feed-serien.xml). Jeder Eintrag steht für einen Schub neuer Folgen einer Serie (Folgen, die innerhalb weniger Tage online gegangen sind), mit Links zu den einzelnen Folgen und zur Serienübersicht der Mediathek. Kommen später weitere Folgen dazu, gibt es einen neuen Eintrag. Wiederholungen älterer Staffeln sind als „wieder online“ gekennzeichnet.

### Was steht im Bereich „Hörspiele“?

Hörspiel-, Hörbuch- und Kinderreihen, die gerade bei [ARD Sounds](https://www.ardsounds.de) (früher ARD Audiothek) kostenlos stehen – ein Eintrag pro Reihe, so wie ARD Sounds selbst gruppiert, also auch Sammelreihen wie der „ARD Hörspiel-Speicher“ oder der „ARD Radio Tatort“. Die Suche durchsucht auch alle Folgentitel; ein einzelnes Hörspiel findet man so in seiner Reihe, die Treffer stehen dann oben in der Folgenliste. Wertungen gibt es hier keine.

Aufgenommen werden die Reihen der ARD-Sounds-Rubriken „Hörspiel“, „Hörbuch“ und „Für Kinder“ (dort nur erzählende Reihen, keine Quiz- oder Wissenspodcasts) sowie Reihen ohne Rubrik, die sich selbst „Hörspiel“ oder „Hörbuch“ nennen oder als Lesung erkennbar sind („… liest …“). Neue Reihen ohne Rubrik erkennt der Datenlauf an den Schlagwörtern ihrer Folgen. „Neue Reihe“ heißt: in den letzten 14 Tagen erstmals aufgetaucht; „Neue Folge“: in den letzten 14 Tagen veröffentlicht. Neue Reihen und Folgen gibt es auch als Feed: [mediathekkino.de/feed-hoerspiele.xml](feed-hoerspiele.xml).

### Was zeigt die Statistik?

Die Seite [Statistik](statistik.html) fasst den aktuellen Bestand zusammen: wie viele Stunden Filme, Serien und Hörspiele gerade online sind, verteilt nach Sender, Genre und Produktionsland, dazu einige Spitzenreiter (best- und schlechtestbewertet, ältester, längster Titel). Die Zahlen werden mit jedem Datenlauf neu berechnet und beziehen sich nur auf das, was hier gelistet ist – nicht auf das gesamte Mediathek-Angebot. Bei „schlechtestbewertet“ zählen unter den Filmen nur solche mit mindestens 1.000 IMDb-Stimmen. Die Kennzahlen gibt es auch als [data/stats.json](data/stats.json).

### Gibt es die Daten zu einem Film oder einer Serie maschinenlesbar?

Ja. Unter jedem Eintrag führt „{ } Daten als JSON“ zu einer Datei mit allen Angaben: Titel, IDs (TMDB, IMDb), Wertungen, Genres, Produktionsländer, Besetzung, Beschreibung, Plakat, Trailer und alle Angebote der Sender mit Verfügbarkeit, Link zur Mediathek-Seite und direkten Links zu den Videodateien. Bei Serien sind die Folgen nach Staffeln gegliedert, mit dem Vermerk, ob eine Staffel komplett in der Mediathek steht. Die Adressen sind fest: `mediathekkino.de/data/film/<TMDB-ID>.json` und `mediathekkino.de/data/serie/<TMDB-ID>.json`, aktualisiert mit jedem Datenlauf. Alle Filme und Serien auf einmal gibt es in [data/alle-filme.json](data/alle-filme.json) und [data/alle-serien.json](data/alle-serien.json). Für Hörspielreihen: `mediathekkino.de/data/hoerspiel/r<ARD-Sounds-ID>.json` mit allen Folgen, Links zu ARD Sounds und den MP3-Dateien; alle Reihen auf einmal in [data/alle-hoerspiele.json](data/alle-hoerspiele.json). Mehr dazu unter [Hinweise für Entwickler](#entwickler).

### Was zeigt der Filter „🌐 OV“?

Nur Filme, die der Sender auch in der Originalfassung anbietet, mit oder ohne Untertitel. Erkannt wird das am Titel des Beitrags in MediathekViewWeb (z. B. „Originalversion mit Untertitel“, „OmU“, „Englisch“). Deutsche Filme in ihrer Originalsprache zählen nicht dazu. Unter „⬇ Datei“ stehen die einzelnen Sprachfassungen.

### Was bedeuten „im TV am … – schon online“ und „nur in AT“?

Viele Filme stehen schon vor der Fernsehausstrahlung in der Mediathek; dann wird der TV-Termin mit angezeigt. „nur in AT“ heißt, dass der Film nur aus Österreich abrufbar ist (Geosperre, vor allem beim ORF). ⏰ markiert Filme, die in weniger als sieben Tagen ablaufen.

### Was verlinkt „⬇ Datei“?

Die Videodatei direkt beim Sender, in HD, falls vorhanden, und in allen verfügbaren Sprachfassungen (z. B. Originalversion mit Untertiteln). 

### Wie bekomme ich einen Film auf den Fernseher?

Über das Cast-Symbol neben „⬇ Datei“, bei Serien und Hörspielen neben den Links der Folge. In Chrome, Edge und auf Android geht das mit **Chromecast** (auch Fernseher mit Google TV), in Safari auf Mac, iPhone und iPad mit **AirPlay**. Abspielgerät und Fernseher müssen im selben WLAN sein. In Firefox fehlt das Symbol, weil der Browser beides nicht unterstützt.

### Warum kann ich einen Film bei ARTE nicht direkt runterladen? {#arte}

Bei ARTE ist der Dateilink eine Stream-Playlist (`.m3u8`), die sich z. B. in VLC öffnen lässt. Außerdem gibt es auf der Seite von MediathekViewWeb die Möglichkeit den Film direkt in einem WebPlayer zu streamen. Dafür auf den Link „▶ MediathekViewWeb“ klicken. [Mehr Infos dazu und wie man die Datei trotzdem herunterladen kann](https://feddit.org/post/38291906). 

### Ein Film ist falsch zugeordnet oder fehlt. Was tun?

Die Zuordnung zu TMDB läuft automatisch über Titel, Laufzeit, Jahr und Besetzung. Bei gleichnamigen Filmen oder knappen Beschreibungen kann sie danebenliegen. Fehler bitte an [kontakt@bielinski.de](mailto:kontakt@bielinski.de), am besten mit dem Link zum Film (über die Adresszeile lässt sich jeder Film direkt verlinken).

### Ich möchte eine App oder einen Dienst mit den Daten bauen. Wie komme ich am besten daran? {#entwickler}

Am einfachsten über die drei Gesamtdateien, statt jeden Eintrag einzeln abzurufen:

- [data/alle-filme.json](data/alle-filme.json): alle Filme
- [data/alle-serien.json](data/alle-serien.json): alle Serien mit Staffeln und Folgen
- [data/alle-hoerspiele.json](data/alle-hoerspiele.json): alle Hörspielreihen mit Folgen

Aufbau: `format` (Versionsnummer, steigt bei inkompatiblen Änderungen), `type`, `generated` (Zeitpunkt des Datenlaufs, UTC), `count` und `entries`. Jeder Eintrag sieht genauso aus wie die jeweilige Einzeldatei und enthält alle Angebote mit Verfügbarkeit und, soweit vorhanden, direkten Links zu Video- bzw. MP3-Dateien.

Bitte beachten:

- **Selten abrufen:** Die Daten ändern sich in der Regel zweimal am Tag. Bitte die Datei zwischenspeichern und beim nächsten Abruf den Header `If-Modified-Since` mitschicken. Ist nichts neu, antwortet der Server mit `304` und überträgt keine Daten. Komprimierung (gzip) ist eingeschaltet.
- **Ablaufdatum prüfen:** Angebote können zwischen zwei Datenläufen verschwinden, maßgeblich ist `available_until`.
- **Nur nicht-kommerziell:** Die Daten dürfen nur für nicht-kommerzielle Apps und Dienste genutzt werden, also ohne Kaufpreis, Abo oder Werbung. Das geben auch die Bedingungen von TMDB und IMDb vor (siehe Tabelle oben).
- **Quellen nennen:** Bitte in der App gut sichtbar auf [mediathekkino.de](https://mediathekkino.de) als Quelle verweisen und außerdem TMDB und IMDb nennen.

Die Dateien `films.json`, `series.json` und `hoerspiele.json` sind für diese Webseite gedacht, ihr Aufbau kann sich jederzeit ändern. Über eine kurze Nachricht an [kontakt@bielinski.de](mailto:kontakt@bielinski.de) freue ich mich, dann kann ich bei Änderungen Bescheid geben.

## Technik

Statische Seite ohne Cookies; die Reichweite wird mit einer selbst gehosteten Matomo-Instanz anonym gemessen (siehe [Datenschutz](impressum.html#datenschutz)). Die Daten erzeugt ein Python-Skript, das einmal täglich über GitHub Actions läuft und das Ergebnis als JSON-Datei ablegt.
