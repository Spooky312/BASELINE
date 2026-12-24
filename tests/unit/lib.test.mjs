// web/lib.js: which map tiles are used, distances along a route, and how numbers are shown.
// Runs the real file with small stand-ins for the browser, React and Leaflet.
//   node --test tests/unit/
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import vm from "node:vm";

const source = readFileSync(new URL("../../web/lib.js", import.meta.url), "utf8");

function load({ hostname = "localhost", dark = false } = {}) {
  const maps = [], layers = [];
  const React = {
    createElement: () => null,
    useState: v => [v, () => {}],
    useRef: v => ({ current: v }),
    useMemo: f => f(),
    useCallback: f => f,
    useEffect: f => { f(); },
  };
  const shape = () => new Proxy({}, { get: (_, k) => (k === "then" ? undefined : () => shape()) });
  const L = {
    map: () => {
      const map = { removed: [], fitBounds() {}, flyToBounds() {}, removeLayer(l) { this.removed.push(l.url); }, remove() {} };
      maps.push(map);
      return map;
    },
    tileLayer: (url, options) => {
      const layer = { url, options, events: {}, addTo() { layers.push(this); return this; },
                      bringToBack() { return this; }, on(name, f) { this.events[name] = f; return this; } };
      return layer;
    },
    polyline: shape, circleMarker: shape, marker: shape, divIcon: shape, layerGroup: shape,
  };
  const window = { L };
  // RouteMap's first ref is the element Leaflet draws in; React would fill it in.
  let mapElement = null;
  React.useRef = v => {
    const current = mapElement ?? v;
    mapElement = null;
    return { current };
  };
  const context = vm.createContext({
    window, React, ReactDOM: {}, htm: { bind: () => () => null }, location: { hostname }, document: { documentElement: { dataset: {} } },
    matchMedia: q => ({ matches: dark && q.includes("dark") }), ResizeObserver: class { observe() {} disconnect() {} },
  });
  vm.runInContext(source, context);
  const drawMap = () => {
    mapElement = {};
    const route = { track: [[51.5, -0.1, 3], [51.6, -0.1, 3]], bounds: [[51.5, -0.1], [51.6, -0.1]], distance_m: 11000 };
    window.H.RouteMap({ route });
    return { layers, maps };
  };
  return { H: window.H, drawMap };
}

const host = layer => new URL(layer.url.replace(/[{}]/g, "")).hostname;

test("only localhost pages ask Stadia for tiles", () => {
  for (const hostname of ["localhost", "127.0.0.1"]) {
    const { layers } = load({ hostname }).drawMap();
    assert.deepEqual(layers.map(host), ["tiles.stadiamaps.com"], hostname);
    assert.match(layers[0].options.attribution, /Stadia Maps/);
  }
});

test("every other address goes straight to OpenStreetMap", () => {
  const others = ["mac.test-tailnet.ts.net", "100.64.0.1", "192.168.1.5", "mac.local", "[::1]", "localhost.evil.example", "127.0.0.10", ""];
  for (const hostname of others) {
    for (const dark of [false, true]) {
      const { layers } = load({ hostname, dark }).drawMap();
      assert.deepEqual(layers.map(host), ["tile.openstreetmap.org"], hostname);
      assert.match(layers[0].options.attribution, /OpenStreetMap/);
      assert.doesNotMatch(layers[0].options.attribution, /Stadia/);
      assert.equal(layers[0].options.maxZoom, 19);
    }
  }
});

test("Stadia's style follows light and dark mode", () => {
  assert.match(load().drawMap().layers[0].url, /alidade_smooth\//);
  assert.match(load({ dark: true }).drawMap().layers[0].url, /alidade_smooth_dark\//);
});

test("the third failed tile switches to OpenStreetMap, once", () => {
  const { layers, maps } = load().drawMap();
  const failed = layers[0].events.tileerror;
  failed(); failed();
  assert.equal(layers.length, 1);
  for (let i = 0; i < 20; i++) failed();
  assert.deepEqual(layers.map(host), ["tiles.stadiamaps.com", "tile.openstreetmap.org"]);
  assert.deepEqual(maps[0].removed, [layers[0].url]);
});

test("distances", () => {
  const { haversine } = load().H;
  assert.ok(Math.abs(haversine([0, 0], [1, 0]) - 111195) < 1);
  assert.ok(Math.abs(haversine([0, 179.5], [0, -179.5]) - 111195) < 1);
  assert.equal(haversine([51, 0], [51, 0]), 0);
});

test("numbers and times", () => {
  const { nf, dur, clock, fmtVal, unitOf, pretty, timeOf } = load().H;
  for (const missing of [null, undefined, NaN]) {
    assert.equal(nf(missing), "—");
    assert.equal(fmtVal("steps", missing), "—");
  }
  assert.equal(nf(1.005, 1), "1.0");
  assert.deepEqual([0, 59.6, 3599, 3600, 5400].map(dur), ["0m 00s", "1m 00s", "59m 59s", "1h 00m", "1h 30m"]);
  assert.equal(dur(null), "—");
  assert.deepEqual([0, 299.6, 305, Infinity, null].map(clock), [`0'00"`, `5'00"`, `5'05"`, "—", "—"]);
  assert.deepEqual([fmtVal("distance", 999), unitOf("distance", 999)], ["999", "m"]);
  assert.deepEqual([fmtVal("distance", 1000), unitOf("distance", 1000)], ["1.00", "km"]);
  assert.deepEqual([fmtVal("x", 9.456), fmtVal("x", 45.67), fmtVal("x", 145.67)], ["9.46", "45.7", "146"]);
  assert.equal(fmtVal("sleep_seconds", 27000), "7h 30m");
  assert.equal(pretty("trail_running"), "Trail Running");
  assert.equal(pretty(null), "Other");
  assert.equal(timeOf("2026-03-01 07:05:00"), "07:05");
});

// Hours and minutes used to be rounded separately.
test("sleep never shows 60 minutes", () => {
  const { fmtVal } = load().H;
  assert.deepEqual([28780, 3599, 28769, 28800, 29].map(s => fmtVal("sleep_seconds", s)),
                   ["8h 00m", "1h 00m", "7h 59m", "8h 00m", "0h 00m"]);
  for (let s = 0; s < 90000; s += 7) assert.doesNotMatch(fmtVal("sleep_seconds", s), /60m/);
});

test("unknown sports and metrics still get a colour and an icon", () => {
  const { typeColor, typeIcon, metaOf } = load().H;
  for (const value of [typeColor("chess"), typeIcon("chess"), metaOf("chess").icon, metaOf("chess").color]) assert.ok(value);
});

// Regression: toISOString() gave the UTC date, so Monday became Sunday before
// 08:00 in UTC+8, and the wrong day every evening in the Americas.
test("a date is your own calendar day, whatever the time zone", () => {
  const was = process.env.TZ;
  try {
    for (const [tz, hour] of [["Asia/Singapore", 0], ["Asia/Singapore", 7], ["America/Los_Angeles", 23], ["Pacific/Auckland", 12], ["UTC", 0]]) {
      process.env.TZ = tz;
      const { isoDay, mondayOf } = load().H;
      assert.equal(isoDay(new Date(2026, 2, 16, hour, 30)), "2026-03-16", tz);
      assert.equal(mondayOf(new Date(2026, 2, 18, hour, 30)), "2026-03-16", tz);
      assert.equal(mondayOf(new Date(2026, 2, 22, hour, 30)), "2026-03-16", `${tz}: Sunday belongs to the week before`);
    }
  } finally { if (was === undefined) delete process.env.TZ; else process.env.TZ = was; }
});

test("a balance near zero is 0, never -0", () => {
  const { signed } = load().H;
  assert.deepEqual([-0.4, 0.4, -0.6, 12.34, 0].map(n => signed(n)), ["0", "0", "-1", "+12", "0"]);
  assert.equal(Number(signed(-0.04, 1)), 0);
  assert.ok(!signed(-0.04, 1).includes("-"));
});

test("a chart's line breaks at long gaps and when the device changes", () => {
  const { segments } = load().H;
  const p = (date, src) => ({ date, value: 1, src });
  const lengths = (...points) => segments(points).map(s => s.length).join();
  assert.equal(lengths(p("2026-03-01"), p("2026-03-15")), "2", "exactly 14 days is joined");
  assert.equal(lengths(p("2026-03-01"), p("2026-03-16")), "1,1");
  assert.equal(lengths(p("2026-03-01", "apple"), p("2026-03-02", "apple"), p("2026-03-03", "garmin")), "2,1");
  assert.equal(lengths(p("2026-03-28"), p("2026-04-11")), "2", "clocks changing doesn't add a day");
  assert.equal(segments([]).length, 0);
});

test("the nearest point is picked, whatever the spacing", () => {
  const { nearest } = load().H;
  const xs = [0, 10, 100];
  for (const [px, want] of [[-50, 0], [4, 0], [6, 1], [54, 1], [56, 2], [999, 2]]) assert.equal(nearest(xs, px), want, `${px}px`);
  assert.equal(nearest([5], 80), 0);
  assert.equal(nearest([], 80), null);
  const many = Array.from({ length: 2000 }, (_, i) => i / 4);
  for (let i = 0; i < 2000; i += 37) assert.equal(nearest(many, many[i]), i);
});

test("charts use real time, so a month without readings takes up a month", () => {
  const { timeOfPoint } = load().H;
  const [a, b, c] = ["2026-01-01", "2026-01-02", "2026-02-01"].map(date => timeOfPoint({ date }));
  assert.equal(Math.round((c - b) / (b - a)), 30);
  assert.ok(timeOfPoint({ date: "2026-01-01", start: "2026-01-01 18:30:00" }) > a, "two workouts on one day are separate points");
});

test("distances, paces and speeds follow the chosen units, but pool swims don't", () => {
  const { show, setUnits } = load().H;
  const all = () => [show("distance", 10000), show("pace", 300), show("speed", 10), show("climb", 100), show("distance_m", 1500),
    show("pace_100", 110, { unit: "yd" }), show("pace_100", 110, { unit: "m" })];
  assert.deepEqual(all(), ["10.0 km", `5'00" /km`, "36.0 km/h", "100 m", "1,500 m", `1'50" /100 yd`, `1'50" /100 m`]);
  setUnits("imperial");
  assert.deepEqual(all(), ["6.2 mi", `8'03" /mi`, "22.4 mph", "328 ft", "1,640 yd", `1'50" /100 yd`, `1'50" /100 m`]);
  setUnits("something else");
  assert.equal(show("distance", 1000), "1.0 km");
  for (const missing of [null, undefined, NaN]) assert.equal(show("pace", missing), "—", "missing is never 0");
});

test("race times are written and read like a race clock", () => {
  const { raceClock, readClock, show } = load().H;
  for (const [s, text] of [[59, "0:59"], [1500, "25:00"], [3599.6, "1:00:00"], [7000, "1:56:40"], [36000, "10:00:00"]]) assert.equal(raceClock(s), text);
  for (const [text, s] of [["25:00", 1500], [" 1:56:40 ", 7000], ["90:05", 5405], ["0:59", 59]]) assert.equal(readClock(text), s, text);
  for (const bad of ["", "25", "25:60", "1:60:00", "abc", "25:0", "-5:00", "1:2:3:4", null]) assert.equal(readClock(bad), null, String(bad));
  assert.deepEqual([show("change", 20), show("change", -5.2), show("change", -0.2)], ["+20 %", "-5 %", "0 %"]);
});

test("swimming values use the pool's own units, even in miles", () => {
  const { show, setUnits } = load().H;
  for (const units of ["metric", "imperial"]) {
    setUnits(units);
    assert.deepEqual([show("per_stroke", 1.39, { unit: "yd" }), show("per_stroke", 1.39, { unit: "m" }), show("strokes_min", 43.2), show("swolf", 43)],
      ["1.39 yd", "1.39 m", "43.2 strokes/min", show("swolf", 43)], units);
    assert.ok(show("swolf", 43).startsWith("43"));
  }
});

test("every activity gets its sport's colour", () => {
  const { sportOf } = load().H;
  const want = { running: ["treadmill_running", "ultra_run", "canicross", "virtual_run", "obstacle_run"],
    cycling: ["road_biking", "virtual_ride", "e_enduro_mtb", "bmx", "cyclocross", "hand_cycling", "e_bike_fitness"],
    swimming: ["lap_swimming", "open_water_swimming"],
    other: ["walking", "strength_training", "wheelchair_push_run", "multi_sport", "motorcycling_v2", "swimToBikeTransition_v2", "bikeToRunTransition_v2", "", null] };
  for (const [sport, types] of Object.entries(want)) for (const t of types) assert.equal(sportOf(t), sport, String(t));
  // The server's own list, so the two can't drift apart.
  const py = readFileSync(new URL("../../baseline/training/rules.py", import.meta.url), "utf8").match(/SPORT_TYPES = \{([\s\S]*?)\n\}/)[1];
  const listed = [...py.matchAll(/"(\w+)": \{([^}]*)\}/g)];
  assert.equal(listed.length, 3);
  for (const [, sport, types] of listed) for (const [, t] of types.matchAll(/"(\w+)"/g)) assert.equal(sportOf(t), sport, t);
});
