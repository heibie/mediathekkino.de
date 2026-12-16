// Mediathek-Kino – Hörspiele: Liste + Detailspalte über data/hoerspiele.json (Quelle: ARD Sounds)
(function () {
  const SOON = 7 * 86400;
  const FRESH = 14 * 86400;
  const NOW = Date.now() / 1000;
  const fmtDay = (ts) => new Date(ts * 1000).toLocaleDateString('de-DE', { day: '2-digit', month: '2-digit', year: 'numeric' });
  const fmtLen = (m) => m >= 90 ? `${Math.floor(m / 60)} h${m % 60 ? ' ' + (m % 60) + ' min' : ''}` : `${m} min`;
  const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const mobile = () => window.matchMedia('(max-width: 900px)').matches;
  const $ = (s) => document.querySelector(s);
  const cover = $('.cover');
  const detail = $('.detail');
  const list = $('.film-list');
  const backdrop = $('.backdrop-img');
  const state = { all: [], items: [], current: 0, kind: 'hoerspiel', sort: 'new', genres: new Set(), channels: new Set(), q: '' };
  const genreOf = (w) => w.genre || 'Sonstige';
  const img = (w, size) => w.image ? w.image.replace(/w=\d+/, 'w=' + size) : '';
  const unit = (n) => n === 1 ? '1 Folge' : `${n.toLocaleString('de-DE')} Folgen`;
  // „Neue Reihe“ (erstmals aufgetaucht) hat Vorrang vor „Neue Folge(n)“ – beides aus den letzten 14 Tagen
  const badge = (w) => w.new_series ? '<span class="ep-badge ep-new">Neue Reihe</span>'
    : w.new_eps ? `<span class="ep-badge ep-new-ep">${w.new_eps === 1 ? 'Neue Folge' : w.new_eps + ' neue Folgen'}</span>` : '';

  const fold = (x) => (x || '').normalize('NFD').replace(/[̀-ͯ]/g, '').toLowerCase().replace(/ß/g, 'ss').replace(/[^a-z0-9]+/g, ' ').trim();
  const words = () => fold(state.q).split(' ').filter(Boolean);
  const matches = (txt, ws) => ws.every((x) => txt.includes(' ' + x) || (x.length > 2 && txt.includes(x)));
  const hit = (w, ws) => {
    w._s ??= ' ' + fold([w.title, w.series, w.names, w.eps].join(' '));
    return matches(w._s, ws);
  };

  // Facettierte Zähler wie bei den Filmen: jede Chip-Gruppe zählt mit allen anderen aktiven Filtern
  function pass(w, skip, ws) {
    return (ws.length ? hit(w, ws) : true) &&
      (!state.kind || w.kind === state.kind) &&
      (skip === 'genre' || !state.genres.size || state.genres.has(genreOf(w))) &&
      (skip === 'channel' || !state.channels.size || state.channels.has(w.sender));
  }

  function applyFilters(keepId) {
    const n = state.genres.size + state.channels.size;
    $('.more-count').textContent = n ? `${n} aktiv` : '';
    const ws = words();
    const items = state.all.filter((w) => pass(w, null, ws));
    if (state.sort === 'expiring') items.sort((a, b) => (a.until || 9e9) - (b.until || 9e9));
    else if (state.sort === 'episodes') items.sort((a, b) => b.n_parts - a.n_parts);
    else if (state.sort === 'az') items.sort((a, b) => a.title.localeCompare(b.title, 'de'));
    else items.sort((a, b) => (b.since || 0) - (a.since || 0));
    state.items = items;
    for (const [sel, skip, val] of [['.filter-genres', 'genre', genreOf], ['.filter-channels', 'channel', (w) => w.sender]]) {
      const c = {};
      state.all.forEach((w) => { if (pass(w, skip, ws)) c[val(w)] = (c[val(w)] || 0) + 1; });
      $(sel)._counts?.(c);
    }
    const idx = keepId ? items.findIndex((w) => w.id === keepId) : -1;
    renderList();
    select(idx >= 0 ? idx : 0, { hash: false });
  }

  function renderList() {
    const n = state.items.length;
    $('.list-count').textContent = n === 1 ? '1 Titel' : `${n.toLocaleString('de-DE')} Titel`;
    // Viele Einträge: in Blöcken rendern, damit die Seite sofort reagiert
    list.replaceChildren();
    const chunk = (from) => {
      const frag = document.createDocumentFragment();
      state.items.slice(from, from + 200).forEach((w, k) => frag.appendChild(row(w, from + k)));
      list.appendChild(frag);
      if (from + 200 < state.items.length) requestAnimationFrame(() => chunk(from + 200));
      else if (state.items[state.current]) list.children[state.current]?.classList.add('is-current');
    };
    chunk(0);
  }

  function row(w, i) {
    const li = document.createElement('li');
    li.dataset.i = i;
    li.tabIndex = 0;
    const ws = words();
    // Suche trifft Folgen: die Zahl der passenden Folgen zeigen
    const hits = ws.length && !matches(' ' + fold([w.title, w.series, w.names].join(' ')), ws)
      ? w.eps.split(' | ').filter((t) => matches(' ' + fold(t), ws)).length : 0;
    const meta = [w.von, unit(w.n_parts), hits && `${hits} passende ${hits === 1 ? 'Folge' : 'Folgen'}`].filter(Boolean).join(' · ');
    li.className = 'no-rating';
    li.innerHTML = `
      ${w.image ? `<img src="${esc(img(w, 92))}" alt="" loading="lazy" class="square">` : '<span class="l-noimg"></span>'}
      <span class="l-title"><b>${badge(w)}${esc(w.title)}</b><span>${esc(meta)}</span></span>
      <span class="l-channel">${esc(w.sender)}<small>${esc(genreOf(w))}</small>${w.until ? `<small class="${w.until - NOW < SOON ? 'soon' : ''}">${w.until - NOW < SOON ? '⏰ ' : ''}bis ${fmtDay(w.until)}</small>` : ''}</span>`;
    li.addEventListener('click', () => select(i, { open: true }));
    li.addEventListener('keydown', (e) => { if (e.key === 'Enter') select(i, { open: true }); });
    return li;
  }

  function select(i, { hash = true, open = false } = {}) {
    if (!state.items.length) {
      cover.replaceChildren();
      detail.innerHTML = '<p class="empty">Keine Hörspiele für diese Auswahl.</p>';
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
    if (hash) history.replaceState(null, '', '#reihe=' + state.items[state.current].id);
  }

  const ROLES = [['von', 'Von'], ['bearbeitung', 'Bearbeitung'], ['regie', 'Regie'], ['mit', 'Mit'], ['musik', 'Musik'], ['uebersetzung', 'Übersetzung']];
  function credits(c) {
    const link = (n) => `<button type="button" class="link-btn credit" data-q="${esc(n)}" title="Nach ${esc(n)} suchen">${esc(n)}</button>`;
    const rows = ROLES.filter(([k]) => c[k] && c[k].length).map(([k, l]) => `<span><b>${l}</b> ${c[k].map(link).join(', ')}</span>`);
    return rows.length ? `<p class="credits hs-credits">${rows.join('')}</p>` : '';
  }

  // Details pro Titel liegen in data/hoerspiel/<id>.json (zugleich das maschinenlesbare JSON)
  const cache = new Map();
  const loadDetail = (id) => cache.get(id) || cache.set(id, fetch(`data/hoerspiel/${encodeURIComponent(id)}.json`).then((r) => r.json())).get(id);

  function renderDetail(w) {
    const meta = [{ hoerbuch: 'Hörbuch/Lesung', kinder: 'Für Kinder' }[w.kind] || 'Hörspiel', genreOf(w) !== 'Sonstige' && genreOf(w),
      unit(w.n_parts)].filter(Boolean).join(' · ');
    detail.innerHTML = `
      <h2>${esc(w.title)}</h2>${badge(w) ? `<p class="hs-badges">${badge(w)}</p>` : ''}
      <p class="original">${esc(w.series)} · ${esc(w.sender)}</p>
      <p class="meta">${esc(meta)}</p>
      <div class="hs-body"><p class="empty">Lädt …</p></div>`;
    const big = img(w, 600);
    backdrop.style.backgroundImage = big ? `url(${big})` : '';
    cover.style.backgroundImage = big ? `url(${big})` : '';
    cover.classList.add('square');
    cover.innerHTML = big ? `<img src="${esc(img(w, 400))}" alt="">` : `<div class="cover-fallback">${esc(w.title)}</div>`;
    loadDetail(w.id).then((d) => {
      if (state.items[state.current]?.id !== w.id) return;
      const body = detail.querySelector('.hs-body');
      body.innerHTML = `${credits(d.credits)}
        ${d.text ? `<p class="overview hs-text">${esc(d.text)}</p>` : ''}
        ${reihe(d)}
        ${d.dra ? `<p class="json-link"><a href="${esc(d.dra)}" target="_blank" rel="noopener">ARD Hörspieldatenbank: Besetzung &amp; Hintergründe</a></p>` : ''}
        <p class="json-link"><a href="data/hoerspiel/${esc(encodeURIComponent(w.id))}.json" target="_blank" rel="noopener" title="Alle Angaben maschinenlesbar, inkl. Links zu den MP3-Dateien">{ } Daten als JSON</a></p>`;
    }).catch(() => { detail.querySelector('.hs-body').innerHTML = '<p class="empty">Details konnten nicht geladen werden.</p>'; });
  }

  const note = (x) => [x.duration && fmtLen(x.duration), x.until && `bis ${fmtDay(x.until)}`].filter(Boolean).join(' · ');
  const fileRow = (x) => x.mp3 ? `<div class="files"><span>⬇ Datei:</span><a href="${esc(x.mp3)}" download>MP3</a></div>` : '';

  // Reihe: prominenter Link auf die Reihenseite, darunter die Folgen (nach Staffel, neueste Staffel offen)
  function reihe(d) {
    const by = new Map();
    d.parts.forEach((e) => { const k = e.season || 0; by.has(k) || by.set(k, []); by.get(k).push(e); });
    const keys = [...by.keys()].sort((a, b) => (b || -1) - (a || -1));
    const rows = (es) => es.map((e) => {
      const soon = e.until && e.until - NOW < SOON;
      const info = [e.n && (e.season ? `S${e.season} F${e.n}` : `Folge ${e.n}`), e.duration && fmtLen(e.duration),
        e.until && `<span class="${soon ? 'soon' : ''}">${soon ? '⏰ ' : ''}bis ${fmtDay(e.until)}</span>`].filter(Boolean);
      const links = [e.page && `<a href="${esc(e.page)}" target="_blank" rel="noopener">▶ ARD Sounds</a>`,
        e.mp3 && `<a class="ep-file" href="${esc(e.mp3)}" download title="MP3-Datei">⬇ MP3</a>`].filter(Boolean);
      return `
      <li${e.image ? ' class="has-img"' : ''}>${e.image ? `<img class="hs-ep-img" src="${esc(e.image)}" alt="" loading="lazy">` : ''}<span class="hs-ep-title">${e.since && e.since <= NOW && NOW - e.since < FRESH ? '<span class="ep-badge ep-new-ep">Neue Folge</span>' : ''}${esc(e.title)}</span>
        <span class="hs-ep-meta">${[...info, ...links].join('<span class="dot">·</span>')}</span></li>`;
    }).join('');
    // Suchtreffer in den Folgen oben zeigen
    const ws = words();
    const hits = ws.length ? d.parts.filter((e) => matches(' ' + fold(e.title), ws)) : [];
    const hitBox = hits.length && hits.length < d.parts.length ? `
      <details class="season hs-hits" open>
        <summary>Treffer für „${esc(state.q)}“ <small>${unit(hits.length)}</small></summary>
        <ol class="episodes hs-eps">${rows(hits)}</ol>
      </details>` : '';
    const seasons = keys.map((k, i) => `
      <details class="season"${i === 0 && !hitBox ? ' open' : ''}>
        <summary>${k ? `Staffel ${k}` : 'Folgen'} <small>${by.get(k).length} ${by.get(k).length === 1 ? 'Folge' : 'Folgen'} online</small></summary>
        <ol class="episodes hs-eps">${rows(by.get(k))}</ol>
      </details>`).join('');
    return `${d.series_page ? `<div class="offers"><a class="offer" href="${esc(d.series_page)}" target="_blank" rel="noopener">▶ Reihe bei ARD Sounds<small>${unit(d.parts.length)}</small></a></div>` : ''}
      <div class="seasons">${hitBox}${seasons}</div>`;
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
  });

  // Steuerung
  const currentId = () => state.items[state.current]?.id;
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
  search.addEventListener('input', () => { state.q = search.value; applyFilters(currentId()); });
  const group = (attr, key) => document.querySelectorAll(`[data-${attr}]`).forEach((b) => b.addEventListener('click', () => {
    document.querySelectorAll(`[data-${attr}]`).forEach((x) => x.classList.toggle('is-active', x === b));
    state[key] = b.dataset[attr];
    applyFilters(key === 'sort' ? null : currentId());
  }));
  group('kind', 'kind');
  group('sort', 'sort');

  function renderChips(box, label, set, valueOf, labelOf = (v) => v) {
    const counts = {};
    state.all.forEach((w) => { const v = valueOf(w); counts[v] = (counts[v] || 0) + 1; });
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
      set.has(b.dataset.value) ? set.delete(b.dataset.value) : set.add(b.dataset.value);
      sync();
      applyFilters(currentId());
    }));
    sync();
  }

  fetch('data/hoerspiele.json', { cache: 'no-cache' })
    .then((r) => r.json())
    .then((data) => {
      state.all = data.works;
      const gen = new Date(data.generated);
      $('.stand').textContent = `Stand: ${gen.toLocaleDateString('de-DE')} ${gen.toLocaleTimeString('de-DE', { hour: '2-digit', minute: '2-digit' })} · ${data.count.toLocaleString('de-DE')} Titel`;
      renderChips($('.filter-genres'), 'Genre', state.genres, genreOf);
      renderChips($('.filter-channels'), 'Sender', state.channels, (w) => w.sender);
      const m = location.hash.match(/(?:hoerspiel|reihe)=([\w-]+)/);
      const wanted = m ? m[1] : null;
      if (wanted) {   // Deep-Link auf ein Hörbuch: Art-Filter passend setzen
        const w = state.all.find((x) => x.id === wanted);
        if (w && w.kind !== state.kind) document.querySelector(`[data-kind="${w.kind}"]`)?.click();
      }
      applyFilters(wanted);
      if (wanted) setTimeout(() => list.children[state.current]?.scrollIntoView({ block: 'center' }), 100);
    })
    .catch(() => { detail.innerHTML = '<p class="empty">Daten konnten nicht geladen werden.</p>'; });
})();
