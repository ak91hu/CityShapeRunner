"""Street drawings found, routed and judged in advance for whole cities.

``scripts/build_street_finds.py`` writes one small file per city on a
workstation. Reading one costs the web service neither a street graph nor a
download, so it also works in the smallest container.
"""

from __future__ import annotations

import json
from collections import Counter
from functools import lru_cache
from pathlib import Path

from . import geo

_STORE = Path(__file__).resolve().parents[1] / "ready_finds"
# Someone in a suburb still wants the city's drawings; the next town does not.
_CITY_RADIUS_KM = 12.0
_DISTANCE_TOLERANCE = 0.3
_FEATURED = 6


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
def _index() -> tuple[tuple[tuple[str, geo.LatLon, list[str], Path], ...], tuple[dict, ...]]:
    """City names with centres and the sport of each find, and the best find of the most varied cities."""
    cities: list[tuple[str, geo.LatLon, list[str], Path]] = []
    best: list[dict] = []
    for path in sorted(_STORE.glob("*.json")):
        data = _load(path)
        cities.append((data["city"], tuple(data["center"]), [find["sport"] for find in data["finds"]], path))
        best.extend({**find, "city": data["city"]} for find in data["finds"][:6])
    featured: list[dict] = []
    for find in sorted(best, key=lambda find: find["likeness"], reverse=True):
        if all(find["shape"] != other["shape"] and find["city"] != other["city"] for other in featured):
            featured.append(find)
        if len(featured) == _FEATURED:
            break
    return tuple(cities), tuple(featured)


def cities() -> list[dict]:
    return [{"name": name, "finds": len(sports)} for name, _, sports, _ in _index()[0]]


def slugs() -> dict[str, tuple[str, int]]:
    """The page name of every prepared city, with its name and number of finds."""
    return {path.stem: (name, len(sports)) for name, _, sports, path in _index()[0]}


def city(slug: str) -> dict | None:
    return next((_city(path) for _, _, _, path in _index()[0] if path.stem == slug), None)


def featured() -> list[dict]:
    return list(_index()[1])


def nearest(center: geo.LatLon, sport: str) -> tuple[str, float] | None:
    """The closest city prepared for this sport and its distance in kilometres."""
    return min(
        ((name, geo.haversine(*center, *middle) / 1000) for name, middle, sports, _ in _index()[0] if sport in sports),
        key=lambda row: row[1], default=None,
    )


def finds_near(center: geo.LatLon, sport: str, distance_km: float) -> list[dict]:
    """Prepared finds for one city, those close to the wanted distance if any."""
    closest = nearest(center, sport)
    if closest is None or closest[1] > _CITY_RADIUS_KM:
        return []
    path = next(path for name, _, _, path in _index()[0] if name == closest[0])
    finds = [find for find in _city(path)["finds"] if find["sport"] == sport]
    fitting = [
        find for find in finds
        if abs(find["distance_km"] / distance_km - 1) <= _DISTANCE_TOLERANCE
    ]
    # Every shape once, then the second heart: likeness alone would hide variety.
    first: dict[str, dict] = {}
    for find in fitting or finds:
        first.setdefault(find["shape"], find)
    return [*first.values(), *(find for find in fitting or finds if first[find["shape"]] is not find)]
