# Backtest

Erstellt: 29.12.2026 13:54 UTC · Basiswährung EUR · Konfigurations-Hash `0d0d1930b19e` (Parameter vor dem Lauf festgeschrieben)

Start 31.01.1973 (erste Entscheidung mit 60 Monaten Historie), quartalsweise Umschichtung mit No-Trade-Band, Kosten je Klasse. * = nicht umsetzbar (Obergrenze). „Mehrrendite risikogleich“ ist der Vorsprung bei gleicher Volatilität wie die Basis.

Einschränkungen: Die Eurozone-Reihen und der OECD-Frühindikator gibt es nur im heutigen, nachträglich revidierten Stand; sie gelten erst nach ihrer Veröffentlichungsfrist als bekannt. Trendfolge beruht bis 2019 auf einer Faktorreihe (AQR) mit angenommenen Kosten, lange EUR-Staatsanleihen bis 2009 auf berechneten Renditen, Bitcoin gibt es ab 2010; dass es heute dazugehört, ist Wissen im Nachhinein (Vergleich: Basis ohne Bitcoin). Gold beruht bis 2004 auf Monatsdurchschnitten; das glättet die Schwankung und kann sein Gewicht erhöhen. Rückgänge sind aus Monatsendwerten gerechnet, innerhalb eines Monats waren sie höher. Wo Ersatzreihen an echte Fonds anschließen, nutzt die Angleichung die ersten 36 Monate nach der Naht. Berechnete Anleiherenditen (EUR-Staatsanleihen bis 2008/2009, Unternehmensanleihen bis 1980) laufen den späteren Fonds nur grob gleich: Die Korrelation liegt bei 0,6 bis 0,9 statt der angestrebten 0,95 (Prüfbericht der Daten, „Synthetische Reihen gegen Fonds“). Die Zeit davor ist deshalb eine Näherung. Der Prüfzeitraum ist nicht unberührt (Regeln wurden im November 2026 nach Ansicht von Episoden ab 2008 gewählt, die Kette im Dezember 2026 nach dem ersten Backtest umgebaut). Die Schwellen des Schuldenzyklus beruhen auf Daten bis 2020. Das Overlay läuft hier mit der gemessenen, in der Empfehlung mit der manuellen Phase.

## Prüfzeitraum ab 2008-01 (überwiegend echte Fonds, einzelne Ersatzreihen)

| Strategie | Rendite p. a. | Volatilität | Sharpe | Sortino | Max. Drawdown | Calmar | Schlechteste 12 M. | CVaR 5 % (Monat) | Tracking Error | Information Ratio | Mehrrendite risikogleich | Umschlag p. a. | Kosten p. a. |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Basis (statisch) | 6,0 % | 5,8 % | 0,90 | 1,44 | −10,0 % | 0,60 | −8,6 % | −3,5 % | 0,0 % |  | 0,00 % | 6,7 % | 0,02 % |
| A mit Bestätigung durch B | 5,7 % | 5,7 % | 0,85 | 1,36 | −10,3 % | 0,55 | −7,3 % | −3,5 % | 1,1 % | −0,30 | −0,28 % | 13,4 % | 0,03 % |
| Basis, Aktienregionen nach Marktgröße | 6,5 % | 5,8 % | 0,98 | 1,60 | −9,2 % | 0,71 | −8,3 % | −3,4 % | 0,7 % | 0,64 | 0,46 % | 6,7 % | 0,02 % |
| Basis, einfache Umsetzung | 6,2 % | 5,6 % | 0,98 | 1,60 | −8,3 % | 0,75 | −8,3 % | −3,3 % | 1,0 % | 0,19 | 0,43 % | 8,9 % | 0,02 % |
| Basis, kompakte Umsetzung | 5,5 % | 5,6 % | 0,86 | 1,43 | −9,0 % | 0,62 | −9,0 % | −3,2 % | 1,8 % | −0,25 | −0,27 % | 6,4 % | 0,01 % |
| Basis ohne Bitcoin | 5,1 % | 5,4 % | 0,81 | 1,24 | −10,0 % | 0,51 | −7,1 % | −3,5 % | 1,5 % | −0,57 | −0,55 % | 4,3 % | 0,01 % |
| A mit Bestätigung durch B + Schuldenzyklus | 5,9 % | 5,8 % | 0,88 | 1,39 | −11,2 % | 0,52 | −7,2 % | −3,6 % | 1,1 % | −0,11 | −0,14 % | 12,3 % | 0,03 % |
| nur Methode A | 5,5 % | 5,7 % | 0,82 | 1,30 | −9,9 % | 0,55 | −7,0 % | −3,5 % | 1,3 % | −0,40 | −0,47 % | 18,3 % | 0,04 % |
| nur Methode B | 6,1 % | 5,5 % | 0,96 | 1,64 | −10,2 % | 0,60 | −10,2 % | −3,2 % | 1,9 % | 0,05 | 0,36 % | 21,2 % | 0,05 % |
| 60/40 (EUR) | 7,4 % | 8,7 % | 0,77 | 1,19 | −21,4 % | 0,34 | −19,8 % | −5,4 % | 6,1 % | 0,24 | −0,75 % | 4,9 % | 0,01 % |
| Gleichgewichtung | 8,1 % | 9,0 % | 0,82 | 1,44 | −15,8 % | 0,51 | −15,8 % | −5,0 % | 5,9 % | 0,37 | −0,46 % | 4,5 % | 0,01 % |
| Minimum-Varianz | 4,4 % | 3,9 % | 0,92 | 1,59 | −8,0 % | 0,55 | −7,9 % | −2,2 % | 2,9 % | −0,55 | 0,11 % | 17,2 % | 0,04 % |
| Voraussicht (nicht umsetzbar) * | 6,8 % | 5,5 % | 1,09 | 1,95 | −8,3 % | 0,82 | −6,4 % | −2,9 % | 2,2 % | 0,34 | 1,11 % | 24,3 % | 0,05 % |
| Einfluss: Ausgewogen | 5,5 % | 5,7 % | 0,84 | 1,34 | −9,3 % | 0,59 | −7,4 % | −3,5 % | 1,2 % | −0,37 | −0,38 % | 16,6 % | 0,04 % |
| Einfluss: Stark | 5,4 % | 5,7 % | 0,82 | 1,29 | −9,7 % | 0,56 | −7,3 % | −3,6 % | 1,6 % | −0,35 | −0,49 % | 26,4 % | 0,05 % |

## Entwicklungszeitraum bis 2007-12 (mit Backfill, teils synthetisch)

| Strategie | Rendite p. a. | Volatilität | Sharpe | Sortino | Max. Drawdown | Calmar | Schlechteste 12 M. | CVaR 5 % (Monat) | Tracking Error | Information Ratio | Mehrrendite risikogleich | Umschlag p. a. | Kosten p. a. |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Basis (statisch) | 8,2 % | 5,9 % | 0,42 | 0,65 | −9,0 % | 0,91 | −7,3 % | −2,9 % | 0,0 % |  | 0,00 % | 8,9 % | 0,02 % |
| A mit Bestätigung durch B | 8,2 % | 5,9 % | 0,42 | 0,67 | −9,0 % | 0,92 | −7,1 % | −2,9 % | 0,6 % | 0,05 | 0,06 % | 14,3 % | 0,03 % |
| Basis, Aktienregionen nach Marktgröße | 8,1 % | 6,0 % | 0,40 | 0,63 | −9,0 % | 0,91 | −7,2 % | −2,9 % | 0,6 % | −0,07 | −0,07 % | 8,7 % | 0,02 % |
| Basis, einfache Umsetzung | 8,0 % | 6,0 % | 0,38 | 0,60 | −9,0 % | 0,89 | −6,4 % | −2,9 % | 0,9 % | −0,16 | −0,18 % | 9,4 % | 0,02 % |
| Basis, kompakte Umsetzung | 7,4 % | 6,1 % | 0,28 | 0,44 | −10,4 % | 0,71 | −7,4 % | −2,9 % | 1,8 % | −0,40 | −0,78 % | 9,4 % | 0,02 % |
| Basis ohne Bitcoin | 8,2 % | 5,9 % | 0,42 | 0,65 | −9,0 % | 0,91 | −7,3 % | −2,9 % | 0,0 % |  | 0,00 % | 8,9 % | 0,02 % |
| A mit Bestätigung durch B + Schuldenzyklus | 8,2 % | 6,0 % | 0,41 | 0,64 | −9,8 % | 0,83 | −8,0 % | −3,0 % | 0,7 % | 0,00 | −0,04 % | 14,2 % | 0,03 % |
| nur Methode A | 8,3 % | 6,0 % | 0,44 | 0,69 | −8,7 % | 0,96 | −7,2 % | −2,9 % | 1,0 % | 0,17 | 0,13 % | 20,3 % | 0,04 % |
| nur Methode B | 8,7 % | 6,4 % | 0,47 | 0,72 | −10,4 % | 0,84 | −8,8 % | −3,2 % | 1,7 % | 0,30 | 0,31 % | 26,3 % | 0,06 % |
| 60/40 (EUR) | 8,2 % | 10,5 % | 0,27 | 0,38 | −29,6 % | 0,28 | −22,0 % | −6,3 % | 7,2 % | 0,06 | −0,85 % | 9,0 % | 0,01 % |
| Gleichgewichtung | 9,8 % | 8,1 % | 0,51 | 0,78 | −14,1 % | 0,70 | −12,3 % | −4,5 % | 3,4 % | 0,50 | 0,56 % | 8,6 % | 0,02 % |
| Minimum-Varianz | 6,5 % | 3,5 % | 0,23 | 0,34 | −4,6 % | 1,41 | −3,6 % | −1,6 % | 3,7 % | −0,45 | −1,10 % | 13,8 % | 0,03 % |
| Voraussicht (nicht umsetzbar) * | 9,4 % | 6,5 % | 0,56 | 0,92 | −7,9 % | 1,19 | −6,6 % | −3,3 % | 2,1 % | 0,57 | 0,88 % | 35,3 % | 0,08 % |
| Einfluss: Ausgewogen | 8,3 % | 6,0 % | 0,43 | 0,67 | −9,0 % | 0,92 | −7,3 % | −2,9 % | 0,9 % | 0,11 | 0,08 % | 19,3 % | 0,04 % |
| Einfluss: Stark | 8,4 % | 6,2 % | 0,44 | 0,68 | −9,0 % | 0,94 | −6,8 % | −3,1 % | 1,4 % | 0,15 | 0,12 % | 29,5 % | 0,06 % |

## Gesamte Historie

| Strategie | Rendite p. a. | Volatilität | Sharpe | Sortino | Max. Drawdown | Calmar | Schlechteste 12 M. | CVaR 5 % (Monat) | Tracking Error | Information Ratio | Mehrrendite risikogleich | Umschlag p. a. | Kosten p. a. |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Basis (statisch) | 7,4 % | 5,9 % | 0,58 | 0,92 | −10,0 % | 0,74 | −9,8 % | −3,1 % | 0,0 % |  | 0,00 % | 8,1 % | 0,02 % |
| A mit Bestätigung durch B | 7,3 % | 5,8 % | 0,57 | 0,91 | −10,3 % | 0,71 | −10,0 % | −3,1 % | 0,8 % | −0,11 | −0,06 % | 14,0 % | 0,03 % |
| Basis, Aktienregionen nach Marktgröße | 7,5 % | 5,9 % | 0,60 | 0,95 | −9,2 % | 0,82 | −8,6 % | −3,1 % | 0,6 % | 0,21 | 0,10 % | 8,0 % | 0,02 % |
| Basis, einfache Umsetzung | 7,4 % | 5,9 % | 0,58 | 0,93 | −9,0 % | 0,82 | −8,3 % | −3,0 % | 0,9 % | −0,02 | −0,02 % | 9,2 % | 0,02 % |
| Basis, kompakte Umsetzung | 6,7 % | 5,9 % | 0,47 | 0,76 | −10,4 % | 0,65 | −9,0 % | −3,0 % | 1,8 % | −0,35 | −0,65 % | 8,3 % | 0,02 % |
| Basis ohne Bitcoin | 7,1 % | 5,8 % | 0,54 | 0,85 | −10,0 % | 0,71 | −9,8 % | −3,1 % | 0,9 % | −0,34 | −0,23 % | 7,3 % | 0,02 % |
| A mit Bestätigung durch B + Schuldenzyklus | 7,4 % | 5,9 % | 0,57 | 0,90 | −11,2 % | 0,66 | −10,7 % | −3,2 % | 0,9 % | −0,05 | −0,08 % | 13,6 % | 0,03 % |
| nur Methode A | 7,3 % | 5,9 % | 0,57 | 0,90 | −9,9 % | 0,74 | −9,8 % | −3,2 % | 1,1 % | −0,06 | −0,09 % | 19,6 % | 0,04 % |
| nur Methode B | 7,8 % | 6,1 % | 0,63 | 1,00 | −10,4 % | 0,75 | −10,2 % | −3,2 % | 1,8 % | 0,21 | 0,25 % | 24,5 % | 0,05 % |
| 60/40 (EUR) | 7,9 % | 9,9 % | 0,43 | 0,61 | −29,6 % | 0,27 | −22,0 % | −6,0 % | 6,8 % | 0,12 | −0,93 % | 7,5 % | 0,01 % |
| Gleichgewichtung | 9,2 % | 8,4 % | 0,63 | 1,01 | −18,2 % | 0,51 | −16,2 % | −4,7 % | 4,4 % | 0,42 | 0,26 % | 7,1 % | 0,02 % |
| Minimum-Varianz | 5,8 % | 3,7 % | 0,49 | 0,76 | −8,0 % | 0,72 | −7,9 % | −1,9 % | 3,5 % | −0,48 | −0,55 % | 15,0 % | 0,03 % |
| Voraussicht (nicht umsetzbar) * | 8,5 % | 6,1 % | 0,73 | 1,22 | −8,3 % | 1,03 | −6,6 % | −3,2 % | 2,1 % | 0,48 | 0,85 % | 31,4 % | 0,07 % |
| Einfluss: Ausgewogen | 7,3 % | 5,9 % | 0,57 | 0,90 | −9,3 % | 0,78 | −9,2 % | −3,1 % | 1,0 % | −0,10 | −0,09 % | 18,3 % | 0,04 % |
| Einfluss: Stark | 7,3 % | 6,0 % | 0,56 | 0,88 | −9,7 % | 0,76 | −9,1 % | −3,3 % | 1,5 % | −0,03 | −0,12 % | 28,4 % | 0,06 % |

## Stressphasen (Rendite über die Phase in %)

| Phase | Basis (statisch) | A mit Bestätigung durch B | Basis, Aktienregionen nach Marktgröße | Basis, einfache Umsetzung | Basis, kompakte Umsetzung | Basis ohne Bitcoin | A mit Bestätigung durch B + Schuldenzyklus | nur Methode A | nur Methode B | 60/40 (EUR) | Gleichgewichtung | Minimum-Varianz | Voraussicht (nicht umsetzbar) | Einfluss: Ausgewogen | Einfluss: Stark |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| stagflation_1970s (1973-01 bis 1981-12) | +107,9 | +106,4 | +105,5 | +105,7 | +100,2 | +107,9 | +107,5 | +114,8 | +120,3 | +52,8 | +145,2 | +78,5 | +148,8 | +109,6 | +114,6 |
| dotcom (2000-03 bis 2002-10) | +6,9 | +7,9 | +7,7 | +8,0 | +8,7 | +6,9 | +7,6 | +8,4 | +14,1 | -17,3 | +0,6 | +13,1 | +8,2 | +7,9 | +9,8 |
| financial_crisis (2007-10 bis 2009-03) | -3,8 | -3,5 | -3,2 | -1,6 | -0,7 | -3,8 | -4,7 | -3,4 | +6,6 | -25,1 | -15,5 | +4,5 | +8,4 | -2,6 | -2,2 |
| covid (2020-02 bis 2020-04) | -4,8 | -4,3 | -4,5 | -4,1 | -2,7 | -4,5 | -4,3 | -4,6 | -3,6 | -6,4 | -6,5 | -3,0 | -0,8 | -4,8 | -5,1 |
| inflation_2022 (2022-01 bis 2022-12) | -8,6 | -7,3 | -8,3 | -8,3 | -9,0 | -7,1 | -6,8 | -6,9 | -10,2 | -15,5 | -10,2 | -7,9 | -6,4 | -7,4 | -7,3 |

## Placebo: gleiche Abweichungen, zufälliger Zeitpunkt

1000 zufällige Reihenfolgen der Regime-Episoden von „A mit Bestätigung durch B“. Ein p-Wert unter 0,05 hieße: Das Timing ist besser als Zufall.

| Maß | echte Strategie | Placebo Median | p-Wert |
| --- | --- | --- | --- |
| Information Ratio, gesamte Historie (Hauptmaß) | -0,112 | -0,085 | 0,578 |
| Information Ratio, Prüfzeitraum | -0,298 | -0,081 | 0,786 |
| Sharpe Ratio, gesamte Historie | 0,574 | 0,575 | 0,529 |

## Anlegerprofile

Feste Mischungen aus Basis, Aktien weltweit und Geldmarkt (E-116), nach Kosten, je Zeitraum ohne und mit Makro-Anpassung (Stufe Zurückhaltend).

**gesamt, ohne Anpassung**

| Profil | Rendite p. a. | Vorsprung vor Geldmarkt | Volatilität | Größter Verlust | Schlechteste 12 M. | Längste Durststrecke (Monate) |
| --- | --- | --- | --- | --- | --- | --- |
| Defensiv (60 % Basis, 40 % Geldmarkt) | 6,1 % | 2,2 % | 3,6 % | −5,5 % | −5,0 % | 26 |
| Ausgeglichen (nur die Basis) | 7,4 % | 3,4 % | 5,9 % | −10,0 % | −9,8 % | 26 |
| Wachstum (65 % Basis, 35 % Aktien weltweit) | 8,2 % | 4,2 % | 8,7 % | −22,1 % | −17,8 % | 55 |
| Offensiv (35 % Basis, 65 % Aktien weltweit) | 8,8 % | 4,9 % | 12,1 % | −36,5 % | −27,2 % | 73 |

**gesamt, mit Anpassung**

| Profil | Rendite p. a. | Vorsprung vor Geldmarkt | Volatilität | Größter Verlust | Schlechteste 12 M. | Längste Durststrecke (Monate) |
| --- | --- | --- | --- | --- | --- | --- |
| Defensiv (60 % Basis, 40 % Geldmarkt) | 6,1 % | 2,1 % | 3,7 % | −5,4 % | −5,0 % | 21 |
| Ausgeglichen (nur die Basis) | 7,3 % | 3,4 % | 5,8 % | −10,3 % | −10,0 % | 23 |
| Wachstum (65 % Basis, 35 % Aktien weltweit) | 8,2 % | 4,3 % | 8,7 % | −21,2 % | −18,3 % | 54 |
| Offensiv (35 % Basis, 65 % Aktien weltweit) | 8,7 % | 4,8 % | 12,0 % | −36,5 % | −26,5 % | 73 |

**ab 2008, ohne Anpassung**

| Profil | Rendite p. a. | Vorsprung vor Geldmarkt | Volatilität | Größter Verlust | Schlechteste 12 M. | Längste Durststrecke (Monate) |
| --- | --- | --- | --- | --- | --- | --- |
| Defensiv (60 % Basis, 40 % Geldmarkt) | 3,9 % | 3,2 % | 3,5 % | −5,5 % | −5,0 % | 26 |
| Ausgeglichen (nur die Basis) | 6,0 % | 5,2 % | 5,8 % | −10,0 % | −8,6 % | 26 |
| Wachstum (65 % Basis, 35 % Aktien weltweit) | 7,5 % | 6,8 % | 7,6 % | −19,6 % | −17,3 % | 25 |
| Offensiv (35 % Basis, 65 % Aktien weltweit) | 9,1 % | 8,3 % | 10,1 % | −30,9 % | −25,8 % | 33 |

**ab 2008, mit Anpassung**

| Profil | Rendite p. a. | Vorsprung vor Geldmarkt | Volatilität | Größter Verlust | Schlechteste 12 M. | Längste Durststrecke (Monate) |
| --- | --- | --- | --- | --- | --- | --- |
| Defensiv (60 % Basis, 40 % Geldmarkt) | 3,7 % | 3,0 % | 3,6 % | −5,4 % | −4,7 % | 21 |
| Ausgeglichen (nur die Basis) | 5,7 % | 4,9 % | 5,7 % | −10,3 % | −7,3 % | 23 |
| Wachstum (65 % Basis, 35 % Aktien weltweit) | 7,4 % | 6,6 % | 7,5 % | −18,3 % | −15,9 % | 26 |
| Offensiv (35 % Basis, 65 % Aktien weltweit) | 8,6 % | 7,8 % | 10,0 % | −31,0 % | −26,5 % | 35 |

## Makro-Einfluss: Wo er verloren geht

| Umgeschichteter Anteil des Portfolios | Durchschnitt % | zuletzt % |
| --- | --- | --- |
| Ein Umfeld sicher, beide Methoden einig | 17,6 | 25,7 |
| mit vereinheitlichtem Score | 8,2 | 7,0 |
| mit den tatsächlichen Wahrscheinlichkeiten | 7,1 | 5,3 |
| mit der Übereinstimmung von A und B | 4,3 | 3,3 |

Üblicher Ausschlag (Standardabweichung): einzelner Indikator 1,05, Score einer Region (USA) 0,75, Score insgesamt 0,73. Die Umrechnung in Wahrscheinlichkeiten ist auf 1 ausgelegt.

## Makro-Einfluss: Stufen im Vergleich

Stufen und Bausteine standen vor dem Lauf fest (E-109). Jede Stufe hat ihren eigenen Placebo-Test. „Abweichung Ø“ vergleicht die Ziele mit der Basis, „gehalten Ø“ die Bestände: Unter 2 Prozentpunkten wird nicht gehandelt.

| Stufe | Abweichung Ø | gehalten Ø | Tracking Error | Rendite p. a. | Sharpe | Max. Drawdown | Information Ratio | p-Wert | Rendite p. a. ab 2008 | Sharpe ab 2008 | Information Ratio ab 2008 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Zurückhaltend | 4,3 % | 5,1 % | 0,8 % | 7,3 % | 0,57 | −10,3 % | −0,11 | 0,58 | 5,7 % | 0,85 | −0,30 |
| nur Score vereinheitlicht | 5,0 % | 5,5 % | 0,9 % | 7,3 % | 0,58 | −9,9 % | −0,06 | 0,43 | 5,7 % | 0,86 | −0,25 |
| nur Vergleich der Richtung | 5,6 % | 6,2 % | 0,9 % | 7,3 % | 0,57 | −9,9 % | −0,09 | 0,53 | 5,5 % | 0,83 | −0,40 |
| Ausgewogen | 6,5 % | 6,8 % | 1,0 % | 7,3 % | 0,57 | −9,3 % | −0,10 | 0,55 | 5,5 % | 0,84 | −0,37 |
| Stark | 11,0 % | 10,4 % | 1,5 % | 7,3 % | 0,56 | −9,7 % | −0,03 | 0,39 | 5,4 % | 0,82 | −0,35 |

## Sensitivität (Parameter ±50 %, „A mit Bestätigung durch B“)

| Parameter | Faktor | Rendite p. a. | Sharpe | Information Ratio | Max. Drawdown |
| --- | --- | --- | --- | --- | --- |
| Tilt-Skalierung | ×0,5 | 7,3 % | 0,57 | −0,21 | −10,0 % |
| Tilt-Skalierung | ×1,5 | 7,4 % | 0,58 | 0,00 | −9,8 % |
| Grenze je Klasse | ×0,5 | 7,3 % | 0,57 | −0,21 | −10,0 % |
| Grenze je Klasse | ×1,5 | 7,4 % | 0,58 | 0,00 | −9,8 % |
| Tracking-Error-Grenze | ×0,5 | 7,3 % | 0,57 | −0,16 | −10,2 % |
| Tracking-Error-Grenze | ×1,5 | 7,3 % | 0,57 | −0,14 | −10,3 % |
| No-Trade-Band | ×0,5 | 7,3 % | 0,57 | −0,10 | −9,7 % |
| No-Trade-Band | ×1,5 | 7,3 % | 0,58 | −0,07 | −9,7 % |
| Umschlaggrenze | ×0,5 | 7,3 % | 0,57 | −0,12 | −10,3 % |
| Umschlaggrenze | ×1,5 | 7,3 % | 0,57 | −0,14 | −10,3 % |

## Deflated Sharpe Ratio: 1,000 bei 135 getesteten Varianten

Einschließlich der Varianten des ersten Backtests. Die Varianten sind einander ähnlich, der Wert fällt deshalb eher zu hoch aus. Er prüft nur, ob die Strategie überhaupt eine Überrendite gegenüber Cash hatte, nicht ob sie besser als die Basis war; dafür steht der Placebo-Test.

## Rendite je Regime (Methode A, Monatsmittel in %)

| Strategie | Deflationäre Rezession | Disinflationärer Aufschwung | Reflation / Überhitzung | Stagflation |
| --- | --- | --- | --- | --- |
| Basis (statisch) | +0,76 | +0,59 | +0,51 | +0,58 |
| A mit Bestätigung durch B | +0,70 | +0,59 | +0,53 | +0,59 |
| Basis, Aktienregionen nach Marktgröße | +0,74 | +0,61 | +0,54 | +0,59 |
| Basis, einfache Umsetzung | +0,73 | +0,60 | +0,51 | +0,59 |
| Basis, kompakte Umsetzung | +0,66 | +0,53 | +0,41 | +0,64 |
| Basis ohne Bitcoin | +0,74 | +0,55 | +0,48 | +0,56 |
| A mit Bestätigung durch B + Schuldenzyklus | +0,70 | +0,59 | +0,54 | +0,59 |
| nur Methode A | +0,67 | +0,59 | +0,55 | +0,61 |
| nur Methode B | +0,74 | +0,60 | +0,55 | +0,69 |
| 60/40 (EUR) | +1,08 | +0,68 | +0,50 | +0,33 |
| Gleichgewichtung | +0,99 | +0,70 | +0,67 | +0,69 |
| Minimum-Varianz | +0,57 | +0,53 | +0,36 | +0,41 |
| Voraussicht (nicht umsetzbar) | +0,71 | +0,66 | +0,63 | +0,82 |
| Einfluss: Ausgewogen | +0,67 | +0,59 | +0,55 | +0,59 |
| Einfluss: Stark | +0,66 | +0,60 | +0,57 | +0,60 |
