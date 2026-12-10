# InnoTune für Raspberry Pi 5

<img src="docs/innotune.png" width="104" alt="InnoTune-Logo">

Dieses Repository enthält die InnoTune-Software für den Raspberry Pi 5 und ist die Quelle für die Versionsprüfung in InnoControl.

## Updates prüfen

Unter **Dokumente → Auf Updates prüfen** prüft InnoControl zwei Komponenten. Für den Server vergleicht es die installierte Version mit dem letzten stabilen Pi-5-Release. Für die mobile Oberfläche vergleicht es den installierten Stand mit dem aktuellen Commit auf `master` im eigenen InnoPlayMobile-Repository.

Wenn ein Update verfügbar ist, zeigt **Update installieren** die betroffenen Komponenten zur Bestätigung an. Auch ein reines InnoPlayMobile-Update lässt sich so installieren. Bei lokalen Abweichungen im Skin meldet der Vorgang einen Fehler. Die mobile Oberfläche führt über ihren Menüpunkt **Update** zur selben Prüfung.

Die Adresse `/m/` bleibt für alle Mobile-Versionen gleich. Intern wählt Lyrion beim Aufruf die aktuelle HTML-Datei anhand ihres Inhaltshashes aus. Auch die Skriptadresse von `mf7.js` enthält ihren Inhaltshash, damit der Browser nach der Aktualisierung die richtige Version lädt.

Der erste erfasste Serverstand trägt die Version `0.1.0`. Für Serverupdates wird ein stabiles Release mit Installationspaket veröffentlicht. [Server-Release vorbereiten](docs/server-release.md)

Freigegebene Versionen mit ihren Änderungen findest du unter [https://github.com/sevelm/InnoTune-Rpi5/releases](https://github.com/sevelm/InnoTune-Rpi5/releases).

## Dateien

Unter [`rootfs/`](rootfs/) sind die Dateien so angeordnet wie auf dem Pi. Beispielsweise entspricht `rootfs/var/www/` dem Verzeichnis `/var/www/` auf dem Gerät. Ein fertiges SD-Karten-Image ist derzeit noch ausständig.

Beim Paketbau sind die Dateirechte ausdrücklich zu setzen. Das NetworkManager-Profil `/etc/NetworkManager/system-connections/innotune-lan-rescue.nmconnection` benötigt `root:root` und `0600`, die sudo-Regel `/etc/sudoers.d/innotune` benötigt `root:root` und `0440`. Git speichert bei regulären Dateien nur das Ausführungsbit. `/etc/default/innotune` enthält die Standardwerte für eine Erstinstallation. Das Updatepaket muss lokale Anpassungen an dieser Datei erhalten.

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
