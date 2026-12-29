# Backtest

Erstellt: 29.12.2026 23:25 UTC · Basiswährung EUR · Konfigurations-Hash `9027804d0d22` (Parameter vor dem Lauf festgeschrieben)

Start 31.01.1973 (erste Entscheidung mit 60 Monaten Historie), quartalsweise Umschichtung mit No-Trade-Band, Kosten je Klasse. * = nicht umsetzbar (Obergrenze). „Mehrrendite risikogleich“ ist der Vorsprung bei gleicher Volatilität wie die Basis.

Einschränkungen: Die Eurozone-Reihen und der OECD-Frühindikator gibt es nur im heutigen, nachträglich revidierten Stand; sie gelten erst nach ihrer Veröffentlichungsfrist als bekannt. Trendfolge beruht bis 2019 auf einer Faktorreihe (AQR) mit angenommenen Kosten, lange EUR-Staatsanleihen bis 2009 auf berechneten Renditen, Bitcoin gibt es ab 2010; dass es heute dazugehört, ist Wissen im Nachhinein (Vergleich: Basis ohne Bitcoin). Wo Aktien nach Marktgröße verteilt sind (60/40, Weltmarkt, Einfach, Kompakt, Wachstum, Offensiv), gelten die damaligen Marktgewichte, geschätzt aus sieben gerundeten Stützjahren und den Renditen dazwischen; vor 1997 ist das grob (E-159). Gold beruht bis 2004 auf Monatsdurchschnitten; das glättet die Schwankung und kann sein Gewicht erhöhen. Rückgänge sind aus Monatsendwerten gerechnet, innerhalb eines Monats waren sie höher. Wo Ersatzreihen an echte Fonds anschließen, nutzt die Angleichung die ersten 36 Monate nach der Naht. Berechnete Anleiherenditen (EUR-Staatsanleihen bis 2008/2009, Unternehmensanleihen bis 1980) laufen den späteren Fonds nur grob gleich: Die Korrelation liegt bei 0,6 bis 0,9 statt der angestrebten 0,95 (Prüfbericht der Daten, „Synthetische Reihen gegen Fonds“). Die Zeit davor ist deshalb eine Näherung. Der Prüfzeitraum ist nicht unberührt (Regeln wurden im November 2026 nach Ansicht von Episoden ab 2008 gewählt, die Kette im Dezember 2026 nach dem ersten Backtest umgebaut). Die Schwellen des Schuldenzyklus beruhen auf Daten bis 2020. Das Overlay läuft hier mit der gemessenen, in der Empfehlung mit der manuellen Phase.

## Prüfzeitraum ab 2008-01 (überwiegend echte Fonds, einzelne Ersatzreihen)

| Strategie | Rendite p. a. | Volatilität | Sharpe | Sortino | Max. Drawdown | Calmar | Schlechteste 12 M. | CVaR 5 % (Monat) | Tracking Error | Information Ratio | Mehrrendite risikogleich | Umschlag p. a. | Kosten p. a. |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Basis (statisch) | 5,9 % | 5,7 % | 0,89 | 1,44 | −9,8 % | 0,60 | −8,8 % | −3,4 % | 0,0 % |  | 0,00 % | 6,4 % | 0,02 % |
| A mit Bestätigung durch B | 5,5 % | 5,6 % | 0,85 | 1,36 | −9,8 % | 0,56 | −7,5 % | −3,4 % | 1,0 % | −0,33 | −0,26 % | 12,6 % | 0,03 % |
| Basis, Aktienregionen nach Marktgröße | 6,3 % | 5,7 % | 0,97 | 1,58 | −9,1 % | 0,70 | −8,5 % | −3,3 % | 0,7 % | 0,65 | 0,44 % | 6,5 % | 0,02 % |
| Basis, einfache Umsetzung | 6,0 % | 5,5 % | 0,94 | 1,55 | −8,4 % | 0,71 | −8,3 % | −3,2 % | 1,1 % | 0,09 | 0,28 % | 8,4 % | 0,02 % |
| Basis, kompakte Umsetzung | 5,4 % | 5,5 % | 0,84 | 1,41 | −9,0 % | 0,60 | −9,0 % | −3,1 % | 1,9 % | −0,25 | −0,31 % | 6,2 % | 0,01 % |
| Basis ohne Bitcoin | 4,9 % | 5,3 % | 0,79 | 1,23 | −9,8 % | 0,50 | −7,9 % | −3,3 % | 1,5 % | −0,60 | −0,59 % | 4,0 % | 0,01 % |
| A mit Bestätigung durch B + Schuldenzyklus | 5,7 % | 5,7 % | 0,86 | 1,38 | −10,8 % | 0,52 | −7,4 % | −3,5 % | 1,1 % | −0,14 | −0,18 % | 13,0 % | 0,03 % |
| nur Methode A | 5,4 % | 5,6 % | 0,82 | 1,31 | −9,7 % | 0,56 | −7,1 % | −3,4 % | 1,2 % | −0,36 | −0,42 % | 18,0 % | 0,04 % |
| nur Methode B | 6,0 % | 5,5 % | 0,96 | 1,65 | −10,7 % | 0,56 | −10,3 % | −3,1 % | 1,9 % | 0,09 | 0,40 % | 21,3 % | 0,05 % |
| 60/40 (EUR) | 7,0 % | 8,7 % | 0,73 | 1,11 | −23,1 % | 0,30 | −21,7 % | −5,5 % | 6,3 % | 0,21 | −0,91 % | 5,0 % | 0,01 % |
| Risikoparität ohne Körbe | 5,9 % | 5,5 % | 0,92 | 1,51 | −9,6 % | 0,61 | −9,6 % | −3,2 % | 1,3 % | −0,01 | 0,15 % | 7,4 % | 0,02 % |
| Basis, nur Korrelationen geschrumpft | 3,8 % | 4,0 % | 0,75 | 1,17 | −7,7 % | 0,49 | −7,7 % | −2,5 % | 2,3 % | −0,91 | −0,78 % | 6,3 % | 0,01 % |
| Gleichgewichtung | 8,1 % | 8,9 % | 0,83 | 1,46 | −15,2 % | 0,53 | −15,2 % | −4,9 % | 5,9 % | 0,39 | −0,38 % | 4,6 % | 0,01 % |
| Minimum-Varianz | 4,3 % | 3,9 % | 0,90 | 1,54 | −7,8 % | 0,55 | −7,7 % | −2,2 % | 2,8 % | −0,56 | 0,02 % | 17,2 % | 0,04 % |
| Voraussicht (nicht umsetzbar) * | 6,7 % | 5,4 % | 1,08 | 1,94 | −8,6 % | 0,78 | −6,4 % | −2,9 % | 2,2 % | 0,38 | 1,08 % | 24,4 % | 0,05 % |
| Einfluss: Ausgewogen | 5,5 % | 5,6 % | 0,84 | 1,36 | −9,1 % | 0,60 | −7,6 % | −3,3 % | 1,2 % | −0,33 | −0,32 % | 16,6 % | 0,04 % |
| Einfluss: Stark | 5,4 % | 5,6 % | 0,81 | 1,30 | −9,4 % | 0,57 | −7,5 % | −3,5 % | 1,6 % | −0,30 | −0,44 % | 26,1 % | 0,05 % |

## Entwicklungszeitraum bis 2007-12 (mit Backfill, teils synthetisch)

| Strategie | Rendite p. a. | Volatilität | Sharpe | Sortino | Max. Drawdown | Calmar | Schlechteste 12 M. | CVaR 5 % (Monat) | Tracking Error | Information Ratio | Mehrrendite risikogleich | Umschlag p. a. | Kosten p. a. |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Basis (statisch) | 8,2 % | 5,9 % | 0,41 | 0,65 | −8,9 % | 0,91 | −7,3 % | −2,9 % | 0,0 % |  | 0,00 % | 8,9 % | 0,02 % |
| A mit Bestätigung durch B | 8,2 % | 5,9 % | 0,42 | 0,66 | −8,9 % | 0,92 | −7,1 % | −2,9 % | 0,6 % | 0,03 | 0,05 % | 13,7 % | 0,03 % |
| Basis, Aktienregionen nach Marktgröße | 8,1 % | 6,0 % | 0,40 | 0,62 | −9,0 % | 0,90 | −7,5 % | −2,9 % | 0,4 % | −0,17 | −0,09 % | 9,0 % | 0,02 % |
| Basis, einfache Umsetzung | 7,9 % | 6,0 % | 0,37 | 0,58 | −10,0 % | 0,79 | −8,1 % | −2,9 % | 0,8 % | −0,33 | −0,27 % | 10,9 % | 0,03 % |
| Basis, kompakte Umsetzung | 7,4 % | 6,0 % | 0,29 | 0,45 | −10,4 % | 0,71 | −7,5 % | −2,9 % | 1,8 % | −0,40 | −0,74 % | 9,8 % | 0,02 % |
| Basis ohne Bitcoin | 8,2 % | 5,9 % | 0,41 | 0,65 | −8,9 % | 0,91 | −7,3 % | −2,9 % | 0,0 % |  | 0,00 % | 8,9 % | 0,02 % |
| A mit Bestätigung durch B + Schuldenzyklus | 8,1 % | 6,0 % | 0,40 | 0,61 | −9,5 % | 0,85 | −7,7 % | −3,0 % | 0,6 % | −0,13 | −0,11 % | 14,0 % | 0,03 % |
| nur Methode A | 8,3 % | 6,0 % | 0,44 | 0,69 | −8,7 % | 0,96 | −7,2 % | −2,9 % | 1,0 % | 0,17 | 0,13 % | 20,3 % | 0,04 % |
| nur Methode B | 8,7 % | 6,3 % | 0,47 | 0,72 | −10,4 % | 0,84 | −8,8 % | −3,2 % | 1,7 % | 0,30 | 0,31 % | 26,3 % | 0,06 % |
| 60/40 (EUR) | 7,6 % | 10,1 % | 0,22 | 0,31 | −31,4 % | 0,24 | −24,2 % | −6,1 % | 7,1 % | −0,03 | −1,14 % | 8,3 % | 0,01 % |
| Risikoparität ohne Körbe | 8,3 % | 5,2 % | 0,49 | 0,75 | −6,9 % | 1,20 | −5,9 % | −2,6 % | 1,6 % | 0,06 | 0,44 % | 9,1 % | 0,02 % |
| Basis, nur Korrelationen geschrumpft | 7,4 % | 4,5 % | 0,37 | 0,55 | −8,1 % | 0,91 | −5,1 % | −2,2 % | 1,7 % | −0,48 | −0,29 % | 9,8 % | 0,02 % |
| Gleichgewichtung | 9,8 % | 8,1 % | 0,51 | 0,78 | −14,1 % | 0,70 | −12,3 % | −4,5 % | 3,4 % | 0,51 | 0,57 % | 8,6 % | 0,02 % |
| Minimum-Varianz | 6,5 % | 3,5 % | 0,24 | 0,34 | −4,6 % | 1,41 | −3,6 % | −1,6 % | 3,7 % | −0,44 | −1,05 % | 13,9 % | 0,03 % |
| Voraussicht (nicht umsetzbar) * | 9,4 % | 6,5 % | 0,56 | 0,92 | −7,9 % | 1,19 | −6,6 % | −3,3 % | 2,1 % | 0,57 | 0,88 % | 35,3 % | 0,08 % |
| Einfluss: Ausgewogen | 8,3 % | 6,0 % | 0,43 | 0,67 | −8,9 % | 0,92 | −7,2 % | −2,9 % | 0,9 % | 0,10 | 0,08 % | 19,1 % | 0,04 % |
| Einfluss: Stark | 8,4 % | 6,2 % | 0,43 | 0,68 | −8,9 % | 0,94 | −6,8 % | −3,1 % | 1,4 % | 0,15 | 0,12 % | 28,6 % | 0,06 % |

## Gesamte Historie

| Strategie | Rendite p. a. | Volatilität | Sharpe | Sortino | Max. Drawdown | Calmar | Schlechteste 12 M. | CVaR 5 % (Monat) | Tracking Error | Information Ratio | Mehrrendite risikogleich | Umschlag p. a. | Kosten p. a. |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Basis (statisch) | 7,3 % | 5,8 % | 0,58 | 0,91 | −9,8 % | 0,75 | −9,4 % | −3,1 % | 0,0 % |  | 0,00 % | 8,0 % | 0,02 % |
| A mit Bestätigung durch B | 7,2 % | 5,8 % | 0,57 | 0,90 | −9,8 % | 0,74 | −9,0 % | −3,1 % | 0,8 % | −0,13 | −0,06 % | 13,3 % | 0,03 % |
| Basis, Aktienregionen nach Marktgröße | 7,5 % | 5,9 % | 0,59 | 0,94 | −9,1 % | 0,82 | −8,5 % | −3,1 % | 0,5 % | 0,20 | 0,09 % | 8,1 % | 0,02 % |
| Basis, einfache Umsetzung | 7,2 % | 5,8 % | 0,56 | 0,89 | −10,0 % | 0,72 | −8,3 % | −3,0 % | 0,9 % | −0,15 | −0,11 % | 10,0 % | 0,02 % |
| Basis, kompakte Umsetzung | 6,7 % | 5,8 % | 0,47 | 0,75 | −10,4 % | 0,64 | −9,0 % | −3,0 % | 1,8 % | −0,35 | −0,63 % | 8,5 % | 0,02 % |
| Basis ohne Bitcoin | 7,0 % | 5,7 % | 0,54 | 0,84 | −9,8 % | 0,71 | −9,4 % | −3,0 % | 0,9 % | −0,35 | −0,24 % | 7,2 % | 0,02 % |
| A mit Bestätigung durch B + Schuldenzyklus | 7,2 % | 5,9 % | 0,55 | 0,87 | −10,8 % | 0,67 | −10,4 % | −3,2 % | 0,8 % | −0,13 | −0,14 % | 13,6 % | 0,03 % |
| nur Methode A | 7,3 % | 5,9 % | 0,56 | 0,90 | −9,7 % | 0,75 | −9,4 % | −3,1 % | 1,1 % | −0,04 | −0,07 % | 19,5 % | 0,04 % |
| nur Methode B | 7,7 % | 6,1 % | 0,62 | 0,99 | −10,7 % | 0,72 | −10,3 % | −3,2 % | 1,8 % | 0,22 | 0,26 % | 24,6 % | 0,05 % |
| 60/40 (EUR) | 7,4 % | 9,6 % | 0,38 | 0,55 | −31,4 % | 0,24 | −24,2 % | −5,9 % | 6,8 % | 0,05 | −1,14 % | 7,1 % | 0,01 % |
| Risikoparität ohne Körbe | 7,4 % | 5,3 % | 0,64 | 1,02 | −9,6 % | 0,78 | −9,6 % | −2,8 % | 1,5 % | 0,04 | 0,39 % | 8,5 % | 0,02 % |
| Basis, nur Korrelationen geschrumpft | 6,1 % | 4,4 % | 0,49 | 0,75 | −8,1 % | 0,75 | −7,7 % | −2,3 % | 1,9 % | −0,65 | −0,51 % | 8,5 % | 0,02 % |
| Gleichgewichtung | 9,2 % | 8,4 % | 0,63 | 1,01 | −17,5 % | 0,52 | −15,9 % | −4,7 % | 4,4 % | 0,43 | 0,29 % | 7,1 % | 0,02 % |
| Minimum-Varianz | 5,7 % | 3,7 % | 0,48 | 0,75 | −7,8 % | 0,74 | −7,7 % | −1,9 % | 3,4 % | −0,47 | −0,55 % | 15,1 % | 0,03 % |
| Voraussicht (nicht umsetzbar) * | 8,5 % | 6,1 % | 0,72 | 1,21 | −8,6 % | 0,98 | −6,6 % | −3,1 % | 2,1 % | 0,50 | 0,85 % | 31,4 % | 0,07 % |
| Einfluss: Ausgewogen | 7,3 % | 5,8 % | 0,57 | 0,90 | −9,1 % | 0,80 | −8,8 % | −3,1 % | 1,0 % | −0,08 | −0,07 % | 18,2 % | 0,04 % |
| Einfluss: Stark | 7,3 % | 6,0 % | 0,56 | 0,88 | −9,4 % | 0,78 | −8,6 % | −3,2 % | 1,5 % | −0,02 | −0,10 % | 27,7 % | 0,06 % |

## Stressphasen (Rendite über die Phase in %)

| Phase | Basis (statisch) | A mit Bestätigung durch B | Basis, Aktienregionen nach Marktgröße | Basis, einfache Umsetzung | Basis, kompakte Umsetzung | Basis ohne Bitcoin | A mit Bestätigung durch B + Schuldenzyklus | nur Methode A | nur Methode B | 60/40 (EUR) | Risikoparität ohne Körbe | Basis, nur Korrelationen geschrumpft | Gleichgewichtung | Minimum-Varianz | Voraussicht (nicht umsetzbar) | Einfluss: Ausgewogen | Einfluss: Stark |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| stagflation_1970s (1973-01 bis 1981-12) | +107,7 | +105,9 | +105,8 | +103,8 | +101,0 | +107,7 | +105,9 | +114,5 | +120,0 | +55,6 | +101,4 | +92,7 | +145,1 | +78,6 | +148,5 | +109,4 | +114,5 |
| dotcom (2000-03 bis 2002-10) | +6,9 | +7,9 | +7,5 | +7,9 | +8,8 | +6,9 | +6,0 | +8,4 | +14,1 | −20,1 | +10,8 | +9,5 | +0,6 | +13,1 | +8,2 | +7,9 | +9,8 |
| financial_crisis (2007-10 bis 2009-03) | −3,4 | −2,2 | −2,7 | −1,5 | −0,3 | −3,4 | −4,1 | −3,0 | +6,9 | −26,9 | −3,5 | −0,2 | −15,1 | +4,1 | +8,7 | −2,3 | −1,5 |
| covid (2020-02 bis 2020-04) | −4,0 | −4,1 | −3,7 | −3,0 | −1,8 | −3,4 | −3,7 | −4,0 | −3,0 | −6,4 | −4,1 | −2,7 | −5,9 | −3,0 | −0,1 | −4,1 | −4,7 |
| inflation_2022 (2022-01 bis 2022-12) | −8,8 | −7,5 | −8,5 | −8,3 | −9,0 | −7,9 | −7,4 | −7,1 | −10,3 | −15,6 | −9,6 | −7,7 | −10,5 | −7,7 | −6,4 | −7,6 | −7,5 |

## Placebo: gleiche Abweichungen, zufälliger Zeitpunkt

1000 zufällige Reihenfolgen der Regime-Episoden von „A mit Bestätigung durch B“. Ein p-Wert unter 0,05 hieße: Das Timing ist besser als Zufall.

| Maß | echte Strategie | Placebo Median | p-Wert |
| --- | --- | --- | --- |
| Information Ratio, gesamte Historie (Hauptmaß) | −0,133 | −0,058 | 0,671 |
| Information Ratio, Prüfzeitraum | −0,332 | −0,042 | 0,865 |
| Sharpe Ratio, gesamte Historie | 0,567 | 0,571 | 0,576 |

## Anlegerprofile

Feste Mischungen aus Basis, Aktien weltweit und Geldmarkt (E-116), nach Kosten, je Zeitraum ohne und mit Makro-Anpassung (Stufe Zurückhaltend).

**gesamt, ohne Anpassung**

| Profil | Rendite p. a. | Vorsprung vor Geldmarkt | Volatilität | Größter Verlust | Schlechteste 12 M. | Längste Durststrecke (Monate) |
| --- | --- | --- | --- | --- | --- | --- |
| Defensiv (60 % Basis, 40 % Geldmarkt) | 6,1 % | 2,1 % | 3,6 % | −5,6 % | −5,6 % | 26 |
| Ausgeglichen (nur die Basis) | 7,3 % | 3,4 % | 5,8 % | −9,8 % | −9,4 % | 26 |
| Wachstum (65 % Basis, 35 % Aktien weltweit) | 7,9 % | 3,9 % | 8,6 % | −23,1 % | −19,3 % | 54 |
| Offensiv (35 % Basis, 65 % Aktien weltweit) | 8,4 % | 4,4 % | 11,8 % | −37,7 % | −27,4 % | 73 |

**gesamt, mit Anpassung**

| Profil | Rendite p. a. | Vorsprung vor Geldmarkt | Volatilität | Größter Verlust | Schlechteste 12 M. | Längste Durststrecke (Monate) |
| --- | --- | --- | --- | --- | --- | --- |
| Defensiv (60 % Basis, 40 % Geldmarkt) | 6,1 % | 2,1 % | 3,6 % | −5,3 % | −4,7 % | 22 |
| Ausgeglichen (nur die Basis) | 7,2 % | 3,3 % | 5,8 % | −9,8 % | −9,0 % | 23 |
| Wachstum (65 % Basis, 35 % Aktien weltweit) | 8,0 % | 4,0 % | 8,5 % | −21,4 % | −19,2 % | 54 |
| Offensiv (35 % Basis, 65 % Aktien weltweit) | 8,4 % | 4,4 % | 11,8 % | −36,9 % | −26,7 % | 73 |

**ab 2008, ohne Anpassung**

| Profil | Rendite p. a. | Vorsprung vor Geldmarkt | Volatilität | Größter Verlust | Schlechteste 12 M. | Längste Durststrecke (Monate) |
| --- | --- | --- | --- | --- | --- | --- |
| Defensiv (60 % Basis, 40 % Geldmarkt) | 3,8 % | 3,0 % | 3,5 % | −5,6 % | −5,6 % | 26 |
| Ausgeglichen (nur die Basis) | 5,9 % | 5,1 % | 5,7 % | −9,8 % | −8,8 % | 26 |
| Wachstum (65 % Basis, 35 % Aktien weltweit) | 7,1 % | 6,3 % | 7,6 % | −20,4 % | −17,9 % | 26 |
| Offensiv (35 % Basis, 65 % Aktien weltweit) | 8,6 % | 7,8 % | 10,1 % | −32,3 % | −27,4 % | 34 |

**ab 2008, mit Anpassung**

| Profil | Rendite p. a. | Vorsprung vor Geldmarkt | Volatilität | Größter Verlust | Schlechteste 12 M. | Längste Durststrecke (Monate) |
| --- | --- | --- | --- | --- | --- | --- |
| Defensiv (60 % Basis, 40 % Geldmarkt) | 3,8 % | 3,0 % | 3,5 % | −5,3 % | −4,3 % | 22 |
| Ausgeglichen (nur die Basis) | 5,5 % | 4,7 % | 5,6 % | −9,8 % | −7,5 % | 23 |
| Wachstum (65 % Basis, 35 % Aktien weltweit) | 7,1 % | 6,3 % | 7,5 % | −18,6 % | −16,2 % | 27 |
| Offensiv (35 % Basis, 65 % Aktien weltweit) | 8,3 % | 7,6 % | 10,0 % | −30,6 % | −25,9 % | 35 |

## Makro-Einfluss: Wo er verloren geht

| Umgeschichteter Anteil des Portfolios | Durchschnitt % | zuletzt % |
| --- | --- | --- |
| Ein Umfeld sicher, beide Methoden einig | 17,6 | 25,7 |
| mit vereinheitlichtem Score | 8,3 | 7,0 |
| mit den tatsächlichen Wahrscheinlichkeiten | 7,2 | 5,3 |
| mit der Übereinstimmung von A und B | 4,1 | 3,3 |

Üblicher Ausschlag (Standardabweichung): einzelner Indikator 1,05, Score einer Region (USA) 0,75, Score insgesamt 0,73. Die Umrechnung in Wahrscheinlichkeiten ist auf 1 ausgelegt.

## Makro-Einfluss: Stufen im Vergleich

Stufen und Bausteine standen vor dem Lauf fest (E-109). Jede Stufe hat ihren eigenen Placebo-Test. „Abweichung Ø“ vergleicht die Ziele mit der Basis, „gehalten Ø“ die Bestände: Unter 2 Prozentpunkten wird nicht gehandelt.

| Stufe | Abweichung Ø | gehalten Ø | Tracking Error | Rendite p. a. | Sharpe | Max. Drawdown | Information Ratio | p-Wert | Rendite p. a. ab 2008 | Sharpe ab 2008 | Information Ratio ab 2008 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Zurückhaltend | 4,1 % | 4,9 % | 0,8 % | 7,2 % | 0,57 | −9,8 % | −0,13 | 0,67 | 5,5 % | 0,85 | −0,33 |
| nur Score vereinheitlicht | 4,8 % | 5,4 % | 0,9 % | 7,3 % | 0,57 | −9,9 % | −0,04 | 0,43 | 5,5 % | 0,85 | −0,27 |
| nur Vergleich der Richtung | 5,5 % | 6,1 % | 1,0 % | 7,3 % | 0,56 | −10,1 % | −0,08 | 0,55 | 5,4 % | 0,82 | −0,36 |
| Ausgewogen | 6,4 % | 6,6 % | 1,0 % | 7,3 % | 0,57 | −9,1 % | −0,08 | 0,54 | 5,5 % | 0,84 | −0,33 |
| Stark | 10,7 % | 10,2 % | 1,5 % | 7,3 % | 0,56 | −9,4 % | −0,02 | 0,38 | 5,4 % | 0,81 | −0,30 |

## Sensitivität (Parameter ±50 %, „A mit Bestätigung durch B“)

Die Information Ratio vergleicht mit der Basis; ändert der Parameter auch die Basis, dann mit dieser. Nicht geprüft ist das Fenster der z-Werte. Unterschiede von wenigen Hundertsteln oder Zehnteln sind Zufall: Bei gut 50 Jahren schwankt eine Information Ratio schon ohne jeden Effekt um etwa ±0,14. Kein Wert belegt einen Vorteil.

| Parameter | Faktor | Rendite p. a. | Sharpe | Information Ratio | Max. Drawdown |
| --- | --- | --- | --- | --- | --- |
| Stärke der Anpassung (Skalierung oder Grenze je Klasse) | ×0,5 | 7,3 % | 0,58 | −0,09 | −9,8 % |
| Stärke der Anpassung (Skalierung oder Grenze je Klasse) | ×1,5 | 7,3 % | 0,58 | −0,01 | −9,8 % |
| Tracking-Error-Grenze | ×0,5 | 7,3 % | 0,57 | −0,13 | −9,9 % |
| Tracking-Error-Grenze | ×1,5 | 7,3 % | 0,57 | −0,10 | −9,8 % |
| No-Trade-Band | ×0,5 | 7,3 % | 0,57 | 0,00 | −9,4 % |
| No-Trade-Band | ×1,5 | 7,3 % | 0,58 | 0,04 | −9,8 % |
| Umschlaggrenze | ×0,5 | 7,3 % | 0,57 | −0,05 | −9,8 % |
| Umschlaggrenze | ×1,5 | 7,3 % | 0,57 | −0,10 | −9,8 % |
| Schätzfenster der Kovarianz | ×0,5 | 7,4 % | 0,58 | −0,13 | −10,2 % |
| Schätzfenster der Kovarianz | ×1,5 | 7,2 % | 0,55 | −0,09 | −10,1 % |
| Halbwertszeit der Kovarianz | ×0,5 | 7,4 % | 0,58 | −0,08 | −9,9 % |
| Halbwertszeit der Kovarianz | ×1,5 | 7,2 % | 0,56 | −0,07 | −9,7 % |
| Steilheit der Wahrscheinlichkeiten (k) | ×0,5 | 7,3 % | 0,57 | −0,15 | −10,1 % |
| Steilheit der Wahrscheinlichkeiten (k) | ×1,5 | 7,3 % | 0,58 | −0,02 | −9,9 % |

## Deflated Sharpe Ratio: 0,999 bei 228 getesteten Varianten

Einschließlich der Varianten des ersten Backtests. Die Varianten sind einander ähnlich, der Wert fällt deshalb eher zu hoch aus. Er prüft nur, ob die Strategie überhaupt eine Überrendite gegenüber Cash hatte, nicht ob sie besser als die Basis war; dafür steht der Placebo-Test.

## Rendite je Regime (Methode A, Monatsmittel in %)

| Strategie | Deflationäre Rezession | Disinflationärer Aufschwung | Reflation / Überhitzung | Stagflation |
| --- | --- | --- | --- | --- |
| Basis (statisch) | +0,74 | +0,58 | +0,51 | +0,58 |
| A mit Bestätigung durch B | +0,68 | +0,58 | +0,54 | +0,59 |
| Basis, Aktienregionen nach Marktgröße | +0,74 | +0,59 | +0,54 | +0,58 |
| Basis, einfache Umsetzung | +0,70 | +0,58 | +0,52 | +0,57 |
| Basis, kompakte Umsetzung | +0,66 | +0,52 | +0,42 | +0,64 |
| Basis ohne Bitcoin | +0,72 | +0,55 | +0,48 | +0,56 |
| A mit Bestätigung durch B + Schuldenzyklus | +0,68 | +0,58 | +0,54 | +0,58 |
| nur Methode A | +0,66 | +0,58 | +0,56 | +0,61 |
| nur Methode B | +0,72 | +0,60 | +0,56 | +0,69 |
| 60/40 (EUR) | +1,08 | +0,64 | +0,45 | +0,24 |
| Risikoparität ohne Körbe | +0,74 | +0,62 | +0,51 | +0,56 |
| Basis, nur Korrelationen geschrumpft | +0,67 | +0,47 | +0,38 | +0,47 |
| Gleichgewichtung | +0,98 | +0,69 | +0,67 | +0,69 |
| Minimum-Varianz | +0,57 | +0,53 | +0,35 | +0,41 |
| Voraussicht (nicht umsetzbar) | +0,70 | +0,65 | +0,65 | +0,82 |
| Einfluss: Ausgewogen | +0,66 | +0,58 | +0,56 | +0,59 |
| Einfluss: Stark | +0,64 | +0,59 | +0,58 | +0,60 |
