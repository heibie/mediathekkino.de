<?php
/**
 * Redaktionelle Seiten aus Markdown (content/<seite>.md), gerendert mit Parsedown.
 * Aufruf über .htaccess: /daten.html → page.php?p=daten, /impressum.html → page.php?p=impressum
 *
 * Markdown-Konventionen (siehe Kommentar oben in den .md-Dateien):
 *   #   → Seitenüberschrift (h2, mit Sprungmarke aus dem Text, z. B. #datenschutz)
 *   ##  → Abschnitt (h3)
 *   ### → FAQ-Frage: aufklappbar (<details>), Antwort bis zur nächsten Überschrift, erste offen
 *   erster Absatz nach der ersten #-Überschrift → Einleitung (class="page-intro")
 *   Tabellen bekommen den Tabellen-Stil, externe Links öffnen in neuem Tab.
 * Kopfdaten (Frontmatter): title, description, lede
 */

$PAGES = ['daten' => 'Daten &amp; FAQ', 'impressum' => 'Impressum'];
$slug = isset($_GET['p']) ? $_GET['p'] : '';
if (!isset($PAGES[$slug]) || !is_file(__DIR__ . "/content/$slug.md")) {
    http_response_code(404);
    header('Content-Type: text/plain; charset=utf-8');
    exit('Seite nicht gefunden');
}
require __DIR__ . '/lib/Parsedown.php';

$src = file_get_contents(__DIR__ . "/content/$slug.md");
$src = str_replace("\r\n", "\n", $src);

// Frontmatter
$meta = ['title' => $PAGES[$slug], 'description' => '', 'lede' => ''];
if (preg_match('/^---\n(.*?)\n---\n/s', $src, $m)) {
    foreach (explode("\n", $m[1]) as $line) {
        if (preg_match('/^(\w+):\s*(.*)$/', $line, $kv)) $meta[$kv[1]] = trim($kv[2]);
    }
    $src = substr($src, strlen($m[0]));
}
$src = preg_replace('/<!--.*?-->\s*/s', '', $src);   // Pflege-Kommentare nicht ausliefern

$pd = new Parsedown();
$html = $pd->text($src);

// ### → FAQ-Klappboxen (Antwort reicht bis zur nächsten Überschrift h1–h3)
$first = true;
$html = preg_replace_callback('/<h3>(.*?)<\/h3>\s*(.*?)(?=<h[123][ >]|\z)/s', function ($m) use (&$first) {
    $open = $first ? ' open' : '';
    $first = false;
    // Sprungmarke: „Frage {#name}“, sonst aus dem Fragetext
    $q = $m[1];
    $id = preg_match('/\s*\{#([\w-]+)\}\s*$/', $q, $im) ? $im[1] : slugify($q);
    $q = preg_replace('/\s*\{#[\w-]+\}\s*$/', '', $q);
    return "<details class=\"faq\" id=\"$id\"$open>\n<summary>$q</summary>\n" . trim($m[2]) . "\n</details>\n";
}, $html);

// Überschriften eine Ebene tiefer (h1 der Seite ist das Logo); # bekommt eine Sprungmarke
function slugify($s) {
    $s = strtolower(strip_tags(html_entity_decode($s, ENT_QUOTES, 'UTF-8')));
    $s = strtr($s, ['ä' => 'ae', 'ö' => 'oe', 'ü' => 'ue', 'ß' => 'ss']);
    return trim(preg_replace('/[^a-z0-9]+/', '-', $s), '-');
}
$html = preg_replace('/<(\/?)h2>/', '<$1h3>', $html);
$html = preg_replace_callback('/<h1>(.*?)<\/h1>/s', function ($m) {
    return '<h2 id="' . slugify($m[1]) . '">' . $m[1] . '</h2>';
}, $html);

// erster Absatz nach der ersten Seitenüberschrift = Einleitung
$html = preg_replace('/(<\/h2>\s*)<p>/', '$1<p class="page-intro">', $html, 1);

// Tabellen im Seitenstil
$html = preg_replace('/<table>/', '<div class="table-wrap"><table class="sources">', $html);
$html = str_replace('</table>', '</table></div>', $html);

// externe Links in neuem Tab
$html = preg_replace('/<a href="(https?:\/\/[^"]+)"/', '<a href="$1" target="_blank" rel="noopener"', $html);

$e = function ($s) { return htmlspecialchars($s, ENT_QUOTES, 'UTF-8'); };
$title = $meta['title'] . ' – Mediathek-Kino';
$url = "https://mediathekkino.de/$slug.html";
$nav = function ($href, $label, $here) {
    return "    <a href=\"$href\"" . ($here ? ' aria-current="page"' : '') . ">$label</a>\n";
};

header('Content-Type: text/html; charset=utf-8');
?>
<!doctype html>
<html lang="de">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title><?= $e($title) ?></title>
<meta name="description" content="<?= $e($meta['description']) ?>">
<meta name="theme-color" content="#0d0d12">
<link rel="canonical" href="<?= $url ?>">
<meta property="og:type" content="website">
<meta property="og:site_name" content="Mediathek-Kino">
<meta property="og:locale" content="de_DE">
<meta property="og:title" content="<?= $e($title) ?>">
<meta property="og:description" content="<?= $e($meta['description']) ?>">
<meta property="og:url" content="<?= $url ?>">
<meta property="og:image" content="https://mediathekkino.de/assets/og-image.jpg">
<meta property="og:image:width" content="1200">
<meta property="og:image:height" content="630">
<meta property="og:image:alt" content="Mediathek-Kino – sehenswerte Spielfilme aus den öffentlich-rechtlichen Mediatheken">
<meta name="twitter:card" content="summary_large_image">
<meta name="twitter:title" content="<?= $e($title) ?>">
<meta name="twitter:description" content="<?= $e($meta['description']) ?>">
<meta name="twitter:image" content="https://mediathekkino.de/assets/og-image.jpg">
<link rel="alternate" type="application/rss+xml" title="Mediathek-Kino: neue Filme" href="https://mediathekkino.de/feed.xml">
<link rel="alternate" type="application/rss+xml" title="Mediathek-Kino: neue Serienfolgen" href="https://mediathekkino.de/feed-serien.xml">
<link rel="icon" href="assets/favicon.svg" type="image/svg+xml">
<link rel="stylesheet" href="assets/style.css">
<!-- Matomo -->
<script>
  var _paq = window._paq = window._paq || [];
  _paq.push(['disableCookies']);
  _paq.push(['trackPageView']);
  _paq.push(['enableLinkTracking']);
  (function() {
    var u="https://piwik.bielinski.de/";
    _paq.push(['setTrackerUrl', u+'matomo.php']);
    _paq.push(['setSiteId', '16']);
    var d=document, g=d.createElement('script'), s=d.getElementsByTagName('script')[0];
    g.async=true; g.src=u+'matomo.js'; s.parentNode.insertBefore(g,s);
  })();
</script>
<!-- End Matomo Code -->
</head>
<body class="subpage">

<header class="site-header">
  <a class="home-link" href="./"><h1 class="logo"><span class="logo-mark" aria-hidden="true">🍿</span><span class="logo-text">Mediathek-<em>Kino</em></span></h1></a>
  <p class="lede"><?= $e($meta['lede']) ?></p>
</header>

<main class="page">
  <p class="back-nav"><a href="./">← Zurück zu den Filmen</a></p>

<?= $html ?>
</main>

<footer class="site-footer">
  <nav class="footer-nav" aria-label="Seiten">
<?= $nav('./', 'Filme', false) . $nav('serien.html', 'Serien', false) . $nav('hoerspiele.html', 'Hörspiele', false) . $nav('statistik.html', 'Statistik', false) . $nav('daten.html', 'Daten &amp; FAQ', $slug === 'daten') . $nav('impressum.html', 'Impressum', $slug === 'impressum') . $nav('impressum.html#datenschutz', 'Datenschutz', false) ?>
    <a href="feed.xml" title="Neue Filme per RSS abonnieren">RSS Filme</a>
    <a href="feed-serien.xml" title="Neue Serienfolgen per RSS abonnieren">RSS Serien</a>
    <a href="feed-hoerspiele.xml" title="Neue Hörspiele per RSS abonnieren">RSS Hörspiele</a>
  </nav>
</footer>
<script>
  // Sprunglink auf eine FAQ-Frage (z. B. daten.html#arte): aufklappen und hinscrollen
  function openFaq() {
    const el = location.hash && document.getElementById(decodeURIComponent(location.hash.slice(1)));
    if (el && el.tagName === 'DETAILS') { el.open = true; el.scrollIntoView({ block: 'start' }); }
  }
  openFaq();
  window.addEventListener('hashchange', openFaq);
</script>
<?php if (strpos($html, 'id="stand"') !== false): ?>

<script>
  // Datenstand aus films.json
  fetch('data/films.json', { cache: 'no-cache' }).then((r) => r.json()).then((d) => {
    const g = new Date(d.generated);
    const live = d.films.filter((f) => f.offers.some((o) => !o.page_gone)).length;
    document.getElementById('stand').textContent =
      `Datenstand: ${g.toLocaleDateString('de-DE')}, ${g.toLocaleTimeString('de-DE', { hour: '2-digit', minute: '2-digit' })} Uhr · ` +
      `${live} Filme in den Mediatheken, ${d.count - live} Hidden Gems`;
  }).catch(() => { document.getElementById('stand').textContent = ''; });
</script>
<?php endif; ?>
</body>
</html>
