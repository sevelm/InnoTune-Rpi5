# Bausteine für das Pi-Image

Der Server-Updater wertet ausschließlich Änderungen unter `rootfs/` aus. Die Dateien in diesem Ordner gehören zur Vorbereitung eines Images.

- **Zentralplayer** · `make build/mpdvolplay` im Hauptverzeichnis baut [den aktuellen Helfer](central-player/mpdvolplay.c) für `/var/www/src/mpdvolplay`. Er gibt die HTTP-Anfrage nach dem Start der Wiedergabe frei und stellt die Mixerpegel nach Wiedergabeende wieder her. Die Quelle unter `rootfs/var/www/src/` dokumentiert den alten Stand. Beim Update bleibt die auf dem Gerät installierte Programmversion erhalten.
- **InnoPlay** · [Ankündigung über Avahi](innoplay/README.md) mit einer Kennung pro Board.
- **Loxone** · Der optionale [Adapter](loxone/gateway.py) stellt die eingerichteten Zonen für den klassischen Music Server bereit. Er verwendet Lyrion, Internetradio und lokale Favoriten. Die vorhandenen virtuellen Ausgänge funktionieren unabhängig vom Adapter. `python3 -B image/loxone/bundle.py` erstellt das Programm mit den im Skript angegebenen Versionen von wsproto und h11. Für den Betrieb die lokale IPv4-Adresse samt Netzpräfix mit `--address` angeben. Ohne `--tts-peer` ist die externe Spracherzeugung gesperrt. Der Dienst gehört ausschließlich ins lokale Netz.
- **Sprachausgabe** · [Textänderungen zur Priorität](voice-help.diff) für die Hilfe im Image. Die vorhandene Einstellung `noqueue` erlaubt einer Ansage, eine laufende Ansage zu unterbrechen.

Individuelle Einstellungen, aktivierte Fernwartungszugänge und private Schlüssel gehören nicht ins Verteilimage.
