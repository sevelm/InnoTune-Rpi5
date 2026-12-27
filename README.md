# InnoTune für Raspberry Pi 5

<img src="docs/innotune.png" width="104" alt="InnoTune-Logo">

Dieses Repository enthält die InnoTune-Software für den Raspberry Pi 5 und ist die Quelle für die Versionsprüfung in InnoControl.

## Image und Updates

`V.2026.12.18-002` ist der Ausgangsstand für das Pi-5-Image mit KNX-USB, KNX-IP, Busmonitor, Systemüberwachung und überarbeiteter Sprachausgabe. Dieser Stand enthält einen neu kompilierten Audiohelfer. Für ältere Testimages ist ein gesonderter Abgleich erforderlich. Der Update-Knopf kann den Wechsel von `-001` auf `-002` nicht durchführen.

Der Update-Knopf vergleicht die Version in `version.txt` und übernimmt nur Änderungen an freigegebenen Programmdateien seit dem gespeicherten Git-Stand. Er installiert keine Systempakete und richtet keine Dienste ein. Änderungen etwa an `/etc/` stoppen das Update vor der ersten Änderung an den Programmdateien. Auch abweichende lokale Inhalte einer zu aktualisierenden Datei führen zum Abbruch.

## Fernwartung

Nach dem Update unter **Handbetrieb → System → Fernwartung** als Administrator die Gerätekennung wählen, dem Vollzugriff zustimmen und **Verbinden** drücken. Jeder InnoTune-Server mit diesem Pi-5-Update kann eine Anfrage stellen. Eine Voranmeldung ist nicht erforderlich. Beim ersten Mal dem Support die Kennung und die angezeigte Prüfnummer mitteilen. Der Support gleicht beide Angaben in der InnoTune-Übersicht ab und bestätigt die Anfrage. Die Seite kann sofort geschlossen werden. **Anfrage zurückziehen** beendet das Warten.

Die Einrichtung verwendet die vorhandenen Programme Python 3, OpenSSH und systemd. Der Pi erzeugt seine Schlüssel lokal. Die getrennten SSH-Dienste werden erst nach Bestätigung eingerichtet. Bereits eingerichtete Geräte verwenden ihre eigenen Schlüssel weiter. Die freigegebene Fernwartung erlaubt dem InnoTune-Support, per SSH mit Administratorrechten Dateien zu ändern, Programme zu installieren und Dienste zu verwalten. Ein Update allein gibt keinen Zugriff. Für bisher eingeschränkte Verbindungen zuerst **Trennen** oder **Anfrage zurückziehen** und dann den Vollzugriff ausdrücklich bestätigen. Der Zugriff bleibt bis zum Widerruf freigegeben, auch nach einem Neustart. **Trennen** beendet die Sitzungen und schaltet den automatischen Verbindungsaufbau aus. Die einmalige Zuordnung bleibt für eine erneute Freigabe erhalten.

Bei einem Fehler zeigt **Hinweis zur Fernwartung** den betroffenen Schritt und eine Empfehlung. Über **Diagnose kopieren** lassen sich Fehlercode, Status, Zeit und Version an den Support weitergeben. Es werden keine vollständigen Protokolle oder Zugangsdaten ausgegeben.

Ein Update allein aktiviert die Fernwartung nicht. Keine SD-Karte mit eingerichteter Fernwartung oder privaten Geräteschlüsseln als Auslieferungsimage verwenden.

## Netzwerk prüfen

Unter **Einstellungen → Netzwerk → Verbindung testen** prüft der Server die aktive Verbindung. Speichern oder Neustarten ist dafür nicht nötig. Der Test sendet jeweils zehn Pings an das IPv4-Gateway und an `8.8.8.8`. Parallel fragt er die System-Namensauflösung für `api.lms-community.org` ab. Der Test nutzt die aktuelle Route. Noch nicht gespeicherte Eingaben bleiben unberücksichtigt.

**Ergebnis kopieren** übernimmt die Uhrzeit, die Schnittstelle, die Testziele und die Messwerte für den Support. Bei Aussetzern die Messung während des Problems wiederholen. Einzelne Geräte begrenzen Ping-Antworten. Die DNS-Prüfung testet die Namensauflösung des Systems, einzelne DNS-Server werden dabei nicht separat abgefragt.

## Audio und Loxone

Bei Aufrufen von `/api/mpdvol.php` werden die angegebenen Zonenlautstärken vor dem Start der ausgewählten Playlist gespeichert. `id=2&v01=10&play=1` startet beispielsweise Playlist 2 mit 10 Prozent für InnoAmp 01. Nicht übergebene Lautstärken bleiben erhalten. Für getrennte Ausgänge kann der Aufruf zum Beispiel `lr05=1&v05=10&vr05=20` enthalten.

Die Quellenanpassung in InnoControl ist davon unabhängig. Die virtuellen Ausgänge für Lautstärke und Line-In verwenden weiterhin die bestehenden Schnittstellen. Der Zustand eines gedrückten Lautstärketasters liegt während der Laufzeit im RAM.

Unter [image/](image/) sind die gesondert ins Image übernommenen Komponenten dokumentiert. Der Update-Knopf ändert keine kompilierten Programme und aktiviert keinen Loxone Music Server.

## Serverupdate veröffentlichen

1. Den Unterschied unter [`rootfs/`](rootfs/) zum letzten freigegebenen Stand prüfen. Nur die von `product_file()` in [update-server.py](rootfs/usr/local/lib/innotune/update-server.py) unterstützten Dateien über den Update-Knopf verteilen. Systemänderungen für eine neue Image-Basis separat einplanen.
2. In [`version.txt`](version.txt) im Hauptverzeichnis die Version im Format `V.JJJJ.MM.TT-NNN` eintragen. Für den 10. Dezember 2026 lautet das erste Update `V.2026.12.10-001`, das zweite `V.2026.12.10-002`. Die Versionsdatei zusammen mit den fertigen Programmänderungen oder als letzten Commit auf `main` speichern.

Unter **Dokumente → Auf Updates prüfen** vergleicht InnoControl die veröffentlichte Nummer mit der installierten Version in `/var/www/version.txt`. Bei einer neueren Version zeigt **Update installieren** an, was zur Bestätigung ansteht. Nach erfolgreicher Installation trägt der Pi die neue Versionsnummer selbst ein.

Für ein neues Image den Commit ausliefern, der die gewünschte `version.txt` freigegeben hat. Beim Erstellen des Images die Versionsdatei nach `/var/www/version.txt` kopieren. In `/var/lib/innotune/server-update/installed.json` stehen unter `commit` die vollständige Git-Kennung dieses Commits und unter `version` der Text aus der Versionsdatei. Beide Dateien gehören `root:root` und haben die Rechte `0644`. Danach pflegt der Updater beide Angaben.

**InnoPlayMobile** verwendet denselben Update-Knopf. Für ein Mobile-Update genügt ein neuer Commit auf `master` im eigenen Repository. Der Pi vergleicht die Commit-Kennung mit dem installierten Skin. [https://github.com/sevelm/InnoPlayMobile](https://github.com/sevelm/InnoPlayMobile)

## Dateien

Unter [`rootfs/`](rootfs/) sind die Dateien so angeordnet wie auf dem Pi. Beispielsweise entspricht `rootfs/var/www/` dem Verzeichnis `/var/www/` auf dem Gerät. Ein fertiges SD-Karten-Image ist derzeit noch ausständig.

Bei der Erstinstallation benötigt das NetworkManager-Profil `/etc/NetworkManager/system-connections/innotune-lan-rescue.nmconnection` den Eigentümer `root:root` und die Rechte `0600`. Für die InnoTune-Regeln unter `/etc/sudoers.d/` gelten `root:root` und `0440`. Git speichert bei regulären Dateien nur das Ausführungsbit. `/etc/default/innotune` enthält die Standardwerte für eine Erstinstallation.

## Sprachausgabe

Für das Image mit `make build/ttsvolplay` den Helfer bauen und zusammen mit `sudoscript.sh` und `InnoControl/api/tts.php` aus demselben Stand ausliefern. Der Helfer gehört nach `/var/www/src/ttsvolplay`. Die Prüfung verwendet das vorhandene FFmpeg, PHP-cURL und das RAM-Verzeichnis `/run/innotune-php/`. Ein zusätzlicher Dienst ist nicht erforderlich.

Die bisherigen Loxone-Aufrufe über `/api/tts.php` bleiben gültig. Normale Ansagen warten aufeinander. Mit `noqueue` erhält die neue Ansage Vorrang und unterbricht die laufende Ansage, sobald die Aufnahme bereitsteht. Die HTTP-Antwort bestätigt in diesem Fall nur die Anforderung. Die Lautstärke für eine einzelne Zone hat Vorrang vor `vol_all`. Für getrennte Kanäle sind beispielsweise `vol_01=50/0` und `vol_01=squeeze/0` möglich.

InnoTune spielt vorhandene Aufnahmen aus `/media/Soundfiles/tts/` lokal ab. Nur bei fehlenden oder beschädigten Aufnahmen fragt es VoiceRSS per HTTPS an. Eine neue Datei ersetzt die bisherige erst nach erfolgreicher Prüfung. MPD aktualisiert bei Bedarf nur den betroffenen Eintrag. Der Test `python3 tests/tts.py` verwendet eine separate MPD-Instanz mit stummem Ausgang, simulierte Mixer und lokale Testserver für Lyrion und VoiceRSS.

## Systemüberwachung

Unter **Meldungen → Systemüberwachung** stehen die letzte Prüfung, aktuelle Störungen und die letzten zwölf Änderungen seit dem Start. Die Oberfläche lädt den Stand alle 30 Sekunden. Nach 150 Sekunden ohne neue Prüfung erscheint eine Warnung.

Für das Pi-5-Image die Dateien unter `rootfs/etc/systemd/system/` und `rootfs/etc/logrotate.d/` mit ausliefern und `innotune-watchdog.timer`, `logrotate.timer` sowie `xplhub.service` aktivieren. Das Skript `/etc/NetworkManager/dispatcher.d/80-innotune-xpl` benötigt `root:root` und `0755`. Die frühere Datei `/etc/cron.d/innotune` entfällt. Diese Systemdateien erfordern beim Wechsel von einem älteren Image eine gesonderte Umstellung. Der TXT-Updater akzeptiert nur die freigegebenen Programmverzeichnisse.

- Der Timer startet nach 90 Sekunden und prüft dann ungefähr jede Minute. Der aktuelle Stand liegt unter `/run/innotune/watchdog.json` im RAM. InnoTune rotiert nur eigene Protokolle mit sieben Archivständen.
- Nach drei aufeinanderfolgenden Fehlern ist pro Durchlauf höchstens ein gezielter Reparaturversuch möglich. Pro Prüfpunkt gelten mindestens drei Minuten Abstand und höchstens drei Versuche je Stunde. Während der ersten fünf Minuten, bei laufender Wartung, einem schreibgeschützten System oder aktuell erkannter Unterspannung setzt der Watchdog seine Reparaturen aus. Unmittelbar vor einem Eingriff prüft er die Spannung nochmals. Fehlt der Messwert, fällt der Eingriff aus.
- Ein manueller Lyrion-Stopp in InnoControl bleibt bis zum Start über die Oberfläche, zur erneuten Player-Einrichtung oder zum Neustart erhalten. Ein ruhiger KNX-Bus löst keinen Neustart aus. Bei fehlender Verbindung prüft der Dienst KNX-Empfang und Rückmeldungen getrennt. Nur bereits in diesem Lauf erkannte USB-Karten lösen beim Abziehen einen Alarm aus. Fehlende Zuordnungen erscheinen in der Übersicht.
- InnoTune kann ohne Loxone laufen. Die Überwachung fragt weder einen Miniserver noch ein Internetziel oder Gateway ab. Sie prüft bei lokalem Netz das Platzhalterbild der eigenen HTTP-Schnittstelle.
- Der lokale xPL-Hub benötigt eine IPv4-Adresse auf `eth0`. Kommt die Verbindung erst nach dem Booten zustande, fordert NetworkManager den Start des inaktiven Hubs direkt an. Ein laufender Hub bleibt dabei unberührt. Der Watchdog prüft den Hub auf UDP-Port 3865 und kann ihn auch bei gestopptem Lyrion oder ausgeschaltetem Lyrion-Autostart wiederherstellen. Ein ausdrücklich deaktivierter xPL-Dienst bleibt deaktiviert.
- Ein Start ohne Netzwerk ist zulässig. Der Verlust einer zuvor erkannten Verbindung führt zu einem Hinweis. Im Offline-Betrieb warten die Prüfungen für AirPlay, Spotify und xPL. KNX über USB, MPD und die lokale Lyrion-Steuerung werden weiter geprüft. Bei eingerichtetem KNX-IP weist die Oberfläche auf ein fehlendes lokales Netz hin.
- Ein stehender Wiedergabezähler löst einen Hinweis aus. Aktive Line-In-Verbindungen werden wie bisher nach rund zwei Stunden neu synchronisiert. Die Prüfung kontrolliert lokale Schnittstellen und Prozesse. Sie kann weder hörbaren Ton noch die tatsächliche Lüfterdrehzahl oder die Verarbeitung im externen KNX- oder Loxone-Gerät bestätigen.
- Mit `sudo python3 -I /usr/local/lib/innotune/watchdog.py --check` lässt sich ein Durchlauf ohne Reparaturen und ohne Änderung der Statusdatei ausführen. `systemctl status innotune-watchdog.timer` zeigt den nächsten Lauf, `journalctl -b -u innotune-watchdog.service` die Ereignisse. Der Hardware-Watchdog des Pi bleibt unabhängig davon aktiv.

## Native Helfer bauen

Auf **Raspberry Pi OS 64 Bit** benötigen die C-Helfer GCC und Make (`build-essential`), `libasound2-dev`, `libmpdclient-dev` und für die GPIO-Helfer WiringPi mit Header und Bibliothek. Der Referenzserver nutzt WiringPi 3.20. [https://github.com/WiringPi/WiringPi/releases](https://github.com/WiringPi/WiringPi/releases)

Im Projektverzeichnis kompiliert `make -j4` die Audio-, Netzwerk- und GPIO-Helfer aus `rootfs/var/www/src/`. Für einen einzelnen Helfer genügt beispielsweise `make build/playmonitor`. Die Ergebnisse liegen unter `build/` und `build/gpio/`. Die vorhandenen Startskripte erwarten auch die drei GPIO-Programme `readCoding`, `mutecard` und `fanreg` direkt unter `/var/www/src/`.

## Weitere Komponenten

- Die historischen Loxone-Beispieldateien werden separat verteilt. Die Downloads in InnoControl bleiben über die InnoTune-Website erreichbar. [https://www.innotune.at/download](https://www.innotune.at/download)
- InnoControl verwendet Lighttpd, PHP und NetworkManager. Die Wiedergabe nutzt je nach Quelle ALSA, MPD/MPC, Lyrion mit Squeezelite, Shairport Sync mit NQPTP oder librespot.
- Lighttpd verwendet `/var/www/InnoControl` als `server.document-root` und verbindet sich per FastCGI mit dem Socket von `innotune-php.service`.
- Für eine Erstinstallation benötigt der Webdienst Schreibzugriff auf `/var/www/upload_download` und `/var/www/InnoControl/log`. MPD verwendet `/media/` für Musik und `/var/lib/mpd/playlists` für Playlists. Die Webaktion **Audio-Konfiguration erzeugen** erstellt die Ausgänge aus den Zonenprofilen.
- Die Racksteuerung verwendet WiringPi. Für den Temperaturfühler am I²C-Bus benötigt das mitgelieferte Python-Sensormodul auch die Pakete `python3-smbus` und `python3-spidev`.
- Im Rack benötigt der Fühler einen aktivierten I²C-Bus (`dtparam=i2c_arm=on`). Die Freigabe des Lüfterrelais liegt gerätebezogen unter `/etc/innotune/rack-relay-enabled`.
- KNX verwendet die Debian-Pakete `knxd` und `knxd-tools`. Der separate Dienst `/usr/sbin/xplhub` stammt aus **xPL4Linux (xPLLib)** von Gerald R. Duprey Jr. Das Quellarchiv des Referenzservers hat die SHA-256-Prüfsumme `8cc4ca6545ca0387330643a7d8df77c4dc433e3a5c3308a7727571766f2c19c7`.
- Die mobile Bedienoberfläche für Lyrion wird im Projekt InnoPlayMobile gepflegt. [https://github.com/sevelm/InnoPlayMobile](https://github.com/sevelm/InnoPlayMobile)

## Kontakt

- InnoTune · [https://www.innotune.at](https://www.innotune.at)
- Fehler und Rückmeldungen zum Pi 5 · [https://github.com/sevelm/InnoTune-Rpi5/issues](https://github.com/sevelm/InnoTune-Rpi5/issues)
- Updates für das bisherige Tinkerboard-System · [https://github.com/sevelm/InnoTune](https://github.com/sevelm/InnoTune)

Das Logo stammt aus InnoControl. [https://github.com/sevelm/InnoTune/blob/f9273f283d33e3fe7f3a6c761786623a00d52df7/webif/InnoControl/images/loginlogo.png](https://github.com/sevelm/InnoTune/blob/f9273f283d33e3fe7f3a6c761786623a00d52df7/webif/InnoControl/images/loginlogo.png)
