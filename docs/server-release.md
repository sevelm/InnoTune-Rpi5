# Serverupdate für den Pi 5 veröffentlichen

Ein stabiles GitHub-Release erhält einen Tag `vX.Y.Z` und genau ein passendes Paket `innotune-rpi5_X.Y.Z_arm64.deb`. Der Pi prüft Größe und den von GitHub gelieferten SHA-256-Digest. Der Klick bestätigt genau diese Version. Bei einem jüngeren Release ist eine erneute Bestätigung erforderlich.

1. In einem vollständigen Checkout unter Debian die Programmänderungen prüfen, testen und den vorgesehenen Commit lokal als `vX.Y.Z` markieren.
2. Ein leeres Ausgabeverzeichnis anlegen. Mit `python3 tools/build-server-release.py BASISCOMMIT X.Y.Z AUSGABEVERZEICHNIS` das Paket bauen. Als `BASISCOMMIT` für alle Releases denselben ausgelieferten Stand mit dem gemeinsamen Updater verwenden. Git und `dpkg-deb` werden benötigt.
3. Das Paket auf einem Testgerät mit bestehender Konfiguration überprüfen. Tag und Paket als stabiles Release im Pi-Repository veröffentlichen und die GitHub-Release-Eigenschaft „Latest“ setzen. [https://github.com/sevelm/InnoTune-Rpi5/releases](https://github.com/sevelm/InnoTune-Rpi5/releases)

Das Paket umfasst die seit der Basis oder einem früheren stabilen Release geänderten Webdateien, InnoTune-Shell-/Python-Programme und Audiovorlagen. Es enthält keine Installationsskripte. Dateien mit unbekanntem lokalem Inhalt unterbrechen das Update vor der Installation. Die Anwendung schreibt ihre Versionsnummer nach erfolgreicher Installation. Das Paket eignet sich für bestehende Pi-Installationen. Neue Systemabhängigkeiten, Änderungen an Diensten oder kompilierten Helfern und Datenmigrationen erfordern eine eigene Prüfung bei der Release-Erstellung.
