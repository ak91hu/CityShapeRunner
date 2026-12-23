import { useEffect, useMemo, useRef, useState } from "react";
import { findStreetDrawings } from "./api.js";
import {
  FIND_DISTANCE,
  buildFindLink,
  findRequest,
  previewPaths,
  shortPlace,
  validateFindDistance,
  whereFrom,
} from "./streetFinds.js";

const FIRST_CARDS = 6;
const FIRST_CITIES = 8;

function FindPreview({ outline, streets }) {
  const [outlinePath, streetPath] = useMemo(
    () => previewPaths([outline, streets]),
    [outline, streets],
  );
  return (
    <svg className="find-preview" viewBox="0 0 200 200" aria-hidden="true">
      <path className="find-preview-outline" d={outlinePath} />
      <path className="find-preview-streets" d={streetPath} />
    </svg>
  );
}

function findOf(item, sport, place) {
  return {
    shape: item.shape,
    sport: item.sport ?? sport,
    distanceKm: Math.min(FIND_DISTANCE.maximum, Math.max(FIND_DISTANCE.minimum, item.distance_km)),
    place: item.city ?? place,
    placement: item.placement,
  };
}

const READY_TEXT = {
  en: {
    title: (total) => `${total} ready-made GPS drawings`,
    lead: (places) => `Pick one, download the GPX, and go. They wait in ${places} places, already checked on connected streets.`,
    field: "City or drawing", hint: "e.g. Budapest or heart", search: "Search", places: "Most drawings",
    all: (total) => `Browse all ${total} drawings`, own: "Create your own drawing", km: (km) => `${km}\u00a0km`,
  },
  hu: {
    title: (total) => `${total} kész GPS‑rajz vár rád`,
    lead: (places) => `Válassz egyet, töltsd le a GPX-et, és indulhatsz. ${places} településen, összefüggő utcákon ellenőrizve.`,
    field: "Település vagy rajz", hint: "pl. Szeged vagy szív", search: "Keresés", places: "Itt van a legtöbb",
    all: (total) => `Mind a ${total} rajz`, own: "Saját rajzot tervezek (angolul)", km: (km) => `${String(km).replace(".", ",")}\u00a0km`,
  },
};

/** The prepared drawings come first: most visitors want to run one, not to design one. */
export function ReadyDrawings({ items, cities, pages, hungarian }) {
  if (items.length === 0) return null;
  const language = hungarian ? "hu" : "en";
  const text = READY_TEXT[language];
  const total = cities.reduce((sum, { finds }) => sum + finds, 0).toLocaleString(language, { useGrouping: "always" });
  const popular = [...cities].sort((a, b) => b.finds - a.finds).slice(0, FIRST_CITIES);
  return (
    <section className="ready-drawings" aria-labelledby="ready-drawings-title" lang={language}>
      <div className="ready-drawings-start">
        <h2 id="ready-drawings-title">{text.title(total)}</h2>
        <p>{text.lead(cities.length)}</p>
        <form action={pages} role="search">
          <label htmlFor="ready-place">{text.field}</label>
          <div>
            <input id="ready-place" type="search" name="q" list="ready-places" maxLength={60} placeholder={text.hint} required />
            <button type="submit" className="button button--primary">{text.search}</button>
          </div>
          <datalist id="ready-places">{cities.map(({ name }) => <option key={name} value={name} />)}</datalist>
        </form>
        <h3>{text.places}</h3>
        <ul className="ready-drawings-places">
          {popular.map(({ name, finds }) => (
            <li key={name}><a href={`${pages}?q=${encodeURIComponent(name)}`}>{name} <small>{finds}</small></a></li>
          ))}
        </ul>
      </div>
      <div className="ready-drawings-examples">
        <ul>
          {items.map((item) => (
            <li key={item.page}>
              <a href={item.page.replace("/drawings", pages)}>
                <FindPreview outline={item.outline} streets={item.street_preview} />
                <strong>{hungarian ? item.label_hu : item.label}</strong>
                <span>{item.city}, {text.km(item.distance_km)}</span>
              </a>
            </li>
          ))}
        </ul>
        <div className="ready-drawings-next">
          <a className="button button--primary" href={pages}>{text.all(total)}</a>
          <a className="button button--secondary" href="#own-drawing">{text.own}</a>
        </div>
      </div>
    </section>
  );
}

// App keeps this, so the results survive creating a route or opening the gallery.
export const EMPTY_STREET_SEARCH = {
  place: "", point: null, sport: "run", distance: "10", report: null, allCards: false,
};

export default function StreetFinds({
  cities, disabled, catalog, sharedFind, search: form, onSearchChange, onCreate, onDescribe,
}) {
  const { place, point, sport, distance, report, allCards } = form;
  const update = (changes) => onSearchChange((current) => ({ ...current, ...changes }));
  const [fieldErrors, setFieldErrors] = useState({});
  const [locating, setLocating] = useState(false);
  const [searching, setSearching] = useState(false);
  const [error, setError] = useState("");
  const [allCities, setAllCities] = useState(false);
  const [linkNotice, setLinkNotice] = useState({ key: null, text: "", link: "" });
  const requestRef = useRef(null);
  const locateRef = useRef(null);
  // What the last action revealed; coming back to old results moves no focus.
  const revealRef = useRef(null);
  const placeRef = useRef(null);
  const distanceRef = useRef(null);
  const resultsRef = useRef(null);
  const nextCardRef = useRef(null);
  const nextCityRef = useRef(null);

  useEffect(() => () => requestRef.current?.abort(), []);
  useEffect(() => {
    if (report && revealRef.current === "results") resultsRef.current?.focus();
  }, [report]);
  // The pressed "show more" button disappears, so focus goes to what it revealed.
  useEffect(() => {
    if (allCards && revealRef.current === "cards") nextCardRef.current?.focus();
  }, [allCards]);
  useEffect(() => {
    if (allCities) nextCityRef.current?.focus();
  }, [allCities]);

  function locate() {
    if (!navigator.geolocation) {
      setFieldErrors({ place: "This browser does not provide location access. Enter a place instead." });
      return;
    }
    const attempt = {};
    locateRef.current = attempt;
    setLocating(true);
    navigator.geolocation.getCurrentPosition(
      ({ coords }) => {
        if (locateRef.current !== attempt) return;
        update({
          place: "",
          point: {
            latitude: Number(coords.latitude.toFixed(4)),
            longitude: Number(coords.longitude.toFixed(4)),
          },
        });
        setFieldErrors({});
        setLocating(false);
      },
      () => {
        if (locateRef.current !== attempt) return;
        setFieldErrors({ place: "Your location could not be read. Enter a place instead." });
        setLocating(false);
      },
      { enableHighAccuracy: false, timeout: 10_000, maximumAge: 60_000 },
    );
  }

  // A place chosen meanwhile wins over a location that arrives late.
  function stopLocating() {
    locateRef.current = null;
    setLocating(false);
  }

  async function search({ city, activity = sport } = {}) {
    const where = city ? { place: city } : point ?? { place: place.trim() };
    stopLocating();
    if (city) update({ point: null, place: city });
    const errors = {
      place: where.place !== "" ? "" : "Enter a place, or use your location.",
      distance: validateFindDistance(distance),
    };
    setFieldErrors(errors);
    if (errors.place) return placeRef.current?.focus();
    if (errors.distance) return distanceRef.current?.focus();

    const controller = new AbortController();
    requestRef.current?.abort();
    requestRef.current = controller;
    setSearching(true);
    setError("");
    update({ report: null, allCards: false });
    try {
      const answer = await findStreetDrawings(
        { ...where, sport: activity, distance_km: Number(distance) },
        { signal: controller.signal },
      );
      revealRef.current = "results";
      update({ report: { ...answer, atPoint: where.place === undefined } });
    } catch (searchError) {
      if (searchError.name !== "AbortError") setError(searchError.message);
    } finally {
      if (requestRef.current === controller) {
        requestRef.current = null;
        setSearching(false);
      }
    }
  }

  function toFind(item) {
    return findOf(item, report?.sport, report && !report.atPoint ? shortPlace(report.place) : "");
  }

  function create(find) {
    const { prompt, payload } = findRequest(find);
    onCreate(prompt, payload);
  }

  async function copyLink(item, key) {
    // A prepared drawing has its own page, which chats show with a picture.
    const link = item.page
      ? new URL(item.page, window.location.href).href
      : buildFindLink(toFind(item), window.location.href);
    try {
      await navigator.clipboard.writeText(link);
      setLinkNotice({ key, text: "Link copied. It shows where this drawing is.", link: "" });
    } catch {
      setLinkNotice({ key, text: "Copy this link:", link });
    }
  }

  function chooseActivity(value) {
    update({ sport: value });
    // Prepared drawings answer at once; a live search waits for the button.
    if (report?.ready) search({ activity: value });
  }

  const cityNames = [...(catalog?.cities ?? [])].sort((a, b) => b.finds - a.finds).map(({ name }) => name);
  const origin = report?.atPoint ? "you" : cityNames.includes(report?.place) ? "the centre" : "this place";

  function cards(items) {
    return (
      <ul className="find-list">
        {items.map((item, index) => {
          const key = [item.shape, item.sport, item.placement.center_lat, item.placement.center_lon].join("-");
          return (
            <li className="find-card" key={key}>
              <FindPreview outline={item.outline} streets={item.street_preview} />
              <h4>{item.label}{item.city ? `, ${item.city}` : ""}</h4>
              <p>
                <strong>{item.distance_km} km {(item.sport ?? report?.sport) === "bike" ? "ride" : "run"}</strong>
                {" "}· {item.seen_as ? "" : item.strong ? "Strong match · " : "Loose match · "}
                {Math.round(item.likeness * 100)}% likeness
                {item.away_km !== null && <><br />{whereFrom(report.center, item.placement, item.away_km)} of {origin}</>}
              </p>
              <button type="button" ref={index === FIRST_CARDS ? nextCardRef : undefined} className="button button--primary" disabled={disabled} aria-label={`Create route: ${item.label}, ${item.distance_km} km`} onClick={() => create(toFind(item))}>
                Create route
              </button>
              <button type="button" className="button button--quiet" aria-label={`Copy link to ${item.label}, ${item.distance_km} km`} onClick={() => copyLink(item, key)}>
                Copy link
              </button>
              {linkNotice.key === key && (
                <p className="find-link-notice" role="status">
                  {linkNotice.text}
                  {linkNotice.link && <input readOnly value={linkNotice.link} aria-label="Link to this drawing" onFocus={(event) => event.target.select()} />}
                </p>
              )}
            </li>
          );
        })}
      </ul>
    );
  }

  const placeLabel = report && !report.atPoint ? shortPlace(report.place) : "";

  return (
    <div className="street-finds">
      {sharedFind && (
        <section className="find-shared" aria-labelledby="find-shared-title">
          <h3 id="find-shared-title">
            Someone found a {sharedFind.shape.replaceAll("_", " ")}
            {sharedFind.place ? ` in the streets of ${sharedFind.place}` : " in these streets"}
          </h3>
          <p>
            About {sharedFind.distanceKm} km, {sharedFind.sport === "bike" ? "cycling" : "running"}.
            {catalog && " Create the route, or see what your own streets draw."}
          </p>
          <button type="button" className="button button--primary" disabled={disabled} onClick={() => create(sharedFind)}>
            Create this route
          </button>
        </section>
      )}

      <form className="find-form" hidden={!catalog} onSubmit={(event) => { event.preventDefault(); search(); }} noValidate>
        <div className="field find-place">
          <label htmlFor="find-place">Where do you run or ride?</label>
          <div className="find-place-row">
            <input
              id="find-place"
              ref={placeRef}
              list="find-cities"
              maxLength={180}
              value={point ? "Your location" : place}
              readOnly={Boolean(point)}
              onChange={(event) => { stopLocating(); update({ place: event.target.value }); }}
              placeholder="A city, district, or address"
              aria-invalid={Boolean(fieldErrors.place)}
              aria-describedby={fieldErrors.place ? "find-place-error" : undefined}
            />
            <button
              type="button"
              className="button button--secondary"
              disabled={locating || searching}
              onClick={point ? () => update({ point: null }) : locate}
            >
              {point ? "Enter a place" : locating ? "Locating…" : "Use my location"}
            </button>
          </div>
          <datalist id="find-cities">
            {(catalog && !catalog.anywhere ? catalog.cities.map(({ name }) => name) : cities).map((city) => <option key={city} value={city} />)}
          </datalist>
          {cityNames.length > 0 && (
            <div className="find-cities" role="group" aria-label="Cities with ready drawings">
              <span>Ready now:</span>
              {cityNames.slice(0, allCities ? undefined : FIRST_CITIES).map((name, index) => (
                <button key={name} type="button" ref={index === FIRST_CITIES ? nextCityRef : undefined} aria-pressed={report?.place === name} disabled={disabled || searching} onClick={() => search({ city: name })}>{name}</button>
              ))}
              {!allCities && cityNames.length > FIRST_CITIES && (
                <button type="button" className="find-more-cities" onClick={() => setAllCities(true)}>{cityNames.length - FIRST_CITIES} more</button>
              )}
            </div>
          )}
          {fieldErrors.place && <p id="find-place-error" className="field-error" role="alert">{fieldErrors.place}</p>}
        </div>
        <fieldset className="field field--activity">
          <legend>Activity</legend>
          <div className="activity-options">
            {[["run", "Running"], ["bike", "Cycling"]].map(([value, label]) => (
              <label className="activity-option" key={value}>
                <input type="radio" name="find-activity" value={value} checked={sport === value} onChange={() => chooseActivity(value)} />
                <span>{label}</span>
              </label>
            ))}
          </div>
        </fieldset>
        <div className="field field--distance">
          <label htmlFor="find-distance">How far?</label>
          <div className="input-suffix">
            <input
              id="find-distance"
              ref={distanceRef}
              type="number"
              inputMode="decimal"
              min={FIND_DISTANCE.minimum}
              max={FIND_DISTANCE.maximum}
              value={distance}
              onChange={(event) => update({ distance: event.target.value })}
              aria-invalid={Boolean(fieldErrors.distance)}
              aria-describedby={fieldErrors.distance ? "find-distance-error" : undefined}
            />
            <span>km</span>
          </div>
          {fieldErrors.distance && <p id="find-distance-error" className="field-error" role="alert">{fieldErrors.distance}</p>}
        </div>
        <div className="find-actions">
          <button type="submit" className="button button--primary" disabled={disabled || searching}>
            {searching ? "Looking…" : "Look in these streets"}
          </button>
          {searching && (
            <button type="button" className="button button--quiet" onClick={() => requestRef.current?.abort()}>Cancel</button>
          )}
        </div>
      </form>

      <p className="find-status" role="status">
        {searching && (catalog?.anywhere
          ? "Looking for drawings in these streets. A place we have not prepared can take up to a minute."
          : "Looking for drawings in these streets.")}
      </p>
      {error && <p className="field-error" role="alert">{error}</p>}

      {!report && !searching && !sharedFind && catalog?.featured.length > 0 && (
        <section aria-labelledby="find-featured-title">
          <h3 id="find-featured-title">Already found and checked</h3>
          {cards(catalog.featured)}
        </section>
      )}

      {report && (
        <section aria-labelledby="find-results-title">
          <h3 id="find-results-title" ref={resultsRef} tabIndex={-1}>
            {report.finds.length > 0
              ? `${report.finds.length} drawing${report.finds.length === 1 ? "" : "s"} found near ${placeLabel || "you"}`
              : report.ready ? `No ready ${report.sport === "bike" ? "rides" : "runs"} near ${placeLabel || "you"} yet` : "No clear drawing in these streets"}
          </h3>
          <p className="field-help">
            {report.ready
              ? report.finds.length > 0
                ? "Checked on connected streets, and recognised by an AI from the line alone."
                : "You can still describe a drawing for this place, or look at a city we have prepared."
              : report.finds.length > 0
              ? `We compared ${report.shapes_tested} drawings in ${report.placements_tested.toLocaleString("en")} positions. These are previews: the final route is checked on connected streets before you can download it.`
              : "Railways, water, or sparse streets break up every drawing here. Try another district or a different distance."}
          </p>
          {report.finds.length === 0 && (
            <div className="find-actions">
              <button type="button" className="button button--primary" onClick={onDescribe}>Describe my own drawing</button>
              {report.nearest && (
                <button type="button" className="button button--secondary" onClick={() => search({ city: report.nearest.name })}>
                  Show {report.nearest.name}, {report.nearest.away_km} km away
                </button>
              )}
            </div>
          )}
          {cards(allCards ? report.finds : report.finds.slice(0, FIRST_CARDS))}
          {!allCards && report.finds.length > FIRST_CARDS && (
            <button type="button" className="button button--secondary find-more" onClick={() => { revealRef.current = "cards"; update({ allCards: true }); }}>
              Show all {report.finds.length} drawings
            </button>
          )}
          <p className="field-help">
            Street data <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noreferrer">© OpenStreetMap contributors</a>
          </p>
        </section>
      )}
    </div>
  );
}
