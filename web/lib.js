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

/* Time series. Hover to read; click or tap to pin a day (onPick receives it).
   `marks` highlights a set of dates; `pinDate` pins one from outside. */
function LineChart({ points, rolling, color, fmt, height = 220, band, onPick, marks, pinDate, hint, usual, refs, overlay, flags }) {
  const [hover, setHover] = useState(null);
  const [pin, setPin] = useState(null);
  const [box, W] = useWidth();
  useEffect(() => {
    if (!pinDate || !points) return;
    const i = points.findIndex(p => p.date === pinDate);
    setPin(i >= 0 ? i : null);
  }, [pinDate, points]);
  useEffect(() => { setPin(null); }, [points?.length, points?.[0]?.date]);
  // Morph between ranges: the line's shape (sampled in pixels) tweens from the
  // previous view to the new one, then secondary lines draw in — staged, as
  // Heer & Robertson recommend for animated chart transitions.
  const pkey = points && points.length ? `${points.length}|${points[0].date}|${points[points.length - 1].date}` : "";
  const shape = useRef(null), prevShape = useRef(null), prevKey = useRef(pkey);
  const [morph, setMorph] = useState(null);
  const mounted = useRef(false);                 // draw the line in once, never again
  useEffect(() => { const t = setTimeout(() => { mounted.current = true; }, 1300); return () => clearTimeout(t); }, []);
  useEffect(() => {
    if (prevKey.current === pkey) return;
    prevKey.current = pkey;
    const from = prevShape.current, to = shape.current;
    prevShape.current = to;
    if (!from || !to || reduced) return;
    let raf, t0 = performance.now();
    const step = now => {
      const t = Math.min(1, (now - t0) / 420), e = 1 - Math.pow(1 - t, 3);
      setMorph(t < 1 ? { from, to, e } : null);
      if (t < 1) raf = requestAnimationFrame(step);
    };
    raf = requestAnimationFrame(step);
    return () => cancelAnimationFrame(raf);
  }, [pkey]);
  if (!points || points.length < 2) return html`<div ref=${box} class="muted" style=${{ padding: "40px 0", textAlign: "center" }}>Not enough data to chart yet.</div>`;
  const H = height, L = W < 500 ? 40 : 50, R = 8, T = 12, B = 26;
  const vals = points.flatMap(p => band && p.lo != null ? [p.value, p.lo, p.hi] : [p.value]);
  if (usual) vals.push(usual.low, usual.high);
  for (const r of refs || []) { if (r.value != null) vals.push(r.value); if (r.from != null) vals.push(r.from, r.to); }
  const idxOf = {}; points.forEach((p, i) => { idxOf[p.date] = i; });
  const ov = overlay ? overlay.points.filter(p => idxOf[p.date] != null) : [];
  const ovBand = overlay ? (overlay.band || []).filter(p => idxOf[p.date] != null) : [];
  for (const b of ovBand) vals.push(b.low, b.high);
  const flagIdx = (flags || []).map(f => ({ ...f, i: idxOf[f.date] })).filter(f => f.i != null);
  let lo = Math.min(...vals), hi = Math.max(...vals);
  if (lo === hi) { lo -= 1; hi += 1; }
  const pd = (hi - lo) * .08; lo -= pd; hi += pd;
  const x = i => L + (i * (W - L - R)) / (points.length - 1);
  const y = v => H - B - ((v - lo) / (hi - lo)) * (H - T - B);
  const path = arr => arr.map((p, i) => `${i ? "L" : "M"}${x(i).toFixed(1)},${y(p.value).toFixed(1)}`).join("");
  const line = path(points);
  const N = 120;
  shape.current = Array.from({ length: N }, (_, k) => {
    const f = k / (N - 1) * (points.length - 1), i = Math.floor(f), j = Math.min(points.length - 1, i + 1);
    return y(points[i].value + (points[j].value - points[i].value) * (f - i));
  });
  if (!prevShape.current) prevShape.current = shape.current;
  const morphLine = morph ? morph.to.map((yt, k) => `${k ? "L" : "M"}${(L + k / (N - 1) * (W - L - R)).toFixed(1)},${(morph.from[k] + (yt - morph.from[k]) * morph.e).toFixed(1)}`).join("") : null;
  const area = `${line}L${x(points.length - 1)},${H - B}L${L},${H - B}Z`;
  const bandPts = band ? points.map((p, i) => [i, p]).filter(([, p]) => p.lo != null) : [];
  const bandPath = bandPts.length > 1
    ? bandPts.map(([i, p], k) => `${k ? "L" : "M"}${x(i)},${y(p.hi)}`).join("")
      + bandPts.slice().reverse().map(([i, p]) => `L${x(i)},${y(p.lo)}`).join("") + "Z" : null;
  const id = "lc" + Math.random().toString(36).slice(2, 8);
  const ticks = [lo + (hi - lo) * .15, (lo + hi) / 2, hi - (hi - lo) * .15];
  const indexAt = e => {
    const r = e.currentTarget.getBoundingClientRect();
    const cx = ((e.touches ? e.touches[0].clientX : e.clientX) - r.left) / r.width * W;
    const i = Math.round((cx - L) / (W - L - R) * (points.length - 1));
    return i >= 0 && i < points.length ? i : null;
  };
  const click = e => {
    const i = indexAt(e);
    if (i == null) return;
    const next = pin === i ? null : i;
    setPin(next);
    onPick && onPick(next == null ? null : points[next]);
  };
  const keys = e => {
    if (!["ArrowLeft", "ArrowRight"].includes(e.key)) return;
    e.preventDefault();
    const cur = pin ?? points.length - 1;
    const next = Math.max(0, Math.min(points.length - 1, cur + (e.key === "ArrowRight" ? 1 : -1)));
    setPin(next); onPick && onPick(points[next]);
  };
  const shown = hover ?? pin;
  const hp = shown != null ? points[shown] : null;
  const markIdx = marks ? points.map((p, i) => marks.has(p.date) ? i : -1).filter(i => i >= 0) : [];
  return html`<div ref=${box}>
    <svg class="chart hit" viewBox=${`0 0 ${W} ${H}`} style=${{ height: H + "px", touchAction: "pan-y" }}
         tabIndex="0" role="img" aria-label="Chart — click a day to pin it, arrow keys to move"
         onMouseMove=${e => setHover(indexAt(e))} onMouseLeave=${() => setHover(null)}
         onClick=${click} onKeyDown=${keys}>
      <defs><linearGradient id=${id} x1="0" y1="0" x2="0" y2="1">
        <stop offset="0" stop-color=${color} stop-opacity=".22"/><stop offset="1" stop-color=${color} stop-opacity="0"/>
      </linearGradient></defs>
      ${ticks.map((t, i) => html`<g key=${i}>
        <line x1=${L} x2=${W - R} y1=${y(t)} y2=${y(t)} stroke="var(--outline)"/>
        <text x=${L - 8} y=${y(t) + 4} text-anchor="end" font-size="11" fill="var(--dim)">${fmt(t)}</text></g>`)}
      ${usual && html`<g style=${{ animation: "fade .8s ease both" }}>
        <rect x=${L} width=${W - L - R} y=${y(usual.high)} height=${Math.max(1, y(usual.low) - y(usual.high))} fill="var(--usual)"/>
        <text x=${W - R - 4} y=${y(usual.high) - 5} text-anchor="end" font-size="10.5" font-weight="600" fill="var(--teal-ink)">your usual range</text></g>`}
      ${(refs || []).map((r, k) => r.from != null
        ? html`<g key=${"r" + k} style=${{ animation: "fade .8s ease both" }}><rect x=${L} width=${W - L - R} y=${y(r.to)} height=${Math.max(1, y(r.from) - y(r.to))} fill="var(--c-green)" opacity=".09"/>
            <text x=${L + 6} y=${y(r.to) + 13} font-size="10.5" font-weight="600" fill="var(--c-green-ink)">${r.label}</text></g>`
        : html`<g key=${"r" + k} style=${{ animation: "fade .8s ease both" }}><line x1=${L} x2=${W - R} y1=${y(r.value)} y2=${y(r.value)} stroke="var(--text)" stroke-opacity=".35" stroke-dasharray="5 4"/>
            <text x=${L + 6} y=${y(r.value) - 5} font-size="10.5" font-weight="600" fill="var(--muted)">${r.label}</text></g>`)}
      ${ovBand.length > 1 && html`<path d=${ovBand.map((b, k) => `${k ? "L" : "M"}${x(idxOf[b.date])},${y(b.high)}`).join("") + ovBand.slice().reverse().map(b => `L${x(idxOf[b.date])},${y(b.low)}`).join("") + "Z"}
          fill="var(--usual)" style=${{ animation: "fade 1s ease both" }}/>`}
      ${morph ? "" : bandPath ? html`<path key=${"b" + pkey} d=${bandPath} fill=${color} opacity=".16" style=${{ animation: "fade .5s ease both" }}/>`
                 : html`<path key=${"a" + pkey} d=${area} fill=${`url(#${id})`} style=${{ animation: "fade .5s ease both" }}/>`}
      ${morph && html`<path d=${morphLine} fill="none" stroke=${color} stroke-width="1.8" stroke-linejoin="round"/>`}
      <path class=${morph || mounted.current ? "" : "draw"} pathLength="1" d=${line} fill="none" stroke=${color} stroke-width="1.6" visibility=${morph ? "hidden" : "visible"}
            stroke-linejoin="round" opacity=${rolling || markIdx.length || ov.length ? .4 : 1}/>
      ${!morph && ov.length > 1 && html`<path class="draw" key=${"o" + pkey} pathLength="1" d=${ov.map((p, k) => `${k ? "L" : "M"}${x(idxOf[p.date]).toFixed(1)},${y(p.value).toFixed(1)}`).join("")}
            fill="none" stroke=${color} stroke-width="2.8" stroke-linejoin="round" stroke-linecap="round" style=${{ animationDelay: ".25s" }}/>`}
      ${flagIdx.map(f => html`<g key=${"f" + f.i} style=${{ animation: "pop .35s var(--spring) both" }}><circle cx=${x(f.i)} cy=${y(points[f.i].value)} r="7" fill="none" stroke="var(--c-red)" stroke-width="2"/>
            <circle cx=${x(f.i)} cy=${y(points[f.i].value)} r="3" fill="var(--c-red)"/></g>`)}
      ${!morph && rolling && rolling.length === points.length && html`<path class="draw" key=${"r" + pkey} pathLength="1" d=${path(rolling)}
            fill="none" stroke=${color} stroke-width="2.8" stroke-linejoin="round" stroke-linecap="round"
            style=${{ animationDelay: ".25s" }}/>`}
      ${markIdx.map(i => html`<circle key=${"m" + i} cx=${x(i)} cy=${y(points[i].value)} r="3.6"
            fill=${color} stroke="var(--surface)" stroke-width="1.5" style=${{ animation: "pop .35s var(--spring) both" }}/>`)}
      ${hp && html`<g style=${{ pointerEvents: "none" }}>
        <line x1=${x(shown)} x2=${x(shown)} y1=${T} y2=${H - B} stroke=${pin === shown ? color : "var(--dim)"}
              stroke-dasharray=${pin === shown ? "" : "3 3"}/>
        <circle cx=${x(shown)} cy=${y(hp.value)} r=${pin === shown ? 6 : 4.5} fill=${color} stroke="var(--surface)" stroke-width="2"/></g>`}
      <text x=${L} y=${H - 6} font-size="11" fill="var(--dim)">${dayLabel(points[0].date, true)}</text>
      <text x=${W - R} y=${H - 6} font-size="11" text-anchor="end" fill="var(--dim)">${dayLabel(points[points.length - 1].date, true)}</text>
    </svg>
    <${Readout} hint=${hint || (band ? "Shaded: daily low to high · tap a day to pin it" : rolling ? "Bold line: 30-day average · tap a day to pin it" : "Tap a day to pin it")}>
      ${hp && html`<strong style=${{ color: "var(--text)" }}>${fmt(hp.value)}</strong>${hp.lo != null ? ` · range ${fmt(hp.lo)}–${fmt(hp.hi)}` : ""}${(() => { const o = ov.find(p => p.date === hp.date); return o ? ` · ${overlay.label} ${fmt(o.value)}` : ""; })()}${flagIdx.some(f => f.i === shown) ? " · unusually high" : ""} · ${dayLabel(hp.date, true)}${hp.src ? ` · ${hp.src === "garmin" ? "Garmin" : "Apple"}` : ""}${pin === shown ? " · pinned" : ""}`}
    <//>
  </div>`;
}

/* Bars. Hover to read, click to select; `detail(d)` describes a bar and
   `action(d)` can return { label, onClick } for a follow-up (e.g. open workouts). */
function Bars({ data, value, label, color, height = 140, fmt, highlightLast = true, detail, action, onSelect, hint, unfinished = false }) {
  const [box, W] = useWidth();
  const [hover, setHover] = useState(null);
  const [sel, setSel] = useState(null);
  useEffect(() => setSel(null), [data?.length]);
  if (!data || !data.length) return html`<div ref=${box}></div>`;
  const H = height, gap = Math.max(2, Math.min(8, W / data.length / 5));
  const vals = data.map(value);
  const max = Math.max(...vals.map(v => v || 0), 1);
  const bw = (W - gap * (data.length - 1)) / data.length;
  // A period that isn't over yet would drag the average down.
  const defined = (unfinished && vals.length > 1 ? vals.slice(0, -1) : vals).filter(v => v != null);
  const avg = defined.reduce((a, b) => a + b, 0) / Math.max(1, defined.length);
  const every = Math.max(1, Math.ceil(data.length / Math.max(3, Math.floor(W / 46))));
  const focus = hover ?? sel;
  const choose = i => { const n = sel === i ? null : i; setSel(n); onSelect && onSelect(n == null ? null : data[n], n); };
  const fd = focus != null ? data[focus] : null;
  return html`<div ref=${box}>
    <svg class="chart" viewBox=${`0 0 ${W} ${H + 20}`} style=${{ height: H + 20 + "px" }} onMouseLeave=${() => setHover(null)}>
      <line x1="0" x2=${W} y1=${H - (avg / max) * H} y2=${H - (avg / max) * H} stroke="var(--dim)" stroke-dasharray="4 5"/>
      ${data.map((d, i) => {
        const v = vals[i] || 0, h = Math.max(v ? 3 : 0, (v / max) * H);
        const isFocus = focus === i, last = highlightLast && i === data.length - 1;
        const opacity = focus != null ? (isFocus ? 1 : .25) : last ? 1 : .32 + .5 * (v / max);
        return html`<g key=${i} onMouseEnter=${() => setHover(i)}>
          <rect x=${i * (bw + gap) - gap / 2} y="0" width=${bw + gap} height=${H} fill="transparent"
                ...${press(() => choose(i), `${label(d)}: ${fmt ? fmt(v) : nf(v)}`)}/>
          <rect class="grow" x=${i * (bw + gap)} y=${H - h} width=${bw} height=${h} rx=${Math.min(5, bw / 3)}
                fill=${color} opacity=${opacity} style=${{ animationDelay: `${i * 25}ms`, transition: "opacity .2s", pointerEvents: "none" }}/>
          ${sel === i && html`<rect x=${i * (bw + gap) - 1.5} y=${H - h - 1.5} width=${bw + 3} height=${h + 3}
                rx=${Math.min(6, bw / 3)} fill="none" stroke=${color} stroke-width="1.5" style=${{ pointerEvents: "none" }}/>`}
          ${i % every === 0 && html`<text x=${i === 0 ? i * (bw + gap) : i * (bw + gap) + bw / 2} y=${H + 15} text-anchor=${i === 0 ? "start" : "middle"}
                font-size="11" fill=${isFocus ? "var(--text)" : "var(--dim)"} style=${{ pointerEvents: "none" }}>${label(d)}</text>`}
        </g>`;
      })}
    </svg>
    <${Readout} hint=${hint || "Tap a bar for details"} action=${fd && action ? action(fd) : null}>
      ${fd && (detail ? detail(fd) : html`<strong style=${{ color: "var(--text)" }}>${fmt ? fmt(vals[focus]) : nf(vals[focus])}</strong> · ${label(fd)}`)}
    <//>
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
const TYPE_COLOR = { running: "var(--c-red)", trail_running: "var(--c-red)", walking: "var(--c-green)",
  hiking: "var(--c-green)", cycling: "var(--c-lightblue)", swimming: "var(--c-lightblue)", strength_training: "var(--c-blue)",
  yoga: "var(--c-lightblue)", elliptical: "var(--c-blue)", hiit: "var(--c-red)", other: "var(--ash)" };
const TYPE_ICON = { running: "run", walking: "walk", cycling: "bike", hiking: "mountain", swimming: "swim",
  strength_training: "dumbbell", yoga: "yoga", elliptical: "elliptical", hiit: "bolt", trail_running: "run" };
const typeColor = t => TYPE_COLOR[t] || "var(--ash)";
const typeIcon = t => TYPE_ICON[t] || "sparkle";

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
  nf, signed, dur, clock, ago, dayLabel, isoDay, mondayOf, timeOf, pretty, esc, M, metaOf, fmtVal, unitOf,
  useCountUp, CountUp, useFetch, postJson, useMounted, useWidth, isDark, press, Readout,
  Icon, Badge, Arc, Ring, Dial, RangeBar, BrandMark, Sparkline, LineChart, Bars, Donut,
  typeColor, typeIcon, RouteThumb, RouteMap, MapModal, Skel, Delta, SourceChip, haversine };
})();
