# Monatsbericht Allokations-Navigator

Erstellt: 28.12.2026 14:06 UTC

## Lage

Methode A (Makrodaten weltweit) sieht kein klares Regime; am ehesten „Stagflation“ (29 %, neutral wären 25 %). Methode B (Statistik, USA) sieht „Deflationäre Rezession“ (90 %). Die Überzeugung ist gering (0,34 von 1), deshalb bleibt die Empfehlung nahe an der Basis.

Backtest: Ein Mehrwert der Regime-Steuerung gegenüber der Basis ist statistisch nicht belegt (Referenzlauf vom 28.12.2026, p-Wert 0,68; belegt wäre unter 0,05). Eigene Berechnung: `navigator backtest`.

## Empfohlene Gewichtung zum Stichtag 30.11.2026

Variante: A mit Bestätigung durch B, Basiswährung EUR. Das Tool setzt eine Methode um; es ist keine Anlageberatung.

| Klasse | Ziel % | Basis % | Abweichung Pp. | Ampel | Begründung |
| --- | --- | --- | --- | --- | --- |
| EUR-Staatsanleihen kurz (1–3 J.) | 13,3 | 13,3 | 0,0 | gelb | Nahe an der Basis. Das Regime gibt für diese Klasse keine klare Richtung vor. |
| High Yield | 11,3 | 11,4 | 0,0 | gelb | Nahe an der Basis. Das Regime gibt für diese Klasse keine klare Richtung vor. |
| Inflationsindexierte Anleihen (TIPS / €-Linker) | 10,5 | 10,3 | 0,1 | gelb | Nahe an der Basis. Regime +0,1 Pp.: Stagflation ist mit 29 % wahrscheinlicher als neutral und stützt sie. |
| Gold | 8,6 | 8,4 | 0,2 | gelb | Nahe an der Basis. Regime +0,2 Pp.: Stagflation ist mit 29 % wahrscheinlicher als neutral und stützt sie; Disinflationärer Aufschwung würde sie belasten, ist aber unwahrscheinlicher als neutral (21 %). |
| Infrastruktur (börsennotiert) | 7,8 | 7,8 | 0,0 | gelb | Nahe an der Basis. Das Regime gibt für diese Klasse keine klare Richtung vor. |
| EUR-Staatsanleihen lang (7–10+ J.) | 7,6 | 7,7 | 0,0 | gelb | Nahe an der Basis. Das Regime gibt für diese Klasse keine klare Richtung vor. |
| Aktien Schwellenländer | 7,4 | 7,4 | 0,0 | gelb | Nahe an der Basis. Das Regime gibt für diese Klasse keine klare Richtung vor. |
| Trendfolge (Managed Futures) | 6,5 | 6,4 | 0,1 | gelb | Nahe an der Basis. Regime +0,1 Pp.: Stagflation ist mit 29 % wahrscheinlicher als neutral und stützt sie. |
| US-Treasuries lang (gesichert) | 4,9 | 4,9 | 0,0 | gelb | Nahe an der Basis. Das Regime gibt für diese Klasse keine klare Richtung vor. |
| Schwellenländeranleihen | 4,8 | 4,8 | 0,0 | gelb | Nahe an der Basis. Das Regime gibt für diese Klasse keine klare Richtung vor. |
| Rohstoffe breit | 4,1 | 4,1 | 0,1 | gelb | Nahe an der Basis. Regime +0,1 Pp.: Stagflation ist mit 29 % wahrscheinlicher als neutral und stützt sie; Deflationäre Rezession würde sie belasten, ist aber unwahrscheinlicher als neutral (24 %). |
| Unternehmensanleihen IG | 2,6 | 2,6 | -0,1 | gelb | Nahe an der Basis. Regime −0,1 Pp.: Disinflationärer Aufschwung würde sie stützen, ist aber unwahrscheinlicher als neutral (21 %); Stagflation ist mit 29 % wahrscheinlicher als neutral und belastet sie. |
| Aktien Japan | 2,5 | 2,5 | 0,0 | gelb | Nahe an der Basis. Das Regime gibt für diese Klasse keine klare Richtung vor. |
| Aktien Europa | 2,4 | 2,5 | -0,1 | gelb | Nahe an der Basis. Regime −0,1 Pp.: Stagflation ist mit 29 % wahrscheinlicher als neutral und belastet sie; Disinflationärer Aufschwung würde sie stützen, ist aber unwahrscheinlicher als neutral (21 %). |
| Aktien USA | 2,3 | 2,3 | -0,1 | gelb | Nahe an der Basis. Regime −0,1 Pp.: Stagflation ist mit 29 % wahrscheinlicher als neutral und belastet sie; Disinflationärer Aufschwung würde sie stützen, ist aber unwahrscheinlicher als neutral (21 %). |
| Immobilien (REITs) | 1,9 | 1,9 | 0,0 | gelb | Nahe an der Basis. Das Regime gibt für diese Klasse keine klare Richtung vor. |
| Bitcoin | 1,6 | 1,6 | 0,0 | gelb | Nahe an der Basis. Das Regime gibt für diese Klasse keine klare Richtung vor. |

Geschätzte Volatilität 5,4 % pro Jahr · Tracking Error 0,05 % · Prüfungen eingehalten

## Umschichtung

Kein Portfolio hinterlegt. Im Dashboard unter „Mein Portfolio“ eintragen oder als `portfolio.csv` ablegen; dann steht hier, was zu tun ist.

## Regime

| Umfeld | Methode A % | Methode B % |
| --- | --- | --- |
| Disinflationärer Aufschwung | 21 | 0 |
| Reflation / Überhitzung | 25 | 10 |
| Deflationäre Rezession | 24 | 90 |
| Stagflation | 29 | 0 |

Überzeugung (Übereinstimmung von A und B): 0,34 von 1

## Schuldenzyklus

| Land | Score | gemessen | manuell |
| --- | --- | --- | --- |
| CN |  | keine aktuellen Daten |  |
| DE |  | keine aktuellen Daten |  |
| FR |  | keine aktuellen Daten |  |
| GB |  | keine aktuellen Daten |  |
| IT |  | keine aktuellen Daten |  |
| JP |  | keine aktuellen Daten |  |
| US |  | keine aktuellen Daten | Spätphase (Finanzierungsstress) |

- Kein aktueller Score für USA, Deutschland, Frankreich, Italien, Japan, Vereinigtes Königreich, China: Es fehlen Daten, vor allem zur Staatsverschuldung (Quelle IMF). Einzelheiten stehen in der Tabelle der Bestandteile.

## Datenqualität

- Ohne Daten, für die Hauptempfehlung nicht nötig: 108 Reihen (imf 91, bis 16, static 1)

## Ablauf

| Schritt | Status | Dauer s | Hinweis |
| --- | --- | --- | --- |
| Datenabruf | Warnung | 479 | Warnung: 340 Reihen; 108 optionale fehlgeschlagen, 0 aus dem Cache |
| Validierung | Warnung | 4 | Warnung: 0 Fehler, 28 Warnungen, 113 Hinweise |
| Regime | ok | 41 | Übereinstimmung A/B 35 %, Überzeugung 0,34 |
| Schuldenzyklus | Warnung | 32 | Warnung: 1 Hinweise zum Schuldenzyklus |
| Empfehlung | ok | 1 | Stichtag 30.11.2026 |

Details: `validation_latest.md`, `regime_a_latest.md`, `regime_b_latest.md`, `debt_latest.md`, `recommend_latest.md`; interaktiv: `navigator dashboard`.
