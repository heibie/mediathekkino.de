<?php
/**
 * Stößt den Datenlauf (GitHub Actions „Filmdaten aktualisieren“) von außen an.
 *
 * Cronjob-URL: https://mediathekkino.de/cron/trigger_update.php?token=DEIN_CRON_TOKEN
 * Intervall: 2×/Tag (KAS-Cronjob, z.B. 6:30 und 18:30)
 *
 * Hintergrund: Der GitHub-Zeitplan (schedule in update.yml) ist nur „best effort“ und hat
 * hier nie zuverlässig ausgelöst. Der Zeitplan bleibt als Reserve drin; doppelte Läufe
 * reiht die concurrency-Gruppe „update“ hintereinander ein, sie schaden nicht.
 *
 * Braucht cron/_cfg.php auf dem Server (gitignored, Vorlage: _cfg.example.php) mit
 * Cron-Token + Fine-grained PAT (Actions: Read and write) auf dieses Repo.
 */

header('Content-Type: application/json; charset=utf-8');
header('Cache-Control: no-store');

require __DIR__ . '/_cfg.php';

$token = $_GET['token'] ?? '';
if (!$token || !hash_equals($cfg['cron']['token'], $token)) {
    http_response_code(403);
    echo json_encode(['error' => 'forbidden']);
    exit;
}

$repo     = $cfg['github']['repo'];
$workflow = 'update.yml';

$ch = curl_init("https://api.github.com/repos/{$repo}/actions/workflows/{$workflow}/dispatches");
curl_setopt_array($ch, [
    CURLOPT_RETURNTRANSFER => true,
    CURLOPT_POST           => true,
    CURLOPT_POSTFIELDS     => json_encode(['ref' => 'main']),
    CURLOPT_TIMEOUT        => 30,
    CURLOPT_HTTPHEADER     => [
        'Authorization: token ' . $cfg['github']['token'],
        'Accept: application/vnd.github+json',
        'Content-Type: application/json',
        'User-Agent: mediathekkino-cron',
    ],
]);
$body = curl_exec($ch);
$code = (int) curl_getinfo($ch, CURLINFO_HTTP_CODE);
curl_close($ch);

// 204 = Lauf angestoßen
$ok = $code === 204;
if (!$ok) {
    http_response_code(502);
    error_log('[mediathekkino cron] dispatch failed: HTTP ' . $code . ' ' . $body);
}
echo json_encode(['ok' => $ok, 'github_status' => $code, 'time' => date('c')]);
