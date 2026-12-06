<?php
/**
 * Prüf-Proxy für den Datenlauf (GitHub Actions läuft in den USA, viele
 * Videodateien und manche Seiten sind auf DE/AT/CH beschränkt).
 *
 * POST, Header „X-Check-Token: …“, Body JSON:
 *   {"mode": "head", "urls": [...]}  → Status-Code je URL (Videodatei erreichbar?)
 *   {"mode": "get",  "urls": [...]}  → Status-Code + HTML je URL (Mediathek-Seite)
 * Antwort: {"results": {"<url>": {"status": 200, "body": "…"}}}
 *
 * Nur URLs von Sender- bzw. CDN-Domains (kein offener Proxy).
 * Token steht in _cfg.php (nicht im Repo, manuell auf den Server laden):
 *   <?php return ['token' => '…'];
 */

header('Content-Type: application/json; charset=utf-8');
header('Cache-Control: no-store');

function fail($code, $msg) {
    http_response_code($code);
    echo json_encode(['error' => $msg]);
    exit;
}

$cfgFile = __DIR__ . '/_cfg.php';
if (!is_file($cfgFile)) fail(500, 'not configured');
$cfg = require $cfgFile;
$given = isset($_SERVER['HTTP_X_CHECK_TOKEN']) ? $_SERVER['HTTP_X_CHECK_TOKEN'] : '';
if ($_SERVER['REQUEST_METHOD'] !== 'POST') fail(405, 'POST only');
if (empty($cfg['token']) || !hash_equals($cfg['token'], $given)) fail(403, 'forbidden');

$in = json_decode(file_get_contents('php://input'), true);
$mode = isset($in['mode']) ? $in['mode'] : 'head';
$urls = isset($in['urls']) && is_array($in['urls']) ? array_values(array_unique($in['urls'])) : [];
if (!in_array($mode, ['head', 'get'], true)) fail(400, 'bad mode');
if (!$urls || count($urls) > ($mode === 'head' ? 60 : 15)) fail(400, 'bad url count');

$ALLOWED = ['zdf.de', '3sat.de', 'ardmediathek.de', 'daserste.de', 'ard.de', 'ard-mcdn.de',
    'akamaihd.net', 'akamaized.net', 'arte.tv', 'orf.at', 'srf.ch', 'kika.de', 'br.de', 'swr.de',
    'wdr.de', 'ndr.de', 'mdr.de', 'hr.de', 'hr-online.de', 'rbb-online.de', 'sr.de',
    'sr-mediathek.de', 'radiobremen.de', 'zdf-cdn.live'];

function allowed($url, $allowed) {
    $p = parse_url($url);
    if (!$p || empty($p['host']) || !in_array(isset($p['scheme']) ? $p['scheme'] : '', ['http', 'https'], true)) return false;
    $host = strtolower($p['host']);
    foreach ($allowed as $d) {
        if ($host === $d || substr($host, -strlen($d) - 1) === '.' . $d) return true;
    }
    return false;
}

$UA = 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Safari/605.1.15';

function make($url, $mode, $range, $UA) {
    $ch = curl_init($url);
    curl_setopt_array($ch, [
        CURLOPT_RETURNTRANSFER => true,
        CURLOPT_FOLLOWLOCATION => true,
        CURLOPT_MAXREDIRS => 5,
        CURLOPT_PROTOCOLS => CURLPROTO_HTTP | CURLPROTO_HTTPS,
        CURLOPT_REDIR_PROTOCOLS => CURLPROTO_HTTP | CURLPROTO_HTTPS,
        CURLOPT_CONNECTTIMEOUT => 8,
        CURLOPT_TIMEOUT => $mode === 'get' ? 20 : 15,
        CURLOPT_USERAGENT => $UA,
        CURLOPT_ENCODING => '',
    ]);
    if ($mode === 'head' && !$range) curl_setopt($ch, CURLOPT_NOBODY, true);
    if ($range) curl_setopt($ch, CURLOPT_RANGE, '0-0');
    return $ch;
}

function run_batch($urls, $mode, $range, $UA) {
    $mh = curl_multi_init();
    $handles = [];
    foreach ($urls as $u) {
        $handles[$u] = make($u, $mode, $range, $UA);
        curl_multi_add_handle($mh, $handles[$u]);
    }
    do {
        $st = curl_multi_exec($mh, $running);
        if ($running) curl_multi_select($mh, 1.0);
    } while ($running && $st === CURLM_OK);
    $out = [];
    foreach ($handles as $u => $ch) {
        $res = ['status' => (int) curl_getinfo($ch, CURLINFO_RESPONSE_CODE)];
        if ($mode === 'get') {
            $body = (string) curl_multi_getcontent($ch);
            $res['body'] = substr($body, 0, 3000000);
        }
        $out[$u] = $res;
        curl_multi_remove_handle($mh, $ch);
        curl_close($ch);
    }
    curl_multi_close($mh);
    return $out;
}

$results = [];
$ok = [];
foreach ($urls as $u) {
    if (is_string($u) && allowed($u, $ALLOWED)) $ok[] = $u;
    else $results[$u] = ['status' => 0, 'error' => 'host not allowed'];
}
if ($ok) {
    $results = array_merge($results, run_batch($ok, $mode, false, $UA));
    if ($mode === 'head') {
        // manche CDNs lehnen HEAD ab → einmal mit „Range: bytes=0-0“ nachfragen
        $retry = array_keys(array_filter($results, function ($r) {
            return in_array($r['status'], [0, 403, 405], true) && !isset($r['error']);
        }));
        if ($retry) $results = array_merge($results, run_batch($retry, 'head', true, $UA));
    }
}
echo json_encode(['results' => $results], JSON_UNESCAPED_SLASHES | JSON_UNESCAPED_UNICODE);
