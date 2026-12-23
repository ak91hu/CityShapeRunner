"""Public pages of the prepared drawings, readable without JavaScript.

Search engines and chat previews never see what the planner loads later, so
every prepared city and drawing has a small page in English and Hungarian.
"""

from __future__ import annotations

import io
import json
import math
import threading
from functools import lru_cache
from html import escape
from typing import Any, Final
from urllib.parse import urlencode

import numpy as np
from fastapi import APIRouter, Response
from fastapi.responses import HTMLResponse, RedirectResponse
from PIL import Image, ImageDraw

from ..tools import geo, ready_finds
from .niche import prepared_outline

router = APIRouter(include_in_schema=False)

_SITE = "https://paceasso.site"
_FOLDERS: Final = {"en": "drawings", "hu": "rajzok"}
_IMAGE_SIZE = (1200, 630)
_SHOWN_OF_SHAPE = 48
# Drawing needs a 9 MB canvas, and a crawler may ask for many images at once.
_image_slot = threading.Lock()

_HUNGARIAN_CITIES: Final = {"Milan": "Milánó", "Turin": "Torinó"}

_TEXT: Final[dict[str, dict[str, Any]]] = {
    "en": {
        "directions": ("north", "north-east", "east", "south-east", "south", "south-west", "west", "north-west"),
        "away": "{km} km {direction} of the centre",
        "central": "in the centre",
        "run": "run", "bike": "ride",
        "all_title": "GPS art routes by city: free GPX",
        "all_heading": "GPS art routes, ready to run",
        "all_lead": "{finds} drawings in {cities} places. Each one follows connected streets, and an AI checked that its line looks like the drawing. Free, without an account.",
        "city_title": "{city}: {finds} GPS art routes, free GPX",
        "city_heading": "GPS art routes in {city}",
        "city_lead": "{finds} drawings that the streets of {city} already hold, from {shortest} to {longest} km. Choose one to see its line and download the route.",
        "city_title_one": "{city}: a GPS art route, free GPX", "city_heading_one": "GPS art route in {city}",
        "city_lead_one": "One drawing that the streets of {city} already hold, {longest} km long. Open it to see its line and download the route.",
        "find_title": "{label} GPS art in {city}, {km} km {sport}",
        "find_lead": "A {km} km {sport} that draws this on the map: {label}. It lies {where}.",
        "distance": "Distance", "place": "Place", "likeness": "Likeness to the drawing",
        "create": "Open in the planner", "gpx": "Get the GPX", "share": "Share", "start": "Start point on the map",
        "steps": (
            "Press “Get the GPX”. The route is checked again on today's street map.",
            "Download the GPX for your watch, or follow the line on your phone.",
            "Start recording at the red dot and follow the line to the end.",
        ),
        "how": "How to draw it",
        "safety": "Automatic checks do not see traffic, roadworks, or closed gates. Look at the route before you set out.",
        "more": "More drawings in {city}", "others": "Nearby", "all": "All places",
        "own": "Create route", "gallery": "Gallery", "ready": "Ready drawings", "menu": "Primary navigation", "missing": "That page no longer exists. These drawings are ready now.",
        "legend": "The green line is the street route. The pale line is the drawing.",
        "search": "City or drawing", "search_hint": "For example Budapest or heart", "go": "Search",
        "popular": "Most drawings", "by_shape": "Browse by drawing",
        "shape_title": "“{query}”: {finds} GPS art routes", "none": "No ready drawing for “{query}”",
        "none_lead": "Try another city or drawing, or describe your own idea in the planner.",
        "shape_lead": "The clearest version from each city.",
        "near_title": "GPS art routes near {query}", "near_away": "{km} km away",
        "near_lead": "{query} has no drawing of its own yet. These are the closest ones, the first {km} km away in {city}.",
        "distance_filter": "Distance", "shape_filter": "Drawing", "any": "All",
        "short": "under 6 km", "medium": "6–10 km", "long": "over 10 km",
        "count": "{count} drawings", "show_more": "Show more", "nothing": "No drawing matches. Choose another distance or drawing.",
        "script": {
            "working": "Checking the route on today's map. This can take up to half a minute…",
            "done": "The GPX is ready: {km} km. If the download did not start, press the button again.",
            "failed": "Today's street map gave no route that is good enough. Open it in the planner to try nearby streets.",
            "busy": "Too many routes are being planned right now. Try again in a minute.",
            "offline": "No answer from the server. Check your connection and try again.",
            "copied": "Link copied.", "copy": "Copy this link: {link}",
        },
    },
    "hu": {
        "directions": ("északra", "északkeletre", "keletre", "délkeletre", "délre", "délnyugatra", "nyugatra", "északnyugatra"),
        "away": "{km} km-re {direction} a központtól",
        "central": "a központban",
        "run": "futás", "bike": "kerékpározás",
        "all_title": "GPS-rajzok városonként, ingyenes GPX-szel",
        "all_heading": "Kész GPS-rajzok futáshoz",
        "all_lead": "{finds} rajz {cities} településen. Mindegyik összefüggő utcákon halad, és egy AI ellenőrizte, hogy a vonala hasonlít a rajzra. Ingyenes, fiók nélkül.",
        "city_title": "{city}: {finds} kész GPS-rajz, ingyenes GPX",
        "city_heading": "{city}: kész GPS-rajzok",
        "city_lead": "{finds} rajz, amelyet a város utcái kiadnak, {shortest} és {longest} km között. Válassz egyet, nézd meg a vonalát, és töltsd le az útvonalat.",
        "city_title_one": "{city}: kész GPS-rajz, ingyenes GPX", "city_heading_one": "{city}: kész GPS-rajz",
        "city_lead_one": "Egy {longest} km-es rajz, amelyet a település utcái kiadnak. Nyisd meg, nézd meg a vonalát, és töltsd le az útvonalat.",
        "find_title": "{label}: GPS-rajz, {city}, {km} km {sport}",
        "find_lead": "{km} km {sport}, amely ezt rajzolja a térképre: {label}. Helye: {where}.",
        "distance": "Táv", "place": "Hely", "likeness": "Hasonlóság a rajzhoz",
        "create": "Megnyitás a tervezőben (angol)", "gpx": "GPX letöltése", "share": "Megosztás", "start": "Kezdőpont a térképen",
        "steps": (
            "Nyomd meg a „GPX letöltése” gombot. A program a mai utcatérképen újra ellenőrzi az útvonalat.",
            "Töltsd le a GPX-et az órádra, vagy kövesd a vonalat a telefonodon.",
            "A piros pontnál indítsd el a rögzítést, és menj végig a vonalon.",
        ),
        "how": "Így rajzold le",
        "safety": "Az automatikus ellenőrzés nem látja a forgalmat, az útépítést és a zárt kapukat. Indulás előtt nézd át az útvonalat.",
        "more": "További rajzok: {city}", "others": "A közelben", "all": "Minden település",
        "own": "Saját útvonal", "gallery": "Galéria", "ready": "Kész rajzok", "menu": "Menü", "missing": "Ez az oldal már nem létezik. Ezek a rajzok most is elérhetők.",
        "legend": "A zöld vonal az utcai útvonal, a halvány vonal a rajz.",
        "search": "Település vagy rajz", "search_hint": "Például Szeged vagy macska", "go": "Keresés",
        "popular": "Itt van a legtöbb rajz", "by_shape": "Válogatás rajz szerint",
        "shape_title": "„{query}”: {finds} GPS-rajz", "none": "Nincs kész rajz erre: „{query}”",
        "none_lead": "Próbálj másik települést vagy rajzot, vagy írd le a saját ötletedet a tervezőben.",
        "shape_lead": "Minden településről a legjobban felismerhető változat.",
        "near_title": "{query}: GPS-rajzok a közelben", "near_away": "{km} km-re innen",
        "near_lead": "{query} területén még nincs saját rajz. Ezek vannak a legközelebb, az első {km} km-re, itt: {city}.",
        "distance_filter": "Táv", "shape_filter": "Rajz", "any": "Mind",
        "short": "6 km alatt", "medium": "6–10 km", "long": "10 km felett",
        "count": "{count} rajz", "show_more": "Mutass többet", "nothing": "Nincs ilyen rajz. Válassz másik távot vagy rajzot.",
        "script": {
            "working": "Az útvonal ellenőrzése a mai térképen. Akár fél percig is tarthat…",
            "done": "Kész a GPX: {km} km. Ha nem indult el a letöltés, nyomd meg újra a gombot.",
            "failed": "A mai utcatérképen nem jött ki elég jó útvonal. A tervezőben a közeli utcákkal is megpróbálhatod.",
            "busy": "Most sokan terveznek. Próbáld újra egy perc múlva.",
            "offline": "Nem válaszol a szerver. Ellenőrizd a kapcsolatot, és próbáld újra.",
            "copied": "A link a vágólapra került.", "copy": "Másold ki ezt a linket: {link}",
        },
    },
}

# The same colours, type and shapes as the app; see ``studio.css``.
_STYLE = """
:root{--back:#f3f1ea;--card:#fffef9;--tint:#eaf0eb;--band:#e3eddf;--ink:#20382f;--soft:#44574e;--line:#d7ddd3;--edge:#7f9285;--brand:#226047;--dark:#163f30;--accent:#bb4d2b}
*{box-sizing:border-box}
[hidden]{display:none!important}
body{margin:0;background:var(--back);color:var(--ink);font:1rem/1.55 Inter,ui-sans-serif,system-ui,-apple-system,"Segoe UI",sans-serif;-webkit-font-smoothing:antialiased}
.page{width:min(100% - 2rem,75.25rem);margin:0 auto}
a{color:var(--brand);text-underline-offset:.2em}
:focus-visible{outline:3px solid var(--accent);outline-offset:3px}
header{display:flex;flex-wrap:wrap;gap:.5rem 1rem;align-items:center;justify-content:space-between;min-height:4.25rem;padding-block:.4rem;border-bottom:1px solid var(--line)}
.brand{display:inline-flex;align-items:center;gap:.7rem;color:var(--ink);text-decoration:none}
.brand svg{width:2.9rem;height:2.9rem}
.brand strong{display:block;color:var(--brand);font:italic 700 1.75rem/1 Georgia,serif;letter-spacing:-.04em}
.brand small{display:block;margin-top:.25rem;font-size:.68rem;font-weight:750;letter-spacing:.08em;text-transform:uppercase}
nav{display:flex;gap:.15rem;padding:.25rem;border:1px solid var(--line);border-radius:.8rem;background:var(--card)}
nav a{display:inline-flex;flex:1 1 auto;align-items:center;justify-content:center;min-height:2.75rem;padding:.3rem 1.1rem;border-radius:.55rem;color:var(--soft);font-size:.8125rem;font-weight:650;line-height:1.2;text-align:center;text-decoration:none}
nav a:hover{color:var(--dark)}
nav a[aria-current]{background:var(--band);color:var(--dark);box-shadow:inset 0 -2px var(--brand)}
.band{margin:1rem 0 1.5rem;padding:clamp(1.25rem,3vw,2.25rem);border-radius:1.4rem;background:var(--band)}
h1,h2,h3{font-family:Georgia,"Times New Roman",serif;font-weight:400;text-wrap:balance}
h1{margin:0 0 .75rem;font-size:clamp(2.1rem,4vw,3.2rem);letter-spacing:-.045em;line-height:1.08}
h2{margin:2.5rem 0 .8rem;font-size:1.6rem;letter-spacing:-.03em;line-height:1.2}
h3{margin:1.6rem 0 .6rem;font-size:1.2rem;scroll-margin-top:1rem}
.lead{max-width:65ch;margin:0;color:var(--soft)}
.search{display:flex;gap:.5rem;max-width:36rem;margin:1.25rem 0 0}
.search label{flex:1;min-width:0}
.search span,.filters legend,.filters label.pick{font-size:.875rem;font-weight:650}
input[type=search],select{display:block;width:100%;min-height:3rem;margin-top:.35rem;padding:.5rem .9rem;border:1px solid var(--edge);border-radius:.6rem;background:#fff;color:inherit;font:inherit}
.button{display:inline-flex;align-items:center;justify-content:center;min-height:3rem;padding:.68rem 1.1rem;border:1px solid var(--brand);border-radius:.65rem;background:var(--brand);box-shadow:0 3px 0 var(--dark);color:#fff;font:inherit;font-size:.875rem;font-weight:740;text-align:center;text-decoration:none;cursor:pointer}
.button:hover{background:var(--dark)}
.button.quiet{border-color:var(--edge);background:var(--card);box-shadow:none;color:var(--ink)}
.button.quiet:hover{border-color:var(--brand);color:var(--dark)}
.button:disabled{opacity:.6;cursor:progress}
.search .button{align-self:flex-end}
.filters{display:flex;flex-wrap:wrap;gap:.8rem 1.6rem;align-items:flex-end;margin:1.25rem 0 0}
.filters fieldset{display:flex;flex-wrap:wrap;gap:.4rem;min-width:0;margin:0;padding:0;border:0}
.filters legend{padding:0 0 .35rem}
.filters .note{padding-bottom:.7rem}
.chip{position:relative;display:inline-flex}
.chip input{position:absolute;inset:0;margin:0;opacity:0;cursor:pointer}
.chip span,.chips a{display:inline-flex;align-items:center;min-height:2.75rem;padding:.2rem .8rem;white-space:nowrap;border:1px solid var(--line);border-radius:2rem;background:var(--card);color:var(--ink);font-size:.875rem;font-weight:400;text-decoration:none}
.chip input:checked+span{border-color:var(--brand);box-shadow:inset 0 0 0 1px var(--brand);color:var(--dark);font-weight:650}
.chip input:focus-visible+span{outline:3px solid var(--accent);outline-offset:2px}
.chips a:hover,.grid a:hover{border-color:var(--brand)}
.chips{display:flex;flex-wrap:wrap;gap:.4rem;margin:0;padding:0;list-style:none}
.letters a{justify-content:center;min-width:2.75rem}
.chips small{margin-left:.35rem;color:var(--soft)}
.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(9.5rem,1fr));gap:.6rem;margin:0;padding:0;list-style:none}
.grid li{content-visibility:auto;contain-intrinsic-size:auto 14rem}
.grid a{display:block;height:100%;padding:.6rem;border:1px solid var(--line);border-radius:1rem;background:var(--card);color:var(--ink);text-decoration:none;overflow-wrap:break-word;hyphens:auto}
.grid svg{margin-bottom:.5rem;border-radius:.45rem;background:var(--tint)}
.grid strong,.grid span{display:block;line-height:1.4}.grid strong{color:var(--dark);font-size:.95rem}
.grid span,.note{color:var(--soft);font-size:.8125rem}
.more{margin:1.2rem 0 0}
svg{display:block;width:100%;height:auto}
path{fill:none;stroke-linecap:round;stroke-linejoin:round}
.o{stroke:var(--accent);stroke-width:7;opacity:.22}.s{stroke:var(--dark);stroke-width:3}
.grid circle,.map circle{fill:var(--accent)}
.find{display:grid;gap:1.6rem;align-items:center}
.find figure{margin:0}.find figcaption{margin-top:.5rem}
.map{position:relative;overflow:hidden;aspect-ratio:1;border:1px solid var(--line);border-radius:1rem;background:#e9ece4}
.map img{position:absolute;width:40%;height:40%}
.map svg{position:absolute;inset:0}
.map .o{stroke:#fff;stroke-width:12;opacity:.75}.map .s{stroke:#17543b;stroke-width:6}
.map circle{stroke:#fff;stroke-width:3}
.actions{display:flex;flex-wrap:wrap;gap:.5rem}
.status{min-height:1.6em;margin:.8rem 0 0}
@media(min-width:48rem){.find{grid-template-columns:7fr 5fr;gap:3rem}}
@media(max-width:47.99rem){.actions .button{width:100%}}
@media(max-width:38rem){header{gap:.2rem}nav{width:100%;padding:.15rem}nav a{padding-inline:.4rem;font-size:.75rem}}
dl{display:grid;grid-template-columns:auto 1fr;gap:.3rem 1.2rem;margin:0 0 1.4rem}
dt{color:var(--soft)}dd{margin:0;font-weight:650}
ol{padding-left:1.3rem}
footer{display:flex;flex-wrap:wrap;gap:.2rem 1.4rem;margin-top:2.5rem;padding-block:.4rem;border-top:1px solid var(--line);font-size:.8125rem}
footer a{display:inline-flex;align-items:center;min-height:2.75rem}
@media print{.actions,.filters,.search,header,footer{display:none}}
"""
_BRAND: Final = (
    '<a class="brand" href="/" aria-label="Paceasso GPS Art Wizzard"><svg viewBox="0 0 48 48" aria-hidden="true">'
    '<rect x="2" y="2" width="44" height="44" rx="13" fill="#226047"/>'
    '<path d="M24 38L10 27L8 10L20 17L28 17L40 10L38 27L24 38ZM28 24L31 22L34 24M19 29L24 32L29 29" stroke="#f1f2ba" stroke-width="2.5"/>'
    '<circle cx="24" cy="38" r="2.5" fill="#f1f2ba"/><circle cx="17" cy="23" r="2" fill="#f1f2ba"/></svg>'
    '<span><strong>Paceasso</strong><small>GPS Art Wizzard</small></span></a>'
)


def _number(value: float, language: str) -> str:
    text = f"{value:g}"
    return text.replace(".", ",") if language == "hu" else text


def _label(find: dict, language: str) -> str:
    english = find["shape"].replace("_", " ")
    return ready_finds.HUNGARIAN_LABELS.get(find["shape"], english) if language == "hu" else english


def _city_name(name: str, language: str) -> str:
    return _HUNGARIAN_CITIES.get(name, name) if language == "hu" else name


def _capital(text: str) -> str:
    return text[:1].upper() + text[1:]


def _address(page: str, language: str) -> str:
    return page.replace("/drawings", f"/{_FOLDERS[language]}", 1)


def _fit(lines: list[list], width: float, height: float, padding: float) -> list[list[tuple[float, float]]]:
    """Latitude/longitude lines scaled into one box, north up."""
    shrink = math.cos(math.radians(lines[0][0][0]))
    flat = [[(lon * shrink, -lat) for lat, lon in line] for line in lines]
    xs, ys = zip(*(point for line in flat for point in line), strict=True)
    left, top = min(xs), min(ys)
    wide, high = max(xs) - left, max(ys) - top
    scale = min((width - 2 * padding) / wide, (height - 2 * padding) / high)
    dx, dy = (width - wide * scale) / 2, (height - high * scale) / 2
    return [[((x - left) * scale + dx, (y - top) * scale + dy) for x, y in line] for line in flat]


def _lines(find: dict) -> list[list]:
    return [prepared_outline(find), find["street_preview"]]


def _svg(find: dict, label: str) -> str:
    outline, streets = _fit(_lines(find), 200, 200, 14)
    paths = "".join(
        f'<path class="{name}" d="M{" ".join(f"{x:.1f} {y:.1f}" for x, y in line)}"/>'
        for name, line in (("o", outline), ("s", streets))
    )
    x, y = streets[0]
    return (
        f'<svg viewBox="0 0 200 200" role="img" aria-label="{escape(label)}">{paths}'
        f'<circle cx="{x:.1f}" cy="{y:.1f}" r="5"/></svg>'
    )


def _map(find: dict, label: str) -> str:
    """The line on the OpenStreetMap picture tiles around it, 2.5 tiles wide."""
    def world(point: tuple[float, float]) -> tuple[float, float]:
        lat, lon = point
        return (lon + 180) / 360, (1 - math.asinh(math.tan(math.radians(lat))) / math.pi) / 2

    lines = [[world(point) for point in line] for line in _lines(find)]
    xs, ys = zip(*(point for line in lines for point in line), strict=True)
    tiles_wide = 2.5
    zoom = min(17, math.floor(math.log2(tiles_wide * 0.9 / max(max(xs) - min(xs), max(ys) - min(ys)))))
    count = 2**zoom
    left, top = ((min(axis) + max(axis)) / 2 * count - tiles_wide / 2 for axis in (xs, ys))
    pictures = "".join(
        f'<img src="https://tile.openstreetmap.org/{zoom}/{x}/{y}.png" alt="" style="left:{(x - left) * 40:.2f}%;top:{(y - top) * 40:.2f}%">'
        for x in range(math.floor(left), math.ceil(left + tiles_wide)) for y in range(math.floor(top), math.ceil(top + tiles_wide))
    )
    outline, streets = ([((x * count - left) * 256, (y * count - top) * 256) for x, y in line] for line in lines)
    paths = "".join(
        f'<path class="{name}" d="M{" ".join(f"{x:.1f} {y:.1f}" for x, y in line)}"/>'
        for name, line in (("o", outline), ("s", streets))
    )
    x, y = streets[0]
    return (
        f'<div class="map">{pictures}<svg viewBox="0 0 640 640" role="img" aria-label="{escape(label)}">{paths}'
        f'<circle cx="{x:.1f}" cy="{y:.1f}" r="10"/></svg></div>'
    )


def _where(find: dict, center: geo.LatLon, language: str) -> str:
    text = _TEXT[language]
    middle = (find["placement"]["center_lat"], find["placement"]["center_lon"])
    away = geo.haversine(*center, *middle) / 1000
    if away < 0.5:
        return text["central"]
    east = (middle[1] - center[1]) * math.cos(math.radians(center[0]))
    direction = text["directions"][round(math.atan2(east, middle[0] - center[0]) / (math.pi / 4)) % 8]
    return text["away"].format(km=_number(round(away, 1), language), direction=direction)


def planner_link(find: dict, city: str) -> str:
    """The planner address that ``parseFindLink`` in ``streetFinds.js`` reads."""
    placement = find["placement"]
    steps, previous = [], (0, 0)
    for point in placement["street_guides"]:
        current = (round(point[0] * 1e5), round(point[1] * 1e5))
        steps.append(".".join(np.base_repr(now - before, 36).lower() for now, before in zip(current, previous, strict=True)))
        previous = current
    return "/?" + urlencode({
        "drawing": find["shape"],
        "at": f"{placement['center_lat']},{placement['center_lon']}",
        "size": placement["scale_m"],
        "turn": placement["rotation_deg"],
        "km": find["distance_km"],
        "sport": find["sport"],
        "place": city,
        "streets": "_".join(steps),
    })


def _request(find: dict, city: str) -> dict:
    """What the planner sends to ``/generate`` for this drawing; see ``findRequest`` in ``streetFinds.js``."""
    label, activity = find["shape"].replace("_", " "), "cycling" if find["sport"] == "bike" else "running"
    return {
        "prompt": f"{label} in {city}, {activity}, about {find['distance_km']} km",
        "map_placement": find["placement"],
        "intent_override": {"shape": find["shape"], "city": city, "sport": find["sport"], "distance_km": find["distance_km"]},
    }


def _document(
    language: str, page: str, title: str, lead: str, body: str, *, image: str | None = None, status: int = 200,
    query: str | None = None,
) -> HTMLResponse:
    text = _TEXT[language]
    # The app speaks English; the Hungarian pages stay for those who arrive from a search.
    english = '<a href="/drawings" hreflang="en" lang="en">In English</a>' if language == "hu" else ""
    title, lead = escape(title), escape(lead)
    preview = (
        f'<meta property="og:image" content="{_SITE}{image}">'
        f'<meta property="og:image:width" content="{_IMAGE_SIZE[0]}"><meta property="og:image:height" content="{_IMAGE_SIZE[1]}">'
        '<meta name="twitter:card" content="summary_large_image">'
        if image else ""
    )
    alternates = "".join(
        f'<link rel="alternate" hreflang="{code}" href="{_SITE}{_address(page, code)}">' for code in _FOLDERS
    )
    found = (
        f'<link rel="canonical" href="{_SITE}{_address(page, language)}">{alternates}'
        if status == 200 and query is None else '<meta name="robots" content="noindex">'
    )
    return HTMLResponse(
        f'<!doctype html><html lang="{language}"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        f'<title>{title} | Paceasso</title><meta name="description" content="{lead}">{found}'
        '<meta property="og:type" content="website"><meta property="og:site_name" content="Paceasso">'
        f'<meta property="og:title" content="{title}"><meta property="og:description" content="{lead}">'
        f'<meta property="og:url" content="{_SITE}{_address(page, language)}">{preview}'
        f'<link rel="icon" href="/favicon.svg" type="image/svg+xml"><style>{_STYLE}</style><script src="/ready-routes.js" defer></script></head>'
        f'<body><div class="page"><header>{_BRAND}<nav aria-label="{text["menu"]}"><a href="/#route-designer">{text["own"]}</a>'
        f'<a href="/#gallery">{text["gallery"]}</a><a href="/{_FOLDERS[language]}" aria-current="{"page" if page == "/drawings" and query is None else "true"}">{text["ready"]}</a></nav></header>'
        f'<main>{body}</main><footer>{english}'
        '<a href="https://www.openstreetmap.org/copyright">© OpenStreetMap contributors</a></footer></div></body></html>',
        status_code=status,
        headers={"Cache-Control": "public, max-age=3600" if status == 200 else "no-store"},
    )


def _search_form(language: str, query: str = "") -> str:
    text = _TEXT[language]
    names = sorted({_city_name(name, language) for name, _ in ready_finds.slugs().values()})
    return (
        f'<form class="search" action="/{_FOLDERS[language]}" role="search"><label><span>{text["search"]}</span>'
        f'<input type="search" name="q" list="places" maxlength="60" required value="{escape(query)}" placeholder="{text["search_hint"]}"></label>'
        f'<button class="button">{text["go"]}</button>'
        f'<datalist id="places">{"".join(f"<option>{escape(name)}</option>" for name in names)}</datalist></form>'
    )


def _filters(finds: list[dict], language: str) -> str:
    """Hidden until ``ready-routes.js`` can make it work."""
    text = _TEXT[language]
    labels = sorted((_capital(label), shape) for shape, label in {find["shape"]: _label(find, language) for find in finds}.items())
    chips = "".join(
        f'<label class="chip"><input type="radio" name="km" value="{value}"{" checked" if not value else ""}><span>{text[name]}</span></label>'
        for value, name in (("", "any"), ("0-6", "short"), ("6-10", "medium"), ("10-99", "long"))
    )
    options = "".join(f'<option value="{shape}">{escape(label)}</option>' for label, shape in labels)
    return (
        f'<form class="filters" hidden data-count="{text["count"]}" data-nothing="{text["nothing"]}">'
        f'<fieldset><legend>{text["distance_filter"]}</legend>{chips}</fieldset>'
        f'<label class="pick">{text["shape_filter"]}<select name="shape"><option value="">{text["any"]}</option>{options}</select></label>'
        '<span class="note" role="status"></span></form>'
    )


def _cards(finds: list[dict], language: str) -> str:
    items = []
    for find in finds:
        label = _capital(_label(find, language))
        if "city" in find:
            label = f'{label}, {_city_name(find["city"], language)}'
        items.append(
            f'<li data-km="{find["distance_km"]}" data-shape="{find["shape"]}"><a href="{_address(find["page"], language)}">{_svg(find, label)}<strong>{escape(label)}</strong>'
            f'<span>{_number(find["distance_km"], language)} km {_TEXT[language][find["sport"]]}</span>'
            + (f'<span>{_TEXT[language]["near_away"].format(km=_number(find["away_km"], language))}</span>' if "away_km" in find else "")
            + "</a></li>"
        )
    return f'<ul class="grid">{"".join(items)}</ul>'


def _chips(links: list[tuple[str, str, int]]) -> str:
    return '<ul class="chips">' + "".join(
        f'<li><a href="{escape(address)}">{escape(label)}<small>{count}</small></a></li>' for address, label, count in links
    ) + "</ul>"


def _city_links(language: str, slugs: list[str]) -> str:
    known = ready_finds.slugs()
    return _chips([(f"/{_FOLDERS[language]}/{slug}", _city_name(known[slug][0], language), known[slug][1]) for slug in slugs])


def _popular(language: str) -> str:
    known = ready_finds.slugs()
    return _city_links(language, sorted(known, key=lambda slug: -known[slug][1])[:12])


def _places_by_letter(language: str) -> str:
    """More than a thousand names are only usable in alphabetical groups."""
    groups: dict[str, list[str]] = {}
    names = {slug: ready_finds.plain(_city_name(name, language)) for slug, (name, _) in ready_finds.slugs().items()}
    for slug in sorted(names, key=names.__getitem__):
        groups.setdefault(names[slug][:1].upper(), []).append(slug)
    return (
        '<ul class="chips letters">' + "".join(f'<li><a href="#{letter}">{letter}</a></li>' for letter in groups) + "</ul>"
        + "".join(f'<h3 id="{letter}">{letter}</h3>{_city_links(language, slugs)}' for letter, slugs in groups.items())
    )


def _shape_links(language: str) -> str:
    rows = [(_capital(_label({"shape": shape}, language)), count) for shape, count in ready_finds.shapes().items()]
    return _chips([
        (f"/{_FOLDERS[language]}?{urlencode({'q': label})}", label, count)
        for label, count in sorted(rows, key=lambda row: ready_finds.plain(row[0]))
    ])


def _all_cities(language: str, status: int = 200) -> HTMLResponse:
    text = _TEXT[language]
    counts = [finds for _, finds in ready_finds.slugs().values()]
    lead = text["all_lead"].format(finds=sum(counts), cities=len(counts))
    featured = ready_finds.featured()
    body = (
        f'<section class="band"><h1>{text["all_heading"]}</h1><p class="lead">{text["missing"] if status == 404 else lead}</p>'
        f'{_search_form(language)}</section>{_cards(featured, language)}'
        f'<h2>{text["popular"]}</h2>{_popular(language)}'
        f'<h2>{text["by_shape"]}</h2>{_shape_links(language)}'
        f'<h2>{text["all"]}</h2>{_places_by_letter(language)}'
    )
    return _document(
        language, "/drawings", text["all_title"], lead, body,
        image=f'{featured[0]["page"]}.png' if featured else None, status=status,
    )


def _near(language: str, name: str, center: geo.LatLon) -> HTMLResponse:
    """A settlement without its own drawings still gets the closest ones."""
    text, finds = _TEXT[language], ready_finds.closest(center, 12)
    first = {"query": name, "km": _number(finds[0]["away_km"], language), "city": _city_name(finds[0]["city"], language)}
    title, lead = text["near_title"].format(**first), text["near_lead"].format(**first)
    body = (
        f'<section class="band"><h1>{escape(title)}</h1><p class="lead">{escape(lead)}</p>{_search_form(language, name)}</section>{_cards(finds, language)}'
        f'<h2>{text["by_shape"]}</h2>{_shape_links(language)}<h2>{text["popular"]}</h2>{_popular(language)}'
    )
    return _document(language, "/drawings", title, lead, body, query=name)


def _search(language: str, query: str) -> Response:
    """A place opens its page; anything else is looked up among the drawings' names in both languages."""
    text, wanted = _TEXT[language], ready_finds.plain(query)
    places = {
        slug for slug, (name, _) in ready_finds.slugs().items()
        if wanted in {slug, ready_finds.plain(name), ready_finds.plain(_city_name(name, "hu"))}
    }
    if places:
        return RedirectResponse(f"/{_FOLDERS[language]}/{places.pop()}", status_code=303)
    names = {shape: [ready_finds.plain(_label({"shape": shape}, code)) for code in _FOLDERS] for shape in ready_finds.shapes()}
    matching = {shape for shape, labels in names.items() if wanted in labels}
    settlement = None if matching else ready_finds.settlement(query)
    if settlement:
        return _near(language, *settlement)
    matching = matching or {
        shape for shape, labels in names.items()
        if len(wanted) > 2 and any(part.startswith(wanted) for label in labels for part in label.replace("-", " ").split())
    }
    finds = ready_finds.of_shapes(matching, _SHOWN_OF_SHAPE)
    title = (text["shape_title"] if finds else text["none"]).format(query=query, finds=len(finds))
    lead = text["shape_lead" if finds else "none_lead"]
    body = (
        f'<section class="band"><h1>{escape(title)}</h1><p class="lead">{lead}</p>{_search_form(language, query)}</section>'
        f'{_cards(finds or ready_finds.featured(), language)}'
        f'<h2>{text["by_shape"]}</h2>{_shape_links(language)}<h2>{text["popular"]}</h2>{_popular(language)}'
    )
    return _document(language, "/drawings", title, lead, body, query=query)


@lru_cache(maxsize=4)
def _city_cards(language: str, slug: str) -> str:
    """Drawing the hundreds of small pictures of a large city takes seconds on the small server."""
    data = ready_finds.city(slug)
    return _cards(data["finds"], language) if data else ""


def _one_city(language: str, slug: str, status: int = 200) -> HTMLResponse:
    data = ready_finds.city(slug)
    if data is None:
        return _all_cities(language, 404)
    text, finds = _TEXT[language], data["finds"]
    name = _city_name(data["city"], language)
    lengths = [find["distance_km"] for find in finds]
    values = {
        "city": name, "finds": len(finds),
        "shortest": _number(min(lengths), language), "longest": _number(max(lengths), language),
    }
    one = "_one" if len(finds) == 1 else ""
    lead = text[f"city_lead{one}"].format(**values)
    body = (
        f'<section class="band"><h1>{escape(text[f"city_heading{one}"].format(**values))}</h1>'
        f'<p class="lead">{escape(text["missing"] if status == 404 else lead)}</p>{"" if one else _filters(finds, language)}</section>{_city_cards(language, slug)}'
        f'<p class="more"><button class="button quiet" type="button" data-more hidden>{text["show_more"]}</button></p>'
        f'<h2>{text["others"]}</h2>{_city_links(language, ready_finds.around(slug, 12))}'
    )
    return _document(
        language, f"/drawings/{slug}", text[f"city_title{one}"].format(**values), lead, body,
        image=f'{finds[0]["page"]}.png', status=status,
    )


def _find(slug: str, drawing: str) -> tuple[dict, dict] | None:
    data = ready_finds.city(slug)
    page = f"/drawings/{slug}/{drawing}"
    find = next((find for find in data["finds"] if find["page"] == page), None) if data else None
    return (data, find) if data and find else None


def _one_drawing(language: str, slug: str, drawing: str) -> HTMLResponse:
    found = _find(slug, drawing)
    if found is None:
        return _one_city(language, slug, 404)
    data, find = found
    text = _TEXT[language]
    label, name = _label(find, language), _city_name(data["city"], language)
    where = _where(find, data["center"], language)
    values = {
        "label": label, "city": name, "km": _number(find["distance_km"], language),
        "sport": text[find["sport"]], "where": where,
    }
    title = _capital(text["find_title"].format(**values))
    lead = text["find_lead"].format(**values)
    others = [other for other in data["finds"] if other is not find]
    start = find["street_preview"][0]
    body = (
        f'<div class="band find"><figure>{_map(find, _capital(label))}<figcaption class="note">{text["legend"]} © OpenStreetMap</figcaption></figure>'
        f'<div><h1>{escape(_capital(label))}, {escape(name)}</h1>'
        f'<dl><dt>{text["distance"]}</dt><dd>{values["km"]} km {values["sport"]}</dd><dt>{text["place"]}</dt><dd>{escape(_capital(where))}<br>'
        f'<a href="https://www.openstreetmap.org/?mlat={start[0]}&amp;mlon={start[1]}#map=17/{start[0]}/{start[1]}" rel="noopener" target="_blank">{text["start"]}</a></dd>'
        f'<dt>{text["likeness"]}</dt><dd>{round(find["likeness"] * 100)}%</dd></dl>'
        f'<div class="actions" data-text="{escape(json.dumps(text["script"], ensure_ascii=False))}">'
        f'<button class="button" type="button" data-gpx="{escape(json.dumps(_request(find, data["city"]), ensure_ascii=False))}" hidden>{text["gpx"]}</button>'
        f'<button class="button quiet" type="button" data-share hidden>{text["share"]}</button>'
        f'<a class="button quiet" rel="nofollow" href="{escape(planner_link(find, data["city"]))}">{text["create"]}</a>'
        '</div><p class="status" role="status"></p></div></div>'
        f'<h2>{text["how"]}</h2><ol>{"".join(f"<li>{step}</li>" for step in text["steps"])}</ol>'
        f'<p class="note">{text["safety"]}</p>'
    )
    if others:
        body += f'<h2>{escape(text["more"].format(city=name))}</h2>{_cards(others[:8], language)}'
    body += f'<h2>{text["others"]}</h2>{_city_links(language, ready_finds.around(slug, 12))}'
    return _document(language, find["page"], title, lead, body, image=f'{find["page"]}.png')


@lru_cache(maxsize=32)
def _image(slug: str, drawing: str) -> bytes | None:
    found = _find(slug, drawing)
    if found is None:
        return None
    width, height = _IMAGE_SIZE
    outline, streets = _fit(_lines(found[1]), width * 2, height * 2, 110)
    with _image_slot:
        canvas = Image.new("RGB", (width * 2, height * 2), "#f3f1ea")
        pen = ImageDraw.Draw(canvas)
        pen.line(outline, fill="#c3cec0", width=12, joint="curve")
        pen.line(streets, fill="#226047", width=26, joint="curve")
        x, y = streets[0]
        pen.ellipse((x - 26, y - 26, x + 26, y + 26), fill="#bb4d2b", outline="#fffef9", width=7)
        file = io.BytesIO()
        canvas.reduce(2).quantize(32).save(file, "PNG", optimize=True)
    return file.getvalue()


@router.get("/drawings/{slug}/{drawing}.png")
def drawing_image(slug: str, drawing: str) -> Response:
    image = _image(slug, drawing)
    if image is None:
        return Response(status_code=404)
    return Response(image, media_type="image/png", headers={"Cache-Control": "public, max-age=86400"})


@router.get("/drawings", response_model=None)
def drawings(q: str = "") -> Response:
    return _search("en", q.strip()[:60]) if q.strip() else _all_cities("en")


@router.get("/drawings/{slug}")
def city_drawings(slug: str) -> HTMLResponse:
    return _one_city("en", slug)


@router.get("/drawings/{slug}/{drawing}")
def one_drawing(slug: str, drawing: str) -> HTMLResponse:
    return _one_drawing("en", slug, drawing)


@router.get("/rajzok", response_model=None)
def drawings_hu(q: str = "") -> Response:
    return _search("hu", q.strip()[:60]) if q.strip() else _all_cities("hu")


@router.get("/rajzok/{slug}")
def city_drawings_hu(slug: str) -> HTMLResponse:
    return _one_city("hu", slug)


@router.get("/rajzok/{slug}/{drawing}")
def one_drawing_hu(slug: str, drawing: str) -> HTMLResponse:
    return _one_drawing("hu", slug, drawing)


@lru_cache(maxsize=1)
def _addresses() -> str:
    pages = ["/drawings"]
    for slug in ready_finds.slugs():
        data = ready_finds.city(slug)
        if data:
            pages += [f"/drawings/{slug}", *(find["page"] for find in data["finds"])]
    addresses = ["/", *(_address(page, language) for language in _FOLDERS for page in pages)]
    return "".join(f"<url><loc>{_SITE}{address}</loc></url>" for address in addresses)


@router.get("/sitemap.xml")
def sitemap() -> Response:
    return Response(
        '<?xml version="1.0" encoding="UTF-8"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
        f"{_addresses()}</urlset>",
        media_type="application/xml", headers={"Cache-Control": "public, max-age=86400"},
    )
