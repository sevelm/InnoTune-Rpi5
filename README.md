# InnoTune für Raspberry Pi 5

<img src="docs/innotune.png" width="104" alt="InnoTune-Logo">

Dieses Repository enthält die InnoTune-Software für den Raspberry Pi 5 und ist die Quelle für die Versionsprüfung in InnoControl.

## Serverupdate veröffentlichen

1. Die geänderten Programmdateien unter [`rootfs/`](rootfs/) auf dem Branch `main` einchecken.
2. In [`version.txt`](version.txt) im Hauptverzeichnis die Version im Format `V.JJJJ.MM.TT-NNN` eintragen. Für den 10. Dezember 2026 lautet das erste Update `V.2026.12.10-001`, das zweite `V.2026.12.10-002`. Die Versionsdatei zusammen mit den fertigen Programmänderungen oder als letzten Commit auf `main` speichern.

Unter **Dokumente → Auf Updates prüfen** vergleicht InnoControl die veröffentlichte Nummer mit der installierten Version in `/var/www/version.txt`. Bei einer neueren Version zeigt **Update installieren** an, was zur Bestätigung ansteht. Nach erfolgreicher Installation trägt der Pi die neue Versionsnummer selbst ein.

Für ein neues Image den Commit ausliefern, der die gewünschte `version.txt` freigegeben hat. Beim Erstellen des Images die Versionsdatei nach `/var/www/version.txt` kopieren. In `/var/lib/innotune/server-update/installed.json` stehen unter `commit` die vollständige Git-Kennung dieses Commits und unter `version` der Text aus der Versionsdatei. Beide Dateien gehören `root:root` und haben die Rechte `0644`. Danach pflegt der Updater beide Angaben.

**InnoPlayMobile** verwendet denselben Update-Knopf. Für ein Mobile-Update genügt ein neuer Commit auf `master` im eigenen Repository. Der Pi vergleicht die Commit-Kennung mit dem installierten Skin. [https://github.com/sevelm/InnoPlayMobile](https://github.com/sevelm/InnoPlayMobile)

## Dateien

Unter [`rootfs/`](rootfs/) sind die Dateien so angeordnet wie auf dem Pi. Beispielsweise entspricht `rootfs/var/www/` dem Verzeichnis `/var/www/` auf dem Gerät. Ein fertiges SD-Karten-Image ist derzeit noch ausständig.

Bei der Erstinstallation benötigt das NetworkManager-Profil `/etc/NetworkManager/system-connections/innotune-lan-rescue.nmconnection` den Eigentümer `root:root` und die Rechte `0600`. Für die InnoTune-Regeln unter `/etc/sudoers.d/` gelten `root:root` und `0440`. Git speichert bei regulären Dateien nur das Ausführungsbit. `/etc/default/innotune` enthält die Standardwerte für eine Erstinstallation.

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
