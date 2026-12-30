**Installation (Windows 10 oder 11)**

1. `Allokations-Navigator-Setup.exe` herunterladen und doppelklicken.
2. Meldet Windows „Der Computer wurde durch Windows geschützt“: *Weitere Informationen* → *Trotzdem ausführen*. Das Programm ist nicht digital signiert, deshalb kennt Windows den Herausgeber nicht. Vorher die Prüfsumme vergleichen: in PowerShell `Get-FileHash .\Allokations-Navigator-Setup.exe` ausführen; der Wert muss dem unten bei der Datei angezeigten `sha256` entsprechen.
3. Beim ersten Start den bisherigen Projektordner übernehmen oder den FRED-Schlüssel eintragen, dann auf *Neue Daten laden* klicken.

Updates einfach darüber installieren. Daten, Portfolio und Schlüssel bleiben erhalten.

Die Daten lädst du nach dem Update einmal neu, damit die Ergebnisse zur neuen Rechnung passen.

**Wichtig:** Version 0.2.1 bitte nicht mehr verwenden. Sie zählte einen fehlenden Monatskurs als null und rechnete bei Infrastruktur mit falschen Kursen.

**Neu seit 0.2.1**

- Auftragsliste mit Beträgen, auch für Ein- und Auszahlungen, mit Quoten, Ausschlüssen und Notreserve
- Vier Anlegerprofile mit Vorschlag und Warnung, wenn ein Rückgang deine eigene Grenze überschreiten kann
- Einzelne Fonds eintragen oder den Depotauszug der Bank einlesen
- „Mein Verlauf“: eigene Rendite ohne Zahlungen, Vergleich mit der Basis, mehrere Mandate
- Rechenfehler behoben: Datenlücken in Kursen und Makroreihen, Rückgang ab Startkapital
- Neue Oberfläche und Erklärvideo

**Grenzen:** Die Makro-Anpassung brachte im Rückblick keinen belegten Mehrwert gegenüber der Basis. Das Programm rechnet ohne Steuern und ist keine Anlageberatung.
