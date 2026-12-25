"""Generate ready-made street drawings on a CI runner.

Searches real OpenStreetMap streets for the requested shapes, routes the best
placements through the same Directions service and production gates as
``build_street_finds.publish``, and merges the passed drawings into
``gps_art_wizzard/ready_finds``. No language model is called.

Usage::

    python scripts/generate_ready_drawings.py --cities Budapest Debrecen ...
"""
from __future__ import annotations

import argparse
import json
import math
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

import httpx
from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "scripts")]

import build_street_finds as b  # noqa: E402

from gps_art_wizzard.tools import geo, osm_data  # noqa: E402

READY = ROOT / "gps_art_wizzard" / "ready_finds"
WORK = ROOT / "test-results" / "ready-drawings"
# Extra placement centres besides the city's own centre. The street graph is
# downloaded once for the city, then each centre searches its 2.5 km radius.
CITY_CENTERS: dict[str, tuple[tuple[float, float], ...]] = {
    "Budapest": (
        (47.515, 19.17), (47.435, 19.1), (47.5, 19.084), (47.529, 19.129),
        (47.455, 19.145), (47.48, 19.255), (47.529, 19.041),
    ),
    "Debrecen": ((47.554, 21.628), (47.532, 21.666)),
    "Szeged": ((46.253, 20.113), (46.256, 20.189)),
    "Miskolc": ((48.103, 20.749), (48.076, 20.782)),
    "Pécs": ((46.073, 18.189), (46.08, 18.269)),
    "Győr": ((47.68, 17.672), (47.659, 17.636)),
    "Nyíregyháza": ((47.954, 21.754), (47.984, 21.721)),
    "Kecskemét": ((46.907, 19.732), (46.908, 19.652)),
    "Székesfehérvár": ((47.213, 18.41), (47.195, 18.454)),
    "Szombathely": ((47.231, 16.657), (47.256, 16.615)),
    "Szolnok": ((47.174, 20.158), (47.202, 20.189)),
    "Eger": ((47.898, 20.413), (47.899, 20.335)),
    "Sopron": ((47.707, 16.596), (47.679, 16.558)),
    "Tatabánya": ((47.557, 18.406), (47.585, 18.44)),
    "Kaposvár": ((46.383, 17.789), (46.354, 17.83)),
    "Veszprém": ((47.099, 17.941), (47.117, 17.912)),
    "Zalaegerszeg": ((46.867, 16.845), (46.816, 16.84)),
    "Békéscsaba": ((46.677, 21.131), (46.656, 21.092)),
}
DEFAULT_CITIES = (
    "Budapest", "Debrecen", "Szeged", "Miskolc", "Pécs", "Győr",
    "Nyíregyháza", "Kecskemét", "Székesfehérvár", "Szombathely", "Szolnok", "Eger",
)
DEFAULT_SHAPES = ("penis", "vaginal_opening")
DEFAULT_DISTANCES = (5.5, 7.5, 10.5)
# A lead is worth routing when both its whole-line and its weakest likeness
# component are strong (the thresholds of the earlier review campaign).
LEAD_LIKENESS = 0.845
LEAD_WEAKEST = 0.705


def _metres(first: dict, second: dict) -> float:
    one, two = first["placement"], second["placement"]
    return math.hypot(
        (one["center_lat"] - two["center_lat"]) * 111_195,
        (one["center_lon"] - two["center_lon"]) * 111_195
        * math.cos(math.radians(one["center_lat"])),
    )


def search(
    cities: list[str], shapes: list[str], sport: str, distances: list[float], seconds: float,
    *, positions: int, refined: int, per_shape: int,
) -> list[dict]:
    results = []
    for city in cities:
        try:
            result = b.search_city(
                city, sport, distances, seconds,
                shapes=tuple(shapes), extra_centers=CITY_CENTERS.get(city, ()),
                positions=positions, refined=refined, per_shape=per_shape,
            )
        except Exception as error:  # noqa: BLE001 - one city must not stop the others
            print(f"{city}: {type(error).__name__}: {error}", flush=True)
            continue
        if not result:
            continue
        results.append(result)
        print(city, "leads:", dict(Counter(lead["shape"] for lead in result["leads"])), flush=True)
    return results


def pick(results: list[dict], per_shape: int) -> list[tuple[str, dict]]:
    grouped: dict[tuple[str, str], list[dict]] = defaultdict(list)
    for result in results:
        for lead in result["leads"]:
            weakest = lead["score"] - lead["likeness"]
            if lead["likeness"] >= LEAD_LIKENESS and weakest >= LEAD_WEAKEST - 1e-9:
                grouped[(result["city"], lead["shape"])].append(lead)
    picked: list[tuple[str, dict]] = []
    for (city, _shape), leads in sorted(grouped.items()):
        leads.sort(key=lambda lead: (lead["score"], lead["likeness"]), reverse=True)
        chosen: list[dict] = []
        for lead in leads:
            if any(_metres(lead, other) < 400 for other in chosen):
                continue
            chosen.append(lead)
            if len(chosen) == per_shape:
                break
        picked.extend((city, lead) for lead in chosen)
    return picked


def route(picked: list[tuple[str, dict]], sport: str, likeness: float) -> tuple[list[tuple[str, dict]], Counter]:
    accepted: list[tuple[str, dict]] = []
    rejected: Counter = Counter()
    for city, lead in picked:
        shape = lead["shape"]
        placement = lead["placement"]
        try:
            result = b.measure(shape, city, sport, lead["distance_km"], placement)
            if result and result["problems"]:
                shorter = b.without_dead_ends(placement, result["points"])
                if shorter:
                    again = b.measure(shape, city, sport, lead["distance_km"], shorter)
                    if again and not again["problems"]:
                        placement, result = shorter, again
        except Exception as error:  # noqa: BLE001 - keep routing the remaining candidates
            print(f"{city} {shape}: {type(error).__name__}: {error}", flush=True)
            result = None
        if result is None:
            rejected["no route"] += 1
            continue
        if result["problems"]:
            rejected[",".join(result["problems"])] += 1
            continue
        if result["likeness"] < likeness:
            rejected["likeness below threshold"] += 1
            continue
        seen_as = shape.replace("_", " ")
        if seen_as not in b.RECOGNISED_AS.get(shape, ()):
            seen_as = b.RECOGNISED_AS[shape][0]
        find = {
            "shape": shape, "sport": sport, "distance_km": result["distance_km"],
            "likeness": result["likeness"], "placement": placement,
            "street_preview": b.sketch(result["points"]), "seen_as": seen_as,
        }
        accepted.append((city, find))
        print(f"  passed {city} {shape} {find['distance_km']} km, likeness {find['likeness']:.3f}", flush=True)
    return accepted, rejected


def merge(accepted: list[tuple[str, dict]], per_shape: int) -> tuple[list[tuple[str, dict]], Counter]:
    by_city: dict[str, list[dict]] = defaultdict(list)
    for city, find in accepted:
        by_city[city].append(find)
    added: list[tuple[str, dict]] = []
    skipped: Counter = Counter()
    for city, finds in sorted(by_city.items()):
        path = READY / f"{b.slug(city)}.json"
        if not path.exists():
            skipped["unknown city"] += len(finds)
            continue
        data = json.loads(path.read_text(encoding="utf-8"))
        existing = data["finds"]
        counts: Counter = Counter()
        before = len(added)
        for find in sorted(finds, key=lambda item: item["likeness"], reverse=True):
            shape = find["shape"]
            if counts[shape] >= per_shape:
                skipped["enough of this shape in town"] += 1
                continue
            if any(
                other["shape"] == shape and _metres(other, find) < 0.5 * max(
                    other["placement"]["scale_m"], find["placement"]["scale_m"]
                )
                for other in existing
            ):
                skipped["same place"] += 1
                continue
            if any(
                other["shape"] == shape and other["sport"] == find["sport"]
                and other["distance_km"] == find["distance_km"]
                for other in existing
            ):
                skipped["address taken"] += 1
                continue
            existing.append(find)
            counts[shape] += 1
            added.append((city, find))
        if len(added) > before:
            data["finds"] = sorted(existing, key=lambda item: item["likeness"], reverse=True)
            path.write_text(
                json.dumps(data, ensure_ascii=False, separators=(",", ":")), encoding="utf-8"
            )
    return added, skipped


def _preview(find: dict, size: int = 240) -> Image.Image:
    points = [geo.latlon_to_unit(lat, lon, *find["street_preview"][0], 1)
              for lat, lon in find["street_preview"]]
    west, east = min(x for x, _ in points), max(x for x, _ in points)
    south, north = min(y for _, y in points), max(y for _, y in points)
    scale = size * 0.86 / max(east - west, north - south, 1e-9)
    image = Image.new("RGB", (size, size), "white")
    ImageDraw.Draw(image).line(
        [((x - (west + east) / 2) * scale + size / 2,
          size / 2 - (y - (south + north) / 2) * scale) for x, y in points],
        fill=(20, 60, 45), width=7, joint="curve",
    )
    return image


def write_previews(added: list[tuple[str, dict]]) -> None:
    WORK.mkdir(parents=True, exist_ok=True)
    if not added:
        return
    columns, tile = 4, 240
    rows = math.ceil(len(added) / columns)
    sheet = Image.new("RGB", (columns * tile, rows * (tile + 24)), "white")
    draw = ImageDraw.Draw(sheet)
    for index, (city, find) in enumerate(added):
        x, y = index % columns * tile, index // columns * (tile + 24)
        sheet.paste(_preview(find), (x, y + 24))
        draw.text((x + 4, y + 4),
                  f"{city} {find['shape']} {find['distance_km']} km {find['likeness']:.3f}",
                  fill="red")
    sheet.save(WORK / "previews.png")


def update_readme_counts() -> tuple[int, int]:
    files = sorted(READY.glob("*.json"))
    total = sum(len(json.loads(path.read_text(encoding="utf-8"))["finds"]) for path in files)
    places = len(files)
    path = ROOT / "README.md"
    text = path.read_text(encoding="utf-8")
    updated = re.sub(r"\*\*[\d,]+ ready drawings in [\d,]+ places\*\*",
                     f"**{total} ready drawings in {places} places**", text)
    updated = re.sub(r"(?<!\*)\b[\d,]+ in [\d,]+ places\b",
                     f"{total} in {places} places", updated)
    if updated != text:
        path.write_text(updated, encoding="utf-8")
    return total, places


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cities", nargs="+", default=list(DEFAULT_CITIES))
    parser.add_argument("--shapes", nargs="+", default=list(DEFAULT_SHAPES))
    parser.add_argument("--sport", choices=("run", "bike"), default="run")
    parser.add_argument("--distances", nargs="+", type=float, default=list(DEFAULT_DISTANCES))
    parser.add_argument("--seconds", type=float, default=240.0)
    parser.add_argument("--max-per-shape", type=int, default=2)
    parser.add_argument("--likeness", type=float, default=0.84)
    parser.add_argument("--positions", type=int, default=4)
    parser.add_argument("--refined", type=int, default=60)
    parser.add_argument("--leads-per-shape", type=int, default=20)
    options = parser.parse_args()
    osm_data._TIMEOUT = httpx.Timeout(90.0, connect=5.0)
    WORK.mkdir(parents=True, exist_ok=True)

    results = search(
        options.cities, options.shapes, options.sport, options.distances, options.seconds,
        positions=options.positions, refined=options.refined, per_shape=options.leads_per_shape,
    )
    picked = pick(results, options.max_per_shape + 1)
    print(f"{len(picked)} candidates picked for routing", flush=True)
    accepted, rejected = route(picked, options.sport, options.likeness)
    added, skipped = merge(accepted, options.max_per_shape)
    write_previews(added)
    total, places = update_readme_counts()
    summary = {
        "cities": options.cities, "shapes": options.shapes,
        "searched_leads": sum(len(result["leads"]) for result in results),
        "candidates": len(picked), "passed_routing": len(accepted), "added": len(added),
        "rejected": dict(rejected), "skipped": dict(skipped),
        "added_by_shape": dict(Counter(find["shape"] for _, find in added)),
        "total_ready": total, "places": places,
    }
    (WORK / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main()
