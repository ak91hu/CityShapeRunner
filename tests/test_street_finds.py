"""Reverse search: the street network decides which drawing is offered."""

from __future__ import annotations

import gzip
import importlib.util
import json
import math
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest
from fastapi.testclient import TestClient

from gps_art_wizzard.agents.planning_agent import PlanningAgent
from gps_art_wizzard.api import niche
from gps_art_wizzard.config import GeocoderConfig, get_settings
from gps_art_wizzard.main import app
from gps_art_wizzard.state import Intent, MapPlacement, RoutePreferences, WorkflowState
from gps_art_wizzard.tools import (
    geo,
    geocoder,
    osm_data,
    ready_finds,
    shape_library,
    street_finds,
    street_graph,
)
from gps_art_wizzard.tools.silhouette_catalog import RECOGNISED_AS, SILHOUETTES

CENTER = (47.0, 19.0)
DISTANCE_KM = 8.0


def _street_elements(shape: str, *, east_m: float, first_id: int = 1) -> tuple[list[dict], tuple[float, float]]:
    """A town whose only streets trace one drawing beside the search point."""
    _, paths, _ = shape_library.SHAPES[shape]()
    path = geo.stitch_paths(geo.normalize_shape(paths))
    # The largest searched footprint: these ideal streets add no detours.
    scale = DISTANCE_KM * 1000 * max(street_finds._SCALES) / (
        geo.unit_path_length(path) * street_finds._STREET_FACTOR
    )
    middle = geo.unit_to_latlon(east_m, 0, *CENTER, 1)
    line = geo.project_paths([geo.densify_path(path, 60 / scale)], *middle, scale)
    ids = {}
    for point in line:
        ids.setdefault((round(point[0], 6), round(point[1], 6)), first_id + len(ids))
    nodes = [{"type": "node", "id": node, "lat": lat, "lon": lon} for (lat, lon), node in ids.items()]
    refs = [ids[round(lat, 6), round(lon, 6)] for lat, lon in line]
    way = {"type": "way", "id": first_id, "nodes": refs, "tags": {"highway": "residential"}}
    return [*nodes, way], middle


def test_streets_shaped_like_a_drawing_are_found_where_they_are():
    elements, middle = _street_elements("swan", east_m=600)
    report = street_finds.find_shapes(
        street_graph.build_graph(elements), CENTER, distance_km=DISTANCE_KM, radius_m=900,
    )
    best = report.finds[0]
    assert best.shape == "swan"
    assert geo.haversine(*best.center, *middle) < 120
    assert best.likeness > 0.85
    assert report.placements_tested > 10_000
    # Every previewed point is a real street node, not the ideal outline.
    streets = set(street_graph.build_graph(elements).nodes.values())
    assert set(best.street_path) <= streets


def test_disconnected_islands_do_not_become_finds():
    island, _ = _street_elements("swan", east_m=0)
    far = [
        {"type": "node", "id": 10_000 + index, "lat": 47.2 + index / 2000, "lon": 19.0}
        for index in range(len(island) + 5)
    ]
    road = {"type": "way", "id": 9, "nodes": [node["id"] for node in far], "tags": {"highway": "residential"}}
    report = street_finds.find_shapes(
        street_graph.build_graph([*island, *far, road]), CENTER, distance_km=DISTANCE_KM, radius_m=600,
    )
    assert report.finds == []


def test_offered_drawings_are_recognisable_outlines():
    names = {template.name for template in street_finds._templates()}
    assert {"heart", "swan", "hammer", "cat"} <= names
    assert not names & {"square", "circle", "teardrop", "watermelon_slice", "spider"}


def test_lead_search_can_be_limited_to_requested_shapes():
    elements, _ = _street_elements("penis", east_m=600)
    graph = street_graph.build_graph(elements)
    leads, _ = street_finds.find_leads(
        graph, CENTER, distance_km=DISTANCE_KM, radius_m=900, positions=1, refined=4,
        per_shape=1, names={"penis"},
    )
    assert {lead.template.name for lead in leads} == {"penis"}


def test_endpoint_returns_a_placement_the_generator_accepts(monkeypatch):
    elements, _ = _street_elements("swan", east_m=300)
    niche._search_streets.cache_clear()
    monkeypatch.setattr(niche.ready_finds, "finds_near", lambda *args: [])
    monkeypatch.setattr(
        niche.street_graph, "graph_for_area",
        lambda *args, **kwargs: street_graph.build_graph(elements),
    )
    response = TestClient(app).post(
        "/street-finds", json={"latitude": 47.0, "longitude": 19.0, "distance_km": DISTANCE_KM},
    )
    niche._search_streets.cache_clear()
    assert response.status_code == 200
    find = response.json()["finds"][0]
    assert find["shape"] == "swan" and find["strong"] is True
    assert "gpx" not in find
    MapPlacement(**find["placement"])
    from gps_art_wizzard.api.routes import GenerateRequest

    GenerateRequest(prompt="swan", map_placement=find["placement"])


@pytest.mark.parametrize("body", [
    {}, {"place": "  "}, {"latitude": 47}, {"place": "Szeged", "latitude": 47, "longitude": 19},
    {"place": "Szeged", "distance_km": 80},
])
def test_endpoint_needs_exactly_one_place_and_a_sane_distance(body):
    assert TestClient(app).post("/street-finds", json=body).status_code == 422


def test_endpoint_explains_missing_places_and_street_data(monkeypatch):
    niche._search_streets.cache_clear()
    monkeypatch.setenv("GEOCODE_OFFLINE", "1")
    client = TestClient(app)
    assert client.post("/street-finds", json={"place": "Nowhere at all"}).status_code == 422
    monkeypatch.setattr(niche.street_graph, "graph_for_area", lambda *args, **kwargs: None)
    busy = client.post("/street-finds", json={"latitude": 46.6, "longitude": 18.0})
    assert busy.status_code == 503
    assert "Try again" in busy.json()["detail"]


def test_address_with_a_city_name_is_not_replaced_by_the_city_centre(monkeypatch):
    monkeypatch.delenv("GEOCODE_OFFLINE", raising=False)
    asked = []

    def lookup(url, params, **kwargs):
        asked.append(params["q"])
        return httpx.Response(
            200, json=[{"lat": "47.5149", "lon": "19.0778", "display_name": "Hősök tere"}],
            request=httpx.Request("GET", url),
        )

    monkeypatch.setattr(geocoder.httpx, "get", lookup)
    square = geocoder.geocode_point("Hősök tere, Budapest")
    assert square is not None and (square.lat, square.lon) == (47.5149, 19.0778)
    assert asked == ["Hősök tere, Budapest"]
    assert geocoder.geocode_point("budapest").name == "Budapest"
    assert len(asked) == 1


def test_template_contact_address_is_never_sent(monkeypatch):
    monkeypatch.setenv("NOMINATIM_EMAIL", "you@example.com")
    assert GeocoderConfig().nominatim_email == ""
    monkeypatch.setenv("NOMINATIM_EMAIL", "ops@paceasso.test")
    assert GeocoderConfig().nominatim_email == "ops@paceasso.test"


def test_positioned_drawing_keeps_its_own_place_name(monkeypatch):
    monkeypatch.setenv("GEOCODE_OFFLINE", "1")
    state = WorkflowState(
        prompt="swan", intent=Intent(
            shape="swan", text=None, city="the chosen area", sport="run", distance_km=8, style=None,
        ),
        map_placement=MapPlacement(center_lat=46.25, center_lon=20.15, scale_m=2000, rotation_deg=0),
    )
    PlanningAgent().run(state)
    assert state.intent.city == "the chosen area"
    assert (state.plan.center_lat, state.plan.center_lon) == (46.25, 20.15)
    assert not state.errors


@pytest.fixture
def street_store(monkeypatch, tmp_path):
    monkeypatch.delenv("GEOCODE_OFFLINE", raising=False)
    monkeypatch.setattr(osm_data, "_STREET_STORE", tmp_path)
    monkeypatch.setattr(osm_data.time, "sleep", lambda _seconds: None)
    osm_data.clear_osm_cache()
    yield tmp_path
    osm_data.clear_osm_cache()


def _overpass(statuses: list[int]):
    calls = []

    def get(url, **kwargs):
        status = statuses[min(len(calls), len(statuses) - 1)]
        calls.append(status)
        return httpx.Response(status, json={"elements": [{"id": 7}]}, request=httpx.Request("GET", url))

    return get, calls


def test_busy_street_service_is_retried_then_kept_on_disk(monkeypatch, street_store):
    get, calls = _overpass([502, 504, 200])
    monkeypatch.setattr(osm_data.httpx, "get", get)
    assert osm_data.street_network_query("roads", cache_key="a") == [{"id": 7}]
    assert calls == [502, 504, 200]
    osm_data.clear_osm_cache()
    assert osm_data.street_network_query("roads", cache_key="a") == [{"id": 7}]
    assert len(calls) == 3


def test_outdated_streets_are_used_only_when_the_service_fails(monkeypatch, street_store):
    get, _ = _overpass([200])
    monkeypatch.setattr(osm_data.httpx, "get", get)
    osm_data.street_network_query("roads", cache_key="a")
    stored = next(street_store.glob("*.json.gz"))
    stored.write_bytes(gzip.compress(json.dumps([{"id": 1}]).encode()))
    monkeypatch.setattr(osm_data, "_STREET_STORE_TTL_S", -math.inf)
    osm_data.clear_osm_cache()
    failing, calls = _overpass([400])
    monkeypatch.setattr(osm_data.httpx, "get", failing)
    assert osm_data.street_network_query("roads", cache_key="a") == [{"id": 1}]
    assert calls == [400, 400]  # not a capacity problem, so no retry round
    monkeypatch.setattr(osm_data.httpx, "get", get)
    assert osm_data.street_network_query("roads", cache_key="a") == [{"id": 7}]


def _found_state(guides):
    return WorkflowState(
        prompt="swan",
        map_placement=MapPlacement(
            center_lat=47.0, center_lon=19.0, scale_m=2000, rotation_deg=0, street_guides=guides,
        ),
    )


@pytest.mark.parametrize(("found_score", "searched_score", "searches", "kept"), [
    (0.9, 0.95, 0, 0.9),   # a find that passes every gate needs no broad search
    (0.6, 0.95, 1, 0.95),  # a failed find never hides a better searched route
    (0.6, 0.5, 1, 0.6),    # and stays when the broad search does worse
])
def test_found_streets_are_measured_before_the_broad_search(
    monkeypatch, found_score, searched_score, searches, kept,
):
    from gps_art_wizzard.orchestrator import Orchestrator
    from gps_art_wizzard.state import RouteDraft, SnappedRoute, Validation

    guides = [(47.0, 19.0), (47.001, 19.0), (47.0, 19.001)]
    sent, ran = [], []

    def measured(state, score):
        parts = dict.fromkeys((
            "spatial_similarity", "coverage_similarity", "turning_similarity", "landmark_similarity",
            "reversal_similarity", "length_similarity", "extent_similarity",
        ), score)
        state.snapped = SnappedRoute(points=guides, total_distance_m=8000, snapped=True)
        state.validation = Validation(
            score=score, closure=1.0, distance_fit=1.0, shape_fidelity=score, on_roads=True, **parts,
        )

    class Node:
        def __init__(self, name):
            self.name = name

        def run(self, state):
            ran.append(self.name)
            if self.name == "placement":
                state.route_draft = RouteDraft(
                    center_lat=47, center_lon=19, scale_m=2000, rotation_deg=0, lat_offset_m=0,
                    lon_offset_m=0, simplify_tolerance=1, waypoints=guides, closed=True,
                )
            if self.name == "snap":
                sent.append((state.pending_direct_guides, state.pending_direct_guide_budget))
                state.pending_direct_guides = None
                measured(state, found_score)
            return state

    class Runtime:
        def instrument_nodes(self, nodes):
            return nodes

        def deadline_exceeded(self, **_kwargs):
            return True

        def run_step(self, *_args, **_kwargs):
            return None

        def finish(self, _state):
            return None

    names = ("intent", "planning", "shape", "placement", "preflight", "snap", "validation", "refinement", "export")
    planner = Orchestrator({name: Node(name) for name in names})
    monkeypatch.setattr(planner, "_measure_initial_placements", lambda state, *_: measured(state, searched_score))
    for name in ("_recover_unroutable_placement", "_evaluate_suggestion_candidates", "_evaluate_fallback_candidates"):
        monkeypatch.setattr(planner, name, lambda *_args, **_kwargs: None)
    state = planner._run_workflow(_found_state(guides), Runtime())
    assert sent == [(guides, 50)]
    assert ran.count("preflight") == searches
    assert state.validation.shape_fidelity == kept


def test_street_guides_must_lie_on_the_drawing():
    from pydantic import ValidationError

    from gps_art_wizzard.api.routes import MapPlacementRequest

    base = {"center_lat": 47, "center_lon": 19, "scale_m": 2000}
    near = [(47, 19), (47.001, 19), (47, 19.001)]
    assert MapPlacementRequest(**base, street_guides=near).street_guides == near
    for guides in ([*near, (48, 19)], [*near, (float("nan"), 19)], near[:2], near * 17):
        with pytest.raises(ValidationError):
            MapPlacementRequest(**base, street_guides=guides)


def _prepare(tmp_path, monkeypatch):
    placement = {
        "center_lat": 47.01, "center_lon": 19.0, "scale_m": 1500.0, "rotation_deg": 0.0, "search_radius_m": 200,
        "street_guides": [[47.0, 19.0], [47.001, 19.0], [47.0, 19.001]],
    }
    finds = [
        {"shape": shape, "sport": sport, "distance_km": km, "likeness": likeness, "seen_as": shape,
         "placement": placement, "street_preview": placement["street_guides"]}
        for shape, sport, km, likeness in (("cat", "run", 8.1, 0.9), ("heart", "run", 12.2, 0.95), ("swan", "bike", 20, 0.8))
    ]
    (tmp_path / "town.json").write_text(
        json.dumps({"city": "Town", "center": [47.0, 19.0], "complete": True, "finds": finds}), "utf-8",
    )
    monkeypatch.setattr(ready_finds, "_STORE", tmp_path)
    ready_finds._read_index.cache_clear()
    ready_finds._city.cache_clear()


@pytest.fixture
def small_server(tmp_path, monkeypatch):
    _prepare(tmp_path, monkeypatch)
    monkeypatch.setenv("SHAPE_GRAPH_ENABLED", "false")
    get_settings.cache_clear()
    monkeypatch.setattr(niche.street_graph, "graph_for_area", lambda *args, **kwargs: pytest.fail("loaded streets"))
    yield TestClient(app)
    get_settings.cache_clear()
    ready_finds._read_index.cache_clear()
    ready_finds._city.cache_clear()


def test_first_visitors_wait_for_one_reading_of_the_drawings(small_server, monkeypatch):
    read = []
    load = ready_finds._load

    def slow(path):
        read.append(path)
        time.sleep(0.05)
        return load(path)

    monkeypatch.setattr(ready_finds, "_load", slow)
    with ThreadPoolExecutor(4) as visitors:
        assert len({id(index) for index in visitors.map(lambda _: ready_finds._index(), range(4))}) == 1
    # Once for the index and once for its featured drawing.
    assert len(read) == 2


def test_the_server_reads_the_drawings_at_start_and_lists_them_without_their_files(small_server, tmp_path):
    with TestClient(app):
        pass
    (tmp_path / "town.json").unlink()
    with TestClient(app) as started:
        assert "/drawings/town/cat-8-1-km<" in started.get("/sitemap.xml").text
        assert started.get("/street-finds").json()["cities"] == [{"name": "Town", "finds": 3}]


def test_small_servers_answer_prepared_cities_without_loading_streets(small_server):
    from gps_art_wizzard.api.routes import GenerateRequest

    catalog = small_server.get("/street-finds").json()
    assert catalog["anywhere"] is False
    assert catalog["cities"] == [{"name": "Town", "finds": 3}]
    assert [find["shape"] for find in catalog["featured"]] == ["heart"]

    body = small_server.post("/street-finds", json={"latitude": 47.02, "longitude": 19, "distance_km": 8}).json()
    assert body["ready"] is True
    assert [find["shape"] for find in body["finds"]] == ["cat"]
    assert body["finds"][0]["away_km"] == 1.1
    assert "gpx" not in body["finds"][0]
    GenerateRequest(prompt="cat", map_placement=body["finds"][0]["placement"])

    any_length = small_server.post("/street-finds", json={"latitude": 47, "longitude": 19, "distance_km": 25})
    assert {find["shape"] for find in any_length.json()["finds"]} == {"cat", "heart"}


def test_small_servers_name_the_nearest_prepared_city(small_server):
    answer = small_server.post("/street-finds", json={"latitude": 47.4, "longitude": 19}).json()
    assert answer["finds"] == []
    assert answer["nearest"] == {"name": "Town", "away_km": 44}


def test_a_city_without_rides_sends_cyclists_to_one_with_rides(small_server, tmp_path):
    town = json.loads((tmp_path / "town.json").read_text("utf-8"))
    runs = [find for find in town["finds"] if find["sport"] == "run"]
    (tmp_path / "runville.json").write_text(
        json.dumps({**town, "city": "Runville", "center": [48.0, 19.0], "finds": runs}), "utf-8",
    )
    answer = small_server.post("/street-finds", json={"latitude": 48, "longitude": 19, "sport": "bike"}).json()
    assert answer["finds"] == []
    assert answer["nearest"] == {"name": "Town", "away_km": 111}


def test_repeated_shapes_follow_the_varied_ones(small_server, tmp_path):
    town = json.loads((tmp_path / "town.json").read_text("utf-8"))
    cat, heart, _ = town["finds"]
    (tmp_path / "town.json").write_text(json.dumps({**town, "finds": [heart, {**heart, "likeness": 0.94}, cat]}), "utf-8")
    finds = ready_finds.finds_near((47.0, 19.0), "run", 10)
    assert [find["shape"] for find in finds] == ["heart", "cat", "heart"]


def test_a_town_with_few_drawings_also_shows_its_neighbours(small_server, tmp_path):
    town = json.loads((tmp_path / "town.json").read_text("utf-8"))
    cat, heart, _ = town["finds"]
    (tmp_path / "town.json").write_text(json.dumps({**town, "finds": [heart]}), "utf-8")
    for name, latitude in (("Next", 47.05), ("Far", 47.2)):
        (tmp_path / f"{name}.json").write_text(json.dumps({"city": name, "center": [latitude, 19.0], "finds": [cat]}), "utf-8")
    assert [find["shape"] for find in ready_finds.finds_near((47.0, 19.0), "run", 10)] == ["heart", "cat"]


def test_a_prepared_town_is_found_by_name_without_a_lookup(small_server, monkeypatch):
    monkeypatch.setattr(geocoder, "geocode_point", lambda _place: pytest.fail("the town is already known"))
    name = ready_finds.cities()[0]["name"]
    answer = small_server.post("/street-finds", json={"place": f" {name.upper()} ", "sport": "run", "distance_km": 10})
    assert answer.json()["place"] == name


def test_every_stored_find_can_be_generated_and_shared():
    from gps_art_wizzard.api.routes import GenerateRequest

    for path in ready_finds._STORE.glob("*.json"):
        data = json.loads(path.read_text("utf-8"))
        assert data["finds"], path.name
        for find in data["finds"]:
            assert find["seen_as"] in RECOGNISED_AS[find["shape"]]
            assert 4 <= find["distance_km"] <= 25
            GenerateRequest(prompt=find["shape"], map_placement=find["placement"])


def test_dead_end_detours_are_cut_but_the_route_stays_connected():
    a, b, c, d, e = [(47 + index / 1000, 19.0) for index in range(5)]
    assert street_finds._without_spurs([a, b, c, d, c, b, e, a]) == [a, b, e, a]
    assert street_finds._without_spurs([a, b, c, d]) == [a, b, c, d]


def test_an_unroutable_find_leaves_earlier_warnings_in_place(monkeypatch):
    from types import SimpleNamespace

    from gps_art_wizzard.orchestrator import Orchestrator

    def unroutable(state, _nodes):
        state.errors.append("snap: ORS routing failed")
        state.validation = SimpleNamespace(on_roads=False)

    planner = Orchestrator({})
    monkeypatch.setattr(planner, "_measure_route_variants", unroutable)
    state = _found_state([(47.0, 19.0), (47.001, 19.0), (47.0, 19.001)])
    state.route_draft = SimpleNamespace()
    state.errors = ["geocoding: a warning"]
    assert planner._measure_found_streets(state, {}) is None
    assert state.errors == ["geocoding: a warning"]
    assert state.validation is None


def test_ai_silhouettes_are_clean_single_outlines():
    from shapely.geometry import Polygon

    for name, outline in SILHOUETTES.items():
        assert Polygon(outline).is_valid, name
        assert shape_library.SHAPES[name]()[0] == name
        assert name in RECOGNISED_AS
    assert RECOGNISED_AS.keys() == {template.name for template in street_finds._templates()}


@pytest.mark.parametrize(("prompt", "shape"), [
    ("egy hóember Győrben futva 8 km", "snowman"),
    ("rubber duck run in Vienna", "rubber_duck"),
    ("a heart route for a runner in Budapest", "heart"),
])
def test_ai_silhouettes_are_found_by_name(prompt, shape):
    assert shape_library.find_by_keyword(prompt)[0] == shape


def test_a_truncated_street_map_is_neither_used_nor_stored(monkeypatch, street_store):
    def get(url, **kwargs):
        return httpx.Response(
            200, json={"elements": [{"id": 7}], "remark": "runtime error: Query timed out in \"query\""},
            request=httpx.Request("GET", url),
        )

    monkeypatch.setattr(osm_data.httpx, "get", get)
    with pytest.raises(osm_data.OsmUnavailable):
        osm_data.street_network_query("roads", cache_key="a")
    assert list(street_store.iterdir()) == []


def test_a_slow_download_does_not_block_a_cached_region(monkeypatch):
    monkeypatch.delenv("SHAPE_GRAPH_SNAPSHOT", raising=False)
    get_settings.cache_clear()
    street_graph.clear_graph_cache()
    elements, _ = _street_elements("heart", east_m=0)
    downloading, finish = threading.Event(), threading.Event()

    def download(bbox, **_kwargs):
        if bbox[0] == 1.0:
            downloading.set()
            assert finish.wait(10)
        return elements

    monkeypatch.setattr(street_graph, "download_streets", download)
    prefs = RoutePreferences()
    cached = street_graph.graph_for_area((0.0, 0.0, 0.1, 0.1), "run", prefs)
    with ThreadPoolExecutor(2) as pool:
        slow = pool.submit(street_graph.graph_for_area, (1.0, 0.0, 1.1, 0.1), "run", prefs)
        try:
            assert downloading.wait(10)
            again = pool.submit(street_graph.graph_for_area, (0.0, 0.0, 0.1, 0.1), "run", prefs)
            assert again.result(timeout=5) is cached
        finally:
            finish.set()
        assert slow.result(timeout=10) is not None
    street_graph.clear_graph_cache()


@pytest.fixture
def searching_server(monkeypatch):
    niche._search_streets.cache_clear()
    street_graph.clear_graph_cache()
    monkeypatch.setenv("SHAPE_GRAPH_ENABLED", "true")
    monkeypatch.delenv("SHAPE_GRAPH_SNAPSHOT", raising=False)
    get_settings.cache_clear()
    yield TestClient(app)
    get_settings.cache_clear()
    niche._search_streets.cache_clear()
    street_graph.clear_graph_cache()


UNPREPARED = {"latitude": 46.6, "longitude": 18.0}


def test_an_area_with_too_many_streets_asks_for_a_shorter_distance(searching_server, monkeypatch):
    monkeypatch.setattr(street_graph, "download_streets", lambda *_args, **_kwargs: [{}] * 80_001)
    answer = searching_server.post("/street-finds", json=UNPREPARED)
    assert answer.status_code == 422
    assert "shorter distance" in answer.json()["detail"]
    # Route generation simply goes on without the optional graph.
    state = WorkflowState(prompt="x", intent=Intent(shape="heart", text=None, city="Szeged", sport="run", distance_km=8, style=None))
    monkeypatch.setenv("ORS_API_KEY", "test")
    monkeypatch.delenv("GEOCODE_OFFLINE", raising=False)
    get_settings.cache_clear()
    asked = []
    monkeypatch.setattr(street_graph, "graph_for_area", lambda *args: asked.append(args) or _raise_too_large())
    state.route_draft = SimpleNamespace(waypoints=[(46.25, 20.14), (46.26, 20.15)])
    assert street_graph.graph_for_state(state) is None
    assert len(asked) == 1


def _raise_too_large():
    raise street_graph.AreaTooLarge


def test_an_unfinished_search_is_not_remembered_as_no_drawings(searching_server, monkeypatch):
    monkeypatch.setattr(street_graph, "graph_for_area", lambda *_args, **_kwargs: object())
    reports = [
        street_finds.StreetFindReport([], 60, 10, complete=False),
        street_finds.StreetFindReport([], 60, 10, complete=True),
    ]
    monkeypatch.setattr(street_finds, "find_shapes", lambda *_args, **_kwargs: reports.pop(0))
    assert searching_server.post("/street-finds", json=UNPREPARED).status_code == 503
    assert searching_server.post("/street-finds", json=UNPREPARED).json()["finds"] == []


def test_waiting_searches_give_up_instead_of_holding_every_worker(searching_server, monkeypatch):
    monkeypatch.setattr(niche, "_FIND_WAIT_S", 0.01)
    with niche._find_slot:
        assert searching_server.post("/street-finds", json=UNPREPARED).status_code == 503


@pytest.fixture
def builder(monkeypatch, tmp_path):
    spec = importlib.util.spec_from_file_location(
        "build_street_finds", Path(__file__).parents[1] / "scripts" / "build_street_finds.py",
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    monkeypatch.setattr(module, "WORK", tmp_path)
    monkeypatch.setattr(module, "OUTPUT", tmp_path / "ready")
    module.OUTPUT.mkdir()
    return module


def _lead(shape, latitude, score=1.6):
    return {"shape": shape, "sport": "run", "distance_km": 8.0, "likeness": 0.9, "score": score,
            "street_preview": [[47, 19], [47.01, 19.01]],
            "placement": {"center_lat": latitude, "center_lon": 19.0, "scale_m": 1500.0, "rotation_deg": 0.0,
                          "street_guides": [[47.0, 19.0]] * 5}}


def _save_leads(folder, *leads):
    (folder / "town.run-8.json").write_text(json.dumps({"city": "Town", "center": [47, 19], "leads": leads}), "utf-8")


def test_review_answers_stay_with_their_drawing_after_a_new_search(builder, monkeypatch, tmp_path):
    _save_leads(tmp_path, _lead("cat", 47.0))
    builder.sheets()
    _save_leads(tmp_path, _lead("cat", 47.5, 1.7), _lead("cat", 47.0))
    (tmp_path / "answers.txt").write_text(json.dumps({"1": "cat"}), "utf-8")
    routed = []

    def measure(shape, _city, _sport, distance_km, placement):
        routed.append(placement["center_lat"])
        return {"problems": [], "points": [(47.0, 19.0), (47.0, 19.02), (47.02, 19.02), (47.0, 19.0)],
                "likeness": 0.8, "distance_km": distance_km}

    monkeypatch.setattr(builder, "measure", measure)
    builder.publish(tmp_path / "answers.txt", 10)
    assert not (tmp_path / "ready" / "town.json").exists(), "a drawing nobody has looked at yet holds the city back"
    builder.sheets()
    builder.publish(tmp_path / "answers.txt", 10)
    kept = json.loads((tmp_path / "ready" / "town.json").read_text("utf-8"))["finds"]
    assert [find["placement"]["center_lat"] for find in kept] == [47.0]
    assert routed == [47.0], "a finished measurement must not be paid for twice"


def test_a_drawing_that_fails_the_production_gates_is_not_published(builder, monkeypatch, tmp_path):
    _save_leads(tmp_path, _lead("cat", 47.0))
    builder.sheets()
    (tmp_path / "answers.txt").write_text(json.dumps({"1": "cat"}), "utf-8")
    monkeypatch.setattr(builder, "measure", lambda *_args: {
        "problems": ["turns"], "points": [(47.0, 19.0), (47.0, 19.02), (47.02, 19.02), (47.0, 19.0)],
        "likeness": 0.8, "distance_km": 8.0,
    })
    builder.publish(tmp_path / "answers.txt", 10)
    assert not (tmp_path / "ready" / "town.json").exists()


def _line(*corners):
    return [geo.unit_to_latlon(x, y, 47.0, 19.0, 1) for x, y in corners]


def test_only_lines_that_are_easy_to_follow_are_kept(builder):
    square = _line((0, 0), (1000, 0), (1000, 1000), (0, 1000), (0, 0))
    dead_ends = _line((0, 0), (500, 0), (500, -200), (500, 0), (1000, 0), (1000, 500), (1200, 500), (1000, 500),
                      (1000, 1000), (0, 1000), (0, 0))
    staircase = _line(*((step // 2 * 60, (step + 1) // 2 * 60) for step in range(40)))
    there_and_back = _line((0, 0), (1000, 0), (1000, 30), (1000, 0), (0, 0))
    eight = _line((0, 0), (1000, 0), (1000, 500), (0, 500), (0, 1000), (500, 1000), (500, 200), (0, 200), (0, 0))
    assert builder.hard_to_follow(square) is None
    assert builder.hard_to_follow(eight) == "crossed"
    assert builder.hard_to_follow(dead_ends) == "turnarounds"
    assert builder.hard_to_follow(staircase) == "turns"
    assert builder.hard_to_follow(there_and_back) in {"retraced", "turnarounds"}


@pytest.mark.parametrize(("tags", "problem"), [
    ({"highway": "residential"}, None),
    ({"highway": "secondary", "sidewalk": "both", "maxspeed": "70"}, None),
    ({"highway": "secondary", "sidewalk": "no"}, "main road"),
    ({"highway": "secondary", "maxspeed": "90"}, "main road"),
    ({"highway": "track"}, "rough ground"),
    ({"highway": "path", "informal": "yes"}, "off street"),
    ({"highway": "footway", "indoor": "yes"}, "off street"),
    ({"highway": "footway", "indoor": "yes", "tunnel": "yes"}, None),
])
def test_unpleasant_streets_are_left_out(builder, tags, problem):
    line = _line((0, 0), (1000, 0))
    nodes = [{"type": "node", "id": number, "lat": lat, "lon": lon} for number, (lat, lon) in enumerate(line)]
    streets = builder.Pavements([*nodes, {"type": "way", "id": 9, "nodes": [0, 1], "tags": tags}])
    assert streets.unpleasant(line) == problem


def _grid(size, block_m, missing=()):
    """A town of square blocks, optionally without some corners."""
    place = {(x, y): number for number, (x, y) in enumerate(
        ((x, y) for x in range(size) for y in range(size) if (x, y) not in missing), start=1)}
    corners = _line(*((x * block_m, y * block_m) for x, y in place))
    nodes = [{"type": "node", "id": number, "lat": lat, "lon": lon}
             for number, (lat, lon) in zip(place.values(), corners, strict=True)]
    ways = [{"type": "way", "id": 10_000 + index, "nodes": [place[one], place[other]], "tags": {"highway": "residential"}}
            for index, (one, other) in enumerate(
                (one, other) for one in place for other in ((one[0] + 1, one[1]), (one[0], one[1] + 1)) if other in place)]
    return street_graph.build_graph([*nodes, *ways])


def _traced(builder, graph, outline):
    net = builder.street_tracer.StreetNet(graph, outline[0])
    path = builder.street_tracer.trace(net, outline, closed=outline[0] == outline[-1], turn_m=100.0)
    assert path is not None
    neighbours = {(graph.nodes[node], graph.nodes[edge.target]) for node, edges in graph.edges.items() for edge in edges}
    assert all(step in neighbours for step in zip(path, path[1:], strict=False)), "every step is a mapped street"
    return path


def test_a_traced_drawing_is_calm_and_stays_on_connected_streets(builder):
    outline = _line((210, 190), (790, 215), (810, 780), (190, 810), (210, 190))
    path = _traced(builder, _grid(11, 100), outline)
    assert path[0] == path[-1]
    assert geo.path_distance_m(path) == pytest.approx(2400, abs=1)
    assert len(builder.turns_of(builder.metric_line(path))) <= 4


def test_a_tip_without_streets_is_cut_off_instead_of_visited(builder):
    # The upper right corner of the square lies in a field.
    field = {(x, y) for x in range(8, 11) for y in range(8, 11)}
    outline = _line((200, 200), (800, 200), (800, 800), (200, 800), (200, 200))
    path = _traced(builder, _grid(11, 100, field), outline)
    assert path[0] == path[-1]
    assert len(set(path)) == len(path) - 1, "no street is walked twice"
    assert geo.path_distance_m(path) == pytest.approx(2400, abs=1)


def test_simplified_bends_come_back_in_the_route(builder):
    bend = _line((0, 0), (25, 1), (50, 0), (75, 40), (100, 0))
    nodes = [{"type": "node", "id": number, "lat": lat, "lon": lon} for number, (lat, lon) in enumerate(bend, start=1)]
    graph = street_graph.build_graph([*nodes, {"type": "way", "id": 9, "nodes": [1, 2, 3, 4, 5], "tags": {"highway": "residential"}}])
    net = builder.street_tracer.StreetNet(graph, bend[0])
    walked, node = [1], 1
    while node != 5:
        node, _ = max(net.links[node])
        walked += [*net.between[walked[-1], node], node]
    assert walked == [1, 2, 3, 4, 5]
    assert net.between == {(1, 3): [2], (3, 1): [2], (3, 4): [], (4, 3): [], (4, 5): [], (5, 4): []}
