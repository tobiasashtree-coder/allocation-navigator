# Makro-Einfluss: Warum er klein ist und was mehr davon bringt (28.12.2026)

Auftrag von Tobias. Stufen und Bausteine standen vor dem Lauf fest (E-109 in
[`decisions.md`](../decisions.md)) und wurden danach nicht geändert. Echte Daten, Lauf
52398674201, ganze Historie ab 1973; wiederholt im Lauf 52416220416 mit denselben Ergebnissen und der
zusätzlichen Spalte „gehalten“:
[`Makro-Einfluss-backtest-2026-12-29.md`](Makro-Einfluss-backtest-2026-12-29.md). Ergänzt nach der
[Review](Review-2026-12-29.md).

## Wo der Einfluss verloren geht

| Anders verteilt als die Basis | Durchschnitt |
| --- | --- |
| Ein Umfeld sicher, beide Methoden einig (Höchstfall) | 17,9 % |
| mit vereinheitlichtem Score | 8,4 % |
| mit den tatsächlichen Wahrscheinlichkeiten | 7,3 % |
| mit der Übereinstimmung von A und B (Hauptempfehlung) | 2,4 % |

1. **Unklare Lage (17,9 → 7,3 %).** Die Daten zeigen selten ein eindeutiges Umfeld. Das ist
   Information, kein Fehler. Nur ein kleiner Teil (8,4 gegen 7,3 %) entsteht dadurch, dass der
   gemittelte Score weniger schwankt (0,73) als die Umrechnung voraussetzt (1).
2. **Vergleich mit Methode B (7,3 → 2,4 %).** Der größte Verlust, aus zwei Teilen. *Doppelte
   Vorsicht:* Ist Methode A unsicher, ist ihr Signal schon klein; der Vergleich mit der meist sehr
   sicheren Methode B senkt es ein zweites Mal. Zählt Unsicherheit nur einmal, sind es 4,4 %. *Echte
   Uneinigkeit:* Der Rest bis 7,3 % entsteht, weil beide Methoden verschiedene Anlagen bevorzugen.
   Das ist gewollt.
3. **Methode B bremst nur.** Sie verändert nie die Richtung. Ende November sieht B zu 90 % eine
   Rezession; in den Gewichten erscheint das nur als geringe Überzeugung.
4. **Die Basis setzt selbst eine Grenze.** Aktien machen rund 15 % aus, viele Klassen 2 bis 5 %.
   Was nicht da ist, kann nicht abgebaut werden, und ohne Verkäufe gibt es keine Käufe. Selbst im
   Höchstfall werden nur 17,9 % bewegt.
5. **Der Maßstab.** Die Grenze von 10 Punkten gilt für ein Signal von 2. Selbst bei 100 % Stagflation
   erreicht Gold nur 1,25, nutzt also 62 % seiner Grenze.
6. **Die Handelsschwelle.** Unter 2 Prozentpunkten Abstand wird nicht gehandelt. Bei „Zurückhaltend“
   liegen die Ziele meist näher an der Basis; allein löst diese Stufe selten einen Handel aus.

Punkt 1 enthält eine Deutung: Dass die Steilheit k = 1,5 einen Score mit Ausschlag 1 voraussetzt,
steht nicht in der Spezifikation.

## Stufen im Vergleich

| Stufe | Ziele: Abweichung Ø | gehalten Ø | Tracking Error | Sharpe ab 2008 (Basis 0,90) | Max. Verlust ab 1973 (Basis −10,0 %) | Information Ratio ab 1973 | p-Wert |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Zurückhaltend (Voreinstellung) | 2,4 % | 3,6 % | 0,6 % | 0,87 | −10,2 % | −0,16 | 0,63 |
| Ausgewogen | 5,1 % | 5,6 % | 0,9 % | 0,86 | −9,8 % | −0,13 | 0,63 |
| Stark | 9,0 % | 8,6 % | 1,3 % | 0,85 | −9,0 % | −0,06 | 0,45 |

„Gehalten“ vergleicht die Bestände mit denen der Basis-Strategie. Es enthält auch Kursdrift und
ältere, noch nicht zurückgeführte Abweichungen, deshalb ist es bei „Zurückhaltend“ größer als das Ziel.

**Lesart:** Mehr Einfluss ist möglich, schadete wenig und brachte nichts Belegbares. Auf jeder
Stufe war die Rendite ab 2008 niedriger als die der Basis (5,6 bis 5,7 gegen 6,0 % pro Jahr). Der
etwas kleinere größte Verlust bei „Stark“ beruht auf einer einzigen Episode.

## Heute

Stichtag 30.11.2026 (Lauf 52402290362): anders verteilt als die Basis sind 0,4 % (Zurückhaltend),
1,2 % (Ausgewogen) und 2,4 % (Stark; Gold 9,6 statt 8,4 %). Auch „Stark“ bewegt zurzeit wenig, weil
Methode A nahe am Neutralpunkt steht (21, 25, 24 und 29 %).

## Einschätzung

- „Ausgewogen“ ist die logisch sauberere Rechnung, weil Unsicherheit nur einmal zählt. Ein besseres
  Ergebnis ist nicht belegt.
- „Stark“ ist eine freie Wahl des Maßstabs. Sie passt nur zu jemandem, der seiner Makrosicht
  bewusst mehr Gewicht geben will.
- Voreinstellung bleibt „Zurückhaltend“. Den Standard ändert nur Tobias.

**Nicht getestet**, weil es andere Entscheidungen berührt: Methode B in die Richtung einbeziehen
(statt nur zu bremsen) und eine Basis mit mehr Aktien. Das zweite hätte den größeren Hebel, gehört
aber zum Anlegerprofil. Jede weitere Variante auf derselben Historie schwächt die Aussagekraft.

## Nebenbefund

Methode A war als „weltweit“ beschriftet, nutzt aber nur Indikatoren der USA und der Eurozone
(Gewicht 60 zu 40 %) sowie weltweite Rohstoffpreise. Texte berichtigt (E-110).
