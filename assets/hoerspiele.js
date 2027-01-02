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
  // ── Nur lokal (MAMP, z. B. https://mediathekkino:444): Abgleich mit dem Hörspielordner auf dem NAS und
  // Download einzelner Folgen, Werke bzw. Staffeln über die Downloadstation (http://127.0.0.1:8420,
  // ~/Sites/downloadstation, Modul hoerspiele.py – dort auch Ablage und MP3-Tags). Live alles aus.
  const LOCAL = !location.hostname.includes('.');
  const DS = 'http://127.0.0.1:8420/api/mediathekkino/';
  const LIVE = 'https://mediathekkino.de/data/';
  const ds = { on: false, list: null, st: {}, queue: {}, busy: {} };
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
      <span class="l-title"><b>${badge(w)}${esc(w.title)}</b><span>${esc(meta)}${dsListMark(w)}</span></span>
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
  const detailUrl = (id) => (LOCAL && !useLocalData ? LIVE : 'data/') + `hoerspiel/${encodeURIComponent(id)}.json`;
  const loadDetail = (id) => cache.get(id) || cache.set(id, fetch(detailUrl(id)).then((r) => r.json())).get(id);

  function renderDetail(w, rerender) {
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
      cur = d;
      const body = detail.querySelector('.hs-body');
      body.innerHTML = `${credits(d.credits)}
        ${d.text ? `<p class="overview hs-text">${esc(d.text)}</p>` : ''}
        ${reihe(d, w)}
        ${d.dra ? `<p class="json-link"><a href="${esc(d.dra)}" target="_blank" rel="noopener">ARD Hörspieldatenbank: Besetzung &amp; Hintergründe</a></p>` : ''}
        <p class="json-link"><a href="data/hoerspiel/${esc(encodeURIComponent(w.id))}.json" target="_blank" rel="noopener" title="Alle Angaben maschinenlesbar, inkl. Links zu den MP3-Dateien">{ } Daten als JSON</a></p>`;
    }).catch(() => { detail.querySelector('.hs-body').innerHTML = '<p class="empty">Details konnten nicht geladen werden.</p>'; });
    if (LOCAL && !rerender) dsLoad(w.id);
  }
  let cur = null;   // Details der gezeigten Reihe

  const note = (x) => [x.duration && fmtLen(x.duration), x.until && `bis ${fmtDay(x.until)}`].filter(Boolean).join(' · ');
  const fileRow = (x) => x.mp3 ? `<div class="files"><span>⬇ Datei:</span><a href="${esc(x.mp3)}" download>MP3</a></div>` : '';

  const castBtn = (d, e) => MKCast.button({ title: e.title, sub: d.title, image: e.image || img(d, 600) || '', videos: [{ label: 'MP3', url: e.mp3 }] });

  // Reihe: prominenter Link auf die Reihenseite, darunter die Folgen (nach Staffel, neueste Staffel offen)
  function reihe(d, w) {
    const by = new Map();
    d.parts.forEach((e) => { const k = e.season || 0; by.has(k) || by.set(k, []); by.get(k).push(e); });
    const keys = [...by.keys()].sort((a, b) => (b || -1) - (a || -1));
    const rows = (es) => es.map((e) => {
      const soon = e.until && e.until - NOW < SOON;
      const info = [e.n && (e.season ? `S${e.season} F${e.n}` : `Folge ${e.n}`), e.duration && fmtLen(e.duration),
        e.until && `<span class="${soon ? 'soon' : ''}">${soon ? '⏰ ' : ''}bis ${fmtDay(e.until)}</span>`].filter(Boolean);
      const links = [e.page && `<a href="${esc(e.page)}" target="_blank" rel="noopener">▶ ARD Sounds</a>`,
        e.mp3 && `<a class="ep-file" href="${esc(e.mp3)}" download title="MP3-Datei">⬇ MP3</a>${castBtn(d, e)}`, ...dsWerkBtn(d, e)].filter(Boolean);
      return `
      <li${e.image ? ' class="has-img"' : ''}>${e.image ? `<img class="hs-ep-img" src="${esc(e.image)}" alt="" loading="lazy">` : ''}<span class="hs-ep-title">${dsCell(d, e)}${e.since && e.since <= NOW && NOW - e.since < FRESH ? '<span class="ep-badge ep-new-ep">Neue Folge</span>' : ''}${esc(e.title)}</span>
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
        <summary>${k ? `Staffel ${k}` : 'Folgen'}${dsSeasonBadge(d, by.get(k))} <small>${by.get(k).length} ${by.get(k).length === 1 ? 'Folge' : 'Folgen'} online</small></summary>
        ${dsSeason(d, k, by.get(k))}<ol class="episodes hs-eps">${rows(by.get(k))}</ol>
      </details>`).join('');
    return `${d.series_page ? `<div class="offers"><a class="offer" href="${esc(d.series_page)}" target="_blank" rel="noopener">▶ Reihe bei ARD Sounds<small>${unit(d.parts.length)}</small></a></div>` : ''}
      <div class="seasons">${hitBox}${seasons}</div>`;
  }

  // ── Downloadstation (nur lokal) ─────────────────────────────────────────────
  const dsSt = (d) => ds.st[d.id];
  const dsHave = (d, e) => !!(dsSt(d) && dsSt(d).have.has(e.id));
  const dsQ = (e) => e.mp3 && ds.queue[e.mp3];
  const dsBusy = (e) => { const q = dsQ(e); return q && q.status !== 'error'; };
  const dsCounted = (d, es) => { const st = dsSt(d); return st ? es.filter((e) => st.counted.has(e.id) && e.mp3) : []; };
  // Liste: grün = alles da, was online ist; gelb = teilweise da
  function dsListMark(w) {
    const h = ds.list && ds.list[w.id];
    if (!h) return '';
    const [have, total] = h;
    return have >= total ? ' <small class="lib-have" title="Alle Folgen, die online sind, liegen schon auf dem NAS">✓ NAS</small>'
      : ` <small class="lib-part" title="Teilweise auf dem NAS – ${total - have} ${total - have === 1 ? 'Folge' : 'Folgen'} zu laden">◐ NAS · ${total - have} zu laden</small>`;
  }
  function dsSeasonBadge(d, es) {
    if (!dsSt(d)) return '';
    const c = dsCounted(d, es);
    const have = c.filter((e) => dsHave(d, e)).length;
    const miss = c.length - have;
    if (!have) return '';
    if (!miss) return ' <span class="ep-badge ds-all" title="Alle Folgen sind schon auf dem NAS">✓ alle da</span>';
    return ` <span class="ep-badge ds-miss" title="${have} schon da, ${miss} zu laden">📥 ${miss} zu laden</span>`;
  }
  function dsCell(d, e) {
    if (!ds.on || !dsSt(d)) return '';
    if (dsHave(d, e)) return '<span class="ep-dl have" title="Schon auf dem NAS">✓</span>';
    const q = dsQ(e);
    if (q && q.status !== 'error') {
      const t = q.status === 'done' ? ['✓', 'Geladen'] : q.status === 'downloading' ? ['⏳', `Lädt${q.percent != null ? ' ' + q.percent + ' %' : ''}`] : ['⏳', 'In der Warteschlange'];
      return `<span class="ep-dl ${q.status}" title="${t[1]}">${t[0]}${q.status === 'downloading' && q.percent != null ? `<small>${q.percent}%</small>` : ''}</span>`;
    }
    return e.mp3 ? `<button type="button" class="ep-dl" data-dl-part="${esc(e.id)}" title="${q ? 'Fehler beim letzten Versuch – nochmal laden' : 'Folge aufs NAS laden'}">${q ? '⚠' : '📥'}</button>` : '';
  }
  // Mehrteiler in einer Sammelreihe (Tyll in „Große Geschichten“): alle Teile des Werks auf einmal
  function dsWerkBtn(d, e) {
    const st = dsSt(d);
    const werk = st && st.werke[e.id];
    if (!ds.on || !werk || st.folder) return [];
    const parts = d.parts.filter((x) => st.werke[x.id] === werk);
    const miss = parts.filter((x) => x.mp3 && !dsHave(d, x) && !dsBusy(x));
    return miss.length > 1 ? [`<button type="button" class="link-btn ds-werk" data-dl-werk="${esc(werk)}" title="${esc(werk)}">📥 alle ${miss.length} Teile</button>`] : [];
  }
  function dsSeason(d, k, es) {
    const st = dsSt(d);
    if (!ds.on || !st) return '';
    if (!st.folder && Object.keys(st.werke).length) return '';   // Sammelreihe: nur Folgen/Werke einzeln
    const c = dsCounted(d, es);
    const have = c.filter((e) => dsHave(d, e)).length;
    const miss = es.filter((e) => e.mp3 && !dsHave(d, e) && !dsBusy(e) && st.counted.has(e.id));
    const where = st.folder ? `Ordner „${esc(st.folder)}“ · ${have} von ${c.length} schon da` : 'Neue Reihe – der Ordner wird beim ersten Download angelegt';
    const btn = miss.length ? ` <button type="button" class="lib-dl" data-dl-season="${k}">📥 ${miss.length === c.length ? (k ? 'Ganze Staffel' : 'Alle Folgen') : `${miss.length} fehlende ${miss.length === 1 ? 'Folge' : 'Folgen'}`} laden</button>` : '';
    return `<p class="ds-season">${where}${btn}</p>`;
  }
  const dsPost = (path, body) => fetch(DS + path, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) })
    .then((r) => r.json());
  // Erst planen; fehlt der Autor (oder stammt er nur aus der Beschreibung), vorher fragen – dann laden
  async function dsSend(d, ids, btn) {
    if (!ids.length) return;
    const label = btn && btn.textContent;
    if (btn) { btn.disabled = true; btn.textContent = '⏳'; }
    try {
      const plan = await dsPost('hoerspiel/plan', { id: d.id, parts: ids });
      if (plan.status !== 'ok') throw new Error(plan.message);
      const artists = {};
      for (const g of plan.groups) {
        if (!g.need_artist || !g.files.length) continue;
        const a = window.prompt(`Autor / Interpret für „${g.folder}“${g.new_folder ? ' (neuer Ordner)' : ''}?\n`
          + (g.artist ? `Vorschlag aus der ARD-Beschreibung – bitte prüfen.` : 'Nicht gefunden – bitte eintragen (leer lassen = ohne Interpret).'), g.artist || '');
        if (a === null) { if (btn) { btn.disabled = false; btn.textContent = label; } return; }
        artists[g.key] = a.trim();
      }
      await dsPost('hoerspiel/download', { id: d.id, parts: ids, artists });
      dsPoll();
    } catch (err) {
      if (btn) btn.textContent = '⚠ Downloadstation nicht erreichbar';
    }
  }
  let dsTimer;
  function dsRerender() {
    const w = state.items[state.current];
    if (!w || !cur || cur.id !== w.id) return;
    const body = detail.querySelector('.hs-body .seasons')?.parentElement;
    if (!body) return;
    const open = [...detail.querySelectorAll('details.season')].map((x) => x.open);
    const y = detail.scrollTop;
    const holder = document.createElement('div');
    holder.innerHTML = reihe(cur, w);
    const old = detail.querySelector('.hs-body .seasons');
    const oldOffers = old.previousElementSibling?.classList.contains('offers') ? old.previousElementSibling : null;
    oldOffers?.remove();
    old.replaceWith(...holder.children);
    detail.querySelectorAll('details.season').forEach((x, i) => { if (open[i] != null) x.open = open[i]; });
    detail.scrollTop = y;
  }
  function dsLoadList(force) {
    return fetch(DS + 'hoerspiele' + (force ? '?refresh=1' : ''), { cache: 'no-store' }).then((r) => r.json()).then((x) => {
      if (!x.have) return;
      ds.on = true;
      ds.list = x.have;
      if (state.all.length) applyFilters(currentId());
    }).catch(() => {});
  }
  function dsPoll() {
    return fetch(DS + 'status', { cache: 'no-store' }).then((r) => r.json()).then((x) => {
      const doneBefore = Object.values(ds.queue).filter((q) => q.status === 'done').length;
      ds.queue = x.queue || {};
      const done = Object.values(ds.queue).filter((q) => q.status === 'done').length;
      if (done !== doneBefore && cur) dsLoad(cur.id, true);
      dsRerender();
      clearTimeout(dsTimer);
      if (Object.values(ds.queue).some((q) => q.status === 'pending' || q.status === 'downloading')) dsTimer = setTimeout(dsPoll, 3000);
      else if (done !== doneBefore) dsLoadList(true);
    }).catch(() => {});
  }
  function dsLoad(id, force) {
    if (!id || ds.busy[id] || (!force && ds.st[id])) return;
    ds.busy[id] = true;
    fetch(DS + 'hoerspiel?' + new URLSearchParams({ id }), { cache: 'no-store' }).then((r) => r.json()).then((x) => {
      if (x.error && !x.counted) return;
      ds.on = true;
      ds.st[id] = { folder: x.folder, have: new Set(x.have || []), counted: new Set(x.counted || []), werke: x.werke || {} };
      if (state.items[state.current]?.id === id) dsRerender();
    }).catch(() => {}).finally(() => { delete ds.busy[id]; });
  }
  if (LOCAL) {
    detail.addEventListener('click', (ev) => {
      const d = cur;
      if (!d) return;
      const b1 = ev.target.closest('[data-dl-part]');
      if (b1) { dsSend(d, [b1.dataset.dlPart], b1); return; }
      const b2 = ev.target.closest('[data-dl-werk]');
      if (b2) {
        const st = dsSt(d);
        dsSend(d, d.parts.filter((x) => st.werke[x.id] === b2.dataset.dlWerk && x.mp3 && !dsHave(d, x) && !dsBusy(x)).map((x) => x.id), b2);
        return;
      }
      const b3 = ev.target.closest('[data-dl-season]');
      if (b3) {
        const st = dsSt(d);
        const k = +b3.dataset.dlSeason;
        dsSend(d, d.parts.filter((x) => (x.season || 0) === k && x.mp3 && !dsHave(d, x) && !dsBusy(x) && st.counted.has(x.id)).map((x) => x.id), b3);
      }
    });
    dsPoll();
    dsLoadList();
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

  // lokal den Live-Datenstand (gleiche Folgen-IDs wie die Downloadstation); ?lokal=1 → lokale Dateien
  const useLocalData = !LOCAL || new URLSearchParams(location.search).has('lokal');
  (useLocalData ? fetch('data/hoerspiele.json', { cache: 'no-cache' })
    : fetch(LIVE + 'hoerspiele.json', { cache: 'no-cache' }).then((r) => r.ok ? r : Promise.reject()))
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
