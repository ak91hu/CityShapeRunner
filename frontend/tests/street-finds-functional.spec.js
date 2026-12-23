import AxeBuilder from "@axe-core/playwright";
import { expect, test } from "playwright/test";

import { installCommonMocks, mockGeneration } from "./support/functional-fixtures.js";

const ring = [[46.25, 20.14], [46.26, 20.145], [46.255, 20.16], [46.25, 20.14]];
const find = (shape, label, strong) => ({
  shape,
  label,
  likeness: strong ? 0.905 : 0.64,
  strong,
  distance_km: 10.6,
  away_km: 0.8,
  outline: ring,
  street_preview: ring,
  placement: {
    center_lat: 46.2551, center_lon: 20.1489, scale_m: 2251, rotation_deg: 350,
    search_radius_m: 200, street_guides: ring,
  },
});
const report = {
  place: "Szeged",
  center: [46.253, 20.1414],
  sport: "run",
  distance_km: 10,
  shapes_tested: 86,
  placements_tested: 1587145,
  finds: [find("swan", "Swan", true), find("bow_tie", "Bow Tie", false)],
};

async function mockFinds(page, body = report, status = 200) {
  const requests = [];
  await page.route("**/street-finds", (route) => {
    if (route.request().method() === "GET") return route.fallback();
    requests.push(route.request().postDataJSON());
    return route.fulfill({ status, contentType: "application/json", body: JSON.stringify(body) });
  });
  return requests;
}

async function openStreets(page, path = "/") {
  await page.goto(path);
  await page.getByRole("radio", { name: "Find one in my streets" }).check();
}

test.beforeEach(async ({ page }) => {
  await installCommonMocks(page);
});

test("a visitor without an idea gets drawings from their streets and routes one", async ({ page }) => {
  const searches = await mockFinds(page);
  const generation = await mockGeneration(page);
  await openStreets(page);
  await expect(page.getByLabel("Drawing and location")).toBeHidden();
  await page.getByLabel("Where do you run or ride?").fill("Szeged");
  await page.getByRole("button", { name: "Look in these streets" }).click();

  await expect(page.getByRole("heading", { name: "2 drawings found near Szeged" })).toBeFocused();
  expect(searches).toEqual([{ place: "Szeged", sport: "run", distance_km: 10 }]);
  await expect(page.locator(".find-card").first()).toContainText(/Strong match · 91% likeness\s*0\.8 km east of this place/);
  await expect(page.locator(".find-card").last()).toContainText("Loose match");
  const accessibility = await new AxeBuilder({ page }).include(".designer-card").analyze();
  expect(accessibility.violations).toEqual([]);

  await page.getByRole("button", { name: "Create route: Swan, 10.6 km" }).click();
  await expect(page.locator("#route-result")).toBeVisible();
  expect(generation.requests).toHaveLength(1);
  expect(generation.requests[0]).toMatchObject({
    prompt: "swan in Szeged, running, about 10.6 km",
    map_placement: report.finds[0].placement,
    intent_override: { shape: "swan", city: "Szeged", sport: "run", distance_km: 10.6 },
  });
});

test("a ready drawing is shared as its own page", async ({ page }) => {
  await mockFinds(page, { ...report, ready: true, finds: [{ ...report.finds[0], page: "/drawings/szeged/swan-10-6-km" }] });
  await page.addInitScript(() => {
    Object.defineProperty(navigator, "clipboard", { value: { writeText: async (text) => { window.copiedLink = text; } } });
  });
  await openStreets(page);
  await page.getByLabel("Where do you run or ride?").fill("Szeged");
  await page.getByRole("button", { name: "Look in these streets" }).click();
  await page.getByRole("button", { name: "Copy link to Swan, 10.6 km" }).click();
  await expect(page.getByText("Link copied.")).toBeVisible();
  expect(new URL(await page.evaluate(() => window.copiedLink)).pathname).toBe("/drawings/szeged/swan-10-6-km");
});

test("a copied link opens the same drawing for someone else", async ({ page }) => {
  await mockFinds(page);
  const generation = await mockGeneration(page);
  await page.addInitScript(() => {
    Object.defineProperty(navigator, "clipboard", {
      value: { writeText: async (text) => { window.copiedLink = text; } },
    });
  });
  await openStreets(page);
  await page.getByLabel("Where do you run or ride?").fill("Szeged");
  await page.getByRole("button", { name: "Look in these streets" }).click();
  await page.getByRole("button", { name: "Copy link to Swan, 10.6 km" }).click();
  await expect(page.getByText("Link copied.")).toBeVisible();

  await page.goto(await page.evaluate(() => window.copiedLink));
  await expect(page.locator("#route-result")).toBeVisible();
  expect(generation.requests).toHaveLength(1);
  expect(generation.requests[0].map_placement).toEqual(report.finds[0].placement);
});

test("missing input, no drawings, and a busy map each say what to do", async ({ page }) => {
  const searches = await mockFinds(page, { ...report, finds: [] });
  await openStreets(page);
  const place = page.getByLabel("Where do you run or ride?");
  const submit = page.getByRole("button", { name: "Look in these streets" });
  await submit.click();
  await expect(place).toBeFocused();
  await expect(page.getByText("Enter a place, or use your location.")).toBeVisible();
  await place.fill("Tihany");
  await page.locator("#find-distance").fill("90");
  await submit.click();
  await expect(page.getByText("Enter a distance from 4 to 25 km.")).toBeVisible();
  expect(searches).toHaveLength(0);

  await page.locator("#find-distance").fill("8");
  await submit.click();
  await expect(page.getByRole("heading", { name: "No clear drawing in these streets" })).toBeVisible();

  await mockFinds(page, { detail: "The street map service is busy. Try again in a minute." }, 503);
  await submit.click();
  await expect(page.getByRole("alert").filter({ hasText: "The street map service is busy" })).toBeVisible();
  await expect(place).toHaveValue("Tihany");
});

test("a shared browser location is sent as a point and never named in links", async ({ page, context }) => {
  await context.grantPermissions(["geolocation"]);
  await context.setGeolocation({ latitude: 46.25312345, longitude: 20.14149876 });
  const searches = await mockFinds(page, { ...report, place: "your location" });
  await openStreets(page);
  await page.getByRole("button", { name: "Use my location" }).click();
  await expect(page.getByLabel("Where do you run or ride?")).toHaveValue("Your location");
  await page.getByRole("button", { name: "Look in these streets" }).click();
  await expect(page.getByRole("heading", { name: "2 drawings found near you" })).toBeVisible();
  expect(searches[0]).toEqual({ latitude: 46.2531, longitude: 20.1415, sport: "run", distance_km: 10 });
});

test("the street search reflows at 320 CSS pixels", async ({ page }) => {
  await page.setViewportSize({ width: 320, height: 720 });
  await mockFinds(page);
  await openStreets(page);
  await page.getByLabel("Where do you run or ride?").fill("Szeged");
  await page.getByRole("button", { name: "Look in these streets" }).click();
  await expect(page.locator(".find-card")).toHaveCount(2);
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(320);
});

const ready = (shape, label, city) => ({
  ...find(shape, label, true), sport: "run", seen_as: shape, away_km: null,
  page: `/drawings/pecs/${shape}-10-6-km`, ...(city ? { city } : {}),
});

async function mockCatalog(page, catalog) {
  await page.route("**/street-finds", (route) => (
    route.request().method() === "GET"
      ? route.fulfill({ contentType: "application/json", body: JSON.stringify(catalog) })
      : route.fallback()
  ));
}

test("a small server offers its prepared cities and checked drawings", async ({ page }) => {
  await mockCatalog(page, {
    anywhere: false,
    cities: [{ name: "Szeged", finds: 9 }, { name: "Pécs", finds: 12 }],
    featured: [ready("cat", "Cat", "Pécs")],
  });
  const searches = await mockFinds(page, { ...report, ready: true, finds: [ready("heart", "Heart")] });
  const generation = await mockGeneration(page);
  await openStreets(page);
  await expect(page.getByRole("heading", { name: "Already found and checked" })).toBeVisible();
  await expect(page.locator(".find-card")).toContainText("10.6 km run · 91% likeness");
  const accessibility = await new AxeBuilder({ page }).include(".designer-card").analyze();
  expect(accessibility.violations).toEqual([]);

  await page.getByRole("button", { name: "Szeged", exact: true }).click();
  await expect(page.getByRole("heading", { name: "1 drawing found near Szeged" })).toBeFocused();
  expect(searches).toEqual([{ place: "Szeged", sport: "run", distance_km: 10 }]);
  await expect(page.getByText("Checked on connected streets, and compared with the drawing by an AI.")).toBeVisible();
  await page.getByRole("button", { name: "Create route: Heart, 10.6 km" }).click();
  await expect(page.locator("#route-result")).toBeVisible();
  expect(generation.requests[0].map_placement).toEqual(report.finds[0].placement);
});

test("ready drawings and their search are on the first screen", async ({ page }) => {
  await mockCatalog(page, {
    anywhere: false,
    cities: [{ name: "Pécs", finds: 12 }],
    featured: [
      ready("cat", "Cat", "Pécs"),
      ready("heart", "Heart", "Pécs"),
    ],
  });
  await page.goto("/");
  const strip = page.getByRole("region", { name: "12 ready-made GPS drawings" });
  await expect(strip.getByRole("heading", { level: 2 })).toBeInViewport();
  await expect(strip.getByRole("link", { name: "Browse all 12 drawings" })).toHaveAttribute("href", "/drawings");
  await expect(strip.getByRole("link", { name: "Pécs 12" })).toHaveAttribute("href", "/drawings?q=P%C3%A9cs");
  const accessibility = await new AxeBuilder({ page }).include(".ready-drawings").analyze();
  expect(accessibility.violations).toEqual([]);
  await page.route("**/drawings?*", (route) => route.fulfill({ contentType: "text/html", body: "<h1>Found</h1>" }));
  await strip.getByRole("combobox", { name: "City or drawing" }).fill("Pécs");
  await strip.getByRole("button", { name: "Search" }).click();
  await expect(page).toHaveURL(/\/drawings\?q=P%C3%A9cs$/);
  await page.goto("/");
  await expect(strip.getByRole("link", { name: /^Cat/ })).toHaveAttribute("href", "/drawings/pecs/cat-10-6-km");
  await strip.getByRole("link", { name: "Create your own drawing" }).click();
  await expect(page.getByRole("heading", { name: "Describe your route" })).toBeInViewport();
});

test.describe("a Hungarian visitor", () => {
  test.use({ locale: "hu-HU" });
  test("gets the same English page as everyone", async ({ page }) => {
    await mockCatalog(page, {
      anywhere: false,
      cities: [{ name: "Pécs", finds: 1200 }],
      featured: [ready("cat", "Cat", "Pécs")],
    });
    await page.goto("/");
    const strip = page.locator(".ready-drawings");
    await expect(strip.getByRole("heading", { level: 2 })).toHaveText("1,200 ready-made GPS drawings");
    await expect(strip.getByRole("link", { name: /^Cat/ })).toHaveAttribute("href", "/drawings/pecs/cat-10-6-km");
    await expect(page.locator('a[href^="/rajzok"]')).toHaveCount(0);
  });
});

test("long lists open in steps and the activity updates prepared results", async ({ page }) => {
  const names = Array.from({ length: 10 }, (_, index) => `City ${String.fromCharCode(65 + index)}`);
  await mockCatalog(page, {
    anywhere: false, featured: [],
    cities: names.map((name, index) => ({ name, finds: 20 - index })),
  });
  const many = Array.from({ length: 8 }, (_, index) => {
    const item = ready("heart", `Heart ${index + 1}`);
    return { ...item, placement: { ...item.placement, center_lat: 46 + index / 100 } };
  });
  const searches = await mockFinds(page, { ...report, place: "City J", ready: true, finds: many });
  await openStreets(page);
  await page.getByRole("button", { name: "2 more" }).click();
  await expect(page.getByRole("button", { name: "City I" })).toBeFocused();
  await page.getByRole("button", { name: "City J" }).click();
  await expect(page.getByRole("button", { name: "City J" })).toHaveAttribute("aria-pressed", "true");
  await expect(page.locator(".find-card")).toHaveCount(6);
  await page.getByRole("button", { name: "Show all 8 drawings" }).click();
  await expect(page.locator(".find-card")).toHaveCount(8);
  await expect(page.getByRole("button", { name: /Create route: Heart 7/ })).toBeFocused();
  await page.getByRole("radio", { name: "Cycling" }).check({ force: true });
  await expect.poll(() => searches.map(({ sport }) => sport)).toEqual(["run", "bike"]);
});

test("an unprepared place offers the nearest city or an own drawing", async ({ page }) => {
  await mockCatalog(page, { anywhere: false, cities: [{ name: "Szeged", finds: 9 }], featured: [] });
  const searches = await mockFinds(page, {
    ...report, place: "Tihany", ready: true, finds: [], nearest: { name: "Szeged", away_km: 180 },
  });
  await openStreets(page);
  await page.getByLabel("Where do you run or ride?").fill("Tihany");
  await page.getByRole("button", { name: "Look in these streets" }).click();
  await expect(page.getByRole("heading", { name: "No ready runs near Tihany yet" })).toBeFocused();
  await page.getByRole("button", { name: "Show Szeged, 180 km away" }).click();
  await expect.poll(() => searches.map(({ place }) => place)).toEqual(["Tihany", "Szeged"]);
  await page.getByRole("button", { name: "Describe my own drawing" }).click();
  await expect(page.getByLabel("Drawing and location")).toBeFocused();
});

test("results survive creating a route, and editing it opens the written request", async ({ page }) => {
  const searches = await mockFinds(page);
  await mockGeneration(page);
  await openStreets(page);
  await page.getByLabel("Where do you run or ride?").fill("Szeged");
  await page.getByRole("button", { name: "Look in these streets" }).click();
  await page.getByRole("button", { name: "Create route: Swan, 10.6 km" }).click();
  await expect(page.locator("#route-result")).toBeVisible();

  await page.getByRole("link", { name: "Create route" }).first().click();
  await expect(page.locator(".find-card")).toHaveCount(2);
  await expect(page.getByLabel("Where do you run or ride?")).toHaveValue("Szeged");
  expect(searches).toHaveLength(1);

  await page.route("**/generate", (route) => route.fulfill({
    status: 500, contentType: "application/json", body: JSON.stringify({ detail: "No route today." }),
  }));
  await page.getByRole("button", { name: "Create route: Bow Tie, 10.6 km" }).click();
  await page.getByRole("button", { name: "Edit route idea" }).click();
  await expect(page.getByLabel("Drawing and location")).toBeFocused();
  await expect(page.getByLabel("Drawing and location")).toHaveValue(/bow tie in Szeged/);
});

test("a late or replaced location never renames the results on screen", async ({ page }) => {
  await page.addInitScript(() => {
    Object.defineProperty(navigator, "geolocation", {
      value: { getCurrentPosition: (found) => { window.answerLocation = () => found({ coords: { latitude: 46.2, longitude: 20.1 } }); } },
    });
  });
  await mockFinds(page);
  const generation = await mockGeneration(page);
  await openStreets(page);
  await page.getByRole("button", { name: "Use my location" }).click();
  await page.getByLabel("Where do you run or ride?").fill("Szeged");
  await page.evaluate(() => window.answerLocation());
  await expect(page.getByLabel("Where do you run or ride?")).toHaveValue("Szeged");

  await page.getByRole("button", { name: "Use my location" }).click();
  await page.evaluate(() => window.answerLocation());
  await page.getByRole("button", { name: "Look in these streets" }).click();
  await expect(page.getByRole("heading", { name: "2 drawings found near you" })).toBeVisible();
  await page.getByRole("button", { name: "Enter a place" }).click();
  await expect(page.getByRole("heading", { name: "2 drawings found near you" })).toBeVisible();
  await page.getByRole("button", { name: "Create route: Swan, 10.6 km" }).click();
  await expect(page.locator("#route-result")).toBeVisible();
  expect(generation.requests[0].intent_override.city).toBe("the chosen area");
});

test("a shared drawing that cannot be routed stays one press away", async ({ page }) => {
  await page.route("**/generate*", (route) => route.fulfill({ status: 503, contentType: "application/json", body: JSON.stringify({ detail: "Busy" }) }));
  await page.goto("/?drawing=swan&at=46.2551,20.1489&size=2251&turn=350&km=10&sport=run&place=Szeged");
  await expect(page.getByRole("alert")).toBeVisible();
  await expect(page.getByRole("heading", { name: "Your drawing: swan in Szeged" })).toBeVisible();
  await expect(page.getByRole("button", { name: "Create this route" })).toBeEnabled();
  await expect(page.locator(".ready-drawings")).toHaveCount(0);
});

test("a server without any drawings hides the search but still opens shared ones", async ({ page }) => {
  await mockCatalog(page, { anywhere: false, cities: [], featured: [] });
  const generation = await mockGeneration(page);
  await page.goto("/");
  await expect(page.getByLabel("Drawing and location")).toBeVisible();
  await expect(page.getByRole("radio", { name: "Find one in my streets" })).toHaveCount(0);

  await page.goto("/?drawing=swan&at=46.2551,20.1489&size=2251&turn=350&km=10&sport=run&place=Szeged");
  await expect(page.locator("#route-result")).toBeVisible();
  expect(generation.requests).toHaveLength(1);
});
