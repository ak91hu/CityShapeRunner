# Configuration reference

For endpoint-level payloads, authentication paths, timeout/retry behavior, and provider usage policies behind these settings, see [External API integrations](external-apis.md).

Configuration is loaded when the Python process imports the application. Local `.env` values are loaded by `python-dotenv`; deployment platforms normally inject the same names as environment variables.

## Precedence and lifecycle

For workflow and routing settings, effective values follow this precedence:

1. environment variable or `.env` value;
2. matching `config/settings.yaml` overlay;
3. hard-coded dataclass default in `gps_art_wizzard/config.py`.

The YAML loader currently applies only the `workflow` and `routing` sections. Provider, geocoder, server, export, gallery, and logging values are environment-driven. `get_settings()` is cached, so tests that modify configuration after first access must clear the cache; production changes require a process restart.

!!! note

    Defaults below describe the checked-in application, including `config/settings.yaml`. A hosting environment may override them.

## LLM providers

At least one LLM provider improves custom free-text drawing and semantic verification. The route pipeline retains deterministic behavior without a hosted model, but cannot create a usable GPS export without street routing.

| Variable | Repository default | Description |
| --- | --- | --- |
| `LLM_PROVIDER` | `auto` in code; example uses `opencode` | Primary provider: `opencode`, `openai`, `anthropic`, `ollama`, or automatic selection |
| `LLM_FALLBACK` | `opencode,anthropic,openai,ollama` | Comma-separated fallback sequence |
| `GROQ_API_KEY` | empty | Optional Groq credential; enables Groq first for half of anonymous browser cohorts, even when absent from `LLM_FALLBACK` |
| `GROQ_MODEL` | `openai/gpt-oss-120b` | Groq text model, independent of `LLM_MODEL`; JSON object mode with application schema/geometry validation |
| `LLM_USAGE_MODE` | `balanced` in code; production image uses `essential` | `essential` skips model-based intent, planning, image review, and route review; only unknown custom-shape generation may call a model |
| `LLM_MODEL` | empty | General model ID when no provider-specific model is set |
| `OPENCODE_MODEL` | adapter defaults to `gpt-6-luna`; production image sets it explicitly | OpenCode model override |
| `OPENAI_MODEL` | empty | OpenAI model override |
| `ANTHROPIC_MODEL` | empty | Anthropic model override |
| `OLLAMA_MODEL` | empty | Ollama model override |
| `OPENCODE_STRUCTURED_MODEL` | `gpt-6-luna` | Model used for strict-schema and image jobs through OpenCode Responses |
| `LLM_TEMPERATURE` | `0.2` | Sampling temperature |
| `LLM_MAX_TOKENS` | `2048` | Provider output-token budget |
| `OPENCODE_API_KEY` | empty | Server-side OpenCode credential |
| `OPENCODE_TRANSPORT` | `api` | Direct remote API; optional `cli` uses the embedded loopback server with a separately configured free-tier model |
| `OPENCODE_SERVER_URL` | `http://127.0.0.1:4097` | Loopback-only OpenCode server URL used by the CLI transport |
| `OPENCODE_SERVER_AUTOSTART` | `true` in code; production image uses `false` | Start the embedded CLI server with the web process. Keep disabled on the 256 MB Northflank Sandbox; deterministic generation remains available. |
| `OPENAI_API_KEY` | empty | Server-side OpenAI credential |
| `ANTHROPIC_API_KEY` | empty | Server-side Anthropic credential |
| `OPENCODE_BASE_URL` | `https://opencode.ai/inference/openai/v1` | OpenAI-compatible OpenCode base URL |
| `OLLAMA_BASE_URL` | `http://localhost:11434` in code | Local Ollama endpoint; production image explicitly clears it unless configured |

Provider-specific model IDs take precedence over `LLM_MODEL` for their provider. This prevents a fallback provider from receiving another provider's incompatible model name.

The Northflank image's 256 MB profile uses `essential`, one custom shape
candidate, and deterministic semantic/route checks. Its embedded OpenCode
server is not autostarted because the resident CLI and web process exceed the
reliable resource envelope. OpenCode/GPT-6 Luna and Groq both use remote APIs.
GPT models use Responses for plain text as well as schema/image calls, with
low reasoning effort and no unsupported temperature argument. The existing
workflow deadline and call budget apply to both providers.

## Street routing

| Variable | Effective default | Description |
| --- | --- | --- |
| `ORS_API_KEY` | empty | OpenRouteService credential; required for selectable routes and GPX/TCX output |
| `ORS_BASE_URL` | `https://api.heigit.org/openrouteservice` | ORS API root |
| `ORS_SNAP_RADIUS_M` | `120` | Maximum matching radius for guide points |
| `ORS_CONTINUE_STRAIGHT` | `false` | Whether intermediate points forbid U-turns; GPS-art cusps generally require `false` |
| `ORS_PREFERENCE` | `shortest` from YAML | Routing preference; supported values depend on ORS, normally `recommended` or `shortest` |

Do not increase `ORS_SNAP_RADIUS_M` merely to make a failing route succeed. A large radius can move strokes far from the intended drawing. The preflight stage exists to search better placements before spending full Directions calls.

## Geocoding

| Variable | Default | Description |
| --- | --- | --- |
| `NOMINATIM_BASE_URL` | `https://nominatim.openstreetmap.org` | Nominatim endpoint |
| `NOMINATIM_EMAIL` | empty | Contact email sent for responsible public-service usage. Template addresses such as `you@example.com` are ignored, because Nominatim rejects them with HTTP 403 |
| `GEOCODE_OFFLINE` | unset | Any non-empty value enables deterministic/offline geocoding behavior used by automated tests |

`GEOCODE_OFFLINE` is a test/development switch, not a production substitute for resolving arbitrary addresses and cities.

## OpenStreetMap context (night readiness and landmarks)

| Variable | Effective default | Description |
| --- | --- | --- |
| `OVERPASS_BASE_URL` | `https://overpass-api.de/api/interpreter` | Primary public Overpass endpoint for lighting, accessibility and landmarks |
| `OVERPASS_FALLBACK_URL` | `https://maps.mail.ru/osm/tools/overpass/api/interpreter` | Second public endpoint tried when the primary lookup fails; set empty to disable |
| `OVERPASS_USER_AGENT` | `GPSArtWizard/1.0` | User agent for Overpass; the mirror rejects default library user agents with HTTP 406 |

All three layers are optional and best effort: an outage of both Overpass endpoints degrades the
response to `available: false` and never blocks generation. `GEOCODE_OFFLINE`
also short-circuits these lookups so offline tests stay deterministic.
Responses are cached in-process per rounded bounding box for ten minutes.

## Workflow and quality

| Variable | Effective default | Description |
| --- | --- | --- |
| `MAX_REFINEMENT_ITERATIONS` | `8` in YAML; `6` without YAML | Base refinement budget; completed initial alternatives count against it, while extra creative finalists retain up to two additional slots within the full workflow deadline |
| `VALIDATION_SCORE_THRESHOLD` | `0.72` | Composite quality threshold |
| `DEFAULT_SPORT` | `run` | Sport applied when the prompt omits it |
| `DEFAULT_CITY` | `Budapest` | City applied when the prompt omits it |
| `DEFAULT_RUN_DISTANCE_KM` | `8` | Default run distance |
| `DEFAULT_BIKE_DISTANCE_KM` | `20` | Default bike distance |
| `PREFLIGHT_ENABLED` | `true` | Enables coarse-to-fine street-fit search |
| `PREFLIGHT_MAX_PLACEMENTS` | `180` | Established placement budget before full routing; production image uses `90` |
| `PREFLIGHT_CREATIVE_PLACEMENTS` | `90` | Additional seeded placement budget; optional street-graph evidence guides this family |
| `PREFLIGHT_SHORTLIST` | `7` | Established finalists retained for routing; production image uses `4` |
| `INITIAL_PLACEMENT_CANDIDATES` | `3` | Initial measured placements; permits up to two additional creative finalists |
| `PREFLIGHT_GUIDE_POINTS` | `18` | Sample count used for preflight snapping |
| `AI_SHAPE_VERIFIER_ENABLED` | `true` | Enables rendered semantic review for free-text shapes |
| `AI_SHAPE_MIN_SEMANTIC_SCORE` | `0.68` | Minimum semantic cue score |
| `AI_SHAPE_MAX_CANDIDATES` | `4` | Maximum generated drawing alternatives |
| `AI_ROUTE_VERIFIER_ENABLED` | `true` | Enables optional model review of final route images |
| `WORKFLOW_MAX_DURATION_SECONDS` | `175` | Advisory run deadline; later optional model calls use deterministic fallback |
| `WORKFLOW_MAX_LLM_CALLS` | `8`; production essential profile uses `-1` | Maximum actual provider invocations in one generation; `-1` disables only the call-count quota, while `0` disables model calls |
| `WORKFLOW_MAX_TRACE_EVENTS` | `256` | Maximum stored lifecycle events per generation |

The YAML file also defines sport bounds (`run: 3–60 km`, `bike: 10–200 km`) and `min_shape_fidelity: 0.7`; these currently have no direct environment-variable counterpart.

Performance tuning must preserve the routing and quality contract. Reducing `PREFLIGHT_MAX_PLACEMENTS`, `PREFLIGHT_SHORTLIST`, candidate count, or refinement iterations saves upstream calls but reduces search breadth. Benchmark representative cities and inspect fidelity, distance fit, closure, connected geometry, and failure rate before deploying a change.

The workflow deadline does not interrupt deterministic routing or quality
checks. It prevents new optional AI calls so the pipeline can finish its safety
decision. See [Production AI workflow](../architecture/ai-workflow.md) for lifecycle status,
fallback, telemetry, and release guidance.

## API server and browser origin

| Variable | Default | Description |
| --- | --- | --- |
| `API_HOST` | `127.0.0.1` locally; image sets `0.0.0.0` | Uvicorn bind host |
| `API_PORT` | `8000` | Uvicorn port when `PORT` is absent |
| `PORT` | unset | Hosting-platform port; takes precedence over `API_PORT` |
| `WEB_CORS_ORIGINS` | `http://localhost:5173,http://127.0.0.1:5173` | Comma-separated exact allowed origins |
| `VITE_API_BASE` | empty/same origin | Frontend compile-time API base, without a trailing slash |

`VITE_API_BASE` is read during the frontend build. Never place secrets in it or any other `VITE_*` value. In the production container the recommended value is empty because FastAPI serves the SPA and API from one origin.

## Runtime identity and structured logging

| Variable | Default | Description |
| --- | --- | --- |
| `APP_ENV` | `local`; image sets `production` | Environment label and local-file logging behavior |
| `SERVICE_NAME` | `paceasso` | Structured log service label; falls back to platform `K_SERVICE` |
| `APP_REVISION` | empty | Release/commit identifier; falls back to `K_REVISION` |
| `LOG_LEVEL` | `INFO` | Python root log level |
| `LOG_FORMAT` | `json` | `json` for structured JSONL; any other value selects readable text |
| `LOG_FILE` | `logs/paceasso.log` locally, empty in production | Optional rotating local log file; console output always remains |
| `LOG_MAX_BYTES` | `5000000` | Rotation threshold, clamped to at least 64,000 bytes |
| `LOG_BACKUP_COUNT` | `5` | Rotated files retained, clamped to at least one |

Structured records contain service/environment, timestamp, severity, logger, request ID, message, and event-specific fields. Secrets and full route geometry are intentionally excluded. See [Production deployment](../operations/deployment.md#persistent-and-searchable-grafana-cloud-logs) for the Northflank-to-Grafana path.

## Export and gallery

| Variable | Default | Description |
| --- | --- | --- |
| `EXPORT_DIR` | empty | Optional directory for persisted selected exports; empty keeps responses stateless/in-memory |
| `CLOUDINARY_URL` | empty | Server-only `cloudinary://API_KEY:API_SECRET@CLOUD_NAME` credential for the anonymous screenshot gallery |

The gallery stores rendered map images, not GPX/TCX tracks. Publishing requires both an explicit public-location confirmation and a short-lived server-issued capability token. Deletion requires the returned removal token.

## Production minimum

```dotenv
APP_ENV=production
SERVICE_NAME=paceasso
LOG_FORMAT=json
LOG_FILE=
API_HOST=0.0.0.0
ORS_API_KEY=<secret>
NOMINATIM_EMAIL=operations@example.com
WEB_CORS_ORIGINS=https://your-public-service.example
```

Add one LLM provider credential/model if model-assisted shapes are required, and `CLOUDINARY_URL` only if the public screenshot gallery is enabled.

## Secret-handling rules

- Commit `.env.example`, never `.env`.
- Configure `*_API_KEY` and `CLOUDINARY_URL` in the hosting platform's secret store.
- Keep secrets out of Vite variables, browser logs, map metadata, GPX/TCX names, screenshots, and documentation examples.
- Rotate a key immediately if it appears in Git history or CI logs; removing the current file is not sufficient.
- Treat gallery publish/removal tokens as capabilities even though they are short-lived or asset-specific.
