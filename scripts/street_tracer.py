"""Draw an outline on connected streets without any compulsory points on the way.

The web service walks from guide to guide, which is quick but dips into side
streets to touch them. A workstation can afford one continuous search over
(street corner, progress along the outline) that pays for distance from the
outline, for a wrong heading and for every turn.
"""

from __future__ import annotations

import heapq
import math

import numpy as np
import shapely

from gps_art_wizzard.tools import geo, shape_similarity, street_graph

try:  # Fifty times faster with ``pip install numba``; the drawings are the same.
    from numba import njit
except ImportError:
    def njit(function):
        return function

STEP_M = 20.0
WIDEST_M = 260.0
# Headings settle over this distance, so a kerb-sized wiggle is not a turn.
SETTLE_M = 25.0
SOFT_M = 60.0
GREED = 1.2


class StreetNet:
    """One graph without the bends that change nothing: chains keep a corner every 60 m or 6 m off the line."""

    def __init__(self, graph: street_graph.StreetGraph, origin: geo.LatLon):
        ids, coordinates, _ = graph.projection(origin, with_nodes=False)
        self.origin, self.nodes = origin, graph.nodes
        self.at = dict(zip(ids, map(tuple, coordinates.tolist()), strict=True))
        self.links: dict[int, list[tuple[int, float]]] = {}
        self.between: dict[tuple[int, int], list[int]] = {}
        out = {node: {edge.target for edge in edges if edge.target != node} for node, edges in graph.edges.items()}
        into: dict[int, set[int]] = {}
        for node, targets in out.items():
            for target in targets:
                into.setdefault(target, set()).add(node)
        bends = {node for node, targets in out.items() if len(targets) == 2 and into.get(node) == targets}
        for node in set(self.at) - bends:
            for target in out.get(node, ()):
                chain = [node, target]
                while chain[-1] in bends and chain[-1] != node:
                    chain.append(next(near for near in out[chain[-1]] if near != chain[-2]))
                # The same corners whichever way the chain is walked.
                turned = (chain[-1], chain[-2]) < (chain[0], chain[1])
                marks = self._corners(chain[::-1] if turned else chain)
                if turned:
                    marks = [len(chain) - 1 - mark for mark in reversed(marks)]
                for first, last in zip(marks, marks[1:], strict=False):
                    self._link(chain[first], chain[last], chain[first + 1:last])
        self.names = list(self.links)
        self.xy = np.asarray([self.at[node] for node in self.names]).reshape(-1, 2)

    def _corners(self, chain: list[int]) -> list[int]:
        marks = [0]
        while marks[-1] < len(chain) - 1:
            start = marks[-1]
            x, y = self.at[chain[start]]
            end = start + 1
            while end < len(chain) - 1:
                dx, dy = self.at[chain[end + 1]][0] - x, self.at[chain[end + 1]][1] - y
                length = math.hypot(dx, dy)
                if not 1 <= length <= 60 or any(
                    abs((self.at[node][0] - x) * dy - (self.at[node][1] - y) * dx) > 6 * length
                    for node in chain[start + 1:end + 1]
                ):
                    break
                end += 1
            marks.append(end)
        return marks

    def _link(self, first: int, last: int, between: list[int]) -> None:
        if first != last and (first, last) not in self.between:
            length = max(0.5, math.dist(self.at[first], self.at[last]))
            self.links.setdefault(first, []).append((last, length))
            self.between[first, last] = between


@njit
def _follow(first_link, targets, lengths, xs, ys, line_x, line_y, along_x, along_y,
            home, start, goal, closed, step, turn_m, most):
    """Cheapest walk over (street, progress); returns node indexes from the end back to the start."""
    bins = (goal - start) // 2 + 2
    costs = np.full(len(targets) * bins, np.inf, np.float32)
    parents = np.full(len(targets) * bins, -1, np.int32)
    # estimate, cost, state, node, previous node, progress, heading
    heap = [(0.0, 0.0, -1, home, -1, start, 0.0, 0.0)]
    looked = 0
    while heap:
        _, cost, state, node, previous, progress, heading_x, heading_y = heapq.heappop(heap)
        if state >= 0 and cost > costs[state] + 1e-2:
            continue
        x, y = xs[node], ys[node]
        if progress >= goal - 3 and state >= 0 and (
            node == home if closed else math.hypot(x - line_x[goal], y - line_y[goal]) < 70
        ):
            walk = [node]
            while parents[state] >= 0:
                state = parents[state]
                walk.append(targets[state // bins])
            walk.append(home)
            return walk
        looked += 1
        if looked > most:
            break
        for link in range(first_link[node], first_link[node + 1]):
            target, length = targets[link], lengths[link]
            if target == previous:
                continue
            tx, ty = xs[target], ys[target]
            ex, ey = (tx - x) / length, (ty - y) / length
            bend, new_x, new_y = 0.0, ex, ey
            if previous != -1:
                share = min(1.0, length / SETTLE_M)
                new_x = heading_x * (1 - share) + ex * share
                new_y = heading_y * (1 - share) + ey * share
                size = max(1e-9, math.hypot(new_x, new_y))
                new_x, new_y = new_x / size, new_y / size
                turned = math.atan2(heading_x * new_y - heading_y * new_x, heading_x * new_x + heading_y * new_y)
                bend = turn_m * abs(turned) / (math.pi / 2)
                if heading_x * ex + heading_y * ey < -0.77:
                    bend += 150.0
            # Keep pace with the outline, or skip a tip that no street reaches.
            paced = nearest = np.inf
            steady = skipping = progress
            for index in range(max(start, progress - 2), min(goal, progress + int(1.7 * length / step) + 20) + 1):
                gap = (line_x[index] - tx) ** 2 + (line_y[index] - ty) ** 2
                pace = gap + 0.7 * ((index - progress) * step - length) ** 2
                if pace < paced:
                    paced, steady = pace, index
                if gap < nearest:
                    nearest, skipping = gap, index
            for choice in range(2 if abs(steady - skipping) > 2 else 1):
                reached = skipping if choice else steady
                gap = (line_x[reached] - tx) ** 2 + (line_y[reached] - ty) ** 2
                if gap > WIDEST_M**2:
                    continue
                middle = (progress + reached) // 2
                gap += (line_x[middle] - (x + tx) / 2) ** 2 + (line_y[middle] - (y + ty) / 2) ** 2
                astray = 1 - ex * along_x[middle] - ey * along_y[middle]
                total = (
                    cost + bend + length * (1 + 2 * gap / SOFT_M**2 + 2 * astray)
                    + 1.2 * abs((reached - progress) * step - length)
                )
                following = link * bins + (reached - start) // 2
                if total < costs[following] - 1e-2:
                    costs[following] = total
                    parents[following] = state
                    heapq.heappush(heap, (
                        total + GREED * (goal - reached) * step, total, following, target, node, reached, new_x, new_y,
                    ))
    return [-1]


def trace(
    net: StreetNet, outline: list[geo.LatLon], *, closed: bool, turn_m: float, most: int = 300_000,
) -> list[geo.LatLon] | None:
    """The connected street route closest to the outline; ``turn_m`` is the detour one right angle is worth."""
    line = np.asarray([geo.latlon_to_unit(*point, *net.origin, 1) for point in outline])
    total = geo.unit_path_length(line.tolist())
    count = max(40, int(total / STEP_M))
    line = shape_similarity.resample(line, count + 1)
    boxed = np.flatnonzero(np.all(
        (net.xy >= line.min(axis=0) - WIDEST_M) & (net.xy <= line.max(axis=0) + WIDEST_M), axis=1,
    ))
    stroke, corners = shapely.LineString(line), shapely.points(net.xy[boxed])
    gaps = shapely.distance(corners, stroke)
    near = gaps <= WIDEST_M
    boxed, gaps, corners = boxed[near], gaps[near], corners[near]
    if len(boxed) < 8:
        return None
    names = [net.names[index] for index in boxed.tolist()]
    local = {node: index for index, node in enumerate(names)}
    first_link, targets, lengths = [0], [], []
    for node in names:
        for target, length in net.links[node]:
            if target in local:
                targets.append(local[target])
                lengths.append(length)
        first_link.append(len(targets))
    if not targets:
        return None
    # A closed drawing may start anywhere, so start where a corner lies on it.
    home = int((gaps if closed else np.hypot(*(net.xy[boxed] - line[0]).T)).argmin())
    start = round(shapely.line_locate_point(stroke, corners[home]) / total * count) % count if closed else 0
    if closed:
        line = np.vstack([line[:-1], line[:-1], line[:1]])
    heading = np.diff(line, axis=0)
    heading = np.vstack([heading, heading[-1:]])
    heading /= np.maximum(1e-9, np.hypot(*heading.T))[:, None]
    walk = _follow(
        np.asarray(first_link), np.asarray(targets), np.asarray(lengths), *(axis.copy() for axis in net.xy[boxed].T),
        *(axis.copy() for axis in line.T), *(axis.copy() for axis in heading.T),
        home, start, start + count, closed, total / count, turn_m, most,
    )
    if walk[0] < 0:
        return None
    route = [names[walk[-1]]]
    for index in walk[-2::-1]:
        route += [*net.between[route[-1], names[index]], names[index]]
    return [net.nodes[node] for node in route]
