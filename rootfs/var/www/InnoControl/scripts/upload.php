<?php
/*******************************************************************************
 *                                  INFO
 *
 * Filename :    upload.php
 * Directory:    /var/www/InnoControl/scripts/
 * Created  :    24.07.2017 (initial git commit)
 * Edited   :    29.07.2020
 * Company  :    InnoTune elektrotechnik Severin Elmecker
 * Email    :    office@innotune.at
 * Website  :    https://innotune.at/
 * Git      :    https://github.com/sevelm/InnoTune/
 * Authors  :    Alexander Elmecker
 *               Julian Hoerbst
 *
 *                              DESCRIPTION
 *
 *  This script is used for file uploading.
 *
 *                              URL-PARAMETER
 *  settings_upload: innotune settings upload
 *  music_upload   : mpd music file upload
 *
 ******************************************************************************/
 
function restoreResult($raw, $code, $message) {
    header('Cache-Control: no-store');
    if ($raw && strpos($_SERVER['HTTP_ACCEPT'] ?? '', 'application/json') !== false) {
        http_response_code($code);
        header('Content-Type: application/json; charset=UTF-8');
        exit(json_encode(['message' => $message]));
    }
    if ($raw) {
        http_response_code($code);
        header('Content-Type: text/plain; charset=UTF-8');
        exit($message);
    }
    header('Location: /#docs?result=' . rawurlencode($message), true, 303);
    exit;
}

function mappingHtml($value) {
    return htmlspecialchars((string) $value, ENT_QUOTES | ENT_SUBSTITUTE, 'UTF-8');
}

function showMappingForm($plan) {
    header('Cache-Control: no-store');
    header('Content-Type: text/html; charset=UTF-8');
    echo '<!doctype html><html lang="de"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">',
        '<title>USB-Zuordnung bestätigen</title><h1>USB-Zuordnung bestätigen</h1>',
        '<p>', ($plan['canApply'] ?? true) ? 'Die Wiederherstellung wartet auf deine Auswahl.' :
        'Die USB-Zuordnung ist noch nicht möglich. Prüfe die angeschlossenen Amps.', ' Bitte dieselbe settings.zip erneut auswählen.</p>',
        '<form method="post" enctype="multipart/form-data" action="?settings_upload">';
    if ($plan['canApply'] ?? true) {
        echo '<input type="hidden" name="token" value="', mappingHtml($plan['token']), '">';
    }
    echo '<input type="file" name="userfile" accept=".zip,application/zip" required>';
    foreach ($plan['ports'] as $port) {
        echo '<p><label>', mappingHtml($port['label']), ' <select required name="choices[', mappingHtml($port['id']), ']">',
            '<option value="">Zone auswählen</option>';
        foreach ($port['zones'] as $zone) {
            $room = $plan['zones'][$zone] ?? '';
            echo '<option value="', mappingHtml($zone), '">Zone ', mappingHtml($zone), $room !== '' ? ' · ' . mappingHtml($room) : '', '</option>';
        }
        echo '</select></label></p>';
    }
    echo '<button>', ($plan['canApply'] ?? true) ? 'Zuordnung übernehmen und wiederherstellen' : 'Wiederherstellung erneut versuchen', '</button></form>',
        '<p><a href="/#docs">Später zuordnen</a> – verschiebt die gesamte Wiederherstellung.</p></html>';
    exit;
}

if (isset($_GET['settings_upload']) || isset($_POST['settings_upload'])) {
    $raw = isset($_SERVER['CONTENT_TYPE']) && strtolower(trim($_SERVER['CONTENT_TYPE'])) === 'application/zip';
    $limit = 128 * 1024 * 1024;
    session_start();
    $loggedIn = !empty($_SESSION['logged_in']);
    session_write_close();
    if (!$loggedIn) restoreResult($raw, 403, 'Bitte zuerst in InnoControl anmelden.');
    if ($_SERVER['REQUEST_METHOD'] !== 'POST') restoreResult($raw, 405, 'Zum Wiederherstellen eine Sicherung hochladen.');

    $decision = new stdClass();
    if ($raw && isset($_SERVER['HTTP_X_INNOTUNE_MAPPING'])) {
        $header = $_SERVER['HTTP_X_INNOTUNE_MAPPING'];
        if (strlen($header) > 2048) restoreResult(true, 400, 'Ungültige USB-Zuordnung.');
        $decision = json_decode($header);
    } elseif (!$raw && (isset($_POST['token']) || isset($_POST['choices']))) {
        $decision = (object) ['token' => $_POST['token'] ?? '', 'choices' => (object) ($_POST['choices'] ?? [])];
    }
    if (!is_object($decision)) restoreResult($raw, 400, 'Ungültige USB-Zuordnung.');
    $options = json_encode($decision);
    if ($options === false || strlen($options) > 2048) restoreResult($raw, 400, 'Ungültige USB-Zuordnung.');

    if ($raw) {
        $declared = isset($_SERVER['CONTENT_LENGTH']) ? (int) $_SERVER['CONTENT_LENGTH'] : null;
        if ($declared !== null && $declared > $limit) restoreResult(true, 413, 'Die Sicherung ist größer als 128 MiB.');
        $body = fopen('php://input', 'rb');
        $input = tmpfile();
        if (!$body || !$input) restoreResult(true, 500, 'Der Upload konnte nicht zwischengespeichert werden.');
        $size = stream_copy_to_stream($body, $input, $limit + 1);
        fclose($body);
        if ($size > $limit) restoreResult(true, 413, 'Die Sicherung ist größer als 128 MiB.');
        if ($size === false || $size === 0 || ($declared !== null && $size !== $declared) || !rewind($input)) {
            restoreResult(true, 400, 'Der Upload ist unvollständig.');
        }
    } else {
        $file = isset($_FILES['userfile']) ? $_FILES['userfile'] : null;
        if (!$file || $file['error'] !== UPLOAD_ERR_OK || $file['name'] !== 'settings.zip'
            || !is_uploaded_file($file['tmp_name'])) {
            restoreResult(false, 400, 'Upload fehlgeschlagen. Bitte settings.zip erneut auswählen.');
        }
        if ($file['size'] > $limit) restoreResult(false, 413, 'Die Sicherung ist größer als 128 MiB.');
        $input = fopen($file['tmp_name'], 'rb');
        if (!$input) restoreResult(false, 500, 'Die hochgeladene Sicherung ist nicht lesbar.');
    }

    $descriptors = array(0 => $input, 1 => array('pipe', 'w'),
                         2 => array('file', 'php://stderr', 'w'));
    $process = proc_open('/usr/bin/sudo -n /var/www/sudoscript.sh restore_settings ' . escapeshellarg(base64_encode($options)), $descriptors, $pipes);
    $result = null;
    $ok = false;
    if (is_resource($process)) {
        $result = json_decode(stream_get_contents($pipes[1], 65536), true);
        fclose($pipes[1]);
        $ok = proc_close($process) === 0;
    }
    fclose($input);
    if (!$ok || !is_array($result)) restoreResult($raw, 422, 'Wiederherstellung fehlgeschlagen. Archiv, USB-Zuordnung und freien Speicher prüfen.');
    $state = $result['state'] ?? '';
    if ($state === 'needs_mapping') {
        if (!$raw) showMappingForm($result);
        if (strpos($_SERVER['HTTP_ACCEPT'] ?? '', 'application/json') === false) {
            restoreResult(true, 409, 'USB-Zuordnung erforderlich. Bitte die Wiederherstellung unter Dokumente erneut öffnen.');
        }
        header('Cache-Control: no-store');
        header('Content-Type: application/json; charset=UTF-8');
        exit(json_encode($result));
    }
    if ($state === 'deferred') restoreResult($raw, 200, 'Die gesamte Wiederherstellung wurde zurückgestellt.');
    if ($state !== 'applied') restoreResult($raw, 500, 'Unbekannte Antwort bei der Wiederherstellung.');
    $message = 'Sicherung wiederhergestellt. ';
    if (!empty($result['assigned'])) {
        $count = count($result['assigned']);
        $message .= ($count === 1 ? '1 von 1 Amp' : "$count von $count Amps") . ' zugeordnet (' .
            implode(', ', $result['assigned']) . '). ';
    }
    if (!empty($result['reserved'])) $message .= 'Für später reserviert: ' . implode(', ', $result['reserved']) . '. ';
    if (!empty($result['unplaced'])) $message .= 'Ohne reservierten Anschluss: ' . implode(', ', $result['unplaced']) . '. ';
    restoreResult($raw, 200, $message . 'Bitte die Audio-Konfiguration neu erzeugen und den Server neu starten.');
}

if (isset($_POST['music_upload'])){
    $uploaddir = '/media/Soundfiles/uploads/';
    $uploadfile = $uploaddir . basename($_FILES['userfile']['name']);

    if (move_uploaded_file($_FILES['userfile']['tmp_name'], $uploadfile)) {
        $CONTROL_INPUT="erfolgreich";
    } else {
        $CONTROL_INPUT="fehlgeschlagen!";
        echo $uploadfile;
    }
    header('Location: http://'.$_SERVER['SERVER_ADDR'].'/#mpd?result='.$CONTROL_INPUT);
}

echo isset($CONTROL_INPUT) ? $CONTROL_INPUT : '';
?>
