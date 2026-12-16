// Mediathek-Kino – Serien: Liste + Detailspalte über data/series.json
(function () {
  const IMG = 'https://image.tmdb.org/t/p/';
  const CHANNEL_NAMES = { 'ARTE.DE': 'ARTE', '3Sat': '3sat', 'ZDF-tivi': 'ZDFtivi' };
  const chName = (c) => CHANNEL_NAMES[c] || c;
  const fmtNum = (n) => n >= 1000 ? Math.round(n / 1000) + 'k' : String(n);
  const fmtRating = (r) => r == null ? '–' : r.toFixed(1).replace('.', ',');
  const fmtDay = (ts) => new Date(ts * 1000).toLocaleDateString('de-DE', { day: '2-digit', month: '2-digit', year: 'numeric' });
  const SOON = 7 * 86400;
  const FRESH = 14 * 86400;
  const fmtDate = (ts) => new Date(ts * 1000).toLocaleDateString('de-DE', { day: 'numeric', month: 'short', year: 'numeric' });
  const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const NOW = Date.now() / 1000;
  const mobile = () => window.matchMedia('(max-width: 900px)').matches;
  const $ = (s) => document.querySelector(s);
  const cover = $('.cover');
  const detail = $('.detail');
  const list = $('.film-list');
  const backdrop = $('.backdrop-img');

  const state = { all: [], items: [], current: 0, min: 0, sort: 'new', channels: new Set(), genres: new Set(), countries: new Set(), q: '', ivo: false };
  const score = (s) => s.imdb_rating ?? (s.tmdb_rating - 0.3);

  // Folgen bei den gewählten Sendern
  const visibleEps = (s) => s.episodes
    .map((e) => ({ ...e, offers: e.offers.filter((o) => !state.channels.size || state.channels.has(chName(o.channel))) }))
    .filter((e) => e.offers.length);
  // frühestes Ablaufdatum der sichtbaren Folgen (wann die nächste Folge verschwindet)
  const nextExpiry = (eps) => Math.min(...eps.flatMap((e) => e.offers.map((o) => o.until || 9e9)));
  // „neu“: jüngste Folge, die schon in der Mediathek steht (künftige TV-Termine zählen nicht)
  const latest = (s) => Math.max(0, ...s.episodes.flatMap((e) => e.offers.map((o) => (o.since && o.since <= NOW ? o.since : 0))));
  const years = (s) => s.year ? (s.year_end && s.year_end !== s.year ? `${s.year}–${s.year_end}` : s.year_end ? String(s.year) : `seit ${s.year}`) : '';
  // Spezialfilter „Nix Deutsches (für Ivo)“: ohne deutschsprachige Produktionen (auch Koproduktionen)
  const DACH = new Set(['DE', 'AT', 'CH']);
  // Produktionsland: ISO-Code → deutscher Name
  const LAND = (() => { try { return new Intl.DisplayNames(['de'], { type: 'region' }); } catch { return null; } })();
  const landName = (c) => { try { return LAND?.of(c) || c; } catch { return c; } };
  // Staffel komplett in der Mediathek: alle Folgen 1…n laut TMDB online (bei allen Sendern, nicht nur
  // den gewählten – „komplett“ beschreibt die Staffel, nicht die Filterauswahl)
  const seasonComplete = (s, k) => {
    const n = k && ((s.season_dates || {})[k] || {}).episodes;
    if (!n) return false;
    const have = new Set(s.episodes.filter((e) => e.s === k && e.offers.some((o) => !(o.until && o.until < NOW))).map((e) => e.e));
    for (let i = 1; i <= n; i++) if (!have.has(i)) return false;
    return true;
  };
  const epLabel = (e) => (e.s ? `S${e.s} ` : '') + `F${e.e}`;

  const fold = (x) => (x || '').normalize('NFD').replace(/[̀-ͯ]/g, '').toLowerCase().replace(/ß/g, 'ss').replace(/[^a-z0-9]+/g, ' ').trim();
  const words = () => fold(state.q).split(' ').filter(Boolean);
  const hit = (s, ws) => {
    s._s ??= ' ' + fold([s.title, s.original_title, ...(s.directors || []), ...(s.cast || [])].filter(Boolean).join(' '));
    return ws.every((w) => s._s.includes(' ' + w) || (w.length > 2 && s._s.includes(w)));
  };

  function applyFilters(keepId) {
    const n = state.channels.size + state.genres.size + state.countries.size + (state.ivo ? 1 : 0);
    $('.more-count').textContent = n ? `${n} aktiv` : '';
    const ws = words();
    const items = state.all.filter((s) => (ws.length ? hit(s, ws) : score(s) >= state.min) &&
      (!state.genres.size || (s.genres || []).some((g) => state.genres.has(g))) &&
      (!state.countries.size || (s.countries || []).some((c) => state.countries.has(c))) &&
      (!state.ivo || !(s.countries || []).some((c) => DACH.has(c))) &&
      visibleEps(s).length);
    if (state.sort === 'expiring') items.sort((a, b) => nextExpiry(visibleEps(a)) - nextExpiry(visibleEps(b)));
    else if (state.sort === 'new') items.sort((a, b) => latest(b) - latest(a));
    else if (state.sort === 'episodes') items.sort((a, b) => visibleEps(b).length - visibleEps(a).length);
    else items.sort((a, b) => score(b) - score(a) || b.imdb_votes - a.imdb_votes);
    state.items = items;
    const idx = keepId ? items.findIndex((s) => s.tmdb_id === keepId) : -1;
    renderList();
    select(idx >= 0 ? idx : 0, { hash: false });
  }

  function renderList() {
    const n = state.items.length;
    $('.list-count').textContent = n === 1 ? '1 Serie' : `${n} Serien`;
    list.replaceChildren(...state.items.map((s, i) => {
      const li = document.createElement('li');
      li.dataset.i = i;
      li.tabIndex = 0;
      const eps = visibleEps(s);
      const channels = [...new Set(eps.flatMap((e) => e.offers.map((o) => chName(o.channel))))].join(', ');
      const meta = [years(s), (s.genres || []).slice(0, 2).join(', ')].filter(Boolean).join(' · ');
      li.innerHTML = `
        <span class="l-rating">${s.imdb_rating != null ? fmtRating(s.imdb_rating) : `<small>TMDB</small>${fmtRating(s.tmdb_rating)}`}${s.imdb_votes ? `<small>${fmtNum(s.imdb_votes)}</small>` : ''}</span>
        ${s.poster ? `<img src="${IMG}w92${esc(s.poster)}" alt="" loading="lazy">` : '<span class="l-noimg"></span>'}
        <span class="l-title"><b>${esc(s.title)}</b><span>${esc(meta)}${(() => {
          const comp = Object.keys(s.season_dates || {}).map(Number).filter((k) => seasonComplete(s, k));
          return comp.length ? ` <small class="season-complete-hint">✓ ${comp.length === 1 ? `Staffel ${comp[0]}` : `${comp.length} Staffeln`} komplett</small>` : '';
        })()}</span></span>
        <span class="l-channel">${esc(channels)}<small>${eps.length === 1 ? '1 Folge' : eps.length + ' Folgen'}</small>${(() => {
          const u = nextExpiry(eps);
          return u < 9e9 ? `<small class="${u - NOW < SOON ? 'soon' : ''}" title="Dann läuft die erste der Folgen ab">${u - NOW < SOON ? '⏰ ' : ''}erste bis ${fmtDay(u)}</small>` : '';
        })()}</span>`;
      li.addEventListener('click', () => select(i, { open: true }));
      li.addEventListener('keydown', (e) => { if (e.key === 'Enter') select(i, { open: true }); });
      return li;
    }));
  }

  function select(i, { hash = true, open = false } = {}) {
    if (!state.items.length) {
      cover.replaceChildren();
      detail.innerHTML = '<p class="empty">Keine Serien für diese Auswahl.</p>';
      backdrop.style.backgroundImage = '';
      return;
    }
    state.current = Math.max(0, Math.min(state.items.length - 1, i));
    renderDetail(state.items[state.current]);
    list.querySelectorAll('li.is-current').forEach((li) => li.classList.remove('is-current'));
    const li = list.children[state.current];
    if (li) {
      li.classList.add('is-current');
      if (!mobile()) li.scrollIntoView({ block: 'nearest', behavior: 'smooth' });
    }
    if (open && mobile()) document.body.classList.add('panel-open');
    if (hash) history.replaceState(null, '', '#serie=' + state.items[state.current].tmdb_id);
  }

  function epUntil(e) {
    const u = Math.min(...e.offers.map((o) => o.until || 9e9));
    if (u >= 9e9) return '<span class="ep-until"></span>';
    const soon = u - NOW < SOON;
    return `<span class="ep-until${soon ? ' soon' : ''}">${soon ? '⏰ ' : ''}bis ${fmtDay(u).slice(0, 6)}</span>`;
  }

  // Erstausstrahlung der Staffel laut TMDB (Monat + Jahr, volles Datum im Tooltip)
  function seasonDate(s, k) {
    const d = k && (s.season_dates || {})[k];
    if (!d || !d.date) return '';
    const dt = new Date(d.date + 'T12:00:00');
    const label = dt.toLocaleDateString('de-DE', { month: 'short', year: 'numeric' });
    return ` <span class="season-date" title="Erstausstrahlung laut TMDB: ${dt.toLocaleDateString('de-DE')}${d.episodes ? ', ' + d.episodes + ' Folgen' : ''}">· ${esc(label)}</span>`;
  }

  function credits(dirs, cast, label) {
    const link = (n) => `<button type="button" class="link-btn credit" data-q="${esc(n)}" title="Nach ${esc(n)} suchen">${esc(n)}</button>`;
    const parts = [];
    if (dirs && dirs.length) parts.push(`${label}: ${dirs.map(link).join(', ')}`);
    if (cast && cast.length) parts.push(`Mit ${cast.map(link).join(', ')}`);
    return parts.length ? `<p class="credits">${parts.join(' · ')}</p>` : '';
  }
  const LANGS = { en: 'englisch', fr: 'französisch', it: 'italienisch', es: 'spanisch', da: 'dänisch', sv: 'schwedisch', no: 'norwegisch', nl: 'niederländisch', ja: 'japanisch', ko: 'koreanisch' };
  // YouTube erst nach Klick (Zwei-Klick-Lösung), Vorschaubild = TMDB-Szenenbild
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

  function renderDetail(s) {
    const seasons = s.seasons ? (s.seasons === 1 ? '1 Staffel' : `${s.seasons} Staffeln`) : '';
    const meta = [years(s), seasons, (s.genres || []).slice(0, 3).join(', '), (s.countries || []).join('/')].filter(Boolean).join(' · ');
    const ratings = [];
    if (s.imdb_rating != null) ratings.push(`<a class="rating imdb" href="https://www.imdb.com/title/${esc(s.imdb_id)}/" target="_blank" rel="noopener" title="Wertung der ganzen Serie">IMDb <b>${fmtRating(s.imdb_rating)}</b> <small>${fmtNum(s.imdb_votes)}</small></a>`);
    ratings.push(`<a class="rating" href="https://www.themoviedb.org/tv/${s.tmdb_id}" target="_blank" rel="noopener">TMDB <b>${fmtRating(s.tmdb_rating)}</b> <small>${fmtNum(s.tmdb_votes)}</small></a>`);
    const eps = visibleEps(s);
    // nach Staffel gruppieren – aktuelle (höchste) Staffel oben und aufgeklappt, ältere darunter zu;
    // Folgen ohne Staffelangabe ans Ende
    const bySeason = new Map();
    eps.forEach((e) => { const k = e.s || 0; bySeason.has(k) || bySeason.set(k, []); bySeason.get(k).push(e); });
    const seasonKeys = [...bySeason.keys()].sort((a, b) => (b || -1) - (a || -1));
    // „neu“: in den letzten 14 Tagen in die Mediathek gekommen; Termin in der Zukunft = vorab online
    const epSince = (e) => Math.max(...e.offers.map((o) => o.since || 0));
    const justOnline = (e) => { const t = epSince(e); return t && t <= NOW && NOW - t < FRESH; };
    // Staffel lief erstmals vor über einem Jahr → neu eingestellte Folgen sind Wiederholungen
    // (z. B. ONE zeigt „Poirot“ quer durch alle Staffeln). Ohne TMDB-Datum: Serie selbst neu?
    const oldSeason = (k) => {
      const d = k && (s.season_dates || {})[k];
      if (d && d.date) return NOW - new Date(d.date + 'T12:00:00') / 1000 > 365 * 86400;
      return !!(s.year && s.year < new Date().getFullYear() - 1);
    };
    const isNew = (e) => justOnline(e) && !oldSeason(e.s);
    const isBack = (e) => justOnline(e) && oldSeason(e.s);
    const badge = (e) => {
      const t = epSince(e);
      if (t > NOW) return `<span class="ep-badge" title="Schon online, im TV am ${fmtDay(t)}">TV ${fmtDay(t).slice(0, 6)}</span>`;
      if (isNew(e)) return '<span class="ep-badge ep-new">neu</span>';
      return isBack(e) ? `<span class="ep-badge" title="Seit ${fmtDay(epSince(e))} wieder in der Mediathek (Wiederholung)">wieder online</span>` : '';
    };
    const seasonsHtml = seasonKeys.map((k, i) => [k, bySeason.get(k)]).map(([k, es], i) => `
      <details class="season"${i === 0 ? ' open' : ''}>
        <summary>${k ? `Staffel ${k}` : 'Folgen'}${seasonDate(s, k)}${seasonComplete(s, k) ? ' <span class="ep-badge season-complete" title="Alle Folgen dieser Staffel sind in der Mediathek">✓ komplett</span>' : ''} <small>${es.length} ${es.length === 1 ? 'Folge' : 'Folgen'} online${es.some(isNew) ? ' · <b class="ep-new-text">mit neuen Folgen</b>' : es.some(isBack) ? ' · wieder online' : ''}</small></summary>
        <ol class="episodes">${es.map((e) => `
          <li><span class="ep-no">${esc(epLabel(e))}</span><span class="ep-title">${badge(e)}${esc(e.title || '')}</span>
            <span class="ep-links">${e.offers.map((o) => `<a href="${esc(o.url)}" target="_blank" rel="noopener" title="${esc(chName(o.channel))}${o.duration ? ', ' + o.duration + ' min' : ''}${o.since ? ', seit ' + fmtDate(o.since) : ''}${o.until ? ', verfügbar bis ' + fmtDay(o.until) : ''}">▶ ${esc(chName(o.channel))}${o.ov ? ' <small>+OV</small>' : ''}</a>`).join('')}</span>${epUntil(e)}</li>`).join('')}
        </ol>
      </details>`).join('');
    const total = s.episodes_total ? ` von ${s.episodes_total}` : '';
    const original = s.original_title && s.original_title !== s.title ? `<p class="original">${esc(s.original_title)}</p>` : '';
    const pages = (s.pages || []).map((p) => `<a class="offer" href="${esc(p.url)}" target="_blank" rel="noopener">▶ Serie in der ${esc(p.label)}<small>alle Folgen</small></a>`).join('');
    const tr = s.trailer;
    const trailer = tr ? `
      <figure class="trailer">
        <video controls preload="none" playsinline src="${esc(tr.url)}"${s.backdrop ? ` poster="${IMG}w780${esc(s.backdrop)}"` : ''}></video>
        <figcaption>${esc(tr.title)} · ${esc(chName(tr.channel))}</figcaption>
      </figure>` : '';
    detail.innerHTML = `
      <h2>${esc(s.title)}</h2>${original}
      <p class="meta">${esc(meta)}</p>${credits(s.directors, s.cast, 'Idee')}
      <div class="ratings">${ratings.join('')}</div>
      ${s.overview ? `<p class="overview">${esc(s.overview)}</p>` : ''}${trailer || ytTrailer(s.yt_trailer, s.backdrop)}
      ${pages ? `<div class="offers series-pages">${pages}</div>` : ''}
      <p class="ep-count">${eps.length} Folge${eps.length === 1 ? '' : 'n'}${total} in der Mediathek</p>
      <div class="seasons">${seasonsHtml}</div>
      <p class="json-link"><a href="data/serie/${s.tmdb_id}.json" target="_blank" rel="noopener" title="Alle Angaben zu dieser Serie maschinenlesbar, inkl. Folgen und Links zu den Videodateien">{ } Daten als JSON</a></p>`;
    backdrop.style.backgroundImage = s.backdrop ? `url(${IMG}w780${s.backdrop})` : '';
    cover.style.backgroundImage = s.backdrop ? `url(${IMG}w780${s.backdrop})` : '';
    cover.innerHTML = s.poster
      ? `<img src="${IMG}w342${esc(s.poster)}" alt="Plakat ${esc(s.title)}">`
      : `<div class="cover-fallback">${esc(s.title)}</div>`;
  }

  // Steuerung
  const currentId = () => state.items[state.current]?.tmdb_id;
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
    const step = { ArrowDown: 1, ArrowUp: -1 }[e.key];
    if (step && (e.target === document.body || e.target.closest('.film-list'))) {
      e.preventDefault();
      select(state.current + step);
      if (e.target.closest('.film-list')) list.children[state.current]?.focus({ preventScroll: true });
    }
  });
  const search = $('.search input');
  // Ivo-Filter: als ?ivo=1 in der Adresse, damit sich der Link verschicken lässt
  const ivoBtn = $('[data-ivo]');
  const setIvo = (on) => {
    state.ivo = on;
    ivoBtn.classList.toggle('is-active', on);
    ivoBtn.setAttribute('aria-pressed', on);
    const u = new URL(location.href);
    on ? u.searchParams.set('ivo', '1') : u.searchParams.delete('ivo');
    if (u.href !== location.href) history.replaceState(null, '', u);
  };
  setIvo(new URLSearchParams(location.search).get('ivo') === '1');
  if (state.ivo) $('.more-filters').open = true;   // per Link aktiv → Filter sichtbar machen
  ivoBtn.addEventListener('click', () => { setIvo(!state.ivo); applyFilters(currentId()); });
  search.addEventListener('input', () => { state.q = search.value; applyFilters(currentId()); });
  document.querySelectorAll('[data-min]').forEach((b) => b.addEventListener('click', () => {
    document.querySelectorAll('[data-min]').forEach((x) => x.classList.toggle('is-active', x === b));
    state.min = parseFloat(b.dataset.min);
    applyFilters(currentId());
  }));
  document.querySelectorAll('[data-sort]').forEach((b) => b.addEventListener('click', () => {
    document.querySelectorAll('[data-sort]').forEach((x) => x.classList.toggle('is-active', x === b));
    state.sort = b.dataset.sort;
    applyFilters();
  }));

  function renderChips(box, label, set, valuesOf, labelOf = (v) => v) {
    const counts = {};
    state.all.forEach((s) => new Set(valuesOf(s)).forEach((v) => { counts[v] = (counts[v] || 0) + 1; }));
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
    const sync = () => {
      allBtn.classList.toggle('is-active', !set.size);
      btns.forEach((b) => b.classList.toggle('is-active', set.has(b.dataset.value)));
    };
    allBtn.addEventListener('click', () => { set.clear(); sync(); applyFilters(currentId()); });
    btns.forEach((b) => b.addEventListener('click', () => {
      set.has(b.dataset.value) ? set.delete(b.dataset.value) : set.add(b.dataset.value);
      sync();
      applyFilters(currentId());
    }));
    sync();
  }

  fetch('data/series.json', { cache: 'no-cache' })
    .then((r) => r.json())
    .then((data) => {
      state.all = data.series;
      const gen = new Date(data.generated);
      $('.stand').textContent = `Stand: ${gen.toLocaleDateString('de-DE')} ${gen.toLocaleTimeString('de-DE', { hour: '2-digit', minute: '2-digit' })} · ${data.count} Serien mit Wertung`;
      renderChips($('.filter-channels'), 'Sender', state.channels, (s) => s.channels.map(chName));
      renderChips($('.filter-genres'), 'Genre', state.genres, (s) => s.genres || []);
      renderChips($('.filter-countries'), 'Land', state.countries, (s) => s.countries || [], landName);
      const m = location.hash.match(/serie=(\d+)/);
      const wanted = m ? +m[1] : null;
      applyFilters(wanted);
      if (wanted) list.children[state.current]?.scrollIntoView({ block: 'center' });
    })
    .catch(() => { detail.innerHTML = '<p class="empty">Daten konnten nicht geladen werden.</p>'; });
})();
