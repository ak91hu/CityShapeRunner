import AxeBuilder from "@axe-core/playwright";
import { expect, test } from "playwright/test";

import { installCommonMocks, openGeneratedRoute } from "./support/functional-fixtures.js";

// A 400 m corner: north, then east.
const NORTH = 1 / 111_195;
const EAST = NORTH / Math.cos((46.25 * Math.PI) / 180);
const at = (north, east) => ({ latitude: 46.25 + north * NORTH, longitude: 20.14 + east * EAST });
const guide = (progress) => ({
  points: [[0, 0], [200, 0], [200, 200]].map(([north, east]) => Object.values(at(north, east))),
  name: "Corner", sport: "run", progress, savedAt: Date.now(),
});

async function openSaved(page, progress = 0) {
  await page.addInitScript((saved) => {
    if (!sessionStorage.getItem("seeded")) localStorage.setItem("paceasso-follow-v1", JSON.stringify(saved));
    sessionStorage.setItem("seeded", "yes");
    window.spoken = [];
    window.locks = 0;
    // Not every test browser can speak.
    window.SpeechSynthesisUtterance = class { constructor(text) { this.text = text; } };
    Object.defineProperty(window, "speechSynthesis", {
      value: { cancel: () => {}, speak: (words) => window.spoken.push(words.text) },
    });
    Object.defineProperty(navigator, "wakeLock", {
      value: { request: async () => { window.locks += 1; return { release: async () => { window.locks -= 1; } }; } },
    });
    let send;
    Object.defineProperty(navigator, "geolocation", {
      value: {
        watchPosition: (found, failed) => { send = { found, failed }; return 1; },
        clearWatch: () => { send = null; },
        getCurrentPosition: () => {},
      },
    });
    window.fix = (coords, accuracy = 8) => send?.found({ coords: { ...coords, accuracy } });
    window.failLocation = (code) => send?.failed({ code });
  }, guide(progress));
  await page.goto("/");
}
const fix = (page, north, east, accuracy) =>
  page.evaluate(([coords, metres]) => window.fix(coords, metres), [at(north, east), accuracy]);

test.beforeEach(async ({ page }) => {
  await installCommonMocks(page);
  await page.route("https://tiles.openfreemap.org/**", (route) => route.fulfill({
    status: 200, contentType: "application/json", body: JSON.stringify({ version: 8, sources: {}, layers: [] }),
  }));
  await page.route("**/walkthrough-diagnostics", (route) => route.fulfill({ status: 204 }));
});

test("the phone names each turn, warns off the line, and notices the finish", async ({ page }) => {
  await openSaved(page);
  await page.getByRole("button", { name: "Continue", exact: true }).click();
  const dialog = page.getByRole("dialog");
  const heading = dialog.getByRole("heading", { level: 2 });
  await expect(heading).toHaveText("Follow the Corner line");
  await dialog.getByRole("button", { name: "Start following" }).click();
  await expect(heading).toHaveText("Waiting for a GPS signal…");

  await fix(page, 20, 0);
  await expect(heading).toHaveText("Turn right");
  await expect(dialog).toContainText("in 180 m");
  expect(await page.evaluate(() => window.spoken)).toEqual(["Following the line."]);
  await fix(page, 100, 0);
  await fix(page, 150, 0);
  await expect.poll(() => page.evaluate(() => window.spoken.at(-1))).toBe("In 50 metres, Turn right");
  await expect.poll(() => page.evaluate(() => window.locks)).toBe(1);

  await fix(page, 150, 5, 90);
  await expect(dialog).toContainText("Weak GPS signal");
  for (let count = 0; count < 3; count += 1) await fix(page, 150, -90);
  await expect(heading).toHaveText("Off the line: go 90 m east");
  await fix(page, 180, 0);
  await expect(heading).toHaveText("Turn right");

  await fix(page, 200, 100);
  await expect(heading).toHaveText("Follow the line to the finish");
  await fix(page, 200, 190);
  await expect(heading).toHaveText("Drawing finished");
  await expect.poll(() => page.evaluate(() => window.locks)).toBe(0);
  await dialog.getByRole("button", { name: "Done" }).click();
  await expect(page.getByRole("dialog")).toHaveCount(0);
  await expect(page.getByText("Unfinished drawing")).toHaveCount(0);
});

test("progress survives a closed page, and can be discarded", async ({ page }) => {
  await openSaved(page);
  await page.getByRole("button", { name: "Continue", exact: true }).click();
  await page.getByRole("button", { name: "Start following" }).click();
  await fix(page, 0, 0);
  await fix(page, 100, 0);
  await expect(page.getByRole("dialog")).toContainText("100 m of 400 m");
  await page.reload();
  await expect(page.getByText("You had done 100 m when you stopped.")).toBeVisible();
  await page.getByRole("button", { name: "Discard" }).click();
  await page.reload();
  await expect(page.getByRole("radio", { name: "Personal" })).toBeVisible();
  await expect(page.getByText("Unfinished drawing")).toHaveCount(0);
});

test("a blocked location says how to continue", async ({ page }) => {
  await openSaved(page);
  await page.getByRole("button", { name: "Continue", exact: true }).click();
  await page.getByRole("button", { name: "Start following" }).click();
  await page.evaluate(() => window.failLocation(1));
  await expect(page.getByRole("dialog").getByRole("heading")).toContainText("Location access is blocked");
});

test("a checked route can be followed, and the guide fits and is accessible", async ({ page }) => {
  await openGeneratedRoute(page);
  const follow = page.getByRole("button", { name: "Follow on this phone" });
  await follow.click();
  const dialog = page.getByRole("dialog");
  await expect(dialog.getByRole("button", { name: "Start following" })).toBeFocused();
  await expect(dialog.getByRole("link", { name: "Directions to the start" })).toHaveAttribute("href", /destination=-?\d+\.\d+,-?\d+\.\d+$/);
  const box = await dialog.boundingBox();
  const size = page.viewportSize();
  expect([Math.round(box.width), Math.round(box.height)]).toEqual([size.width, size.height]);
  const { violations } = await new AxeBuilder({ page }).include("dialog").analyze();
  expect(violations).toEqual([]);
  await page.keyboard.press("Escape");
  await expect(dialog).toHaveCount(0);
  await expect(follow).toBeFocused();
});
