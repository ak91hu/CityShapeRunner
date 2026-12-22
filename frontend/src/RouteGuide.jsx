import { Suspense, lazy, useEffect, useMemo, useRef, useState } from "react";
import {
  NOT_STARTED, WEAK_FIX_M, buildGuide, clearGuide, compass, followFix, isFinished, nextStep, roundMetres, saveGuide,
} from "./routeGuide.js";
import { locateOnWalkthrough } from "./routeWalkthrough.js";

const GuideMap = lazy(() => import("./RouteWalkthrough.jsx")
  .then(({ RouteWalkthroughMap }) => ({ default: RouteWalkthroughMap })));
const CAMERA = { zoom: 17, pitch: 40, duration: 700 };
// Far enough ahead to react, close enough to know which corner is meant.
const ANNOUNCE_M = { run: 60, bike: 130 };

function say(text) {
  if (!window.speechSynthesis) return;
  const words = new SpeechSynthesisUtterance(text);
  words.lang = "en-US";
  window.speechSynthesis.cancel();
  window.speechSynthesis.speak(words);
}

function useAwakeScreen(active) {
  const [awake, setAwake] = useState(true);
  useEffect(() => {
    if (!active) return undefined;
    let lock = null;
    let stopped = false;
    // The browser drops the lock whenever the page is hidden.
    const request = async () => {
      if (document.visibilityState !== "visible") return;
      try {
        lock = await navigator.wakeLock.request("screen");
        if (stopped) lock.release();
        else setAwake(true);
      } catch {
        setAwake(false);
      }
    };
    request();
    document.addEventListener("visibilitychange", request);
    return () => {
      stopped = true;
      document.removeEventListener("visibilitychange", request);
      lock?.release().catch(() => {});
    };
  }, [active]);
  return awake;
}

/** Full-screen guidance along one planned route, from this device's own GPS. */
export default function RouteGuide({ guide, onClose }) {
  const { points, name, sport } = guide;
  const route = useMemo(() => buildGuide(points), [points]);
  const dialogRef = useRef(null);
  const headingRef = useRef(null);
  const startRef = useRef(null);
  const announcedRef = useRef(null);
  const savedRef = useRef(guide.progress ?? 0);
  const [started, setStarted] = useState(false);
  const [voice, setVoice] = useState(true);
  const [state, setState] = useState({ ...NOT_STARTED, progress: guide.progress ?? null });
  const [position, setPosition] = useState(null);
  const [problem, setProblem] = useState("");
  const finished = isFinished(route, state.progress);
  const awake = useAwakeScreen(started && !finished);

  useEffect(() => {
    if (!dialogRef.current.open) dialogRef.current.showModal();
    startRef.current?.focus();
    return () => window.speechSynthesis?.cancel();
  }, []);

  useEffect(() => {
    if (!started || finished) return undefined;
    if (!navigator.geolocation) {
      setProblem("This browser does not provide location access.");
      return undefined;
    }
    const watch = navigator.geolocation.watchPosition(
      ({ coords }) => {
        if (coords.accuracy > WEAK_FIX_M) {
          setProblem("Weak GPS signal. Keep going; the position returns in the open.");
          return;
        }
        const here = [coords.latitude, coords.longitude];
        setProblem("");
        setPosition(here);
        setState((last) => followFix(route, here, last, coords.accuracy));
      },
      ({ code }) => setProblem(code === 1
        ? "Location access is blocked. Allow it for this site in the browser settings, then start again."
        : "Waiting for a GPS signal…"),
      { enableHighAccuracy: true, maximumAge: 0, timeout: 20_000 },
    );
    return () => navigator.geolocation.clearWatch(watch);
  }, [started, finished, route]);

  // A phone may drop this page at any time, so progress is kept every 25 m.
  useEffect(() => {
    if (state.progress === null || Math.abs(state.progress - savedRef.current) < 25) return;
    savedRef.current = state.progress;
    saveGuide({ points, name, sport, progress: state.progress });
  }, [state.progress, points, name, sport]);

  useEffect(() => {
    if (finished) clearGuide();
  }, [finished]);

  const onLine = state.progress !== null && !state.offRoute;
  const step = state.progress === null ? null : nextStep(route, state.progress);
  const near = step && step.id !== "finish" && step.metres <= (ANNOUNCE_M[sport] ?? ANNOUNCE_M.run);
  const notice = !started ? null
    : finished ? "finished"
      : state.offRoute ? "off"
        : onLine && near ? step.id : null;
  useEffect(() => {
    if (notice === null || announcedRef.current === notice) return;
    announcedRef.current = notice;
    if (notice === "off") navigator.vibrate?.([200, 100, 200]);
    else navigator.vibrate?.(120);
    if (!voice) return;
    say(notice === "finished" ? "Drawing finished."
      : notice === "off" ? "You left the line."
        : `In ${Math.max(10, Math.round(step.metres / 10) * 10)} metres, ${step.text}`);
  }, [notice, voice, step]);

  function start() {
    // Phones allow speech only after it was first used in a tap.
    if (voice) say("Following the line.");
    // Each start may meet the same corner again.
    announcedRef.current = null;
    setStarted(true);
    headingRef.current?.focus();
  }

  const away = position && state.target ? `${roundMetres(state.away)} ${compass(position, state.target)}` : "";
  const [heading, detail] = !started
    ? [`Follow the ${name} line`, state.progress ? `${roundMetres(state.progress)} of ${roundMetres(route.total)} done` : `${roundMetres(route.total)} on this phone`]
    : finished ? ["Drawing finished", "Stop the recording on your watch or in your app."]
      : problem && !position ? [problem, ""]
        : !position ? ["Waiting for a GPS signal…", ""]
          : state.progress === null ? [`The start is ${away}`, "The directions begin when you reach the line."]
            : state.offRoute ? [`Off the line: go ${away}`, "Your drawing continues where you meet the line again."]
              : [step.text, `${step.id === "finish" ? "" : "in "}${roundMetres(step.metres)}`];

  const location = useMemo(() => {
    const planned = locateOnWalkthrough(route, state.progress ?? 0);
    return position ? { ...planned, position } : planned;
  }, [route, state.progress, position]);

  return (
    <dialog ref={dialogRef} className="guide" aria-labelledby="guide-title" onClose={onClose}>
      <div className={`guide-step${state.offRoute && !finished ? " guide-step--off" : ""}`}>
        <h2 id="guide-title" ref={headingRef} tabIndex={-1}>{heading}</h2>
        {detail && <p className="guide-detail">{detail}</p>}
        {problem && position && !finished && <p className="guide-problem">{problem}</p>}
        {/* The distance changes every second; only new instructions are read out. */}
        <p className="sr-only" role="status">
          {notice === "finished" ? "Drawing finished" : notice === "off" ? heading : notice !== null ? step.text : ""}
        </p>
      </div>
      {!started ? (
        <div className="guide-intro">
          <ol>
            <li>Start recording on your watch, or in Strava or a similar app. This page guides you, but does not record.</li>
            <li>Keep this page open. It keeps the screen on, so take a charged phone.</li>
            <li>Watch the traffic, not the screen. You hear each turn before you reach it.</li>
          </ol>
          <p>Your position stays on this phone. The map of the area loads from OpenFreeMap.</p>
        </div>
      ) : (
        <Suspense fallback={<div className="guide-map-loading" role="status">Loading the map…</div>}>
          <GuideMap walkthrough={route} location={location} camera={CAMERA} label="Map of your position and the planned line" />
        </Suspense>
      )}
      <div className="guide-bar">
        {started && !finished && (
          <>
            <progress max={route.total} value={state.progress ?? 0} aria-label="Finished part of the drawing" />
            <p>
              {roundMetres(state.progress ?? 0)} of {roundMetres(route.total)}
              {!awake && " · Keep the screen on yourself: this browser cannot."}
            </p>
          </>
        )}
        <div className="guide-actions">
          {!started && (
            <>
              <button type="button" ref={startRef} className="button button--primary" onClick={start}>
                {state.progress ? "Continue" : "Start following"}
              </button>
              <a
                className="button button--secondary"
                href={`https://www.google.com/maps/dir/?api=1&destination=${route.coordinates[0].join(",")}`}
                target="_blank" rel="noreferrer"
              >
                Directions to the start
              </a>
            </>
          )}
          {!finished && (
            <button type="button" className="button button--secondary" aria-pressed={voice} onClick={() => { window.speechSynthesis?.cancel(); setVoice((on) => !on); }}>
              Voice {voice ? "on" : "off"}
            </button>
          )}
          <button type="button" className={`button ${finished ? "button--primary" : "button--quiet"}`} onClick={() => dialogRef.current.close()}>
            {finished ? "Done" : started ? "Stop" : "Close"}
          </button>
        </div>
      </div>
    </dialog>
  );
}
