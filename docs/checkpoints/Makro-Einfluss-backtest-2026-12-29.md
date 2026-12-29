# Backtest

Erstellt: 29.12.2026 00:35 UTC · Basiswährung EUR · Konfigurations-Hash `54a13ba2691a` (Parameter vor dem Lauf festgeschrieben)

Start 31.01.1973 (erste Entscheidung mit 60 Monaten Historie), quartalsweise Umschichtung mit No-Trade-Band, Kosten je Klasse. * = nicht umsetzbar (Obergrenze). „Mehrrendite risikogleich“ ist der Vorsprung bei gleicher Volatilität wie die Basis.

Einschränkungen: Der Prüfzeitraum ist nicht unberührt (Regeln wurden im November 2026 nach Ansicht von Episoden ab 2008 gewählt, die Kette im Dezember 2026 nach dem ersten Backtest umgebaut). Die Schwellen des Schuldenzyklus beruhen auf Daten bis 2020. Das Overlay läuft hier mit der gemessenen, in der Empfehlung mit der manuellen Phase.

## Prüfzeitraum ab 2008-01 (nur echte Proxies, alle Klassen)

| Strategie | Rendite p. a. | Volatilität | Sharpe | Sortino | Max. Drawdown | Calmar | Schlechteste 12 M. | CVaR 5 % (Monat) | Tracking Error | Information Ratio | Mehrrendite risikogleich | Umschlag p. a. | Kosten p. a. |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Basis (statisch) | 6,0 % | 5,8 % | 0,90 | 1,44 | −10,0 % | 0,60 | −8,6 % | −3,5 % | 0,0 % |  | 0,00 % | 6,7 % | 0,02 % |
| A mit Bestätigung durch B | 5,7 % | 5,7 % | 0,87 | 1,39 | −10,2 % | 0,56 | −7,2 % | −3,5 % | 0,8 % | −0,32 | −0,18 % | 9,5 % | 0,02 % |
| A mit Bestätigung durch B + Schuldenzyklus | 5,8 % | 5,8 % | 0,87 | 1,39 | −10,9 % | 0,53 | −7,4 % | −3,6 % | 1,0 % | −0,18 | −0,21 % | 10,2 % | 0,02 % |
| nur Methode A | 5,8 % | 5,7 % | 0,87 | 1,41 | −9,8 % | 0,59 | −7,1 % | −3,5 % | 1,2 % | −0,20 | −0,17 % | 19,1 % | 0,04 % |
| nur Methode B | 6,1 % | 5,5 % | 0,96 | 1,71 | −7,2 % | 0,85 | −7,1 % | −3,0 % | 2,5 % | 0,03 | 0,35 % | 27,2 % | 0,06 % |
| 60/40 (EUR) | 7,4 % | 8,7 % | 0,77 | 1,19 | −21,4 % | 0,34 | −19,8 % | −5,4 % | 6,1 % | 0,24 | −0,75 % | 4,9 % | 0,01 % |
| Gleichgewichtung | 8,1 % | 9,0 % | 0,82 | 1,44 | −15,8 % | 0,51 | −15,8 % | −5,0 % | 5,9 % | 0,37 | −0,46 % | 4,5 % | 0,01 % |
| Minimum-Varianz | 4,4 % | 3,9 % | 0,92 | 1,59 | −8,0 % | 0,55 | −7,9 % | −2,2 % | 2,9 % | −0,55 | 0,11 % | 17,2 % | 0,04 % |
| Voraussicht (nicht umsetzbar) * | 6,9 % | 5,4 % | 1,10 | 2,00 | −8,2 % | 0,84 | −6,6 % | −2,9 % | 2,4 % | 0,33 | 1,16 % | 27,0 % | 0,06 % |
| Einfluss: Ausgewogen | 5,6 % | 5,7 % | 0,86 | 1,37 | −9,8 % | 0,57 | −6,9 % | −3,5 % | 1,1 % | −0,35 | −0,27 % | 15,2 % | 0,03 % |
| Einfluss: Stark | 5,6 % | 5,6 % | 0,85 | 1,37 | −9,0 % | 0,62 | −7,2 % | −3,5 % | 1,5 % | −0,27 | −0,29 % | 26,3 % | 0,05 % |

## Entwicklungszeitraum bis 2007-12 (mit Backfill, teils synthetisch)

| Strategie | Rendite p. a. | Volatilität | Sharpe | Sortino | Max. Drawdown | Calmar | Schlechteste 12 M. | CVaR 5 % (Monat) | Tracking Error | Information Ratio | Mehrrendite risikogleich | Umschlag p. a. | Kosten p. a. |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Basis (statisch) | 8,2 % | 5,9 % | 0,42 | 0,65 | −9,0 % | 0,91 | −7,3 % | −2,9 % | 0,0 % |  | 0,00 % | 8,9 % | 0,02 % |
| A mit Bestätigung durch B | 8,2 % | 5,9 % | 0,42 | 0,65 | −9,0 % | 0,91 | −7,2 % | −2,9 % | 0,4 % | −0,01 | 0,01 % | 12,6 % | 0,03 % |
| A mit Bestätigung durch B + Schuldenzyklus | 8,0 % | 6,0 % | 0,39 | 0,61 | −9,9 % | 0,81 | −8,1 % | −3,0 % | 0,6 % | −0,18 | −0,15 % | 13,1 % | 0,03 % |
| nur Methode A | 8,3 % | 6,0 % | 0,43 | 0,69 | −8,7 % | 0,96 | −7,2 % | −2,9 % | 1,0 % | 0,15 | 0,11 % | 21,0 % | 0,05 % |
| nur Methode B | 8,3 % | 6,3 % | 0,41 | 0,61 | −9,2 % | 0,89 | −8,0 % | −3,4 % | 2,0 % | 0,06 | −0,02 % | 27,7 % | 0,06 % |
| 60/40 (EUR) | 8,2 % | 10,5 % | 0,27 | 0,38 | −29,6 % | 0,28 | −22,0 % | −6,3 % | 7,2 % | 0,06 | −0,85 % | 9,0 % | 0,01 % |
| Gleichgewichtung | 9,8 % | 8,1 % | 0,51 | 0,78 | −14,1 % | 0,70 | −12,3 % | −4,5 % | 3,4 % | 0,50 | 0,56 % | 8,6 % | 0,02 % |
| Minimum-Varianz | 6,5 % | 3,5 % | 0,23 | 0,34 | −4,6 % | 1,41 | −3,6 % | −1,6 % | 3,7 % | −0,45 | −1,10 % | 13,8 % | 0,03 % |
| Voraussicht (nicht umsetzbar) * | 9,5 % | 6,5 % | 0,57 | 0,94 | −7,9 % | 1,20 | −6,6 % | −3,3 % | 2,1 % | 0,59 | 0,94 % | 34,8 % | 0,08 % |
| Einfluss: Ausgewogen | 8,2 % | 6,0 % | 0,42 | 0,65 | −9,0 % | 0,91 | −7,3 % | −2,9 % | 0,7 % | 0,04 | 0,02 % | 17,6 % | 0,04 % |
| Einfluss: Stark | 8,3 % | 6,1 % | 0,42 | 0,65 | −9,0 % | 0,92 | −6,9 % | −3,1 % | 1,2 % | 0,08 | 0,02 % | 27,2 % | 0,06 % |

## Gesamte Historie

| Strategie | Rendite p. a. | Volatilität | Sharpe | Sortino | Max. Drawdown | Calmar | Schlechteste 12 M. | CVaR 5 % (Monat) | Tracking Error | Information Ratio | Mehrrendite risikogleich | Umschlag p. a. | Kosten p. a. |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Basis (statisch) | 7,4 % | 5,9 % | 0,58 | 0,92 | −10,0 % | 0,74 | −9,8 % | −3,1 % | 0,0 % |  | 0,00 % | 8,1 % | 0,02 % |
| A mit Bestätigung durch B | 7,3 % | 5,8 % | 0,57 | 0,90 | −10,2 % | 0,71 | −9,7 % | −3,1 % | 0,6 % | −0,16 | −0,06 % | 11,5 % | 0,03 % |
| A mit Bestätigung durch B + Schuldenzyklus | 7,3 % | 6,0 % | 0,55 | 0,87 | −10,9 % | 0,66 | −10,4 % | −3,2 % | 0,8 % | −0,17 | −0,18 % | 12,1 % | 0,03 % |
| nur Methode A | 7,4 % | 5,9 % | 0,58 | 0,93 | −9,8 % | 0,76 | −9,4 % | −3,1 % | 1,1 % | 0,01 | 0,00 % | 20,3 % | 0,04 % |
| nur Methode B | 7,5 % | 6,0 % | 0,59 | 0,92 | −9,2 % | 0,81 | −8,0 % | −3,3 % | 2,2 % | 0,05 | 0,03 % | 27,5 % | 0,06 % |
| 60/40 (EUR) | 7,9 % | 9,9 % | 0,43 | 0,61 | −29,6 % | 0,27 | −22,0 % | −6,0 % | 6,8 % | 0,12 | −0,93 % | 7,5 % | 0,01 % |
| Gleichgewichtung | 9,2 % | 8,4 % | 0,63 | 1,01 | −18,2 % | 0,51 | −16,2 % | −4,7 % | 4,4 % | 0,42 | 0,26 % | 7,1 % | 0,02 % |
| Minimum-Varianz | 5,8 % | 3,7 % | 0,49 | 0,76 | −8,0 % | 0,72 | −7,9 % | −1,9 % | 3,5 % | −0,48 | −0,55 % | 15,0 % | 0,03 % |
| Voraussicht (nicht umsetzbar) * | 8,5 % | 6,1 % | 0,74 | 1,24 | −8,2 % | 1,05 | −6,6 % | −3,1 % | 2,2 % | 0,49 | 0,90 % | 32,1 % | 0,07 % |
| Einfluss: Ausgewogen | 7,3 % | 5,9 % | 0,57 | 0,89 | −9,8 % | 0,74 | −9,7 % | −3,1 % | 0,9 % | −0,13 | −0,10 % | 16,7 % | 0,04 % |
| Einfluss: Stark | 7,3 % | 6,0 % | 0,56 | 0,88 | −9,0 % | 0,81 | −8,5 % | −3,2 % | 1,3 % | −0,06 | −0,12 % | 26,9 % | 0,06 % |

## Stressphasen (Rendite über die Phase in %)

| Phase | Basis (statisch) | A mit Bestätigung durch B | A mit Bestätigung durch B + Schuldenzyklus | nur Methode A | nur Methode B | 60/40 (EUR) | Gleichgewichtung | Minimum-Varianz | Voraussicht (nicht umsetzbar) | Einfluss: Ausgewogen | Einfluss: Stark |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| stagflation_1970s (1973-01 bis 1981-12) | +107,9 | +106,4 | +104,3 | +114,8 | +90,1 | +52,8 | +145,2 | +78,5 | +148,8 | +107,5 | +106,4 |
| dotcom (2000-03 bis 2002-10) | +6,9 | +7,6 | +7,6 | +8,3 | +9,8 | -17,3 | +0,6 | +13,1 | +8,2 | +7,5 | +9,4 |
| financial_crisis (2007-10 bis 2009-03) | -3,8 | -3,1 | -4,4 | -2,7 | +4,9 | -25,1 | -15,5 | +4,5 | +8,4 | -3,0 | -1,1 |
| covid (2020-02 bis 2020-04) | -4,8 | -4,6 | -4,4 | -4,3 | +0,1 | -6,4 | -6,5 | -3,0 | +0,1 | -4,8 | -5,0 |
| inflation_2022 (2022-01 bis 2022-12) | -8,6 | -7,2 | -7,4 | -7,0 | -6,9 | -15,5 | -10,2 | -7,9 | -6,6 | -6,5 | -5,9 |

## Placebo: gleiche Abweichungen, zufälliger Zeitpunkt

1000 zufällige Reihenfolgen der Regime-Episoden von „A mit Bestätigung durch B“. Ein p-Wert unter 0,05 hieße: Das Timing ist besser als Zufall.

| Maß | echte Strategie | Placebo Median | p-Wert |
| --- | --- | --- | --- |
| Information Ratio, gesamte Historie (Hauptmaß) | -0,160 | -0,110 | 0,627 |
| Information Ratio, Prüfzeitraum | -0,323 | -0,136 | 0,755 |
| Sharpe Ratio, gesamte Historie | 0,573 | 0,579 | 0,658 |

## Makro-Einfluss: Wo er verloren geht

| Umgeschichteter Anteil des Portfolios | Durchschnitt % | zuletzt % |
| --- | --- | --- |
| Ein Umfeld sicher, beide Methoden einig | 17,9 | 25,7 |
| mit vereinheitlichtem Score | 8,4 | 7,3 |
| mit den tatsächlichen Wahrscheinlichkeiten | 7,3 | 5,6 |
| mit der Übereinstimmung von A und B | 2,4 | 1,9 |

Üblicher Ausschlag (Standardabweichung): einzelner Indikator 1,06, Score einer Region (USA) 0,75, Score insgesamt 0,73. Die Umrechnung in Wahrscheinlichkeiten ist auf 1 ausgelegt.

## Makro-Einfluss: Stufen im Vergleich

Stufen und Bausteine standen vor dem Lauf fest (E-109). Jede Stufe hat ihren eigenen Placebo-Test. „Abweichung Ø“ vergleicht die Ziele mit der Basis, „gehalten Ø“ die Bestände: Unter 2 Prozentpunkten wird nicht gehandelt.

| Stufe | Abweichung Ø | gehalten Ø | Tracking Error | Rendite p. a. | Sharpe | Max. Drawdown | Information Ratio | p-Wert | Rendite p. a. ab 2008 | Sharpe ab 2008 | Information Ratio ab 2008 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Zurückhaltend | 2,4 % | 3,6 % | 0,6 % | 7,3 % | 0,57 | −10,2 % | −0,16 | 0,63 | 5,7 % | 0,87 | −0,32 |
| nur Score vereinheitlicht | 2,8 % | 4,0 % | 0,6 % | 7,3 % | 0,57 | −10,1 % | −0,15 | 0,63 | 5,8 % | 0,87 | −0,27 |
| nur Vergleich der Richtung | 4,4 % | 4,9 % | 0,8 % | 7,3 % | 0,57 | −9,7 % | −0,14 | 0,65 | 5,7 % | 0,87 | −0,30 |
| Ausgewogen | 5,1 % | 5,6 % | 0,9 % | 7,3 % | 0,57 | −9,8 % | −0,13 | 0,63 | 5,6 % | 0,86 | −0,35 |
| Stark | 9,0 % | 8,6 % | 1,3 % | 7,3 % | 0,56 | −9,0 % | −0,06 | 0,45 | 5,6 % | 0,85 | −0,27 |

## Sensitivität (Parameter ±50 %, „A mit Bestätigung durch B“)

| Parameter | Faktor | Rendite p. a. | Sharpe | Information Ratio | Max. Drawdown |
| --- | --- | --- | --- | --- | --- |
| Tilt-Skalierung | ×0,5 | 7,4 % | 0,58 | −0,08 | −10,1 % |
| Tilt-Skalierung | ×1,5 | 7,3 % | 0,57 | −0,15 | −10,2 % |
| Grenze je Klasse | ×0,5 | 7,4 % | 0,58 | −0,08 | −10,1 % |
| Grenze je Klasse | ×1,5 | 7,3 % | 0,57 | −0,16 | −10,2 % |
| Tracking-Error-Grenze | ×0,5 | 7,3 % | 0,58 | −0,13 | −10,4 % |
| Tracking-Error-Grenze | ×1,5 | 7,3 % | 0,57 | −0,16 | −10,2 % |
| No-Trade-Band | ×0,5 | 7,2 % | 0,56 | −0,27 | −9,5 % |
| No-Trade-Band | ×1,5 | 7,3 % | 0,57 | −0,14 | −10,0 % |
| Umschlaggrenze | ×0,5 | 7,3 % | 0,58 | −0,11 | −10,2 % |
| Umschlaggrenze | ×1,5 | 7,3 % | 0,58 | −0,13 | −10,2 % |

## Deflated Sharpe Ratio: 1,000 bei 74 getesteten Varianten

Einschließlich der Varianten des ersten Backtests. Die Varianten sind einander ähnlich, der Wert fällt deshalb eher zu hoch aus. Er prüft nur, ob die Strategie überhaupt eine Überrendite gegenüber Cash hatte, nicht ob sie besser als die Basis war; dafür steht der Placebo-Test.

## Rendite je Regime (Methode A, Monatsmittel in %)

| Strategie | Deflationäre Rezession | Disinflationärer Aufschwung | Reflation / Überhitzung | Stagflation |
| --- | --- | --- | --- | --- |
| Basis (statisch) | +0,79 | +0,57 | +0,54 | +0,52 |
| A mit Bestätigung durch B | +0,75 | +0,57 | +0,55 | +0,52 |
| A mit Bestätigung durch B + Schuldenzyklus | +0,75 | +0,57 | +0,53 | +0,52 |
| nur Methode A | +0,71 | +0,57 | +0,59 | +0,57 |
| nur Methode B | +0,78 | +0,63 | +0,47 | +0,59 |
| 60/40 (EUR) | +1,12 | +0,62 | +0,56 | +0,29 |
| Gleichgewichtung | +1,02 | +0,65 | +0,73 | +0,62 |
| Minimum-Varianz | +0,58 | +0,52 | +0,39 | +0,38 |
| Voraussicht (nicht umsetzbar) | +0,73 | +0,63 | +0,68 | +0,80 |
| Einfluss: Ausgewogen | +0,71 | +0,57 | +0,57 | +0,54 |
| Einfluss: Stark | +0,69 | +0,57 | +0,57 | +0,57 |
