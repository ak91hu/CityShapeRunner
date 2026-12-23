import { readFile } from "node:fs/promises";
import { expect, test } from "playwright/test";

// The markup of api/pages.py that ready-routes.js relies on; tests/test_drawing_pages.py
// checks that the server sends the same hooks.
const document = (body) => `<!doctype html><html lang="hu"><meta charset="utf-8"><title>Szív</title><style>[hidden]{display:none!important}</style>
  <script src="/ready-routes.js" defer></script><body>${body}</body></html>`;

async function open(page, body) {
  await page.route("**/rajzok/szeged/sziv", (route) => route.fulfill({ contentType: "text/html; charset=utf-8", body: document(body) }));
  await page.goto("/rajzok/szeged/sziv");
}

test("a long list opens in steps and filters by distance and drawing", async ({ page }) => {
  const cards = Array.from({ length: 30 }, (_, index) =>
    `<li data-km="${index < 27 ? 7.5 : 12}" data-shape="${index % 2 ? "cat" : "heart"}"><a href="#${index}">Rajz ${index}</a></li>`).join("");
  await open(page, `<form class="filters" hidden data-count="{count} rajz" data-nothing="Nincs ilyen rajz.">
    ${[["", "Mind"], ["0-6", "6 km alatt"], ["6-10", "6–10 km"], ["10-99", "10 km felett"]].map(([value, label]) =>
    `<label><input type="radio" name="km" value="${value}" ${value ? "" : "checked"}>${label}</label>`).join("")}
    <label>Rajz<select name="shape"><option value="">Mind</option><option value="cat">Macska</option></select></label>
    <span role="status"></span></form><ul class="grid">${cards}</ul><button data-more hidden>Mutass többet</button>`);
  const items = page.getByRole("listitem");
  await expect(items).toHaveCount(24);
  await expect(page.getByRole("status")).toHaveText("30 rajz");
  await page.getByRole("button", { name: "Mutass többet" }).click();
  await expect(items).toHaveCount(30);
  await expect(page.getByRole("link", { name: "Rajz 24" })).toBeFocused();
  await page.getByRole("radio", { name: "10 km felett" }).check();
  await expect(items).toHaveCount(3);
  await page.getByRole("combobox", { name: "Rajz" }).selectOption("cat");
  await expect(items).toHaveCount(2);
  await page.getByRole("radio", { name: "6 km alatt" }).check();
  await expect(items).toHaveCount(0);
  await expect(page.getByRole("status")).toHaveText("Nincs ilyen rajz.");
});

const texts = { working: "Ellenőrzés…", done: "Kész: {km} km.", failed: "Nem jött ki.", busy: "Sokan vannak.", offline: "Nincs válasz.", copied: "Másolva.", copy: "{link}" };
const actions = `<div class="actions" data-text='${JSON.stringify(texts)}'>
  <button data-gpx='{"prompt":"heart in Szeged"}' hidden>GPX letöltése</button><button data-share hidden>Megosztás</button></div><p class="status" role="status"></p>`;

test("one button checks the route and saves the GPX", async ({ page }) => {
  const requests = [];
  await page.route("**/generate", (route) => {
    requests.push(route.request().postDataJSON());
    return route.fulfill({ json: { gpx: "<gpx/>", snapped: true, below_threshold: false, distance_km: 8.4 } });
  });
  await open(page, actions);
  for (let press = 0; press < 2; press += 1) {
    const [download] = await Promise.all([
      page.waitForEvent("download"), page.getByRole("button", { name: "GPX letöltése" }).click(),
    ]);
    expect(download.suggestedFilename()).toBe("szeged-sziv.gpx");
    expect(await readFile(await download.path(), "utf8")).toBe("<gpx/>");
  }
  await expect(page.getByRole("status")).toHaveText("Kész: 8,4 km.");
  expect(requests).toEqual([{ prompt: "heart in Szeged" }]);
});

for (const [name, answer, message] of [
  ["a route below the limits", { json: { gpx: "<gpx/>", snapped: true, below_threshold: true } }, texts.failed],
  ["a line that is not on streets", { json: { gpx: "<gpx/>", snapped: false, below_threshold: false } }, texts.failed],
  ["a busy server", { status: 429, json: { detail: "busy" } }, texts.busy],
  ["a server error", { status: 500, body: "no" }, texts.failed],
]) {
  test(`${name} gives an explanation and no file`, async ({ page }) => {
    let downloads = 0;
    page.on("download", () => { downloads += 1; });
    await page.route("**/generate", (route) => route.fulfill(answer));
    await open(page, actions);
    await page.getByRole("button", { name: "GPX letöltése" }).click();
    await expect(page.getByRole("status")).toHaveText(message);
    await expect(page.getByRole("button", { name: "GPX letöltése" })).toBeEnabled();
    expect(downloads).toBe(0);
  });
}
