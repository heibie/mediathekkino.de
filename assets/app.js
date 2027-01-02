// Mediathek-Kino – Liste + Detailspalte über data/films.json
(function () {
  const IMG = 'https://image.tmdb.org/t/p/';
  const CHANNEL_NAMES = { 'ARTE.DE': 'ARTE', '3Sat': '3sat', 'ZDF-tivi': 'ZDFtivi' };
  const chName = (c) => CHANNEL_NAMES[c] || c;
  const fmtNum = (n) => n >= 1000 ? Math.round(n / 1000) + 'k' : String(n);
  const fmtRating = (r) => r == null ? '–' : r.toFixed(1).replace('.', ',');
  const fmtDate = (ts) => new Date(ts * 1000).toLocaleDateString('de-DE', { day: 'numeric', month: 'short' });
  const fmtDay = (ts) => new Date(ts * 1000).toLocaleDateString('de-DE', { day: '2-digit', month: '2-digit', year: 'numeric' });
  const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const NOW = Date.now() / 1000;
  const SOON = 7 * 86400;
  const mobile = () => window.matchMedia('(max-width: 900px)').matches;

  const $ = (s) => document.querySelector(s);
  const cover = $('.cover');
  const detail = $('.detail');
  const list = $('.film-list');
  const backdrop = $('.backdrop-img');

  // channels: leer = alle Sender; sonst nur die ausgewählten
  const state = { all: [], films: [], current: 0, min: 0, sort: 'new', channels: new Set(), genres: new Set(), countries: new Set(), ov: false, q: '', fsk: null };

  const score = (f) => f.imdb_rating ?? (f.tmdb_rating - 0.3);

  // ── Nur lokal (MAMP, z. B. https://mediathekkino:444): Jellyfin-Bestand + Download über die Downloadstation ──
  // Die Downloadstation (http://127.0.0.1:8420, ~/Sites/downloadstation) liefert den Bestand der
  // Jellyfin-Bibliothek „Filme“ und nimmt Filme per Knopfdruck in die Warteschlange. Auf der Live-Seite
  // ist das alles aus; läuft die Downloadstation nicht, fehlt einfach die Markierung.
  const LOCAL = !location.hostname.includes('.');   // lokaler MAMP-Host ohne Domain, nie die Live-Seite
  const DS = 'http://127.0.0.1:8420/api/mediathekkino/';
  const jelly = { lib: null, queue: {} };
  const normT = (t) => (t || '').toLowerCase().normalize('NFKD').replace(/[^\x00-\x7f]/g, '').replace(/[^a-z0-9]+/g, '');
  const inLib = (f) => {
    const l = jelly.lib;
    if (!l) return null;
    if (l.tmdb.has(f.tmdb_id) || (f.imdb_id && l.imdb.has(f.imdb_id))) return true;
    return [f.title, f.original_title].some((t) => t && f.year &&
      [f.year - 1, f.year, f.year + 1].some((y) => l.titles.has(normT(t) + '|' + y)));
  };
  // Produktionsland: ISO-Code → deutscher Name
  const LAND = (() => { try { return new Intl.DisplayNames(['de'], { type: 'region' }); } catch { return null; } })();
  const landName = (c) => { try { return LAND?.of(c) || c; } catch { return c; } };
  const isHls = (u) => /\.m3u8(\?|$)|\/manifest\//.test(u);
  // was geladen wird: direkte deutsche MP4 > Mediathek-Seite (yt-dlp) > irgendeine Datei
  const dlUrl = (o) => {
    const vs = o.videos || [];
    const direct = vs.find((v) => v.label === 'Deutsch' && !isHls(v.url));
    return direct ? direct.url : !o.page_gone ? o.url : vs[0]?.url;
  };
  const dlOffer = (f) => visibleOffers(f).filter(dlUrl)
    .sort((a, b) => (!!a.page_gone - !!b.page_gone) || ((b.until || 9e9) - (a.until || 9e9)))[0];
  // inzwischen abgelaufene Angebote ausblenden (Daten werden nur 2× täglich erneuert)
  // Angebote, deren Mediathek-Seite weg ist, deren Videodatei aber noch abrufbar ist (page_gone),
  // werden ganz normal mit angezeigt (Hinweis „nur als Datei“)
  // OV: Angebot hat eine Originalfassung (laut MVW-Titel: OV, OmU, Englisch, Französisch …)
  const OV_LABELS = new Set(['OV', 'OV mit UT', 'Englisch', 'Französisch']);
  const isOv = (o) => (o.videos || []).some((v) => OV_LABELS.has(v.label));
  const baseOffers = (f) => f.offers.filter((o) => !(o.until && o.until < NOW) &&
    (!state.channels.size || state.channels.has(chName(o.channel))));
  const visibleOffers = (f) => baseOffers(f).filter((o) => !state.ov || isOv(o));
  // bis wann der Film (bei den gewählten Sendern) noch läuft – spätestes Ablaufdatum
  const until = (f) => Math.max(0, ...visibleOffers(f).map((o) => o.until || 0)) || null;

  function offerNote(o) {
    const parts = [];
    if (o.since > NOW) parts.push(`im TV am ${fmtDate(o.since)} – schon online`);
    if (o.until) parts.push((o.until - NOW < SOON ? '⏰ nur noch bis ' : 'bis ') + fmtDay(o.until));
    else if (o.since <= NOW) parts.push(`seit ${fmtDate(o.since)}`);
    if (o.geo && o.geo !== 'DE') parts.push(`nur in ${o.geo}`);
    if (isOv(o)) parts.push('auch OV');
    else if (o.variants.length) parts.push('mit UT');
    return parts.join(' · ');
  }

  // Suche: Akzente/Groß-Klein egal, alle Wörter müssen in Titel oder Originaltitel vorkommen
  const fold = (s) => (s || '').normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase()
    .replace(/ß/g, 'ss').replace(/[^a-z0-9]+/g, ' ').trim();
  const words = () => fold(state.q).split(' ').filter(Boolean);
  const hit = (f, ws) => {
    f._s ??= ' ' + fold([f.title, f.original_title, ...(f.directors || []), ...(f.cast || [])].filter(Boolean).join(' '));
    return ws.every((w) => f._s.includes(' ' + w) || (w.length > 2 && f._s.includes(w)));
  };

  function applyFilters(keepId) {
    const n = state.channels.size + state.genres.size + state.countries.size + (state.fsk != null ? 1 : 0);
    $('.more-count').textContent = n ? `${n} aktiv` : '';
    const ws = words();
    // bei einer Suche gilt die IMDb-Schwelle nicht – gesuchte Filme sollen auftauchen
    // skip: diesen Filter auslassen (für die Zahlen an den Chips derselben Gruppe)
    const pass = (f, skip) => (ws.length ? hit(f, ws) : score(f) >= state.min) &&
      (skip === 'genre' || !state.genres.size || (f.genres || []).some((g) => state.genres.has(g))) &&
      (skip === 'land' || !state.countries.size || (f.countries || []).some((c) => state.countries.has(c))) &&
      (state.fsk == null || (f.fsk != null && f.fsk <= state.fsk));
    const base = (f) => pass(f);
    const libOk = (f) => !state.notLib || inLib(f) === false;
    const films = state.all.filter((f) => base(f) && visibleOffers(f).length && libOk(f));
    // Zahlen an den Sender-/Genre-Chips: so viele Filme stünden in der Liste, wenn man den Chip
    // (zusätzlich) wählt – mit allen übrigen Filtern inkl. Suche, OV
    const offerOk = (o) => !(o.until && o.until < NOW) && (!state.ov || isOv(o));
    const gc = {}, cc = {}, lc = {};
    state.all.forEach((f) => {
      if (!libOk(f)) return;
      const vis = visibleOffers(f).length;
      if (vis && pass(f, 'genre')) (f.genres || []).forEach((g) => { gc[g] = (gc[g] || 0) + 1; });
      if (vis && pass(f, 'land')) (f.countries || []).forEach((c) => { lc[c] = (lc[c] || 0) + 1; });
      if (base(f)) new Set(f.offers.filter(offerOk).map((o) => chName(o.channel))).forEach((c) => { cc[c] = (cc[c] || 0) + 1; });
    });
    $('.filter-genres')._counts?.(gc);
    $('.filter-channels')._counts?.(cc);
    $('.filter-countries')._counts?.(lc);
    // Zähler am OV-Knopf: wie viele der aktuell passenden Filme es in OV gibt
    ovBtn.querySelector('small').textContent =
      state.all.filter((f) => base(f) && baseOffers(f).some(isOv)).length;
    // „neu“: wann der Film bei uns aufgetaucht ist (first_seen). Filme aus dem Startbestand
    // haben keins – dort zählt das Mediathek-Datum, höchstens aber der Start der Seite
    // (sonst kleben Filme mit TV-Termin in der Zukunft wochenlang oben).
    const fresh = (f) => f.first_seen || Math.min(f.since, 1796546323);
    if (state.sort === 'new') films.sort((a, b) => fresh(b) - fresh(a));
    else if (state.sort === 'expiring') films.sort((a, b) => (until(a) || 9e9) - (until(b) || 9e9));
    else films.sort((a, b) => score(b) - score(a) || b.imdb_votes - a.imdb_votes);
    state.films = films;
    const idx = keepId ? films.findIndex((f) => f.tmdb_id === keepId) : -1;
    renderList();
    select(idx >= 0 ? idx : 0, { hash: false, open: false, scroll: false });
    syncUrl();
  }

  // ── Liste ──────────────────────────────────────────────────────────────────
  function renderList() {
    const cnt = state.films.length === 1 ? '1 Film' : `${state.films.length} Filme`;
    const lc = $('.list-count');
    if (words().length) {
      lc.innerHTML = `${cnt} für „${esc(state.q.trim())}“ <small>(alle Wertungen)</small>`;
    } else lc.textContent = cnt;
    list.replaceChildren(...state.films.map((f, i) => {
      const li = document.createElement('li');
      li.dataset.i = i;
      li.tabIndex = 0;
      const channels = [...new Set(visibleOffers(f).map((o) => chName(o.channel)))].join(', ');
      const u = until(f);
      const onlyFile = visibleOffers(f).every((o) => o.page_gone);
      const meta = [f.year, (f.genres || []).slice(0, 2).join(', ')].filter(Boolean).join(' · ');
      li.innerHTML = `
        <span class="l-rating">${f.imdb_rating != null ? fmtRating(f.imdb_rating) : `<small>TMDB</small>${fmtRating(f.tmdb_rating)}`}${f.imdb_votes ? `<small>${fmtNum(f.imdb_votes)}</small>` : ''}</span>
        ${f.poster ? `<img src="${IMG}w92${esc(f.poster)}" alt="" loading="lazy">` : '<span class="l-noimg"></span>'}
        <span class="l-title"><b>${esc(f.title)}</b><span>${esc(meta)}${inLib(f) ? ' <small class="lib-have" title="Schon in Jellyfin">✓ Jellyfin</small>' : ''}</span></span>
        <span class="l-channel">${esc(channels)}${onlyFile ? '<small>nur als Datei</small>' : ''}${u ? `<small class="${u - NOW < SOON ? 'soon' : ''}">bis ${fmtDay(u)}</small>` : ''}</span>`;
      li.addEventListener('click', () => select(i, { open: true, scroll: false }));
      li.addEventListener('keydown', (e) => { if (e.key === 'Enter') select(i, { open: true, scroll: false }); });
      return li;
    }));
  }

  // ── Auswahl ────────────────────────────────────────────────────────────────
  function select(i, { hash = true, open = false, scroll = true } = {}) {
    if (!state.films.length) {
      cover.replaceChildren();
      detail.innerHTML = '<p class="empty">Keine Filme für diese Auswahl.</p>';
      backdrop.style.backgroundImage = '';
      return;
    }
    state.current = Math.max(0, Math.min(state.films.length - 1, i));
    renderDetail(state.films[state.current]);
    list.querySelectorAll('li.is-current').forEach((li) => li.classList.remove('is-current'));
    const li = list.children[state.current];
    if (li) {
      li.classList.add('is-current');
      if (scroll && !mobile()) li.scrollIntoView({ block: 'nearest', behavior: 'smooth' });
    }
    if (open && mobile()) document.body.classList.add('panel-open');
    if (hash) history.replaceState(null, '', '#film=' + state.films[state.current].tmdb_id);
  }

  function renderDetail(f) {
    const meta = [f.year, f.runtime ? f.runtime + ' min' : '', (f.genres || []).slice(0, 3).join(', '), (f.countries || []).join('/'), f.fsk != null ? 'FSK ' + f.fsk : '']
      .filter(Boolean).join(' · ');
    const ratings = [];
    if (f.imdb_rating != null) {
      ratings.push(`<a class="rating imdb" href="https://www.imdb.com/title/${esc(f.imdb_id)}/" target="_blank" rel="noopener">IMDb <b>${fmtRating(f.imdb_rating)}</b> <small>${fmtNum(f.imdb_votes)}</small></a>`);
    }
    ratings.push(`<a class="rating" href="https://www.themoviedb.org/movie/${f.tmdb_id}" target="_blank" rel="noopener">TMDB <b>${fmtRating(f.tmdb_rating)}</b> <small>${fmtNum(f.tmdb_votes)}</small></a>`);
    const q = encodeURIComponent(f.original_title || f.title);
    if (f.rt != null) ratings.push(`<a class="rating rt" href="https://www.rottentomatoes.com/search?search=${q}" target="_blank" rel="noopener" title="Rotten Tomatoes: Anteil positiver Kritiken">🍅 <b>${f.rt}%</b></a>`);
    if (f.mc != null) ratings.push(`<a class="rating mc ${f.mc >= 61 ? 'mc-good' : f.mc >= 40 ? 'mc-mid' : 'mc-bad'}" href="https://www.metacritic.com/search/${q}/" target="_blank" rel="noopener" title="Metascore (0–100)">Metascore <b>${f.mc}</b></a>`);
    if (f.lexikon != null) ratings.push(`<a class="rating" href="https://www.filmdienst.de/suche?q=${encodeURIComponent(f.title)}" target="_blank" rel="noopener" title="Lexikon des internationalen Films / filmdienst (1–5)">filmdienst <b>${'★'.repeat(Math.round(f.lexikon))}</b></a>`);
    const offers = visibleOffers(f).map((o) => {
      const soon = o.until && o.until - NOW < SOON;
      const files = (o.videos || []).map((v) => {
        const hls = /\.m3u8(\?|$)|\/manifest\//.test(v.url);
        return `<a href="${esc(v.url)}" target="_blank" rel="noopener" title="${hls ? 'Stream-Playlist (z. B. in VLC öffnen)' : 'Videodatei direkt'}">${esc(v.label)}${hls ? ' (Stream)' : ''}</a>`;
      }).join('');
      // HLS-Playlists (v. a. ARTE) lassen sich im Browser meist nicht direkt öffnen → Suche bei
      // MediathekViewWeb, dort spielt der eingebaute Player den Stream ab. Einen Deep-Link auf
      // einzelne Einträge hat MVW nicht, deshalb Suche nach Sender + Titel.
      const hasHls = (o.videos || []).some((v) => /\.m3u8(\?|$)|\/manifest\//.test(v.url));
      const mvw = hasHls
        ? `<a class="mvw" href="https://mediathekviewweb.de/#query=${encodeURIComponent('!' + o.channel.toLowerCase() + ' ' + f.title)}" target="_blank" rel="noopener" title="Bei MediathekViewWeb suchen und dort im Browser abspielen">▶ MediathekViewWeb</a>`
        : '';
      // ARTE: Info-Symbol mit Sprung zur FAQ, warum es keinen direkten Download gibt
      const info = /^ARTE/i.test(o.channel)
        ? '<a class="info" href="daten.html#arte" title="Warum kein direkter Download bei ARTE?" aria-label="Info: Download bei ARTE">ⓘ</a>'
        : '';
      const cast = MKCast.button({ title: f.title, sub: [f.year, chName(o.channel)].filter(Boolean).join(' · '),
        image: f.poster ? `${IMG}w500${f.poster}` : '', videos: o.videos || [] });
      const fileRow = files || info ? `<div class="files">${files ? `<span>⬇ Datei:</span>${files}${cast}${mvw}` : ''}${info}</div>` : '';
      if (o.page_gone) {
        return `<div class="offer-box"><div class="offer offer-gone">${esc(chName(o.channel))}<small>nicht mehr in der Mediathek – Datei noch abrufbar</small></div>${fileRow}</div>`;
      }
      return `<div class="offer-box"><a class="offer" href="${esc(o.url)}" target="_blank" rel="noopener">▶ ${esc(chName(o.channel))}<small class="${soon ? 'soon' : ''}">${esc(offerNote(o))}</small></a>${fileRow}</div>`;
    }).join('');
    const original = f.original_title && f.original_title !== f.title ? `<p class="original">${esc(f.original_title)}</p>` : '';
    detail.innerHTML = `
      <h2>${esc(f.title)}</h2>${original}
      <p class="meta">${esc(meta)}</p>${credits(f.directors, f.cast, 'Regie')}
      <div class="ratings">${ratings.join('')}</div>
      ${f.overview ? `<p class="overview">${esc(f.overview)}</p>` : ''}${ytTrailer(f.trailer, f.backdrop)}
      <div class="offers">${offers}</div>${libRow(f)}
      <p class="json-link"><a href="data/film/${f.tmdb_id}.json" target="_blank" rel="noopener" title="Alle Angaben zu diesem Film maschinenlesbar, inkl. Links zu den Videodateien">{ } Daten als JSON</a></p>`;
    backdrop.style.backgroundImage = f.backdrop ? `url(${IMG}w780${f.backdrop})` : '';
    cover.style.backgroundImage = f.backdrop ? `url(${IMG}w780${f.backdrop})` : '';
    cover.innerHTML = f.poster
      ? `<img src="${IMG}w342${esc(f.poster)}" alt="Filmplakat ${esc(f.title)}">`
      : `<div class="cover-fallback">${esc(f.title)}</div>`;
  }

  // Trailer von YouTube erst nach Klick laden (Zwei-Klick-Lösung): vorher geht keine Anfrage an
  // YouTube raus, das Vorschaubild ist das TMDB-Szenenbild. Danach youtube-nocookie.com.
  // Regie + wichtigste Darsteller (TMDB); Klick sucht nach dem Namen
  function credits(dirs, cast, label) {
    const link = (n) => `<button type="button" class="link-btn credit" data-q="${esc(n)}" title="Nach ${esc(n)} suchen">${esc(n)}</button>`;
    const parts = [];
    if (dirs && dirs.length) parts.push(`${label}: ${dirs.map(link).join(', ')}`);
    if (cast && cast.length) parts.push(`Mit ${cast.map(link).join(', ')}`);
    return parts.length ? `<p class="credits">${parts.join(' · ')}</p>` : '';
  }
  const LANGS = { en: 'englisch', fr: 'französisch', it: 'italienisch', es: 'spanisch', da: 'dänisch', sv: 'schwedisch', no: 'norwegisch', nl: 'niederländisch', ja: 'japanisch', ko: 'koreanisch' };
  function ytTrailer(t, bg) {
    if (!t || !t.yt) return '';
    return `<button type="button" class="yt-trailer" data-yt="${esc(t.yt)}" data-title="${esc(t.name)}"${bg ? ` style="background-image:url(${IMG}w780${esc(bg)})"` : ''}>
      <span class="yt-play">▶ Trailer abspielen${t.lang && t.lang !== 'de' ? ` <small>(${esc(LANGS[t.lang] || t.lang)})</small>` : ''}</span>
      <small>Lädt das Video von YouTube · <a href="impressum.html#datenschutz">Datenschutz</a></small></button>`;
  }
  detail.addEventListener('click', (e) => {
    const c = e.target.closest('.credit');
    if (c) {
      search.value = c.dataset.q;
      search.dispatchEvent(new Event('input'));
      window.scrollTo({ top: 0, behavior: 'smooth' });
      closePanel();
      return;
    }
    const b = e.target.closest('.yt-trailer');
    if (!b || e.target.closest('a')) return;
    const f = document.createElement('div');
    f.className = 'yt-frame';
    f.innerHTML = `<iframe src="https://www.youtube-nocookie.com/embed/${encodeURIComponent(b.dataset.yt)}?autoplay=1&rel=0" title="${b.dataset.title}" allow="autoplay; encrypted-media; picture-in-picture; fullscreen" allowfullscreen></iframe>`;
    b.replaceWith(f);
    window._paq?.push(['trackEvent', 'Trailer', 'abspielen', b.dataset.title]);
  });

  function libRow(f) {
    if (!jelly.lib) return '';
    if (inLib(f)) return '<p class="lib-row lib-have">✓ Schon in Jellyfin</p>';
    const o = dlOffer(f);
    if (!o) return '<p class="lib-row">Nicht in Jellyfin – keine ladbare Datei</p>';
    const q = jelly.queue[dlUrl(o)];
    const label = !q ? `📥 In Jellyfin laden <small>(${esc(chName(o.channel))})</small>`
      : q.status === 'done' ? '✓ Geladen – Jellyfin-Scan abwarten'
      : q.status === 'error' ? '⚠ Fehler – in der Downloadstation ansehen'
      : q.status === 'downloading' ? `⏳ Lädt …${q.percent != null ? ' ' + q.percent + ' %' : ''}`
      : '⏳ In der Warteschlange';
    return `<p class="lib-row">Nicht in Jellyfin · <button type="button" class="lib-dl" data-dl="${f.tmdb_id}" ${q && q.status !== 'error' ? 'disabled' : ''}>${label}</button></p>`;
  }

  if (LOCAL) {
    let pollTimer;
    const refresh = () => fetch(DS + 'status', { cache: 'no-store' }).then((r) => r.json()).then((d) => {
      const first = !jelly.lib;
      if (d.library) {
        jelly.lib = { tmdb: new Set(d.library.tmdb), imdb: new Set(d.library.imdb), titles: new Set(d.library.titles) };
        notLibBtn.hidden = false;
      }
      jelly.queue = d.queue || {};
      if (first && state.all.length) applyFilters(currentId());
      else if (state.films.length) renderDetail(state.films[state.current]);
      // solange etwas lädt, Fortschritt nachziehen
      clearTimeout(pollTimer);
      if (Object.values(jelly.queue).some((q) => q.status === 'pending' || q.status === 'downloading')) pollTimer = setTimeout(refresh, 3000);
    }).catch(() => {});
    detail.addEventListener('click', (e) => {
      const b = e.target.closest('[data-dl]');
      if (!b) return;
      const f = state.all.find((x) => x.tmdb_id === +b.dataset.dl);
      const o = f && dlOffer(f);
      if (!o) return;
      b.disabled = true;
      b.textContent = '⏳ Wird übergeben …';
      fetch(DS + 'download', { method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ title: f.title, year: f.year, url: dlUrl(o) }) })
        .then((r) => r.json()).then(refresh)
        .catch(() => { b.textContent = '⚠ Downloadstation nicht erreichbar'; });
    });
    // Filter „nicht in Jellyfin“ (erscheint erst, wenn der Jellyfin-Bestand geladen ist)
    var notLibBtn = document.createElement('button');
    notLibBtn.type = 'button';
    notLibBtn.hidden = true;
    notLibBtn.setAttribute('aria-pressed', 'false');
    notLibBtn.title = 'Nur Filme, die noch nicht in Jellyfin liegen (nur lokal)';
    notLibBtn.textContent = '📥 nicht in Jellyfin';
    notLibBtn.addEventListener('click', () => {
      state.notLib = !state.notLib;
      notLibBtn.classList.toggle('is-active', state.notLib);
      notLibBtn.setAttribute('aria-pressed', state.notLib);
      applyFilters(currentId());
    });
    state.refreshLib = refresh;
  }

  // ── Steuerung ──────────────────────────────────────────────────────────────
  // Detail-Overlay (mobil) schliessen: auch den #-Anker der Detailansicht aus der URL nehmen
  function closePanel() {
    if (!document.body.classList.contains('panel-open')) return;
    document.body.classList.remove('panel-open');
    if (location.hash) history.replaceState(null, '', location.pathname + location.search);
  }
  $('.panel-close').addEventListener('click', () => closePanel());
  document.addEventListener('keydown', (e) => {
    if (e.target.closest('input, textarea')) return;
    if (e.key === 'Escape') closePanel();
    const step = { ArrowDown: 1, ArrowRight: 1, ArrowUp: -1, ArrowLeft: -1 }[e.key];
    if (step && (e.target === document.body || e.target.closest('.film-list'))) {
      e.preventDefault();
      select(state.current + step);
      if (e.target.closest('.film-list')) list.children[state.current]?.focus({ preventScroll: true });
    }
  });

  // Filter
  const currentId = () => state.films[state.current]?.tmdb_id;
  const ovBtn = $('[data-ov]');
  const search = $('.search input');
  if (LOCAL) { ovBtn.after(notLibBtn); state.refreshLib(); }
  // Filter als URL-Parameter (teilbar, Lesezeichen): nur was vom Standard abweicht.
  //   ?imdb=7  &sortierung=wertung|neu|ablauf  &sender=ZDF,ARTE  &genre=Drama,Komödie
  //   &land=FR,IT  &fsk=12  &ov=1  &suche=…   (#film=<tmdb-id> bleibt wie gehabt im Hash)
  const SORT_PARAM = { rating: 'wertung', new: 'neu', expiring: 'ablauf' };
  const DEFAULTS = { min: 0, sort: 'new' };
  const syncUrl = () => {
    const u = new URL(location.href);
    const set = (k, v) => (v ? u.searchParams.set(k, v) : u.searchParams.delete(k));
    set('imdb', state.min !== DEFAULTS.min ? String(state.min).replace('.', ',') : '');
    set('sortierung', state.sort !== DEFAULTS.sort ? SORT_PARAM[state.sort] : '');
    set('sender', [...state.channels].join(','));
    set('genre', [...state.genres].join(','));
    set('fsk', state.fsk != null ? String(state.fsk) : '');
    set('ov', state.ov ? '1' : '');
    set('land', [...state.countries].join(','));
    set('suche', state.q.trim());
    if (u.href !== location.href) history.replaceState(null, '', u);
  };
  // beim Laden: Parameter → state + Knöpfe (Chips werden danach aus den Sets gerendert)
  const readUrl = () => {
    const p = new URLSearchParams(location.search);
    const list = (k) => (p.get(k) || '').split(',').map((v) => v.trim()).filter(Boolean);
    const known = (vals, all) => vals.map((v) => all.find((a) => a.toLowerCase() === v.toLowerCase())).filter(Boolean);
    const minBtn = [...document.querySelectorAll('[data-min]')]
      .find((b) => parseFloat(b.dataset.min) === parseFloat((p.get('imdb') || '').replace(',', '.')));
    if (minBtn) state.min = parseFloat(minBtn.dataset.min);
    const sort = Object.keys(SORT_PARAM).find((k) => SORT_PARAM[k] === (p.get('sortierung') || '').toLowerCase());
    if (sort) state.sort = sort;
    const channels = [...new Set(state.all.flatMap((f) => f.offers.map((o) => chName(o.channel))))];
    const genres = [...new Set(state.all.flatMap((f) => f.genres || []))];
    known(list('sender'), channels).forEach((v) => state.channels.add(v));
    known(list('genre'), genres).forEach((v) => state.genres.add(v));
    const fsk = p.get('fsk');
    state.fsk = fsk !== null && [0, 6, 12, 16].includes(+fsk) && fsk !== '' ? +fsk : null;
    document.querySelectorAll('[data-fsk]').forEach((x) => x.classList.toggle('is-active', x.dataset.fsk === (state.fsk == null ? '' : String(state.fsk))));
    state.ov = p.get('ov') === '1';
    const lands = [...new Set(state.all.flatMap((f) => f.countries || []))];
    known(list('land'), lands).forEach((v) => state.countries.add(v));
    state.q = search.value = p.get('suche') || '';
    document.querySelectorAll('[data-min]').forEach((x) => x.classList.toggle('is-active', parseFloat(x.dataset.min) === state.min));
    document.querySelectorAll('[data-sort]').forEach((x) => x.classList.toggle('is-active', x.dataset.sort === state.sort));
    [[ovBtn, state.ov]].forEach(([b, on]) => { b.classList.toggle('is-active', on); b.setAttribute('aria-pressed', on); });
  };
  let searchTimer;
  search.addEventListener('input', () => {
    state.q = search.value;
    applyFilters(currentId());
    // Suchbegriff an Matomo (Site Search), erst wenn das Tippen pausiert
    clearTimeout(searchTimer);
    const q = state.q.trim();
    if (q.length >= 2) searchTimer = setTimeout(() => {
      window._paq?.push(['trackSiteSearch', q, false, state.films.length]);
    }, 1500);
  });
  search.addEventListener('keydown', (e) => {
    if (e.key === 'Enter' && state.films.length) {      // Enter: ersten Treffer öffnen
      e.preventDefault();
      select(0, { open: true });
      list.children[0]?.focus({ preventScroll: true });
    } else if (e.key === 'Escape' && search.value) {
      search.value = '';
      search.dispatchEvent(new Event('input'));
    }
  });
  ovBtn.addEventListener('click', () => {
    state.ov = !state.ov;
    ovBtn.classList.toggle('is-active', state.ov);
    ovBtn.setAttribute('aria-pressed', state.ov);
    applyFilters(currentId());
  });
  document.querySelectorAll('[data-min]').forEach((b) => b.addEventListener('click', () => {
    document.querySelectorAll('[data-min]').forEach((x) => x.classList.toggle('is-active', x === b));
    state.min = parseFloat(b.dataset.min);
    applyFilters(currentId());
  }));
  document.querySelectorAll('[data-fsk]').forEach((b) => b.addEventListener('click', () => {
    document.querySelectorAll('[data-fsk]').forEach((x) => x.classList.toggle('is-active', x === b));
    state.fsk = b.dataset.fsk === '' ? null : +b.dataset.fsk;
    applyFilters(currentId());
  }));
  document.querySelectorAll('[data-sort]').forEach((b) => b.addEventListener('click', () => {
    document.querySelectorAll('[data-sort]').forEach((x) => x.classList.toggle('is-active', x === b));
    state.sort = b.dataset.sort;
    applyFilters();
  }));

  // Auswahl-Chips (Sender, Genres): „alle“ oder gezielt einzelne anwählen (Mehrfachauswahl)
  function renderChips(box, label, set, valuesOf, labelOf = (v) => v) {
    const counts = {};
    state.all.forEach((f) => new Set(valuesOf(f)).forEach((v) => { counts[v] = (counts[v] || 0) + 1; }));
    box.innerHTML = `<span class="filter-label">${label}</span>`;
    const allBtn = document.createElement('button');
    allBtn.type = 'button';
    allBtn.textContent = 'alle';
    box.appendChild(allBtn);
    const btns = Object.keys(counts).sort((a, b) => counts[b] - counts[a] || a.localeCompare(b, 'de')).map((v) => {
      const b = document.createElement('button');
      b.type = 'button';
      b.dataset.value = v;
      b.innerHTML = `${esc(labelOf(v))}<small>${counts[v]}</small>`;
      box.appendChild(b);
      return b;
    });
    box._counts = (c) => btns.forEach((b) => {
      const n = c[b.dataset.value] || 0;
      b.querySelector('small').textContent = n;
      b.classList.toggle('is-empty', !n);
    });
    const sync = () => {
      allBtn.classList.toggle('is-active', !set.size);
      btns.forEach((b) => b.classList.toggle('is-active', set.has(b.dataset.value)));
    };
    allBtn.addEventListener('click', () => { set.clear(); sync(); applyFilters(currentId()); });
    btns.forEach((b) => b.addEventListener('click', () => {
      const v = b.dataset.value;
      set.has(v) ? set.delete(v) : set.add(v);
      sync();
      applyFilters(currentId());
    }));
    sync();
  }

  // lokal immer den Live-Datenstand zeigen (kein git pull nötig); ?lokal=1 nimmt die lokale Datei,
  // und ist die Live-Seite nicht erreichbar, fällt es ebenfalls auf die lokale zurück
  const LIVE_DATA = 'https://mediathekkino.de/data/films.json';
  const loadData = () => LOCAL && !new URLSearchParams(location.search).has('lokal')
    ? fetch(LIVE_DATA, { cache: 'no-cache' }).then((r) => r.ok ? r : Promise.reject())
      .catch(() => fetch('data/films.json', { cache: 'no-cache' }))
    : fetch('data/films.json', { cache: 'no-cache' });
  let dataSrc = '';
  loadData()
    .then((r) => { if (LOCAL) dataSrc = r.url === LIVE_DATA ? ' · Live-Daten' : ' · lokale Daten'; return r.json(); })
    .then((data) => {
      state.all = data.films;
      const gen = new Date(data.generated);
      $('.stand').textContent = `Stand: ${gen.toLocaleDateString('de-DE')} ${gen.toLocaleTimeString('de-DE', { hour: '2-digit', minute: '2-digit' })} · ${data.count} Filme mit Wertung${dataSrc}`;
      // FSK-Filter erst zeigen, wenn die Daten Freigaben enthalten
      $('.filter-fsk').hidden = !state.all.some((f) => f.fsk != null);
      readUrl();
      renderChips($('.filter-channels'), 'Sender', state.channels, (f) => f.offers.map((o) => chName(o.channel)));
      renderChips($('.filter-genres'), 'Genre', state.genres, (f) => f.genres || []);
      renderChips($('.filter-countries'), 'Land', state.countries, (f) => f.countries || [], landName);
      const m = location.hash.match(/film=(\d+)/);
      const wanted = m ? +m[1] : null;
      if (wanted && !state.all.some((f) => f.tmdb_id === wanted && score(f) >= state.min)) {
        state.min = 0;
        document.querySelectorAll('[data-min]').forEach((x) => x.classList.toggle('is-active', x.dataset.min === '0'));
      }
      applyFilters(wanted);
      if (wanted) {
        list.children[state.current]?.scrollIntoView({ block: 'center' });
        if (mobile()) document.body.classList.add('panel-open');
      }
    })
    .catch(() => { detail.innerHTML = '<p class="empty">Daten konnten nicht geladen werden.</p>'; });
})();
