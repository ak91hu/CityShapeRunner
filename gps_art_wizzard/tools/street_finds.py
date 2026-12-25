"""Reverse GPS-art search: which drawings do these particular streets contain?

The usual flow picks a drawing and bends it onto a city. This module starts
from the street network instead. Every recognisable template is compared with
the real street directions around one point (oriented chamfer matching on a
raster), then the strongest placements are walked on the connected local graph
and measured with the same likeness components as a finished route.

A find is a *lead*, never an exportable route: ``/generate`` still routes the
chosen placement through Directions and applies every quality gate.
"""

from __future__ import annotations

import math
import time
from collections import Counter
from collections.abc import Collection
from dataclasses import dataclass
from functools import lru_cache

import numpy as np
import shapely
from shapely.geometry import MultiPoint

from ..quality import MAX_DISTANCE_ERROR_RATIO
from ..workflow_runtime import check_cancellation
from . import (
    geo,
    osm_data,
    shape_library,
    shape_recommender,
    shape_similarity,
    shape_uniqueness,
    street_graph,
)
from .silhouette_catalog import RECOGNISED_AS

_CELL_M = 20.0
_REACH_CELLS = 6  # 120 m, the planner's street-snap radius
_BINS = 12
_SAMPLES = 56
# People recognise upright drawings: beyond about 15 degrees a glass or a hat is lost.
_ROTATIONS = (0.0, -7.0, 7.0, -14.0, 14.0)
_SCALES = (0.9, 1.0, 1.1)
# Streets that already suit a drawing add far less than the planner's usual detour.
_STREET_FACTOR = 1.2
_CORRIDOR_M = 220.0
_GUIDE_GAP_M = 200.0
# A railway or lake can break the best-looking placement, so keep spares elsewhere.
_LEADS_PER_SHAPE = 4
_REFINED_PER_SHAPE = 10
_LEAD_SEPARATION_CELLS = 20
_COARSE_STEP_CELLS = 6
# Below this one part of the drawing is lost, so its spare placements are tried.
_GOOD_PART = 0.7
LIKENESS_PARTS = (
    "spatial_similarity", "coverage_similarity", "turning_similarity",
    "landmark_similarity", "reversal_similarity", "length_similarity", "extent_similarity",
)


@dataclass(frozen=True)
class StreetFind:
    shape: str
    center: geo.LatLon
    scale_m: float
    rotation_deg: float
    likeness: float
    weakest_part: float
    distance_km: float
    outline: list[geo.LatLon]
    street_path: list[geo.LatLon]
    character: float


@dataclass(frozen=True)
class StreetFindReport:
    finds: list[StreetFind]
    shapes_tested: int
    placements_tested: int
    complete: bool  # False when time ran out before every lead was walked


@dataclass(frozen=True)
class _Template:
    name: str
    path: tuple[geo.Pt, ...]
    closed: bool
    character: float


def _single_line(name: str) -> tuple[geo.Path, bool]:
    _, paths, closed = shape_library.SHAPES[name]()
    return geo.stitch_paths(geo.normalize_shape(paths)), closed


def outline_at(name: str, center: geo.LatLon, scale_m: float, rotation_deg: float) -> list[geo.LatLon]:
    """The ideal drawing on the map for one placement."""
    path, _ = _single_line(name)
    return geo.project_paths(geo.rotate_shape([path], math.radians(rotation_deg)), center[0], center[1], scale_m)


@lru_cache(maxsize=1)
def _templates() -> tuple[_Template, ...]:
    """Continuous drawings that a viewer can name from their outline alone.

    Plain geometry fits almost any grid and would win everywhere, and many
    older templates read as stars or blobs, so only recognised ones take part.
    """
    templates = []
    for name, profile in shape_recommender.shape_catalog_profiles().items():
        if name not in RECOGNISED_AS or profile.path_count != 1:
            continue
        path, closed = _single_line(name)
        hull = shapely.get_coordinates(MultiPoint(path).convex_hull).tolist()
        character = shape_uniqueness.contour_distance([path], [hull])
        templates.append(_Template(name, tuple(path), closed, min(0.3, character)))
    return tuple(templates)


def _direction_cost(graph: street_graph.StreetGraph, center: geo.LatLon, half_m: float) -> np.ndarray:
    """Cost volume ``[direction, y, x]`` of drawing one stroke over each cell.

    Same displacement and direction terms as ``contour_support``, precomputed
    once so that hundreds of thousands of placements become table lookups.
    """
    size = 2 * math.ceil(half_m / _CELL_M) + 1
    _, _, xy = graph.projection(center)
    segments = np.asarray([
        (xy[node], xy[edge.target]) for node, edges in graph.edges.items() for edge in edges
    ])
    reach2 = float((_REACH_CELLS + 1) ** 2)
    squared = np.full((_BINS, size, size), reach2, dtype=np.float32)
    if len(segments):
        starts, vectors = segments[:, 0], segments[:, 1] - segments[:, 0]
        lengths = np.hypot(vectors[:, 0], vectors[:, 1])
        near = (np.abs(starts).max(axis=1) < half_m + 500) & (lengths > 0)
        starts, vectors, lengths = starts[near], vectors[near], lengths[near]
        counts = np.ceil(lengths / _CELL_M).astype(int) + 1
        owner = np.repeat(np.arange(len(counts)), counts)
        step = np.arange(len(owner)) - np.repeat(np.cumsum(counts) - counts, counts)
        points = starts[owner] + vectors[owner] * (step / np.maximum(1, counts - 1)[owner])[:, None]
        cells = np.rint(points / _CELL_M).astype(int) + size // 2
        angles = np.arctan2(vectors[:, 1], vectors[:, 0]) % math.pi
        bins = np.rint(angles / math.pi * _BINS).astype(int)[owner] % _BINS
        inside = np.all((cells >= 0) & (cells < size), axis=1)
        squared[bins[inside], cells[inside, 1], cells[inside, 0]] = 0
    # Exact squared Euclidean distance up to the reach, one axis at a time and
    # one direction at a time: whole-volume copies would double the memory.
    for layer in squared:
        for source in (layer, layer.T):
            best = source.copy()
            for shift in range(1, _REACH_CELLS + 1):
                np.minimum(best[shift:], source[:-shift] + shift**2, out=best[shift:])
                np.minimum(best[:-shift], source[shift:] + shift**2, out=best[:-shift])
            source[:] = best
        np.minimum(layer / _REACH_CELLS**2, 1.0, out=layer)
        layer *= 3
    cost = np.full_like(squared, np.inf)
    for direction in range(_BINS):
        for other in range(_BINS):
            turn = np.float32(0.8 * (1 - abs(math.cos(math.pi * (direction - other) / _BINS))))
            np.minimum(cost[direction], squared[other] + turn, out=cost[direction])
    return cost


def _stroke_cells(outline: np.ndarray, scale_m: float, rotation_deg: float) -> tuple[np.ndarray, np.ndarray]:
    angle = math.radians(rotation_deg)
    turn = np.asarray(((math.cos(angle), math.sin(angle)), (-math.sin(angle), math.cos(angle))))
    points = shape_similarity.resample(outline @ turn * scale_m, _SAMPLES + 1)
    steps = np.diff(points, axis=0)
    directions = np.rint(np.arctan2(steps[:, 1], steps[:, 0]) % math.pi / math.pi * _BINS).astype(int) % _BINS
    return (points[1:] + points[:-1]) / 2 / _CELL_M, directions


def _placement_costs(cost: np.ndarray, cells: np.ndarray, directions: np.ndarray, positions: np.ndarray) -> np.ndarray:
    """Mean stroke cost plus its worst eighth: one missing side ruins a drawing."""
    middle = cost.shape[1] // 2
    grid = np.rint(cells).astype(int) + middle
    values = cost[directions[:, None], grid[:, 1:2] + positions[:, 1], grid[:, :1] + positions[:, 0]]
    worst = max(1, len(cells) // 8)
    return values.mean(axis=0) + 0.35 * np.partition(values, -worst, axis=0)[-worst:].mean(axis=0)


def _corridor(graph: street_graph.StreetGraph, outline: list[geo.LatLon], width_m: float) -> street_graph.StreetGraph:
    """Only the streets near one outline; walking the whole city is wasted work."""
    origin = outline[0]
    ids, coordinates, _ = graph.projection(origin, with_nodes=False)
    line = shape_similarity.resample(
        np.asarray([geo.latlon_to_unit(*point, *origin, 1) for point in outline]), 128,
    )
    low, high = line.min(axis=0) - width_m, line.max(axis=0) + width_m
    boxed = np.flatnonzero(np.all((coordinates >= low) & (coordinates <= high), axis=1))
    gaps = coordinates[boxed, None] - line
    near = boxed[np.min(np.sum(gaps * gaps, axis=2), axis=1) <= width_m**2]
    return _subgraph(graph, {ids[index] for index in near.tolist()})


def main_network(graph: street_graph.StreetGraph) -> street_graph.StreetGraph:
    """Drop park paths and yards that are islands without their pavements."""
    if not graph.components:
        return graph
    largest, _ = Counter(graph.components.values()).most_common(1)[0]
    return _subgraph(graph, {node for node, component in graph.components.items() if component == largest})


def _subgraph(graph: street_graph.StreetGraph, kept: set[int]) -> street_graph.StreetGraph:
    return street_graph.StreetGraph(
        {node: graph.nodes[node] for node in kept},
        {node: [edge for edge in graph.edges.get(node, ()) if edge.target in kept] for node in kept},
        graph.forbidden, graph.only, graph.revision, graph.components, graph.no_uturn, graph.only_uturn,
    )


def _without_spurs(path: list[geo.LatLon]) -> list[geo.LatLon]:
    """Cut dead-end detours: into a street and straight back out of it.

    The walk makes them to touch a guide beside its route. What remains is
    the same connected street route without them.
    """
    kept: list[geo.LatLon] = []
    for point in path:
        if len(kept) > 1 and kept[-2] == point:
            kept.pop()
        else:
            kept.append(point)
    if kept[0] == kept[-1]:
        while len(kept) > 4 and kept[1] == kept[-2]:
            kept = kept[1:-1]
    return kept


def _measure(graph, template, center, scale_m, rotation, target_m, seconds) -> StreetFind | None:
    outline = geo.project_paths(
        geo.rotate_shape([list(template.path)], math.radians(rotation)), center[0], center[1], scale_m,
    )
    line = np.asarray([geo.latlon_to_unit(lat, lon, center[0], center[1], 1) for lat, lon in outline])
    # A larger drawing needs longer strokes between guides and more room around them.
    reach = max(1.0, target_m / 10_000)
    count = max(8, round(geo.unit_path_length(line.tolist()) / (_GUIDE_GAP_M * reach)))
    guides = [geo.unit_to_latlon(x, y, center[0], center[1], 1) for x, y in shape_similarity.resample(line, count + 1)]
    proposal = street_graph.shape_route(
        _corridor(graph, outline, _CORRIDOR_M * reach), guides, target_m=target_m, closed=template.closed,
        seconds=seconds, max_expansions=60_000,
    )
    if proposal is None:
        return None
    path = _without_spurs(proposal.points)
    distance_m = geo.path_distance_m(path)
    if abs(distance_m / target_m - 1) > MAX_DISTANCE_ERROR_RATIO:
        return None
    likeness = shape_similarity.similarity_diagnostics_between_routes(outline, path)
    return StreetFind(
        shape=template.name, center=center, scale_m=scale_m, rotation_deg=rotation % 360,
        likeness=likeness.fidelity,
        weakest_part=min(getattr(likeness, part) for part in LIKENESS_PARTS),
        distance_km=distance_m / 1000, outline=outline, street_path=path,
        character=template.character,
    )


def search_area(center: geo.LatLon, distance_km: float, radius_m: float) -> tuple[float, float, float, float]:
    """Box that holds every drawing centred inside the search radius."""
    # Templates average about 3.5 unit lengths of outline; a street missing
    # beyond the edge only costs that placement its score.
    reach = radius_m + distance_km * 1000 / _STREET_FACTOR / 3.5 / 2 + _CORRIDOR_M
    south, west, north, east = osm_data.route_bbox([center], pad_m=reach)
    # Quantised outward so that nearby searches share one download.
    return (math.floor(south * 200) / 200, math.floor(west * 200) / 200,
            math.ceil(north * 200) / 200, math.ceil(east * 200) / 200)


@dataclass(frozen=True)
class Lead:
    """A placement whose strokes lie close to streets, before any walk."""

    cost: float
    template: _Template
    center: geo.LatLon
    scale_m: float
    rotation_deg: float


def find_leads(
    graph: street_graph.StreetGraph,
    center: geo.LatLon,
    *,
    distance_km: float,
    radius_m: float,
    positions: int = 1,
    refined: int = _REFINED_PER_SHAPE,
    per_shape: int = _LEADS_PER_SHAPE,
    names: Collection[str] | None = None,
) -> tuple[list[Lead], int]:
    """Placements worth walking, most promising first, and how many were compared.

    ``positions`` is how many separate places each size and angle may keep.
    ``names`` limits the walk to the requested templates.
    """
    templates = _templates()
    if names is not None:
        wanted = set(names)
        templates = tuple(template for template in templates if template.name in wanted)
    if not templates:
        return [], 0
    scales = {
        template.name: distance_km * 1000 / (geo.unit_path_length(list(template.path)) * _STREET_FACTOR)
        for template in templates
    }
    half_m = radius_m + max(scales.values()) * max(_SCALES) + _CELL_M
    cost = _direction_cost(graph, center, half_m)

    reach = int(radius_m / _CELL_M)
    axis = np.arange(-reach, reach + 1, _COARSE_STEP_CELLS)
    coarse = np.stack(np.meshgrid(axis, axis), axis=-1).reshape(-1, 2)
    coarse = coarse[np.hypot(coarse[:, 0], coarse[:, 1]) <= reach]
    axis = np.arange(-_COARSE_STEP_CELLS // 2, _COARSE_STEP_CELLS // 2 + 1)
    fine = np.stack(np.meshgrid(axis, axis), axis=-1).reshape(-1, 2)

    placements = 0
    leads: list[Lead] = []
    for template in templates:
        check_cancellation()
        outline = np.asarray(template.path)
        options = []
        for factor in _SCALES:
            for rotation in _ROTATIONS:
                scale_m = scales[template.name] * factor
                cells, directions = _stroke_cells(outline, scale_m, rotation)
                costs = _placement_costs(cost, cells, directions, coarse)
                placements += len(coarse)
                taken: list[np.ndarray] = []
                for best in np.argsort(costs, kind="stable"):
                    if any(np.hypot(*(coarse[best] - other)) < _LEAD_SEPARATION_CELLS for other in taken):
                        continue
                    taken.append(coarse[best])
                    options.append((float(costs[best]), coarse[best], scale_m, rotation, cells, directions))
                    if len(taken) == positions:
                        break
        # A few cells of grid offset can hide the right angle behind a wrong
        # one, so settle each promising option before comparing them.
        options.sort(key=lambda option: option[0])
        settled = []
        for _, position, scale_m, rotation, cells, directions in options[:refined]:
            nearby = fine + position
            costs = _placement_costs(cost, cells, directions, nearby)
            placements += len(nearby)
            best = int(np.argmin(costs))
            settled.append((float(costs[best]), nearby[best], scale_m, rotation))
        settled.sort(key=lambda option: option[0])
        chosen: list[np.ndarray] = []
        for value, position, scale_m, rotation in settled:
            if any(np.hypot(*(position - other)) < _LEAD_SEPARATION_CELLS for other in chosen):
                continue
            chosen.append(position)
            x, y = position * _CELL_M
            leads.append(Lead(
                value - template.character, template,
                geo.unit_to_latlon(x, y, *center, 1), scale_m, rotation,
            ))
            if len(chosen) == per_shape:
                break
    leads.sort(key=lambda lead: lead.cost)
    return leads, placements


def find_shapes(
    graph: street_graph.StreetGraph,
    center: geo.LatLon,
    *,
    distance_km: float,
    radius_m: float,
    limit: int = 6,
    seconds: float = 25.0,
    max_shapes: int = 24,
) -> StreetFindReport:
    """Rank the drawings the streets around ``center`` already come close to."""
    graph = main_network(graph)
    leads, placements = find_leads(graph, center, distance_km=distance_km, radius_m=radius_m)

    # The raster cannot see one-way streets, bridges or dead ends. Only a walk
    # on the connected graph decides which leads become finds.
    finds: dict[str, StreetFind] = {}
    # The walk's own budget: matching on a slow server must not use it up.
    deadline = time.monotonic() + seconds
    complete = True
    for lead in leads:
        name = lead.template.name
        known = finds.get(name)
        if known is not None and known.weakest_part >= _GOOD_PART:
            continue
        check_cancellation()
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            complete = False
            break
        if len(finds) == max_shapes:
            break
        found = _measure(
            graph, lead.template, lead.center, lead.scale_m, lead.rotation_deg, distance_km * 1000,
            min(3.0, remaining),
        )
        if found is not None and (known is None or _rank(found) > _rank(known)):
            finds[name] = found
    ranked = sorted(finds.values(), key=_rank, reverse=True)
    return StreetFindReport(ranked[:limit], len(_templates()), placements, complete)


def _rank(find: StreetFind) -> float:
    # Same balance as quality.route_quality_rank: overall likeness counts
    # twice, and one lost cue cannot hide behind a good average.
    return 2 * find.likeness + find.weakest_part + find.character
