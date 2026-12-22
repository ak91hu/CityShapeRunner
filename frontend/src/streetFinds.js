// Pure helpers for the "what do my streets draw?" search and its share links.

const EARTH_RADIUS_M = 6_371_000;
const PLACE_PATTERN = /^[\p{L}\p{N}][\p{L}\p{M}\p{N} .,'’&()/-]{0,79}$/u;

export const FIND_DISTANCE = Object.freeze({ minimum: 4, maximum: 25 });

export function validateFindDistance(value) {
  const distance = Number(value);
  if (String(value).trim() === "" || !Number.isFinite(distance)) {
    return "Enter a distance in kilometres.";
  }
  if (distance < FIND_DISTANCE.minimum || distance > FIND_DISTANCE.maximum) {
    return `Enter a distance from ${FIND_DISTANCE.minimum} to ${FIND_DISTANCE.maximum} km.`;
  }
  return "";
}

export function shortPlace(place) {
  const name = String(place ?? "").split(",").slice(0, 2).join(",").trim();
  return PLACE_PATTERN.test(name) ? name : "";
}

export function findRequest(find) {
  const label = find.shape.replaceAll("_", " ");
  const city = find.place || "the chosen area";
  const activity = find.sport === "bike" ? "cycling" : "running";
  return {
    prompt: `${label} in ${city}, ${activity}, about ${find.distanceKm} km`,
    payload: {
      map_placement: find.placement,
      intent_override: {
        shape: find.shape,
        city,
        sport: find.sport,
        distance_km: find.distanceKm,
      },
    },
  };
}

// Street guides travel as steps of 0.00001 degrees, so a link stays short
// enough to send while restoring the same streets.
function packGuides(guides) {
  let previous = [0, 0];
  return guides.map((point) => {
    const current = point.map((value) => Math.round(value * 1e5));
    const step = current.map((value, axis) => (value - previous[axis]).toString(36));
    previous = current;
    return step.join(".");
  }).join("_");
}

function unpackGuides(text) {
  if (!text || !/^(-?[0-9a-z]+\.-?[0-9a-z]+)(_-?[0-9a-z]+\.-?[0-9a-z]+){2,49}$/.test(text)) return null;
  const position = [0, 0];
  return text.split("_").map((step) => {
    step.split(".").forEach((value, axis) => { position[axis] += Number.parseInt(value, 36); });
    return position.map((value) => value / 1e5);
  });
}

export function buildFindLink(find, base) {
  const url = new URL(base);
  url.search = new URLSearchParams({
    drawing: find.shape,
    at: `${find.placement.center_lat},${find.placement.center_lon}`,
    size: String(find.placement.scale_m),
    turn: String(find.placement.rotation_deg),
    km: String(find.distanceKm),
    sport: find.sport,
    ...(find.place ? { place: find.place } : {}),
    ...(find.placement.street_guides ? { streets: packGuides(find.placement.street_guides) } : {}),
  }).toString();
  url.hash = "";
  return url.href;
}

export function parseFindLink(search) {
  const params = new URLSearchParams(search);
  const shape = params.get("drawing") ?? "";
  if (!/^[a-z_]{2,40}$/.test(shape)) return null;
  const position = (params.get("at") ?? "").split(",").map(Number);
  const scale = Number(params.get("size"));
  const rotation = Number(params.get("turn"));
  const distanceKm = Number(params.get("km"));
  const valid = position.length === 2
    && Math.abs(position[0]) <= 85 && Math.abs(position[1]) <= 180
    && scale >= 100 && scale <= 50_000
    && Math.abs(rotation) <= 360
    && !validateFindDistance(distanceKm);
  if (!valid) return null;
  const guides = unpackGuides(params.get("streets"));
  return {
    shape,
    sport: params.get("sport") === "bike" ? "bike" : "run",
    distanceKm,
    place: shortPlace(params.get("place")),
    placement: {
      center_lat: position[0],
      center_lon: position[1],
      scale_m: scale,
      rotation_deg: rotation,
      search_radius_m: 200,
      ...(guides ? { street_guides: guides } : {}),
    },
  };
}

export const DIRECTIONS = ["north", "north-east", "east", "south-east", "south", "south-west", "west", "north-west"];

/** Where a drawing lies from the searched point, e.g. "3.2 km south-east". */
export function whereFrom([lat, lon], placement, awayKm) {
  const north = placement.center_lat - lat;
  const east = (placement.center_lon - lon) * Math.cos((lat * Math.PI) / 180);
  const turn = Math.round(Math.atan2(east, north) / (Math.PI / 4));
  return `${awayKm} km ${DIRECTIONS[(turn + 8) % 8]}`;
}

/** Fit latitude/longitude lines into one square SVG viewBox, north up. */
export function previewPaths(lines, size = 200, padding = 14) {
  const points = lines.flat();
  if (points.length === 0) return lines.map(() => "");
  const cosine = Math.cos((points[0][0] * Math.PI) / 180);
  const project = ([lat, lon]) => [
    (lon * cosine * Math.PI * EARTH_RADIUS_M) / 180,
    (-lat * Math.PI * EARTH_RADIUS_M) / 180,
  ];
  const projected = lines.map((line) => line.map(project));
  const xs = projected.flat().map(([x]) => x);
  const ys = projected.flat().map(([, y]) => y);
  const [left, top] = [Math.min(...xs), Math.min(...ys)];
  const [width, height] = [Math.max(...xs) - left, Math.max(...ys) - top];
  const scale = (size - 2 * padding) / Math.max(width, height, 1);
  const offsetX = (size - width * scale) / 2;
  const offsetY = (size - height * scale) / 2;
  return projected.map((line) => line
    .map(([x, y], index) =>
      `${index ? "L" : "M"}${((x - left) * scale + offsetX).toFixed(1)} ${((y - top) * scale + offsetY).toFixed(1)}`)
    .join(""));
}
