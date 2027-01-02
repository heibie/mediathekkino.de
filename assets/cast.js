/* An den Fernseher senden: Chromecast (Chrome, Edge, Android) bzw. AirPlay (Safari, iPhone/iPad).
 *
 * MKCast.button({ title, sub, image, videos: [{ label, url }] }) liefert das Symbol als HTML, oder ''
 * wenn der Browser weder Chromecast noch AirPlay kann (z. B. Firefox). Statt videos geht auch
 * { src: <Serien-JSON>, s, e }: die Videodateien der Folge werden erst beim Klick geholt.
 * Ein Klick auf das Symbol öffnet einen kleinen Dialog. Das Google-Cast-Skript wird erst nach dem
 * Klick auf „Chromecast auswählen“ geladen (Zwei-Klick-Lösung wie bei den YouTube-Trailern). */
window.MKCast = (() => {
  'use strict';
  const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const AIRPLAY = 'webkitShowPlaybackTargetPicker' in HTMLVideoElement.prototype;
  const CHROMECAST = !AIRPLAY && !!window.chrome && 'PresentationRequest' in window;
  const NAME = AIRPLAY ? 'AirPlay' : 'Chromecast';
  const SDK = 'https://www.gstatic.com/cv/js/sender/v1/cast_sender.js?loadCastFramework=1';
  // Symbole: Material Icons „cast“ und „airplay“ (Google, Apache-Lizenz 2.0)
  const ICON = `<svg viewBox="0 0 24 24" width="18" height="18" fill="currentColor" aria-hidden="true"><path d="${AIRPLAY
    ? 'M6 22h12l-6-6-6 6zM21 3H3c-1.1 0-2 .9-2 2v12c0 1.1.9 2 2 2h4v-2H3V5h18v12h-4v2h4c1.1 0 2-.9 2-2V5c0-1.1-.9-2-2-2z'
    : 'M21 3H3c-1.1 0-2 .9-2 2v3h2V5h18v14h-7v2h7c1.1 0 2-.9 2-2V5c0-1.1-.9-2-2-2zM1 18v3h3c0-1.66-1.34-3-3-3zm0-4v2c2.76 0 5 2.24 5 5h2c0-3.87-3.13-7-7-7zm0-4v2c4.97 0 9 4.03 9 9h2c0-6.08-4.93-11-11-11z'}"/></svg>`;

  const isHls = (u) => /\.m3u8(\?|$)|\/manifest\//.test(u);
  const isMp3 = (u) => /\.mp3(\?|$)/i.test(u);
  const https = (u) => u.replace(/^http:/, 'https:');

  function button(item) {
    if (!(AIRPLAY || CHROMECAST) || !(item.src || (item.videos || []).length)) return '';
    const label = `Per ${NAME} auf dem Fernseher abspielen`;
    return `<button type="button" class="cast-btn" data-cast="${esc(JSON.stringify(item))}" title="${label}" aria-label="${label}">${ICON}</button>`;
  }

  // ── Dialog ────────────────────────────────────────────────────────────────
  let dlg, cur;
  const $ = (s) => dlg.querySelector(s);
  const say = (t) => { $('.cast-status').textContent = t || ''; };
  const chosen = () => cur.videos[+($('select')?.value || 0)];

  function build() {
    dlg = document.createElement('dialog');
    dlg.className = 'cast-dialog';
    document.body.append(dlg);
    dlg.addEventListener('click', (e) => {
      if (e.target === dlg || e.target.closest('.cast-close')) dlg.close();
      else if (e.target.closest('.cast-go')) (AIRPLAY ? airplay : chromecast)();
      else if (e.target.closest('[data-rc]')) remote(e.target.closest('[data-rc]').dataset.rc);
    });
    dlg.addEventListener('change', (e) => { if (AIRPLAY && e.target.matches('select')) $('video').src = https(chosen().url); });
    // Esc nur für den Dialog, sonst schließt die Seite dahinter mobil auch die Detailansicht
    dlg.addEventListener('keydown', (e) => e.stopPropagation());
    dlg.addEventListener('close', () => { dlg.replaceChildren(); });   // beendet bei AirPlay auch das Video
  }

  async function open(item) {
    if (!dlg) build();
    const me = cur = { ...item, videos: item.videos || [] };
    dlg.innerHTML = `
      <button type="button" class="cast-close" aria-label="Schließen">✕</button>
      <h3>${ICON} ${NAME}</h3>
      <p class="cast-title"><b>${esc(item.title)}</b>${item.sub ? `<br><small>${esc(item.sub)}</small>` : ''}</p>
      <div class="cast-body"></div>
      <p class="cast-status" role="status"></p>`;
    dlg.showModal();
    if (item.src) {
      say('Lädt …');
      try {
        const d = await fetch(item.src).then((r) => { if (!r.ok) throw r.status; return r.json(); });
        const ep = d.seasons.flatMap((x) => x.episodes).find((x) => (x.season || 0) === (item.s || 0) && x.episode === item.e);
        me.videos = (ep?.offers || []).flatMap((o) => o.videos.map((v) => ({ url: v.url, label: `${o.channel}, ${v.label}` })));
      } catch { /* unten: keine Datei */ }
      if (cur !== me || !dlg.open) return;
      say('');
    }
    if (!me.videos.length) { say('Dafür gibt es leider keine abspielbare Datei.'); return; }
    const pick = me.videos.length > 1 ? `<label>Fassung <select>${me.videos.map((v, i) => `<option value="${i}">${esc(v.label)}</option>`).join('')}</select></label>` : '';
    $('.cast-body').innerHTML = AIRPLAY
      ? `${pick}<video controls playsinline preload="metadata" x-webkit-airplay="allow" src="${esc(https(me.videos[0].url))}"></video>
         <button type="button" class="cast-go">${ICON} AirPlay-Gerät wählen</button>
         <p class="cast-hint">Dieses Fenster muss während der Wiedergabe offen bleiben.</p>`
      : `${pick}<button type="button" class="cast-go">${ICON} Chromecast auswählen</button>
         <div class="cast-remote" hidden><button type="button" data-rc="back" title="30 Sekunden zurück">−30 s</button><button type="button" data-rc="toggle">⏯ Pause / Weiter</button><button type="button" data-rc="fwd" title="30 Sekunden vor">+30 s</button><button type="button" data-rc="stop">⏹ Beenden</button></div>
         <p class="cast-hint">Der Klick lädt ein Skript von Google (Google Cast). <a href="impressum.html#datenschutz">Datenschutz</a></p>`;
    if (CHROMECAST) showRemote();
  }

  const track = () => window._paq?.push(['trackEvent', 'Cast', NAME, cur.title]);

  // ── AirPlay ───────────────────────────────────────────────────────────────
  function airplay() {
    const v = $('video');
    if (!v.dataset.ready) {
      v.dataset.ready = 1;
      v.addEventListener('webkitcurrentplaybacktargetiswirelesschanged', () => {
        if (!v.webkitCurrentPlaybackTargetIsWireless) return;
        v.play().catch(() => say('Verbunden. Bitte im Video auf ▶ tippen.'));
        track();
      });
      v.addEventListener('error', () => { if (v.isConnected) say('Die Datei lässt sich nicht abspielen.'); });
    }
    v.webkitShowPlaybackTargetPicker();
  }

  // ── Chromecast ────────────────────────────────────────────────────────────
  let sdk, player, control;
  function loadSdk() {
    return sdk ||= new Promise((ok, fail) => {
      window.__onGCastApiAvailable = (yes) => {
        if (!yes) { fail(new Error('nicht verfügbar')); return; }
        cast.framework.CastContext.getInstance().setOptions({
          receiverApplicationId: chrome.cast.media.DEFAULT_MEDIA_RECEIVER_APP_ID,
          autoJoinPolicy: chrome.cast.AutoJoinPolicy.ORIGIN_SCOPED,
        });
        player = new cast.framework.RemotePlayer();
        control = new cast.framework.RemotePlayerController(player);
        control.addEventListener(cast.framework.RemotePlayerEventType.IS_MEDIA_LOADED_CHANGED, showRemote);
        ok();
      };
      const s = document.createElement('script');
      s.src = SDK;
      s.onerror = () => { s.remove(); fail(new Error('Skript nicht ladbar')); };
      document.head.append(s);
      setTimeout(() => fail(new Error('Zeitüberschreitung')), 15000);
    }).catch((e) => { sdk = null; throw e; });
  }

  // HLS mit fMP4-Segmenten muss man dem Empfänger ansagen: erste Unter-Playlist ansehen
  async function isFmp4(url) {
    try {
      const get = (u) => fetch(u).then((r) => r.text());
      const main = await get(url);
      if (/#EXT-X-MAP/.test(main)) return true;
      const sub = main.split('\n').map((l) => l.trim()).find((l) => l && !l.startsWith('#'));
      return !!sub && /\.m3u8/.test(sub) && /#EXT-X-MAP/.test(await get(new URL(sub, url).href));
    } catch { return false; }
  }

  async function chromecast() {
    const me = cur, v = chosen(), go = $('.cast-go');
    go.disabled = true;
    try {
      say('Google Cast wird geladen …');
      try { await loadSdk(); } catch { say('Google Cast ist in diesem Browser nicht verfügbar oder wird blockiert.'); return; }
      const ctx = cast.framework.CastContext.getInstance();
      if (!ctx.getCurrentSession()) {
        say('Bitte ein Gerät auswählen …');
        try { await ctx.requestSession(); } catch (e) {
          say(e === 'cancel' ? '' : 'Keine Verbindung. Ist der Chromecast im selben WLAN? Bitte noch einmal versuchen.');
          return;
        }
      }
      const session = ctx.getCurrentSession();
      if (!session) { say('Keine Verbindung zum Gerät.'); return; }
      const url = https(v.url), C = chrome.cast.media;
      const info = new C.MediaInfo(url, isHls(url) ? 'application/x-mpegURL' : isMp3(url) ? 'audio/mpeg' : 'video/mp4');
      info.streamType = C.StreamType.BUFFERED;
      info.metadata = new C.GenericMediaMetadata();
      info.metadata.title = me.title;
      if (me.sub) info.metadata.subtitle = me.sub;
      if (me.image) info.metadata.images = [new chrome.cast.Image(me.image)];
      if (isHls(url) && await isFmp4(url)) {
        info.hlsSegmentFormat = C.HlsSegmentFormat?.FMP4 || 'fmp4';
        info.hlsVideoSegmentFormat = C.HlsVideoSegmentFormat?.FMP4 || 'fmp4';
      }
      say('Wird gestartet …');
      await session.loadMedia(new C.LoadRequest(info));
      say(`Läuft auf ${session.getCastDevice().friendlyName}.`);
      track();
      showRemote();
    } catch { say('Das Gerät konnte die Datei nicht abspielen.'); } finally { go.disabled = false; }
  }

  function showRemote() {
    const box = dlg?.querySelector('.cast-remote');
    if (box) box.hidden = !(player && player.isMediaLoaded);
  }
  function remote(cmd) {
    if (!player?.isMediaLoaded) return;
    if (cmd === 'toggle') control.playOrPause();
    else if (cmd === 'stop') { cast.framework.CastContext.getInstance().endCurrentSession(true); say('Beendet.'); } else {
      player.currentTime = Math.max(0, Math.min(player.duration || 1e9, player.currentTime + (cmd === 'fwd' ? 30 : -30)));
      control.seek();
    }
  }

  document.addEventListener('click', (e) => {
    const b = e.target.closest('.cast-btn');
    if (b) open(JSON.parse(b.dataset.cast));
  });
  return { button };
})();
