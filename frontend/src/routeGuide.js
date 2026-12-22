// Pure helpers that guide someone along a planned route from live GPS fixes.
import { bearingDegrees, buildWalkthrough, distanceMetres, locateOnWalkthrough } from "./routeWalkthrough.js";
import { DIRECTIONS } from "./streetFinds.js";

const STORAGE_KEY = "paceasso-follow-v1";
const KEEP_MS = 24 * 60 * 60 * 1000;
const TURN_REACH_M = 15;
const TURN_MINIMUM_DEG = 35;
const LOOK_BACK_M = 40;
const LOOK_AHEAD_M = 150;
const REJOIN_M = 20;
const FINISH_M = 30;
// One stray fix must neither raise an alarm nor skip part of the drawing.
const MISSES_BEFORE_LOST = 3;
export const OFF_ROUTE_M = 35;
export const WEAK_FIX_M = 50;

const between = (from, to) => ((to - from + 540) % 360) - 180;

/** Every real change of direction, measured over 15 m so that map noise is not a turn. */
export function findTurns(route) {
  const turns = [];
  for (let index = 1; index < route.coordinates.length - 1; index += 1) {
    const at = route.distances[index];
    if (at < TURN_REACH_M || at > route.total - TURN_REACH_M) continue;
    const here = route.coordinates[index];
    const before = locateOnWalkthrough(route, at - TURN_REACH_M).position;
    const after = locateOnWalkthrough(route, at + TURN_REACH_M).position;
    const angle = distanceMetres(before, after) < TURN_REACH_M / 3
      ? 180
      : between(bearingDegrees(before, here), bearingDegrees(here, after));
    if (Math.abs(angle) < TURN_MINIMUM_DEG) continue;
    const last = turns.at(-1);
    if (last && at - last.at < TURN_REACH_M) {
      // Left and right within a few steps only changes the side of the street.
      if (angle * last.angle < 0 && Math.abs(angle) < 150 && Math.abs(last.angle) < 150) turns.pop();
      else if (Math.abs(angle) > Math.abs(last.angle)) turns[turns.length - 1] = { at, angle };
    } else {
      turns.push({ at, angle });
    }
  }
  return turns;
}

export function buildGuide(points) {
  const route = buildWalkthrough(points);
  return { ...route, turns: findTurns(route) };
}

/** Nearest point of each street section between two distances along the route. */
function project(route, [lat, lon], from, to) {
  const metresPerDegree = 111_195;
  const shrink = Math.cos((lat * Math.PI) / 180);
  const hits = [];
  for (let index = 1; index < route.coordinates.length; index += 1) {
    const [start, end] = [route.distances[index - 1], route.distances[index]];
    if (end < from || start > to || end === start) continue;
    const [a, b] = [route.coordinates[index - 1], route.coordinates[index]].map(([pointLat, pointLon]) => [
      (pointLon - lon) * shrink * metresPerDegree, (pointLat - lat) * metresPerDegree,
    ]);
    const [dx, dy] = [b[0] - a[0], b[1] - a[1]];
    const least = Math.max(0, (from - start) / (end - start));
    const most = Math.min(1, (to - start) / (end - start));
    const share = Math.min(most, Math.max(least, -(a[0] * dx + a[1] * dy) / (dx * dx + dy * dy)));
    hits.push({ along: start + share * (end - start), away: Math.hypot(a[0] + share * dx, a[1] + share * dy) });
  }
  return hits;
}

const least = (hits, cost) => hits.reduce((best, hit) => (!best || cost(hit) < cost(best) ? hit : best), null);

export const NOT_STARTED = Object.freeze({ progress: null, misses: 0, offRoute: false });

/**
 * Where a fix lies on the route. A drawing crosses and retraces itself, so the
 * fix is matched near the last progress; going backwards counts as less likely.
 */
export function followFix(route, position, last = NOT_STARTED, accuracy = 0) {
  const limit = Math.max(OFF_ROUTE_M, accuracy);
  const found = ({ along, away }) => ({ progress: along, misses: 0, offRoute: false, away });
  if (last.progress === null) {
    // A closed drawing ends where it starts: begin at the earlier end.
    const first = project(route, position, 0, route.total).find((hit) => hit.away <= limit);
    const target = route.coordinates[0];
    return first ? found(first) : { ...NOT_STARTED, away: distanceMetres(position, target), target };
  }
  const { progress } = last;
  const near = least(
    project(route, position, Math.max(0, progress - LOOK_BACK_M), Math.min(route.total, progress + LOOK_AHEAD_M)),
    ({ along, away }) => away + (along < progress ? 0.5 * (progress - along) : 0.1 * (along - progress)),
  );
  if (near.away <= limit) return found(near);
  const misses = last.misses + 1;
  const offRoute = misses >= MISSES_BEFORE_LOST;
  if (offRoute) {
    // They cut a corner, or went back: pick up the line ahead, or else behind.
    const here = project(route, position, 0, route.total).filter((hit) => hit.away <= REJOIN_M);
    const joined = here.find((hit) => hit.along >= progress) ?? here.at(-1);
    if (joined) return found(joined);
  }
  return { progress, misses, offRoute, away: near.away, target: locateOnWalkthrough(route, near.along).position };
}

export const isFinished = (route, progress) => progress !== null && progress >= route.total - FINISH_M;

const turnWords = ({ angle }) => {
  if (Math.abs(angle) > 150) return "turn around";
  return `${Math.abs(angle) < 60 ? "bear" : "turn"} ${angle > 0 ? "right" : "left"}`;
};

export const roundMetres = (metres) => (metres >= 1000
  ? `${(metres / 1000).toFixed(1)} km`
  : `${Math.round(metres / 10) * 10} m`);

export function compass(from, to) {
  return DIRECTIONS[Math.round(bearingDegrees(from, to) / 45) % 8];
}

/** The next instruction, e.g. "Turn left, then turn right", and how far it is. */
export function nextStep(route, progress) {
  const index = route.turns.findIndex((turn) => turn.at > progress + 3);
  if (index < 0) return { id: "finish", metres: route.total - progress, text: "Follow the line to the finish" };
  const [turn, after] = [route.turns[index], route.turns[index + 1]];
  const words = `${turnWords(turn)}${after && after.at - turn.at <= 40 ? `, then ${turnWords(after)}` : ""}`;
  return {
    id: turn.at, metres: turn.at - progress, angle: turn.angle,
    text: words[0].toUpperCase() + words.slice(1),
  };
}

export function saveGuide(guide, storage = window.localStorage, now = Date.now()) {
  try {
    storage.setItem(STORAGE_KEY, JSON.stringify({ ...guide, savedAt: now }));
  } catch { /* Private browsing may refuse storage; guiding still works. */ }
}

export function clearGuide(storage = window.localStorage) {
  try { storage.removeItem(STORAGE_KEY); } catch { /* Nothing was stored. */ }
}

/** A guide interrupted within the last day, or null. */
export function readGuide(storage = window.localStorage, now = Date.now()) {
  try {
    const guide = JSON.parse(storage.getItem(STORAGE_KEY));
    const usable = guide && now - guide.savedAt < KEEP_MS && typeof guide.name === "string"
      && (guide.progress === null || Number.isFinite(guide.progress))
      && buildWalkthrough(guide.points).total > 0;
    return usable ? guide : null;
  } catch {
    return null;
  }
}
