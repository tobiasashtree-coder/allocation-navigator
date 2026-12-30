# Allokations-Navigator

Strategisches Asset-Allocation-Tool nach Ray Dalios Zyklenlogik: Es bestimmt monatlich das
makroökonomische Regime und leitet daraus Empfehlungen für 18 Assetklassen ab. Basiswährung
EUR, umstellbar auf USD, CHF, GBP. Spezifikation: [`docs/SPEC.md`](docs/SPEC.md).

**So entsteht ein Gewicht:** Basis (Risikoparität) plus Abweichung nach dem Regime. Methode A
(Makrodaten der USA und der Eurozone) gibt die Richtung vor, die Übereinstimmung mit Methode B
(statistisches Modell, USA) die Stärke. Wie stark das Umfeld wirkt, ist in drei Stufen wählbar und
abschaltbar. Vier Anlegerprofile (Defensiv bis Offensiv) passen die Basis an Verlustgrenze,
Renditewunsch und Anlagedauer an. Jedes Zielgewicht lässt sich ohne Rest auf Basis und Umfelder
zurückführen. Der langfristige Schuldenzyklus läuft als Vergleichsvariante mit.

**Stand:** Meilensteine M0 bis M8 gebaut und getestet, Empfehlungskette am 28.12.2026 nach
unabhängiger Prüfung umgebaut. Abnahmen, Prüfpunkte und Backtest:
[`docs/checkpoints/`](docs/checkpoints/).

Das Tool liefert Analysen für die eigene Entscheidungsfindung, keine Anlageberatung.
Mit den voreingestellten Kursquellen ist es für private Nutzung gedacht. Family Offices und
Stiftungen brauchen eigene Datenrechte und können dafür
[eigene Kursdateien](#dateien-die-du-von-hand-ablegen-kannst) verwenden.
**Im Backtest brachte die Regime-Steuerung auf keiner Stufe einen belegten Mehrwert gegenüber der
Basis** (Placebo-p-Wert 0,38 bis 0,54, siehe
[`docs/checkpoints/Signale-2026-12-29.md`](docs/checkpoints/Signale-2026-12-29.md)).

## Windows-Anwendung (empfohlen)

1. Unter [Releases](https://github.com/tobiasashtree-coder/allocation-navigator/releases) die
   Datei `Allokations-Navigator-Setup.exe` herunterladen und doppelklicken. Meldet Windows „Der
   Computer wurde durch Windows geschützt“: *Weitere Informationen* → *Trotzdem ausführen* (das
   Programm ist nicht digital signiert). Vorher die Prüfsumme vergleichen: In PowerShell zeigt
   `Get-FileHash .\Allokations-Navigator-Setup.exe` denselben Wert wie `sha256` neben der Datei.
2. Das Programm öffnet sich in einem eigenen Fenster. Beim ersten Start den bisherigen
   Projektordner übernehmen (Schlüssel, Portfolio, Daten) oder den FRED-Schlüssel eintragen.
3. Einmal im Monat auf **Neue Daten laden** klicken. Der Fortschritt steht oben im Fenster; der
   Lauf lässt sich dort abbrechen.
4. Unter **Mein Profil** Verlustgrenze, Renditewunsch und Anlagedauer angeben und das Profil
   festlegen. Dort lassen sich auch einzelne Anlagen ausschließen und Aktien nach Marktgröße
   verteilen, kleine Positionen zusammenlegen und die Basiswährung wählen. Beim ersten Start fragt
   die Übersicht nach Profil, Umsetzung und Makro-Einfluss.
   Mindest- und Höchstquoten aus einer Anlagerichtlinie gehören ebenfalls dorthin.
   Für die Auftragsliste jeden Monat die aktuellen Werte aus dem Depot eintragen.
   Ausgeführte Aufträge tippst du in der Übersicht einzeln an oder übernimmst alle auf einmal.
   Mehrere Vermögen führst du links unter **Mandate und Depots**; ein Lauf rechnet alle.
5. Unter **So funktioniert es** erklärt ein Video Methode, Zielgewichte und Ergebnis.

Terminal, Python und uv sind dafür nicht nötig. Daten, Portfolio, Berichte und Schlüssel liegen
unter `%LOCALAPPDATA%\Allokations-Navigator` und bleiben bei Updates und bei der Deinstallation
erhalten. Ein Update ist einfach die neue Installationsdatei. Geänderte Dateien in `config`
bleiben bestehen; bringt ein Update dort eine neue Fassung, wird die eigene daneben gesichert.

Neue Installationsdatei bauen: Versionsnummer in `pyproject.toml` und
`src/navigator/__init__.py` erhöhen, dann *Actions → Windows-App → Run workflow*.

## Kurzanleitung: der Monatslauf (Terminal)

Einmal im Monat, nach dem Monatsende:

```bash
uv run navigator monthly        # Datenabruf, Validierung, Regime, Schuldenzyklus, Empfehlung, Bericht
uv run navigator dashboard      # Ergebnis ansehen: http://localhost:8501
```

Unter Windows genügt ein Doppelklick auf **`Monatslauf.bat`** und danach auf
**`Dashboard.bat`** im Projektordner.

**Dein Portfolio:** im Dashboard unter *Übersicht → Mein Portfolio* je Klasse den heutigen Wert
eintragen und speichern. Danach zeigen Dashboard und Monatsbericht, ob Handlungsbedarf besteht
und was zu kaufen oder zu verkaufen ist. Die Auftragsliste
lässt sich als CSV speichern, und zu jeder Klasse steht ein Beispielfonds mit ISIN. Die Datei
`portfolio.csv` bleibt auf deinem Rechner.

**Mehrere Fonds je Klasse:** Unter *Mein Portfolio → Einzelne Fonds* trägst du jeden Fonds einzeln ein
oder liest den Depotauszug deiner Bank ein (CSV oder Excel mit ISIN oder Name und Wert). Das Programm
addiert je Klasse, merkt sich die Zuordnung und nennt in den Aufträgen deinen eigenen Fonds.

**Dein Ergebnis:** Trägst du die Werte einmal im Monat ein, zeigt *Mein Verlauf* deine Rendite ohne
Ein- und Auszahlungen und den Vergleich mit der Basis deines Profils. Bei mehreren Mandaten steht dort
auch die Gesamtsicht.

`navigator monthly` läuft ohne Eingriffe durch. Am Ende steht je Schritt der Status
(`ok`, `Warnung`, `Fehler`, `übersprungen`). Scheitert ein Schritt, laufen die übrigen weiter,
soweit sie nicht auf ihm aufbauen. Ohne erfolgreichen Datenabruf entfallen alle Auswertungen,
damit nie alte Daten als neu erscheinen. Der Rückgabewert ist 1, wenn ein Schritt
gescheitert ist.

| Ergebnis | Inhalt |
| --- | --- |
| `reports/monthly_latest.md` und `.html` | Monatsbericht: Lage in Klartext, **empfohlene Gewichtung zum Stichtag** mit Ampel, Begründung und Änderung zum Vormonat, Umschichtungsliste, Regime, Schuldenzyklus, Ablauf |
| `reports/monthly/<Stichtag>.md` | Archiv der Monatsberichte |
| `reports/recommend_latest.md`, `recommend_targets.csv` | Empfehlung im Detail mit Zerlegung, alle Varianten; CSV öffnet direkt in deutschem Excel |
| `reports/validation_latest.html` | Datenqualität |
| `reports/regime_a_latest.md`, `regime_b_latest.md`, `debt_latest.md` | Regime und Schuldenzyklus im Detail |

Optionen: `--asof 31.10.2026` (Stichtag, auch `2026-10-31`), `--backtest` (Backtest
mitrechnen, einige Minuten), `--simulations 0` (Gegenprobe mit Optimierer weglassen). `navigator report` schreibt den
Monatsbericht aus den vorhandenen Ergebnissen neu, ohne etwas neu zu rechnen.

**Stichtag** ist das letzte Monatsende: Viele Reihen erscheinen nur monatlich.

### Automatisch jeden Monat (Windows)

In der Aufgabenplanung eine Aufgabe anlegen, z. B. am 3. jedes Monats um 7 Uhr:

- Programm: `powershell.exe`
- Argumente: `-NoProfile -Command "cd 'C:\Pfad\zum\allocation-navigator'; uv run navigator monthly *> reports\monthly_log.txt"`

Unter macOS/Linux entsprechend per `cron`:
`0 7 3 * * cd ~/allocation-navigator && uv run navigator monthly > reports/monthly_log.txt 2>&1`

## Einzelne Schritte

```bash
uv run navigator data update                      # Daten laden
uv run navigator data validate                    # Datenqualität prüfen
uv run navigator regime run --method both         # Regime nach Methode A und B
uv run navigator debt run                         # langfristiger Schuldenzyklus
uv run navigator recommend [--portfolio ist.csv]  # Empfehlung; Portfolio sonst aus portfolio.csv
uv run navigator backtest                         # Backtest aller Vergleichsstrategien (einige Minuten)
uv run navigator dashboard                        # Dashboard mit neun Seiten und Erklärvideo
```

Die Portfolio-Datei hat die Spalten `Klasse;Betrag` (oder `Gewicht`), mit Klassennamen wie im
Bericht oder Kürzeln aus `config/universe.yaml`. Semikolon, Komma und Tabulator, deutsche und
englische Zahlen funktionieren; unbekannte Klassen meldet das Tool als Fehler. Eine Zeile
`Notreserve` hält Geld zurück, das nicht angelegt werden soll; sie zählt nirgends mit. Umgeschichtet
wird erst ab 2 Prozentpunkten Abstand zum Ziel, höchstens 20 % des Portfolios je Quartal; wer schneller
umstellen will, wählt „Auf einmal“. Ist dein Bestand deutlich riskanter als das Ziel, warnt das Tool.
Für Entnahmen, Ausschüttungen und neues Geld gibt es „Ein- oder Auszahlung planen“. Mehrere Depots
oder Mandate legst du links unter „Mandate und Depots“ an; jedes hat eigenes Profil, Portfolio und
eigene Berichte. Auf der Kommandozeile wählt `NAVIGATOR_MANDATE=m1` das erste weitere Mandat.

Im Dashboard ändern die *Experteneinstellungen* (Methode, Schuldenzyklus, Basis, Tracking Error,
Basiswährung) nie die Konfiguration; sie werden als **Szenario** gerechnet und so
gekennzeichnet. Beenden mit dem Knopf „Programm beenden“ oder Strg + C im Terminal (das
Schließen des Browser-Tabs reicht nicht).

## Einrichten

Voraussetzung: [uv](https://docs.astral.sh/uv/) (installiert auch Python 3.12).

```bash
git clone https://github.com/tobiasashtree-coder/allocation-navigator.git   # oder ZIP von GitHub entpacken
cd allocation-navigator                                                      # Pfade mit Leerzeichen in Anführungszeichen
uv sync --all-groups
uv run navigator --help
```

API-Keys: `.env.example` nach `.env` kopieren und eintragen. `.env` wird nie eingecheckt.

| Key | Wofür | Pflicht |
| --- | --- | --- |
| `FRED_API_KEY` | US-Makrodaten mit Datenständen zu früheren Zeitpunkten (ALFRED) | ja |
| `TIINGO_API_KEY` | Zweitquelle für US-Fonds und ETFs (Kreuzprüfung) | empfohlen |

## Daten laden und prüfen

```bash
uv run navigator config check            # Konfiguration prüfen, Hash anzeigen
uv run navigator data sources --probe    # jede Reihe bei jeder Quelle abrufen (Ticker, IDs, Startdaten)
uv run navigator data update             # alle Reihen laden, Point-in-Time-Speicher pflegen, Snapshot
uv run navigator data validate           # Validierungsbericht nach reports/validation_latest.html
```

Ohne Netz und Keys lässt sich der Ablauf mit synthetischen Daten ausprobieren:

```bash
uv run navigator data update --demo
uv run navigator data validate --demo
```

Demo-Daten sind Zufallsreihen. Sie liegen getrennt in `data_demo/` und `reports_demo/` und
sagen nichts über echte Märkte aus.

### Über GitHub statt lokal

Der Workflow **Live-Daten (manuell)** unter *Actions* führt Datenabruf, Validierung, Regime,
Schuldenzyklus, Empfehlung und (abschaltbar) Backtest auf GitHub aus und legt die Berichte als
Artefakt und in der Zusammenfassung des Laufs ab.
Dazu unter *Settings → Secrets and variables → Actions* die Secrets `FRED_API_KEY` und
`TIINGO_API_KEY` anlegen.

### Dateien, die du von Hand ablegen kannst

Manche Quellen erlauben keinen automatischen Abruf oder verlangen eine Registrierung.
Das Tool meldet dann, welche Datei fehlt.

| Datei | Inhalt |
| --- | --- |
| `data/static/eigene/<Klasse>.csv` | Eigene Kurse mit Vorrang vor allen Quellen, z. B. `gold.csv`; erste Zeile `Datum;EUR`, dann Datum und Gesamtertragsindex. Mögliche Namen und Hinweise: Seite „Daten“ |
| `data/static/eigene/alle.csv` oder `alle.xlsx` | Alle Klassen in einer Datei: eine Spalte je Klasse oder eine Zeile je Kurs (Datum, ISIN, Kurs, Währung). Übernehmen und prüfen auf der Seite „Daten“ unter „Gewerbliche Nutzung“ |
| `data/static/manual/<Datensatz>.<Endung>` | Ersatz für einen gescheiterten Download (z. B. `aqr_tsmom.xlsx`, `nareit.xls`) |
| `data/static/manual/gold_monthly_usd.csv` | Optional: Monatsendpreise Gold des World Gold Council, Spalten `date,USD`; danach in `config/universe.yaml` beim Gold-Backfill `static: "gold_manual:USD"` eintragen |
| `data/static/issuer_nav/<Fonds>.xls` | NAV-Historie eines UCITS-ETF von der Emittenten-Seite |
| `data/static/manual/gold_reserves_manual.csv` | Optional: Gold-Anteil an den Weltreserven (World Gold Council), Spalten `date,share` |

Eckwerte privater Infrastruktur:

```bash
uv run navigator data infra import                       # Seiten abrufen bzw. Erinnerung anlegen
uv run navigator data infra list
uv run navigator data infra confirm 0001                 # erst bestätigte Werte werden verwendet
uv run navigator data infra add msci_private_infra_12m 2026-Q1 8.4 --source <URL>
```

## Häufige Meldungen

| Meldung | Abhilfe |
| --- | --- |
| `No pyproject.toml found` | Im falschen Ordner: in den Ordner wechseln, in dem `pyproject.toml` liegt |
| `failed to remove file …navigator.exe` (os error 32) | Das Dashboard läuft noch: „Programm beenden“, Strg + C im Terminal oder `navigator.exe` im Task-Manager beenden |
| „In … liegt kein Allokations-Navigator“ | Im falschen Ordner gestartet; oder `Monatslauf.bat` benutzen |
| „Dieses Ergebnis stammt aus einer früheren Programmfassung“ | `navigator monthly` (bzw. `navigator backtest`) einmal neu ausführen |
| `HTTP 403` bei `imf` | Der IMF blockt Abrufe aus manchen Netzen; der Schuldenzyklus rechnet dann mit JST, BIS und FRED weiter |
| `manuelle Datei fehlt … gold_reserves_manual.csv` | Erwartet: optionale Datei, siehe oben |

## Leitprinzipien

- **Point-in-Time-Korrektheit:** Jede Entscheidung zum Zeitpunkt t nutzt nur Daten, die zu t
  veröffentlicht waren. Look-ahead-Tests verändern alle Daten nach t und prüfen, dass sich
  nichts bis t ändert.
- **Transparenz:** Jede Reihe trägt Quelle, Abrufzeitpunkt und Qualitätskennzeichen
  (Original, Proxy, synthetisch); Backfill ist je Monat markiert.
- **Reproduzierbarkeit:** Datenstände als Snapshots, Konfiguration in Git, jeder Lauf mit
  Zeitstempel und Konfigurations-Hash in `data/runs/runs.jsonl`.
- **Robustheit vor Optimierung:** wenige, ökonomisch begründete Parameter in `config/`.

## Entwicklung

```bash
uv run pytest                                   # über 400 Tests, ohne Netz
uv run ruff check . && uv run ruff format --check .
uv run mypy
uv run pre-commit install                       # Prüfungen vor jedem Commit
```

Entscheidungen und Abweichungen von der Spezifikation: [`docs/decisions.md`](docs/decisions.md).
Arbeitsregeln für den Coding-Agenten: [`CLAUDE.md`](CLAUDE.md).

## Lizenzen der Daten

Yahoo-Daten, Tiingo (Gratis-Tarif), AQR und die Jordà-Schularick-Taylor-Datenbank sind nur
für private, nicht-kommerzielle Nutzung freigegeben. Eine Weitergabe der Ergebnisse an Dritte
wäre lizenz- und aufsichtsrechtlich gesondert zu prüfen.
