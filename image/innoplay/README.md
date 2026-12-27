# InnoPlay im Raspberry-Pi-Image

Jedes Board erhält beim Start von Avahi eine eigene Kennung. Das erleichtert die Auswahl, wenn mehrere Kopien desselben Images im LAN laufen. Der Raspberry Pi nutzt den bestehenden Avahi-Dienst. Für die App bleiben die Lyrion-Suche und die Eingabe einer Adresse auch ohne diese Ergänzung möglich.

## Einmalig beim Erstellen des Images

Die beiden Dateien gehören ins Image. Der Anwendungs-Updater bleibt unverändert. Voraussetzung sind das vorhandene InnoControl-Webverzeichnis, Python 3 und Avahi. Die Pfade `/var/www/InnoControl/innoplay.json` und `/etc/avahi/services/innotune.service` sind für die generierten Daten reserviert. Vor dem ersten Einrichten prüfen, ob sie frei sind.

Im Verzeichnis mit diesen Dateien unter Linux ausführen.

```sh
python3 -I test_service.py
sudo install -D -m 0644 innoplay-service.py /usr/local/lib/innotune/innoplay-service.py
sudo install -D -m 0644 innoplay.conf /etc/systemd/system/avahi-daemon.service.d/innoplay.conf
sudo systemctl daemon-reload
sudo python3 -I /usr/local/lib/innotune/innoplay-service.py
```

Der letzte Befehl erzeugt die Ankündigung auf dem laufenden Pi. Beim nächsten Start erledigt das Avahi vor dem Einlesen seiner Dienste. Der Test arbeitet ausschließlich in einem temporären Verzeichnis.

## Prüfen

- Der Webserver liefert unter `/innoplay.json` den Produktnamen `InnoPlay` und eine 24-stellige hexadezimale Kennung.
- Die DNS-SD-Ankündigung `_innotune._tcp` enthält dieselbe Kennung, Port 9000 und den Pfad `/m/`.
- Bei einem weiteren Start mit unverändertem Board bleiben die Dateien unverändert. Auf einem anderen Board erzeugt das Skript beim Start eine neue Kennung aus der Seriennummer.
- Ist die Seriennummer ungültig, entfernt das Skript die generierten Dateien, damit kein altes Gerät angekündigt wird. Ein Fehler im Vorbereitungsschritt blockiert den Avahi-Start nicht.
- Die Kennung unterstützt die Wiedererkennung im lokalen Netz. Sie ist kein Anmeldenachweis.
