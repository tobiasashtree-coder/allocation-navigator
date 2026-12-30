"""Gestaltung des Dashboards: Farben, Schrift, Diagrammvorlage und eigene Bausteine.

Hier steht nur Darstellung. Alle Texte aus Daten werden vor dem Einbetten in HTML maskiert.
"""

from __future__ import annotations

import base64
from collections.abc import Iterable, Mapping
from functools import cache
from html import escape
from pathlib import Path
from typing import Any

import pandas as pd
import plotly.graph_objects as go
import plotly.io as pio
import streamlit as st

from navigator.allocation.chain import QUADRANT_LABELS
from navigator.formatting import de

ASSETS = Path(__file__).parent / "assets"
FONT = "Hanken Grotesk"
INK, MUTED, LINE, MIST, WHITE = "#17324d", "#566b7f", "#d8e0e6", "#f3f6f8", "#ffffff"
BLUE, ORANGE, AQUA, YELLOW, GREY = "#257de0", "#f47230", "#00b894", "#f2a600", "#8a8a8a"
UP, DOWN = "#0a7a1c", "#c2302f"
QUADRANT_COLORS = {
    "disinflationary_boom": BLUE,
    "reflation": ORANGE,
    "deflationary_bust": AQUA,
    "stagflation": YELLOW,
}


@cache
def nbsp(text: str) -> str:
    """Hält Zahl und Prozentzeichen beim Umbruch zusammen."""
    return text.replace(" %", "\u00a0%")


def _font() -> str:
    data = (ASSETS / "hanken-grotesk-latin-wght-normal.woff2").read_bytes()
    return base64.b64encode(data).decode()


@cache
def _css() -> str:
    return (ASSETS / "style.css").read_text(encoding="utf-8").replace("%FONT%", _font())


def image(svg: str, label: str, cls: str = "") -> str:
    """SVG als Bild; ``st.html`` entfernt eingebettetes SVG, und Bilder brauchen ihre Schrift."""
    data = base64.b64encode(svg.encode()).decode()
    return f'<img class="{cls}" alt="{escape(label)}" src="data:image/svg+xml;base64,{data}">'


def apply_style() -> None:
    """Schrift, Abstände und eigene Bausteine; Diagramme bekommen dieselbe Schrift."""
    st.html(f"<style>{_css()}</style>")
    axis = {"gridcolor": "#e6ebef", "linecolor": LINE, "zerolinecolor": "#aab7c2"}
    pio.templates["navigator"] = go.layout.Template(
        layout={
            "font": {"family": f"{FONT}, sans-serif", "color": INK, "size": 14},
            "title": {"font": {"size": 16, "weight": 650}, "x": 0, "xanchor": "left"},
            "paper_bgcolor": "rgba(0,0,0,0)",
            "plot_bgcolor": "rgba(0,0,0,0)",
            "xaxis": axis,
            "yaxis": {**axis, "automargin": True},
            "separators": ",.",
            "hoverlabel": {"bgcolor": WHITE, "bordercolor": LINE, "font": {"color": INK}},
        }
    )
    pio.templates.default = "navigator"


def chart(fig: go.Figure, key: str | None = None) -> None:
    """Zeigt ein Diagramm in der gemeinsamen Vorlage."""
    config = {"displayModeBar": False, "locale": "de"}
    st.plotly_chart(fig, width="stretch", theme=None, key=key, config=config)


LOGO = (
    '<svg xmlns="http://www.w3.org/2000/svg" width="34" height="34" viewBox="0 0 34 34">'
    f'<rect x="1" y="1" width="15" height="15" rx="3" fill="{YELLOW}"/>'
    f'<rect x="18" y="1" width="15" height="15" rx="3" fill="{ORANGE}"/>'
    f'<rect x="1" y="18" width="15" height="15" rx="3" fill="{AQUA}"/>'
    f'<rect x="18" y="18" width="15" height="15" rx="3" fill="{BLUE}"/>'
    '<circle cx="17" cy="17" r="5" fill="#fff"/></svg>'
)


def brand() -> None:
    """Zeichen und Name oben in der Seitenleiste."""
    st.sidebar.html(
        f'<div class="nv-brand">{image(LOGO, "")}<span>Allokations-<br>Navigator</span></div>'
    )


def hero(date: str, headline: str, lead: str, note: str) -> None:
    """Empfehlung in einem Satz mit Begründung."""
    st.html(
        f'<p class="nv-date">{escape(date)}</p><h1 class="nv-head">{escape(headline)}</h1>'
        f'<p class="nv-lead">{escape(nbsp(lead))}</p><p class="nv-note">{escape(nbsp(note))}</p>'
    )


def explain_video() -> None:
    """Erklärvideo aus dem Paket, mit Untertiteln."""
    video = ASSETS / "erklaervideo.mp4"
    if video.exists():
        st.video(str(video), subtitles={"Deutsch": str(ASSETS / "erklaervideo.vtt")})
        st.caption(
            "Untertitel lassen sich im Abspielfeld ein- und ausschalten. Das Video zeigt den Stand "
            "vom 30. November 2026; aktuelle Zahlen stehen in der Übersicht. Sprecherstimme "
            "computererzeugt."
        )


def facts(items: Mapping[str, str]) -> None:
    """Zeile mit Kennzahlen."""
    cells = "".join(
        f"<div><dt>{escape(k)}</dt><dd>{escape(v)}</dd></div>" for k, v in items.items()
    )
    st.html(f'<dl class="nv-facts">{cells}</dl>')


def comparison(
    rows: Iterable[tuple[str, ...]], columns: tuple[str, ...], text: bool = False
) -> None:
    """Kleine Vergleichstabelle: erste Spalte Name, Rest große Zahlen oder (``text``) Sätze."""
    head = "".join(f'<th scope="col">{escape(c)}</th>' for c in columns)
    body = "".join(
        f'<tr><th scope="row">{escape(row[0])}</th>'
        + "".join(
            f'<td data-label="{escape(c)}">{escape(str(x))}</td>'
            for c, x in zip(columns, row[1:], strict=False)
        )
        + "</tr>"
        for row in rows
    )
    look = "nv-cmp nv-text" if text else "nv-cmp"
    st.html(
        f'<div class="nv-scroll"><table class="{look}"><thead><tr><td></td>{head}</tr></thead>'
        f"<tbody>{body}</tbody></table></div>"
    )


def steps(items: Iterable[tuple[str, str]]) -> None:
    """Nummerierter Ablauf."""
    rows = "".join(
        f"<li><span><strong>{escape(a)}</strong>{escape(b)}</span></li>" for a, b in items
    )
    st.html(f'<ol class="nv-steps">{rows}</ol>')


def map_position(probs: pd.Series) -> tuple[float, float]:
    """Lage auf der Karte: P(Wachstum steigt) und P(Inflation steigt), je 0 bis 1."""
    p = probs / probs.sum()
    boom, reflation, _, stagflation = (float(p[QUADRANT_LABELS[q]]) for q in QUADRANT_COLORS)
    return boom + reflation, reflation + stagflation


def quadrant_map(points: Mapping[str, pd.Series], names: Mapping[str, str]) -> str:
    """Karte der vier Umfelder als SVG mit der Lage je Methode.

    Waagerecht die Wahrscheinlichkeit für steigendes Wachstum, senkrecht für steigende
    Inflation. Die Mitte heißt: keine klare Sicht.
    """
    x0, y0, size, gap = 34, 12, 372, 4
    half = (size - gap) / 2
    cells = {
        "stagflation": (0, 0),
        "reflation": (1, 0),
        "deflationary_bust": (0, 1),
        "disinflationary_boom": (1, 1),
    }
    lines = {
        "stagflation": ["Stagflation"],
        "reflation": ["Reflation /", "Überhitzung"],
        "deflationary_bust": ["Deflationäre", "Rezession"],
        "disinflationary_boom": ["Disinflationärer", "Aufschwung"],
    }
    placed: list[tuple[float, float]] = []
    for probs in points.values():
        gx, gy = map_position(probs)
        px, py = x0 + 16 + gx * (size - 32), y0 + size - 16 - gy * (size - 32)
        for ox, oy in placed:
            if abs(px - ox) < 30 and abs(py - oy) < 30:  # übereinander: nebeneinander zeigen
                px = ox + (31 if ox < x0 + size - 60 else -31)
        placed.append((px, py))
    out = []
    for q, (cx, cy) in cells.items():
        x, y = x0 + cx * (half + gap), y0 + cy * (half + gap)
        out.append(
            f'<rect x="{x}" y="{y}" width="{half}" height="{half}" rx="6" '
            f'fill="{QUADRANT_COLORS[q]}" fill-opacity=".2"/>'
        )
        # Der Name steht dort, wo keine Methode ihn verdeckt, am liebsten zur Mitte hin
        extra = 18 * (len(lines[q]) - 1)
        inner = y + half * 0.62 - extra if cy == 0 else y + half * 0.42
        tx, anchor = x + half / 2, "middle"
        ty = next(
            (
                spot
                for spot in (inner, y + 30, y + half - 18 - extra)
                if not any(
                    abs(px - tx) < 78 and spot - 30 < py < spot + extra + 20 for px, py in placed
                )
            ),
            inner,
        )
        for i, text in enumerate(lines[q]):
            out.append(
                f'<text x="{tx}" y="{ty + 18 * i}" text-anchor="{anchor}" font-size="15" '
                f'font-weight="650" fill="{INK}">{text}</text>'
            )
    described = []
    for (key, probs), (px, py) in zip(points.items(), placed, strict=True):
        gx, gy = map_position(probs)
        fill, text_color = (INK, WHITE) if key == "a" else (WHITE, INK)
        out.append(
            f'<circle cx="{px:.1f}" cy="{py:.1f}" r="15" fill="{fill}" stroke="{WHITE}" '
            f'stroke-width="5"/><circle cx="{px:.1f}" cy="{py:.1f}" r="15" fill="{fill}" '
            f'stroke="{INK}" stroke-width="2"/><text x="{px:.1f}" y="{py + 5.2:.1f}" '
            f'text-anchor="middle" font-size="15" font-weight="700" fill="{text_color}">'
            f"{key.upper()}</text>"
        )
        described.append(
            f"{names[key]}: Wachstum steigt {de(gx * 100, 0)} %, "
            f"Inflation steigt {de(gy * 100, 0)} %"
        )
    axis = (
        f'<text x="{x0}" y="{y0 + size + 21}" font-size="13" fill="{MUTED}">Wachstum fällt</text>'
        f'<text x="{x0 + size}" y="{y0 + size + 21}" text-anchor="end" font-size="13" '
        f'fill="{MUTED}">Wachstum steigt</text>'
        f'<text transform="translate(22 {y0 + size}) rotate(-90)" font-size="13" fill="{MUTED}">'
        "Inflation fällt</text>"
        f'<text transform="translate(22 {y0}) rotate(-90)" text-anchor="end" font-size="13" '
        f'fill="{MUTED}">Inflation steigt</text>'
    )
    legend = []
    for i, key in enumerate(points):
        y = y0 + size + 50 + 24 * i
        fill, text_color = (INK, WHITE) if key == "a" else (WHITE, INK)
        legend.append(
            f'<circle cx="{x0 + 10}" cy="{y - 5}" r="9" fill="{fill}" stroke="{INK}" '
            f'stroke-width="1.6"/><text x="{x0 + 10}" y="{y - 1}" text-anchor="middle" '
            f'font-size="11" font-weight="700" fill="{text_color}">{key.upper()}</text>'
            f'<text x="{x0 + 28}" y="{y}" font-size="14" fill="{INK}">{escape(names[key])}</text>'
        )
    height = y0 + size + 38 + 24 * len(points)
    label = "Lage in den vier Umfeldern. " + ". ".join(described)
    svg = (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {x0 + size + 6} {height}" '
        f'width="{x0 + size + 6}" height="{height}" font-family="NV">'
        "<style>@font-face{font-family:NV;font-weight:100 900;"
        f"src:url(data:font/woff2;base64,{_font()})}}</style>"
        + "".join(out)
        + axis
        + "".join(legend)
        + "</svg>"
    )
    return image(svg, label, "nv-map")


def thousands(value: float, digits: int = 0) -> str:
    """Zahl mit Tausenderpunkt und Dezimalkomma."""
    return f"{round(float(value), digits) + 0.0:,.{digits}f}".translate(str.maketrans(",.-", ".,−"))


def _unbroken(name: str) -> str:
    """Klassenname ohne Umbruch in Angaben wie „1–3 J.“."""
    return name.replace("–", "\u2060–\u2060").replace(" J.", "\u00a0J.")


def order_table(moves: pd.DataFrame, currency: str) -> str:
    """Auftragsliste: Klasse mit Beispielfonds, Aktion, Betrag und Gewichte vorher und nachher."""
    amount = "Betrag" in moves.columns
    head = f'<span class="num">Betrag {escape(currency)}</span>' if amount else ""
    out = [
        '<div class="nv-row nv-cols"><span>Klasse und Fonds (eigener oder Beispiel)</span>'
        f'<span>Auftrag</span>{head}<span class="num wide">Heute</span>'
        '<span class="num wide">Danach</span><span class="num wide">Ziel</span></div>'
    ]
    for _, row in moves.iterrows():
        name = escape(_unbroken(str(row["Klasse"]).split(" (")[0]))
        if "(" in str(row["Klasse"]) and "Aktien" not in name:
            name += f" <small>({escape(str(row['Klasse']).split(' (', 1)[1])}</small>"
        money = f'<span class="num">{thousands(abs(row["Betrag"]))}</span>' if amount else ""
        now, new, goal = (f"{de(row[c] * 100)} %" for c in ("Ist", "Neu", "Ziel"))
        action = str(row["Aktion"])
        cls = "sell" if action in ("verkaufen", "abbauen") else "buy"
        out.append(
            f'<div class="nv-row"><span class="nv-fund">{name}'
            f'<small class="isin">{escape(str(row["ISIN"]))}</small></span>'
            f'<span class="nv-act {cls}">{escape(action)}</span>{money}'
            f'<span class="num wide">{now}</span><span class="num wide nv-target">{new}</span>'
            f'<span class="num wide">{goal}</span>'
            f'<span class="slim">heute {now}, danach {new}, Ziel {goal}</span></div>'
        )
    return f'<div class="nv-w nv-orders{" nv-money" if amount else ""}">{"".join(out)}</div>'


def weights_table(
    table: pd.DataFrame, groups: Mapping[str, str], currency: str, plain: bool = False
) -> str:
    """Zielgewichte nach Gruppen mit Balken, Basisstrich und aufklappbarer Begründung.

    ``table`` stammt aus ``allocation_table`` (Index: Kennung der Klasse). ``plain`` lässt Basis,
    Abweichung und Ampel weg: Ohne Makro-Anpassung gibt es nichts zu vergleichen.
    """
    amount = "Betrag" in table.columns
    top = max(float(table[["Ziel %", "Basis %"]].max().max()), 1e-9) * 1.02
    group = pd.Series({k: groups.get(str(k), "Weitere") for k in table.index})
    order = table["Ziel %"].groupby(group).sum().sort_values(ascending=False)

    def cells(row: Mapping[str, Any], cls: str) -> str:
        money = f'<span class="num">{thousands(row["Betrag"])}</span>' if amount else ""
        return (
            f'<span class="num {cls}">{de(row["Ziel %"])} %</span>'
            f'<span class="num opt gap">{de(row["Basis %"])} %</span>'
            f'<span class="num gap">{de(row["Abweichung Pp."], 1, True)}</span>{money}'
        )

    money_head = f'<span class="num">Betrag {escape(currency)}</span>' if amount else ""
    out = [
        '<div class="nv-row nv-cols"><span>Anlageklasse</span><span class="opt"></span>'
        '<span class="num">Ziel</span><span class="num opt gap">Basis</span>'
        f'<span class="num gap">Abw. Pp.</span>{money_head}<span class="gap">Ampel</span></div>'
    ]
    for name, _ in order.items():
        part = table[group == name]
        out.append(
            f'<div class="nv-row nv-group"><span>{escape(str(name))}</span>'
            '<span class="opt"></span>'
            + cells(part.select_dtypes("number").sum().to_dict(), "")
            + '<span class="gap"></span></div>'
        )
        for asset, row in part.iterrows():
            light = str(row["Ampel"])
            cls = {"grün": "up", "rot": "down"}.get(light.split(" ")[0], "")
            out.append(
                f'<details data-asset="{escape(str(asset))}"><summary class="nv-row">'
                f'<span class="nv-name">{escape(_unbroken(str(row["Klasse"])))}</span>'
                f'<span class="nv-bar opt"><i style="width:{row["Ziel %"] / top * 100:.2f}%"></i>'
                f'<b class="gap" style="left:{row["Basis %"] / top * 100:.2f}%"></b></span>'
                + cells(row.to_dict(), "nv-target")
                + f'<span class="nv-light gap {cls}">{escape(light)}</span></summary>'
                f'<div class="nv-why">{escape(str(row["Begründung"]))}</div></details>'
            )
    key = (
        '<p class="nv-key"><span class="k1">Ziel</span><span class="k2">Basis ohne '
        "Makro-Anpassung</span>Zeile anklicken für die Begründung</p>"
    )
    if plain:
        key = '<p class="nv-key">Zeile anklicken für die Begründung</p>'
    cls = ("nv-w nv-money" if amount else "nv-w") + (" nv-plain" if plain else "")
    return f'<div class="{cls}">{"".join(out)}</div>{key}'
