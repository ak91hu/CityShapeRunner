"""Best-effort OpenStreetMap street context through public Overpass instances.

The module powers the night, accessibility, and landmark layers. Every lookup
is cached in-process by rounded bounding box and degrades to ``OsmUnavailable``
instead of failing a request: these layers are planning evidence, never a hard
dependency. The offline flag used by the geocoder also short-circuits network
access here so tests and air-gapped runs stay deterministic.
"""

from __future__ import annotations

import gzip
import hashlib
import json
import logging
import math
import os
import tempfile
import threading
import time
import zlib
from collections import OrderedDict
from pathlib import Path

import httpx

from .geo import haversine

logger = logging.getLogger(__name__)

_OVERPASS_URL = os.getenv("OVERPASS_BASE_URL", "https://overpass-api.de/api/interpreter")
_OVERPASS_FALLBACK_URL = os.getenv(
    "OVERPASS_FALLBACK_URL",
    "https://maps.mail.ru/osm/tools/overpass/api/interpreter",
)
# The public mirror's Apache rejects default library user agents with 406.
_USER_AGENT = os.getenv("OVERPASS_USER_AGENT", "GPSArtWizard/1.0")
_HEADERS = {"User-Agent": _USER_AGENT}
_TIMEOUT = httpx.Timeout(connect=3.0, read=11.0, write=3.0, pool=3.0)
_CACHE_MAX = 6
_CACHE_TTL_S = 600.0

_cache: OrderedDict[str, tuple[float, list[dict]]] = OrderedDict()
_cache_lock = threading.Lock()


class OsmUnavailable(RuntimeError):
    """Raised when OpenStreetMap context cannot be retrieved right now."""


def offline_mode() -> bool:
    """Share the geocoder's offline switch so tests never touch the network."""

    return bool(os.getenv("GEOCODE_OFFLINE"))


def route_bbox(
    points: list[tuple[float, float]],
    *,
    pad_m: float = 120.0,
) -> tuple[float, float, float, float]:
    """Return ``(south, west, north, east)`` padded around the route."""

    latitudes = [point[0] for point in points]
    longitudes = [point[1] for point in points]
    middle_lat = sum(latitudes) / len(latitudes)
    lat_pad = pad_m / 111_320.0
    lon_pad = pad_m / max(1.0, 111_320.0 * math.cos(math.radians(middle_lat)))
    south = min(latitudes) - lat_pad
    west = min(longitudes) - lon_pad
    north = max(latitudes) + lat_pad
    east = max(longitudes) + lon_pad
    return (south, west, north, east)


def bbox_span_km(bbox: tuple[float, float, float, float]) -> float:
    """Diagonal length of a ``(south, west, north, east)`` box in kilometres."""

    south, west, north, east = bbox
    return haversine(south, west, north, east) / 1000.0


def _cache_get(key: str) -> list[dict] | None:
    now = time.monotonic()
    with _cache_lock:
        entry = _cache.get(key)
        if entry is None:
            return None
        stored_at, elements = entry
        if now - stored_at > _CACHE_TTL_S:
            _cache.pop(key, None)
            return None
        _cache.move_to_end(key)
        return elements


def _cache_put(key: str, elements: list[dict]) -> None:
    now = time.monotonic()
    with _cache_lock:
        _cache[key] = (now, elements)
        _cache.move_to_end(key)
        while len(_cache) > _CACHE_MAX:
            _cache.popitem(last=False)


def clear_osm_cache() -> None:
    with _cache_lock:
        _cache.clear()


# Statuses a saturated public Overpass instance returns within a second.
_BUSY_STATUSES = frozenset({429, 502, 503, 504})
_BUSY_RETRY_WINDOW_S = 12.0


def overpass_query(
    query: str, *, cache_key: str | None = None, busy_retry_delays: tuple[float, ...] = (),
) -> list[dict]:
    """Run one Overpass QL query and return its raw elements.

    ``busy_retry_delays`` adds one round per delay, only while an instance
    reports that it is at capacity. Timeouts are never repeated.
    """

    if cache_key:
        cached = _cache_get(cache_key)
        if cached is not None:
            return cached
    if offline_mode():
        raise OsmUnavailable("OpenStreetMap context is disabled in offline mode.")
    endpoints = [_OVERPASS_URL]
    fallback = _OVERPASS_FALLBACK_URL.strip()
    if fallback and fallback != _OVERPASS_URL:
        endpoints.append(fallback)
    started = time.monotonic()
    for delay in (0.0, *busy_retry_delays):
        if delay:
            time.sleep(delay)
        busy = False
        for endpoint in endpoints:
            try:
                # These bounded QL statements fit comfortably in a URL. GET also
                # works through proxies that time out Overpass form POST requests.
                response = httpx.get(
                    endpoint,
                    params={"data": query},
                    headers=_HEADERS,
                    timeout=_TIMEOUT,
                )
                response.raise_for_status()
                payload = response.json()
                elements = payload.get("elements") if isinstance(payload, dict) else None
                if not isinstance(elements, list):
                    raise ValueError("Overpass response has no elements list")
                if "runtime error" in str(payload.get("remark", "")):
                    # A query that hits its limits still answers 200, with
                    # only the part of the map it had read by then.
                    raise ValueError("Overpass answer is incomplete")
            except (httpx.HTTPError, ValueError) as error:
                if isinstance(error, httpx.HTTPStatusError) and error.response.status_code in _BUSY_STATUSES:
                    busy = True
                logger.info("Overpass lookup failed at %s: %s", endpoint, type(error).__name__)
                continue
            if cache_key:
                _cache_put(cache_key, elements)
            return elements
        if not busy or time.monotonic() - started > _BUSY_RETRY_WINDOW_S:
            break
    raise OsmUnavailable("The OpenStreetMap context service is temporarily unavailable.")


_STREET_STORE = Path(tempfile.gettempdir()) / "paceasso-streets"
_STREET_STORE_TTL_S = 7 * 86_400.0
_STREET_STORE_FILES = 40


def street_network_query(query: str, *, cache_key: str) -> list[dict]:
    """``overpass_query`` for whole street networks, kept on disk for a week.

    These downloads take 10-50 seconds on the public instances and often meet
    a full queue, while the streets themselves barely change.
    """

    if offline_mode():
        return overpass_query(query, cache_key=cache_key)
    stored = _STREET_STORE / (hashlib.sha256(query.encode()).hexdigest() + ".json.gz")
    saved = None
    try:
        fresh = time.time() - stored.stat().st_mtime < _STREET_STORE_TTL_S
        saved = json.loads(gzip.decompress(stored.read_bytes()))
        if fresh and isinstance(saved, list):
            return saved
    except (OSError, EOFError, ValueError, zlib.error):
        pass
    try:
        elements = overpass_query(query, cache_key=cache_key, busy_retry_delays=(1.5, 3.0))
    except OsmUnavailable:
        if isinstance(saved, list):
            return saved  # An older street map beats none; Directions still decides.
        raise
    if not elements:
        return elements
    try:
        _STREET_STORE.mkdir(parents=True, exist_ok=True)
        partial = stored.with_suffix(f".{os.getpid()}.{threading.get_ident()}.tmp")
        partial.write_bytes(gzip.compress(json.dumps(elements).encode(), 5))
        partial.replace(stored)
        files = sorted(_STREET_STORE.glob("*.json.gz"), key=lambda path: path.stat().st_mtime)
        for old in files[:-_STREET_STORE_FILES]:
            old.unlink(missing_ok=True)
    except OSError as error:
        logger.info("Street network could not be stored: %s", type(error).__name__)
    return elements


def _bbox_clause(bbox: tuple[float, float, float, float]) -> str:
    south, west, north, east = bbox
    return f"({south:.5f},{west:.5f},{north:.5f},{east:.5f})"


def fetch_lit_highways(bbox: tuple[float, float, float, float]) -> list[dict]:
    """Highways with an explicit ``lit`` tag inside the box.

    Each entry keeps ``highway``, normalised ``lit`` and a ``points`` polyline
    taken from the Overpass ``geom`` output so no node resolution is needed.
    """

    clause = _bbox_clause(bbox)
    query = f'[out:json][timeout:25];way["highway"]["lit"]{clause};out tags geom;'
    cache_key = "lit:" + ":".join(f"{value:.4f}" for value in bbox)
    elements = overpass_query(query, cache_key=cache_key)
    ways: list[dict] = []
    for element in elements[:4_000]:
        tags = element.get("tags") or {}
        highway = tags.get("highway")
        geometry = element.get("geometry") or []
        points = [
            (float(node["lat"]), float(node["lon"]))
            for node in geometry
            if isinstance(node, dict)
            and isinstance(node.get("lat"), (int, float))
            and isinstance(node.get("lon"), (int, float))
        ]
        if not highway or len(points) < 2:
            continue
        ways.append(
            {
                "highway": str(highway),
                "lit": str(tags.get("lit", "")).strip().lower(),
                "points": points,
            }
        )
    return ways


def fetch_attractions(bbox: tuple[float, float, float, float]) -> list[dict]:
    """Named tourist, historic, and green attractions inside the box."""

    clause = _bbox_clause(bbox)
    query = (
        "[out:json][timeout:25];"
        "("
        f'node["tourism"~"^(attraction|artwork|museum|viewpoint|gallery)$"]{clause};'
        f'way["tourism"~"^(attraction|artwork|museum|viewpoint|gallery)$"]{clause};'
        f'node["historic"~"^(monument|memorial|castle|ruins|tower|city_gate)$"]{clause};'
        f'way["historic"~"^(monument|memorial|castle|ruins|tower|city_gate)$"]{clause};'
        ");"
        "out tags center;"
    )
    cache_key = "attractions:" + ":".join(f"{value:.4f}" for value in bbox)
    elements = overpass_query(query, cache_key=cache_key)
    places: list[dict] = []
    for element in elements[:2_000]:
        tags = element.get("tags") or {}
        name = str(tags.get("name", "")).strip()
        kind_tag = tags.get("tourism") or tags.get("historic")
        if not name or not kind_tag:
            continue
        position = element.get("center") or element
        lat = position.get("lat")
        lon = position.get("lon") or position.get("lng")
        if not isinstance(lat, (int, float)) or not isinstance(lon, (int, float)):
            continue
        places.append(
            {
                "name": name,
                "kind": str(kind_tag),
                "lat": float(lat),
                "lon": float(lon),
            }
        )
    return places


_UNPAVED_SURFACES = {
    "unpaved",
    "compacted",
    "gravel",
    "fine_gravel",
    "ground",
    "dirt",
    "earth",
    "grass",
    "sand",
    "mud",
    "woodchips",
}


def _accessibility_class(tags: dict) -> str:
    """Coarse wheelchair-relevant classification of one highway way."""

    if tags.get("highway") == "steps":
        return "steps"
    wheelchair = str(tags.get("wheelchair", "")).strip().lower()
    if wheelchair in {"no", "limited", "yes"}:
        return f"wheelchair_{wheelchair}"
    surface = str(tags.get("surface", "")).strip().lower()
    if surface in _UNPAVED_SURFACES:
        return "unpaved"
    if surface:
        return "paved"
    return "untagged"


def fetch_accessibility_ways(bbox: tuple[float, float, float, float]) -> list[dict]:
    """Highways with wheelchair, surface, or steps evidence inside the box."""

    clause = _bbox_clause(bbox)
    # The combined wheelchair/surface tag filters repeatedly time out on the
    # public Overpass instance. A bbox-scoped highway lookup is much cheaper;
    # discard ways without accessibility evidence before retaining geometry.
    query = f'[out:json][timeout:25];way["highway"]{clause};out tags geom;'
    cache_key = "accessibility:" + ":".join(f"{value:.4f}" for value in bbox)
    elements = overpass_query(query, cache_key=cache_key)
    ways: list[dict] = []
    seen_ids: set[str] = set()
    for element in elements[:4_000]:
        element_id = str(element.get("type", "way")) + str(element.get("id", ""))
        if element_id in seen_ids:
            continue
        tags = element.get("tags") or {}
        if not tags.get("highway"):
            continue
        if (
            "wheelchair" not in tags
            and "surface" not in tags
            and tags["highway"] != "steps"
        ):
            continue
        geometry = element.get("geometry") or []
        points = [
            (float(node["lat"]), float(node["lon"]))
            for node in geometry
            if isinstance(node, dict)
            and isinstance(node.get("lat"), (int, float))
            and isinstance(node.get("lon"), (int, float))
        ]
        if len(points) < 2:
            continue
        seen_ids.add(element_id)
        ways.append(
            {
                "highway": str(tags["highway"]),
                "class": _accessibility_class(tags),
                "points": points,
            }
        )
    return ways
