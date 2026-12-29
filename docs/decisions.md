# Designentscheidungen

Jede Entscheidung mit Datum, Alternativen und Grund. Abweichungen von `docs/SPEC.md` sind mit
**Abweichung** markiert. Die Einträge stammen vom 16. und 17.11.2026 (M0 und M1); wo ein
Eintrag auf dem Lauf mit echten Daten vom 17.11.2026 beruht, steht „Live-Lauf" dabei.

## Rahmen

| Nr. | Entscheidung | Alternativen | Grund |
| --- | --- | --- | --- |
| E-01 | Stopp am Prüfpunkt M1; M2 beginnt erst nach Freigabe. | M0 bis M8 in einem Zug gegen Testdaten. | Vom Nutzer so gewählt. Die Entwicklungsumgebung erreicht keine Datenquelle; die Datenschicht muss erst mit echten Daten bestätigt sein. |
| E-02 | Code liegt im privaten GitHub-Repository; CI auf Ubuntu und Windows. | Lokaler Ordner, ZIP. | Vom Nutzer so gewählt. Windows in der CI, weil das Tool dort läuft. |
| E-03 | Workflow „Live-Daten (manuell)" ruft die Quellen auf GitHub ab und legt den Bericht ab. | Nur lokaler Lauf. | So lassen sich Ticker, Reihen-IDs und Startdaten ohne lokalen Aufwand prüfen und nachvollziehen. |
| E-04 | Demo-Modus (`--demo`) mit synthetischen Reihen in eigenen Ordnern (`data_demo`, `reports_demo`). | Aufgezeichnete echte Antworten als Testdaten. | Echte Antworten waren nicht abrufbar. Getrennte Ordner und Kennzeichnung verhindern, dass Zufallsdaten mit echten vermischt werden. |
| E-05 | Abhängigkeiten späterer Meilensteine (statsmodels, scikit-learn, hmmlearn, scipy, cvxpy, Streamlit, Plotly, DuckDB) kommen erst mit ihrem Meilenstein in `pyproject.toml`. | Alles sofort installieren. | Schlanke Umgebung; keine ungenutzten Pakete in der CI. |

## Datenquellen

| Nr. | Entscheidung | Alternativen | Grund |
| --- | --- | --- | --- |
| E-10 | **Abweichung:** FRED/ALFRED, die SDMX-Quellen, Tiingo und Coin Metrics werden direkt per HTTP angesprochen, nicht über `fredapi`, `sdmx1`, `coinmetrics-api-client`. yfinance bleibt als Bibliothek. | Bibliotheken laut Tech-Stack (9.1). | ALFRED braucht Seitenweises Laden und das Aufteilen vieler Vintages, was `fredapi` nicht leistet. Ein gemeinsamer SDMX-CSV-Client deckt fünf Quellen ab. Die Parser sind ohne Netz gegen die dokumentierten Antwortformate getestet. |
| E-11 | **Abweichung:** Bundesbank als zusätzliche Quelle (Zinsstruktur der Bundeswertpapiere ab 1972 als Monatsendstände; D-Mark-Kurse 1948 bis 1998). | Nur OECD/FRED-Monatsdurchschnitte der 10J.-Rendite. | Die Spezifikation nennt die Bundesbank als Herkunft der Bund-Renditen. Monatsendstände ergeben sauberere synthetische Renditen als Monatsdurchschnitte. Frei, ohne Key. |
| E-12 | **Abweichung:** Kein Backfill für High Yield. Im Wachstumsscore ersetzt der Spread Moody's Baa minus 10J.-Treasury (`BAA10Y`) den High-Yield-Spread. | ICE-Lizenz; High Yield synthetisch aus Baa-Renditen. | FRED liefert die ICE-BofA-Reihen seit April 2026 nur noch für drei Jahre. Eine synthetische High-Yield-Reihe aus Baa wäre nicht belastbar. Folge: High Yield fehlt in der langen Historie vor Fondsstart. |
| E-13 | **Abweichung:** Rohstoff-Backfill über AQR „Commodities for the Long Run" (gleichgewichtete Futures-Überrendite plus USD-Geldmarkt). | S&P GSCI Total Return. | Der GSCI Total Return ist nicht frei verfügbar. Einschränkung: gleichgewichtet statt energielastig. |
| E-14 | **Abweichung:** Gold-Backfill über die Monatsdurchschnitte der Weltbank („Pink Sheet", ab 1960). World-Gold-Council-Daten nur als manuell abgelegte CSV. | WGC-Download; Londoner Fixing der Bundesbank. | WGC verlangt eine Registrierung. Die Bundesbank liefert das Londoner Fixing nicht mehr (Live-Lauf: HTTP 404). Nachteil: Durchschnitte glätten die Monatsrenditen; die Naht zu GLD bleibt unkalibriert (Korrelation 0,53). |
| E-15 | Aktien Europa und Japan: French-Regionalfaktoren ab 07/1990, davor French International Indices bzw. Countries (`.Dat`) ab 1975. | Nur ab 1990. | Die lange Historie soll 1973 beginnen; 1975 ist der früheste freie Start. Im Live-Lauf bestätigt (Naht-Korrelationen 0,99). |
| E-19 | **Abweichung:** Bitcoin über die Coin-Metrics-Metrik `PriceUSD` statt des Referenzkurses. | `ReferenceRateUSD`. | Live-Lauf: Der Referenzkurs kommt ohne Lizenz nur für sieben Tage; `PriceUSD` reicht bis 07/2010 zurück. Der Provider bevorzugt jetzt die Metrik mit voller Historie. |
| E-16 | Das zweite Instrument der Proxy-Spalte (SPY, EEM, TLT, TIP, LQD, HYG, EMB, DBC, VNQ, KMLM, GC=F) ist Ersatzinstrument: Es greift nur, wenn der Hauptproxy bei allen Quellen ausfällt. | Als eigenes Segment verketten. | Der Hauptproxy hat jeweils die längere Historie; ein zweites Segment brächte keinen früheren Start. |
| E-17 | Automatische Abrufe von Webseiten (MSCI, Infrastructure Investor, Emittenten) sind standardmäßig **nicht** freigegeben (`automated_access: unknown`). Das Tool legt dann eine Erinnerung an bzw. liest manuell abgelegte Dateien. Zusätzlich wird `robots.txt` geprüft. | Standardmäßig abrufen. | Die Spezifikation verlangt, die Nutzungsbedingungen zu beachten. Ob sie den Abruf erlauben, muss ein Mensch entscheiden und dann je Seite `allowed` setzen. |
| E-18 | **Abweichung (Nutzer, 17.11.2026):** thesaurierende ETFs statt ausschüttender. EUR kurz: Xtrackers Eurozone Govt 1-3 1C (`DBXP.DE`, ab 05/2007). EUR lang: iShares € Govt Bond 7-10yr Acc (`SXRQ.DE`, ab 11/2009) statt iShares Core € Govt Bond. Infrastruktur: iShares Global Infrastructure Acc (`CBUX.DE`, ab 02/2023, gleicher FTSE-Index wie spezifiziert), davor IGF. | Ausschüttende iShares-ETFs; NAV-Dateien von Hand; Xtrackers S&P Global Infrastructure 1C (`DX2E.DE`) als Brücke. | Yahoo bereinigte Ausschüttungen bei `IBCA.DE` unvollständig; thesaurierende ETFs brauchen keine Bereinigung. Ergebnis: Korrelation EUR kurz zur Bund-Reihe 0,47 → 0,73, Dividendenwarnung weg. 7–10 Jahre statt aller Laufzeiten, weil das Band zum Backfill aus der 10J.-Bund-Rendite passt und so die lange Historie ab 1972 trägt. `DX2E.DE` verworfen: Yahoo-Daten mit Split-Fehlern und 16 Sprüngen über 25 %. Restabweichung zur Bund-Reihe (0,73 bzw. 0,85) erklärt sich vermutlich aus Italien und Spanien im ETF (Spread-Risiko), das die reine Bund-Reihe nicht enthält. |

## Point-in-Time und Datenaufbereitung

| Nr. | Entscheidung | Alternativen | Grund |
| --- | --- | --- | --- |
| E-20 | Jede Makroreihe speichert `obs_date`, `value`, `known_from`. Herkunft von `known_from`: echte ALFRED-Vintages; sonst Verzögerungsregel je Reihe; für Werte vor Beginn der ALFRED-Historie ebenfalls die Regel (Kennzeichen `approx`); selbst beobachtete Revisionen ab Abrufdatum. | Nur Verzögerungsregel für alles. | Größtmögliche Genauigkeit, wo Vintages existieren, und eine ehrliche Kennzeichnung, wo nicht. |
| E-21 | Neue Beobachtungen einer Quelle ohne Vintages gelten ab dem früheren von Verzögerungsregel und Abrufdatum. | Immer die Regel. | Im Monatsbetrieb soll ein Wert nutzbar sein, sobald er tatsächlich vorliegt. |
| E-22 | Gleitende Kalibrierung an der Naht: beta der Ersatzreihe im Fenster von 36 Monaten nach Proxy-Start, zur Hälfte Richtung 1 geschrumpft, begrenzt auf 0,5 bis 2; mindestens 12 Monate und Korrelation 0,6, sonst unkalibriert mit Warnung. Es zählen nur Daten bis zum Stichtag. **Kein Niveauausgleich (alpha = 0).** | Kalibrierung über die ganze Überlappung (nutzt künftige Daten); keine Kalibrierung; zusätzlich alpha. | Point-in-Time hat Vorrang. Folge: In den ersten 36 Monaten nach einem Proxy-Start kann sich die Backfill-Historie von Stichtag zu Stichtag leicht ändern. Zu alpha: Ein Renditeunterschied aus 36 Monaten ist statistisch nicht belastbar. Im Live-Lauf hätte er die Trendfolge-Historie um rund 5 % p. a. angehoben und EUR-Anleihen um rund 2 % p. a. gedrückt. |
| E-23 | Die Naht bestimmt sich aus den vorhandenen Daten, nicht aus `expected_start`. Abweichungen über 12 Monate meldet der Bericht. | Feste Startdaten. | Yahoo liefert manche Fonds später als ihr Auflagedatum. |
| E-24 | Wechselkurse: ab 1999 EZB-Referenzkurse, davor Fed-Tageskurse (H.10) für GBP, CHF, JPY; der Euro vor 1999 synthetisch über die D-Mark (1,95583) aus dem Frankfurter Fixing der Bundesbank (1948 bis 1998), ersatzweise Monatsmittel der Fed (`EXGEUS`). Intern „USD je Einheit". | Nur ab 1999; FRED `DEXGEUS`. | Die lange Historie braucht EUR-Renditen ab 1973. `DEXGEUS` existiert bei FRED nicht (Live-Lauf). Frankfurter und New Yorker Kurse haben verschiedene Uhrzeiten; das erzeugt vor 1999 kleines Rauschen in den Kreuzkursen. |
| E-25 | Cash-Rendite = Monatsmittel des Kurzfristzinses / 12. Sicherung = Lokalrendite + Cash Basis − Cash Fremdwährung. EUR: €STR, davor EONIA, davor 3M-Geldmarkt Deutschland. | Terminkurse. | Näherung laut Spezifikation. Tagesgeld und 3M-Sätze werden gemischt; das ist ungenau, aber frei verfügbar. |
| E-26 | Währungseinfluss je Monat = Rendite in Basiswährung − Lokalrendite in Notierungswährung; bei gesicherten Klassen ist das die Zinsdifferenz. Die Durchschau auf Regionen (`fx_exposure`) ist konfiguriert und wird in M5 ausgewertet. | Volle Durchschau schon in M1. | M1 braucht Umrechnung und Sicherung; die Zerlegung der Empfehlung gehört zu M5. |
| E-27 | Synthetische Anleihen: Duration und Konvexität einer Pari-Anleihe mit halbjährlichem Kupon. Bundesbank-Nullkuponrenditen gelten näherungsweise als Pari-Renditen. US lang: 30J.-Rendite (Laufzeit 25) ab 1977, davor 10J.-Rendite mit Kalibrierung. | Exakte Nullkupon-Bewertung. | Formel aus Abschnitt 9.5. Die Prüfung gegen Fondsrenditen (Korrelation über 0,95) zeigt, ob die Näherung trägt. |
| E-28 | Synthetische TIPS dienen nur als Gegenprüfung und Ersatz. | Als Backfill. | Der Fonds (2000) beginnt früher als die Realrenditen (2003). Vor 2000 bleibt die Klasse eine Lücke. |
| E-30 | **Trendfolge-Backfill mit Kostenabschlag (Nutzer, 17.11.2026):** 1985–1992 3,85 %, 1993–2002 2,85 %, ab 2003 1,85 % p. a., je Monat ein Zwölftel. Zusammensetzung: Handelskosten 3,0 / 2,0 / 1,0 % plus 0,85 % Kostenquote von DBMF. | 2/20-Hedgefonds-Gebühren wie bei Hurst, Ooi, Pedersen (2017: brutto 11,3 % gegenüber netto 7,9 % p. a. 2000–2013); kein Abschlag; Start erst 2019. | Der AQR-Faktor ist vor Handelskosten und Gebühren. Der Proxy DBMF bildet die Vor-Gebühr-Rendite der CTAs im SG CTA Index nach und kostet 0,85 %; 2/20 würde den Proxy also unterzeichnen. Handelskosten: Managed-Futures-Fonds 1–4 % p. a. (Hurst/Ooi/Pedersen 2013); laut AQR doppelt so hoch 1993–2002 und noch höher davor. Für 1985–1992 ist das Sechsfache aus AQR für 1880–1992 kalibriert und hier zu hoch; gewählt ist der obere Rand von 3 %. Ergebnis: Trendfolge in EUR 11,8 → 10,0 % p. a. über 1985–2026. |
| E-31 | Automatische Abrufe: MSCI verboten, weil die MSCI-Nutzungsbedingungen (Stand 15.07.2026) unautorisierte Bots, Scraper und KI-Agenten ausschließen; das Tool legt nur Erinnerungen an. Infrastructure Investor (PEI) und Emittentenseiten bleiben `unknown`, bis robots.txt und Bedingungen gelesen sind. | Abruf zulassen. | Spezifikation verlangt Beachtung der Nutzungsbedingungen. |
| E-29 | Jeder `data update` legt einen Snapshot an: Kopie der Rohdaten und des Point-in-Time-Speichers mit SHA-256 je Datei, Konfigurations-Hash und Abrufergebnissen. | Nur Hashes. | Reproduzierbarkeit: Ein Backtest lässt sich später exakt auf einem Datenstand wiederholen. |

## Methode A (M2, 17.11.2026)

| Nr. | Entscheidung | Alternativen | Grund |
| --- | --- | --- | --- |
| E-40 | Yahoo bleibt Erstquelle für Kurse, Tiingo Zweitquelle. | Tiingo vorrangig. | Bei ETFs stimmen beide überein. Bei Vanguard-Anleihefonds liegt Tiingo vor 2000 jeden Januar 2–3 % tiefer (VWESX 5,0 % gegenüber 7,5 % p. a. seit 1980, VUSTX 4,7 % gegenüber 5,7 %); das spricht für fehlende Ausschüttungen bei Tiingo. Offen bleibt PCRIX (Yahoo 4,9 %, Tiingo 2,2 %, Abweichungen jeweils im Dezember). |
| E-41 | Je Quelle mehrere Kandidaten-Schlüssel (`ecb`, `ecb#2`, …). | Nur ein Schlüssel. | Amtliche Schlüssel ändern sich (EZB-Datensatz ICP am 04.02.2026 eingestellt; Eurostat seit 2026 `prc_hicp_minr`, Basis 2025 = 100, EA21). |
| E-42 | Kerninflation: Die Kennzahl „3M annualisiert minus 12M" ist bereits eine Veränderung; sie wird direkt als z-Wert verwendet, ohne weitere 6-Monats-Differenz. Alle übrigen Indikatoren: 6-Monats-Veränderung wie spezifiziert, auch die Zinskurve. | Zusätzliche 6-Monats-Differenz. | Eine Differenz der Beschleunigung wäre kaum noch interpretierbar. |
| E-43 | Ein Indikator fällt zu t aus, wenn seine jüngste bekannte Beobachtung älter ist als 1 (täglich), 4 (monatlich) bzw. 9 Monate (quartalsweise). Ein Achsen-Score braucht mindestens zwei Indikatoren. | Letzten Wert fortschreiben. | „Nie stillschweigend veraltete Daten" (CLAUDE.md, Regel 10). |
| E-44 | Neutrales Band als Hysterese: Ein Score zwischen −0,25 und +0,25 lässt die Richtung der Achse unverändert; der Kandidat folgt aus den Richtungen. Bestätigung: Wechsel, wenn derselbe Kandidat zwei Monate in Folge vorliegt oder seine Wahrscheinlichkeit über 60 % liegt. | Neutral als fünfter Zustand. | Die Spezifikation nennt das Band, aber keinen fünften Quadranten; Hysterese verhindert Hin- und Herspringen nahe null. |
| E-45 | Global = BIP-gewichtetes Mittel der verfügbaren Regionen (USA 0,45, Eurozone 0,30, neu normiert). Japan und China fehlen vorerst. Rohstoffpreise (IMF, davor US-Erzeugerpreise) zählen in jeder Region zur Inflation. | Japan und China sofort. | Freie monatliche Makrodaten mit genügend Historie fehlen für beide; optional laut Spezifikation. |
| E-46 | Eurozone ohne High-Yield-Spread, ohne 5J5J-Inflationserwartung und ohne Lohnreihe; Zinskurve = 10J.-Bund minus Euribor 3M. | Ersatzreihen anderer Länder. | Keine freien Reihen mit ausreichender Historie. Die Eurozone-Scores beginnen dadurch erst 2002. |
| E-47 | Neutraler Zins r*: Echtzeit-Schätzungen von Laubach-Williams (NY Fed), je Datenstand die jüngste einseitige Schätzung, bekannt drei Monate nach Quartalsende. Vor 2005 die einseitigen Schätzungen des ersten Datenstands (Näherung, nicht point-in-time); ohne Schätzung der 10-Jahres-Durchschnitt des realen Leitzinses. Realer Leitzins = Fed Funds − Kerninflation über 12 Monate. | Aktuelle Schätzungen (nutzen spätere Daten); HLW. | Point-in-Time hat Vorrang; die NY Fed stellt die Datenstände selbst bereit. |
| E-48 | **Schuldenzyklus: Mehrheitsregel.** Eine Phase gilt, wenn mindestens zwei ihrer drei typischen Signale aus der Tabelle in 4.3 vorliegen; Zinskurve und Spread vor 1982 bzw. 1986 aus Monatsdurchschnitten (ab 1953). | Erste Fassung: alle Signale gleichzeitig. | **Offen dokumentiert:** Die erste Fassung ordnete 1974 und 2001 als „mittlere Expansion" ein. Ursache war vor allem, dass Kurve und Spread vor 1982/86 fehlten. Die Mehrheitsregel folgt dem Wortlaut der Tabelle; die Schwellen selbst wurden nicht verändert. Die Änderung erfolgte nach Ansicht der Episoden und ist deshalb ein Risiko für Überanpassung; der Prüfzeitraum ab 2008 bleibt für M6 unberührt. |
| E-49 | Episoden für den Plausibilitätscheck stehen in `regime_map.yaml` und werden nur berichtet, nie zur Kalibrierung genutzt. | Episoden im Code. | Transparenz; Regel 3 (keine Optimierung auf die Historie). |

## Methode B (M3, 17.11.2026)

| Nr. | Entscheidung | Alternativen | Grund |
| --- | --- | --- | --- |
| E-50 | Merkmale der Methode B: die elf US-Indikatoren aus 4.1 als Point-in-Time-z-Werte (ohne Handgewichtung) plus vier Marktmerkmale; nur USA. | Alle Regionen gemeinsam. | Die Eurozone-Reihen beginnen erst 2000; mit ihnen wäre die Trainingshistorie zu kurz. Verglichen wird B daher mit A für die USA. |
| E-51 | Marktmerkmale: Korrelation täglicher S&P-500-Renditen mit −Δ(10J.-Rendite) über 252 Tage; Volatilität über 63 Tage; Realrendite = 10J.-Rendite − Kerninflation über 12 Monate (6-Monats-Veränderung); Kreditspread Baa − 10J. Alle mit demselben rollierenden z-Wert wie in 4.1. | Realrendite aus TIPS (`DFII10`). | TIPS-Renditen gibt es erst ab 2003; die Konstruktion reicht bis in die 1960er. Der S&P 500 ist ein Kursindex (`^GSPC`); für Korrelation und Volatilität genügt das. |
| E-52 | Fehlende Merkmale gelten als 0 (Durchschnitt der z-Werte), solange mindestens die Hälfte vorliegt. | Nur vollständige Zeilen. | Mehrere Merkmale beginnen spät (Breakeven 2003); vollständige Zeilen gäbe es erst ab 2003. |
| E-53 | HMM mit diagonaler Kovarianz, 4 Zustände, 5 Startwerte, Neuschätzung jedes Jahr im Dezember mit expandierendem Fenster (mindestens 120 Monate). Gefilterte Wahrscheinlichkeiten über einen eigenen Vorwärtsfilter. | `hmmlearn.predict_proba` (geglättet); monatliche Neuschätzung. | Diagonal ist Voraussetzung für die exakte Zerlegung je Merkmal (5.3). `predict_proba` glättet und nutzt damit künftige Daten; ein Test stellt sicher, dass der Filter nie der Glättung entspricht. |
| E-54 | Benennung je Neuschätzung über die mittleren Wachstums- und Inflationswerte der Zustände (Ungarische Methode); ein Zustand, der seinem Quadranten auf beiden Achsen widerspricht und hohen Stress zeigt (Volatilität und Spread im Mittel über 0,75), heißt „Finanzstress". Für die Quadranten-Wahrscheinlichkeiten zählt er zum zugeordneten Quadranten. | Benennung per Abgleich mit dem Vorjahresmodell. | Die Zuordnung an festen Quadranten-Mittelpunkten hält die Namen über Neuschätzungen stabil (Label Switching). |
| E-56 | **Prüfpunkt M3 (Nutzer, 17.11.2026): Marktmerkmale als 6-Monats-Veränderung** (Korrelation, Volatilität, Kreditspread; die Realrendite war es schon). Einmalig umgesetzt, danach keine weitere Anpassung an den Episoden. | Niveaus (erste Fassung); weniger Merkmale. | Mit Niveaus trennte das HMM Epochen statt Konjunkturphasen (Zustände mit 15 und 30 Jahren Verweildauer, Übereinstimmung mit A 36 %). Veränderungen entsprechen Dalios Kernaussage und der Transformation in 4.1. Die Änderung erfolgte nach Ansicht der Ergebnisse; der Prüfzeitraum ab 2008 bleibt für M6 unberührt. |
| E-55 | BIC für 3 bis 6 Zustände wird nur über die ganze Historie berichtet und beeinflusst nichts. | Zustandszahl per BIC wählen. | Eine Wahl per BIC über die ganze Historie wäre Look-ahead; 4 Zustände sind für den Vergleich mit den Quadranten vorgegeben. |

## Langfristiger Schuldenzyklus (M4, 17.11.2026)

| Nr. | Entscheidung | Alternativen | Grund |
| --- | --- | --- | --- |
| E-57 | Score aus **Jahreswerten** je Land; jeder Bestandteil als Perzentil gegen die bis t bekannte Verteilung eines Referenzpanels (Jahresendwerte der 18 JST-Länder und der sieben Länder des Tools); Score = gewichtetes Mittel × 100, mindestens drei Bestandteile. | z-Werte je Land gegen die eigene Historie; feste Grenzwerte (z. B. 90 % Schulden/BIP). | Perzentile machen Bestandteile mit verschiedenen Einheiten vergleichbar und erlauben den Vergleich zwischen Ländern, wie ihn die Kalibrierung an Episoden verlangt. Die eigene Historie allein kennt für Japan keinen „normalen" Zustand. |
| E-58 | Quellenkette je Bestandteil in fester Reihenfolge: IMF Fiscal Monitor bzw. WEO, dann IMF „Public Finances in Modern History", dann JST. Ohne Angleichung der Niveaus. | Niveauangleichung im Überlappungszeitraum. | Eine Angleichung aus späteren Überlappungsjahren wäre Look-ahead. Die Abweichung der Quellen steht im Bericht (Datenabdeckung). |
| E-59 | IMF DataMapper liefert nur den jüngsten Datenstand: Jahreswerte gelten nach der Verzögerungsregel ab Ende April des Folgejahres (`approx`). Prognosejahre des WEO (ab dem laufenden Jahr) werden verworfen. Höherfrequente Reihen werden zu Jahresmitteln (bzw. Jahresendwerten) verdichtet; ein Jahreswert gilt erst, wenn alle seine Beobachtungen bekannt sind, revidierte erst ab der Revision. | Frühere WEO-Ausgaben als Vintages. | Die Ausgaben ab 2007 gibt es nur als Einzeldateien; der Mehraufwand lohnt sich für ein langsames Overlay nicht. |
| E-60 | Das Overlay skaliert mit der **manuellen Einschätzung**, wo gepflegt, sonst mit der gemessenen Phase (`phase_source: manual_then_measured`). | Nur gemessen; nur manuell. | 6.3 nennt die manuelle Einschätzung als maßgeblich für das Overlay; die Messung warnt bei Abweichung um mehr als eine Phase. |
| E-61 | Laufzeitprämie: Kim-Wright (`THREEFYTP10`, FRED) statt ACM; nur USA. | ACM von der NY Fed als Datei. | Kim-Wright ist frei als Reihe abrufbar; beide Schätzungen verlaufen ähnlich. Für andere Länder gibt es keine freie Reihe; der Bestandteil fehlt dort. |
| E-62 | Gold-Anteil an den Weltreserven nur aus einer von Hand abgelegten Datei (`data/static/manual/gold_reserves_manual.csv`). | Automatischer Abruf beim World Gold Council. | Die WGC-Daten erfordern eine Registrierung; ein automatischer Abruf ist nicht freigegeben. Ohne Datei fehlt der Bestandteil. |
| E-63 | **Kalibrierung:** Schwellen gesund/Aufbau/Übertreibung/Spätphase = 35-, 60- und 80-%-Quantil der Score-Verteilung aller Länder-Jahre bis 2020; die Quantile sind a priori gesetzt. Zusatzregeln für „Entschuldung / Monetarisierung" (Schulden über dem 60-%-Perzentil und Abbau um mindestens 10 Pp. in 5 Jahren ohne positives r − g, oder Zentralbankbilanz +10 Pp. des BIP in 3 Jahren) ebenfalls a priori. „Neuordnung" nur manuell. Die Episoden prüfen qualitativ, sie stellen nichts ein. | Schwellen so wählen, dass die Episoden passen. | Regel 3 (keine Optimierung auf die Historie). Die Schwellen nutzen die Verteilung bis 2020 und damit Wissen nach früheren Stichtagen; das ist in 6.2 so vorgesehen und betrifft nur die Lage der Grenzen, nicht die Werte. Sie werden vor M6 in `debt_cycle.yaml` festgeschrieben. |
| E-64 | Bis M5 zeigt der Bericht die Wirkung des Overlays auf eine **vorläufige Basis** (inverse Volatilität je Korb, Körbe nach inverser Korbvolatilität, Cash ausgenommen). | Erst in M5 zeigen. | Die Abnahme von M4 verlangt „Wirkung mit und ohne Overlay sichtbar". Hinweis für M5: Mit Cash im Deflationskorb würde eine reine Risikoparität fast alles in Cash legen; das ist dort zu entscheiden. |
| E-65 | Overlay-Regeln: Gold auf die Mitte der Spanne (12,5 %), nur anheben; Umschichtung aus US-Aktien nur zu Aktienklassen mit niedrigerem mittleren Score (Europa = DE, FR, IT, GB; Japan = JP; Schwellenländer = CN), nach Basisgewicht; Obergrenze für ungesichertes USD-Exposure sinkt linear mit λ von 100 % auf 30 % und wird in M5 über die Währungssicherung durchgesetzt; der Saldo wird anteilig aus den Klassen ohne Regel finanziert, Obergrenzen gelten vorher. | Untergrenze der Spanne; Umschichtung gleichverteilt. | Einfach, nachvollziehbar, kein freier Parameter mehr als in 6.4 genannt. |
| E-66 | Effektive Wechselkurse (BIS, nominal, breit ab 1994 und eng ab 1964) über FRED (`NB..BIS`, `NN..BIS`) statt direkt bei der BIS. | BIS-Schnittstelle `WS_EER`. | Der direkte Abruf lieferte im Lauf vom 17.11.2026 für alle sieben Länder dieselbe Reihe; der Bericht warnt seitdem bei identischen Länderreihen. |
| E-67 | Der Point-in-Time-Speicher merkt sich je Reihe Quelle und Symbol (`.origin`). Wechselt die Quelle, wird die Reihe neu aufgebaut statt die Unterschiede als Revisionen zu verbuchen; der Schuldenzyklus liest nur Bestände aus der konfigurierten Quelle. Beim ersten Lauf nach der Änderung werden alle Reihen ohne Herkunft einmal neu aufgebaut. | Unterschiede als Revisionen behandeln. | Nach E-66 lagen die falschen BIS-Werte als frühe Datenstände im Speicher und die richtigen FRED-Werte erst ab heute; die Historie hätte die falschen Werte benutzt (Regel 10). |

## Empfehlungs-Engine (M5, 18.11.2026)

| Nr. | Entscheidung | Alternativen | Grund |
| --- | --- | --- | --- |
| E-70 | Cash nimmt nicht an der Risikoparität teil; Basisgewicht 0. | Cash im Deflationskorb mit Mindestvolatilität. | Mit fast null Volatilität bekäme Cash in einer ERC fast das ganze Gewicht (siehe E-64). Die Anleihen tragen die Deflationsrolle. |
| E-71 | Kovarianz: gewichtete Ledoit-Wolf-Schrumpfung zur skalierten Einheitsmatrix auf exponentiell gewichteten Monatsrenditen (60 Monate, Halbwertszeit 30), annualisiert; nur vollständige Zeilen. Körbe: ERC innerhalb, ERC zwischen den Korbportfolios; danach Obergrenzen (Bitcoin 3 %). | Konstante-Korrelation als Schrumpfungsziel; gleiche Korbgewichte. | Begleitbuch Kapitel 4 und 7. Nach der Bitcoin-Deckelung gilt ERC nur noch näherungsweise. |
| E-72 | Prior π = δ Σ w_Basis mit δ = Sharpe 0,3 / Volatilität der Basis; Regime-Sicht je Klasse Σ P(q) · R(q), R = ökonomische Annahme (Erwartungswert × 2,5 % p. a.) mit James-Stein-Schrumpfung zum historischen Mittel im Monat nach dem Regime (Methode A, Point-in-Time); Ω = τ diag(Σ) / Überzeugung (mindestens 0,05). Overlay-Sicht: implizite Renditen der Overlay-Gewichte für die veränderten Klassen. Ampel und Tilts nutzen das Signal μ_BL − π (Wirkung der Sichten), nicht die absolute Überrendite. | Absolute Überrendite als Signal. | Mit der absoluten Überrendite wären riskante Klassen fast immer grün. Skalen (2,5 %, Sharpe 0,3) sind Entwürfe und vor M6 festzuschreiben. |
| E-73 | Tilts: Skalierung × Überzeugung × z-Wert des Signals × halbe Grenze; begrenzt (±10 / ±5 Pp.), nie unter null Gewicht, Summe null. | Tilts aus den Zielgewichten. | Die Spezifikation nennt Skalierung, Überzeugung und Signal; die halbe Grenze macht einen z-Wert von 2 bei voller Überzeugung zum Grenzfall. |
| E-74 | Zielgewichte: Michaud-Resampling (je Simulation 60 Monatsrenditen aus N(μ_BL, Σ_post)), Restriktionen konvex (Summe 1, long only, Obergrenzen, Tracking Error ≤ 3 % mit Σ_post, Umschlag ≤ 20 % als halbe Summe der Änderungen, USD-Obergrenze aus dem Overlay), daher hält das Mittel sie ebenfalls ein; danach No-Trade-Band 2 Pp. Zerlegung: Regime = unbeschränkte aktive Gewichte aus den Regime-Sichten (Tracking Error 3 %), Overlay = Zuwachs durch die Overlay-Sicht, Restriktionen = Rest; die Summe ist per Konstruktion exakt. Zusammenführung = Mittel der Wahrscheinlichkeiten von A (global) und B (USA). | Resampling der Kovarianz mit; Zerlegung über Shapley-Werte. | Einfach, nachprüfbar und deckt das Abnahmekriterium ab. |
| E-75 | Bitcoin: Regime-Renditen nach James-Stein zusätzlich zu 80 % zur Annahme geschrumpft (`bitcoin_prior_weight`). | Gleiche Behandlung wie die übrigen Klassen. | Mit kurzer Historie und sehr hohen Renditen ergab der erste Lauf ein Signal von +12 % p. a. |

## Backtest (M6, 18.11.2026)

| Nr. | Entscheidung | Alternativen | Grund |
| --- | --- | --- | --- |
| E-80 | Im Backtest skaliert das Overlay mit der **gemessenen** Phase der USA; die manuelle Einschätzung (datiert 2026) wäre für frühere Jahre Look-ahead. | Manuelle Phase für die ganze Historie. | Regel 1. |
| E-81 | Resampling im Backtest mit 30 statt 500 Simulationen je Entscheidung (`backtest.yaml`). Placebo (1.000 Folgen), Sensitivität und Voraussicht laufen auf Form (ii) (Basis + Tilts, ohne Optimierung); die echte Form (ii) ist als eigene Strategie dabei, der p-Wert vergleicht gleiche Form mit gleicher Form. | 500 Simulationen und Placebo auf den Zielgewichten. | Laufzeit: 1.000 Placebo-Läufe mit Optimierung bräuchten Tage. |
| E-82 | Sind Tracking-Error-Grenze und Umschlaggrenze gleichzeitig nicht erfüllbar (Portfolio weit von der Basis), geht das Portfolio mit dem erlaubten Umschlag so nah wie möglich an die Basis. | Portfolio unverändert lassen. | Im ersten Demo-Lauf blieben Strategien sonst dauerhaft stehen und drifteten. Der Bericht weist verletzte Grenzen aus. |
| E-83 | Umsetzung zum Schluss des ersten Handelstags von t+1 wird mit Monatsdaten als Rendite ab dem Folgemonat genähert. Voraussicht = Regime von Methode A sechs Monate später (nicht umsetzbar, Obergrenze). 60/40: Welt-Aktien als feste Länderquoten (USA 62, Europa 22, Japan 6, Schwellenländer 10 %), da MSCI nicht frei verfügbar ist, plus EUR-Staatsanleihen lang. Klassen ohne volle 60 Monate Historie nehmen erst danach teil. | Tagesdaten; MSCI-World-Reihe. | Monatsdaten sind die gemeinsame Basis aller Klassen; Regel 7. |
| E-84 | **Parameter festgeschrieben** vor dem ersten Backtest mit echten Daten (Konfigurations-Hash im Bericht): alle Entwürfe aus `base.yaml`, `regime_map.yaml`, `debt_cycle.yaml` und `backtest.yaml` gelten unverändert als festgelegt. | Weitere Anpassung vorab. | Regel 3 und 8.4; jede spätere Änderung wird als neue Variante gezählt (Deflated Sharpe). |
| E-85 | Prüfpunkt M6 (18.11.2026, Tobias): Overlay und Sensitivität bleiben **vorerst** wie spezifiziert. Offen vermerkt: Overlay schadet im Prüfzeitraum; Sensitivität auf Form (iii) fehlt. | Overlay abschwächen oder nur anzeigen; Sensitivität auf Form (iii). | Entscheidung des Nutzers; erneute Bewertung später, jede Änderung als neue Variante gezählt. |

## Dashboard (M7, 18.11.2026)

| Nr. | Entscheidung | Alternativen | Grund |
| --- | --- | --- | --- |
| E-86 | Kommandozeile und Dashboard teilen eine Ansicht (`reporting/views.py`): `navigator recommend` und `navigator backtest` schreiben neben Bericht und CSV einen Schnappschuss (`reports/snapshot/*.json`); das Dashboard zeigt diesen an und rechnet selbst nichts. Ein automatischer Test (Streamlit `AppTest`) vergleicht die angezeigten Zielgewichte mit der CSV der Kommandozeile. | Dashboard rechnet bei jedem Aufruf neu. | Abnahme M7 („Zahlen identisch mit der Kommandozeile"); eine Empfehlung dauert Minuten. |
| E-87 | Seitenleiste: Methode, mit/ohne Overlay, Overlay-Stärke, Basis (Risikoparität oder Gleichgewichtung), Tracking Error, Umschlag, Basiswährung. Weichen Einstellungen von der Konfiguration ab, rechnet „Szenario berechnen“ über dasselbe Paket (100 Resampling-Läufe) und kennzeichnet das Ergebnis als Szenario; die Konfiguration bleibt unverändert. | Änderungen in die YAML-Dateien schreiben. | Spezifikation 9.4; Regel 3. |

## Monatsbetrieb (M8, 19.11.2026)

| Nr. | Entscheidung | Alternativen | Grund |
| --- | --- | --- | --- |
| E-88 | `navigator monthly` ruft die Paketfunktionen der Einzelschritte direkt auf. Scheitert ein Schritt, laufen unabhängige Schritte weiter, abhängige werden als „übersprungen“ gemeldet; ohne Datenabruf entfallen alle Auswertungen. Rückgabewert 1 bei einem Fehler. Empfehlung und Monatsbericht werden je Stichtag archiviert; der Bericht zeigt die Änderung zum Vormonat. Backtest nur mit `--backtest`. Der GitHub-Workflow nutzt denselben Monatslauf. | Abbruch beim ersten Fehler; Backtest jeden Monat. | Abnahme M8 („ein vollständiger Lauf ohne manuelle Eingriffe“); Regel 10; der Backtest dauert rund 30 Minuten und ändert sich monatlich kaum. |

## Umbau der Empfehlungskette (28.12.2026)

Anlass: unabhängige Prüfung von Spezifikation und Code am 28.12.2026. Auftrag von Tobias:
Fehler beheben, Kette umbauen (Ampel nach tatsächlichem Gewicht, Standard ohne Overlay, neuer
Backtest). **Regeln und Parameter unten wurden vor dem neuen Backtest festgeschrieben** und
danach nicht verändert.

| Nr. | Entscheidung | Alternativen | Grund |
| --- | --- | --- | --- |
| E-90 | Additive Kette (`allocation/chain.py`): Ziel = Basis + Overlay-Verschiebung + Regime-Tilt. Signal je Klasse = Σ über die Umfelder (Wahrscheinlichkeit − 25 %) × Erwartung aus `regime_map.yaml`. Tilt = Skalierung × Überzeugung × Signal/2 × Grenze (±10 / ±5 Pp.); nie unter null oder über die Obergrenze; Summe null durch anteiliges Kürzen der größeren Seite; gemeinsame Stauchung auf höchstens 3 % Tracking Error. Vorzeichen bleiben immer erhalten, die Zerlegung je Umfeld geht ohne Rest auf. Black-Litterman, James-Stein und Resampling sind nur noch Gegenprobe. Ersetzt E-73 bis E-75. | Optimierer reparieren (Nutzenfunktion, weniger Rauschen). | Die Optimierung wich schon ohne jede Sicht von der Basis ab, das Schätzrauschen war größer als die Sichten, und „Restriktionen“ war ein Rest ohne Aussage. Ziel 1: makroökonomisch erklärbare Gewichte. |
| E-91 | Umschichtung ist ein eigener Schritt vom Ist-Portfolio zum Ziel und verändert das Ziel nicht. Erst ab 2 Pp. Abstand (oder über einer Obergrenze) wird gehandelt, dann bis zum Ziel; die Gegenseite kommt anteilig aus Klassen, die ohnehin in diese Richtung abweichen. Umschlag = Verkäufe ohne Cash, höchstens 20 % je Quartal. Backtest und Umschichtungsliste nutzen dieselbe Funktion. Ersetzt E-82. | Band innerhalb der Optimierung. | Das alte Band wirkte umgekehrt: Kleine Änderungen wurden gehandelt, einzelne große zurückgedreht; Obergrenzen konnten verletzt werden. |
| E-92 | Ampel aus der tatsächlichen Abweichung des Ziels von der Basis: grün ab +1,0, rot ab −1,0 Prozentpunkt (gerundet wie angezeigt). Die Begründung nennt die Treiber genau dieser Abweichung. | z-Wert des Signals (E-72). | Ampel und Zielgewicht widersprachen sich (Trendfolge grün, aber untergewichtet). |
| E-93 | Hauptempfehlung ohne Schuldenzyklus-Overlay (`outputs.main_variant: ab`). Das Overlay bleibt als Vergleich, verschiebt dann direkt die Basis (SPEC 6.4) und nennt je Klasse einen makroökonomischen Grund. Liegt der USD-Anteil über der Obergrenze, wird der abzusichernde Anteil genannt. Löst den Vermerk E-85 ab. | Overlay als Standard. | Auftrag von Tobias; die manuelle Phase ist im Backtest nicht prüfbar. |
| E-94 | Zusammenführung nach SPEC 5.4: Methode A (weltweit) gibt die Richtung vor, die Übereinstimmung mit B (USA) die Stärke. Die Wahrscheinlichkeiten werden nicht mehr gemittelt. | Mittelwert von A und B (bisher). | Die Spezifikation schließt das Mitteln ausdrücklich aus. |
| E-95 | Placebo: Die Regime-Episoden von Methode A werden als ganze Blöcke umgeordnet, Wahrscheinlichkeiten und Überzeugung wandern mit. Hauptmaß ist die Information Ratio der Hauptstrategie gegen die Basis über die ganze Historie; Prüfzeitraum und Sharpe Ratio stehen daneben. Ersetzt den Placebo-Teil von E-81. | Zufällige Regime mit Wahrscheinlichkeit 1 auf einer vereinfachten Form. | Echte und zufällige Strategie haben jetzt dieselbe Größe der Abweichungen; geprüft wird nur das Timing. |
| E-96 | Deflated Sharpe durchgehend mit Überrenditen und einschließlich der 15 Varianten des ersten Backtests. Neue Kennzahl „Mehrrendite risikogleich“ (M²: Vorsprung bei gleicher Volatilität wie die Basis). Sensitivität ±50 % auf der Hauptstrategie. Der Bericht nennt die Einschränkungen (Prüfzeitraum teils bekannt, Schwellen des Schuldenzyklus bis 2020 kalibriert). | – | Roh- und Überrenditen waren gemischt; der Vergleich mit der Basis war nicht risikobereinigt. |
| E-97 | Bedienung: eigenes Portfolio als `portfolio.csv` im Projektordner (nicht in Git), auch im Dashboard eintragbar; unbekannte Klassen sind ein Fehler statt still zu entfallen. Datum als 2026-10-31 oder 31.10.2026. CSV-Ausgaben für deutsches Excel. Dashboard nur auf `localhost`, ohne Nutzungsstatistik, mit Knopf „Programm beenden“. Außerhalb des Projektordners werden keine Ordner angelegt. Scheitert die Empfehlung, kennzeichnet der Monatsbericht die alte als „VERALTET“ und das Archiv bleibt unverändert. Schnappschüsse der alten Kette werden nicht mehr angezeigt oder verglichen. | – | Ziel 2: hohe Nutzerfreundlichkeit; Regel 10. |
| E-98 | Die beiden BIS-Reihen Kredit/BIP-Lücke und Schuldendienstquote der USA sind optional. | Pflichtreihen (bisher). | Am 28.12.2026 antwortete die BIS mit HTTP 503; der Monatslauf brach ab, obwohl die Reihen weder in Methode A noch in B eingehen. Der Schuldenstress-Score rechnet ohne sie mit den übrigen Bestandteilen, der Monatsbericht nennt den Ausfall. |
| E-99 | Ohne Angabe zur Staatsverschuldung gibt es keinen Schuldenstress-Score (`required_components`). Berichte zeigen nur den Wert zum jüngsten Stichtag; fehlt er, steht dort „keine aktuellen Daten“. Reihen aus dem Cache werden im Monatslauf gemeldet. | Score aus den restlichen Bestandteilen. | Am 28.12.2026 lieferten IMF (403) und BIS (503) nichts. Der Score der USA beruhte auf 3 von 11 Bestandteilen („gesund“), und für andere Länder erschienen still alte Werte. Betrifft nur den Schuldenzyklus und die Vergleichsvariante mit Overlay, nicht die Hauptempfehlung. |

Bewusst nicht enthalten: Anlegerprofil (Renditeziel, Verlusttoleranz), Neuzuschnitt der
Körbe der Basis, Steuern und Produktauswahl (ISIN).

## Windows-Anwendung (28.12.2026)

| Nr. | Entscheidung | Alternativen | Grund |
| --- | --- | --- | --- |
| E-100 | Bedienung als installierte Windows-Anwendung (`navigator app`, PyInstaller und Inno Setup): eigenes Fenster (WebView2) um das vorhandene Dashboard, ohne Terminal und Administratorrechte. | Website mit Anmeldung; neue native Oberfläche. | Wunsch von Tobias („exe oder Website“). Eine Website bräuchte Hosting, und Portfolio und Schlüssel lägen auf einem Server; Yahoo, Tiingo und AQR erlauben nur private Nutzung. Das Dashboard bleibt die einzige Oberfläche (Regel 5). |
| E-101 | Nutzerdaten getrennt vom Programm unter `%LOCALAPPDATA%\Allokations-Navigator`. Updates ersetzen unveränderte Konfigurationsdateien; eigene Änderungen bleiben, solange die mitgelieferte Fassung gleich bleibt, sonst werden sie gesichert. | Daten im Programmordner. | Updates dürfen Portfolio, Schlüssel und Daten nie anfassen. |
| E-102 | Rechenläufe starten aus dem Dashboard als eigener Prozess der Kommandozeile (`jobs.py`), höchstens einer zugleich, Fortschritt je Schritt in `data/runs/progress.json`. Das Dashboard ist nur unter 127.0.0.1 erreichbar. | Rechnung im Dashboard-Prozess. | Das Fenster bleibt bedienbar, Terminal und Anwendung rechnen identisch. |
| E-103 | Der Workflow „Windows-App“ installiert die Datei auf Windows und prüft Monatslauf, Fenster, zweiten Start und sauberes Beenden, bevor er ein Release anlegt. Die Datei ist nicht signiert. | Signatur (kostenpflichtiges Zertifikat). | Prüfbar ohne eigenen Windows-Rechner; Kosten vermeiden. |

## Sicherheit (28.12.2026)

| Nr. | Entscheidung | Alternativen | Grund |
| --- | --- | --- | --- |
| E-104 | Schlüssel werden im HTTP-Client aus allen Meldungen und gespeicherten URLs entfernt (`http.redact`). | Einzeln je Quelle. | Bei Verbindungsabbruch stand der FRED-Schlüssel mit der URL in Protokoll und Monatsbericht. In den Protokollen der bisherigen GitHub-Läufe kam das nicht vor. |
| E-105 | Das lokale Dashboard antwortet nur auf `localhost`/`127.0.0.1`; in der Windows-Anwendung zusätzlich nur mit einem bei jedem Start neuen Kennwort. | Nur Bindung an 127.0.0.1. | Schutz vor fremden Webseiten (DNS-Rebinding) und anderen Benutzern desselben Rechners. |
| E-106 | CI prüft Bibliotheken (`pip-audit`) und Code (`bandit`); GitHub-Aktionen sind auf feste Fassungen gesetzt, Rechte auf Lesen begrenzt. Der Windows-Bau scannt die Dateien mit Microsoft Defender. Ausnahme: CVE-2026-137940 (Pillow, mittel, Absturz in ImageMath), weil es noch keine korrigierte Fassung gibt und der Teil nicht benutzt wird. | – | Regelmäßige statt einmaliger Prüfung. |
| E-107 | Keine Signatur. | Zertifikat (150–300 USD im Jahr); Microsoft Store. | Auch signierte neue Programme lösen die SmartScreen-Warnung zunächst aus; nur der Store vermeidet sie sicher. Kostenpflichtig oder öffentlich, Entscheidung bei Tobias. |

## Bezug der Überzeugung (28.12.2026)

Auftrag von Tobias nach Rückfrage zu den Schwächen der Überzeugung. **Vor dem neuen Backtest
festgelegt**; die Umstellung gilt unabhängig vom Ergebnis, weil sie einen Logikfehler behebt.

| Nr. | Entscheidung | Alternativen | Grund |
| --- | --- | --- | --- |
| E-108 | Die Überzeugung vergleicht Methode B mit Methode A **weltweit**, also mit dem Stand, der die Richtung vorgibt. Dasselbe gilt für Übereinstimmungsquote, Kreuztabelle und Begründung; deren Beiträge sind mit den Regionengewichten gerechnet. Ersetzt den Vergleich aus E-50. Die neuen Läufe zählen als weitere Varianten (`prior_trials` 33). | B mit A für die USA (bisher); B weltweit schätzen (Eurozone erst ab 2000, zu kurz); Richtung nur aus US-Daten (passt nicht zum weltweiten Portfolio); Übereinstimmung je Anlageklasse. | Bisher bestätigte B eine andere Größe als die verwendete. Bleibende Grenze: B kennt nur US-Daten. Vor 2000 ist wenig Änderung zu erwarten, weil viele Eurozone-Reihen erst dann beginnen. |

## Makro-Einfluss (29.12.2026)

Auftrag von Tobias: verstehen, warum die Makrodaten die Zielgewichte kaum bewegen, und eine
sinnvolle Verstärkung prüfen. **Stufen und Bausteine vor dem Backtest festgelegt.**

| Nr. | Entscheidung | Alternativen | Grund |
| --- | --- | --- | --- |
| E-109 | Drei Stufen des Makro-Einflusses für die Hauptvariante (`allocation/influence.py`). *Zurückhaltend* = bisherige Fassung und weiterhin Standard. *Ausgewogen*: Achsen-Scores durch ihren üblichen Ausschlag geteilt (Effektivwert, expandierend, ab 60 Monaten); Stärke = (1 + Kosinus der Anpassungen von A und B) / 2 statt Vergleich der Wahrscheinlichkeiten. *Stark*: zusätzlich doppelter Maßstab. Grenzen je Klasse und 3 % Tracking Error gelten immer. Der Backtest prüft jede Stufe und beide Bausteine einzeln mit eigenem Placebo-Test. | Nur den Maßstab erhöhen; Grenzen je Klasse lockern; Steilheit k der Wahrscheinlichkeiten erhöhen. | Behebt zwei logische Dämpfungen: Ein Mittel vieler z-Werte schwankt weniger als 1, obwohl k = 1,5 davon ausgeht; und die Unsicherheit von A zählte doppelt. Der reine Maßstab wäre eine freie Wahl ohne Begründung und ist deshalb eine eigene Stufe. Den Standard ändert nur Tobias. |
| E-110 | Methode A heißt in allen Texten „USA und Eurozone“ statt „weltweit“. | Bezeichnung behalten; Indikatoren für Japan und China ergänzen. | Es gibt nur Indikatoren für die USA und die Eurozone sowie weltweite Rohstoffpreise. Die Gewichte für JP und CN in `indicators.yaml` sind ohne Wirkung, das tatsächliche Verhältnis ist 60 zu 40 (nicht 45 % USA, wie bei E-108 notiert). Die Rechnung bleibt gleich. |
| E-111 | Die Stufe des Makro-Einflusses wählt der Nutzer in der Übersicht. Sie steht in `einstellungen.json` im Datenordner, nicht in `config/`, und gilt auch für Monatsbericht und Kommandozeile. | Wert in `base.yaml` ändern; nur Anzeige umschalten. | Ein Update der Konfiguration überschreibt die Wahl nicht, der Konfigurations-Hash bleibt gleich, und Bericht und Dashboard zeigen dieselben Zahlen. |
| E-112 | Oberfläche: Seitenmenü statt Reiter, Umfeld-Karte (Lage beider Methoden aus den Wahrscheinlichkeiten), Gewichte nach Gruppen, Rechenweg je Klasse, eingebettete Schrift Hanken Grotesk (OFL). Eigene HTML-Bausteine in `dashboard/ui.py`, Texte werden maskiert. | Streamlit-Standard; eigene Web-Oberfläche. | Ein Reiter rechnet immer alle Seiten, eine Seite nur sich selbst. Kein Zugriff auf fremde Server für Schrift oder Skripte. |
| E-113 | Erklärvideo liegt im Paket (`dashboard/assets/erklaervideo.mp4`, Untertitel als VTT). Stimme: Supertonic 3 (Beispielcode MIT, Modell OpenRAIL-M; Ausgabe frei, aber als maschinell erzeugt zu kennzeichnen, siehe `assets/HINWEISE.txt`), jeder Satz mit Spracherkennung gegengeprüft. | Link auf eine Videoplattform. | Funktioniert ohne Internet und ohne Dritte. |
| E-114 | Beträge werden als Text eingegeben und mit dem Zahlenleser der Portfolio-Datei gelesen; die Summe steht vor dem Speichern groß darunter. | Zahlenfelder von Streamlit. | Das Zahlenfeld las „50.000“ als 50 (Review vom 29.12.2026, siehe `checkpoints/Review-2026-12-29.md`). |
| E-115 | Die Lage nennt den tatsächlichen Grund für kleine Abweichungen: keine klare Richtung (Wachstum und Inflation beide weniger als 10 Punkte neben 50 %) oder fehlende Einigkeit. Nur Text, keine Rechnung. | Immer die Überzeugung nennen. | Ende November wären die Abweichungen auch bei voller Überzeugung klein geblieben. |

### 29.12.2026: Anlegerprofil und Praxis

| Nr. | Entscheidung | Alternativen | Grund |
| --- | --- | --- | --- |
| E-116 | Vier feste Anlegerprofile: Defensiv (60 % Basis, 40 % Geldmarkt), Ausgeglichen (nur Basis, Standard), Wachstum (65 % Basis, 35 % Aktien weltweit), Offensiv (35/65); einzelne Anlagen lassen sich ausschließen. Regionen der Aktien wie im 60/40-Vergleich. **Anteile vor dem Backtest festgelegt.** Der Vorschlag behandelt Verlustgrenze (größter Rückgang × 1,25) und Anlagedauer als harte Grenzen, den Renditewunsch als Wunsch, und nimmt nicht mehr Risiko als nötig. Künftige Rendite: heutiger Geldmarktzins plus halber bis ganzer früherer Vorsprung. Der Geldmarkt bekommt keine Umfeld-Anpassung. Die Wahl liegt in `einstellungen.json`. | Hebel auf die Basis; Optimierung je Verlustgrenze; Volatilitätsziel. | Verlusttoleranz und Renditeziel waren die größte Lücke für die Praxis. Hebel ist ausgeschlossen, eine Optimierung würde an die Historie anpassen. Zuschlag und halber Vorsprung sind einfache Vorsichtsannahmen, keine Schätzung. |
| E-117 | Aufträge unter 0,5 Prozentpunkten entfallen in der Umschichtungsliste. Verkäufe stehen zuerst, dann nach Größe. | Alle Aufträge ausgeben. | Kleinstaufträge kosten mehr, als sie bringen. Der Rest wird anteilig verteilt, Käufe und Verkäufe gleichen sich weiter aus. |
| E-118 | Je Klasse ein Beispielfonds mit ISIN und laufenden Kosten (`universe.yaml`, Feld `example`), Stand 29.12.2026. | Nur Klassennamen; Marktvergleich. | Ohne Beispiel ist eine Klasse für Laien nicht kaufbar. Es ist keine Empfehlung; Prüfziffern werden getestet. |
| E-119 | Staatsschulden und nominales BIP kommen ersatzweise über FRED, wenn IMF (403) oder BIS (503) nicht liefern. | IMF-Filter umgehen; Lücke lassen. | Erlaubte Quelle mit denselben Reihen; der Schutzfilter wird nicht umgangen. |
| E-120 | Der Lauf speichert die Eingaben der Empfehlung (`reports/snapshot/inputs/`). Ein Wechsel von Profil oder Ausschluss rechnet daraus neu, ohne Datenabruf und Methoden. | Jedes Mal voll rechnen (rund 60 Sekunden). | Ergebnis identisch (Test), Dauer unter einer Sekunde. |
| E-121 | Stufe „Ohne“ zeigt die Basis des Profils ohne Umfeld-Anpassung. | Nur drei Stufen. | Der Mehrwert der Anpassung ist nicht belegt; wer sie nicht will, soll sie abschalten können. |

### 29.12.2026: Befunde einer weiteren unabhängigen Prüfung

Alle Änderungen folgen aus Fehlern in der Konstruktion und wurden **vor** dem neuen Backtest
festgelegt, nicht nach dessen Ergebnis.

| Nr. | Entscheidung | Alternativen | Grund |
| --- | --- | --- | --- |
| E-122 | Kerninflation der Eurozone: Jahresrate jetzt minus Jahresrate vor drei Monaten (`yoy_momentum`) statt „3 Monate annualisiert minus 12 Monate“. Der Bericht zu Methode A zeigt je Indikator den Saisonanteil. | Saisonbereinigte Reihe der EZB; rückblickende eigene Bereinigung. | Die Reihe ist nicht saisonbereinigt; die alte Formel maß überwiegend den Kalendermonat. Bereinigte Reihen werden nachträglich geändert. Die Jahresrate enthält kein festes Saisonmuster und nutzt nur damals bekannte Werte. |
| E-123 | Methode B lässt fehlende Merkmale in Schätzung und Filter weg (`regimes/missing.py`), statt null einzusetzen. Vorannahmen: je Zustand und Merkmal eine gedachte Beobachtung N(0, 1), je Paar von Zuständen ein gedachter Übergang. Der Kreditspread zählt nur noch einmal (Marktmerkmal). | Nur Monate mit allen Merkmalen; Lücken weiter null. | Nullen erzeugten lange Strecken ohne Schwankung und damit einen Zustand, der kaum erreichbar war. |
| E-124 | Berichte nennen Anlegerprofil, Ausschlüsse und Makro-Stufe im Kopf. Aussagen zur Datenbasis berichtigt: Ersatzreihen bis 2019, keine historischen Datenstände für Eurozone und OECD, Angleichung an den Nähten. | – | Ein Gremium muss am Bericht erkennen, wofür er gilt. |
| E-125 | Schuldenzyklus: Zinslast und Primärsaldo der USA (OMB über FRED) und der Euro-Länder (Eurostat), Kreditlücke aus BIS-Daten über FRED (Abstand zum 15-Jahres-Mittel wie im Referenzpanel). Unter sechs von elf Bestandteilen nennt das Tool aktuell keine Phase. Lehnt eine Quelle fünfmal in Folge ab, wird sie im selben Lauf nicht weiter gefragt. | IMF-Filter umgehen; Phase immer zeigen. | Erlaubte Ersatzquellen; eine Phase aus drei Werten täuscht Genauigkeit vor. Die Historie bleibt unverändert, weil das Referenzpanel weniger Bestandteile hat. |
| E-126 | Wahlweise verteilt sich der Aktienanteil nach Marktgröße (`equity_split: markt`, Seite „Mein Profil“). Voreinstellung bleibt „nach Risiko“. Die Anwendung erklärt auffällige Gewichte der Basis. Der Backtest führt die Variante mit. | Standard ändern; Körbe neu schneiden. | Schwellenländer und High Yield stehen in zwei Umfeldkörben und wiegen deshalb viel. Die Körbe hat Tobias freigegeben; eine Änderung des Standards entscheidet er. |
| E-127 | Währungsbeitrag nach den hinterlegten Währungen der Anlagen, nicht nach der Notierung des Fonds; Schwellenländer näherungsweise wie USD, übrige Währungen im lokalen Anteil. Nur Anzeige. | Notierungswährung. | Ein Fonds auf europäische Aktien in USD ist keine Dollar-Anlage. |
| E-129 | Der Zwischenspeicher hängt die Dateiendung an, statt sie zu ersetzen. Reihen werden einmalig neu geladen. | – | Schlüssel, die sich nur nach dem letzten Punkt unterschieden („….DE“, „….FR“), teilten sich eine Datei. Betroffen waren die neuen Eurostat-Reihen und am 17.11.2026 die BIS-Wechselkurse (E-66); andere genutzte Reihen nicht (geprüft). |
| E-130 | Dritte Umsetzung „Einfach“: Aktien nach Marktgröße, und Positionen unter 3 % gehen anteilig in den übrigen Anlagen ihrer Gruppe auf. Wählbar unter „Mein Profil“, nicht voreingestellt; der Backtest führt sie mit. | Kleine Klassen ausschließen und die Basis neu rechnen; kleine Gewichte streichen. | Positionen von 1 bis 2 % lohnen bei kleinen Vermögen kaum. Ein Ausschluss hätte den Aktienanteil stark gesenkt; das Zusammenlegen lässt die Gruppenanteile unverändert. 3 % ist eine einfache Faustregel, vor dem Backtest festgelegt. |
| E-128 | Ein Szenario in anderer Währung baut nur die Renditen neu; die Lage bleibt dieselbe. | Alles neu rechnen. | Die Methoden A und B hängen nicht von der Basiswährung ab. |

### 29.12.2026: Befunde einer dritten unabhängigen Prüfung

E-132 und E-133 folgen aus der Konstruktion und standen **vor** dem neuen Backtest fest.

| Nr. | Entscheidung | Alternativen | Grund |
| --- | --- | --- | --- |
| E-131 | Fehlt einer Klasse der jüngste Monat, rechnet die Basis für alle mit dem letzten gemeinsamen Monat und sagt das in Übersicht, Bericht und Prüfungen („Daten aktuell“). Ab vier fehlenden Monaten, bei Lücken im 60-Monats-Fenster oder veralteten Umfelddaten gibt es keine Empfehlung. Ein neues Profil wird erst nach gelungener Rechnung gespeichert; Berichte nennen das Profil ihrer Zahlen. | Klasse weglassen (bisher); letztes Gewicht einfrieren; Kurse fortschreiben. | Weglassen hieß „alles verkaufen“, ohne Hinweis. Fortgeschriebene Kurse wären erfundene Daten (Regel 10). |
| E-132 | „Ausgewogen“ und „Stark“ nutzen den größeren Wert aus gemeinsamer Richtung und Übereinstimmung der Wahrscheinlichkeiten. | Nur die Richtung (E-109). | Bei gegensätzlichen Methoden wirkten sie schwächer als „Zurückhaltend“; das widerspricht ihrem Namen. |
| E-133 | Methode B gewichtet Beobachtungen im Filter mit dem Anteil unabhängiger Merkmale (d / Σ ρ² aus den Trainingsdaten). Schätzung unverändert, Gegenmodell gleich behandelt. | Volle Kovarianzmatrix; Kalibrierung an Ergebnissen. | Zusammenlaufende Merkmale zählten mehrfach; die Wahrscheinlichkeiten sprangen auf 0 oder 100 %. Eine volle Matrix hat für diese Datenmenge zu viele Parameter. |
| E-134 | Eigene Kursdateien je Klasse (`data/static/eigene/<Klasse>.csv`) haben Vorrang vor Yahoo und Tiingo. | Kostenpflichtigen Dienst einbauen; Zielgruppe auf Privatanleger begrenzen. | Family Offices und Stiftungen brauchen eigene Datenrechte. So bleibt Regel 7 gewahrt. |
| E-135 | Im Schuldenzyklus-Overlay bleibt der Geldmarkt des Profils „Defensiv“ fest; nur die übrigen Anlagen verschieben sich. | Geldmarkt finanziert mit. | Der Geldmarktanteil ist die Zusage des Profils. |

### 29.12.2026: Befunde einer vierten unabhängigen Prüfung

E-136 und E-137 folgen aus der Konstruktion und standen **vor** dem neuen Backtest fest. Seine Läufe
zählen als weitere Varianten (`prior_trials` 85).

| Nr. | Entscheidung | Alternativen | Grund |
| --- | --- | --- | --- |
| E-136 | Freies Geld (Cash über dem Ziel) wird sofort und vollständig auf die Untergewichte verteilt. Die Grenze von 20 % je Quartal gilt nur für Verkäufe. Der Backtest nutzt dieselbe Regel. | Gemeinsame Kürzung (bisher). | Die Grenze soll teure Verkäufe dämpfen. Bisher blieb bei 60 % Aktien und 40 % Cash die Hälfte des Geldes ohne Grund liegen. |
| E-137 | Methode B gewichtet jede Beobachtung im Filter zusätzlich mit 1/`change_months` (1/6). Die Schätzung bleibt gleich; das Gegenmodell ohne Gedächtnis bleibt ungedämpft. | Nur jeden sechsten Monat filtern (träge); Kalibrierung an Trefferquoten (Regel 3). | Die Merkmale sind Veränderungen über sechs Monate; Nachbarmonate teilen fünf davon. Der Filter zählte dieselbe Nachricht sechsmal. Der Faktor ist die bekannte Varianzerhöhung überlappender Fenster. |
| E-138 | Der Backtest speichert Ausschlüsse und Umsetzung. Passt er nicht zur eingestellten Auswahl, steht das neben den Kennzahlen. „Basis ohne Bitcoin“ steht in der Kurztabelle. Die Übersicht fragt einmal, wie umgesetzt werden soll; der Standard bleibt. | Zahlen ausblenden; Standard ändern (entscheidet Tobias). | Die Rendite der Basis hängt spürbar von Bitcoin ab, und das war nur im Bericht zu sehen. |
| E-139 | Datenlauf: Abbruch nach drei gescheiterten Verbindungen ohne Erfolg, Fortschritt je Reihe, Knopf „Abbrechen“, Probeabruf für den FRED-Schlüssel. Schnappschüsse werden erst vollständig geschrieben und dann ersetzt; ein beschädigter gilt als fehlend. Die Basiswährung ist eine gespeicherte Einstellung. | – | Ohne Internet lief das Laden minutenlang weiter. Ein Absturz beim Schreiben machte die Oberfläche unbenutzbar. |

### 29.12.2026: Befunde einer fünften unabhängigen Prüfung

E-142 stand **vor** dem neuen Backtest fest. Frühere Läufe zählen als Varianten (`prior_trials` 96).

| Nr. | Entscheidung | Alternativen | Grund |
| --- | --- | --- | --- |
| E-140 | Ausgeschlossene Klassen und Überschreitungen von Obergrenzen werden zuerst und vollständig verkauft, auch über die Umschlaggrenze hinaus; sie verbrauchen diese aber. Übersicht und Bericht nennen den Verstoß. Gilt auch im Backtest. | Anteilige Kürzung (bisher). | Eine Vorgabe des Anlegers ist keine Optimierung. Bisher blieben nach dem ersten Schritt 39 % in einer verbotenen Anlage. |
| E-141 | Bestätigte Umschichtungen werden gemerkt (`umschichtungen.json`) und zählen auf die Grenze von 20 % je Quartal. „Alles ausgeführt“ trägt die neuen Bestände ein. Zwischen den Quartalsenden heißt es „Vorgemerkt“ statt „Handlungsbedarf“, außer bei Verstößen und freiem Geld. | Nur ein Hinweistext. | Wer monatlich handelte, konnte 60 % je Quartal umschichten. Der Backtest handelt nur zum Quartalsende. |
| E-142 | Vierte Umsetzung „Kompakt“: Positionen unter 10 % gehen in ihrer Gruppe auf, alle Aktienregionen stecken in einem Weltfonds. Die Oberfläche nennt je Umsetzung die tatsächliche Zahl der Positionen. | „Einfach“ verschärfen; feste Musterportfolios. | „Einfach“ versprach wenige Positionen und lieferte 12 bis 15. Unter einem Zehntel lohnt eine eigene Position bei kleinen Beträgen kaum. |
| E-143 | Unlesbare Einstellungen werden in der Oberfläche gemeldet und vor dem Überschreiben gesichert. Bei kaputter Konfiguration stellt ein Knopf die mitgelieferte wieder her. | Nur Protokoll (bisher). | Ausschlüsse gingen still verloren; eine kaputte Konfiguration war eine Sackgasse. |
| E-144 | Schalter „Gewerbliche Nutzung“: Quellen nur für private Nutzung (Yahoo, Tiingo, Coin Metrics, AQR, JST) bleiben aus. Das Tool zeigt fehlende Kurse und bietet eine Vorlage für alle Klassen in einer Datei. Fehlt etwas, gibt es keine neue Empfehlung. | Quellen von Hand in `sources.yaml` abschalten (bisher). | Family Offices und Stiftungen brauchen eigene Datenrechte; bisher war der Weg dorthin mühsam. |
| E-145 | Die Begründung von Methode B nennt das Gedächtnis des Modells, wenn es mehr als die Hälfte des Vorsprungs erklärt, und seit wann das Modell dort steht. Die Kennzahl „Stärke der Anpassung“ heißt „Einigkeit der Methoden“. | Nur Merkmale nennen (bisher). | Die Merkmale erklärten am 30.11.2026 weniger als die Hälfte der Aussage. |
| E-146 | Beim ersten Start wählt der Nutzer Umsetzung und Makro-Einfluss selbst, ohne Vorauswahl; „Ohne“ steht gleichwertig daneben. Bis dahin gelten die Standards. Offene Aufgaben stehen in der Übersicht vor der Makrolage. | Standard ändern (entscheidet Tobias). | Der Mehrwert der Makro-Anpassung ist nicht belegt; das sollte keine stille Voreinstellung entscheiden. |

### 29.12.2026: Befunde einer sechsten unabhängigen Prüfung

E-147 stand **vor** dem neuen Backtest fest (`prior_trials` 108).

| Nr. | Entscheidung | Alternativen | Grund |
| --- | --- | --- | --- |
| E-147 | „Kompakt“ legt nach fester Zuordnung zusammen (`compact_groups` in `base.yaml`): lange Staatsanleihen, riskante Anleihen, Gold mit Rohstoffen, Infrastruktur mit Immobilien, Trendfolge mit Bitcoin, dazu ein Weltfonds. Ersetzt die Schwelle von 10 % aus E-142. Bei jeder Umsetzung stehen Zahl der Positionen, geschätzte Schwankung und größte Position. | Schwelle mit Puffer (braucht einen Zustand und hängt vom Startzeitpunkt ab). | An der Schwelle sprang das Portfolio um bis zu ein Viertel je Quartal, und Staatsanleihen gingen in High Yield auf. |
| E-148 | Aufträge unter der Mindestgröße entfallen auch dann, wenn dadurch eine Seite leer wird, außer der Plan bewegt mindestens 2 Prozentpunkte oder enthält Pflichtverkäufe. | Voller Plan (bisher). | Direkt nach der Ausführung erschien eine Liste mit Aufträgen über wenige Euro. |
| E-149 | Bericht und Seite „Wie die Gewichte entstehen“ nennen, wie oft die Annahmen je Umfeld das Vorzeichen der Historie trafen. | Annahmen anpassen (verstößt gegen Regel 3). | Die Tabelle stand im Bericht, das Fazit fehlte. |
| E-150 | Der Rechenweg erklärt das Basisgewicht mit Zahlen für Risikoparität, Profil und Umsetzung; der Aufklapptext richtet sich nach dem Profil. | Ein Text für alle (bisher). | Außerhalb des Standardprofils war die Begründung falsch. |
| E-151 | Zahlen in den freien Abschnitten von `base.yaml` werden beim Laden geprüft. Weicht die Konfiguration von der des letzten Datenlaufs ab, bittet die Oberfläche um einen neuen Lauf. | – | Ein Tippfehler fiel erst beim Rechnen auf. |

### 29.12.2026: Befunde einer siebten unabhängigen Prüfung

E-152 folgt aus der Konstruktion und stand **vor** dem neuen Backtest fest (`prior_trials` 120).

| Nr. | Entscheidung | Alternativen | Grund |
| --- | --- | --- | --- |
| E-152 | Die Überzeugung ist der kleinere Wert aus Ähnlichkeit der Wahrscheinlichkeiten und gemeinsamer Richtung. Zeigen die Methoden auseinander, sagen Übersicht und Bericht das ausdrücklich. Ändert Spezifikation 5.4. | Nur die Worte ändern; nur die Richtung verwenden. | Ist Methode A unsicher, war die Ähnlichkeit fast immer mittel bis hoch, auch bei gegensätzlicher Sicht. „Zurückhaltend“ soll nur übereinstimmende Signale umsetzen. |
| E-153 | Obergrenzen haben 0,5 Prozentpunkte Spielraum für Kursbewegungen; Ausschlüsse nicht. Eigene Vorgaben und Grenzen des Programms werden verschieden benannt. | Ohne Spielraum (bisher). | 3,05 statt 3 % Bitcoin löste einen Alarm und einen Verkauf über 50 € aus. |
| E-154 | Die Startauswahl gibt einen klaren Rat, solange der Rückblick gegen die Makro-Anpassung spricht. Der Standard bleibt. | Standard „Ohne“ (entscheidet Tobias). | Der Hinweis „nicht belegt“ allein überlässt Laien die Deutung. |
| E-155 | Der Monatslauf unterscheidet „Hinweis“ (berührt die Hauptempfehlung nicht) und „Warnung“. | Ein Zustand für beides (bisher). | Drei von fünf Schritten trugen ständig „Warnung“. |
| E-156 | Kennzahlen und Texte zur Umsetzung richten sich nach der Auswahl auf der Seite. | Fester Text (bisher). | Beim Profil Offensiv war er falsch. |
| E-157 | Eigene Kurse lassen sich als CSV oder Excel übernehmen: eine Spalte je Klasse oder eine Zeile je Kurs, zugeordnet über Kürzel, Name oder ISIN. Die Datei wird vor der Übernahme vollständig geprüft. | Kostenpflichtigen Anbieter anbinden (Regel 7). | Banken und Datendienste exportieren solche Formate; das Umbauen von Hand entfällt. |
| E-158 | Fortschritt, Schnappschüsse, Einstellungen und Umschichtungen werden über eine gemeinsame Funktion geschrieben (`write_atomic`). Ist die Datei unter Windows gerade zum Lesen geöffnet, wartet sie kurz und versucht es erneut. | Fehler wie bisher übergehen. | Der Windows-Test zeigte es: Las die Oberfläche genau beim Speichern, ging die Meldung „fertig“ verloren. |

**Abweichung von Spezifikation 9.5:** Berechnete Anleiherenditen sollen mit einem echten Fonds über 0,95
korrelieren. Erreicht wird das nur bei langen US-Staatsanleihen (0,98) und inflationsindexierten Anleihen
(0,96), nicht bei EUR kurz (0,73), EUR lang (0,85) und Unternehmensanleihen (0,64 bis 0,93). Grund: Es gibt
frei nur Renditen deutscher Anleihen und Monatsdurchschnitte, die Fonds halten Anleihen der ganzen
Eurozone. Bessere freie Reihen sind nicht bekannt. Die Reihen bleiben, weil sie nur die Zeit vor den Fonds
füllen und die laufende Empfehlung nicht berühren; Backtest-Bericht und „Mein Profil“ nennen die Näherung.

## Festzuschreibende Parameter mit Status „Entwurf"

**Seit E-84 (18.11.2026) festgeschrieben.** Diese Werte stehen in `config/`, sind aber in der Spezifikation nicht oder nicht eindeutig
beziffert. Sie müssen bestätigt sein, bevor der jeweilige Meilenstein beginnt, und sind
danach festgeschrieben.

| Datei | Parameter | Entwurf | Fällig vor |
| --- | --- | --- | --- |
| `regime_map.yaml` | Erwartungsvektoren je Klasse und Quadrant (−2 bis +2) | aus Abbildung 4.2 und „Rolle im Regime" abgeleitet | M2 |
| `indicators.yaml` | Eurozone: OECD-Frühindikator Deutschland als Näherung; kein freier 5J5J-Inflationsswap; Lohnreihe fehlt | siehe Datei | M2 |
| `base.yaml` | Bitcoin im Stagflations-Korb; Halbwertszeit 30 Monate; tau 0,05; „kleine Klassen" für ±5 Pp. | siehe Datei | M5 |
| `debt_cycle.yaml` | lambda je Phase; Anteil der US-Aktien-Umschichtung (25 %); Obergrenze ungesichertes USD-Exposure (30 %); Quantile 35/60/80 und Zusatzregeln (E-63) | siehe Datei | M6 (nach dem Lauf mit echten Daten bestätigen) |
| `backtest.yaml` | Kosten für Trendfolge (20 Bp.) und Bitcoin (25 Bp.) | siehe Datei | M6 |

## Prüfstatus der Kennungen

Arbeitsregel: Ticker, Startdaten und Reihen-IDs vor Verwendung prüfen. Geprüft wurde im
Lauf mit echten Daten vom 17.11.2026 (GitHub-Workflow „Live-Daten", ohne API-Keys). Die
vollständige Liste mit Start, Ende und Anzahl der Werte je Reihe steht in
`docs/checkpoints/M1-validierung-2026-11-17.md`, Tabelle „Rohreihen je Quelle".

| Bereich | Stand |
| --- | --- |
| Alle Yahoo-Ticker (US-Fonds und ETFs, `IBCA.DE`, `EUNH.DE`, `IQQI.DE`, `HICL.L`, `INPP.L`, `3IN.L`, `URTH`, `BTC-USD`, `GC=F`) | bestätigt |
| FRED-Reihen über den CSV-Abruf (Renditen, Wechselkurse, Makro) | bestätigt; ICE-BofA-Spread nur drei Jahre |
| EZB (Wechselkurse, €STR, EONIA, Euribor), OECD (Zinsen, Frühindikatoren), BIS (Kreditlücke, Schuldendienst), Bundesbank (Zinsstruktur, D-Mark) | bestätigt |
| Kenneth French (alle sieben Dateien, auch `.Dat`), AQR (Trendfolge, Rohstoffe), Nareit, Weltbank | bestätigt |
| Coin Metrics | bestätigt mit `PriceUSD` |
| Eurostat | drei von vier Reihen bestätigt; Arbeitslosenquote (`une_rt_m`) wird abgelehnt |
| EZB Kern-HVPI (`ICP/M.U2.N.XEF000.4.INX`) | liefert Daten, endet aber 12/2025 |
| FRED mit API-Key (ALFRED-Vintages), Tiingo | **ungeprüft**, braucht die Keys |
| Emittenten-NAVs, MSCI, Infrastructure Investor, JST | **ungeprüft** (kein automatischer Abruf freigegeben bzw. erst ab M4 gebraucht) |
