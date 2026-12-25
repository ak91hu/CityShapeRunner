"""Search, review and route ready-made street drawings for whole cities.

Run on a workstation: the search needs far more memory and CPU than the web
service, which only reads the small files written by the last step.

    python scripts/build_street_finds.py search Szeged Budapest@47.515,19.115
    python scripts/build_street_finds.py sheets
    python scripts/build_street_finds.py publish answers.json --routes 400

``search`` keeps drawings that are easy to follow on streets fit for walking;
``City@lat,lon`` looks at one district. ``sheets`` draws them, mixed with the
published ones, as numbered lines without names. ``answers.json`` maps a number
to what the reviewer sees, only for lines that are clear at first glance. Write
it before opening ``key.json``. The reviewer can be a person or a vision model.
``publish`` routes every correctly named line through Directions, applies the
production gates and writes the city files.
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
from collections import Counter
from collections.abc import Collection
from pathlib import Path

import httpx
import numpy as np
from PIL import Image, ImageDraw
from shapely import STRtree
from shapely.geometry import LineString, Point
from shapely.ops import polygonize, unary_union

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "scripts")]

import street_tracer  # noqa: E402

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
    shape_similarity,
    street_finds,
    street_graph,
)
from gps_art_wizzard.tools.silhouette_catalog import RECOGNISED_AS  # noqa: E402

OUTPUT = ROOT / "gps_art_wizzard" / "ready_finds"
WORK = ROOT / "test-results" / "street-finds-review"
DISTANCES_KM = (6.5, 8.5, 11.0, 14.0)
RADIUS_M = 2_500.0
# The Directions provider allows 40 requests a minute.
PAUSE_S = 1.7
# The same drawing again and again makes a dull city.
PER_SHAPE = 2
SPARES_PER_SHAPE = 4
# What one right angle is worth in metres: a faithful line and a calmer one.
TURN_COSTS_M = (100.0, 250.0)
# What the planner accepts, so that every drawing can be opened there.
PLANNED_KM = (4.0, 25.0)
MAX_TURNS_PER_KM = 9.0
MAX_TURNAROUNDS = 1
MAX_RETRACED = 0.05
# A second enclosed area of this size means that the line crosses itself.
CROSSED_M2 = 500.0
# Main roads without a pavement and field tracks: legal to walk, not pleasant.
MAX_EXPOSED = 0.03
MAX_ROUGH = 0.08
# Ground that is no built, public way; underpasses are fine.
NOT_A_STREET = {"platform", "corridor", "proposed", "construction"}
MAX_OFF_STREET_M = 25
MAIN_ROADS = {"primary", "primary_link", "secondary", "secondary_link", "tertiary", "tertiary_link"}
ROUGH = {"dirt", "ground", "earth", "mud", "sand", "grass", "unpaved", "clay"}
SHEET_COLUMNS, SHEET_ROWS, TILE = 8, 6, 190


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
        fill=(20, 60, 45), width=8, joint="curve",
    )
    return image.resize((TILE, TILE), Image.Resampling.LANCZOS)


def turns_of(line: LineString) -> list[tuple[float, float]]:
    """Distance and angle of every turn, as ``routeGuide.js`` announces them."""
    corners = np.asarray(line.coords)
    along = np.cumsum(np.hypot(*np.diff(corners, axis=0).T))
    turns: list[tuple[float, float]] = []
    for here, at in zip(corners[1:-1], along[:-1], strict=True):
        if not 15 <= at <= line.length - 15:
            continue
        before, after = (np.asarray(line.interpolate(at + step).coords[0]) for step in (-15, 15))
        first, second = here - before, after - here
        angle = 180.0 if np.hypot(*(after - before)) < 5 else math.degrees(
            math.atan2(first[0] * second[1] - first[1] * second[0], first @ second))
        if abs(angle) < 35:
            continue
        if not turns or at - turns[-1][0] >= 15:
            turns.append((at, angle))
        elif angle * turns[-1][1] < 0 and max(abs(angle), abs(turns[-1][1])) < 150:
            turns.pop()
        elif abs(angle) > abs(turns[-1][1]):
            turns[-1] = (at, angle)
    return turns


def metric_line(path: list[geo.LatLon]) -> LineString:
    return LineString([geo.latlon_to_unit(lat, lon, *path[0], 1) for lat, lon in path])


def hard_to_follow(path: list[geo.LatLon]) -> str | None:
    """Why a runner would struggle to follow this line, or None."""
    line = metric_line(path)
    turns = turns_of(line)
    if len(turns) / line.length * 1000 > MAX_TURNS_PER_KM:
        return "turns"
    if sum(abs(angle) >= 150 for _, angle in turns) > MAX_TURNAROUNDS:
        return "turnarounds"
    if sum(area.area > CROSSED_M2 for area in polygonize(unary_union(line))) > 1:
        return "crossed"
    steps = np.arange(0, line.length, 10)
    points = np.asarray([line.interpolate(step).coords[0] for step in steps])
    apart = np.abs(steps[:, None] - steps)
    twice = (np.hypot(*(points[:, None] - points).transpose(2, 0, 1)) < 12) & (np.minimum(apart, line.length - apart) > 40)
    return "retraced" if twice.any(axis=1).mean() > MAX_RETRACED else None


class Pavements:
    """How suitable the mapped streets under a line are for walking."""

    def __init__(self, elements: list[dict]):
        self.origin = next((item["lat"], item["lon"]) for item in elements if item["type"] == "node")
        nodes = {item["id"]: geo.latlon_to_unit(item["lat"], item["lon"], *self.origin, 1)
                 for item in elements if item["type"] == "node"}
        lines, self.kinds = [], []
        for way in elements:
            if way["type"] != "way" or sum(node in nodes for node in way["nodes"]) < 2:
                continue
            lines.append(LineString([nodes[node] for node in way["nodes"] if node in nodes]))
            self.kinds.append(self.kind(way.get("tags", {})))
        self.tree = STRtree(lines)

    @staticmethod
    def kind(tags: dict) -> str:
        underpass = tags.get("tunnel", "no") != "no"
        if tags.get("informal") == "yes" or not underpass and (tags.get("highway") in NOT_A_STREET or tags.get("indoor", "no") != "no"):
            return "off street"
        if tags.get("highway") in MAIN_ROADS:
            pavement = {value for key, value in tags.items() if key.startswith("sidewalk")} - {"no", "none"}
            fast = re.match(r"\d+", tags.get("maxspeed", "")) and int(re.match(r"\d+", tags["maxspeed"])[0]) > 50
            without = tags.get("sidewalk") in {"no", "none"} or tags.get("sidewalk:both") == "no"
            return "exposed" if (fast or without) and not pavement else "street"
        return "rough" if tags.get("highway") == "track" or tags.get("surface") in ROUGH else "street"

    def unpleasant(self, path: list[geo.LatLon]) -> str | None:
        line = LineString([geo.latlon_to_unit(lat, lon, *self.origin, 1) for lat, lon in path])
        points = [Point(line.interpolate(step)) for step in np.arange(0, line.length, 20)]
        found = self.tree.query_nearest(points, max_distance=20, all_matches=False)
        kinds = Counter(self.kinds[index] for index in found[1])
        if kinds["off street"] * 20 > MAX_OFF_STREET_M:
            return "off street"
        if kinds["exposed"] / len(points) > MAX_EXPOSED:
            return "main road"
        return "rough ground" if kinds["rough"] / len(points) > MAX_ROUGH else None


def measure(shape: str, city: str, sport: str, distance_km: float, placement: dict) -> dict | None:
    """Route one find exactly as the web service will when a visitor picks it."""
    time.sleep(PAUSE_S)
    planner = Orchestrator()
    state = WorkflowState(
        prompt=f"{shape.replace('_', ' ')} in {city}",
        intent=Intent(shape, None, city, sport, distance_km, None),
        map_placement=MapPlacement(**placement),
    )
    for name in ("planning", "shape", "placement"):
        planner.nodes[name].run(state)
    measured = planner._measure_found_streets(state, planner.nodes)
    if measured is None:
        return None
    snapped, validation = measured[:2]
    report = quality_gate_report(
        validation, closed=state.shape.closed, candidate_shape=state.shape.name, selected_shape=shape,
    )
    problems = [*report["failed_gates"], *(
        concern.code for concern in snapped.readiness.concerns
        if concern.code in {"ferry", "construction", "steps"} or (concern.severity == "warning" and concern.share > 0.1)
    )]
    follow = hard_to_follow(snapped.points)
    distance_km = round(validation.actual_distance_km, 1)
    if not PLANNED_KM[0] <= distance_km <= PLANNED_KM[1]:
        problems.append("distance")
    return {
        "problems": problems + ([follow] if follow else []), "points": snapped.points,
        "likeness": round(validation.shape_fidelity, 3), "distance_km": distance_km,
    }


def without_dead_ends(placement: dict, points: list[geo.LatLon]) -> dict | None:
    """The same placement without the guides that pull the route into a side street and back."""
    line = metric_line(points)
    tips = [line.interpolate(at) for at, angle in turns_of(line) if abs(angle) >= 150]
    guides = placement["street_guides"]
    kept = [guide for guide in guides if all(
        tip.distance(Point(geo.latlon_to_unit(*guide, *points[0], 1))) > 25 for tip in tips
    )]
    return {**placement, "street_guides": kept} if 3 <= len(kept) < len(guides) else None


def sketch(points: list[geo.LatLon]) -> list[list[float]]:
    """Directions geometry thinned to 8 m for a small preview."""
    stretch = math.cos(math.radians(points[0][0]))
    line = LineString([(lon * stretch, lat) for lat, lon in points]).simplify(8 / 111_320)
    return [[round(lat, 5), round(x / stretch, 5)] for x, lat in line.coords]


def streets_around(center: geo.LatLon, widest: float) -> list[dict]:
    """One patient download for the widest search; smaller ones reuse a part."""
    for pause in (0, 20, 40, 60):
        time.sleep(pause)
        try:
            return street_graph.download_streets(
                street_finds.search_area(center, widest, RADIUS_M), drawing_streets_only=True,
            )
        except osm_data.OsmUnavailable:
            continue
    raise RuntimeError("the street map service is busy")


def search_city(
    request: str,
    sport: str,
    distances: list[float],
    seconds: float,
    *,
    shapes: Collection[str] | None = None,
    extra_centers: Collection[geo.LatLon] = (),
    positions: int = 3,
    refined: int = 24,
    per_shape: int = 10,
) -> dict | None:
    city, _, point = request.partition("@")
    place = geocoder.geocode(city)
    if place.substituted:
        print(f"{city}: unknown city", flush=True)
        return None
    center = (round(place.lat, 4), round(place.lon, 4))
    middle = tuple(float(value) for value in point.split(",")) if point else center
    streets = streets_around(middle, max(distances))
    pavements = Pavements(streets)
    graph = street_finds.main_network(street_graph.build_graph(streets, sport, RoutePreferences()))
    del streets
    leads: list[dict] = []
    outcomes: Counter = Counter()
    walked = 0
    deadline = time.monotonic() + seconds
    for spot in (middle, *extra_centers):
        if time.monotonic() > deadline:
            break
        net = street_tracer.StreetNet(graph, spot)
        waiting: list[street_finds.Lead] = []
        for distance_km in distances:
            found, _ = street_finds.find_leads(
                graph, spot, distance_km=distance_km, radius_m=RADIUS_M,
                positions=positions, refined=refined, per_shape=per_shape, names=shapes,
            )
            waiting += found
        # The closest streets of every distance first, until time runs out. The web
        # service prefers characterful drawings here; there is time for both.
        waiting.sort(key=lambda lead: lead.cost + lead.template.character)
        for lead in waiting:
            if time.monotonic() > deadline:
                break
            if sum(other["shape"] == lead.template.name for other in leads) == SPARES_PER_SHAPE:
                continue
            outline = street_finds.outline_at(lead.template.name, lead.center, lead.scale_m, lead.rotation_deg)
            drawn, reason = [], "no route"
            for turn_m in TURN_COSTS_M:
                path = street_tracer.trace(net, outline, closed=lead.template.closed, turn_m=turn_m)
                if path is None:
                    break
                found = shape_similarity.similarity_diagnostics_between_routes(outline, path)
                weakest = min(getattr(found, part) for part in street_finds.LIKENESS_PARTS)
                reason = "unlike" if found.fidelity < 0.78 or weakest < 0.69 else (
                    hard_to_follow(path) or pavements.unpleasant(path) or "kept")
                if reason == "kept":
                    drawn.append((found.fidelity + weakest, found.fidelity, path))
            outcomes["kept" if drawn else reason] += 1
            walked += 1
            if not drawn:
                continue
            score, likeness, path = max(drawn)
            leads.append({
                "shape": lead.template.name, "sport": sport, "distance_km": round(geo.path_distance_m(path) / 1000, 1),
                "likeness": round(likeness, 3), "score": round(score, 3), "street_preview": sketch(path),
                "placement": {
                    "center_lat": round(lead.center[0], 6), "center_lon": round(lead.center[1], 6),
                    "scale_m": round(lead.scale_m, 1), "rotation_deg": lead.rotation_deg % 360,
                    "search_radius_m": 200,
                    "street_guides": [
                        (round(lat, 5), round(lon, 5)) for lat, lon in ors_client._subsample(
                            path, closed=path[0] == path[-1], max_points=50,
                        )
                    ],
                },
            })
    print(f"{request} {sport}: {walked} walked, {dict(outcomes)}", flush=True)
    return {"city": city, "center": center, "leads": leads}


def search(cities: list[str], sport: str, distances: list[float], seconds: float) -> None:
    osm_data._TIMEOUT = httpx.Timeout(90.0, connect=5.0)
    for city in cities:
        target = WORK / f"{slug(city)}.{sport}-{'-'.join(f'{km:g}' for km in distances)}.json"
        if target.exists():
            continue
        try:
            result = search_city(city, sport, distances, seconds)
        except Exception as error:  # noqa: BLE001 - one city must not stop the others
            print(f"{city}: {type(error).__name__}: {error}", flush=True)
            continue
        if result:
            target.write_text(json.dumps(result, ensure_ascii=False, separators=(",", ":")), "utf-8")


def same_place(one: dict, other: dict) -> bool:
    """Two versions of one drawing on nearly the same streets."""
    if one["shape"] != other["shape"]:
        return False
    first, second = one["placement"], other["placement"]
    away = geo.haversine(first["center_lat"], first["center_lon"], second["center_lat"], second["center_lon"])
    return away < 0.5 * max(first["scale_m"], second["scale_m"])


def identity(find: dict) -> str:
    """Names one drawing even after its city was searched and sorted again."""
    place = find["placement"]
    return " ".join(str(part) for part in (
        find["shape"], find["sport"], place["center_lat"], place["center_lon"], place["scale_m"], place["rotation_deg"],
    ))


def candidates() -> dict[str, tuple[str, geo.LatLon, list[dict]]]:
    """Published drawings of the searched cities, then the best leads per shape of every search."""
    found = {}
    for path in [*sorted(OUTPUT.glob("*.json")), *sorted(WORK.glob("*.*-*.json"))]:
        data = json.loads(path.read_text("utf-8"))
        kept: list[dict] = data.get("finds", [])
        for lead in sorted(data.get("leads", ()), key=lambda lead: lead["score"], reverse=True):
            same = [other for other in kept if other["shape"] == lead["shape"]]
            if len(same) < PER_SHAPE and not any(same_place(lead, other) for other in same):
                kept.append(lead)
        found[path.name] = (data["city"], data["center"], kept)
    # Cities that were not searched keep what they have.
    searched = {data[0] for name, data in found.items() if not (OUTPUT / name).exists()}
    return {name: data for name, data in found.items() if data[0] in searched}


def sheets() -> None:
    """Numbered, shuffled lines without any name; the key goes to its own file."""
    key_file = WORK / "key.json"
    key = json.loads(key_file.read_text("utf-8")) if key_file.exists() else {}
    known = {tuple(entry) for entry in key.values()}
    fresh = [
        (city, find) for city, _, finds in candidates().values() for find in finds
        if (city, identity(find)) not in known
    ]
    random.shuffle(fresh)
    per_sheet = SHEET_COLUMNS * SHEET_ROWS
    for start in range(0, len(fresh), per_sheet):
        page = Image.new("RGB", (SHEET_COLUMNS * TILE, SHEET_ROWS * (TILE + 14)), "white")
        first = len(key) + 1
        for slot, (city, find) in enumerate(fresh[start:start + per_sheet]):
            left, top = slot % SHEET_COLUMNS * TILE, slot // SHEET_COLUMNS * (TILE + 14)
            page.paste(picture(find["street_preview"]), (left, top + 14))
            ImageDraw.Draw(page).text((left + 4, top + 2), str(len(key) + 1), fill="red")
            key[str(len(key) + 1)] = (city, identity(find))
        page.save(WORK / f"sheet-{first:04d}.png")
        print(WORK / f"sheet-{first:04d}.png")
    key_file.write_text(json.dumps(key), "utf-8")


def publish(answers_file: Path, routes_left: int) -> None:
    """Route what the reviewer named correctly; every outcome is kept for the next run."""
    answers = json.loads(answers_file.read_text("utf-8"))
    key = {tuple(entry): number for number, entry in json.loads((WORK / "key.json").read_text("utf-8")).items()}
    seen = {entry: answers[number].strip().casefold() for entry, number in key.items() if number in answers}
    log_file = WORK / "routed.json"
    routed = json.loads(log_file.read_text("utf-8")) if log_file.exists() else {}
    cities: dict[str, tuple[geo.LatLon, dict[str, dict]]] = {}
    unseen: Counter = Counter()
    searches: Counter = Counter()
    for city, center, finds in candidates().values():
        searches[city] += 1
        unseen[city] += sum((city, identity(find)) not in key for find in finds)
        cities.setdefault(city, (center, {}))[1].update({
            identity(find): find for find in finds
            if seen.get((city, identity(find))) in RECOGNISED_AS.get(find["shape"], ())
        })
    # Neighbouring towns share streets: one drawing is listed only once, in the larger town.
    everywhere: list[dict] = []
    for city, (center, finds) in sorted(cities.items(), key=lambda item: item[0] not in geocoder.MAJOR_HUNGARIAN_CITIES):
        target = OUTPUT / f"{slug(city)}.json"
        public = {identity(find) for find in json.loads(target.read_text("utf-8"))["finds"]} if target.exists() else set()
        kept: list[dict] = []
        outcomes: Counter = Counter({"waiting": unseen[city]} if unseen[city] else {})
        # Cities searched district by district have room for more of each shape.
        most = PER_SHAPE + searches[city] // 3
        # A published drawing keeps its place and its address, then those that already passed.
        order = sorted(finds, key=lambda name: (
            name in public, "find" in routed.get(f"{city} {name}", {}), finds[name]["likeness"],
        ), reverse=True)
        for name in order:
            find = finds[name]
            if sum(other["shape"] == find["shape"] for other in kept) >= most:
                continue
            if any(same_place(find, other) for other in everywhere):
                continue
            entry = f"{city} {name}"
            if entry not in routed:
                if routes_left < 2:
                    outcomes["waiting"] += 1
                    continue
                placement = find["placement"]
                result = measure(find["shape"], city, find["sport"], find["distance_km"], placement)
                routes_left -= 1
                if result is None:
                    # Often a busy provider: ask again in the next run.
                    outcomes["waiting"] += 1
                    continue
                shorter = without_dead_ends(placement, result["points"])
                if shorter:
                    again = measure(find["shape"], city, find["sport"], find["distance_km"], shorter)
                    routes_left -= 1
                    if again and not again["problems"]:
                        placement, result = shorter, again
                routed[entry] = {"problems": result["problems"]}
                if not result["problems"]:
                    routed[entry]["find"] = {
                        "shape": find["shape"], "sport": find["sport"], "distance_km": result["distance_km"],
                        "likeness": result["likeness"], "placement": placement,
                        "street_preview": sketch(result["points"]), "seen_as": seen[city, name],
                    }
                # Swapped in whole: a run stopped while writing must not lose the log.
                partial = log_file.with_suffix(".part")
                partial.write_text(json.dumps(routed, ensure_ascii=False), "utf-8")
                partial.replace(log_file)
            if "find" in routed[entry]:
                found = routed[entry]["find"]
                # A closer newcomer of the same length would take over a published address.
                if name not in public and any(
                    identity(other) in public and found["likeness"] > other["likeness"]
                    and all(found[part] == other[part] for part in ("shape", "sport", "distance_km")) for other in kept
                ):
                    continue
                kept.append(found)
                everywhere.append(found)
            outcomes["/".join(routed[entry]["problems"]) or "kept"] += 1
        print(f"{city}: {dict(outcomes)}, {routes_left} requests left", flush=True)
        if outcomes["waiting"]:
            continue
        kept.sort(key=lambda find: find["likeness"], reverse=True)
        if kept:
            target.write_text(json.dumps(
                {"city": city, "center": center, "finds": kept}, ensure_ascii=False, separators=(",", ":"),
            ), "utf-8")
        else:
            target.unlink(missing_ok=True)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    steps = parser.add_subparsers(dest="step", required=True)
    step = steps.add_parser("search")
    step.add_argument("cities", nargs="+")
    step.add_argument("--sport", choices=("run", "bike"), default="run")
    step.add_argument("--km", type=float, nargs="+", default=list(DISTANCES_KM))
    step.add_argument("--seconds", type=float, default=200, help="time for walking the placements of one place")
    steps.add_parser("sheets")
    step = steps.add_parser("publish")
    step.add_argument("answers", type=Path)
    step.add_argument("--routes", type=int, default=300, help="most Directions requests to spend")
    options = parser.parse_args()
    WORK.mkdir(parents=True, exist_ok=True)
    if options.step == "search":
        search(options.cities, options.sport, options.km, options.seconds)
    elif options.step == "sheets":
        sheets()
    else:
        publish(options.answers, options.routes)


if __name__ == "__main__":
    main()
