"""Draw the diagram of the test setup, in English and in Dutch."""

from pathlib import Path

FOLDER = Path(__file__).parent.parent / "docs" / "images"
TEXTS = {
    "en": {
        "title": "All data passes one Wi-Fi gateway, as on board",
        "boat": ("Simulated boat", "wind, log, depth, compass,", "rudder, GPS"),
        "gateway": "Gateway, like a YDWG-02",
        "servers": ("Server 1: NMEA 0183", "Server 2: RAW", "Server 3: off"),
        "clients": ("Apps on phone or tablet", "Signal K", "Home Assistant (boat)"),
        "app": "This app, on Home Assistant at home",
        "wifi": "Wi-Fi",
    },
    "nl": {
        "title": "Alle data loopt via één wifi-gateway, zoals aan boord",
        "boat": ("Gesimuleerde boot", "wind, log, diepte, kompas,", "roer, gps"),
        "gateway": "Gateway, zoals een YDWG-02",
        "servers": ("Server 1: NMEA 0183", "Server 2: RAW", "Server 3: uit"),
        "clients": ("Apps op telefoon of tablet", "Signal K", "Home Assistant (boot)"),
        "app": "Deze app, op Home Assistant thuis",
        "wifi": "wifi",
    },
}


def box(x: int, y: int, width: int, height: int, style: str) -> str:
    """Return a rounded rectangle."""
    return (
        f'<rect x="{x}" y="{y}" width="{width}" height="{height}" rx="10" '
        f'class="{style}"/>'
    )


def label(x: int, y: int, text: str, style: str = "text") -> str:
    """Return centered text."""
    return f'<text x="{x}" y="{y}" class="{style}">{text}</text>'


def arrow(x1: int, y1: int, x2: int, y2: int, *, both: bool = True) -> str:
    """Return a line with an arrowhead at one end or at both ends."""
    start = ' marker-start="url(#head)"' if both else ""
    return (
        f'<line x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}" class="line"{start} '
        'marker-end="url(#head)"/>'
    )


def draw(texts: dict) -> str:
    """Return the SVG."""
    name, *details = texts["boat"]
    parts = [
        box(1, 1, 938, 338, "page"),
        label(470, 36, texts["title"], "title"),
        box(20, 60, 570, 250, "app"),
        label(305, 296, texts["app"], "small"),
        box(40, 110, 190, 130, "boat"),
        label(135, 160, name, "strong"),
        *(label(135, 184 + 18 * i, text, "small") for i, text in enumerate(details)),
        arrow(238, 175, 312, 175),
        label(275, 163, "NMEA 2000", "small"),
        box(320, 80, 250, 190, "gateway"),
        label(445, 106, texts["gateway"], "strong"),
    ]
    for i, text in enumerate(texts["servers"]):
        y = 120 + 47 * i
        parts += [
            box(340, y, 210, 38, "off" if i == 2 else "server"),
            label(445, y + 24, text),
        ]
    for i, text in enumerate(texts["clients"]):
        y = 80 + 75 * i
        parts += [box(700, y, 220, 50, "client"), label(810, y + 30, text)]
    parts += [
        arrow(554, 139, 692, 105, both=False),
        arrow(558, 186, 692, 180),
        arrow(558, 186, 692, 255, both=False),
        label(640, 160, texts["wifi"], "small"),
    ]
    style = (
        "text{font:14px system-ui,sans-serif;text-anchor:middle;fill:#1b1b1b}"
        ".title{font-size:18px;font-weight:600}.strong{font-weight:600}"
        ".small{font-size:12px;fill:#5c5c5c}"
        ".page{fill:#fff;stroke:#d9d9d9}.app{fill:#f5f5f5;stroke:#bdbdbd}"
        ".boat{fill:#e3f2fd;stroke:#0077a8}.gateway{fill:#fff;stroke:#0077a8}"
        ".server{fill:#e3f2fd;stroke:#0077a8}"
        ".off{fill:#fff;stroke:#bdbdbd;stroke-dasharray:5 4}"
        ".client{fill:#e8f5e9;stroke:#2e7d32}.line{stroke:#1b1b1b;stroke-width:1.5}"
    )
    return "\n".join(
        [
            (
                '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 940 340" role="img" '
                'aria-labelledby="title">'
            ),
            f'<title id="title">{texts["title"]}</title>',
            f"<style>{style}</style>",
            (
                '<defs><marker id="head" viewBox="0 0 10 10" refX="8" refY="5" '
                'markerWidth="7" markerHeight="7" orient="auto-start-reverse">'
                '<path d="M0 0L10 5L0 10z"/></marker></defs>'
            ),
            *parts,
            "</svg>\n",
        ]
    )


if __name__ == "__main__":
    FOLDER.mkdir(exist_ok=True)
    for language, texts in TEXTS.items():
        path = FOLDER / f"setup-{language}.svg"
        path.write_text(draw(texts), encoding="utf-8")
