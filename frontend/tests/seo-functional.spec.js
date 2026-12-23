import { expect, test } from "playwright/test";

test("the initial HTML is useful to crawlers and survives a JavaScript failure", async ({
  request,
}) => {
  const response = await request.get("/");
  expect(response.ok()).toBe(true);
  const html = await response.text();

  expect(html).toContain('<h1><span class="static-brand-name">Paceasso</span><span class="static-brand-subtitle">GPS Art Wizzard</span></h1>');
  expect(html).toContain('rel="canonical"');
  expect(html).toContain('property="og:title"');
  expect(html).toContain('type="application/ld+json"');
  expect(html).toContain("Multiple routed candidate comparison");
});

test("robots and the initial HTML lead to the server's drawing pages", async ({ request }) => {
  const robotsResponse = await request.get("/robots.txt");
  expect(robotsResponse.ok()).toBe(true);
  expect(await robotsResponse.text()).toMatch(/Disallow: \/\?drawing=[\s\S]*Sitemap: https:\/\/paceasso\.site\/sitemap\.xml/);

  const html = await (await request.get("/")).text();
  expect(html).toContain('href="/drawings"');
  expect(html).toContain('<html lang="en"');
  const image = html.match(/property="og:image" content="https:\/\/paceasso\.site([^"]+)"/)[1];
  expect((await request.get(image)).headers()["content-type"]).toBe("image/png");
});

test("the hydrated planner leads with a short, explicit creation path", async ({ page }) => {
  await page.route("**/gallery*", (route) =>
    route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({ configured: true, assets: [], next_cursor: null }),
    }),
  );
  await page.goto("/");

  await expect(page.getByRole("heading", { level: 1, name: "Create GPS art on real streets." })).toBeVisible();
  await expect(page.getByRole("link", { name: "Paceasso GPS Art Wizzard home" })).toContainText("GPS Art Wizzard");
  const progress = page.getByRole("list", { name: "Route creation progress" });
  await expect(progress).toContainText("Describe your idea");
  await expect(progress).toContainText("Review the request");
  await expect(progress).toContainText("Choose and download");
});
