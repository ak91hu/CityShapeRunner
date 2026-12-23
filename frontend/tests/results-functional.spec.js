import { expect, test } from "playwright/test";
import { readFile } from "node:fs/promises";

import {
  buildRouteResult,
  buildEditedRoute,
  galleryAsset,
  installCommonMocks,
  openGeneratedRoute,
  openOptionalRouteTools,
  routePoints,
} from "./support/functional-fixtures.js";

test.beforeEach(async ({ page }) => {
  await installCommonMocks(page);
});

test("a completed generation moves focus to the result region", async ({ page }) => {
  await openGeneratedRoute(page);

  await expect(page.locator(".result")).toBeFocused();
  await expect(page.locator(".result")).toHaveAttribute("aria-labelledby", "result-title");
});

test("route choices explain start differences and announce the selected option", async ({ page }) => {
  const result = buildRouteResult();
  result.candidates[1].points_preview = routePoints.map(([lat, lon]) => [lat + 0.02, lon]);
  await openGeneratedRoute(page, result);
  await expect(page.locator(".candidate-location").nth(1)).toContainText("Starts 2.2 km");
  await expect(page.locator(".candidate-selection")).toHaveText("Selected: recommended route.");
  await page.locator(".candidate-card").nth(1).click();
  await expect(page.locator(".candidate-selection")).toHaveText("Selected: alternative 1.");
  await expect(page.locator(".candidate-card").nth(1)).toHaveAttribute("aria-pressed", "true");
  await page.locator(".candidate-compare").screenshot({ path: test.info().outputPath("route-choices.png") });
});

test("the complete street map can be rotated and reset by hand", async ({ page }) => {
  await openGeneratedRoute(page);
  await expect(page.locator(".route-map .leaflet-overlay-pane path").first()).toBeVisible();

  const angle = page.getByLabel("Map rotation angle");
  const rotatePane = page.locator(".route-map .leaflet-rotate-pane");
  const northUp = page.getByRole("button", { name: "North up" });

  await expect(angle).toHaveValue("0");
  await expect(northUp).toBeDisabled();
  await page.getByRole("button", { name: "Rotate map 15 degrees right" }).click();

  await expect(angle).toHaveValue("15");
  await expect(page.locator(".map-rotation-value")).toHaveText("15°");
  await expect(northUp).toBeEnabled();
  await expect
    .poll(() => rotatePane.evaluate((element) => element.style.transform))
    .toContain("rotate(");

  await northUp.click();
  await expect(angle).toHaveValue("0");
  await expect(page.locator(".map-rotation-value")).toHaveText("0°");
  await expect(northUp).toBeDisabled();
});

test("the result identifies the route and its request ID", async ({ page }) => {
  await openGeneratedRoute(page);

  await expect(page.getByRole("heading", { name: "Star in Debrecen" })).toBeVisible();
  await page.getByText("Route details", { exact: true }).click();
  await expect(page.locator(".route-facts")).toContainText("expanded-functional-1");
  await expect(page.locator(".route-state")).toContainText("Ready to download");
});

test("the result title keeps a full line beside its buttons on every phone", async ({ page }) => {
  await openGeneratedRoute(page);
  for (const width of [320, 390, 608, 767]) {
    await page.setViewportSize({ width, height: 800 });
    const title = await page.locator("#result-title").boundingBox();
    const actions = await page.locator(".result-heading-actions").boundingBox();
    expect(title.width).toBeGreaterThan(width * 0.8);
    expect(title.y + title.height).toBeLessThanOrEqual(actions.y);
  }
});

test("the street map retains every supplied route vertex", async ({ page }) => {
  const result = buildRouteResult();
  const points = Array.from({ length: 620 }, (_, index) => [
    47.53 + 0.001 * Math.sin(index * Math.PI / 310),
    21.62 + index * 0.000006,
  ]);
  result.points_preview = points;
  result.candidates[0].points_preview = points;
  await openGeneratedRoute(page, result);
  const line = page.locator(".route-map .street-route-line");
  await expect(line).toBeVisible();
  await expect.poll(async () => {
    const path = await line.getAttribute("d");
    return (path?.match(/[ML]/g) ?? []).length;
  }).toBe(points.length);
});

test("final street review and feature evidence belong to the selected candidate", async ({ page }) => {
  const result = buildRouteResult();
  result.candidates[0].validation.routed_semantic_review = {
    recognized_subject: "star with an uneven tip",
    reason: "One tip blends into a nearby street.",
    missing_features: ["upper tip"],
    calibrated: false,
  };
  result.candidates[0].validation.feature_measurements = [
    { feature_id: "tip", label: "Upper tip", preserved: false },
  ];
  await openGeneratedRoute(page, result);
  await page.getByText("Route details", { exact: true }).click();
  await expect(page.getByRole("region", { name: "Visual drawing review" })).toContainText("star with an uneven tip");
  await expect(page.getByRole("region", { name: "Drawing detail preservation" })).toContainText("Upper tip: needs a closer look");
  await page.locator(".route-facts").screenshot({ path: test.info().outputPath("route-review.png") });
  await page.locator(".candidate-card").nth(1).click();
  await expect(page.getByRole("region", { name: "Visual drawing review" })).toHaveCount(0);
  await expect(page.getByRole("region", { name: "Drawing detail preservation" })).toHaveCount(0);
});

test("the result leads with the interpreted request and offers a correction path", async ({ page }) => {
  await openGeneratedRoute(page);

  const summary = page.locator(".request-summary-card");
  await expect(summary).toContainText("We understood Star");
  await expect(summary).toContainText("Debrecen");
  await expect(summary).toContainText("Cycling");
  await expect(summary).toContainText("20.00 km");

  await summary.getByRole("button", { name: "Change request" }).click();
  await expect(page.getByLabel("Drawing and location")).toBeFocused();
  await expect(page.locator(".result")).toBeHidden();
  await expect(page.getByRole("link", { name: "Your route", exact: true })).toBeVisible();
});

test("compact results keep decision text readable and provide a download shortcut", async ({
  page,
}) => {
  await openGeneratedRoute(page);

  const shortcut = page.getByRole("link", { name: "Download options" });
  if ((page.viewportSize()?.width ?? 0) > 768) {
    await expect(shortcut).toBeHidden();
    return;
  }

  await expect(shortcut).toBeVisible();
  const criticalTextSizes = await page
    .locator([
      ".candidate-card-topline",
      ".candidate-card-metrics > span",
      ".candidate-card-metrics b",
      ".candidate-search-proof",
      ".readiness-metrics dt",
      ".readiness-concerns li small",
      ".route-facts dt",
      ".gpx-help summary",
    ].join(", "))
    .evaluateAll((elements) => elements.map((element) =>
      Number.parseFloat(window.getComputedStyle(element).fontSize)));

  expect(criticalTextSizes.length).toBeGreaterThan(0);
  expect(Math.min(...criticalTextSizes)).toBeGreaterThanOrEqual(12);

  await shortcut.click();
  await expect(page).toHaveURL(/#route-download$/);
  await expect.poll(() => page.locator("#route-download").evaluate((element) =>
    element.getBoundingClientRect().top)).toBeLessThan(page.viewportSize().height);
});

test("optional route tools sit directly below Route details", async ({ page }) => {
  await openGeneratedRoute(page);

  const lastPrimaryCard = page.locator(".route-output .route-facts");
  const lab = page.locator(".route-output > .route-lab");
  await expect(lab).toHaveCount(1);
  expect(await lab.evaluate((tools) => {
    let previous = tools.previousElementSibling;
    while (previous?.hidden) previous = previous.previousElementSibling;
    return previous?.matches(".route-facts");
  })).toBe(true);
  const [primaryBox, labBox] = await Promise.all([
    lastPrimaryCard.boundingBox(),
    lab.boundingBox(),
  ]);

  expect(primaryBox).not.toBeNull();
  expect(labBox).not.toBeNull();
  expect(primaryBox.y + primaryBox.height).toBeLessThanOrEqual(labBox.y + 1);
  await expect(lab).toContainText("More tools for this route");
  await expect(lab).not.toHaveAttribute("open", "");
  await lab.locator("summary").click();
  await expect(lab).toHaveAttribute("open", "");
  await expect(lab.locator(".street-canvas-card")).toBeVisible();
  await expect(lab.locator(".recognition-repair-card")).toBeVisible();
});

test("the map is the first result panel and does not overlap later panels", async ({ page }) => {
  await openGeneratedRoute(page);

  const map = page.locator(".map-card");
  const metrics = page.locator(".result-sidebar .metrics");
  const exportCard = page.locator(".route-output .export-card");
  const routeFacts = page.locator(".route-output .route-facts");
  const [mapBox, metricsBox, exportBox, factsBox] = await Promise.all([
    map.boundingBox(),
    metrics.boundingBox(),
    exportCard.boundingBox(),
    routeFacts.boundingBox(),
  ]);

  expect(mapBox).not.toBeNull();
  expect(metricsBox).not.toBeNull();
  expect(exportBox).not.toBeNull();
  expect(factsBox).not.toBeNull();
  const sideBySide = metricsBox.y < mapBox.y + mapBox.height - 1;
  if (sideBySide) {
    expect(mapBox.x + mapBox.width).toBeLessThanOrEqual(metricsBox.x + 1);
    expect(exportBox.y + exportBox.height).toBeLessThanOrEqual(metricsBox.y + 1);
    expect(mapBox.y + mapBox.height).toBeLessThanOrEqual(factsBox.y + 1);
  } else {
    expect(mapBox.y + mapBox.height).toBeLessThanOrEqual(metricsBox.y + 1);
    if ((await page.viewportSize()).width <= 768) {
      expect(mapBox.y + mapBox.height).toBeLessThanOrEqual(exportBox.y + 1);
      expect(exportBox.y + exportBox.height).toBeLessThanOrEqual(factsBox.y + 1);
      expect(factsBox.y + factsBox.height).toBeLessThanOrEqual(metricsBox.y + 1);
      const downloadBox = await page.getByRole("button", { name: "Download GPX", exact: true }).boundingBox();
      const requestDetailsBox = await page.locator(".request-summary-details > summary").boundingBox();
      expect(downloadBox).not.toBeNull();
      expect(requestDetailsBox).not.toBeNull();
      expect(downloadBox.height).toBeGreaterThanOrEqual(44);
      expect(requestDetailsBox.height).toBeGreaterThanOrEqual(44);
      expect(await page.evaluate(
        () => document.documentElement.scrollWidth > document.documentElement.clientWidth,
      )).toBe(false);
    } else {
      expect(metricsBox.y + metricsBox.height).toBeLessThanOrEqual(exportBox.y + 1);
      expect(exportBox.y + exportBox.height).toBeLessThanOrEqual(factsBox.y + 1);
    }
  }
});

test("route option cards compare ready and review candidates", async ({ page }) => {
  await openGeneratedRoute(page);
  const options = page.getByRole("region", { name: "Route options" });
  const cards = options.locator(".candidate-card");

  await expect(cards).toHaveCount(2);
  await expect(cards.nth(0)).toContainText("Best overall route");
  await expect(cards.nth(0)).toContainText("91%");
  await expect(cards.nth(0)).toContainText("19.82");
  await expect(cards.nth(0)).toContainText("Ready");
  await expect(cards.nth(1)).toContainText("61%");
  await expect(cards.nth(1)).toContainText("21.40");
  await expect(cards.nth(1)).toContainText("Check first");
  await expect(options).toContainText("1 ready · 1 to review");
  await expect(options).toContainText("164 placements screened");
  await expect(options).toContainText("2 street routes measured");
  await expect(options).toContainText("drawing likeness, distance, closure");
});

test("GPX export explains the account-free Garmin, Strava, and Komoot workflow", async ({
  page,
}) => {
  await openGeneratedRoute(page);

  await page.getByText("More ways to use this route", { exact: true }).click();
  const help = page.locator(".gpx-help");
  await help.getByText("Use this GPX with Garmin, Strava, or Komoot").click();
  await expect(help).toContainText("Download the GPX file");
  await expect(help).toContainText("route or course import tool");
  await expect(help).toContainText("does not connect to your account");
});

test("selecting a review candidate updates all headline metrics", async ({ page }) => {
  await openGeneratedRoute(page);
  await page.locator(".candidate-card").nth(1).click();

  await expect(page.locator(".route-state")).toContainText("Check before downloading");
  await expect(
    page.locator(".metric").filter({ has: page.locator("dt", { hasText: /^Distance$/ }) }),
  ).toContainText("21.40 km");
  await expect(page.locator(".metric").filter({ hasText: "Drawing likeness" })).toContainText("61%");
});

test("route-check details reveal every automatic gate and explanation", async ({ page }) => {
  await openGeneratedRoute(page);
  await page.locator(".route-review-box > summary").click();

  await expect(page.locator(".gate-list > li")).toHaveCount(13);
  await expect(page.getByText("Line order", { exact: true })).toBeVisible();
  await expect(page.getByText("No doubled-back lines", { exact: true })).toBeVisible();
  await expect(page.getByText("Returns to the start", { exact: true })).toBeVisible();
  await expect(page.getByText(/Higher scores mean a closer match/)).toBeVisible();
});

test("route details expose routing, distance, placement, and closure facts", async ({ page }) => {
  await openGeneratedRoute(page);
  await page.getByText("Route details", { exact: true }).click();
  const facts = page.locator(".route-facts");

  await expect(facts).toContainText("842 / 401");
  await expect(facts).toContainText("19.82 km / 20.00 km");
  await expect(facts).toContainText("3 m");
  await expect(facts).toContainText("18.0° / 3200 m");
  await expect(facts).toContainText("83%");
});

for (const passed of [true, false]) {
test(`recognition repair replaces verification and exports (${passed ? "verified" : "needs review"})`, async ({ page }) => {
  const repaired = {
    ...buildEditedRoute({ passed, distanceKm: 19.8 }),
    recognition_score: passed ? 0.94 : 0.58,
    message: "The street route was refined.",
    tcx: passed ? "<TrainingCenterDatabase><Name>Repaired route</Name></TrainingCenterDatabase>" : null,
    gallery_publish_token: "new-recognition-repair-token",
  };
  await page.route("**/recognition-repair", async (route) => {
    expect(route.request().postDataJSON()).toMatchObject({
      shape_name: "star", target_distance_km: 20,
    });
    await route.fulfill({
      contentType: "application/json",
      body: JSON.stringify(repaired),
    });
  });
  await openGeneratedRoute(page);
  const repairButton = page.getByRole("button", { name: "Find a crisper version" });
  if (!(await repairButton.isVisible())) {
    await page.locator(".route-lab > summary").click();
  }
  await repairButton.click();

  const output = page.locator(".route-output");
  await expect(output.getByText("Route details", { exact: true })).toBeVisible();
  await expect(page.locator(".route-state")).toContainText(passed ? "Ready to download" : "Check before downloading");
  const downloadPromise = page.waitForEvent("download");
  await output.getByRole("button", { name: passed ? "Download edited GPX" : "Approve and download GPX" }).click();
  const download = await downloadPromise;
  expect(await readFile(await download.path(), "utf8")).toBe(repaired.gpx);
  if (passed) {
    const tcxDownloadPromise = page.waitForEvent("download");
    await output.getByRole("button", { name: "Download TCX" }).click();
    expect(await readFile(await (await tcxDownloadPromise).path(), "utf8")).toBe(repaired.tcx);
  } else {
    await expect(output.getByRole("button", { name: "Download TCX" })).toHaveCount(0);
  }
  let publishToken = null;
  await page.route("**/gallery", async (route) => {
    if (route.request().method() !== "POST") return route.fallback();
    publishToken = route.request().postDataJSON().publish_token;
    await route.fulfill({ contentType: "application/json", body: JSON.stringify({
      asset: galleryAsset("f", "repaired-map"), removal_token: "f".repeat(64),
    }) });
  });
  await output.getByText("Share map publicly", { exact: true }).click();
  await output.getByRole("checkbox").check();
  await output.getByRole("button", { name: "Publish map" }).click();
  await expect.poll(() => publishToken).toBe("new-recognition-repair-token");
});
}

test("route readiness shows elevation, surfaces, and mapped concerns", async ({ page }) => {
  await openGeneratedRoute(page);
  const readiness = page.locator(".readiness-card");

  await expect(readiness).toContainText("Route readiness");
  await expect(readiness).toContainText("184 m");
  await expect(readiness).toContainText("8.4%");
  await expect(readiness).toContainText("92%");
  await expect(readiness).toContainText("Asphalt");
  await expect(readiness).toContainText("Compacted gravel");
  await expect(readiness).toContainText("Unpaved riding");
  await expect(readiness).toContainText("Surface data gap");
  await expect(page.locator(".route-concern-segment")).toHaveCount(2);
  const unpaved = readiness.getByRole("button", { name: /Unpaved riding/ });
  await unpaved.click();
  await expect(unpaved).toHaveAttribute("aria-pressed", "true");
  await expect(page.locator(".route-concern-segment--active")).toHaveCount(1);
  await expect(readiness.getByRole("button", { name: "Show full route" })).toBeVisible();
  await readiness.getByRole("button", { name: "Show full route" }).click();
  await expect(page.locator(".route-concern-segment--active")).toHaveCount(0);
  await expect(page.getByText("Routes tested")).toHaveCount(0);
});

test("Street Canvas exposes the strongest nearby areas on the route map", async ({ page }) => {
  await openGeneratedRoute(page);
  await openOptionalRouteTools(page);
  const canvas = page.locator(".street-canvas-card");

  await expect(canvas).toContainText("Best nearby areas");
  await expect(canvas).toContainText("88% readable");
  await expect(canvas).toContainText("94% street support");
  await expect(page.locator(".street-canvas-marker")).toHaveCount(2);
});

test("time-aware weather follows the selected departure hour", async ({ page }) => {
  const departures = [];
  await page.route("**/timed-readiness", async (route) => {
    const request = route.request().postDataJSON();
    departures.push(request.departure_at);
    const hour = new Date(request.departure_at).getUTCHours();
    const warm = hour >= 14;
    await route.fulfill({
      contentType: "application/json",
      body: JSON.stringify({
        departure_at: request.departure_at,
        daylight: warm ? "daylight" : "after_dark",
        weather_status: "available",
        weather_message: null,
        weather: {
          forecast_at: new Date(request.departure_at).toISOString().replace(/:\d{2}\.000Z$/, ":00.000Z"),
          temperature_c: warm ? 27 : 8,
          precipitation_mm: warm ? 0 : 2.5,
          wind_kph: warm ? 9 : 21,
          weather_code: warm ? 1 : 61,
        },
      }),
    });
  });
  await openGeneratedRoute(page);
  await openOptionalRouteTools(page);

  const card = page.locator(".timed-readiness-card");
  const departure = card.getByLabel("Departure");
  await departure.fill("2026-08-14T08:00");
  await card.getByRole("button", { name: "Check conditions" }).click();
  await expect(card).toContainText("8°C");
  await expect(card).toContainText("21 km/h wind");
  await expect(card).toContainText("2.5 mm precipitation");

  await departure.fill("2026-08-14T16:00");
  await expect(card.locator(".timed-readiness-result")).toHaveCount(0);
  await card.getByRole("button", { name: "Check conditions" }).click();
  await expect(card).toContainText("27°C");
  await expect(card).toContainText("9 km/h wind");
  await expect(card).toContainText("0 mm precipitation");
  expect(departures).toHaveLength(2);
  expect(departures[0]).not.toBe(departures[1]);
});

test("time-aware weather explains departures outside the forecast window", async ({ page }) => {
  await page.route("**/timed-readiness", async (route) => {
    const request = route.request().postDataJSON();
    await route.fulfill({
      contentType: "application/json",
      body: JSON.stringify({
        departure_at: request.departure_at,
        daylight: "daylight",
        weather: null,
        weather_status: "outside_forecast_window",
        weather_message: "Hourly weather is available up to 16 days ahead. Daylight is still calculated for your selected time.",
      }),
    });
  });
  await openGeneratedRoute(page);
  await openOptionalRouteTools(page);

  const card = page.locator(".timed-readiness-card");
  await card.getByLabel("Departure").fill("2026-10-14T12:00");
  await card.getByRole("button", { name: "Check conditions" }).click();
  await expect(card).toContainText("Hourly weather is available up to 16 days ahead");
  await expect(card).toContainText("Daylight expected");
});

test("Inkproof forecasts GPS drift and highlights fragile drawing details", async ({ page }) => {
  let requestBody;
  await page.route("**/inkproof-analysis", async (route) => {
    requestBody = route.request().postDataJSON();
    await route.fulfill({
      contentType: "application/json",
      body: JSON.stringify({
        accuracy_m: 10,
        resilience_score: 0.78,
        expected_recognition: 0.91,
        fragile_share: 0.16,
        rating: "watch",
        fragile_segments: [{
          id: "inkproof-1",
          label: "Fragile ink area 1",
          reason: "A tight turn may be rounded off.",
          risk_score: 0.72,
          distance_m: 180,
          points_preview: [[47.4979, 19.0402], [47.4986, 19.0461]],
        }],
        tips: ["Slow down at the highlighted details."],
        method: "deterministic simulation",
      }),
    });
  });
  await openGeneratedRoute(page);
  await openOptionalRouteTools(page);
  await page.getByRole("button", { name: "Test recording durability" }).click();

  expect(requestBody.accuracy_m).toBe(10);
  expect(requestBody.points.length).toBeGreaterThan(3);
  const card = page.locator(".inkproof-card");
  await expect(card).toContainText("78% inkproof");
  await expect(card).toContainText("91%");
  await expect(page.locator(".route-analysis-segment--inkproof")).toHaveCount(1);
  await card.getByRole("button", { name: "Hide fragile ink on map" }).click();
  await expect(page.locator(".route-analysis-segment--inkproof")).toHaveCount(0);
});

test("post-activity Missing Ink rescue is offered for combining finished runs", async ({ page }) => {
  await openGeneratedRoute(page);
  await openOptionalRouteTools(page);

  const rescue = page.locator(".art-rescue-card");
  await expect(rescue.getByRole("heading", { name: "Finish your drawing" })).toBeVisible();
  await expect(rescue.getByRole("button", { name: "Compare recordings" })).toBeDisabled();
});

test("community mural creates separate downloadable artist sections", async ({ page }) => {
  await page.route("**/mural-plan", async (route) => {
    await route.fulfill({
      contentType: "application/json",
      body: JSON.stringify({
        points_preview: routePoints,
        sections: [
          { id: "mural-1", label: "Artist 1", distance_km: 4.2, art_distance_km: 4.2, travel_distance_km: 0, max_distance_km: 10, start: routePoints[0], finish: routePoints[1], gpx: "<gpx />" },
          { id: "mural-2", label: "Artist 2", distance_km: 4.1, art_distance_km: 4.1, travel_distance_km: 0, max_distance_km: 10, start: routePoints[1], finish: routePoints.at(-1), gpx: "<gpx />" },
        ],
      }),
    });
  });
  await openGeneratedRoute(page);
  await page.getByRole("radio", { name: "Group", exact: true }).check();
  await page.getByRole("button", { name: "Create mural plan" }).click();

  const mural = page.locator(".group-event-result");
  await expect(mural).toContainText("Artist 1, 4.20 km");
  await expect(mural).toContainText("Artist 2, 4.10 km");
});

test("route issues are deduplicated in the route issues disclosure", async ({ page }) => {
  await openGeneratedRoute(
    page,
    buildRouteResult({
      errors: ["Avoid the construction zone.", "Check seasonal access.", "Avoid the construction zone."],
    }),
  );
  const review = page.locator(".route-review-box");
  await expect(review.locator(".route-issues")).toBeHidden();
  await review.locator(":scope > summary").click();

  const issues = review.locator(".route-issues");
  await expect(issues.locator("li")).toHaveCount(2);
  await expect(issues).toContainText("Avoid the construction zone.");
  await expect(issues).toContainText("Check seasonal access.");
  await expect(review.locator(".verification-card")).toContainText("Checks passed");
});

test("failed checks share the separate route review disclosure with issues", async ({ page }) => {
  await openGeneratedRoute(page, buildRouteResult({ errors: ["Check seasonal access."] }));
  await page.locator(".candidate-card").nth(1).click();

  const review = page.locator(".route-review-box");
  await expect(review).toBeVisible();
  await review.locator(":scope > summary").click();
  await expect(review.locator(".route-issues")).toContainText("Check seasonal access.");
  await expect(review.locator(".verification-card")).toContainText("items to check");
  await expect(review.locator(".gate-list li").first()).toBeVisible();
});

test("suggested generations explain which shape the planner selected", async ({ page }) => {
  await openGeneratedRoute(
    page,
    buildRouteResult({
      suggested_shape: "diamond",
      suggestion_reason:
        "For running, it aligns with the ordered street bearings and stays on one continuous stroke.",
    }),
  );

  const notice = page.locator(".notice--info");
  await expect(notice).toContainText("Suggested shape");
  await expect(notice).toContainText("Diamond");
  await expect(notice).toContainText("aligns with the ordered street bearings");
});

test("a generated custom drawing is clearly explained", async ({ page }) => {
  const result = buildRouteResult({
    prompt: "a platypus in Debrecen, cycling, 20 km",
    intent: {
      shape: "platypus",
      text: null,
      city: "Debrecen",
      sport: "bike",
      distance_km: 20,
      style: null,
    },
    shape: { name: "platypus", closed: true, source: "llm", n_paths: 1 },
    requested_shape: "platypus",
  });
  result.candidates = result.candidates.map((candidate) => ({
    ...candidate,
    shape_name: "platypus",
    shape_source: "llm",
  }));
  result.candidate_summary = {
    ...result.candidate_summary,
    selected_shape: "platypus",
  };

  await openGeneratedRoute(page, result);

  const notice = page.locator(".notice--info").filter({ hasText: "Made from your idea" });
  await expect(notice).toContainText("created for your description");
  await expect(notice).toContainText("Compare the dashed drawing");
});

test("an independently reviewed AI drawing shows its semantic result", async ({ page }) => {
  const result = buildRouteResult({
    shape: {
      name: "waving robot",
      closed: true,
      source: "llm",
      n_paths: 1,
      generated_candidate_count: 4,
      semantic_verification: {
        score: 0.86,
        independent: true,
        method: "rendered-image-independent",
        cue_results: [
          { feature_id: "head", present: true },
          { feature_id: "arm", present: true },
          { feature_id: "legs", present: false },
        ],
      },
    },
  });
  result.candidates = result.candidates.map((candidate) => ({
    ...candidate,
    shape_name: "waving robot",
    shape_source: "llm",
  }));

  await openGeneratedRoute(page, result);

  const notice = page.locator(".notice--info").filter({ hasText: "Made from your idea" });
  await expect(notice).toContainText("sketched 4 different versions");
  await expect(notice).toContainText("scored it 86%");
  await expect(notice).toContainText("found 2 of 3 defining features");

  await page.getByText("Drawing recognition details", { exact: true }).click();
  const audit = page.locator(".ai-recognition-card");
  await expect(audit.locator("li")).toHaveCount(3);
  await expect(audit).toContainText("Head");
  await expect(audit).toContainText("Legs");
  await expect(audit).toContainText("Missing");
});

test("a same-provider AI drawing review is disclosed as a self-check", async ({ page }) => {
  const result = buildRouteResult({
    shape: {
      name: "walking robot",
      closed: true,
      source: "llm",
      n_paths: 1,
      generated_candidate_count: 2,
      semantic_verification: {
        score: 0.78,
        independent: false,
        method: "rendered-image-self-review",
        cue_results: [
          { feature_id: "antenna", present: true, score: 0.8 },
          { feature_id: "walking_pose", present: false, score: 0.4 },
        ],
      },
    },
  });
  result.candidates = result.candidates.map((candidate) => ({
    ...candidate,
    shape_name: "walking robot",
    shape_source: "llm",
  }));

  await openGeneratedRoute(page, result);

  const notice = page.locator(".notice--info").filter({ hasText: "Made from your idea" });
  await expect(notice).toContainText("A disclosed AI self-check scored it 78%");
  await page.getByText("Drawing recognition details", { exact: true }).click();
  await expect(page.locator(".ai-recognition-card")).toContainText(
    "A disclosed AI self-check looks",
  );
});
