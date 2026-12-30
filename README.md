# 🌦️ TrueNAS SDR Weather Dashboard (433 / 868 MHz)

Ein modernes, vollständig lokal laufendes Wetter-Dashboard für **TrueNAS SCALE** und Docker. Es empfängt Wetterdaten über einen USB-SDR-Stick (`rtl_433`), speichert alle Messwerte dauerhaft in einer SQLite-Datenbank und visualisiert sie in einer responsiven Weboberfläche – **zweisprachig (Deutsch & Englisch)** und komplett ohne Cloud-Zwang.

---

## ✨ Highlights & Funktionen

### 📡 Empfang & Vorhersage
* **SDR-Live-Empfang (`rtl_433`):** Unterstützt u. a. **Bresser 5-in-1 / 6-in-1 / 7-in-1**, Ambient Weather, Fine Offset, TFA Dostmann und weitere 433/868-MHz-Sensoren.
* **Intelligente Offline-Prognose:** Berechnet aus Lufttemperatur, Taupunkt-Abstand, Luftfeuchte und 3-Stunden-Trends automatisch Regenrisiko, Nebelneigung, Bodenfrost- sowie Starkwindwarnungen.
* **7-Tage DWD Online-Vorhersage (optional):** Per Klick abrufbare 7-Tage-Vorhersage des Deutschen Wetterdienstes (**DWD ICON-Modell** via Open-Meteo) inkl. Luftdruck (hPa), Regenwahrscheinlichkeit und Böen für den gespeicherten Standort.

### 📊 Visualisierung & Einheiten
* **Live-Kacheln & Verlaufsdiagramme (`Chart.js`):** Temperatur, gefühlte Temperatur, Taupunkt, Luftfeuchte, Wind & Böen, Niederschlag, **UV-Index** (mit WHO-Farbskala) sowie **mehrfarbige 16-Sektoren-Windrose**.
* **Flexible Zeiträume & Vollbild-Zoom:** `24 Stunden`, `7 Tage`, `14 Tage`, `30 Tage`, `1 Jahr` sowie **`Gesamt` (All Time)** – jedes Diagramm lässt sich per Klick im Vollbild vergrößern.
* **4 Einheiten-Systeme:**
  * **Metrisch** (`m/s`, `°C`, `mm • l/m²`)
  * **Maritim** (`Beaufort / Knoten`, `°C`, `mm • l/m²`)
  * **Standard** (`km/h`, `°C`, `mm • l/m²`)
  * **Imperial** (`mph`, `°F`, `in`)
* **28 Farb-Themes, eigene Hintergründe & flexibles Layout:** Frei wählbare Tag-/Nacht-Themes für den Automatik-Modus, Server-Upload für eigene Hintergrundbilder (`/data/backgrounds`), 11 Farbverläufe, animierte Effekte (Lichtpartikel & sanfte Farb-Bewegung), frei anpassbare Kachel- und Schaltflächenfarben, 3 Kachelgrößen (Klein / Mittel / Groß), Drag-&-Drop-Sortierung sowie verschiebbare und in der Größe veränderbare Pop-up-Fenster.

### ⚙️ Komfort-Einstellungen & Datensicherung
* **Zweisprachige Oberfläche (DE / EN):** Lokale Sofort-Umschaltung zwischen Deutsch und Englisch (inkl. automatischer Browsersprachen-Erkennung).
* **Station & Interaktive Standort-Karte:** Stationsname, Sensor-Label, Export-Dateiname und Koordinaten lassen sich direkt über eine eingebettete **OpenStreetMap-Karte** oder per Browser-GPS festlegen.
* **Stationserkennung & Sensor-Filter:** Automatische Erkennung empfangener Funk-IDs samt Live-Rohdaten-Protokoll (`JSON`) zum Ausfiltern von Nachbar-Stationen.
* **🏆 Wetter-Chronik (Rekorde):** Automatische Übersicht aller historischen Extremwerte (Kälte-, Hitze-, Böen-, Feuchte- und UV-Rekorde) mit Datum & Uhrzeit.
* **🔔 Push-Benachrichtigungen:** Konfigurierbare Webhooks (z. B. für **ntfy.sh**, Home Assistant oder Discord) bei Frost, Starkwind oder schwacher Sensor-Batterie.
* **💾 Komplett-Backup & CSV-Export:** 1-Klick-Sicherung (`.zip` inkl. SQLite-Datenbank, Server-Konfiguration und Browser-Layout) sowie `.csv`-Export mit automatischem Zeitstempel – plus tägliche automatische Server-Backups (7 Tage Aufbewahrung).

---


### 🔌 Unterstützte SDR-Hardware
* **RTL-SDR USB-Sticks (RTL2832U / Blog V3 & V4 / Nooelec):** Funktionieren sofort **100 % Plug & Play** nach dem Einstecken in TrueNAS (`SDR Device = 0`).
* **SDRplay (RSP1 / RSP1A / RSPdx / RSPduo):** Aufgrund der proprietären SDRplay-Treiber wird die Nutzung über einen bestehenden **OpenWebRX+-Container** (`OWRX_CONTAINER`) oder ein eigenes Image mit installiertem SDRplay-API/SoapySDR-Modul empfohlen.

## 🚀 Installation (Docker / TrueNAS SCALE)

1. Repository klonen:
   ```bash
   git clone https://github.com/jensgrapentin/sdr-weather-dashboard.git
   cd wetter-dashboard
   ```
2. Container bauen und starten:
   ```bash
   docker compose up -d --build
   ```
3. Dashboard im Browser unter `http://<TRUENAS-IP>:8074` öffnen.

*(Hinweis: Im `docker-compose.yml` muss der USB-Pfad deines SDR-Sticks, z. B. `/dev/bus/usb`, durchgereicht sein.)*


---

## 👨‍💻 Version & Entwickler

* **Version:** `1.0.0`
* **Entwickler:** Jens Grapentin ([GitHub @jensgrapentin](https://github.com))
* **Lizenz:** MIT License
* **Quellcode & Issues:** [https://github.com](https://github.com)
