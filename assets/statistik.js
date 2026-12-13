// Mediathek-Kino – Statistik: Kennzahlen und Balkendiagramme aus data/stats.json (ohne Chart-Bibliothek)
(function () {
  const $ = (s) => document.querySelector(s);
  const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const num = (n) => Math.round(n).toLocaleString('de-DE');
  const hours = (m) => num(m / 60);
  const LAND = (() => { try { return new Intl.DisplayNames(['de'], { type: 'region' }); } catch { return null; } })();
  const land = (c) => { if (c === 'Sonstige') return c; try { return LAND?.of(c) || c; } catch { return c; } };
  const main = $('.stats');
  const tip = $('.stat-tip');

  const IMG = 'https://image.tmdb.org/t/p/';
  const tile = (value, label, sub) => `<div class="stat-tile"><b>${value}</b><span>${label}</span>${sub ? `<small>${sub}</small>` : ''}</div>`;
  const rating = (r) => r == null ? '' : `IMDb ${r.toFixed(1).replace('.', ',')}`;

  // Sender als kleines Logo-Kürzel in Senderfarbe (kein Original-Logo, nur Farbe + Kurzname)
  const BRANDS = [
    [/^3sat/i, '3sat', '#d4001a'], [/^arte/i, 'arte', '#fa481c'], [/^zdfneo/i, 'neo', '#0f8b8d'], [/^zdftivi/i, 'tivi', '#ff7f00'],
    [/^zdf/i, 'ZDF', '#fa7d19'], [/^one$/i, 'ONE', '#c3007a'], [/^kika/i, 'KiKA', '#5aa71b'], [/^orf/i, 'ORF', '#c8102e'],
    [/^(swr|sr\b)/i, null, '#1d3f72'], [/^mdr/i, 'MDR', '#0a5ea8'], [/^(br|bayern)/i, 'BR', '#0b4a8f'], [/^ndr/i, 'NDR', '#0d3b8e'],
    [/^die maus/i, 'Maus', '#f39200'], [/^1live/i, '1LIVE', '#d6006f'], [/^cosmo/i, 'COSMO', '#1a1a1a'], [/^wdr/i, 'WDR', '#00345e'],
    [/^(hr|hr2)/i, 'hr', '#0067b1'], [/^rbb|^radio ?eins|^fritz/i, 'rbb', '#e31818'], [/^radio bremen|^bremen/i, 'RB', '#e2001a'],
    [/^deutschlandfunk kultur/i, 'DLF K', '#e2701b'], [/^deutschlandfunk nova/i, 'DLF N', '#00a19a'], [/^deutschlandfunk/i, 'DLF', '#00508c'],
    [/^ard/i, 'ARD', '#001a4b'], [/^phoenix/i, 'phx', '#00607f'], [/^funk/i, 'funk', '#1a1a1a'], [/^dw/i, 'DW', '#05b2fc'],
  ];
  function logo(name) {
    if (name === 'Sonstige') return '<i class="ico ico-rest">…</i>';
    const b = BRANDS.find(([re]) => re.test(name));
    const short = (b && b[1]) || name.split(/\s+/)[0].slice(0, 4);
    return `<i class="ico ico-ch" style="--c:${b ? b[2] : '#555'}">${esc(short)}</i>`;
  }
  const GENRE_ICONS = {
    Drama: '🎭', Thriller: '🔪', Komödie: '😄', Comedy: '😄', Krimi: '🕵️', Liebesfilm: '❤️', Abenteuer: '🧭', Action: '💥',
    Historie: '🏛️', Mystery: '🔮', Familie: '👨‍👩‍👧', 'Science Fiction': '🚀', 'Science-Fiction': '🚀', 'Sci-Fi & Fantasy': '🚀',
    Fantasy: '🐉', Horror: '👻', 'Mystery & Grusel': '👻', Dokumentarfilm: '🎥', 'Doku-Drama': '🎙️', Animation: '🎨', Musik: '🎵',
    Kriegsfilm: '🪖', 'War & Politics': '🏛️', 'Action & Adventure': '💥', Western: '🤠', 'TV-Film': '📺', Retro: '📼',
    Literatur: '📖', Märchen: '🧚', Plattdeutsch: '⚓', Kids: '🧸', Soap: '💬', Reality: '🎬',
  };
  const GENRE_DE = { 'War & Politics': 'Krieg & Politik', 'Action & Adventure': 'Action & Abenteuer', 'Sci-Fi & Fantasy': 'Sci-Fi & Fantasy' };
  const genreIcon = (g) => `<i class="ico ico-emoji">${GENRE_ICONS[g] || '🎞️'}</i>`;
  // Flagge aus Ländercode (Regional-Indicator-Emoji); unter Windows erscheinen stattdessen die zwei Buchstaben
  const flag = (c) => `<i class="ico ico-emoji">${c === 'Sonstige' || !/^[A-Z]{2}$/.test(c) ? '🌐'
    : String.fromCodePoint(...[...c].map((x) => 0x1f1a5 + x.charCodeAt(0)))}</i>`;

  // waagerechte Balken: Kategorien mit Namen (Sender, Genres, Länder), optional mit Icon davor
  function hbar(title, rows, { fmt = num, labelOf = (x) => x, icon = null, unit = '' } = {}) {
    const max = Math.max(...rows.map((r) => r[1]), 1);
    return `<figure class="chart">
      <figcaption>${title}</figcaption>
      <ol class="hbars${icon ? ' has-ico' : ''}">${rows.map(([k, v]) => `
        <li data-tip="${esc(labelOf(k))}: ${esc(fmt(v))}${unit}"${k === 'Sonstige' ? ' class="is-rest"' : ''}>
          ${icon ? icon(k) : ''}<span class="hb-label">${esc(labelOf(k))}</span>
          <span class="hb-track"><span class="hb-bar" style="width:${(v / max * 100).toFixed(1)}%"></span></span>
          <span class="hb-val">${esc(fmt(v))}</span></li>`).join('')}
      </ol></figure>`;
  }
  const channels = (title, rows) => hbar(title, rows, { icon: logo });
  const genres = (title, rows) => hbar(title, rows, { icon: genreIcon, labelOf: (g) => GENRE_DE[g] || g });
  const countries = (title, rows) => hbar(title, rows, { icon: flag, labelOf: land });

  // senkrechte Säulen: geordnete Klassen (Jahrzehnte, Wertungen)
  function columns(title, rows, { unit = '', note = '' } = {}) {
    const max = Math.max(...rows.map((r) => r[1]), 1);
    return `<figure class="chart">
      <figcaption>${title}${note ? ` <small>${note}</small>` : ''}</figcaption>
      <div class="cols" style="--n:${rows.length}">${rows.map(([k, v]) => `
        <div class="col" data-tip="${esc(k)}: ${num(v)}${unit}">
          <span class="col-val">${num(v)}</span>
          <span class="col-track"><span class="col-bar" style="height:${(v / max * 100).toFixed(1)}%"></span></span>
          <span class="col-label">${esc(k)}</span></div>`).join('')}
      </div></figure>`;
  }

  // Kachel mit Cover: ein einzelner Titel (bester, schlechtester, ältester, längster …)
  const pick = (label, x, { href, img, value, sub, square = false }) => !x ? '' : `
    <a class="stat-pick${square ? ' is-square' : ''}" href="${href}">
      ${img ? `<img src="${esc(img)}" alt="" loading="lazy">` : '<span class="pick-noimg"></span>'}
      <span class="pick-body"><span class="pick-label">${label}</span>
        <b class="pick-value">${value}</b>
        <span class="pick-title">${esc(x.title)}</span>
        ${sub ? `<small>${sub}</small>` : ''}</span></a>`;
  const poster = (p) => p ? `${IMG}w154${p}` : '';
  const filmPick = (label, f, value) => pick(label, f, { href: `./#film=${f?.id}`, img: poster(f?.poster), value,
    sub: [f?.year, f?.minutes && `${f.minutes} min`].filter(Boolean).join(' · ') });
  const seriesPick = (label, x, value) => pick(label, x, { href: `serien.html#serie=${x?.id}`, img: poster(x?.poster), value,
    sub: [x?.year && `seit ${x.year}`, x && `${num(x.episodes)} Folgen online`].filter(Boolean).join(' · ') });

  // Rangliste mit kleinen Covern
  const ranking = (title, rows, { square = false } = {}) => `<figure class="chart">
      <figcaption>${title}</figcaption>
      <ol class="ranking${square ? ' is-square' : ''}">${rows.map((r) => `<li><a href="${r.href}">
        ${r.img ? `<img src="${esc(r.img)}" alt="" loading="lazy">` : '<span class="pick-noimg"></span>'}
        <span class="rk-title">${esc(r.title)}</span></a><span class="rk-val">${r.val}</span></li>`).join('')}</ol></figure>`;
  const arImg = (u, w) => u ? u.replace(/([?&]w=)\d+/, `$1${w}`) : '';

  function render(d) {
    const f = d.films, s = d.series, h = d.hoerspiele;
    const total = f.minutes + s.minutes + h.minutes;
    const fp = f.picks, sp = s.picks;
    main.innerHTML = `
      <section class="stat-hero">
        <p class="stat-big"><b>${hours(total)}</b> Stunden Programm</p>
        <p class="stat-sub">So viel steht gerade kostenlos online, was hier gelistet ist – am Stück wären das <b>${num(total / 1440)} Tage</b>,
          also rund <b>${(total / 525600).toLocaleString('de-DE', { maximumFractionDigits: 1 })} Jahre</b> ohne Pause.</p>
        <div class="stat-tiles">
          ${tile(num(f.count), 'Filme', `${hours(f.minutes)} Stunden`)}
          ${tile(num(s.episodes), 'Serienfolgen', `aus ${num(s.count)} Serien · ${hours(s.minutes)} Stunden`)}
          ${tile(num(h.episodes), 'Hörspielfolgen', `aus ${num(h.count)} Reihen · ${hours(h.minutes)} Stunden`)}
        </div>
      </section>

      <section class="stat-section">
        <h2><a href="./">Filme</a></h2>
        <div class="stat-picks">
          ${filmPick('Bestbewertet', fp.best, rating(fp.best?.imdb))}
          ${filmPick('Schlechtestbewertet', fp.worst, rating(fp.worst?.imdb))}
          ${filmPick('Ältester Film', fp.oldest, fp.oldest?.year)}
          ${filmPick('Längster Film', fp.longest, `${num(fp.longest?.minutes || 0)} min`)}
        </div>
        <div class="stat-grid">
          ${channels('Filme nach Sender', f.by_channel)}
          ${genres('Genres', f.genres)}
          ${countries('Produktionsländer', f.countries)}
          ${columns('Filme nach Jahrzehnt', f.decades)}
          ${columns('IMDb-Wertungen', f.imdb, { note: 'Anzahl Filme je Wertung' })}
          ${ranking('Bestbewertet bei IMDb', f.best.map((x) => ({ title: `${x.title} (${x.year})`, href: `./#film=${x.id}`, img: x.poster && `${IMG}w92${x.poster}`, val: x.imdb.toFixed(1).replace('.', ',') })))}
        </div>
      </section>

      <section class="stat-section">
        <h2><a href="serien.html">Serien</a></h2>
        <div class="stat-picks">
          ${seriesPick('Bestbewertet', sp.best, rating(sp.best?.imdb))}
          ${seriesPick('Schlechtestbewertet', sp.worst, rating(sp.worst?.imdb))}
          ${seriesPick('Älteste Serie', sp.oldest, sp.oldest?.year)}
          ${seriesPick('Meiste Folgen online', sp.longest, `${num(sp.longest?.episodes || 0)} Folgen`)}
        </div>
        <div class="stat-grid">
          ${channels('Folgen nach Sender', s.by_channel)}
          ${genres('Genres', s.genres)}
          ${countries('Produktionsländer', s.countries)}
          ${ranking('Die meisten Folgen online', s.biggest.map((x) => ({ title: x.title, href: `serien.html#serie=${x.id}`, img: x.poster && `${IMG}w92${x.poster}`, val: `${num(x.episodes)} Folgen` })))}
        </div>
      </section>

      <section class="stat-section">
        <h2><a href="hoerspiele.html">Hörspiele</a></h2>
        <div class="stat-tiles">
          ${tile(num(h.count), 'Reihen')}
          ${tile(num(h.episodes), 'Folgen', `${num(h.mp3)} davon als MP3`)}
          ${tile(hours(h.minutes), 'Stunden zum Hören')}
          ${tile(num(h.new_eps), 'neue Folgen', `in 14 Tagen · ${num(h.new_series)} neue Reihen`)}
        </div>
        <div class="stat-grid">
          ${channels('Folgen nach Sender', h.by_sender)}
          ${genres('Reihen nach Genre', h.genres)}
          ${h.longest_episode ? `<figure class="chart"><figcaption>Längste Folge</figcaption>
            ${pick(`${esc(h.longest_episode.series)} · ${esc(h.longest_episode.sender)}`, h.longest_episode, { href: `hoerspiele.html#reihe=${h.longest_episode.id}`,
              img: arImg(h.longest_episode.image, 400), value: `${hours(h.longest_episode.minutes)} Stunden am Stück`, square: true })}</figure>` : ''}
          ${ranking('Die meisten Folgen', h.biggest.map((x) => ({ title: x.title, href: `hoerspiele.html#reihe=${x.id}`, img: arImg(x.image, 160), val: `${num(x.episodes)} Folgen` })), { square: true })}
        </div>
      </section>`;
    const gen = new Date(d.generated);
    $('.stand').textContent = `Stand: ${gen.toLocaleDateString('de-DE')} ${gen.toLocaleTimeString('de-DE', { hour: '2-digit', minute: '2-digit' })}`;
  }

  // Tooltip für Balken und Säulen (Maus und Tastatur-Fokus)
  main.addEventListener('pointermove', (e) => {
    const t = e.target.closest('[data-tip]');
    if (!t) { tip.hidden = true; return; }
    tip.textContent = t.dataset.tip;
    tip.hidden = false;
    const x = Math.min(e.clientX + 14, window.innerWidth - tip.offsetWidth - 8);
    tip.style.transform = `translate(${x}px, ${e.clientY + 14}px)`;
  });
  main.addEventListener('pointerleave', () => { tip.hidden = true; });

  fetch('data/stats.json', { cache: 'no-cache' })
    .then((r) => r.json())
    .then(render)
    .catch(() => { main.innerHTML = '<p class="empty">Daten konnten nicht geladen werden.</p>'; });
})();
