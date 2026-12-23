// Filters, GPX download and sharing on the prepared drawing pages (api/pages.py).
// The pages work without it: every control below stays hidden until this runs.
const FIRST_CARDS = 24;

const filters = document.querySelector(".filters");
if (filters) {
  const cards = [...document.querySelector(".grid").children];
  const more = document.querySelector("[data-more]");
  const count = filters.querySelector("[role=status]");
  let limit = FIRST_CARDS;

  const show = () => {
    const [from, to] = (filters.km.value || "0-999").split("-").map(Number);
    const fitting = cards.filter(({ dataset }) =>
      dataset.km >= from && dataset.km < to && (!filters.shape.value || dataset.shape === filters.shape.value));
    const shown = new Set(fitting.slice(0, limit));
    for (const card of cards) card.hidden = !shown.has(card);
    more.hidden = fitting.length <= limit;
    count.textContent = fitting.length ? filters.dataset.count.replace("{count}", fitting.length) : filters.dataset.nothing;
    return fitting;
  };

  filters.addEventListener("change", () => { limit = FIRST_CARDS; show(); });
  filters.addEventListener("submit", (event) => event.preventDefault());
  more.addEventListener("click", () => {
    const next = limit;
    limit = Infinity;
    show()[next].firstElementChild.focus();
  });
  filters.hidden = false;
  show();
}

const actions = document.querySelector(".actions");
if (actions) {
  const text = JSON.parse(actions.dataset.text);
  const status = document.querySelector(".status");
  const gpx = actions.querySelector("[data-gpx]");
  const share = actions.querySelector("[data-share]");
  let ready = null;

  const save = () => {
    const link = document.createElement("a");
    link.href = URL.createObjectURL(new Blob([ready.gpx], { type: "application/gpx+xml" }));
    link.download = `${location.pathname.split("/").slice(2).join("-")}.gpx`;
    link.click();
    setTimeout(() => URL.revokeObjectURL(link.href), 60_000);
    status.textContent = text.done.replace("{km}", ready.distance_km.toLocaleString(document.documentElement.lang));
  };

  gpx.addEventListener("click", async () => {
    if (ready) return save();
    gpx.disabled = true;
    status.textContent = text.working;
    try {
      const answer = await fetch("/generate", {
        method: "POST", headers: { "Content-Type": "application/json" }, body: gpx.dataset.gpx,
      });
      if (answer.status === 429 || answer.status === 503) {
        status.textContent = text.busy;
      } else {
        const route = answer.ok ? await answer.json() : {};
        // The same rule as in the planner: no file for a route below the limits.
        if (route.gpx && route.snapped && !route.below_threshold) {
          ready = route;
          save();
        } else {
          status.textContent = text.failed;
        }
      }
    } catch {
      status.textContent = text.offline;
    } finally {
      gpx.disabled = false;
    }
  });

  share.addEventListener("click", async () => {
    const link = location.origin + location.pathname;
    try {
      if (navigator.share) {
        await navigator.share({ title: document.title, url: link });
      } else {
        await navigator.clipboard.writeText(link);
        status.textContent = text.copied;
      }
    } catch (error) {
      if (error.name !== "AbortError") status.textContent = text.copy.replace("{link}", link);
    }
  });

  gpx.hidden = false;
  share.hidden = false;
}
