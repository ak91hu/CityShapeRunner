# HTTP API reference

The public service is a FastAPI application. Pydantic validates all JSON request bodies before route logic runs. The runtime publishes the authoritative, version-matched OpenAPI schema at `/openapi.json` and interactive Swagger UI at `/docs`.

This page describes the API exposed **by** Paceasso. For the services called **by the backend**—ORS, Nominatim, model providers, Cloudinary, Open-Meteo, and remote image hosts—see [External API integrations](external-apis.md).

## Cross-cutting behavior

### Base URL and content type

Local examples use `http://127.0.0.1:8000`. JSON endpoints expect `Content-Type: application/json` and return JSON. GPX/TCX exports are returned as strings inside successful JSON responses, not as separate download endpoints.

### Request correlation

Every HTTP response contains `X-Request-ID`. A caller may supply `X-Request-ID` when it contains at most 80 characters from `A-Z`, `a-z`, `0-9`, `.`, `_`, `:`, or `-`; otherwise the service generates a UUID. The same value is attached to structured logs and appears as `request_id` in main route responses.

### Standard error shape

FastAPI errors use:

```json
{
  "detail": "Human-readable explanation"
}
```

| Status | Meaning in this service |
| --- | --- |
| `409` | A state transition is invalid, for example accepting a route that is not street-routed |
| `422` | Pydantic validation failed, the prompt/reference/address is invalid, or domain input cannot be processed |
| `500` | Internal interpretation, generation, validation, or export failed |
| `502` | An optional upstream gallery service failed unexpectedly |
| `503` | Required routing/gallery configuration is missing or connected street routing is unavailable |

When Directions failure telemetry is available, a generation `503` distinguishes
connection/response failure, rejected route settings, provider request limits,
and provider authentication configuration. These messages keep the same `detail` contract and request
reference; raw provider responses and credentials are never included. Without
that evidence, the generic connected-route failure remains unchanged. Streamed
generation sends the same safe explanation in its terminal error event.

!!! warning "Safety boundary"

    Treat `503` from `/generate` or `/edit-route` as a hard failure. The service intentionally withholds GPX/TCX rather than returning straight segments across non-routable space.

## Endpoint summary

| Method | Path | Purpose | Main success |
| --- | --- | --- | --- |
| `GET` | `/health` | Liveness and optional gallery state | `200` |
| `POST` | `/interpret` | Preview the exact intent model used by generation | `200` |
| `POST` | `/generate` | Generate, route, score, and export candidate routes | `200` |
| `POST` | `/edit-route` | Re-route user control points and rebuild exports | `200` |
| `POST` | `/route-acceptance` | Audit an explicit user decision without storing geometry | `200` |
| `GET` | `/gallery` | List anonymous public map screenshots | `200` |
| `POST` | `/gallery` | Publish a confirmed screenshot | `200` |
| `POST` | `/gallery/delete` | Remove a published screenshot with its removal token | `200` |
| `POST` | `/mural-plan` | Split a route by distance across participants | `200` |
| `POST` | `/timed-readiness` | Evaluate time-aware readiness at a location | `200` |
| `POST` | `/inkproof-analysis` | Estimate whether GPS drift erases fine details | `200` |
| `POST` | `/art-rescue` | Compare recorded GPX sessions with planned ink | `200` |
| `POST` | `/recognition-repair` | Re-route from the strongest visual landmarks | `200` |
| `POST` | `/night-readiness` | Street-lighting and traffic exposure evidence | `200` |
| `POST` | `/street-finds` | Drawings the local streets already come close to | `200` |
| `GET` | `/drawings`, `/rajzok` | Public pages of the prepared drawings, English and Hungarian | `200` |
| `GET` | `/sitemap.xml` | Every public page | `200` |
| `POST` | `/route-landmarks` | Named sights within a corridor of the route | `200` |
| `POST` | `/accessibility-readiness` | Wheelchair, steps, and surface evidence for a route | `200` |
| `POST` | `/lesson-pack` | Classroom worksheet with lettered waypoints and bearings | `200` |
| `GET` | `/destinations` | Curated city art picks for inspiration | `200` |
| `GET` | `/occasions` | Date-aware drawing suggestions for gifts and holidays | `200` |

## Health

### `GET /health`

This endpoint does not call external routing or model providers.

```json
{
  "status": "ok",
  "service": "Paceasso",
  "version": "0.1.0",
  "gallery": { "configured": false }
}
```

Use it for container liveness. It proves the process can serve HTTP, not that ORS, LLM, Nominatim, or Cloudinary is healthy.

## Interpret a route idea

### `POST /interpret`

Uses the same `GenerateRequest` input and `IntentAgent` as `/generate`, but stops before placement and routing. It is designed for a low-cost confirmation step in the UI.

```json
{
  "prompt": "a heart run in Budapest, about 8 km",
  "start_address": "Heroes' Square, Budapest",
  "route_preferences": {
    "avoid_steps": true,
    "avoid_ferries": true,
    "avoid_fords": true,
    "prefer_quiet": false,
    "prefer_green": true
  }
}
```

The response includes normalized intent, `drawing_kind` (`template`, `custom`, `text`, or `suggestion`), applied defaults, confidence values, and any clarifications.
The web review step forwards this normalized `intent` as `intent_override` when
the user starts generation, so a second parse cannot change the reviewed fields.
If interpretation fails, generation can still parse the original prompt.

## Generate a street route

### `POST /generate`

#### Request

| Field | Type | Rules | Default |
| --- | --- | --- | --- |
| `prompt` | string | Required, 1–320 normalized characters, must contain an alphanumeric character | — |
| `intent_override` | object/null | Confirmed `shape`, `text`, `city`, `sport`, `distance_km`, `style`, or `suggest` correction | `null` |
| `start_point` | object/null | `latitude`, `longitude`, optional `label`; mutually exclusive with `start_address` | `null` |
| `start_address` | string/null | At most 180 characters; geocoded before generation | `null` |
| `start_direction_deg` | number/null | `0 <= value < 360` | `null` |
| `route_preferences` | object | Five booleans described below | all `false` |
| `reference_image_url` | HTTP(S) URL/null | Public image, at most 2,048 characters | `null` |

`intent_override.sport` is `run` or `bike`; `distance_km` is greater than zero and at most 500. `route_preferences` supports `avoid_steps`, `avoid_ferries`, `avoid_fords`, `prefer_quiet`, and `prefer_green`.

Example with a fixed start point:

```json
{
  "prompt": "draw the letter A by bike in Szeged, 18 km",
  "start_point": {
    "latitude": 46.253,
    "longitude": 20.1414,
    "label": "Selected meeting point"
  },
  "start_direction_deg": 90,
  "route_preferences": {
    "avoid_steps": true,
    "avoid_ferries": true,
    "avoid_fords": true,
    "prefer_quiet": true,
    "prefer_green": false
  }
}
```

#### Response groups

The response is intentionally rich because the client must explain and compare route quality:

| Group | Important fields | Meaning |
| --- | --- | --- |
| Identity | `request_id`, `prompt`, `intent` | Correlation and normalized request |
| Workflow | `workflow` | Run ID/status/mode, duration, per-step timing and routing-call counts, AI/fallback counters, and safe reason codes |
| Drawing | `shape`, `requested_shape`, `suggested_shape`, `fit_decision` | Selected contour and any substitution decision |
| Result | `distance_km`, `snapped`, `points_preview`, `ideal_preview`, `landmark_preview` | Routable geometry and reference geometry |
| Quality | `validation`, `route_verification`, `route_details`, `below_threshold` | Similarity, distance, closure, readiness, quality gates |
| Alternatives | `candidates`, `candidate_audit`, `candidate_summary`, `preflight_candidates`, `street_canvas` | Ranked street-routed candidates and placement evidence |
| Pipeline | `iterations`, `candidate_count`, `preflight_count`, `history`, `errors` | Generation/refinement trace |
| Export | `gpx`, `tcx`, `file_paths` | In-memory documents and optional persisted paths |
| Gallery | `gallery_publish_token` | Short-lived capability for publishing the rendered map, when configured |

Preview arrays are sampled for browser rendering and must not be treated as the complete export geometry. Use the returned GPX/TCX content for activity devices.

The `workflow` summary is operational metadata, not hidden model reasoning. It
does not contain prompts, raw model responses, exception messages, detailed
lifecycle events, or route geometry. `status=needs_review` describes the quality
outcome; `mode=deterministic` can also be the intentional fast path for a known
template or text shape.

#### Live progress on the same endpoint

Send `Accept: application/x-ndjson` to receive newline-delimited JSON while
the route is generated. The default `Accept: application/json` behavior and
request body remain unchanged. Stream messages have a `type` field:

- `progress`: actual workflow stage, attempt, status, elapsed milliseconds,
  screened placement count, and cumulative routing-request counts. During final
  polishing, `phase` retains the enclosing `polish.*` pass even when the nested
  stage is `snap` or `validation`; `phase_routing_requests` counts provider
  calls in that pass. The final
  `workflow.steps.metrics` also reports time and ORS calls per stage, including
  each `polish.*` pass.
- `preview`: the first Directions-routed, connected candidate's full street
  polyline and measured distance, marked `status=checking`. It is not a final
  selection and never contains GPX, TCX, or an export capability.
- `result`: the same validated `GenerateResponse` object as the JSON endpoint.
- `error`: a safe public `status` and `detail` if generation fails after the
  stream has begun. Streaming HTTP headers may already be `200`, so clients
  must handle this message instead of treating the status alone as success.

The stream uses `Cache-Control: no-store`; progress events never contain the
user's prompt, provider credentials, or unsnapped diagnostic geometry.

## Edit a route

### `POST /edit-route`

The editor sends geographic control points. The server must route them through ORS again; it never trusts the browser polyline as an exportable route.

```json
{
  "control_points": [[47.4979, 19.0402], [47.501, 19.052], [47.493, 19.057]],
  "reference_points": [[47.4979, 19.0402], [47.503, 19.05], [47.493, 19.057]],
  "sport": "run",
  "closed": false,
  "target_distance_km": 8,
  "name": "Edited heart",
  "shape_name": "heart",
  "route_preferences": {
    "avoid_steps": false,
    "avoid_ferries": true,
    "avoid_fords": true,
    "prefer_quiet": true,
    "prefer_green": false
  }
}
```

Constraints:

- `control_points`: 2–200 valid `[latitude, longitude]` pairs;
- `reference_points`: 0–500 pairs; when absent, control points are the similarity reference;
- names are non-blank and limited to 120/80 characters;
- `target_distance_km`, when present, is greater than zero and at most 500.

The response contains street-routed `points_preview`, distance, validation, verification, route details, GPX, optional TCX, and warnings. A routing mismatch is `503`; validation/export failures are `500`.

## Record explicit acceptance

### `POST /route-acceptance`

Records structured decision metadata in logs without retaining route geometry.

```json
{
  "generation_request_id": "request-id-from-generate",
  "route_id": "candidate-2",
  "shape_name": "heart",
  "automatic_checks_passed": false,
  "snapped": true,
  "failed_gates": ["shape fidelity"],
  "score": 0.78,
  "shape_fidelity": 0.68,
  "distance_km": 8.31
}
```

If `snapped` is false, the endpoint returns `409`. A successful response is `{"recorded": true}`.

## Anonymous screenshot gallery

### `GET /gallery`

Query parameters: `limit` is 1–50 (default 24), `cursor` is an optional opaque string. An unconfigured gallery is a normal `200` response:

```json
{"configured": false, "assets": [], "next_cursor": null}
```

Configured responses include each asset's original `image_url`, a compact
`thumbnail_url` for the gallery grid, and a larger optimized `preview_url` for
the viewer. The optimized Cloudinary variants preserve the complete map while
using bounded dimensions, automatic format negotiation, and automatic quality.
The listing is cached publicly for 30 seconds and can be served stale while it
is refreshed; publication and removal invalidate the server's local cache.

### `POST /gallery`

Requires `image_data_url` (100–8,000,000 characters), a server-issued `publish_token` (20–500 characters), and `confirm_public_location: true`. The confirmation is enforced by Pydantic.

### `POST /gallery/delete`

Requires a `public_id` matching `gps-art-gallery/<32 lowercase hex characters>` and the 64-character `removal_token` returned at publication. Configuration/token/image failures map to `503`, `403`, and `422`; unexpected Cloudinary failures map to `502`.

## GPS Art Intelligence endpoints

### `POST /mural-plan`

Splits 4–2,000 points by traveled distance among 2–24 participants. Supply either
the legacy numeric `participants` (equal sections) or `members`, a list of distinct
names (1–80 characters) and `max_distance_km` (0.05–500). If both are supplied,
the count must match. Named members receive proportional sections based on their
limits. Accepts `name`, `sport` (`run` for running/walking or `bike`), and
`route_preferences`.

`return_to_start: true` uses the routed drawing's start as the shared meeting
point. Separate provider-routed access/return legs count towards each limit.
Insufficient combined capacity, over-limit allocations, or a route too short to
produce all sections return `422`; provider failures or connection endpoints
missed by more than one metre return `503`. Splitting is proportional, not a
global allocation optimiser. At most one base routing call and two connector
calls per participant are made, excluding provider-internal retries.
Client disconnection stops subsequent event routing calls; an already-running
provider call retains its normal timeout. This also applies to recording rescue.

Returns `points_preview`, `meeting_point`, `travel_note`, and sections containing
`label`, `start`, `finish`, `art_distance_km`, `travel_distance_km`, total
`distance_km`, `max_distance_km`, drawing/travel previews and segmented `gpx`.
Unplanned travel is explicitly excluded when `return_to_start` is false.

### `POST /timed-readiness`

Accepts `latitude`, `longitude`, and ISO-8601 `departure_at`. A timestamp without a timezone is interpreted as UTC. Returns the readiness analysis from `tools/timed_readiness.py`.

### `POST /inkproof-analysis`

Accepts 4–5,000 points and `accuracy_m` from 3 to 50 (default 10). It estimates whether realistic GPS noise can erase route details.

### `POST /art-rescue`

Accepts 4–5,000 planned points, 1–24 named GPX recordings (each at most 2,000,000
characters), tolerance 5–100 metres, name, and sport. Malformed GPX/domain data,
more than 48 track segments, or more than 80,000 aggregate recording points
returns `422` before routing. Coverage/precision and recorded distances use the
original recordings. The combined GPX uses separately provider-routed recording
segments and is labelled as a street reconstruction, not proof of participation.
Missing segments include individually downloadable GPX; all exports retain
the fail-closed provider-routing requirement.

### `POST /recognition-repair`

Accepts 4–500 reference points, sport, closure flag, name, route preferences,
optional `shape_name` (1–80 characters) and `target_distance_km` (greater than 0,
at most 500). It extracts salient landmarks, falling back to a bounded
curvature-preserving guide when too few distinct anchors exist, then routes
through them. The full reference outline is validated using the same quality
gates as `/edit-route`. The response includes the repaired preview, guide points,
distance, recognition score, readiness, fresh `validation`, `route_verification`,
`route_details`, `below_recommended`, warnings, GPX, optional TCX and a fresh
`gallery_publish_token` when the gallery is configured. Unconnected
provider results return `503` without GPS files; degenerate guides return `422`.

### `GET /street-finds`

Returns `cities` with prepared drawings (`name`, number of `finds`), up to six
`featured` finds from different cities, and `anywhere`: whether this server can
also search places that were not prepared (`SHAPE_GRAPH_ENABLED`).

### `POST /street-finds`

Accepts exactly one of `place` (at most 180 characters) or `latitude` with
`longitude`, plus `sport` (`run` or `bike`) and `distance_km` (4–25).

Within 12 km of a prepared city it answers from stored finds (`ready: true`),
preferring those within 30% of the wanted distance. Each was routed through
Directions, passed every quality gate and had its line checked by an AI;
`seen_as` is the name given to it. Elsewhere, a server with `SHAPE_GRAPH_ENABLED=true`
compares the recognisable single-line templates with the OpenStreetMap streets
within 1.5 km and returns at most nine previews (`ready: false`).

Each find has `shape`, `label`, `likeness`, `strong`, `distance_km`, `away_km`,
the ideal `outline`, the `street_preview` and a `placement`, but no GPS files.
Pass `placement` as `map_placement` to `/generate`: its optional `street_guides`
(3–50 points on the drawing) are routed through Directions first and must pass
the normal quality gates; otherwise the usual placement search also runs.

Without a find, `finds` is empty and `nearest` names the closest city prepared
for that sport (`name`, `away_km`), or is `null`. An unknown place or an area
with too many streets returns `422`. Unavailable street data, a search that ran
out of time without a find, or a queue longer than 20 seconds returns `503`.
A prepared find also has `page`, the path of its public page.

### `GET /drawings`, `GET /rajzok`

HTML pages without JavaScript, in English and Hungarian: all prepared cities,
one city (`/drawings/szeged`) and one drawing
(`/drawings/szeged/heart-8-4-km`). A drawing's button opens the planner with
the same shared-find parameters that the planner's own links use; the planner
generates and checks the route at once, without another button. `/drawings/{city}/{drawing}.png` is the
1200×630 picture that chats and social networks show. Names come from the
stored finds; an address whose drawing was removed answers `404` with
`noindex` and the drawings that are ready.

### `POST /night-readiness`

Accepts 2–5,000 routed points. The route's padded bounding box is queried against public Overpass instances for highways with an explicit `lit` tag. Every ~25 m sample is assigned to its nearest tagged segment and aggregated into `lit_share`, `unlit_share`, `unknown_share`, a class-weighted `traffic_exposure` score with a `traffic_label`, and up to six map-ready unlit-stretch concerns. Boxes wider than 12 km diagonally, missing tag coverage, and failure of both Overpass instances return `available: false` instead of failing. Successful responses are cached per rounded bbox for ten minutes; `OVERPASS_BASE_URL`, `OVERPASS_FALLBACK_URL`, and `OVERPASS_USER_AGENT` configure the sources. `GEOCODE_OFFLINE=1` short-circuits the network lookup.

### `POST /route-landmarks`

Accepts 4–5,000 routed points and returns named OpenStreetMap tourism/historic attractions within 90 m of the line, ordered by kilometre offset and capped at 14. Duplicate names collapse; failure of both Overpass sources degrades to `available: false`.

### `POST /accessibility-readiness`

Accepts 2–5,000 routed points. The route's padded bounding box is queried against public Overpass instances and every ~25 m sample is assigned to its nearest tagged highway segment. The response reports honest shares of explicitly accessible, restricted, barrier (steps), unpaved, paved, and untagged ground, plus up to six map-ready barrier concerns of at least 30 m so the map can highlight exactly where a wheelchair user would be blocked. Sparse OSM tagging means an untagged street is unknown, not accessible; boxes wider than 12 km diagonally and failure of both Overpass sources return `available: false` instead of failing.

### `POST /lesson-pack`

Accepts 3–500 reference points, a closure flag (default true), a `title` (1–80 characters), and a `shape_name` (1–60 characters). It reduces the drawing to at most 12 lettered waypoints, each carrying its initial bearing as a 16-point compass name and metric leg length, cumulative distance, and the paper scale that fits the figure on an A4 worksheet. Routes shorter than 100 m or legs shorter than 20 m are merged or rejected with `422`; all values are deterministic and derived from the same guide the planner routes over.

### `GET /destinations`

Returns the curated destination catalogue for the composer's inspiration strip: each item carries `city` and a ready-to-use `shape_prompt` that resolves through the normal template fast path. No request body or query parameters.

### `GET /occasions`

Query `days_ahead` (1–365, default 60). Returns the deterministic occasion catalogue entries starting inside the window, soonest first: fixed national days (including 15 March, 20 August, and 23 October), computable movable feasts (Western Easter, Mother's/Children's/Father's Day, first Advent), and international dates. Each item carries `date`, `days_until`, and a `shape_prompt` that resolves through the normal template fast path.

## Compatibility guidance

- Generate clients from `/openapi.json` for exact schema details, but preserve unknown response fields for forward compatibility.
- Do not equate HTTP `200` with field readiness: inspect `route_verification`, `below_threshold`, and readiness warnings.
- Do not construct routes from `ideal_preview` or browser-edited lines. Only server-returned street-routed exports are eligible for use.
- Log the response `X-Request-ID` with client-side errors; it is the primary join key for production diagnosis.
