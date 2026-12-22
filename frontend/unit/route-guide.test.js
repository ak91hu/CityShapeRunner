import assert from "node:assert/strict";
import test from "node:test";
import {
  buildGuide, clearGuide, compass, followFix, isFinished, nextStep, readGuide, roundMetres, saveGuide,
} from "../src/routeGuide.js";

// Metres north and east of one corner of Szeged.
const at = (north, east) => [46.25 + north / 111_195, 20.14 + east / (111_195 * Math.cos((46.25 * Math.PI) / 180))];
const line = (...points) => buildGuide(points.map(([north, east]) => at(north, east)));
const square = line([0, 0], [200, 0], [200, 200], [0, 200], [0, 0]);

test("turns are named from the walker's side, and map noise is not a turn", () => {
  assert.equal(square.turns.length, 3);
  assert.ok(square.turns.every((turn) => Math.abs(turn.angle - 90) < 2));
  assert.equal(nextStep(square, 100).text, "Turn right");
  assert.ok(Math.abs(nextStep(square, 100).metres - 100) < 1);
  assert.equal(nextStep(square, 700).id, "finish");
  assert.equal(line([0, 0], [100, 0], [101, 2], [200, 2]).turns.length, 0);
  assert.equal(line([0, 0], [100, 0], [100, 12], [200, 12]).turns.length, 0);
  assert.equal(nextStep(line([0, 0], [100, 0], [100, -30], [200, -30]), 0).text, "Turn left, then turn right");
  assert.equal(nextStep(line([0, 0], [100, 0], [170, 70]), 0).text, "Bear right");
});

test("distances are short enough to read while moving", () => {
  assert.deepEqual([2, 47, 994, 1240].map(roundMetres), ["0 m", "50 m", "990 m", "1.2 km"]);
});

test("a rounded corner drawn with many points is one turn", () => {
  const corner = Array.from({ length: 9 }, (_, step) => {
    const angle = (step / 8) * (Math.PI / 2);
    return [100 + 8 * Math.sin(angle), 8 - 8 * Math.cos(angle)];
  });
  assert.equal(line([0, 0], ...corner, [108, 100]).turns.length, 1);
});

test("a closed drawing starts at its beginning, not at its end", () => {
  assert.ok(followFix(square, at(3, -3)).progress < 10);
  const waiting = followFix(square, at(-300, 0));
  assert.deepEqual([waiting.offRoute, waiting.progress, Math.round(waiting.away)], [false, null, 300]);
});

test("walking the whole route with noisy fixes reaches the finish without a false alarm", () => {
  let last;
  for (let metres = 0; metres <= 800; metres += 8) {
    const side = Math.min(3, Math.floor(metres / 200));
    const along = metres - side * 200;
    const [north, east] = [[along, 0], [200, along], [200 - along, 200], [0, 200 - along]][side];
    last = followFix(square, at(north + 9 * Math.sin(metres), east + 9 * Math.cos(metres * 1.7)), last, 12);
    assert.equal(last.misses, 0, `at ${metres} m`);
    assert.ok(Math.abs(last.progress - metres) < 45, `${last.progress} at ${metres} m`);
  }
  assert.ok(isFinished(square, last.progress));
});

test("a street walked out and back is followed in both directions", () => {
  const spur = line([0, 0], [120, 0], [0, 0], [0, -200]);
  assert.equal(nextStep(spur, 0).text, "Turn around");
  let last;
  for (const north of [0, 20, 40, 60, 80, 100, 118, 100, 80, 60, 40, 20]) last = followFix(spur, at(north, 0), last);
  assert.ok(Math.abs(last.progress - 220) < 5, String(last.progress));
});

test("leaving the line warns with a way back, and a cut corner is picked up", () => {
  const repeat = (position, last, times) => Array.from({ length: times }).reduce((state) => followFix(square, position, state), last);
  const lost = repeat(at(100, -80), { progress: 100, misses: 0 }, 3);
  assert.equal(lost.offRoute, true);
  assert.equal(lost.progress, 100);
  assert.equal(Math.round(lost.away), 80);
  assert.equal(compass(at(100, -80), lost.target), "east");
  assert.equal(followFix(square, at(100, 2), lost).offRoute, false);

  const stray = followFix(square, at(100, 200), { progress: 120, misses: 0 });
  assert.deepEqual([stray.offRoute, stray.progress], [false, 120]);
  const cut = repeat(at(100, 200), { progress: 120, misses: 0 }, 3);
  assert.deepEqual([cut.offRoute, Math.round(cut.progress)], [false, 500]);
  const back = repeat(at(100, 0), { progress: 700, misses: 0 }, 3);
  assert.deepEqual([back.offRoute, Math.round(back.progress)], [false, 100]);
});

test("an interrupted guide survives a reload for a day", () => {
  const values = new Map();
  const storage = {
    getItem: (key) => values.get(key) ?? null,
    setItem: (key, value) => values.set(key, value),
    removeItem: (key) => values.delete(key),
  };
  assert.equal(readGuide(storage, 0), null);
  saveGuide({ points: square.coordinates, name: "Heart", sport: "run", progress: 120 }, storage, 1000);
  assert.equal(readGuide(storage, 2000).progress, 120);
  assert.equal(readGuide(storage, 1000 + 25 * 60 * 60 * 1000), null);
  clearGuide(storage);
  assert.equal(readGuide(storage, 2000), null);
  storage.setItem("paceasso-follow-v1", "{broken");
  assert.equal(readGuide(storage, 2000), null);
});
