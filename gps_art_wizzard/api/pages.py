"""Public pages of the prepared drawings, readable without JavaScript.

Search engines and chat previews never see what the planner loads later, so
every prepared city and drawing has a small page in English and Hungarian.
"""

from __future__ import annotations

import io
import math
import threading
from functools import lru_cache
from html import escape
from typing import Any, Final
from urllib.parse import urlencode

import numpy as np
from fastapi import APIRouter, Response
from fastapi.responses import HTMLResponse
from PIL import Image, ImageDraw

from ..tools import geo, ready_finds
from .niche import prepared_outline

router = APIRouter(include_in_schema=False)

_SITE = "https://paceasso.site"
_FOLDERS: Final = {"en": "drawings", "hu": "rajzok"}
_IMAGE_SIZE = (1200, 630)
# Drawing needs a 9 MB canvas, and a crawler may ask for many images at once.
_image_slot = threading.Lock()

_HUNGARIAN_CITIES: Final = {"Milan": "Milánó", "Turin": "Torinó"}
HUNGARIAN_LABELS: Final[dict[str, str]] = {
    "acorn": "makk", "airplane": "repülőgép", "anchor": "horgony", "apple": "alma", "arrow": "nyíl",
    "bat": "denevér", "bear": "medve", "bell": "harang", "bottle": "palack", "bow_tie": "csokornyakkendő",
    "butterfly": "pillangó", "cactus": "kaktusz", "camel": "teve", "candle": "gyertya", "car": "autó",
    "castle": "vár", "cat": "macska", "chess_pawn": "sakkgyalog", "christmas_stocking": "karácsonyi zokni",
    "cowboy_boot": "cowboycsizma", "crown": "korona", "dachshund": "tacskó", "dinosaur": "dinoszaurusz",
    "dog": "kutya", "duck": "kacsa", "elephant": "elefánt", "fish": "hal", "flame": "láng",
    "flamingo": "flamingó", "flower": "virág", "ghost": "szellem", "gingerbread_man": "mézeskalács ember",
    "giraffe": "zsiráf", "glasses": "szemüveg", "guitar": "gitár", "hammer": "kalapács", "heart": "szív",
    "high_heel": "magas sarkú cipő", "horseshoe": "patkó", "hourglass": "homokóra", "house": "ház",
    "ice_cream": "fagylalt", "kangaroo": "kenguru", "key": "kulcs", "kite": "papírsárkány",
    "lighthouse": "világítótorony", "lightning": "villám", "llama": "láma", "moon": "hold", "mountain": "hegy",
    "mushroom": "gomba", "note": "hangjegy", "octopus": "polip", "paprika": "paprika",
    "peace_hand": "békejel kézzel", "penguin": "pingvin", "pine_tree": "fenyőfa", "rabbit": "nyúl",
    "reindeer": "rénszarvas", "robot": "robot", "rocket": "rakéta", "rooster": "kakas",
    "rubber_duck": "gumikacsa", "sailboat": "vitorlás", "saxophone": "szaxofon", "seahorse": "csikóhal",
    "shark": "cápa", "snail": "csiga", "snake": "kígyó", "snowman": "hóember", "speech_bubble": "szövegbuborék",
    "star": "csillag", "stegosaurus": "stegosaurus", "submarine": "tengeralattjáró", "swan": "hattyú",
    "sword": "kard", "teapot": "teáskanna", "tent": "sátor", "tree": "fa", "trophy": "serleg",
    "tulip": "tulipán", "turtle": "teknős", "umbrella": "esernyő", "whale": "bálna", "windmill": "szélmalom",
    "wine_glass": "borospohár", "witch_hat": "boszorkánykalap",
}

_TEXT: Final[dict[str, dict[str, Any]]] = {
    "en": {
        "directions": ("north", "north-east", "east", "south-east", "south", "south-west", "west", "north-west"),
        "away": "{km} km {direction} of the centre",
        "central": "in the centre",
        "run": "run", "bike": "ride",
        "all_title": "GPS art routes by city: free GPX",
        "all_heading": "GPS art routes, ready to run",
        "all_lead": "{finds} drawings in {cities} cities. Each one follows connected streets, and an AI recognised it from the line alone. Free, without an account.",
        "city_title": "{city}: {finds} GPS art routes, free GPX",
        "city_heading": "GPS art routes in {city}",
        "city_lead": "{finds} drawings that the streets of {city} already hold, from {shortest} to {longest} km. Choose one to see its line and download the route.",
        "find_title": "{label} GPS art in {city}, {km} km {sport}",
        "find_lead": "A {km} km {sport} that draws this on the map: {label}. It lies {where}.",
        "distance": "Distance", "place": "Place", "likeness": "Likeness to the drawing",
        "create": "Create this route and get the GPX",
        "steps": (
            "Press the button. The planner checks the route again on today's street map.",
            "Download the GPX for your watch, or follow the line on your phone.",
            "Start recording at the red dot and follow the line to the end.",
        ),
        "how": "How to draw it",
        "safety": "Automatic checks do not see traffic, roadworks, or closed gates. Look at the route before you set out.",
        "more": "More drawings in {city}", "others": "Other cities", "all": "All cities",
        "own": "Draw something else", "missing": "That page no longer exists. These drawings are ready now.",
        "switch": "Magyarul", "legend": "The green line is the street route. The pale line is the drawing.",
    },
    "hu": {
        "directions": ("északra", "északkeletre", "keletre", "délkeletre", "délre", "délnyugatra", "nyugatra", "északnyugatra"),
        "away": "{km} km-re {direction} a központtól",
        "central": "a központban",
        "run": "futás", "bike": "kerékpározás",
        "all_title": "GPS-rajzok városonként, ingyenes GPX-szel",
        "all_heading": "Kész GPS-rajzok futáshoz",
        "all_lead": "{finds} rajz {cities} városban. Mindegyik összefüggő utcákon halad, és egy AI a puszta vonalból felismerte. Ingyenes, fiók nélkül.",
        "city_title": "{city}: {finds} kész GPS-rajz, ingyenes GPX",
        "city_heading": "{city}: kész GPS-rajzok",
        "city_lead": "{finds} rajz, amelyet a város utcái kiadnak, {shortest} és {longest} km között. Válassz egyet, nézd meg a vonalát, és töltsd le az útvonalat.",
        "find_title": "{label}: GPS-rajz, {city}, {km} km {sport}",
        "find_lead": "{km} km {sport}, amely ezt rajzolja a térképre: {label}. Helye: {where}.",
        "distance": "Táv", "place": "Hely", "likeness": "Hasonlóság a rajzhoz",
        "create": "Útvonal elkészítése és GPX",
        "steps": (
            "Nyomd meg a gombot. A tervező (angol nyelvű) a mai utcatérképen újra ellenőrzi az útvonalat.",
            "Töltsd le a GPX-et az órádra, vagy kövesd a vonalat a telefonodon.",
            "A piros pontnál indítsd el a rögzítést, és menj végig a vonalon.",
        ),
        "how": "Így rajzold le",
        "safety": "Az automatikus ellenőrzés nem látja a forgalmat, az útépítést és a zárt kapukat. Indulás előtt nézd át az útvonalat.",
        "more": "További rajzok: {city}", "others": "Más városok", "all": "Minden város",
        "own": "Mást rajzolnék", "missing": "Ez az oldal már nem létezik. Ezek a rajzok most is elérhetők.",
        "switch": "In English", "legend": "A zöld vonal az utcai útvonal, a halvány vonal a rajz.",
    },
}

_STYLE = """
body{margin:0;background:#f3f1ea;color:#20382f;font:1.05rem/1.6 ui-sans-serif,system-ui,sans-serif}
.page{width:min(100% - 2rem,64rem);margin:0 auto;padding:1.2rem 0 3rem}
header,footer{display:flex;flex-wrap:wrap;gap:.4rem 1.4rem;align-items:center}
header{margin-bottom:2rem;padding-bottom:.8rem;border-bottom:1px solid #7f9285}
a{color:#226047;text-underline-offset:.2em}
header a,footer a,.cities a{display:inline-flex;align-items:center;min-height:2.75rem}
.brand{margin-right:auto;font:italic 700 1.8rem Georgia,serif;text-decoration:none}
h1{margin:0 0 .6rem;font:400 clamp(1.9rem,6vw,3rem)/1.15 Georgia,serif}
h2{margin:2.5rem 0 .8rem;font:400 1.5rem Georgia,serif}
.lead{max-width:44rem;margin:0 0 1.6rem}
.grid,.cities{display:grid;gap:1rem;padding:0;margin:0;list-style:none}
.grid{grid-template-columns:repeat(auto-fill,minmax(9.5rem,1fr))}
.cities{grid-template-columns:repeat(auto-fill,minmax(13rem,1fr));gap:0 1rem}
.grid a{display:block;height:100%;box-sizing:border-box;padding:.8rem;border:1px solid #d7ddd3;border-radius:1rem;background:#fffef9;text-decoration:none}
.grid a:hover{border-color:#226047}
.grid strong,.grid span{display:block}
.grid span,.note{color:#53645a;font-size:.9rem}
svg{display:block;width:100%;height:auto}
path{fill:none;stroke-linecap:round;stroke-linejoin:round}
.o{stroke:#c3cec0;stroke-width:3}.s{stroke:#226047;stroke-width:5}
circle{fill:#bb4d2b}
.find .s{stroke-width:3.5}.find .o{stroke-width:2}
.find{display:grid;gap:2rem;align-items:center}
.find figure{margin:0;padding:1rem;border:1px solid #d7ddd3;border-radius:1.4rem;background:#fffef9}
@media(min-width:48rem){.find{grid-template-columns:1.1fr 1fr}}
dl{display:grid;grid-template-columns:auto 1fr;gap:.3rem 1.2rem;margin:0 0 1.6rem}
dt{color:#53645a}dd{margin:0;font-weight:650}
.button{display:inline-block;padding:.85rem 1.3rem;border-radius:.6rem;background:#226047;color:#fff;font-weight:650;text-decoration:none}
footer{margin-top:3rem;padding-top:.8rem;border-top:1px solid #d7ddd3}
"""


def _number(value: float, language: str) -> str:
    text = f"{value:g}"
    return text.replace(".", ",") if language == "hu" else text


def _label(find: dict, language: str) -> str:
    english = find["shape"].replace("_", " ")
    return HUNGARIAN_LABELS.get(find["shape"], english) if language == "hu" else english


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


def _document(
    language: str, page: str, title: str, lead: str, body: str, *, image: str | None = None, status: int = 200,
) -> HTMLResponse:
    text = _TEXT[language]
    other = "hu" if language == "en" else "en"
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
        if status == 200 else '<meta name="robots" content="noindex">'
    )
    return HTMLResponse(
        f'<!doctype html><html lang="{language}"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        f'<title>{title} | Paceasso</title><meta name="description" content="{lead}">{found}'
        '<meta property="og:type" content="website"><meta property="og:site_name" content="Paceasso">'
        f'<meta property="og:title" content="{title}"><meta property="og:description" content="{lead}">'
        f'<meta property="og:url" content="{_SITE}{_address(page, language)}">{preview}'
        f'<link rel="icon" href="/favicon.svg" type="image/svg+xml"><style>{_STYLE}</style></head>'
        '<body><div class="page"><header><a class="brand" href="/">Paceasso</a>'
        f'<a href="/{_FOLDERS[language]}">{text["all"]}</a>'
        f'<a href="{_address(page, other)}" hreflang="{other}" lang="{other}">{text["switch"]}</a></header>'
        f'<main>{body}</main><footer><a href="/">{text["own"]}</a>'
        '<a href="https://www.openstreetmap.org/copyright">© OpenStreetMap contributors</a></footer></div></body></html>',
        status_code=status,
        headers={"Cache-Control": "public, max-age=3600" if status == 200 else "no-store"},
    )


def _cards(finds: list[dict], language: str) -> str:
    items = []
    for find in finds:
        label = _capital(_label(find, language))
        if "city" in find:
            label = f'{label}, {_city_name(find["city"], language)}'
        items.append(
            f'<li><a href="{_address(find["page"], language)}">{_svg(find, label)}<strong>{escape(label)}</strong>'
            f'<span>{_number(find["distance_km"], language)} km {_TEXT[language][find["sport"]]}</span></a></li>'
        )
    return f'<ul class="grid">{"".join(items)}</ul>'


def _city_links(language: str, skip: str | None = None) -> str:
    cities = sorted(ready_finds.slugs().items(), key=lambda item: item[1][1], reverse=True)
    return '<ul class="cities">' + "".join(
        f'<li><a href="/{_FOLDERS[language]}/{slug}">{escape(_city_name(name, language))} ({finds})</a></li>'
        for slug, (name, finds) in cities if slug != skip
    ) + "</ul>"


def _all_cities(language: str, status: int = 200) -> HTMLResponse:
    text = _TEXT[language]
    counts = [finds for _, finds in ready_finds.slugs().values()]
    lead = text["all_lead"].format(finds=sum(counts), cities=len(counts))
    featured = ready_finds.featured()
    body = (
        f'<h1>{text["all_heading"]}</h1><p class="lead">{text["missing"] if status == 404 else lead}</p>'
        f'{_cards(featured, language)}<h2>{text["all"]}</h2>{_city_links(language)}'
    )
    return _document(
        language, "/drawings", text["all_title"], lead, body,
        image=f'{featured[0]["page"]}.png' if featured else None, status=status,
    )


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
    lead = text["city_lead"].format(**values)
    body = (
        f'<h1>{escape(text["city_heading"].format(**values))}</h1>'
        f'<p class="lead">{escape(text["missing"] if status == 404 else lead)}</p>{_cards(finds, language)}'
        f'<h2>{text["others"]}</h2>{_city_links(language, slug)}'
    )
    return _document(
        language, f"/drawings/{slug}", text["city_title"].format(**values), lead, body,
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
    body = (
        f'<div class="find"><figure>{_svg(find, _capital(label))}<figcaption class="note">{text["legend"]}</figcaption></figure>'
        f'<div><h1>{escape(_capital(label))}, {escape(name)}</h1><p class="lead">{escape(lead)}</p>'
        f'<dl><dt>{text["distance"]}</dt><dd>{values["km"]} km</dd><dt>{text["place"]}</dt><dd>{escape(where)}</dd>'
        f'<dt>{text["likeness"]}</dt><dd>{round(find["likeness"] * 100)}%</dd></dl>'
        f'<a class="button" href="{escape(planner_link(find, data["city"]))}">{text["create"]}</a></div></div>'
        f'<h2>{text["how"]}</h2><ol>{"".join(f"<li>{step}</li>" for step in text["steps"])}</ol>'
        f'<p class="note">{text["safety"]}</p>'
    )
    if others:
        body += f'<h2>{escape(text["more"].format(city=name))}</h2>{_cards(others[:8], language)}'
    body += f'<h2>{text["others"]}</h2>{_city_links(language, slug)}'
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


@router.get("/drawings")
def drawings() -> HTMLResponse:
    return _all_cities("en")


@router.get("/drawings/{slug}")
def city_drawings(slug: str) -> HTMLResponse:
    return _one_city("en", slug)


@router.get("/drawings/{slug}/{drawing}")
def one_drawing(slug: str, drawing: str) -> HTMLResponse:
    return _one_drawing("en", slug, drawing)


@router.get("/rajzok")
def drawings_hu() -> HTMLResponse:
    return _all_cities("hu")


@router.get("/rajzok/{slug}")
def city_drawings_hu(slug: str) -> HTMLResponse:
    return _one_city("hu", slug)


@router.get("/rajzok/{slug}/{drawing}")
def one_drawing_hu(slug: str, drawing: str) -> HTMLResponse:
    return _one_drawing("hu", slug, drawing)


@router.get("/sitemap.xml")
def sitemap() -> Response:
    pages = ["/drawings"]
    for slug in ready_finds.slugs():
        data = ready_finds.city(slug)
        if data:
            pages += [f"/drawings/{slug}", *(find["page"] for find in data["finds"])]
    addresses = ["/", *(_address(page, language) for language in _FOLDERS for page in pages)]
    body = "".join(f"<url><loc>{_SITE}{address}</loc></url>" for address in addresses)
    return Response(
        f'<?xml version="1.0" encoding="UTF-8"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">{body}</urlset>',
        media_type="application/xml", headers={"Cache-Control": "public, max-age=86400"},
    )
