"""Search, route and review ready-made street drawings for whole cities.

Run on a workstation: the search needs far more memory and CPU than the web
service, which only reads the small files written by the last step. A stored
find has passed the production gates on real Directions geometry, and a
reviewer who saw only a numbered line, without its name, named its subject. ``City@lat,lon`` searches one district of a large city.

    python scripts/build_street_finds.py search Szeged Budapest --routes 100
    python scripts/build_street_finds.py search Budapest@47.515,19.115
    python scripts/build_street_finds.py sheets
    python scripts/build_street_finds.py accept answers.json

``answers.json`` maps each number on the sheets to the reviewer's guess. Write
it before opening ``key.json``. The reviewer can be a person or a vision model.
"""

from __future__ import annotations

import argparse
import json
import math
import random
import re
import sys
import time
import unicodedata
from pathlib import Path

import httpx
from PIL import Image, ImageDraw
from shapely.geometry import LineString

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from gps_art_wizzard.orchestrator import Orchestrator  # noqa: E402
from gps_art_wizzard.quality import quality_gate_report  # noqa: E402
from gps_art_wizzard.state import (  # noqa: E402
    Intent,
    MapPlacement,
    RoutePreferences,
    WorkflowState,
)
from gps_art_wizzard.tools import (  # noqa: E402
    geo,
    geocoder,
    ors_client,
    osm_data,
    street_finds,
    street_graph,
)
from gps_art_wizzard.tools.silhouette_catalog import RECOGNISED_AS  # noqa: E402

OUTPUT = ROOT / "gps_art_wizzard" / "ready_finds"
WORK = ROOT / "test-results" / "street-finds"
SEARCHES = (("run", 8.0), ("run", 12.0), ("bike", 20.0))
RADIUS_M = 2_500.0
PER_SEARCH = 11
SHEET_COLUMNS, SHEET_ROWS, TILE = 6, 4, 230


def slug(city: str) -> str:
    plain = unicodedata.normalize("NFKD", city).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "-", plain).strip("-")


def picture(path: list[geo.LatLon]) -> Image.Image:
    points = [geo.latlon_to_unit(lat, lon, path[0][0], path[0][1], 1) for lat, lon in path]
    west, east = min(x for x, _ in points), max(x for x, _ in points)
    south, north = min(y for _, y in points), max(y for _, y in points)
    size = 3 * TILE
    scale = size * 0.86 / max(east - west, north - south)
    image = Image.new("RGB", (size, size), "white")
    ImageDraw.Draw(image).line(
        [((x - (west + east) / 2) * scale + size / 2, size / 2 - (y - (south + north) / 2) * scale)
         for x, y in points],
        fill=(20, 60, 45), width=9, joint="curve",
    )
    return image.resize((TILE, TILE), Image.Resampling.LANCZOS)


def route(find: street_finds.StreetFind, city: str, sport: str, placement: dict) -> dict | None:
    """Measure one find exactly as the web service will when a visitor picks it."""
    planner = Orchestrator()
    state = WorkflowState(
        prompt=f"{find.shape.replace('_', ' ')} in {city}",
        intent=Intent(find.shape, None, city, sport, round(find.distance_km, 1), None),
        map_placement=MapPlacement(**placement),
    )
    for name in ("planning", "shape", "placement"):
        planner.nodes[name].run(state)
    measured = planner._measure_found_streets(state, planner.nodes)
    if measured is None:
        return None
    snapped, validation = measured[:2]
    report = quality_gate_report(
        validation, closed=state.shape.closed, candidate_shape=state.shape.name, selected_shape=find.shape,
    )
    return {
        "passed": report["passed"], "failed": report["failed_gates"], "points": snapped.points,
        "likeness": round(validation.shape_fidelity, 3), "distance_km": round(validation.actual_distance_km, 1),
    }


def sketch(points: list[geo.LatLon]) -> list[list[float]]:
    """Directions geometry thinned to 8 m for a small preview."""
    stretch = math.cos(math.radians(points[0][0]))
    line = LineString([(lon * stretch, lat) for lat, lon in points]).simplify(8 / 111_320)
    return [[round(lat, 5), round(x / stretch, 5)] for x, lat in line.coords]


def streets_around(center: geo.LatLon) -> list[dict]:
    """One patient download for the widest search; smaller ones reuse a part."""
    widest = max(distance_km for _, distance_km in SEARCHES)
    for pause in (0, 20, 40, 60):
        time.sleep(pause)
        try:
            return street_graph.download_streets(
                street_finds.search_area(center, widest, RADIUS_M), drawing_streets_only=True,
            )
        except osm_data.OsmUnavailable:
            continue
    raise RuntimeError("the street map service is busy")


def part_of(elements: list[dict], box: tuple[float, float, float, float]) -> list[dict]:
    south, west, north, east = box
    inside = {
        item["id"] for item in elements
        if item["type"] == "node" and south <= item["lat"] <= north and west <= item["lon"] <= east
    }
    ways = {
        item["id"] for item in elements if item["type"] == "way" and inside.intersection(item["nodes"])
    }
    nodes = {node for item in elements if item["type"] == "way" and item["id"] in ways for node in item["nodes"]}
    return [
        item for item in elements
        if item["id"] in {"way": ways, "node": nodes}.get(item["type"], ()) or item["type"] == "relation"
    ]


def search_city(request: str, routes_left: int) -> tuple[dict | None, int]:
    city, _, point = request.partition("@")
    place = geocoder.geocode(city)
    if place.substituted:
        print(f"{city}: unknown city", flush=True)
        return None, 0
    center = (round(place.lat, 4), round(place.lon, 4))
    middle = tuple(float(value) for value in point.split(",")) if point else center
    streets = streets_around(middle)
    finds, used, complete = [], 0, True
    for sport, distance_km in SEARCHES:
        started = time.monotonic()
        area = street_finds.search_area(middle, distance_km, RADIUS_M)
        graph = street_graph.build_graph(part_of(streets, area), sport, RoutePreferences())
        report = street_finds.find_shapes(
            graph, middle, distance_km=distance_km, radius_m=RADIUS_M, limit=99,
            seconds=60, max_shapes=99,
        )
        good = [find for find in report.finds if find.likeness >= 0.78 and find.weakest_part >= 0.69]
        good.sort(key=lambda find: find.likeness + find.weakest_part, reverse=True)
        kept, outcomes = 0, []
        for find in good[:PER_SEARCH]:
            if used >= routes_left:
                complete = False
                break
            placement = {
                "center_lat": round(find.center[0], 6), "center_lon": round(find.center[1], 6),
                "scale_m": round(find.scale_m, 1), "rotation_deg": find.rotation_deg,
                "search_radius_m": 200,
                "street_guides": [
                    (round(lat, 5), round(lon, 5)) for lat, lon in ors_client._subsample(
                        find.street_path, closed=find.street_path[0] == find.street_path[-1], max_points=50,
                    )
                ],
            }
            used += 1
            result = route(find, city, sport, placement)
            if result is None or not result["passed"]:
                outcomes.append(f"{find.shape}:{'/'.join(result['failed']) if result else 'no route'}")
                continue
            kept += 1
            outcomes.append(f"{find.shape}:OK")
            finds.append({
                "shape": find.shape, "sport": sport, "distance_km": result["distance_km"],
                "likeness": result["likeness"], "placement": placement,
                "street_preview": sketch(result["points"]),
            })
        print(f"{city} {sport} {distance_km:g}: {len(report.finds)} found, {kept} kept, "
              f"{time.monotonic() - started:.0f} s | {' '.join(outcomes)}", flush=True)
    finds.sort(key=lambda find: find["likeness"], reverse=True)
    return {"city": city, "center": center, "complete": complete, "finds": finds}, used


def search(cities: list[str], routes_left: int) -> None:
    osm_data._TIMEOUT = httpx.Timeout(90.0, connect=5.0)
    for city in cities:
        target = WORK / f"{slug(city)}.json"
        if target.exists() and json.loads(target.read_text("utf-8"))["complete"]:
            continue
        if routes_left <= 0:
            print("route budget used up", flush=True)
            break
        try:
            result, used = search_city(city, routes_left)
        except Exception as error:  # noqa: BLE001 - one city must not stop the others
            print(f"{city}: {type(error).__name__}: {error}", flush=True)
            continue
        routes_left -= used
        if result and result["finds"]:
            target.write_text(json.dumps(result, ensure_ascii=False, separators=(",", ":")), "utf-8")


def candidates() -> dict[str, dict]:
    return {path.stem: json.loads(path.read_text("utf-8")) for path in sorted(WORK.glob("*.json"))
            if path.name != "key.json"}


def identity(find: dict) -> str:
    """Names one drawing even after its city was searched and sorted again."""
    place = find["placement"]
    return " ".join(str(part) for part in (
        find["shape"], find["sport"], place["center_lat"], place["center_lon"], place["scale_m"], place["rotation_deg"],
    ))


def sheets() -> None:
    """Numbered, shuffled lines without any name; the key goes to its own file."""
    key_file = WORK / "key.json"
    key = json.loads(key_file.read_text("utf-8")) if key_file.exists() else {}
    known = {tuple(entry) for entry in key.values()}
    fresh = [
        (name, find) for name, data in candidates().items() for find in data["finds"]
        if (name, identity(find)) not in known
    ]
    random.shuffle(fresh)
    per_sheet = SHEET_COLUMNS * SHEET_ROWS
    for start in range(0, len(fresh), per_sheet):
        page = Image.new("RGB", (SHEET_COLUMNS * TILE, SHEET_ROWS * (TILE + 18)), "white")
        first = len(key) + 1
        for slot, (name, find) in enumerate(fresh[start:start + per_sheet]):
            left, top = slot % SHEET_COLUMNS * TILE, slot // SHEET_COLUMNS * (TILE + 18)
            page.paste(picture(find["street_preview"]), (left, top + 18))
            ImageDraw.Draw(page).text((left + 6, top + 3), str(len(key) + 1), fill="red")
            key[str(len(key) + 1)] = (name, identity(find))
        page.save(WORK / f"sheet-{first:04d}.png")
        print(WORK / f"sheet-{first:04d}.png")
    key_file.write_text(json.dumps(key), "utf-8")


def accept(answers_file: Path) -> None:
    answers = json.loads(answers_file.read_text("utf-8"))
    key = json.loads((WORK / "key.json").read_text("utf-8"))
    data = candidates()
    accepted: dict[str, list[dict]] = {}
    current = {(name, identity(find)): find for name, entry in data.items() for find in entry["finds"]}
    for number, (name, drawing) in key.items():
        find = current.get((name, drawing))
        if find is None:
            continue  # a later search replaced this drawing
        guess = answers.get(number, "").strip().casefold()
        if guess in RECOGNISED_AS.get(find["shape"], ()):
            accepted.setdefault(data[name]["city"], []).append({**find, "seen_as": guess})
    OUTPUT.mkdir(exist_ok=True)
    centers = {entry["city"]: entry["center"] for entry in data.values()}
    for city, finds in accepted.items():
        finds.sort(key=lambda find: find["likeness"], reverse=True)
        result = {"city": city, "center": centers[city], "finds": finds}
        (OUTPUT / f"{slug(city)}.json").write_text(
            json.dumps(result, ensure_ascii=False, separators=(",", ":")), "utf-8",
        )
        print(f"{city}: {len(finds)}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    steps = parser.add_subparsers(dest="step", required=True)
    step = steps.add_parser("search")
    step.add_argument("cities", nargs="+")
    step.add_argument("--routes", type=int, default=300, help="most Directions requests to spend")
    steps.add_parser("sheets")
    steps.add_parser("accept").add_argument("answers", type=Path)
    options = parser.parse_args()
    WORK.mkdir(parents=True, exist_ok=True)
    if options.step == "search":
        search(options.cities, options.routes)
    elif options.step == "sheets":
        sheets()
    else:
        accept(options.answers)


if __name__ == "__main__":
    main()
