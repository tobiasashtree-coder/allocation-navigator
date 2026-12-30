# Backtest

Erstellt: 30.12.2026 11:36 UTC · Basiswährung EUR · Konfigurations-Hash `3cc20c1642d5` (Parameter vor dem Lauf festgeschrieben)

Start 31.03.1973 (erste Entscheidung mit 60 Monaten Historie), quartalsweise Umschichtung mit No-Trade-Band, Kosten je Klasse. * = nicht umsetzbar (Obergrenze). „Mehrrendite risikogleich“ ist der Vorsprung bei gleicher Volatilität wie die Basis.

Einschränkungen: Die Eurozone-Reihen und der OECD-Frühindikator gibt es nur im heutigen, nachträglich revidierten Stand; sie gelten erst nach ihrer Veröffentlichungsfrist als bekannt. Auch US-Reihen gibt es in damaliger Fassung erst, seit Datenstände gespeichert werden (ALFRED); davor zählt der erste gespeicherte Stand mit derselben Frist. Den Anteil je Reihe nennt der Validierungsbericht. Trendfolge beruht bis 2019 auf einer Faktorreihe (AQR) mit angenommenen Kosten, Bitcoin gibt es ab 2010; dass es heute dazugehört, ist Wissen im Nachhinein (Vergleich: Basis ohne Bitcoin). Wo Aktien nach Marktgröße verteilt sind (60/40, Weltmarkt, Einfach, Kompakt, Wachstum, Offensiv), gelten die damaligen Marktgewichte, geschätzt aus sieben gerundeten Stützjahren und den Renditen dazwischen; vor 1997 ist das grob (E-159). Gold beruht bis 2004 auf Monatsdurchschnitten; das glättet die Schwankung und kann sein Gewicht erhöhen. Rückgänge sind aus Monatsendwerten gerechnet, innerhalb eines Monats waren sie höher. Wo Ersatzreihen an echte Fonds anschließen, nutzt die Angleichung die ersten 36 Monate nach der Naht. Berechnete Anleiherenditen (EUR-Staatsanleihen kurz bis 2008, EUR-Staatsanleihen lang bis 2009, US-Treasuries lang bis 1986, Unternehmensanleihen IG bis 1993) laufen den späteren Fonds nur grob gleich: Die Korrelation liegt bei 0,6 bis 0,9 statt der angestrebten 0,95 (Prüfbericht der Daten, „Synthetische Reihen gegen Fonds“). Die Zeit davor ist deshalb eine Näherung. Der Prüfzeitraum ist nicht unberührt (Regeln wurden im November 2026 nach Ansicht von Episoden ab 2008 gewählt, die Kette im Dezember 2026 nach dem ersten Backtest umgebaut). Die Schwellen des Schuldenzyklus beruhen auf Daten bis 2020. Das Overlay läuft hier mit der gemessenen, in der Empfehlung mit der manuellen Phase.

## Prüfzeitraum ab 2008-01 (überwiegend echte Fonds, einzelne Ersatzreihen)

| Strategie | Rendite p. a. | Volatilität | Sharpe | Sortino | Max. Drawdown | Calmar | Schlechteste 12 M. | CVaR 5 % (Monat) | Tracking Error | Information Ratio | Mehrrendite risikogleich | Umschlag p. a. | Kosten p. a. |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Basis (statisch) | 5,8 % | 5,5 % | 0,90 | 1,45 | −9,9 % | 0,58 | −8,2 % | −3,3 % | 0,0 % |  | 0,00 % | 6,2 % | 0,01 % |
| A mit Bestätigung durch B | 5,6 % | 5,5 % | 0,87 | 1,41 | −9,6 % | 0,58 | −8,0 % | −3,3 % | 0,9 % | −0,25 | −0,20 % | 12,3 % | 0,03 % |
| Basis, Aktienregionen nach Marktgröße | 6,1 % | 5,6 % | 0,96 | 1,55 | −9,2 % | 0,66 | −8,5 % | −3,3 % | 0,6 % | 0,53 | 0,29 % | 6,5 % | 0,02 % |
| Basis, einfache Umsetzung | 5,8 % | 5,4 % | 0,93 | 1,52 | −8,3 % | 0,69 | −8,2 % | −3,1 % | 1,0 % | −0,01 | 0,13 % | 7,9 % | 0,02 % |
| Basis, kompakte Umsetzung | 5,2 % | 4,9 % | 0,89 | 1,50 | −7,6 % | 0,68 | −7,6 % | −2,8 % | 1,9 % | −0,33 | −0,07 % | 6,1 % | 0,01 % |
| Basis ohne Bitcoin | 4,8 % | 5,2 % | 0,79 | 1,21 | −9,9 % | 0,49 | −7,4 % | −3,3 % | 1,5 % | −0,61 | −0,65 % | 3,9 % | 0,01 % |
| A mit Bestätigung durch B + Schuldenzyklus | 5,6 % | 5,6 % | 0,86 | 1,37 | −10,6 % | 0,52 | −7,5 % | −3,4 % | 1,0 % | −0,21 | −0,26 % | 13,2 % | 0,03 % |
| nur Methode A | 5,3 % | 5,5 % | 0,83 | 1,33 | −9,6 % | 0,55 | −7,2 % | −3,4 % | 1,2 % | −0,37 | −0,42 % | 18,2 % | 0,04 % |
| nur Methode B | 6,0 % | 5,3 % | 0,98 | 1,68 | −10,3 % | 0,58 | −10,1 % | −3,0 % | 1,9 % | 0,07 | 0,39 % | 21,5 % | 0,05 % |
| 60/40 (EUR) | 7,0 % | 8,7 % | 0,73 | 1,11 | −26,1 % | 0,27 | −21,7 % | −5,5 % | 6,2 % | 0,22 | −0,96 % | 5,0 % | 0,01 % |
| Risikoparität ohne Körbe | 5,8 % | 5,3 % | 0,93 | 1,52 | −9,3 % | 0,62 | −9,3 % | −3,1 % | 1,2 % | −0,04 | 0,14 % | 7,7 % | 0,02 % |
| Basis, nur Korrelationen geschrumpft | 3,7 % | 3,9 % | 0,76 | 1,16 | −7,7 % | 0,48 | −7,5 % | −2,5 % | 2,3 % | −0,92 | −0,83 % | 6,3 % | 0,01 % |
| Basis, doppelte Klassen hälftig | 5,5 % | 5,4 % | 0,88 | 1,40 | −9,7 % | 0,57 | −9,2 % | −3,2 % | 0,5 % | −0,53 | −0,11 % | 6,1 % | 0,01 % |
| Gleichgewichtung | 7,9 % | 8,8 % | 0,82 | 1,46 | −15,2 % | 0,52 | −15,2 % | −4,9 % | 5,9 % | 0,38 | −0,45 % | 4,3 % | 0,01 % |
| Minimum-Varianz | 4,3 % | 3,8 % | 0,91 | 1,56 | −7,8 % | 0,55 | −7,7 % | −2,1 % | 2,7 % | −0,58 | 0,00 % | 16,9 % | 0,04 % |
| Voraussicht (nicht umsetzbar) * | 6,6 % | 5,3 % | 1,08 | 1,92 | −8,7 % | 0,75 | −6,7 % | −2,8 % | 2,2 % | 0,33 | 0,95 % | 24,5 % | 0,05 % |
| Einfluss: Ausgewogen | 5,4 % | 5,4 % | 0,85 | 1,37 | −9,1 % | 0,59 | −7,4 % | −3,3 % | 1,2 % | −0,32 | −0,32 % | 16,7 % | 0,04 % |
| Einfluss: Stark | 5,3 % | 5,5 % | 0,83 | 1,32 | −9,2 % | 0,58 | −7,3 % | −3,4 % | 1,5 % | −0,31 | −0,44 % | 26,7 % | 0,06 % |

## Entwicklungszeitraum bis 2007-12 (mit Backfill, teils synthetisch)

| Strategie | Rendite p. a. | Volatilität | Sharpe | Sortino | Max. Drawdown | Calmar | Schlechteste 12 M. | CVaR 5 % (Monat) | Tracking Error | Information Ratio | Mehrrendite risikogleich | Umschlag p. a. | Kosten p. a. |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Basis (statisch) | 8,2 % | 5,7 % | 0,44 | 0,69 | −8,1 % | 1,02 | −7,0 % | −2,8 % | 0,0 % |  | 0,00 % | 8,6 % | 0,02 % |
| A mit Bestätigung durch B | 8,3 % | 5,7 % | 0,45 | 0,71 | −8,3 % | 0,99 | −7,0 % | −2,7 % | 0,6 % | 0,07 | 0,06 % | 13,5 % | 0,03 % |
| Basis, Aktienregionen nach Marktgröße | 8,2 % | 5,8 % | 0,43 | 0,68 | −8,3 % | 0,98 | −6,8 % | −2,8 % | 0,4 % | −0,14 | −0,07 % | 8,6 % | 0,02 % |
| Basis, einfache Umsetzung | 8,0 % | 5,8 % | 0,39 | 0,61 | −9,6 % | 0,83 | −7,7 % | −2,8 % | 0,8 % | −0,33 | −0,30 % | 10,7 % | 0,03 % |
| Basis, kompakte Umsetzung | 7,5 % | 5,8 % | 0,32 | 0,51 | −9,4 % | 0,80 | −7,0 % | −2,7 % | 1,8 % | −0,39 | −0,70 % | 9,2 % | 0,02 % |
| Basis ohne Bitcoin | 8,2 % | 5,7 % | 0,44 | 0,69 | −8,1 % | 1,02 | −7,0 % | −2,8 % | 0,0 % |  | 0,00 % | 8,6 % | 0,02 % |
| A mit Bestätigung durch B + Schuldenzyklus | 8,2 % | 5,9 % | 0,42 | 0,66 | −9,5 % | 0,86 | −7,7 % | −2,9 % | 0,7 % | −0,09 | −0,11 % | 13,9 % | 0,03 % |
| nur Methode A | 8,4 % | 5,9 % | 0,46 | 0,73 | −8,3 % | 1,02 | −7,0 % | −2,8 % | 1,0 % | 0,16 | 0,09 % | 20,1 % | 0,04 % |
| nur Methode B | 8,8 % | 6,2 % | 0,49 | 0,77 | −10,0 % | 0,88 | −8,4 % | −3,1 % | 1,6 % | 0,31 | 0,30 % | 26,4 % | 0,06 % |
| 60/40 (EUR) | 7,6 % | 10,1 % | 0,22 | 0,31 | −31,4 % | 0,24 | −24,2 % | −6,1 % | 7,2 % | −0,04 | −1,25 % | 8,3 % | 0,01 % |
| Risikoparität ohne Körbe | 8,4 % | 5,0 % | 0,53 | 0,82 | −6,3 % | 1,33 | −5,7 % | −2,5 % | 1,6 % | 0,08 | 0,50 % | 8,9 % | 0,02 % |
| Basis, nur Korrelationen geschrumpft | 7,5 % | 4,3 % | 0,42 | 0,65 | −6,3 % | 1,19 | −4,8 % | −2,0 % | 1,7 % | −0,42 | −0,12 % | 9,8 % | 0,02 % |
| Basis, doppelte Klassen hälftig | 8,3 % | 5,6 % | 0,46 | 0,74 | −7,3 % | 1,14 | −6,7 % | −2,7 % | 0,5 % | 0,14 | 0,15 % | 8,3 % | 0,02 % |
| Gleichgewichtung | 9,8 % | 8,0 % | 0,51 | 0,79 | −13,8 % | 0,71 | −12,1 % | −4,4 % | 3,4 % | 0,47 | 0,42 % | 8,3 % | 0,02 % |
| Minimum-Varianz | 6,8 % | 3,3 % | 0,34 | 0,50 | −4,8 % | 1,41 | −1,8 % | −1,5 % | 3,6 % | −0,39 | −0,60 % | 13,0 % | 0,03 % |
| Voraussicht (nicht umsetzbar) * | 9,5 % | 6,3 % | 0,58 | 0,96 | −7,8 % | 1,22 | −6,3 % | −3,2 % | 2,1 % | 0,57 | 0,83 % | 35,1 % | 0,08 % |
| Einfluss: Ausgewogen | 8,3 % | 5,8 % | 0,45 | 0,72 | −8,2 % | 1,02 | −7,1 % | −2,8 % | 0,8 % | 0,11 | 0,07 % | 19,1 % | 0,04 % |
| Einfluss: Stark | 8,5 % | 6,0 % | 0,46 | 0,72 | −8,1 % | 1,04 | −6,5 % | −3,0 % | 1,4 % | 0,16 | 0,10 % | 28,6 % | 0,06 % |

## Gesamte Historie

| Strategie | Rendite p. a. | Volatilität | Sharpe | Sortino | Max. Drawdown | Calmar | Schlechteste 12 M. | CVaR 5 % (Monat) | Tracking Error | Information Ratio | Mehrrendite risikogleich | Umschlag p. a. | Kosten p. a. |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Basis (statisch) | 7,4 % | 5,7 % | 0,60 | 0,95 | −9,9 % | 0,74 | −9,3 % | −3,0 % | 0,0 % |  | 0,00 % | 7,7 % | 0,02 % |
| A mit Bestätigung durch B | 7,3 % | 5,6 % | 0,59 | 0,95 | −9,6 % | 0,76 | −8,6 % | −3,0 % | 0,7 % | −0,08 | −0,03 % | 13,1 % | 0,03 % |
| Basis, Aktienregionen nach Marktgröße | 7,5 % | 5,7 % | 0,61 | 0,97 | −9,2 % | 0,81 | −8,5 % | −3,0 % | 0,5 % | 0,15 | 0,05 % | 7,9 % | 0,02 % |
| Basis, einfache Umsetzung | 7,2 % | 5,7 % | 0,57 | 0,91 | −9,6 % | 0,75 | −8,2 % | −2,9 % | 0,9 % | −0,19 | −0,18 % | 9,7 % | 0,02 % |
| Basis, kompakte Umsetzung | 6,7 % | 5,5 % | 0,50 | 0,81 | −9,4 % | 0,71 | −7,6 % | −2,8 % | 1,8 % | −0,37 | −0,58 % | 8,1 % | 0,02 % |
| Basis ohne Bitcoin | 7,0 % | 5,6 % | 0,55 | 0,87 | −9,9 % | 0,71 | −9,3 % | −3,0 % | 0,9 % | −0,36 | −0,26 % | 6,9 % | 0,02 % |
| A mit Bestätigung durch B + Schuldenzyklus | 7,2 % | 5,8 % | 0,57 | 0,90 | −10,6 % | 0,68 | −9,7 % | −3,1 % | 0,8 % | −0,14 | −0,17 % | 13,7 % | 0,03 % |
| nur Methode A | 7,3 % | 5,8 % | 0,58 | 0,93 | −9,6 % | 0,76 | −9,2 % | −3,0 % | 1,1 % | −0,05 | −0,10 % | 19,4 % | 0,04 % |
| nur Methode B | 7,8 % | 5,9 % | 0,64 | 1,03 | −10,3 % | 0,75 | −10,1 % | −3,1 % | 1,7 % | 0,22 | 0,25 % | 24,7 % | 0,05 % |
| 60/40 (EUR) | 7,4 % | 9,6 % | 0,38 | 0,55 | −31,4 % | 0,24 | −24,2 % | −5,9 % | 6,9 % | 0,05 | −1,23 % | 7,1 % | 0,01 % |
| Risikoparität ohne Körbe | 7,5 % | 5,1 % | 0,67 | 1,07 | −9,3 % | 0,81 | −9,3 % | −2,7 % | 1,4 % | 0,05 | 0,42 % | 8,5 % | 0,02 % |
| Basis, nur Korrelationen geschrumpft | 6,2 % | 4,2 % | 0,53 | 0,82 | −7,7 % | 0,81 | −7,5 % | −2,2 % | 1,9 % | −0,62 | −0,40 % | 8,6 % | 0,02 % |
| Basis, doppelte Klassen hälftig | 7,3 % | 5,5 % | 0,61 | 0,97 | −9,7 % | 0,76 | −9,2 % | −2,9 % | 0,5 % | −0,10 | 0,06 % | 7,6 % | 0,02 % |
| Gleichgewichtung | 9,2 % | 8,3 % | 0,63 | 1,02 | −17,3 % | 0,53 | −15,6 % | −4,6 % | 4,4 % | 0,41 | 0,16 % | 6,9 % | 0,02 % |
| Minimum-Varianz | 5,9 % | 3,5 % | 0,55 | 0,87 | −7,8 % | 0,76 | −7,7 % | −1,8 % | 3,3 % | −0,44 | −0,26 % | 14,4 % | 0,03 % |
| Voraussicht (nicht umsetzbar) * | 8,4 % | 6,0 % | 0,74 | 1,24 | −8,7 % | 0,97 | −6,7 % | −3,1 % | 2,1 % | 0,48 | 0,78 % | 31,4 % | 0,07 % |
| Einfluss: Ausgewogen | 7,3 % | 5,7 % | 0,59 | 0,93 | −9,1 % | 0,80 | −8,6 % | −3,0 % | 1,0 % | −0,08 | −0,08 % | 18,2 % | 0,04 % |
| Einfluss: Stark | 7,3 % | 5,8 % | 0,58 | 0,91 | −9,2 % | 0,80 | −8,5 % | −3,1 % | 1,4 % | −0,02 | −0,12 % | 27,9 % | 0,06 % |

## Stressphasen (Rendite über die Phase in %)

| Phase | Basis (statisch) | A mit Bestätigung durch B | Basis, Aktienregionen nach Marktgröße | Basis, einfache Umsetzung | Basis, kompakte Umsetzung | Basis ohne Bitcoin | A mit Bestätigung durch B + Schuldenzyklus | nur Methode A | nur Methode B | 60/40 (EUR) | Risikoparität ohne Körbe | Basis, nur Korrelationen geschrumpft | Basis, doppelte Klassen hälftig | Gleichgewichtung | Minimum-Varianz | Voraussicht (nicht umsetzbar) | Einfluss: Ausgewogen | Einfluss: Stark |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Stagflation der 1970er (1973-04 bis 1981-12) | +111,4 | +109,9 | +109,0 | +109,0 | +103,3 | +111,4 | +109,9 | +116,1 | +122,3 | +55,6 | +102,9 | +95,0 | +109,0 | +147,7 | +79,5 | +151,1 | +111,4 | +116,8 |
| Platzen der Dotcom-Blase (2000-03 bis 2002-10) | +7,6 | +8,2 | +7,9 | +7,6 | +8,3 | +7,6 | +6,3 | +8,7 | +14,0 | −20,1 | +11,0 | +10,5 | +10,3 | +0,2 | +14,0 | +8,3 | +8,4 | +10,0 |
| Finanzkrise (2007-10 bis 2009-03) | −3,5 | −2,1 | −3,1 | −1,7 | −0,1 | −3,5 | −3,7 | −2,8 | +6,8 | −26,9 | −3,3 | −0,4 | −3,2 | −14,8 | +3,2 | +8,5 | −1,9 | −1,6 |
| Corona-Einbruch (2020-02 bis 2020-04) | −4,1 | −3,7 | −3,7 | −3,3 | −1,9 | −3,9 | −3,7 | −4,0 | −2,9 | −6,4 | −4,0 | −2,7 | −3,9 | −5,9 | −2,4 | 0,0 | −4,0 | −4,7 |
| Inflation und Zinsanstieg 2022 (2022-01 bis 2022-12) | −8,2 | −8,0 | −8,5 | −8,2 | −7,6 | −7,4 | −7,5 | −7,2 | −10,1 | −15,6 | −9,3 | −7,5 | −9,2 | −9,6 | −7,7 | −6,7 | −7,4 | −7,3 |

## Placebo: gleiche Abweichungen, zufälliger Zeitpunkt

1000 zufällige Reihenfolgen der Regime-Episoden von „A mit Bestätigung durch B“. Ein p-Wert unter 0,05 hieße: Das Timing ist besser als Zufall.

| Maß | echte Strategie | Placebo Median | p-Wert |
| --- | --- | --- | --- |
| Information Ratio, gesamte Historie (Hauptmaß) | −0,077 | −0,062 | 0,542 |
| Information Ratio, Prüfzeitraum | −0,246 | −0,033 | 0,806 |
| Sharpe Ratio, gesamte Historie | 0,594 | 0,591 | 0,446 |

## Anlegerprofile

Feste Mischungen aus Basis, Aktien weltweit und Geldmarkt (E-116), nach Kosten, je Zeitraum ohne und mit Makro-Anpassung (Stufe Zurückhaltend). Alle Renditen sind nominal; „nach Inflation“ zieht die Verbraucherpreise der Basiswährung ab, soweit es sie gibt. Unterschiede von einigen Zehntelpunkten zwischen den Tabellen können allein daran liegen, wann das 2-Punkte-Band eine Umschichtung auslöst; sie sind kein Beleg für einen Vorteil.

**gesamt, ohne Anpassung**

| Profil | Rendite p. a. | Vorsprung vor Geldmarkt | Volatilität | Größter Verlust | Schlechteste 12 M. | Längste Durststrecke (Monate) | Vorsprung ohne Bitcoin |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Defensiv (60 % Basis, 40 % Geldmarkt) | 6,2 % | 2,2 % | 3,6 % | −5,7 % | −5,7 % | 26 | 1,9 % |
| Ausgeglichen (nur die Basis) | 7,4 % | 3,4 % | 5,7 % | −9,9 % | −9,3 % | 26 | 3,1 % |
| Wachstum (65 % Basis, 35 % Aktien weltweit) | 8,1 % | 4,1 % | 8,5 % | −23,0 % | −19,0 % | 55 | 3,8 % |
| Offensiv (35 % Basis, 65 % Aktien weltweit) | 8,4 % | 4,5 % | 11,8 % | −37,6 % | −27,6 % | 73 | 4,3 % |

**gesamt, mit Anpassung**

| Profil | Rendite p. a. | Vorsprung vor Geldmarkt | Volatilität | Größter Verlust | Schlechteste 12 M. | Längste Durststrecke (Monate) | Vorsprung ohne Bitcoin |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Defensiv (60 % Basis, 40 % Geldmarkt) | 6,1 % | 2,1 % | 3,5 % | −5,4 % | −4,7 % | 22 | 1,9 % |
| Ausgeglichen (nur die Basis) | 7,3 % | 3,4 % | 5,6 % | −9,6 % | −8,6 % | 23 | 3,0 % |
| Wachstum (65 % Basis, 35 % Aktien weltweit) | 8,1 % | 4,1 % | 8,5 % | −21,2 % | −18,9 % | 54 | 3,9 % |
| Offensiv (35 % Basis, 65 % Aktien weltweit) | 8,4 % | 4,4 % | 11,7 % | −36,6 % | −26,6 % | 67 | 4,3 % |

**ab 2008, ohne Anpassung**

| Profil | Rendite p. a. | Vorsprung vor Geldmarkt | Volatilität | Größter Verlust | Schlechteste 12 M. | Längste Durststrecke (Monate) | Rendite nach Inflation | Vorsprung ohne Bitcoin |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Defensiv (60 % Basis, 40 % Geldmarkt) | 4,0 % | 3,3 % | 3,5 % | −5,7 % | −5,7 % | 26 | 1,9 % | 2,5 % |
| Ausgeglichen (nur die Basis) | 5,8 % | 5,0 % | 5,5 % | −9,9 % | −8,2 % | 26 | 3,6 % | 4,1 % |
| Wachstum (65 % Basis, 35 % Aktien weltweit) | 7,5 % | 6,8 % | 7,6 % | −20,5 % | −18,2 % | 26 | 5,3 % | 5,9 % |
| Offensiv (35 % Basis, 65 % Aktien weltweit) | 8,6 % | 7,8 % | 10,2 % | −32,4 % | −27,6 % | 34 | 6,3 % | 7,3 % |

**ab 2008, mit Anpassung**

| Profil | Rendite p. a. | Vorsprung vor Geldmarkt | Volatilität | Größter Verlust | Schlechteste 12 M. | Längste Durststrecke (Monate) | Rendite nach Inflation | Vorsprung ohne Bitcoin |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Defensiv (60 % Basis, 40 % Geldmarkt) | 3,7 % | 2,9 % | 3,4 % | −5,4 % | −4,5 % | 22 | 1,5 % | 2,3 % |
| Ausgeglichen (nur die Basis) | 5,6 % | 4,8 % | 5,5 % | −9,6 % | −8,0 % | 23 | 3,4 % | 3,8 % |
| Wachstum (65 % Basis, 35 % Aktien weltweit) | 7,3 % | 6,5 % | 7,5 % | −18,5 % | −16,2 % | 26 | 5,1 % | 5,8 % |
| Offensiv (35 % Basis, 65 % Aktien weltweit) | 8,3 % | 7,6 % | 10,0 % | −30,7 % | −26,0 % | 35 | 6,1 % | 7,1 % |

## Makro-Einfluss: Wo er verloren geht

| Umgeschichteter Anteil des Portfolios | Durchschnitt % | zuletzt % |
| --- | --- | --- |
| Ein Umfeld sicher, beide Methoden einig | 17,7 | 27,0 |
| mit vereinheitlichtem Score | 8,3 | 7,6 |
| mit den tatsächlichen Wahrscheinlichkeiten | 7,2 | 5,8 |
| mit der Übereinstimmung von A und B | 4,1 | 3,4 |

Üblicher Ausschlag (Standardabweichung): einzelner Indikator 1,05, Score einer Region (USA) 0,75, Score insgesamt 0,73. Die Umrechnung in Wahrscheinlichkeiten ist auf 1 ausgelegt.

## Makro-Einfluss: Stufen im Vergleich

Stufen und Bausteine standen vor dem Lauf fest (E-109). Jede Stufe hat ihren eigenen Placebo-Test. „Abweichung Ø“ vergleicht die Ziele mit der Basis, „gehalten Ø“ die Bestände: Unter 2 Prozentpunkten wird nicht gehandelt.

| Stufe | Abweichung Ø | gehalten Ø | Tracking Error | Rendite p. a. | Sharpe | Max. Drawdown | Information Ratio | p-Wert | Rendite p. a. ab 2008 | Sharpe ab 2008 | Information Ratio ab 2008 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Zurückhaltend | 4,1 % | 5,0 % | 0,7 % | 7,3 % | 0,59 | −9,6 % | −0,08 | 0,54 | 5,6 % | 0,87 | −0,25 |
| nur Score vereinheitlicht | 4,8 % | 5,6 % | 0,9 % | 7,3 % | 0,59 | −9,8 % | −0,06 | 0,50 | 5,4 % | 0,85 | −0,31 |
| nur Vergleich der Richtung | 5,5 % | 6,1 % | 0,9 % | 7,3 % | 0,59 | −9,9 % | −0,06 | 0,48 | 5,4 % | 0,84 | −0,35 |
| Ausgewogen | 6,4 % | 6,7 % | 1,0 % | 7,3 % | 0,59 | −9,1 % | −0,08 | 0,54 | 5,4 % | 0,85 | −0,32 |
| Stark | 10,7 % | 10,1 % | 1,4 % | 7,3 % | 0,58 | −9,2 % | −0,02 | 0,38 | 5,3 % | 0,83 | −0,31 |

## Sensitivität (Parameter ±50 %, „A mit Bestätigung durch B“)

Die Information Ratio vergleicht mit der Basis; ändert der Parameter auch die Basis, dann mit dieser. Nicht geprüft ist das Fenster der z-Werte. Unterschiede von wenigen Hundertsteln oder Zehnteln sind Zufall: Bei gut 50 Jahren schwankt eine Information Ratio schon ohne jeden Effekt um etwa ±0,14. Kein Wert belegt einen Vorteil.

| Parameter | Faktor | Rendite p. a. | Sharpe | Information Ratio | Max. Drawdown |
| --- | --- | --- | --- | --- | --- |
| Stärke der Anpassung (Skalierung oder Grenze je Klasse) | ×0,5 | 7,3 % | 0,60 | −0,11 | −9,8 % |
| Stärke der Anpassung (Skalierung oder Grenze je Klasse) | ×1,5 | 7,4 % | 0,60 | −0,02 | −9,7 % |
| Tracking-Error-Grenze | ×0,5 | 7,4 % | 0,60 | −0,02 | −9,8 % |
| Tracking-Error-Grenze | ×1,5 | 7,3 % | 0,59 | −0,08 | −9,6 % |
| No-Trade-Band | ×0,5 | 7,3 % | 0,59 | 0,00 | −9,4 % |
| No-Trade-Band | ×1,5 | 7,3 % | 0,59 | −0,13 | −10,3 % |
| Umschlaggrenze | ×0,5 | 7,3 % | 0,59 | −0,08 | −9,6 % |
| Umschlaggrenze | ×1,5 | 7,3 % | 0,60 | −0,04 | −9,6 % |
| Schätzfenster der Kovarianz | ×0,5 | 7,5 % | 0,59 | −0,08 | −9,6 % |
| Schätzfenster der Kovarianz | ×1,5 | 7,3 % | 0,57 | −0,02 | −10,1 % |
| Halbwertszeit der Kovarianz | ×0,5 | 7,4 % | 0,60 | −0,04 | −9,6 % |
| Halbwertszeit der Kovarianz | ×1,5 | 7,2 % | 0,58 | −0,15 | −9,8 % |
| Steilheit der Wahrscheinlichkeiten (k) | ×0,5 | 7,3 % | 0,59 | −0,12 | −10,1 % |
| Steilheit der Wahrscheinlichkeiten (k) | ×1,5 | 7,4 % | 0,60 | −0,01 | −9,7 % |

## Deflated Sharpe Ratio: 1,000 bei 362 getesteten Varianten

Einschließlich der Varianten des ersten Backtests. Die Varianten sind einander ähnlich, der Wert fällt deshalb eher zu hoch aus. Er prüft nur, ob die Strategie überhaupt eine Überrendite gegenüber Cash hatte, nicht ob sie besser als die Basis war; dafür steht der Placebo-Test.

## Rendite je Regime (Methode A, Monatsmittel in %)

| Strategie | Deflationäre Rezession | Disinflationärer Aufschwung | Reflation / Überhitzung | Stagflation |
| --- | --- | --- | --- | --- |
| Basis (statisch) | +0,74 | +0,58 | +0,51 | +0,58 |
| A mit Bestätigung durch B | +0,70 | +0,58 | +0,54 | +0,59 |
| Basis, Aktienregionen nach Marktgröße | +0,75 | +0,59 | +0,53 | +0,58 |
| Basis, einfache Umsetzung | +0,71 | +0,57 | +0,52 | +0,58 |
| Basis, kompakte Umsetzung | +0,69 | +0,51 | +0,42 | +0,61 |
| Basis ohne Bitcoin | +0,73 | +0,54 | +0,49 | +0,55 |
| A mit Bestätigung durch B + Schuldenzyklus | +0,69 | +0,58 | +0,54 | +0,58 |
| nur Methode A | +0,67 | +0,58 | +0,56 | +0,61 |
| nur Methode B | +0,73 | +0,59 | +0,56 | +0,69 |
| 60/40 (EUR) | +1,08 | +0,64 | +0,45 | +0,24 |
| Risikoparität ohne Körbe | +0,75 | +0,62 | +0,51 | +0,55 |
| Basis, nur Korrelationen geschrumpft | +0,68 | +0,48 | +0,39 | +0,46 |
| Basis, doppelte Klassen hälftig | +0,73 | +0,58 | +0,52 | +0,57 |
| Gleichgewichtung | +0,98 | +0,69 | +0,68 | +0,67 |
| Minimum-Varianz | +0,60 | +0,53 | +0,36 | +0,42 |
| Voraussicht (nicht umsetzbar) | +0,71 | +0,66 | +0,63 | +0,81 |
| Einfluss: Ausgewogen | +0,67 | +0,59 | +0,56 | +0,59 |
| Einfluss: Stark | +0,66 | +0,59 | +0,58 | +0,59 |
