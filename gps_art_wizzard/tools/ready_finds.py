"""Street drawings found, routed and judged in advance for whole cities.

``scripts/build_street_finds.py`` writes one small file per city on a
workstation. Reading one costs the web service neither a street graph nor a
download, so it also works in the smallest container.
"""

from __future__ import annotations

import json
import unicodedata
from collections import Counter
from functools import lru_cache
from pathlib import Path
from threading import Lock
from typing import Final

from . import geo

_STORE = Path(__file__).resolve().parents[1] / "ready_finds"
# Someone in a suburb still wants the city's drawings; the next town does not.
_CITY_RADIUS_KM = 12.0
# Names and centres of every Hungarian settlement, from OpenStreetMap.
_PLACES = _STORE.with_name("hungarian_places.json")
_PER_NEIGHBOUR = 3
_DISTANCE_TOLERANCE = 0.3
_FEATURED = 6
# A small town with two drawings also shows those of its neighbours.
_ENOUGH = 8
_READING = Lock()
_Index = tuple[
    tuple[tuple[str, geo.LatLon, list[str], Path], ...], tuple[dict, ...], dict[str, dict[Path, float]], dict[str, list[str]],
]

HUNGARIAN_LABELS: Final[dict[str, str]] = {
    "acorn": "makk", "airplane": "repülőgép", "anchor": "horgony", "anvil": "üllő", "apple": "alma", "arrow": "nyíl",
    "axe": "balta", "baseball_cap": "baseballsapka", "bat": "denevér", "bathtub": "fürdőkád", "battery": "elem",
    "bear": "medve", "beer_mug": "söröskorsó",
    "bell": "harang", "bikini_top": "bikinifelső", "bird": "madár", "bomb": "bomba", "bone": "csont",
    "bottle": "palack", "bow_tie": "csokornyakkendő",
    "boxer_shorts": "boxeralsó", "broken_heart": "összetört szív", "broom": "seprű", "bunny_face": "nyuszifej",
    "bus": "busz", "butterfly": "pillangó", "cactus": "kaktusz", "camel": "teve",
    "camera": "fényképezőgép", "candle": "gyertya", "car": "autó", "carnival_mask": "álarc", "castle": "vár",
    "cat": "macska",
    "cat_face": "macskafej", "chair": "szék", "champagne_flute": "pezsgőspohár", "cherries": "cseresznye",
    "chess_knight": "sakkhuszár", "chess_pawn": "sakkgyalog",
    "chess_rook": "sakkbástya", "christmas_stocking": "karácsonyi zokni", "cleaver": "húsbárd", "club_suit": "treff",
    "coat_hanger": "vállfa", "cocktail_glass": "koktélospohár",
    "computer": "számítógép", "cowboy_boot": "cowboycsizma", "crocodile": "krokodil", "crown": "korona", "corset": "fűző",
    "cupcake": "muffin", "dachshund": "tacskó", "dinosaur": "dinoszaurusz", "dog": "kutya", "dress": "ruha",
    "drumstick": "csirkecomb",
    "duck": "kacsa", "eiffel_tower": "Eiffel-torony", "elephant": "elefánt", "factory": "gyár", "fish": "hal",
    "fishbone": "halcsont",
    "flag": "zászló", "flame": "láng", "flamingo": "flamingó", "flower": "virág", "fork": "villa", "ghost": "szellem",
    "gift_box": "ajándékdoboz", "gingerbread_man": "mézeskalács ember", "giraffe": "zsiráf", "glasses": "szemüveg",
    "guitar": "gitár", "hammer": "kalapács", "handbag": "kézitáska", "heart": "szív", "heart_arrow": "átlőtt szív",
    "heart_lollipop": "szíves nyalóka", "high_heel": "magas sarkú cipő", "horseshoe": "patkó",
    "hourglass": "homokóra", "house": "ház", "ice_cream": "fagylalt", "jester_hat": "bolondsapka",
    "kangaroo": "kenguru", "key": "kulcs",
    "kite": "papírsárkány", "light_bulb": "villanykörte", "lighthouse": "világítótorony", "lightning": "villám",
    "lips": "ajkak", "lipstick": "rúzs",
    "llama": "láma", "lock": "lakat", "magnifying_glass": "nagyító", "maple_leaf": "juharlevél", "mitten": "kesztyű",
    "moon": "hold", "mountain": "hegy", "moustache": "bajusz", "mushroom": "gomba", "necktie": "nyakkendő",
    "note": "hangjegy", "octopus": "polip",
    "paprika": "paprika", "peace_hand": "békejel kézzel", "pear": "körte", "pencil": "ceruza", "penguin": "pingvin",
    "penis": "pénisz",
    "perfume_bottle": "parfümös üveg",
    "pig": "malac", "pine_tree": "fenyőfa", "plug": "villásdugó", "plunger": "vécépumpa", "poop": "kaki",
    "popsicle": "jégkrém",
    "puzzle_piece": "puzzle-darab", "rabbit": "nyúl", "reindeer": "rénszarvas", "robot": "robot",
    "rock_hand": "rockervilla", "rocket": "rakéta", "rolling_pin": "sodrófa",
    "rooster": "kakas", "rubber_duck": "gumikacsa", "sailboat": "vitorlás", "sanitary_pad": "tisztasági betét",
    "saxophone": "szaxofon",
    "seahorse": "csikóhal", "shark": "cápa", "ship": "hajó", "shovel": "lapát", "skull": "koponya",
    "smoking_pipe": "pipa", "snail": "csiga", "snake": "kígyó",
    "sneaker": "futócipő", "snowman": "hóember", "space_invader": "űrlény", "spade_suit": "pikk",
    "speech_bubble": "szövegbuborék",
    "stairs": "lépcső", "star": "csillag", "stegosaurus": "stegosaurus", "stiletto_boot": "tűsarkú csizma",
    "strawberry": "eper",
    "submarine": "tengeralattjáró", "sun_hat": "kalap", "swan": "hattyú", "swimsuit": "fürdőruha", "sword": "kard",
    "t_shirt": "póló",
    "table": "asztal", "table_lamp": "asztali lámpa", "teapot": "teáskanna", "television": "tévé", "tent": "sátor",
    "thong": "tangabugyi", "toilet": "WC", "tooth": "fog", "top_hat": "cilinder", "train": "gőzmozdony", "tree": "fa",
    "trident": "ördögvilla", "trophy": "serleg",
    "trousers": "nadrág", "truck": "teherautó", "tulip": "tulipán", "turtle": "teknős", "umbrella": "esernyő",
    "unicorn_head": "unikornisfej",
    "urinal": "piszoár", "vaginal_opening": "hüvelynyílás", "vase": "váza", "watering_can": "locsolókanna", "whale": "bálna", "windmill": "szélmalom",
    "wine_glass": "borospohár", "witch_hat": "boszorkánykalap", "wrench": "csavarkulcs",
}


def _load(path: Path) -> dict:
    """One city's file, with the address of the public page of every find."""
    data = json.loads(path.read_text(encoding="utf-8"))
    taken: Counter = Counter()
    for find in data["finds"]:
        name = f"{find['shape'].replace('_', '-')}-{str(find['distance_km']).replace('.', '-')}-km"
        page = f"/drawings/{path.stem}/{name}{'-bike' if find['sport'] == 'bike' else ''}"
        taken[page] += 1
        find["page"] = page if taken[page] == 1 else f"{page}-{taken[page]}"
    return data


_city = lru_cache(maxsize=4)(_load)


@lru_cache(maxsize=1)
def _read_index() -> _Index:
    """City names with centres and the sport of each find, the best find of the most
    varied cities, for every shape the cities that have it with their best likeness, and
    the page of every find."""
    cities: list[tuple[str, geo.LatLon, list[str], Path]] = []
    best: list[tuple[float, str, str, Path, int]] = []
    drawn: dict[str, dict[Path, float]] = {}
    listed: dict[str, list[str]] = {}
    for path in sorted(_STORE.glob("*.json")):
        data = _load(path)
        cities.append((data["city"], tuple(data["center"]), [find["sport"] for find in data["finds"]], path))
        listed[path.stem] = [find["page"] for find in data["finds"]]
        for find in data["finds"]:
            there = drawn.setdefault(find["shape"], {})
            there[path] = max(find["likeness"], there.get(path, 0.0))
        best.extend((find["likeness"], find["shape"], data["city"], path, place) for place, find in enumerate(data["finds"][:6]))
    chosen: list[tuple[float, str, str, Path, int]] = []
    for one in sorted(best, key=lambda one: one[0], reverse=True):
        if all(one[1] != other[1] and one[2] != other[2] for other in chosen):
            chosen.append(one)
        if len(chosen) == _FEATURED:
            break
    featured = [{**_load(path)["finds"][place], "city": name} for _, _, name, path, place in chosen]
    return tuple(cities), tuple(featured), drawn, listed


def _index() -> _Index:
    # Reading every file twice at once keeps a tenth of a CPU busy until /health fails.
    with _READING:
        return _read_index()


def cities() -> list[dict]:
    return [{"name": name, "finds": len(sports)} for name, _, sports, _ in _index()[0]]


def slugs() -> dict[str, tuple[str, int]]:
    """The page name of every prepared city, with its name and number of finds."""
    return {path.stem: (name, len(sports)) for name, _, sports, path in _index()[0]}


def pages() -> dict[str, list[str]]:
    """The address of every drawing by the page name of its city."""
    return _index()[3]


def city(slug: str) -> dict | None:
    return next((_city(path) for _, _, _, path in _index()[0] if path.stem == slug), None)


def around(slug: str, limit: int) -> list[str]:
    """The page names of the closest other cities."""
    centers = {path.stem: middle for _, middle, _, path in _index()[0]}
    here = centers.pop(slug)
    return sorted(centers, key=lambda other: geo.haversine(*here, *centers[other]))[:limit]


def featured() -> list[dict]:
    return list(_index()[1])


def shapes() -> dict[str, int]:
    """Every shape with the number of cities that have it."""
    return {shape: len(there) for shape, there in _index()[2].items()}


def of_shapes(names: set[str], limit: int) -> list[dict]:
    """The best drawing of these shapes in each city, closest likeness first."""
    ranked = sorted(
        ((likeness, path, shape) for shape in names for path, likeness in _index()[2].get(shape, {}).items()),
        key=lambda row: row[0], reverse=True,
    )[:limit]
    found = []
    for likeness, path, shape in sorted(ranked, key=lambda row: row[1]):
        data = _city(path)
        find = next(find for find in data["finds"] if find["shape"] == shape and find["likeness"] == likeness)
        found.append({**find, "city": data["city"]})
    return sorted(found, key=lambda find: find["likeness"], reverse=True)


def plain(name: str) -> str:
    return unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().casefold().strip()


def center_of(place: str) -> tuple[str, geo.LatLon] | None:
    """A prepared city by its name, with or without accents."""
    return next(((name, middle) for name, middle, _, _ in _index()[0] if plain(name) == plain(place)), None)


@lru_cache(maxsize=1)
def _settlements() -> dict[str, tuple[str, geo.LatLon]]:
    """By lower-case name; names that differ only in accents keep both spellings."""
    known = {name: (lat, lon) for name, (lat, lon) in json.loads(_PLACES.read_text(encoding="utf-8")).items()}
    exact = {name.casefold(): (name, middle) for name, middle in known.items()}
    return {**{plain(name): (name, middle) for name, middle in known.items()}, **exact}


def settlement(name: str) -> tuple[str, geo.LatLon] | None:
    """Any Hungarian settlement, prepared or not."""
    return _settlements().get(name.strip().casefold()) or _settlements().get(plain(name))


def closest(center: geo.LatLon, limit: int) -> list[dict]:
    """The nearest prepared drawings with their distance, a few different ones from each city."""
    around = sorted((geo.haversine(*center, *middle), path) for _, middle, _, path in _index()[0])
    found: list[dict] = []
    for _, path in around:
        data = _city(path)
        for find in data["finds"][:_PER_NEIGHBOUR]:
            place = find["placement"]
            away = geo.haversine(*center, place["center_lat"], place["center_lon"]) / 1000
            found.append({**find, "city": data["city"], "away_km": round(away, 1)})
        if len(found) >= limit:
            break
    return sorted(found[:limit], key=lambda find: find["away_km"])


def nearest(center: geo.LatLon, sport: str) -> tuple[str, float] | None:
    """The closest city prepared for this sport and its distance in kilometres."""
    return min(
        ((name, geo.haversine(*center, *middle) / 1000) for name, middle, sports, _ in _index()[0] if sport in sports),
        key=lambda row: row[1], default=None,
    )


def finds_near(center: geo.LatLon, sport: str, distance_km: float) -> list[dict]:
    """Prepared finds of the closest city, then of its neighbours, those close to the wanted distance if any."""
    around = sorted(
        (away, path) for _, middle, _, path in _index()[0]
        if (away := geo.haversine(*center, *middle) / 1000) <= _CITY_RADIUS_KM
    )
    finds: list[dict] = []
    fitting: list[dict] = []
    for _, path in around:
        here = [find for find in _city(path)["finds"] if find["sport"] == sport]
        finds += here
        fitting += [find for find in here if abs(find["distance_km"] / distance_km - 1) <= _DISTANCE_TOLERANCE]
        if len(fitting) >= _ENOUGH:
            break
    # Every shape once, then the second heart: likeness alone would hide variety.
    first: dict[str, dict] = {}
    for find in fitting or finds:
        first.setdefault(find["shape"], find)
    return [*first.values(), *(find for find in fitting or finds if first[find["shape"]] is not find)]
