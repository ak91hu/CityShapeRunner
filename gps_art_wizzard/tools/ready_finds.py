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

from . import geo

_STORE = Path(__file__).resolve().parents[1] / "ready_finds"
# Someone in a suburb still wants the city's drawings; the next town does not.
_CITY_RADIUS_KM = 12.0
_DISTANCE_TOLERANCE = 0.3
_FEATURED = 6
# A small town with two drawings also shows those of its neighbours.
_ENOUGH = 8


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
def _index() -> tuple[tuple[tuple[str, geo.LatLon, list[str], Path], ...], tuple[dict, ...], dict[str, dict[Path, float]]]:
    """City names with centres and the sport of each find, the best find of the most
    varied cities, and for every shape the cities that have it with their best likeness."""
    cities: list[tuple[str, geo.LatLon, list[str], Path]] = []
    best: list[dict] = []
    drawn: dict[str, dict[Path, float]] = {}
    for path in sorted(_STORE.glob("*.json")):
        data = _load(path)
        cities.append((data["city"], tuple(data["center"]), [find["sport"] for find in data["finds"]], path))
        for find in data["finds"]:
            there = drawn.setdefault(find["shape"], {})
            there[path] = max(find["likeness"], there.get(path, 0.0))
        best.extend({**find, "city": data["city"]} for find in data["finds"][:6])
    featured: list[dict] = []
    for find in sorted(best, key=lambda find: find["likeness"], reverse=True):
        if all(find["shape"] != other["shape"] and find["city"] != other["city"] for other in featured):
            featured.append(find)
        if len(featured) == _FEATURED:
            break
    return tuple(cities), tuple(featured), drawn


def cities() -> list[dict]:
    return [{"name": name, "finds": len(sports)} for name, _, sports, _ in _index()[0]]


def slugs() -> dict[str, tuple[str, int]]:
    """The page name of every prepared city, with its name and number of finds."""
    return {path.stem: (name, len(sports)) for name, _, sports, path in _index()[0]}


def city(slug: str) -> dict | None:
    return next((_city(path) for _, _, _, path in _index()[0] if path.stem == slug), None)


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
