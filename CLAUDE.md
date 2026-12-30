# Arbeitsregeln für den Coding-Agenten

Dieses Repository enthält den **Allokations-Navigator**: ein strategisches
Asset-Allocation-Tool nach Ray Dalios Zyklenlogik. Die vollständige Spezifikation steht in
`docs/SPEC.md`. Lies sie, bevor du Code änderst.

## Stand

- Fertig: **M0**, **M1**, **M2** (Methode A), **M3** (Methode B und Vergleich; Prüfpunkt
  freigegeben am 17.11.2026 mit Variante 2, Marktmerkmale als Veränderung).
- Fertig: **M4** (Schuldenzyklus-Overlay, `docs/checkpoints/M4.md`).
- Fertig: **M5** (Empfehlungs-Engine, `docs/checkpoints/M5.md`, `navigator recommend`).
- Fertig: **M6** (Backtest, `navigator backtest`); Prüfpunkt freigegeben am 18.11.2026
  (Overlay und Sensitivität vorerst wie spezifiziert, Vermerk in E-85).
- Fertig: **M7** (Dashboard, `navigator dashboard`, `docs/checkpoints/M7.md`).
- Fertig: **M8** (Monatsbetrieb, `navigator monthly`, `docs/checkpoints/M8.md`). Alle
  Meilensteine abgeschlossen; weitere Änderungen nur auf Wunsch von Tobias.
- Fertig: **Umbau der Empfehlungskette** (28.12.2026, E-90 bis E-97,
  `docs/checkpoints/Umbau-2026-12-28.md`): additive Kette, Ampel nach tatsächlichem Gewicht,
  Hauptvariante ohne Overlay. Offen und nicht beauftragt: Neuzuschnitt der Basis.
- Fertig: **Windows-Anwendung** (28.12.2026, E-100 bis E-103): Bau, Prüfung und Release über den
  Workflow „Windows-App“ (`packaging/`). Vor einem Release die Versionsnummer in
  `pyproject.toml` und `src/navigator/__init__.py` erhöhen.
- Fertig: **Bezug der Überzeugung** (28.12.2026, E-108,
  `docs/checkpoints/Ueberzeugung-2026-12-28.md`): B wird mit A insgesamt verglichen (seit E-110 „USA und Eurozone“ genannt, vorher „weltweit“).
- Fertig: **Makro-Einfluss, Oberfläche, Erklärvideo** (29.12.2026, E-109 bis E-113,
  `docs/checkpoints/Makro-Einfluss-2026-12-28.md`): drei Stufen, Standard „zurückhaltend“; den
  Standard ändert nur Tobias.
- Fertig: **Anlegerprofil und Praxis** (29.12.2026, E-116 bis E-121): vier Profile, Ausschlüsse,
  Stufe „Ohne“, Beispielfonds, Mindestauftrag, Schuldendaten über FRED. Anteile der Profile sind
  vor dem Backtest festgelegt und werden nicht an Ergebnisse angepasst.
- Fertig: **Befunde der zweiten Prüfung** (29.12.2026, E-122 bis E-128): Saisonmuster, Methode B mit
  fehlenden Werten, Schuldendaten ohne IMF, Berichte mit Profil, Aktienregionen nach Marktgröße.
- Fertig: **Befunde der dritten Prüfung** (29.12.2026, E-131 bis E-135): keine Empfehlung mit
  fehlenden Kursen, Profil im Schnappschuss, Methode B weniger übersicher, eigene Kursdateien.
  `tests/test_review3.py` rechnet jedes Profil × Umsetzung × Stufe bis zum fertigen Bericht.
- Fertig: **Befunde der vierten Prüfung** (29.12.2026, E-136 bis E-139): freies Geld sofort, Methode B
  gegen Überlappung gedämpft, Bitcoin-Hinweis, Abbruch ohne Internet, Basiswährung als Einstellung.
- Fertig: **Befunde der fünften Prüfung** (29.12.2026, E-140 bis E-146): Vorgaben zuerst, Grenze je
  Quartal mitgeführt, Umsetzung „Kompakt“, gewerbliche Nutzung, Wahl beim ersten Start.
- Fertig: **Befunde der sechsten Prüfung** (29.12.2026, E-147 bis E-151): „Kompakt“ mit fester
  Zuordnung, keine Kleinstaufträge, Trefferquote der Annahmen, Erklärtexte je Profil.
- Fertig: **Befunde der siebten Prüfung** (29.12.2026, E-152 bis E-158): Überzeugung mit gemeinsamer
  Richtung, Import eigener Kurse aus CSV und Excel, Start auch mit kaputter Konfiguration.
- Fertig: **Befunde der achten Prüfung** (29.12.2026, E-159 bis E-164): damalige Marktgewichte im
  Backtest, Quoten, Begründungen bei „Ohne“, Teilausführung, Sperre bei auffälligen Kursen.
- Fertig: **Befunde der neunten Prüfung** (29.12.2026, E-165 bis E-167): Quoten mit Vorrang und
  Zufallstest, keine Aufträge ohne bewusste Wahl, breitere Sensitivität. Ändert sich der
  Referenzlauf, auch das Video und `erklaervideo_zahlen.json` ändern.
- Fertig: **Befunde der zehnten Prüfung** (29.12.2026, E-168 bis E-170): Quoten kürzen nur ihre
  Gruppe, Stand und Währung der Portfoliowerte, Bezeichnung der Kennzahl.
- Fertig: **Befunde der elften Prüfung** (30.12.2026, E-171 bis E-175): Umschichtung mit Quoten kommt
  ans Ziel, Profilfrage beim ersten Start, Widerspruch bremst jede Stufe.
- Fertig: **Befunde der zwölften Prüfung** (30.12.2026, E-176 bis E-183): Risiko des Bestands und
  Umstieg auf einmal, Weltfonds als eigene Position, Anleihereihe passend zum Beispielfonds.
- Fertig: **Befunde der dreizehnten Prüfung** (30.12.2026, E-184 bis E-188): dieselben
  Auftragssperren überall, Ein- und Auszahlungen, Angaben im Bericht aus den Daten.
- Fertig: **Befunde der vierzehnten Prüfung** (30.12.2026, E-189 bis E-193): Rückgang ab
  Startkapital, Weltfonds mit Ausschluss, vorsichtige Erwartung, Mandate in der Anwendung.
- Fertig: **Befunde der fünfzehnten Prüfung** (30.12.2026, E-194 bis E-199): ehrlicher
  Profilvorschlag mit gespeicherten Antworten, alle Mandate in einem Lauf, kleine Zielgewichte.
- Fertig: **Befunde der sechzehnten Prüfung** (30.12.2026, E-200 bis E-206): Zahlungen achten auf
  Quoten, gemeinsame Auftragsliste, Notreserve, Vergleich zum Zuschnitt der Körbe.
- Fertig: **Befunde der siebzehnten Prüfung** (30.12.2026, E-207 bis E-212): Lücken in Makroreihen,
  eigene Verlustgrenze, „Kompakt“ behält Verwandtes, „Mein Verlauf“ und Gesamtsicht der Mandate.
- Fertig: **Befunde der achtzehnten Prüfung** (30.12.2026, E-213 bis E-217): wenige Aufträge je
  Zahlung, Bestand gegen eigene Verlustgrenze, Übersicht in Reitern, Begründung der Körbe.
- Fertig: **Befunde der neunzehnten Prüfung** (30.12.2026, E-218 bis E-221): gewerbliche Nutzung ohne
  gespeicherte private Kurse, einzelne Fonds mit Depotauszug, Aufträge vorn im Bericht. Tobias hat die
  Prüfreihe danach beendet und die Veröffentlichung von 0.4.0 beauftragt.
- Echte Daten erreicht nur der GitHub-Workflow „Live-Daten (manuell)" oder ein lokaler Lauf;
  die Cloud-Entwicklungsumgebung erreicht die Datenquellen nicht. Berichte stehen im Log des
  Laufs (`gh run view <id> --log`), Artefakte sind von dort nicht ladbar.

## Arbeitsweise

- Meilensteine M0 bis M8 strikt nacheinander. Ein Meilenstein ist erst fertig, wenn sein
  Abnahmekriterium erfüllt und getestet ist.
- Nach M1, M3 und M6 anhalten: Ergebnisse, Abweichungen von der Spezifikation und offene
  Fragen in `docs/checkpoints/` zusammenfassen und auf Freigabe warten.
- `docs/decisions.md` führen: jede Designentscheidung mit Datum, Alternativen, Grund.

## Regeln

1. **Point-in-Time-Korrektheit hat Vorrang vor allem anderen.** Jede Funktion, die Daten
   für ein Datum t liefert, bekommt einen Test, der beweist, dass keine Daten nach t
   einfließen. Hilfen dafür stehen in `src/navigator/testing.py`
   (`perturb_parquet_tree`, `assert_no_lookahead`).
2. Im Backtest nur **gefilterte** HMM-Wahrscheinlichkeiten, nie geglättete oder Viterbi.
3. **Keine Parameter auf die Historie optimieren.** Alle Parameter stehen in `config/` und
   werden vor dem Backtest festgeschrieben.
4. Ticker, Startdaten und Datenreihen-IDs vor Verwendung prüfen
   (`navigator data sources --probe`); Abweichungen in `docs/decisions.md` festhalten.
5. Alle Logik im Paket `src/navigator`; CLI und Dashboard rufen nur das Paket auf.
6. Schrumpfung, Black-Litterman, Resampling und Risikoparität folgen dem Buch
   <https://quantseminar.de/book/> (Kapitel 4 bis 7). Liegen Kurs-Notebooks unter
   `notebooks/reference/`, Ergebnisse dagegen prüfen.
7. **Kein kostenpflichtiger Datendienst.** EODHD, SIPA und MSCI nur als deaktivierte Provider.
8. Typannotationen, Docstrings auf Deutsch, `ruff` und `mypy` ohne Fehler.
9. **Keine Secrets** im Code oder Repository; Keys nur über Umgebungsvariablen (`.env` lokal,
   Repository-Secrets in der CI).
10. Wenn eine Datenquelle ausfällt: Ersatzquelle laut Spezifikation, Warnung ins Log, **nie
    stillschweigend falsche oder veraltete Daten verwenden**.
11. Demo-Daten (`--demo`) sind synthetisch. Sie liegen getrennt in `data_demo/` und dürfen
    nie für Aussagen über Märkte, Regime oder Backtests verwendet werden.

## Befehle

```bash
uv sync --all-groups          # Umgebung einrichten
uv run pytest                 # Tests (ohne Netz)
uv run ruff check . && uv run ruff format --check .
uv run mypy
uv run navigator --help
uv run navigator data update --demo && uv run navigator data validate --demo   # Ablauf ohne Netz
```

## Aufbau der Datenschicht

| Modul | Aufgabe |
| --- | --- |
| `data/providers/` | Quellen hinter einer Schnittstelle (`fetch_series`, `capabilities`, `license`) |
| `data/cache.py` | Parquet-Cache mit Abrufzeitpunkt, inkrementell, Rückfall mit Kennzeichen `stale` |
| `data/pit.py` | Point-in-Time-Speicher: `obs_date`, `value`, `known_from` |
| `data/own.py` | Eigene Kursdateien des Nutzers mit Vorrang (E-134) |
| `data/fx.py` | Wechselkurse, Geldmarktrenditen, Währungssicherung |
| `data/synthetic.py` | Synthetische Anleiherenditen aus Renditereihen |
| `data/backfill.py` | Verkettung von Proxy und Backfill mit gleitender Kalibrierung |
| `data/universe.py` | Monatliche Total-Return-Reihen aller Klassen je Basiswährung und Stichtag |
| `data/validate.py` | Prüfungen und Validierungsbericht |
| `data/pipeline.py` | Abläufe: Abruf, Snapshot, Validierung |
| `features/scores.py` | Point-in-Time-z-Werte je Indikator (`pit_values`), Achsen-Scores je Region |
| `features/credit_cycle.py` | Kurzfristiger Schuldenzyklus (Mehrheitsregel, Schwellen in `regime_map.yaml`) |
| `regimes/rules.py` | Quadranten-Wahrscheinlichkeiten, neutrales Band, Bestätigungsregel |
| `regimes/method_a.py` | Methode A gesamt, Episoden-Check, Bericht (`navigator regime run --method a`) |
| `features/market.py` | Merkmale der Methode B (Indikatoren plus Marktmerkmale, standardisiert) |
| `regimes/hmm.py` | HMM mit eigenem Vorwärtsfilter (nur gefiltert), GMM-Gegencheck, Benennung |
| `regimes/missing.py` | Schätzung von HMM und Mischmodell mit fehlenden Merkmalen (E-123) |
| `regimes/compare.py` | Übereinstimmung, Kreuztabelle, Begründung, Überzeugung |
| `regimes/method_b.py` | Methode B gesamt und Bericht (`navigator regime run --method both`) |
| `data/debt.py` | Rohreihen des Schuldenstress-Scores (Schlüssel `debt.*`) |
| `features/debt_stress.py` | Langfristiger Schuldenzyklus: Score 0–100, Perzentile, Phasen, Kalibrierung |
| `allocation/overlay.py` | Overlay-Vektoren mit λ je Phase und Begründung je Klasse |
| `reporting/debt.py` | Bericht Schuldenzyklus (`navigator debt run`) |
| `allocation/base.py` | Risikoparitäts-Basis (Ledoit-Wolf, ERC je Korb und zwischen Körben) |
| `allocation/chain.py` | **Empfehlungskette**: Regime-Tilt, Zielgewichte, Zerlegung, Ampel, Begründung, Umschichtung |
| `allocation/quotas.py` | Mindest- und Höchstquoten je Gruppe, Fremdwährung, Quotentabelle (E-160) |
| `allocation/influence.py` | Stufen des Makro-Einflusses (`ab@ausgewogen`, `ab@stark`), E-109 |
| `allocation/profile.py` | Kennzahlen und Vorschlag je Anlegerprofil (Seite „Mein Profil“), E-116 |
| `settings.py` | Einstellungen des Nutzers (`einstellungen.json`), getrennt von `config/` |
| `allocation/portfolio.py` | Eigenes Portfolio (`portfolio.csv`) lesen, Umschichtungsliste |
| `allocation/holding.py` | Risiko des Bestands gegen das Ziel, Aufträge für einen gehaltenen Weltfonds (E-178, E-179) |
| `allocation/flows.py` | Aufträge für geplante Ein- und Auszahlungen (E-185) |
| `positions.py` | Einzelne Fonds, Zuordnung zur Klasse, Einlesen eines Depotauszugs (E-219) |
| `track.py`, `reporting/track.py` | Eigene Rendite ohne Zahlungen, Vergleich mit der Basis, Gesamtsicht (E-210) |
| `mandates.py` | Mehrere Mandate: Auswahl, Anlage, eigene Ordner (E-192) |
| `orders.py` | Sperren der Auftragsliste für Oberfläche, Berichte und Kommandozeile (E-184) |
| `allocation/engine.py` | Nur Gegenprobe: Regime-Renditen (James-Stein), Black-Litterman, Resampling |
| `allocation/recommend.py` | Empfehlung je Variante, Währungssicht, Bericht (`navigator recommend`) |
| `backtest/engine.py` | Walk-Forward-Simulation, Strategien, Placebo-Folgen |
| `backtest/metrics.py` | Kennzahlen, Deflated Sharpe Ratio |
| `backtest/run.py` | Backtest gesamt, Zeiträume, Sensitivität, Bericht (`navigator backtest`) |
| `formatting.py`, `reporting/html.py` | Deutsche Zahlenformate; Markdown-Berichte als HTML |
| `reporting/views.py` | Gemeinsame Tabellen für CLI und Dashboard, Schnappschüsse (`reports/snapshot/`) |
| `dashboard/` | Streamlit-Dashboard (`navigator dashboard`), liest nur Schnappschüsse oder rechnet Szenarien |
| `dashboard/ui.py`, `dashboard/assets/` | Gestaltung: Farben, Schrift, CSS, HTML-Bausteine, Erklärvideo |
| `dashboard/control.py`, `jobs.py` | Bedienung ohne Terminal: Einrichtung, Rechenläufe als Hintergrundprozess, Fortschritt |
| `desktop.py`, `setup_app.py` | Windows-Anwendung: Fenster, Datenordner, Schlüssel, Übernahme alter Ordner |
| `monthly.py` | Monatslauf aller Schritte, Monatsbericht und Archiv (`navigator monthly`, `navigator report`) |
