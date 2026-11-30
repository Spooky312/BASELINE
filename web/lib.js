/* Shared helpers, icons and interactive visual components. */
(function () {
const { useState, useEffect, useRef, useMemo, useCallback } = React;
const html = htm.bind(React.createElement);
const reduced = matchMedia("(prefers-reduced-motion: reduce)").matches;

/* ----------------------------------------------------------------- icons */
// A small line-icon set (24px grid, drawn in the current text colour).
const circ = (cx, cy, r) => `M${cx - r} ${cy}a${r} ${r} 0 1 0 ${2 * r} 0a${r} ${r} 0 1 0 ${-2 * r} 0`;
const ICONS = {
  leaf: ["M5 19c0-8 6-14 14-14 0 8-6 14-14 14z", "M5 19l7-7"],
  sliders: ["M4 7h9", "M17 7h3", "M4 17h3", "M11 17h9", circ(15, 7, 2), circ(9, 17, 2)],
  trend: ["M3 17l6-6 4 4 8-8", "M15 7h6v6"],
  up2: ["M6 15l6-6 6 6"], down2: ["M6 9l6 6 6-6"],
  steps: ["M7.5 3.5c1.6 0 2.4 1.9 2.4 4.2S8.9 12 7.6 12 5 10.1 5 7.7s.9-4.2 2.5-4.2z", "M5.8 14.5h3.4l-.4 2.7a1.6 1.6 0 0 1-3.1 0z",
          "M16.5 7.5c1.6 0 2.5 1.9 2.5 4.2S18 16 16.4 16 14 14.1 14 11.7s.9-4.2 2.5-4.2z", "M14.8 18.5h3.4l-.4 2.6a1.6 1.6 0 0 1-3.1 0z"],
  distance: ["M12 21s-6.5-5.6-6.5-11a6.5 6.5 0 0 1 13 0c0 5.4-6.5 11-6.5 11z", circ(12, 10, 2.3)],
  flame: ["M12 3c.8 3.2 4.5 4.8 4.5 9.2a4.5 4.5 0 0 1-9 0c0-2.2 1.2-3.6 2.3-4.6.1 2 1 3.2 2.2 3.4.2-3.2-1-5.5 0-8z"],
  bolt: ["M13 2.5L4.5 13.5h6.5l-1 8 8.5-11H12z"],
  timer: [circ(12, 13.5, 7.5), "M12 13.5V9.5", "M9.5 2.5h5", "M18.5 6.5l1.5-1.5"],
  stairs: ["M3.5 20h5v-4.5h4.5V11h4.5V6.5h3"],
  moon: ["M20.5 14.5A8.5 8.5 0 1 1 9.5 3.5a7 7 0 0 0 11 11z"],
  pulse: ["M2.5 12h4l2.5-6 5 12 2.5-6h5"],
  heart: ["M12 20.5s-8-4.6-8-10.4A4.4 4.4 0 0 1 12 7.6a4.4 4.4 0 0 1 8 2.5c0 5.8-8 10.4-8 10.4z"],
  heartpulse: ["M12 20.5s-8-4.6-8-10.4A4.4 4.4 0 0 1 12 7.6a4.4 4.4 0 0 1 8 2.5c0 5.8-8 10.4-8 10.4z", "M6 12.5h3l1.5-3 2.5 5.5 1.5-2.5H18"],
  walk: [circ(13.5, 4.5, 1.8), "M10.5 21l2-6.5 2.5 2.5V21", "M8 12.5l2-4.5 3.5.5 2 3.5", "M10 8l-1.5 5.5"],
  run: [circ(15.5, 4.5, 1.8), "M4.5 20l4.5-4.5 2.5 1.5", "M7.5 11.5l2.5-3.5h4.5l2.5 4 3 .5", "M14.5 8l-2 5.5 3.5 2.5V21"],
  lungs: ["M12 4v7", "M12 11c-1.6 0-2.4-2-4.6-1.2C5.3 10.6 4 14.6 4 17.6 4 19.2 5 20 6.5 20 9 20 10 18 10 15v-2.4",
          "M12 11c1.6 0 2.4-2 4.6-1.2 2.1.8 3.4 4.8 3.4 7.8 0 1.6-1 2.4-2.5 2.4-2.5 0-3.5-2-3.5-5v-2.4"],
  drop: ["M12 3s6.5 6.8 6.5 11.5a6.5 6.5 0 0 1-13 0C5.5 9.8 12 3 12 3z"],
  battery: ["M3.5 7.5h14a1.5 1.5 0 0 1 1.5 1.5v6a1.5 1.5 0 0 1-1.5 1.5h-14A1.5 1.5 0 0 1 2 15V9a1.5 1.5 0 0 1 1.5-1.5z", "M22 10.5v3", "M5.5 10.5v3M9 10.5v3"],
  wave: ["M2.5 12c2-4.5 4-4.5 6 0s4 4.5 6 0 4-4.5 7 0"],
  scale: ["M5 3.5h14A1.5 1.5 0 0 1 20.5 5v14a1.5 1.5 0 0 1-1.5 1.5H5A1.5 1.5 0 0 1 3.5 19V5A1.5 1.5 0 0 1 5 3.5z", "M8 10a4.5 4.5 0 0 1 8 0", "M12 10l1.3-1.8"],
  chart: ["M4.5 20V11M10.5 20V5M16.5 20v-6", "M2.5 20h19"],
  bike: [circ(6, 16.5, 3.5), circ(18, 16.5, 3.5), "M6 16.5l3.5-7h6l2.5 7", "M9.5 9.5l3 7H6", "M13.5 6h2.5"],
  mountain: ["M2.5 20l7-12 4.5 7.5 2.5-4 5 8.5z"],
  swim: [circ(16, 6, 1.8), "M6 12.5l4.5-3 3.5 2.5", "M2.5 16c1.6 0 2.4-1.4 4.2-1.4s2.6 1.4 4.3 1.4 2.5-1.4 4.3-1.4 2.6 1.4 4.2 1.4",
         "M2.5 20c1.6 0 2.4-1.4 4.2-1.4s2.6 1.4 4.3 1.4 2.5-1.4 4.3-1.4 2.6 1.4 4.2 1.4"],
  dumbbell: ["M6.5 6.5v11M17.5 6.5v11M3.5 9.5v5M20.5 9.5v5M6.5 12h11"],
  yoga: [circ(12, 4.5, 1.8), "M12 7.5v6.5", "M5 10l7 2.5 7-2.5", "M7.5 20.5l4.5-6.5 4.5 6.5"],
  elliptical: ["M4 17a8 8 0 0 1 16 0", "M12 9V4.5", "M8.5 20.5h7"],
  sparkle: ["M12 3.5l1.8 5.2 5.2 1.8-5.2 1.8L12 17.5l-1.8-5.2-5.2-1.8 5.2-1.8z"],
  watch: ["M8 6.5h8a2 2 0 0 1 2 2v7a2 2 0 0 1-2 2H8a2 2 0 0 1-2-2v-7a2 2 0 0 1 2-2z", "M9 6.5l.8-3.5h4.4l.8 3.5M9 17.5l.8 3.5h4.4l.8-3.5", "M12 10v2.5l1.5 1"],
  home: ["M3.5 11L12 3.5l8.5 7.5", "M5.5 9.5V20h13V9.5", "M10 20v-5.5h4V20"],
  map: ["M9 4L3 6.2V20l6-2.2 6 2.2 6-2.2V4l-6 2.2z", "M9 4v13.8M15 6.2V20"],
  grid: ["M4 4h6.5v6.5H4zM13.5 4H20v6.5h-6.5zM4 13.5h6.5V20H4zM13.5 13.5H20V20h-6.5z"],
  rings: [circ(12, 12, 9), circ(12, 12, 5.5), circ(12, 12, 2)],
  x: ["M6 6l12 12M18 6L6 18"],
  check: ["M5 12.5l4.5 4.5L19 7.5"],
  sync: ["M20 11.5A8 8 0 0 0 5.6 7.2L4 9", "M4 4.5V9h4.5", "M4 12.5a8 8 0 0 0 14.4 4.3L20 15", "M20 19.5V15h-4.5"],
  expand: ["M14.5 3.5h6v6M9.5 20.5h-6v-6M20.5 3.5l-7 7M3.5 20.5l7-7"],
  chevR: ["M9 5.5l6.5 6.5L9 18.5"], chevL: ["M15 5.5L8.5 12l6.5 6.5"],
  up: ["M12 19.5v-15M6 10.5l6-6 6 6"], down: ["M12 4.5v15M6 13.5l6 6 6-6"],
  alert: ["M12 3.5l9.5 17h-19z", "M12 10v4.5", "M12 17.5v.01"],
  search: [circ(11, 11, 6.5), "M20 20l-4.4-4.4"],
  calendar: ["M5 5h14a1.5 1.5 0 0 1 1.5 1.5V19a1.5 1.5 0 0 1-1.5 1.5H5A1.5 1.5 0 0 1 3.5 19V6.5A1.5 1.5 0 0 1 5 5z", "M3.5 10h17M8 3v4M16 3v4"],
  gauge: ["M4 15a8 8 0 1 1 16 0", "M12 15l4-4.5", "M4 15h2M18 15h2"],
};
function Icon({ name, size = 18, color = "currentColor", stroke = 2, style }) {
  const paths = ICONS[name] || ICONS.sparkle;
  return html`<svg viewBox="0 0 24 24" width=${size} height=${size} fill="none" stroke=${color}
      stroke-width=${stroke} stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"
      style=${{ flex: "none", display: "inline-block", verticalAlign: "middle", ...style }}>
    ${paths.map((d, i) => html`<path key=${i} d=${d}/>`)}</svg>`;
}
// Apple-Settings style: white glyph on a coloured rounded square.
function Badge({ name, color, size = 28 }) {
  return html`<span style=${{ width: size + "px", height: size + "px", borderRadius: size * .27 + "px", background: color,
      display: "inline-grid", placeItems: "center", flex: "none", color: "#fff" }}>
    <${Icon} name=${name} size=${size * .6} stroke=${2.2}/></span>`;
}

/* keyboard + pointer activation for anything clickable, including SVG shapes */
function press(fn, label) {
  if (!fn) return {};
  // No `class` here: a spread class would replace the element's own classes.
  return { role: "button", tabIndex: 0, "aria-label": label, onClick: fn,
           onKeyDown: e => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); fn(e); } } };
}

/* ---------------------------------------------------------------- format */
const nf = (n, d = 0) => n == null || isNaN(n) ? "—"
  : Number(n).toLocaleString(undefined, { minimumFractionDigits: d, maximumFractionDigits: d });
function dur(s) {
  if (s == null) return "—";
  const t = Math.round(s), h = Math.floor(t / 3600), m = Math.floor((t % 3600) / 60);
  return h ? `${h}h ${String(m).padStart(2, "0")}m` : `${m}m ${String(t % 60).padStart(2, "0")}s`;
}
function clock(s) {
  if (s == null || !isFinite(s)) return "—";
  const t = Math.round(s), m = Math.floor(t / 60);
  return `${m}'${String(t % 60).padStart(2, "0")}"`;
}
function ago(iso) {
  if (!iso) return "never";
  const d = new Date(/[Z+]/.test(iso) ? iso : iso + "Z");
  const m = Math.round((Date.now() - d) / 60000);
  if (isNaN(m)) return iso;
  if (m < 1) return "just now";
  if (m < 60) return `${m} min ago`;
  if (m < 1440) return `${Math.round(m / 60)} hr ago`;
  return `${Math.round(m / 1440)} days ago`;
}
function dayLabel(iso, withYear) {
  if (!iso) return "";
  const d = new Date(iso.slice(0, 10) + "T12:00:00");
  const diff = Math.round((new Date().setHours(12, 0, 0, 0) - d) / 864e5);
  if (diff === 0) return "Today";
  if (diff === 1) return "Yesterday";
  if (diff > 1 && diff < 7) return d.toLocaleDateString(undefined, { weekday: "long" });
  const opts = { day: "numeric", month: "short" };
  if (withYear || d.getFullYear() !== new Date().getFullYear()) opts.year = "numeric";
  return d.toLocaleDateString(undefined, opts);
}
// +3, -3 or 0, and never "-0".
const signed = (n, d = 0) => { const r = Number(Number(n).toFixed(d)) || 0; return (r > 0 ? "+" : "") + nf(r, d); };
// Your own calendar day as YYYY-MM-DD. toISOString() would give the UTC day,
// which is the wrong one for part of every day outside the UK.
const isoDay = d => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
const dayMonth = iso => new Date(iso + "T12:00").toLocaleDateString(undefined, { day: "numeric", month: "short" });
const mondayOf = d => isoDay(new Date(d.getFullYear(), d.getMonth(), d.getDate() - ((d.getDay() + 6) % 7)));
const timeOf = (iso) => (iso || "").slice(11, 16);
const pretty = (t) => (t || "other").replace(/_/g, " ").replace(/\b\w/g, c => c.toUpperCase());
const esc = (s) => String(s ?? "");

// Activity = orange family · heart = red + teal family · sleep = blue slate ·
// recovery = green · body = ash. `color` fills charts, `ink` colours text.
const fam = (f, i) => ({ color: `var(--${f})`, ink: `var(--${i || f}-ink)` });
const M = {
  steps:            { ...fam("c-blue"),      icon: "steps" },
  distance:         { ...fam("c-lightblue"), icon: "distance" },
  active_energy:    { ...fam("c-red"),       icon: "flame" },
  total_energy:     { ...fam("c-red"),       icon: "bolt" },
  exercise_minutes: { ...fam("c-green"),     icon: "timer" },
  floors:           { ...fam("c-lightblue"), icon: "stairs" },
  sleep_seconds:    { ...fam("c-blue"),      icon: "moon" },
  hrv:              { ...fam("c-green"),     icon: "pulse" },
  resting_hr:       { ...fam("c-red"),       icon: "heart" },
  walking_hr:       { ...fam("c-red"),       icon: "walk" },
  respiration:      { ...fam("c-lightblue"), icon: "lungs" },
  spo2:             { ...fam("c-lightblue"), icon: "drop" },
  vo2max:           { ...fam("c-blue"),      icon: "heartpulse" },
  body_battery:     { ...fam("c-green"),     icon: "battery" },
  stress:           { ...fam("c-red"),       icon: "wave" },
  weight:           { ...fam("c-blue"),      icon: "scale" },
};
const metaOf = (k) => M[k] || { color: "var(--c-blue)", ink: "var(--c-blue-ink)", icon: "chart" };

function fmtVal(key, v, unit) {
  if (v == null || isNaN(v)) return "—";
  if (key === "sleep_seconds" || unit === "s") {
    const t = Math.round(v / 60), h = Math.floor(t / 60), m = t % 60;   // round first, or 7:59:40 reads "7h 60m"
    return `${h}h ${String(m).padStart(2, "0")}m`;
  }
  if (key === "distance" || unit === "m") return v >= 1000 ? nf(v / 1000, 2) : nf(v);
  if (Math.abs(v) < 10 && v % 1) return nf(v, 2);
  if (Math.abs(v) < 100 && v % 1) return nf(v, 1);
  return nf(v);
}
function unitOf(key, v, unit) {
  if (key === "sleep_seconds" || unit === "s") return "";
  if (key === "distance" || unit === "m") return (v ?? 0) >= 1000 ? "km" : "m";
  if (unit === "steps") return "";
  return unit || "";
}

/* ----------------------------------------------------------------- hooks */
function useCountUp(target, ms = 900) {
  const [v, setV] = useState(target == null ? null : 0);
  const from = useRef(0);
  useEffect(() => {
    if (target == null || isNaN(target)) { setV(target); return; }
    if (reduced) { setV(target); from.current = target; return; }
    const a = from.current, b = target, t0 = performance.now();
    let raf;
    const step = (now) => {
      const p = Math.min(1, (now - t0) / ms), e = 1 - Math.pow(1 - p, 3);
      setV(a + (b - a) * e);
      if (p < 1) raf = requestAnimationFrame(step); else from.current = b;
    };
    raf = requestAnimationFrame(step);
    return () => cancelAnimationFrame(raf);
  }, [target]);
  return v;
}
function CountUp({ value, format }) {
  const v = useCountUp(value);
  return html`<span class="num">${format ? format(v) : nf(v)}</span>`;
}
function useFetch(url) {
  const [state, set] = useState({ data: null, loading: true });
  useEffect(() => {
    if (!url) return;
    let live = true;
    set(s => ({ data: s.data, loading: true }));
    fetch(url).then(r => r.json())
      .then(d => live && set({ data: d, loading: false }))
      .catch(e => live && set({ data: { error: String(e) }, loading: false }));
    return () => { live = false; };
  }, [url]);
  return state;
}
/* Distances, speeds and paces, in the units someone chose. Pool swims keep the
   pool's own units, because that's what their times mean. */
const MILE = 1609.344, FOOT = 0.3048;
let units = "metric";
const setUnits = u => { units = u === "imperial" ? "imperial" : "metric"; };
const unitsNow = () => units;
const kmOrMiles = (m, d = 1) => units === "imperial" ? `${nf(m / MILE, d)} mi` : `${nf(m / 1000, d)} km`;
const paceText = s => s == null ? "—" : units === "imperial" ? `${clock(s * MILE / 1000)} /mi` : `${clock(s)} /km`;
/* 25:00 or 1:56:40, as on a race clock. */
const raceClock = s => {
  const t = Math.round(s), h = Math.floor(t / 3600), m = Math.floor(t % 3600 / 60), x = String(t % 60).padStart(2, "0");
  return h ? `${h}:${String(m).padStart(2, "0")}:${x}` : `${m}:${x}`;
};
/* "25:00" or "1:56:40" as seconds. null if it isn't a time. */
const readClock = text => {
  const m = /^(?:(\d{1,2}):)?(\d{1,3}):([0-5]\d)$/.exec(String(text).trim());
  if (!m || (m[1] != null && Number(m[2]) > 59)) return null;
  return Number(m[1] || 0) * 3600 + Number(m[2]) * 60 + Number(m[3]);
};
const SHOW = {
  race_time: v => raceClock(v), ratio: v => nf(v, 2), percent: v => `${nf(v, 1)} %`, change: v => `${signed(v)} %`,
  strokes_min: v => `${nf(v, 1)} strokes/min`, per_stroke: (v, p) => `${nf(v, 2)} ${p?.unit || "m"}`, swolf: v => nf(v, 1),
  times: v => `${nf(v, 2)}×`, rpm: v => `${nf(v)} rpm`, wkg: v => `${nf(v, 2)} W/kg`, spm: v => `${nf(v)} steps/min`, watts: v => `${nf(v)} W`, ms: v => `${nf(v)} ms`, cm: v => `${nf(v, 1)} cm`, metres: v => `${nf(v, 2)} m`,
  distance: v => kmOrMiles(v), distance_m: v => units === "imperial" ? `${nf(v / 0.9144)} yd` : `${nf(v)} m`,
  duration: v => dur(v), count: v => nf(v), kcal: v => `${nf(v)} kcal`, points: v => nf(v), zones: v => dur(v * 60),
  pace: paceText, speed: v => units === "imperial" ? `${nf(v * 3600 / MILE, 1)} mph` : `${nf(v * 3.6, 1)} km/h`,
  pace_100: (v, p) => `${clock(v)} /100 ${p?.unit || "m"}`, climb: v => units === "imperial" ? `${nf(v / FOOT)} ft` : `${nf(v)} m`,
};
const show = (fmt, v, point) => v == null || Number.isNaN(v) ? "—" : (SHOW[fmt] || (x => nf(x, 1)))(v, point);
/* Save something. Resolves to the reply, with ok: false and a message if it didn't work. */
async function postJson(url, body) {
  try {
    const r = await fetch(url, { method: "POST", body: JSON.stringify(body),
      headers: { "Content-Type": "application/json", "X-Sync-Token": window.__SYNC_TOKEN__ } });
    const d = await r.json();
    return r.ok ? d : { ok: false, message: d.message || d.error || "That didn't work. Try again." };
  } catch { return { ok: false, message: "Couldn't reach Baseline. Check it's running, then try again." }; }
}
function useMounted(delay = 40) {
  const [on, set] = useState(false);
  useEffect(() => { const t = setTimeout(() => set(true), delay); return () => clearTimeout(t); }, []);
  return on;
}
// Charts draw at their real pixel width, so a phone gets full-size text.
function useWidth(fallback = 800) {
  // A callback ref, so the chart re-measures whenever its container appears —
  // including when it first renders after data loads.
  const [w, setW] = useState(fallback);
  const ro = useRef(null);
  const ref = useCallback(node => {
    if (ro.current) { ro.current.disconnect(); ro.current = null; }
    if (node) {
      setW(Math.max(220, Math.round(node.getBoundingClientRect().width)) || fallback);
      ro.current = new ResizeObserver(([e]) => setW(Math.max(220, Math.round(e.contentRect.width))));
      ro.current.observe(node);
    }
  }, []);
  return [ref, w];
}
const isDark = () => {
  const t = document.documentElement.dataset.theme;
  return t ? t === "dark" : matchMedia("(prefers-color-scheme: dark)").matches;
};

/* A line under a chart describing what's hovered or picked, with an optional action. */
function Readout({ children, hint, action }) {
  return html`<div style=${{ display: "flex", alignItems: "center", justifyContent: "center", gap: "10px",
      minHeight: "30px", fontSize: "13px", color: "var(--muted)", flexWrap: "wrap", textAlign: "center" }}>
    ${children ? html`<span>${children}</span>` : html`<span class="dim">${hint}</span>`}
    ${children && action && html`<button class="btn ghost sm" onClick=${action.onClick}
        style=${{ display: "inline-flex", alignItems: "center", gap: "4px" }}>${action.label}<${Icon} name="chevR" size=${13}/></button>`}
  </div>`;
}

/* ----------------------------------------------------------------- rings */
function Arc({ r, sw, color, pct, track = true, delay = 0, dim = false }) {
  const on = useMounted(60 + delay);
  const C = 2 * Math.PI * r;
  const first = Math.min(pct, 1), over = Math.max(0, Math.min(pct - 1, 1));
  return html`<g style=${{ opacity: dim ? .3 : 1, transition: "opacity .2s" }}>
    ${track && html`<circle cx="50" cy="50" r=${r} fill="none" stroke=${color} stroke-opacity=".18" stroke-width=${sw}/>`}
    <circle class="ring-arc" cx="50" cy="50" r=${r} fill="none" stroke=${color} stroke-width=${sw}
            stroke-linecap="round" stroke-dasharray=${C} stroke-dashoffset=${on ? C * (1 - first) : C}
            transform="rotate(-90 50 50)"/>
    ${over > 0 && html`<circle class="ring-arc" cx="50" cy="50" r=${r} fill="none" stroke=${color}
            stroke-width=${sw} stroke-linecap="round" stroke-dasharray=${C}
            stroke-dashoffset=${on ? C * (1 - over) : C} transform="rotate(-90 50 50)"
            style=${{ filter: "drop-shadow(0 0 2px rgba(0,0,0,.55))", transitionDelay: ".9s" }}/>`}
  </g>`;
}
function Ring({ pct, color, size = 64, sw = 10, children, delay = 0, onClick, label }) {
  return html`<div ...${press(onClick, label)} style=${{ position: "relative", width: size + "px", height: size + "px", flex: "none" }}>
    <svg viewBox="0 0 100 100" style=${{ width: "100%", height: "100%" }}>
      <${Arc} r=${50 - sw / 2} sw=${sw} color=${color} pct=${pct || 0} delay=${delay}/>
    </svg>
    <div style=${{ position: "absolute", inset: 0, display: "grid", placeItems: "center",
                   fontSize: "12px", fontWeight: 700 }}>${children}</div>
  </div>`;
}

/* Open 270° dial — the daily-goal gauge. Overshoot is shown as a second,
   brighter lap rather than hidden. */
function Dial({ value, goal, color, size = 132, label, sub, unitLabel, onClick, delay = 0, fmt }) {
  const on = useMounted(80 + delay);
  const pct = goal ? (value || 0) / goal : 0;
  const R = 40, C = 2 * Math.PI * R, arc = C * 0.75;
  const first = Math.min(pct, 1), over = Math.max(0, Math.min(pct - 1, 1));
  const shown = useCountUp(value || 0);
  return html`<div ...${press(onClick, `${label}: ${Math.round(pct * 100)}% of goal`)}
      style=${{ display: "flex", flexDirection: "column", alignItems: "center", gap: "2px", minWidth: 0 }}>
    <div style=${{ position: "relative", width: size + "px", height: size * .92 + "px" }}>
      <svg viewBox="0 0 100 92" style=${{ width: "100%", height: "100%", overflow: "visible" }}>
        <g transform="rotate(135 50 50)">
          <circle cx="50" cy="50" r=${R} fill="none" stroke="var(--surface-3)" stroke-width="9" stroke-linecap="round"
                  stroke-dasharray=${`${arc} ${C}`}/>
          <circle class="dial-arc" cx="50" cy="50" r=${R} fill="none" stroke=${color} stroke-width="9" stroke-linecap="round"
                  stroke-dasharray=${`${on ? arc * first : 0} ${C}`} style=${{ transition: "stroke-dasharray 1.4s var(--ease)" }}/>
          ${over > 0 && html`<circle cx="50" cy="50" r=${R} fill="none" stroke=${color} stroke-width="3.5" stroke-linecap="round"
                  stroke-dasharray=${`${on ? arc * over : 0} ${C}`} opacity=".9" transform="scale(1.16) translate(-6.9 -6.9)"
                  style=${{ transition: "stroke-dasharray 1.4s var(--ease) .9s" }}/>`}
        </g>
        ${[0, .25, .5, .75, 1].map(t => {
          const a = (135 + t * 270) * Math.PI / 180;
          return html`<line key=${t} x1=${50 + 47 * Math.cos(a)} y1=${50 + 47 * Math.sin(a)} x2=${50 + 49.5 * Math.cos(a)}
                            y2=${50 + 49.5 * Math.sin(a)} stroke="var(--dim)" stroke-width="1" stroke-linecap="round"/>`;
        })}
      </svg>
      <div style=${{ position: "absolute", inset: 0, display: "grid", placeItems: "center", textAlign: "center", paddingTop: size * .02 + "px" }}>
        <div>
          <div class="num" style=${{ fontSize: size * .2 + "px", fontWeight: 700, letterSpacing: "-.03em", lineHeight: 1 }}>${fmt ? fmt(shown) : nf(shown)}</div>
          <div style=${{ fontSize: "11px", color: "var(--muted)", fontWeight: 600, marginTop: "3px" }}>${unitLabel}</div>
        </div>
      </div>
      <div class="num" style=${{ position: "absolute", left: 0, right: 0, bottom: 0, textAlign: "center", fontSize: "12px",
                                fontWeight: 700, color }}>${`${Math.round(pct * 100)}%`}</div>
    </div>
    <div style=${{ fontWeight: 650, fontSize: "13.5px", marginTop: "4px" }}>${label}</div>
    <div class="dim" style=${{ fontSize: "11.5px", textAlign: "center" }}>${sub}</div>
  </div>`;
}

/* Where today sits against your usual range (mean ± 1 SD of the last 30 days). */
function RangeBar({ value, base, color, lowerBetter }) {
  const on = useMounted(120);
  if (!base || value == null) return html`<div class="range" title="Not enough history yet"></div>`;
  const span = Math.max(base.high - base.low, Math.abs(base.mean) * .05, 1e-6);
  const lo = Math.min(base.low - span, value), hi = Math.max(base.high + span, value);
  const x = v => ((v - lo) / (hi - lo)) * 100;
  return html`<div class="range" aria-hidden="true">
    <div class="band" style=${{ left: x(base.low) + "%", width: (x(base.high) - x(base.low)) + "%" }}></div>
    <div class="pin" style=${{ left: (on ? x(value) : x(base.mean)) + "%", background: color }}></div>
  </div>`;
}

function BrandMark({ size = 36 }) {
  return html`<svg viewBox="0 0 32 32" width=${size} height=${size} aria-hidden="true" style=${{ flex: "none" }}>
    <defs><linearGradient id="bm" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#2EC4B6"/><stop offset="1" stop-color="#19647E"/></linearGradient></defs>
    <rect width="32" height="32" rx="9" fill="url(#bm)"/>
    <path d="M6 20h6l3-7 4 11 3-6h4" fill="none" stroke="#FDFFFC" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round"/>
    <circle cx="26" cy="18" r="2.6" fill="#FF9F1C"/>
  </svg>`;
}

/* ---------------------------------------------------------------- charts */
function Sparkline({ points, color, height = 44, fill = true }) {
  if (!points || points.length < 2) return html`<div style=${{ height: height + "px" }}></div>`;
  const W = 200, H = height, pad = 3;
  const vals = points.map(p => p.value);
  let lo = Math.min(...vals), hi = Math.max(...vals);
  if (lo === hi) { lo -= 1; hi += 1; }
  const x = i => (i * W) / (points.length - 1);
  const y = v => H - pad - ((v - lo) / (hi - lo)) * (H - pad * 2);
  const line = points.map((p, i) => `${i ? "L" : "M"}${x(i).toFixed(1)},${y(p.value).toFixed(1)}`).join("");
  const id = "sp" + Math.random().toString(36).slice(2, 8);
  return html`<svg class="chart" viewBox=${`0 0 ${W} ${H}`} preserveAspectRatio="none" style=${{ height: H + "px" }}>
    <defs><linearGradient id=${id} x1="0" y1="0" x2="0" y2="1">
      <stop offset="0" stop-color=${color} stop-opacity=".28"/><stop offset="1" stop-color=${color} stop-opacity="0"/>
    </linearGradient></defs>
    ${fill && html`<path d=${`${line}L${W},${H}L0,${H}Z`} fill=${`url(#${id})`} style=${{ animation: "fade .9s ease both" }}/>`}
    <path class="draw" pathLength="1" d=${line} fill="none" stroke=${color} stroke-width="1.8"
          stroke-linejoin="round" stroke-linecap="round" vector-effect="non-scaling-stroke"/>
  </svg>`;
}

/* ------------------------------------------------- picking a point on a chart
   Every chart uses the same rules. Drag sideways to move between points (up
   and down still scrolls the page), use ‹ › or the arrow keys to move exactly
   one, and tap the same point again or press × to clear it. The choice stays
   when you lift your finger, and is shown above the chart, not under it. */
const timeOfPoint = p => new Date(p.start ? p.start.replace(" ", "T") : p.date + "T12:00").getTime();

/* Runs of points to join with a line. A long gap isn't joined, because nothing
   is known about the days between, and neither are two different devices. */
function segments(points, gapDays = 14) {
  const out = [];
  points.forEach((p, i) => {
    const prev = points[i - 1];
    const split = !prev || Math.round((timeOfPoint(p) - timeOfPoint(prev)) / 864e5) > gapDays || (p.src && prev.src && p.src !== prev.src);
    if (split) out.push([]);
    out[out.length - 1].push(i);
  });
  return out;
}

/* Index of the x position closest to px. xs is in order. */
function nearest(xs, px) {
  if (!xs.length) return null;
  let lo = 0, hi = xs.length - 1;
  while (hi - lo > 1) { const mid = (lo + hi) >> 1; if (xs[mid] < px) lo = mid; else hi = mid; }
  return px - xs[lo] <= xs[hi] - px ? lo : hi;
}

function usePicker(count, { resetKey, onPick } = {}) {
  const [sel, setSel] = useState(null);
  const [hover, setHover] = useState(null);
  const drag = useRef(null);
  const last = useRef(null);
  useEffect(() => { setSel(null); setHover(null); last.current = null; }, [resetKey]);
  const choose = i => { setSel(i); if (i !== last.current) { last.current = i; onPick && onPick(i); } };
  const step = by => choose(Math.max(0, Math.min(count - 1, sel == null ? count - 1 : sel + by)));
  // indexAt(event) says which point is under the pointer.
  const on = indexAt => ({
    onPointerDown: e => {
      if (e.button > 0) return;
      drag.current = { x: e.clientX, y: e.clientY, at: indexAt(e), before: sel, moved: false };
      if (e.pointerType === "mouse") { try { e.currentTarget.setPointerCapture(e.pointerId); } catch {} }
    },
    onPointerMove: e => {
      const d = drag.current;
      if (!d) { if (e.pointerType === "mouse") setHover(indexAt(e)); return; }
      // Wait for a sideways move, so scrolling never picks anything.
      if (!d.moved && Math.abs(e.clientX - d.x) < 5) return;
      if (!d.moved && Math.abs(e.clientY - d.y) > Math.abs(e.clientX - d.x)) return;
      d.moved = true;
      setHover(null);
      choose(indexAt(e));
    },
    onPointerUp: () => {
      const d = drag.current;
      drag.current = null;
      if (d && !d.moved) choose(d.at === d.before ? null : d.at);
    },
    onPointerCancel: () => { const d = drag.current; drag.current = null; if (d?.moved) choose(d.before); },   // the page scrolled instead
    onPointerLeave: () => setHover(null),
    onKeyDown: e => {
      const go = { ArrowLeft: () => step(-1), ArrowRight: () => step(1), Home: () => choose(0), End: () => choose(count - 1), Escape: () => choose(null) }[e.key];
      if (go) { e.preventDefault(); e.stopPropagation(); go(); }
    },
  });
  const valid = i => i != null && i < count ? i : null;
  return { sel: valid(sel), shown: valid(hover) ?? valid(sel), step, choose, on, count };
}

/* What a chart tells screen readers and the keyboard. */
const sliderProps = (picker, label, text) => ({ role: "slider", tabIndex: 0, "aria-label": label, "aria-valuemin": 1, "aria-valuemax": picker.count,
  "aria-valuenow": (picker.sel ?? picker.count - 1) + 1, "aria-valuetext": text });

/* The picked point, and the buttons that move it. Always above the chart. */
function PickBar({ picker, children, hint, action }) {
  const { sel, count, step, choose } = picker;
  const button = (name, icon, off, go) => html`<button class="iconbtn pickbtn" aria-label=${name} title=${name} disabled=${off} onClick=${go}><${Icon} name=${icon} size=${18}/></button>`;
  return html`<div class="pickbar">
    ${button("Previous point", "chevL", sel === 0 || count < 2, () => step(-1))}
    <div data-testid="picked" style=${{ flex: 1, minWidth: 0, textAlign: "center", fontSize: "13px", lineHeight: 1.35 }}>
      ${children ? html`<span>${children}</span>` : html`<span class="dim">${hint || "Drag, tap or use ‹ › to pick a point"}</span>`}
      ${children && action && sel != null && html`<button class="btn ghost sm" onClick=${action.onClick} style=${{ marginLeft: "6px" }}>${action.label}</button>`}</div>
    ${button("Next point", "chevR", sel === count - 1 || sel == null || count < 2, () => step(1))}
    ${sel != null && button("Clear selection", "x", false, () => choose(null))}
  </div>`;
}

/* Values over time, on a real time axis.
   kind "line" joins nearby readings; "dots" never joins them (separate workouts).
   A `trend` is the main line when smoothing is how a measure should be read
   (HRV, weight): daily readings are then small dots, in every period.
   `marks` highlights a set of dates; `pinDate` picks one from outside. */
function LineChart({ points, color, fmt, height = 220, band, kind = "line", onPick, marks, pinDate, hint, usual, refs, trend, flags, loading,
                     label = "Chart", invert = false, action, describe, axis = fmt }) {
  const [box, W] = useWidth();
  const key = points && points.length ? `${points.length}|${points[0].date}|${points[points.length - 1].date}` : "";
  const picker = usePicker(points?.length || 0, { resetKey: key, onPick: i => onPick && onPick(i == null ? null : points[i]) });
  useEffect(() => {
    if (!points) return;
    const i = pinDate ? points.findIndex(p => p.date === pinDate) : -1;
    if (pinDate ? i >= 0 && points[picker.sel]?.date !== pinDate : picker.sel != null && onPick) picker.choose(i >= 0 ? i : null);
  }, [pinDate]);
  if (!points || !points.length) return html`<div ref=${box} class="muted" style=${{ padding: "40px 0", textAlign: "center" }}>${loading ? "Loading…" : "No data in this period."}</div>`;
  const H = height, L = W < 500 ? 42 : 50, R = 10, T = 12, B = 26;
  // One shaded band at most: what's normal for a trend, or your usual range, or a reference range.
  const trendBand = (trend?.band || []).filter(b => b.date >= points[0].date && b.date <= points[points.length - 1].date);
  const rangeRef = (refs || []).find(r => r.from != null), lineRefs = (refs || []).filter(r => r.value != null);
  const flat = band || trendBand.length > 1 ? null : usual ? { low: usual.low, high: usual.high, label: "Your usual range" }
    : rangeRef ? { low: rangeRef.from, high: rangeRef.to, label: rangeRef.label } : null;
  const vals = points.flatMap(p => band && p.lo != null ? [p.value, p.lo, p.hi] : [p.value]);
  if (flat) vals.push(flat.low, flat.high);
  for (const r of lineRefs) vals.push(r.value);
  for (const b of trendBand) vals.push(b.low, b.high);
  let lo = Math.min(...vals), hi = Math.max(...vals);
  if (lo === hi) { lo -= 1; hi += 1; }
  const pd = (hi - lo) * .08; lo -= pd; hi += pd;
  const ts = points.map(timeOfPoint), t0 = ts[0], t1 = ts[ts.length - 1];
  const xAt = t => t1 === t0 ? (L + W - R) / 2 : L + (t - t0) / (t1 - t0) * (W - L - R);
  const xs = ts.map(xAt);
  const y = v => { const f = (v - lo) / (hi - lo); return invert ? T + f * (H - T - B) : H - B - f * (H - T - B); };
  const join = list => list.map((q, k) => `${k ? "L" : "M"}${xAt(timeOfPoint(q)).toFixed(1)},${y(q.value).toFixed(1)}`).join("");
  const runs = segments(points).map(s => s.map(i => points[i]));
  const trendPoints = (trend?.points || []).filter(p => p.date >= points[0].date && p.date <= points[points.length - 1].date);
  const hasTrend = trendPoints.length > 1, dotsOnly = kind === "dots";
  const outline = (list, low, high) => segments(list).map(s => s.map(i => list[i])).filter(r => r.length > 1).map(r =>
    r.map((q, k) => `${k ? "L" : "M"}${xAt(timeOfPoint(q)).toFixed(1)},${y(high(q)).toFixed(1)}`).join("")
    + r.slice().reverse().map(q => `L${xAt(timeOfPoint(q)).toFixed(1)},${y(low(q)).toFixed(1)}`).join("") + "Z").join("");
  const flagged = new Set((flags || []).map(f => f.date));
  const id = useMemo(() => "lc" + Math.random().toString(36).slice(2, 8), []);
  const ticks = [lo + (hi - lo) * .15, (lo + hi) / 2, hi - (hi - lo) * .15];
  const indexAt = e => { const r = e.currentTarget.getBoundingClientRect(); return nearest(xs, (e.clientX - r.left) / r.width * W); };
  const text = p => {
    const tp = hasTrend && trendPoints.find(q => q.date === p.date);
    return [dayLabel(p.start || p.date, true), fmt(p.value), tp && `${trend.label} ${fmt(tp.value)}`, p.lo != null && `low ${fmt(p.lo)}, high ${fmt(p.hi)}`,
            flagged.has(p.date) && "unusually high", describe && describe(p), p.src && (p.src === "garmin" ? "Garmin" : p.src === "apple" ? "Apple" : p.src)].filter(Boolean).join(" · ");
  };
  const hp = picker.shown != null ? points[picker.shown] : null, at = picker.shown;
  return html`<div ref=${box} data-loading=${loading ? "true" : "false"}>
    <${PickBar} picker=${picker} hint=${loading ? "Loading…" : hint} action=${hp && action ? action(hp) : null}>${!loading && hp && text(hp)}<//>
    <svg class="chart hit" viewBox=${`0 0 ${W} ${H}`} style=${{ height: H + "px", touchAction: "pan-y", opacity: loading ? .4 : 1 }}
         ...${sliderProps(picker, `${label}. Arrow keys move one point.`, text(points[picker.sel ?? points.length - 1]))} ...${picker.on(indexAt)}>
      <defs><linearGradient id=${id} x1="0" y1="0" x2="0" y2="1">
        <stop offset="0" stop-color=${color} stop-opacity=".2"/><stop offset="1" stop-color=${color} stop-opacity="0"/>
      </linearGradient></defs>
      ${flat && html`<rect data-band x=${L} width=${W - L - R} y=${Math.min(y(flat.high), y(flat.low))} height=${Math.max(1, Math.abs(y(flat.low) - y(flat.high)))} fill="var(--usual)"/>`}
      ${trendBand.length > 1 && html`<path data-band d=${outline(trendBand, b => b.low, b => b.high)} fill="var(--usual)"/>`}
      ${band && html`<path data-band d=${outline(points.filter(p => p.lo != null), p => p.lo, p => p.hi)} fill=${color} opacity=".16"/>`}
      ${ticks.map((t, i) => html`<g key=${i}>
        <line x1=${L} x2=${W - R} y1=${y(t)} y2=${y(t)} stroke="var(--outline)"/>
        <text x=${L - 8} y=${y(t) + 4} text-anchor="end" font-size="11" fill="var(--dim)">${axis(t)}</text></g>`)}
      ${lineRefs.map((r, k) => html`<line key=${"r" + k} x1=${L} x2=${W - R} y1=${y(r.value)} y2=${y(r.value)} stroke="var(--text)" stroke-opacity=".4" stroke-dasharray=${k ? "2 4" : "6 4"}/>`)}
      ${!dotsOnly && !hasTrend && !band && !invert && runs.filter(r => r.length > 1).map((r, k) => html`<path key=${"a" + k}
          d=${`${join(r)}L${xAt(timeOfPoint(r[r.length - 1])).toFixed(1)},${H - B}L${xAt(timeOfPoint(r[0])).toFixed(1)},${H - B}Z`} fill=${`url(#${id})`}/>`)}
      ${!dotsOnly && !hasTrend && html`<path data-line="main" d=${runs.filter(r => r.length > 1).map(join).join("")} fill="none" stroke=${color} stroke-width="1.8" stroke-linejoin="round"/>`}
      ${hasTrend && html`<path data-line="trend" d=${segments(trendPoints).map(s => join(s.map(i => trendPoints[i]))).join("")} fill="none" stroke=${color} stroke-width="2.8"
          stroke-linejoin="round" stroke-linecap="round"/>`}
      ${(dotsOnly || hasTrend ? points : runs.filter(r => r.length === 1).flat()).map((p, i) => html`<circle key=${"d" + (p.id ?? p.date) + i} data-reading
          cx=${xAt(timeOfPoint(p))} cy=${y(p.value)} r=${dotsOnly ? 4.5 : hasTrend ? 1.8 : 2.6} fill=${color} opacity=${hasTrend ? .6 : 1}/>`)}
      ${points.map((p, i) => flagged.has(p.date) ? html`<g key=${"f" + i}><circle cx=${xs[i]} cy=${y(p.value)} r="7" fill="none" stroke="var(--c-red)" stroke-width="2"/>
            <circle cx=${xs[i]} cy=${y(p.value)} r="3" fill="var(--c-red)"/></g>` : "")}
      ${marks && points.map((p, i) => marks.has(p.date) ? html`<circle key=${"m" + i} cx=${xs[i]} cy=${y(p.value)} r="3.6" fill=${color} stroke="var(--surface)" stroke-width="1.5"/>` : "")}
      ${hp && html`<g style=${{ pointerEvents: "none" }}>
        <line x1=${xs[at]} x2=${xs[at]} y1=${T} y2=${H - B} stroke=${picker.sel === at ? color : "var(--dim)"} stroke-width=${picker.sel === at ? 1.5 : 1}/>
        <circle cx=${xs[at]} cy=${y(hp.value)} r=${picker.sel === at ? 6 : 4.5} fill=${color} stroke="var(--surface)" stroke-width="2"/></g>`}
      <text x=${L} y=${H - 6} font-size="11" fill="var(--dim)">${dayLabel(points[0].date, true)}</text>
      ${points.length > 1 && html`<text x=${W - R} y=${H - 6} font-size="11" text-anchor="end" fill="var(--dim)">${dayLabel(points[points.length - 1].date, true)}</text>`}
    </svg>
    ${(flat || lineRefs.length > 0 || trendBand.length > 1 || band || (rangeRef && flat?.label !== rangeRef.label)) && html`<div class="dim" style=${{ fontSize: "12px", lineHeight: 1.5, display: "grid", gap: "2px", marginTop: "4px" }}>
      ${flat && html`<span>Shaded: ${flat.label}</span>`}
      ${trendBand.length > 1 && html`<span>Shaded: ${`your ${trend.band_label}`}</span>`}
      ${band && html`<span>Shaded: each day's low to high</span>`}
      ${rangeRef && flat?.label !== rangeRef.label && html`<span>${rangeRef.label}</span>`}
      ${lineRefs.map((r, k) => html`<span key=${k}>${k ? "Dotted" : "Dashed"}: ${r.label}</span>`)}</div>`}
  </div>`;
}

/* Bars. Hover to read, click to select; `detail(d)` describes a bar and
   `action(d)` can return { label, onClick } for a follow-up (e.g. open workouts). */
function Bars({ data, value, label, color, height = 140, fmt, highlightLast = true, detail, action, onSelect, hint, unfinished = false, loading, name = "Bar chart" }) {
  const [box, W] = useWidth();
  const key = data && data.length ? `${data.length}|${label(data[0])}|${label(data[data.length - 1])}` : "";
  const picker = usePicker(data?.length || 0, { resetKey: key, onPick: i => onSelect && onSelect(i == null ? null : data[i], i) });
  if (!data || !data.length) return html`<div ref=${box}></div>`;
  const H = height, gap = Math.min(8, W / data.length / 5);
  const vals = data.map(value);
  const max = Math.max(...vals.map(v => v || 0)) || 1;
  const bw = (W - gap * (data.length - 1)) / data.length;
  // A period that isn't over yet would drag the average down.
  const defined = (unfinished && vals.length > 1 ? vals.slice(0, -1) : vals).filter(v => v != null);
  const avg = defined.reduce((a, b) => a + b, 0) / Math.max(1, defined.length);
  const every = Math.max(1, Math.ceil(data.length / Math.max(3, Math.floor(W / 46))));
  const xs = data.map((_, i) => i * (bw + gap) + bw / 2);
  const indexAt = e => { const r = e.currentTarget.getBoundingClientRect(); return nearest(xs, (e.clientX - r.left) / r.width * W); };
  const focus = picker.shown, sel = picker.sel, fd = focus != null ? data[focus] : null;
  const say = i => `${label(data[i])}: ${vals[i] == null ? "no data" : fmt ? fmt(vals[i]) : nf(vals[i])}`;
  return html`<div ref=${box} data-loading=${loading ? "true" : "false"}>
    <${PickBar} picker=${picker} hint=${loading ? "Loading…" : hint} action=${fd && action ? action(fd) : null}>
      ${!loading && fd && (detail ? detail(fd) : html`<strong style=${{ color: "var(--text)" }}>${vals[focus] == null ? "No data" : fmt ? fmt(vals[focus]) : nf(vals[focus])}</strong> · ${label(fd)}`)}
    <//>
    <svg class="chart hit" viewBox=${`0 0 ${W} ${H + 20}`} style=${{ height: H + 20 + "px", touchAction: "pan-y", opacity: loading ? .4 : 1 }}
         ...${sliderProps(picker, `${name}. Arrow keys move one bar.`, say(sel ?? data.length - 1))} ...${picker.on(indexAt)}>
      <line x1="0" x2=${W} y1=${H - (avg / max) * H} y2=${H - (avg / max) * H} stroke="var(--dim)" stroke-dasharray="4 5"/>
      ${data.map((d, i) => {
        const v = vals[i] || 0, h = Math.max(v ? 3 : 0, (v / max) * H);
        const isFocus = focus === i, last = highlightLast && i === data.length - 1;
        const opacity = focus != null ? (isFocus ? 1 : .35) : last ? 1 : .32 + .5 * (v / max);
        return html`<g key=${i} style=${{ pointerEvents: "none" }}>
          <rect x=${i * (bw + gap)} y=${H - h} width=${Math.max(.5, bw)} height=${h} rx=${Math.min(5, bw / 3)} fill=${color} opacity=${opacity} style=${{ transition: "opacity .15s" }}/>
          ${sel === i && html`<rect x=${i * (bw + gap) - 1.5} y=${H - h - 1.5} width=${bw + 3} height=${h + 3}
                rx=${Math.min(6, bw / 3)} fill="none" stroke=${color} stroke-width="1.5"/>`}
          ${i % every === 0 && html`<text x=${i === 0 ? 0 : W - xs[i] < 24 ? W : xs[i]} y=${H + 15} text-anchor=${i === 0 ? "start" : W - xs[i] < 24 ? "end" : "middle"}
                font-size="11" fill=${isFocus ? "var(--text)" : "var(--dim)"}>${label(d)}</text>`}
        </g>`;
      })}
    </svg>
  </div>`;
}

function Donut({ parts, size = 150, center, onSelect }) {
  const total = parts.reduce((a, p) => a + p.value, 0) || 1;
  const R = 40, C = 2 * Math.PI * R, on = useMounted(80);
  const [hover, setHover] = useState(null);
  let acc = 0;
  const hp = hover != null ? parts[hover] : null;
  return html`<div style=${{ position: "relative", width: size + "px", height: size + "px", flex: "none" }}
                   onMouseLeave=${() => setHover(null)}>
    <svg viewBox="0 0 100 100" style=${{ width: "100%", height: "100%", transform: "rotate(-90deg)", overflow: "visible" }}>
      <circle cx="50" cy="50" r=${R} fill="none" stroke="var(--surface-3)" stroke-width="13"/>
      ${parts.map((p, i) => {
        const f = p.value / total, seg = Math.max(0, C * f - 1.5);
        const el = html`<circle key=${i} class="ring-arc" cx="50" cy="50" r=${R} fill="none" stroke=${p.color}
            stroke-width=${hover === i ? 17 : 13} stroke-dasharray=${`${on ? seg : 0} ${C}`} stroke-dashoffset=${-C * acc}
            opacity=${hover != null && hover !== i ? .35 : 1}
            style=${{ transitionDelay: `${i * 90}ms`, transitionProperty: "stroke-dasharray, stroke-width, opacity" }}
            onMouseEnter=${() => setHover(i)} ...${press(onSelect && (() => onSelect(p, i)), `${p.label}: ${Math.round(f * 100)}%`)}>
            <title>${p.label}: ${Math.round(f * 100)}%</title></circle>`;
        acc += f;
        return el;
      })}
    </svg>
    <div style=${{ position: "absolute", inset: 0, display: "grid", placeItems: "center", textAlign: "center", pointerEvents: "none" }}>
      ${hp ? html`<div><div style=${{ fontWeight: 800, fontSize: "17px" }}>${Math.round(hp.value / total * 100)}%</div>
                       <div class="dim" style=${{ fontSize: "10.5px", maxWidth: size * .5 + "px" }}>${hp.label}</div></div>` : center}
    </div>
  </div>`;
}

/* --------------------------------------------------------------- routes */
// One colour for each sport, always shown with its name or icon. Everything else is Other.
const SPORT_COLOR = { running: "var(--c-red)", cycling: "var(--c-green)", swimming: "var(--c-blue)", other: "var(--ash)" };
const sportOf = t => /^(wheelchair|multi_sport|motor|snowmobil)|transition/i.test(t || "") ? "other" : /swim/.test(t || "") ? "swimming"
  : /cycl|bik|ride|bmx|mtb/.test(t || "") ? "cycling" : /run|canicross/.test(t || "") ? "running" : "other";
const TYPE_ICON = { running: "run", walking: "walk", cycling: "bike", hiking: "mountain", swimming: "swim",
  strength_training: "dumbbell", yoga: "yoga", elliptical: "elliptical", hiit: "bolt", trail_running: "run" };
const typeColor = t => SPORT_COLOR[sportOf(t)];
const typeIcon = t => TYPE_ICON[t] || { running: "run", cycling: "bike", swimming: "swim" }[sportOf(t)] || "sparkle";

function project(pts, W, H, pad) {
  const lats = pts.map(p => p[0]), lons = pts.map(p => p[1]);
  const midLat = (Math.min(...lats) + Math.max(...lats)) / 2;
  const k = Math.cos(midLat * Math.PI / 180);
  const xs = lons.map(l => l * k), ys = lats.map(l => -l);
  const x0 = Math.min(...xs), x1 = Math.max(...xs), y0 = Math.min(...ys), y1 = Math.max(...ys);
  const s = Math.min((W - 2 * pad) / ((x1 - x0) || 1e-9), (H - 2 * pad) / ((y1 - y0) || 1e-9));
  const ox = (W - (x1 - x0) * s) / 2, oy = (H - (y1 - y0) * s) / 2;
  return pts.map((_, i) => [ox + (xs[i] - x0) * s, oy + (ys[i] - y0) * s]);
}
function RouteThumb({ thumb, color, size = 64, quality }) {
  if (!thumb || thumb.length < 2 || quality === "stationary") {
    return html`<div style=${{ width: size + "px", height: size + "px", borderRadius: "12px", flex: "none",
                               background: "var(--surface-2)", display: "grid", placeItems: "center", color: "var(--dim)" }}>
      <${Icon} name=${quality === "stationary" ? "home" : "map"} size=${size * .36}/></div>`;
  }
  const pts = project(thumb, 100, 100, 10);
  const d = pts.map((p, i) => `${i ? "L" : "M"}${p[0].toFixed(1)},${p[1].toFixed(1)}`).join("");
  return html`<svg viewBox="0 0 100 100" style=${{ width: size + "px", height: size + "px", flex: "none",
                    borderRadius: "12px", background: "var(--surface-2)" }}>
    <path d=${d} fill="none" stroke=${color} stroke-width="7" stroke-opacity=".18" stroke-linejoin="round" stroke-linecap="round"/>
    <path class="draw" pathLength="1" d=${d} fill="none" stroke=${color} stroke-width="3.2" stroke-linejoin="round" stroke-linecap="round"/>
    <circle cx=${pts[0][0]} cy=${pts[0][1]} r="4.5" fill="var(--c-green)" stroke="var(--surface)" stroke-width="1.5"/>
  </svg>`;
}

// Stadia's Alidade Smooth is free without a key when the page is on localhost.
// Anywhere else (the phone, over Tailscale) it refuses with a 401 whose body is
// a picture of the error. Browsers show that like any other tile, so Leaflet
// never reports an error: the choice has to be made before asking.
const STADIA_OK = ["localhost", "127.0.0.1"].includes(location.hostname);
const TILES = {
  light: "https://tiles.stadiamaps.com/tiles/alidade_smooth/{z}/{x}/{y}{r}.png",
  dark: "https://tiles.stadiamaps.com/tiles/alidade_smooth_dark/{z}/{x}/{y}{r}.png",
  osm: "https://tile.openstreetmap.org/{z}/{x}/{y}.png",
};
const ATTR = '&copy; <a href="https://stadiamaps.com/">Stadia Maps</a> &copy; <a href="https://openmaptiles.org/">OpenMapTiles</a> &copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>';
const ATTR_OSM = '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors';

function speedRange(track) {
  const s = track.map(p => p[2]).filter(v => v != null && v > 0.3).sort((a, b) => a - b);
  if (!s.length) return [0, 1];
  return [s[Math.floor(s.length * .1)], s[Math.floor(s.length * .9)]];
}
const PACE_STOPS = [[229, 72, 77], [79, 179, 232], [47, 163, 107]];   // chart red (slower), light blue, green (faster)
function paceColor(speed, lo, hi) {
  if (speed == null || speed < 0.3) return "#8A9894";
  const t = Math.max(0, Math.min(1, (speed - lo) / ((hi - lo) || 1))) * 2;
  const [a, b] = t < 1 ? [PACE_STOPS[0], PACE_STOPS[1]] : [PACE_STOPS[1], PACE_STOPS[2]];
  const f = t < 1 ? t : t - 1;
  return `rgb(${a.map((v, i) => Math.round(v + (b[i] - v) * f)).join(",")})`;
}
function haversine(a, b) {
  const R = 6371008.8, r = x => x * Math.PI / 180;
  const dLat = r(b[0] - a[0]), dLon = r(b[1] - a[1]);
  const h = Math.sin(dLat / 2) ** 2 + Math.cos(r(a[0])) * Math.cos(r(b[0])) * Math.sin(dLon / 2) ** 2;
  return 2 * R * Math.asin(Math.min(1, Math.sqrt(h)));
}
// Cumulative distance along the track, scaled so its end matches `total`
// (the GPS length) — so "km 3" on the map lines up with "km 3" in the splits.
function trackDistances(track, total) {
  const d = [0];
  for (let i = 1; i < track.length; i++) d.push(d[i - 1] + haversine(track[i - 1], track[i]));
  const k = total && d[d.length - 1] ? total / d[d.length - 1] : 1;
  return d.map(v => v * k);
}
function pointAt(track, dist, m) {
  let i = dist.findIndex(v => v >= m);
  if (i <= 0) return track[Math.max(0, i)];
  const f = (m - dist[i - 1]) / ((dist[i] - dist[i - 1]) || 1);
  return [track[i - 1][0] + f * (track[i][0] - track[i - 1][0]), track[i - 1][1] + f * (track[i][1] - track[i - 1][1])];
}

/* Interactive route map. `highlight` = {from, to} in metres outlines a stretch
   (a split); `marker` = metres places a dot (a point picked on a chart). */
function RouteMap({ route, interactive = false, height = 280, onOpen, kmMarkers = false, highlight, marker }) {
  const el = useRef(null), mapRef = useRef(null), overlay = useRef(null);
  const dist = useMemo(() => route?.track ? trackDistances(route.track, route.distance_m) : [], [route]);
  useEffect(() => {
    if (!el.current || !window.L || !route?.track?.length) return;
    const L = window.L;
    const map = L.map(el.current, {
      zoomControl: interactive, dragging: interactive, scrollWheelZoom: interactive,
      doubleClickZoom: interactive, touchZoom: interactive, boxZoom: interactive,
      keyboard: interactive, tap: interactive, attributionControl: true, preferCanvas: true, zoomSnap: 0.25,
    });
    const addOsm = () => L.tileLayer(TILES.osm, { attribution: ATTR_OSM, maxZoom: 19 }).addTo(map).bringToBack();
    if (STADIA_OK) {
      const base = L.tileLayer(isDark() ? TILES.dark : TILES.light, { attribution: ATTR, maxZoom: 20 }).addTo(map);
      let errors = 0;
      // Stadia down or unreachable: these are real errors, so switch to OSM.
      base.on("tileerror", () => { if (++errors === 3) { map.removeLayer(base); addOsm(); } });
    } else addOsm();
    const tr = route.track, [lo, hi] = speedRange(tr);
    const step = Math.max(2, Math.floor(tr.length / 260));
    L.polyline(tr.map(p => [p[0], p[1]]), { color: isDark() ? "#000" : "#fff", weight: 8, opacity: .85 }).addTo(map);
    for (let i = 0; i < tr.length - 1; i += step) {
      const seg = tr.slice(i, Math.min(tr.length, i + step + 1));
      const sp = seg.map(p => p[2]).filter(v => v != null);
      const avg = sp.length ? sp.reduce((a, b) => a + b, 0) / sp.length : null;
      L.polyline(seg.map(p => [p[0], p[1]]), { color: paceColor(avg, lo, hi), weight: 4.5, opacity: 1, lineCap: "round", lineJoin: "round" }).addTo(map);
    }
    const first = tr[0], last = tr[tr.length - 1];
    L.circleMarker([last[0], last[1]], { radius: 7, color: "#fff", weight: 2.5, fillColor: "#E5484D", fillOpacity: 1 }).addTo(map).bindTooltip("Finish");
    L.circleMarker([first[0], first[1]], { radius: 7, color: "#fff", weight: 2.5, fillColor: "#2FA36B", fillOpacity: 1 }).addTo(map).bindTooltip("Start");
    if (kmMarkers) {
      for (let km = 1; km * 1000 < dist[dist.length - 1]; km++) {
        const p = pointAt(tr, dist, km * 1000);
        L.marker(p, { icon: L.divIcon({ className: "", iconSize: [22, 22], iconAnchor: [11, 11],
          html: `<div style="width:22px;height:22px;border-radius:50%;background:#fff;color:#000;font:700 11px -apple-system,system-ui;display:grid;place-items:center;box-shadow:0 1px 5px rgba(0,0,0,.4)">${km}</div>` }) }).addTo(map);
      }
    }
    overlay.current = L.layerGroup().addTo(map);
    map.fitBounds(route.bounds, { padding: interactive ? [40, 40] : [22, 22] });
    mapRef.current = map;
    const ro = new ResizeObserver(() => map.invalidateSize());
    ro.observe(el.current);
    return () => { ro.disconnect(); map.remove(); mapRef.current = null; };
  }, [route, interactive]);

  // The highlighted stretch and the moving marker live on separate layers, so
  // hovering a chart only moves the dot — it never re-zooms the map.
  const dot = useRef(null);
  useEffect(() => {
    const L = window.L, map = mapRef.current, layer = overlay.current;
    if (!L || !map || !layer || !route?.track) return;
    layer.clearLayers();
    if (highlight) {
      const pts = route.track.filter((_, i) => dist[i] >= highlight.from && dist[i] <= highlight.to).map(p => [p[0], p[1]]);
      if (pts.length > 1) {
        L.polyline(pts, { color: "#fff", weight: 11, opacity: .95 }).addTo(layer);
        L.polyline(pts, { color: "#2F6FED", weight: 6, opacity: 1 }).addTo(layer);
        map.flyToBounds(L.latLngBounds(pts), { padding: [50, 50], duration: reduced ? 0 : .6, maxZoom: 18 });
      }
    } else {
      map.flyToBounds(route.bounds, { padding: interactive ? [40, 40] : [22, 22], duration: reduced ? 0 : .5 });
    }
  }, [highlight?.from, highlight?.to, route]);
  useEffect(() => {
    const L = window.L, map = mapRef.current;
    if (!L || !map || !route?.track) return;
    if (marker == null) { if (dot.current) { dot.current.remove(); dot.current = null; } return; }
    const p = pointAt(route.track, dist, marker);
    if (!dot.current) dot.current = L.circleMarker(p, { radius: 8, color: "#fff", weight: 3, fillColor: "#2F6FED", fillOpacity: 1 }).addTo(map);
    else dot.current.setLatLng(p);
    if (!map.getBounds().contains(p)) map.panTo(p, { animate: !reduced });
  }, [marker, route]);

  const h = typeof height === "number" ? height + "px" : height;
  return html`<div style=${{ position: "relative", height: h, cursor: onOpen ? "zoom-in" : "auto" }}
                   ...${onOpen ? { onClick: onOpen, role: "button", tabIndex: 0, "aria-label": "Open the full map",
                         onKeyDown: e => (e.key === "Enter" || e.key === " ") && (e.preventDefault(), onOpen()) } : {}}>
    <div ref=${el} class="map" style=${{ position: "absolute", inset: 0 }}></div>
    ${onOpen && html`<div class="map-hint"><${Icon} name="expand" size=${13}/> Tap to explore</div>`}
  </div>`;
}

function MapModal({ route, title, subtitle, onClose, highlight, marker }) {
  useEffect(() => {
    const k = e => e.key === "Escape" && onClose();
    addEventListener("keydown", k);
    const prev = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    return () => { removeEventListener("keydown", k); document.body.style.overflow = prev; };
  }, []);
  // Portalled to <body>: a transformed ancestor would otherwise capture position:fixed.
  return ReactDOM.createPortal(html`<div class="modal" onClick=${e => e.target === e.currentTarget && onClose()}>
    <div class="modal-card" role="dialog" aria-label=${title}>
      <div class="modal-bar">
        <div style=${{ flex: 1, minWidth: 0 }}>
          <div style=${{ fontWeight: 700, fontSize: "17px" }}>${title}</div>
          <div class="muted" style=${{ fontSize: "13px" }}>${subtitle}</div>
        </div>
        <div style=${{ display: "flex", alignItems: "center", gap: "8px", fontSize: "12px" }} class="muted">
          Slower<span class="legend-bar"></span>Faster
        </div>
        <button class="modal-close" onClick=${onClose} aria-label="Close"><${Icon} name="x" size=${16}/></button>
      </div>
      <div style=${{ flex: 1, position: "relative", minHeight: 0 }}>
        <div style=${{ position: "absolute", inset: 0 }}>
          <${RouteMap} route=${route} interactive=${true} height="100%" kmMarkers=${true} highlight=${highlight} marker=${marker}/>
        </div>
      </div>
    </div>
  </div>`, document.body);
}

function Skel({ h = 120, style }) { return html`<div class="skel" style=${{ height: h + "px", ...style }}></div>`; }

function Delta({ cur, prev, lowerBetter }) {
  if (cur == null || prev == null || !prev) return null;
  const pct = (cur - prev) / Math.abs(prev) * 100;
  if (Math.abs(pct) < 1) return html`<span class="dim" style=${{ fontSize: "12px", fontWeight: 600 }}>Same as last week</span>`;
  const good = lowerBetter ? pct < 0 : pct > 0;
  return html`<span style=${{ fontSize: "12px", fontWeight: 650, color: good ? "var(--good)" : "var(--watch)",
                              display: "inline-flex", alignItems: "center", gap: "3px" }}>
    <${Icon} name=${pct > 0 ? "up" : "down"} size=${12} stroke=${2.6}/>${Math.abs(pct).toFixed(0)}% vs last week</span>`;
}

function SourceChip({ src }) {
  if (!src) return null;
  return html`<span class=${"chip " + (src === "garmin" ? "g" : "a")}>${src === "garmin" ? "Garmin" : "Apple"}</span>`;
}

window.H = { html, useState, useEffect, useRef, useMemo, useCallback, reduced,
  nf, signed, dur, clock, ago, dayLabel, isoDay, dayMonth, mondayOf, timeOf, pretty, esc, M, metaOf, fmtVal, unitOf,
  useCountUp, CountUp, useFetch, postJson, useMounted, useWidth, isDark, press, Readout,
  Icon, Badge, Arc, Ring, Dial, RangeBar, BrandMark, Sparkline, LineChart, Bars, Donut,
  SHOW, show, raceClock, readClock, setUnits, unitsNow, kmOrMiles, paceText, MILE, timeOfPoint, segments, nearest, usePicker, sliderProps, PickBar,
  SPORT_COLOR, sportOf, typeColor, typeIcon, RouteThumb, RouteMap, MapModal, Skel, Delta, SourceChip, haversine };
})();
