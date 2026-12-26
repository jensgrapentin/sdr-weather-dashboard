# SDR Weather Dashboard (100% Local)

Lokales, datenschutzfreundliches Wetter-Dashboard für 433/868-MHz-Wetterstationen (z. B. Bresser 6-in-1, TFA, LaCrosse) mit RTL-SDR oder SDRplay über `rtl_433`.

## Features
- 100 % lokal im Heimnetz (inkl. lokal gehosteter Chart.js-Bibliothek, keine externen Requests)
- SQLite-Langzeitspeicher mit automatischem täglichem Backup (14 Tage) & CSV-Export
- Zeitachsen: 24h, 7 Tage, 14 Tage, 30 Tage, 1 Jahr + Klick-Zoom-Detailansicht
- Automatische Tag-/Nacht-Umschaltung nach Sonnenstand + 5 wählbare Themes
- Frei verschiebbare Widgets per Drag & Drop (Desktop & Smartphone-Touch)
- Optionale OpenWebRX+-Koexistenz (`OWRX_CONTAINER` & `OWRX_URL`)
