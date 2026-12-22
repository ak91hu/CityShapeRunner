import assert from "node:assert/strict";
import test from "node:test";

import {
  buildFindLink,
  findRequest,
  parseFindLink,
  previewPaths,
  shortPlace,
  validateFindDistance,
  whereFrom,
} from "../src/streetFinds.js";

const find = {
  shape: "bow_tie",
  sport: "bike",
  distanceKm: 12,
  place: "Újszeged, Szeged",
  placement: { center_lat: 46.2467, center_lon: 20.1747, scale_m: 2025.5, rotation_deg: 350, search_radius_m: 200, street_guides: [[46.24671, 20.17469], [46.25, -0.00001], [46.24671, 20.17469]] },
};

test("a shared link restores exactly the same drawing", () => {
  const link = buildFindLink(find, "https://paceasso.test/app?campaign=old#gallery");
  assert.ok(!link.includes("campaign") && !link.includes("#"));
  assert.deepEqual(parseFindLink(new URL(link).search), find);
});

test("damaged or hostile links are ignored", () => {
  const good = new URL(buildFindLink(find, "https://paceasso.test/")).searchParams;
  for (const [key, value] of [
    ["drawing", "<img>"], ["drawing", ""], ["at", "46"], ["at", "146,20"], ["at", "x,y"],
    ["size", "9"], ["size", ""], ["turn", "999"], ["km", "0"], ["km", "NaN"],
  ]) {
    const params = new URLSearchParams(good);
    params.set(key, value);
    assert.equal(parseFindLink(params.toString()), null, `${key}=${value}`);
  }
  const damaged = new URLSearchParams(good);
  damaged.set("streets", "1.2_<x>.4_5.6");
  assert.equal(parseFindLink(damaged.toString()).placement.street_guides, undefined);
  const renamed = new URLSearchParams(good);
  renamed.set("place", "<b>http://bad.example</b>");
  assert.equal(parseFindLink(renamed.toString()).place, "");
  assert.equal(parseFindLink(""), null);
});

test("the route request pins shape, place, distance and placement", () => {
  const { prompt, payload } = findRequest(find);
  assert.equal(prompt, "bow tie in Újszeged, Szeged, cycling, about 12 km");
  assert.deepEqual(payload.map_placement, find.placement);
  assert.deepEqual(payload.intent_override, {
    shape: "bow_tie", city: "Újszeged, Szeged", sport: "bike", distance_km: 12,
  });
  assert.equal(findRequest({ ...find, place: "" }).payload.intent_override.city, "the chosen area");
});

test("long place names shrink and distances stay in range", () => {
  assert.equal(shortPlace("Rákóczi tér, Csarnoknegyed, 8th district, Budapest"), "Rákóczi tér, Csarnoknegyed");
  assert.equal(validateFindDistance("10"), "");
  for (const value of ["", "abc", "3", "26"]) assert.notEqual(validateFindDistance(value), "");
});

test("previews keep north up, proportions, and one shared frame", () => {
  const [first, second] = previewPaths([[[47, 19], [47.01, 19]], [[47.005, 19]]], 200, 10);
  assert.equal(first, "M100.0 190.0L100.0 10.0");
  assert.equal(second, "M100.0 100.0");
});

test("a drawing is placed by compass direction from the searched point", () => {
  const from = (lat, lon) => whereFrom([47.5, 19], { center_lat: lat, center_lon: lon }, 3.2);
  assert.equal(from(47.6, 19), "3.2 km north");
  assert.equal(from(47.5, 18.9), "3.2 km west");
  assert.equal(from(47.4, 19), "3.2 km south");
  assert.equal(from(47.43, 19.1), "3.2 km south-east");
});
