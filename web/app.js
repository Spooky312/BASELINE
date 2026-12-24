/* App shell: navigation rail (desktop) / bottom bar (phone), the Sync button,
   what's-new snackbar, customise sheet and display preferences. */
(function () {
const { html, useState, useEffect, useRef, useCallback, ago, nf, Icon, BrandMark } = window.H;
const { todayOrder, Today, Trends, Workouts, Workout, Metric, Browse, Sources, TODAY_SECTIONS, ACTIVITY, BODY, SHORT } = window.Pages;
const TOKEN = window.__SYNC_TOKEN__;
const NAME = window.APP_NAME || "Baseline";
if (!TOKEN || TOKEN.includes("SYNC_TOKEN")) console.error("Sync token missing. Open the dashboard through the BASELINE server.");

const NAV = [["", "Today", "home"], ["trends", "Trends", "trend"], ["recovery", "Recovery", "heartpulse"],
  ["workouts", "Workouts", "run"], ["data", "Data", "grid"]];
const SOURCES = ["sources", "Sources", "sliders"];
const COOLDOWN = 60;

function parse(hash) {
  const [path, search = ""] = hash.replace(/^#\/?/, "").split("?");
  const p = path.split("/");
  return { page: p[0] || "", arg: p.slice(1).join("/"), query: Object.fromEntries(new URLSearchParams(search)) };
}

// Preferences are a per-browser convenience; the app works without storage.
const PREF_KEY = "baseline.prefs.v1";
function loadPrefs() { try { return JSON.parse(localStorage.getItem(PREF_KEY)) || {}; } catch { return {}; } }
function savePrefs(p) { try { localStorage.setItem(PREF_KEY, JSON.stringify(p)); } catch {} }

function snapshot(s) {
  const c = s?.counts || {};
  return { activities: c.activities || 0, values: c.values || 0, routes: c.routes || 0 };
}

function SyncButton({ running, cooldown, canSync, keyPresent, onSync }) {
  const r = 11, C = 2 * Math.PI * r, frac = cooldown > 0 ? cooldown / COOLDOWN : 0;
  const label = running ? "Syncing" : !keyPresent ? "No key" : cooldown > 0 ? `${cooldown}s` : "Sync";
  return html`<button class="fab" disabled=${!canSync} onClick=${onSync} aria-label=${running ? "Syncing with Garmin" : cooldown > 0 ? `Sync available in ${cooldown} seconds` : "Sync with Garmin"}
      title=${!keyPresent ? "Add a Garmin key in Sources first" : cooldown > 0 ? `Available in ${cooldown}s — keeps you inside Garmin's limits` : "Fetch what's new from Garmin"}>
    <span class="cd">
      ${cooldown > 0 && !running && html`<svg width="26" height="26" viewBox="0 0 26 26"><circle cx="13" cy="13" r=${r} fill="none" stroke="currentColor" stroke-opacity=".25" stroke-width="2.4"/>
        <circle cx="13" cy="13" r=${r} fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round"
          stroke-dasharray=${C} stroke-dashoffset=${C * (1 - frac)} style=${{ transition: "stroke-dashoffset 1s linear" }}/></svg>`}
      <span class=${running ? "spin" : ""} style=${{ display: "grid" }}><${Icon} name="sync" size=${cooldown > 0 && !running ? 13 : 20} stroke=${2.4}/></span>
    </span>
    <span class="lbl">${label}</span>
  </button>`;
}

/* Customise: Today's cards can be hidden and reordered, Trends' metrics hidden. */
function Customise({ which, prefs, setPrefs, onClose, state }) {
  useEffect(() => {
    const k = e => e.key === "Escape" && onClose();
    addEventListener("keydown", k); return () => removeEventListener("keydown", k);
  }, []);
  const today = prefs.today || {};
  const order = todayOrder(prefs);
  const hidden = new Set(today.hidden || []);
  const move = (i, d) => {
    const o = [...order]; const j = i + d; if (j < 0 || j >= o.length) return;
    [o[i], o[j]] = [o[j], o[i]]; setPrefs({ ...prefs, today: { ...today, order: o } });
  };
  const toggleToday = k => { const h = new Set(hidden); h.has(k) ? h.delete(k) : h.add(k); setPrefs({ ...prefs, today: { ...today, hidden: [...h] } }); };
  const th = new Set(prefs.trends?.hidden || []);
  const toggleTrend = k => { const h = new Set(th); h.has(k) ? h.delete(k) : h.add(k); setPrefs({ ...prefs, trends: { hidden: [...h] } }); };
  const series = state?.summary?.series || {};
  const metrics = [...ACTIVITY, ...BODY].filter(k => series[k]?.count);
  const label = Object.fromEntries(TODAY_SECTIONS);
  return ReactDOM.createPortal(html`<div class="modal" onClick=${e => e.target === e.currentTarget && onClose()}>
    <div class="modal-card sheet" role="dialog" aria-modal="true" aria-label="Customise">
      <div class="modal-bar"><div style=${{ flex: 1 }}><div class="display" style=${{ fontWeight: 700, fontSize: "18px" }}>${which === "today" ? "Customise Today" : "Customise Trends"}</div>
        <div class="muted" style=${{ fontSize: "12.5px" }}>Saved in this browser</div></div>
        <button class="modal-close" onClick=${onClose} aria-label="Close"><${Icon} name="x" size=${17}/></button></div>
      ${which === "today" ? html`<div>
        ${order.map((k, i) => html`<div class="row" key=${k}>
          <button class=${"switch" + (hidden.has(k) ? "" : " on")} aria-label=${`Show ${label[k]}`} aria-pressed=${!hidden.has(k)} onClick=${() => toggleToday(k)}></button>
          <div class="row-main" style=${{ fontWeight: 600, opacity: hidden.has(k) ? .5 : 1 }}>${label[k]}</div>
          <button class="iconbtn" disabled=${i === 0} onClick=${() => move(i, -1)} aria-label=${`Move ${label[k]} up`} style=${{ opacity: i === 0 ? .3 : 1 }}><${Icon} name="up2" size=${18}/></button>
          <button class="iconbtn" disabled=${i === order.length - 1} onClick=${() => move(i, 1)} aria-label=${`Move ${label[k]} down`} style=${{ opacity: i === order.length - 1 ? .3 : 1 }}><${Icon} name="down2" size=${18}/></button>
        </div>`)}
      </div>` : html`<div>${metrics.map(k => html`<div class="row" key=${k}>
          <button class=${"switch" + (th.has(k) ? "" : " on")} aria-label=${`Show ${SHORT[k]}`} aria-pressed=${!th.has(k)} onClick=${() => toggleTrend(k)}></button>
          <div class="row-main" style=${{ fontWeight: 600, opacity: th.has(k) ? .5 : 1 }}>${SHORT[k] || k}</div></div>`)}</div>`}
      <div style=${{ display: "flex", gap: "8px", padding: "14px 18px 18px", justifyContent: "flex-end" }}>
        <button class="btn ghost sm" onClick=${() => setPrefs(which === "today" ? { ...prefs, today: {} } : { ...prefs, trends: {} })}>Reset</button>
        <button class="btn primary sm" onClick=${onClose}>Done</button></div>
    </div></div>`, document.body);
}

function App() {
  const [route, setRoute] = useState(parse(location.hash));
  const [state, setState] = useState(null);
  const [log, setLog] = useState([]);
  const [snack, setSnack] = useState(null);
  const [scrolled, setScrolled] = useState(false);
  const [cooldown, setCooldown] = useState(0);
  const [prefs, setPrefsRaw] = useState(loadPrefs);
  const [customise, setCustomise] = useState(null);
  const seen = useRef(0), timer = useRef(null), wasRunning = useRef(false), before = useRef(null), snackT = useRef(null);
  const setPrefs = p => { setPrefsRaw(p); savePrefs(p); };

  useEffect(() => {
    const t = prefs.theme;
    if (t === "light" || t === "dark") document.documentElement.dataset.theme = t;
    else delete document.documentElement.dataset.theme;
  }, [prefs.theme]);
  useEffect(() => {
    // Cross-fade between pages where the browser supports view transitions.
    const onHash = () => {
      const apply = () => { ReactDOM.flushSync(() => setRoute(parse(location.hash))); window.scrollTo({ top: 0 }); };
      const still = matchMedia("(prefers-reduced-motion: reduce)").matches;
      if (document.startViewTransition && !still) document.startViewTransition(apply).ready.catch(() => {}); else apply();
    };
    const onScroll = () => setScrolled(window.scrollY > 4);
    addEventListener("hashchange", onHash); addEventListener("scroll", onScroll, { passive: true });
    return () => { removeEventListener("hashchange", onHash); removeEventListener("scroll", onScroll); };
  }, []);
  useEffect(() => {
    if (cooldown <= 0) return;
    const t = setTimeout(() => setCooldown(c => Math.max(0, c - 1)), 1000);
    return () => clearTimeout(t);
  }, [cooldown]);
  const nav = useCallback(p => { location.hash = "/" + p; }, []);
  const flash = (text, opts = {}) => {
    clearTimeout(snackT.current);
    setSnack({ text, ...opts });
    snackT.current = setTimeout(() => setSnack(null), opts.action ? 7000 : 3800);
  };

  const tick = useCallback(async () => {
    try {
      const r = await fetch(`/api/state?since=${seen.current}`);
      if (!r.ok) throw new Error(`HTTP ${r.status}`);   // keep what's on screen and try again
      const d = await r.json();
      const sync = d.sync || {};
      if (sync.lines?.length) { setLog(l => l.concat(sync.lines)); seen.current = sync.total_lines; }
      if (wasRunning.current && !sync.running) {
        if (sync.exit_code === 0) {
          const a = before.current, b = snapshot(d.summary);
          const newW = a ? b.activities - a.activities : 0, newV = a ? b.values - a.values : 0;
          const parts = [newW > 0 && `${newW} new workout${newW === 1 ? "" : "s"}`, newV > 0 && `${nf(newV)} new readings`].filter(Boolean);
          flash(parts.length ? parts.join(" · ") : "Up to date — nothing new",
                { ok: true, action: newW > 0 ? { label: "View", go: "workouts" } : null });
        } else if (sync.exit_code === -15) flash("Stopped. Everything fetched so far is saved", { ok: true });
        else flash("Finished with errors", { ok: false, action: { label: "See log", go: "sources" } });
      }
      wasRunning.current = !!sync.running;
      setState(d);
      setCooldown(d.rate?.cooldown_remaining || 0);
      schedule(sync.running ? 800 : 15000);
    } catch { schedule(4000); }
  }, []);
  function schedule(ms) { clearTimeout(timer.current); timer.current = setTimeout(tick, ms); }
  useEffect(() => { tick(); return () => clearTimeout(timer.current); }, [tick]);

  const post = async (url, body, label) => {
    before.current = snapshot(state?.summary);
    try {
      const r = await fetch(url, { method: "POST", body: JSON.stringify(body),
        headers: { "Content-Type": "application/json", "X-Sync-Token": TOKEN } });
      const d = await r.json().catch(() => ({}));
      if (r.status === 429) { setCooldown(d.retry_after || 30); flash(d.message || "Please wait a moment", { ok: false }); return; }
      if (!r.ok || d.ok === false) {
        setLog([`! ${label} refused (HTTP ${r.status}): ${d.message || d.error || ""}`]);
        flash(`${label === "sync" ? "Sync" : "Import"} refused`, { ok: false, action: { label: "See log", go: "sources" } }); return;
      }
      setLog(/backup/i.test(d.message || "") ? [String(d.message).split(". ")[0] + "."] : []); seen.current = 0; wasRunning.current = true;
      flash(label === "sync" ? (d.window ? `Syncing ${d.window}` : "Syncing with Garmin…") : "Importing Apple Health…", { ok: true });
    } catch (e) { setLog([`! could not reach the server: ${e}`]); flash("Could not reach the server", { ok: false }); }
    schedule(300);
  };
  const sync = () => post("/api/sync", { days: "auto", include_activities: true, csv: true }, "sync");
  const importFile = f => post("/api/import", { file: f }, "import");
  // Upload an Apple Health export, then import it (the server backs up first).
  const uploadExport = (file, onProgress) => new Promise(resolve => {
    const xhr = new XMLHttpRequest();
    xhr.open("POST", "/api/upload");
    xhr.setRequestHeader("X-Sync-Token", TOKEN);
    xhr.setRequestHeader("Content-Type", "application/octet-stream");
    xhr.upload.onprogress = e => e.lengthComputable && onProgress(e.loaded / e.total);
    xhr.onload = () => {
      let d = {}; try { d = JSON.parse(xhr.responseText); } catch {}
      if (xhr.status === 200 && d.ok) { importFile(d.name); resolve(true); }
      else { flash(d.message || `Upload failed (HTTP ${xhr.status})`, { ok: false }); resolve(false); }
    };
    xhr.onerror = () => { flash("Upload failed — could not reach the server", { ok: false }); resolve(false); };
    xhr.send(file);
  });
  const saveSettings = async changes => {
    try {
      const r = await fetch("/api/settings", { method: "POST", body: JSON.stringify(changes),
        headers: { "Content-Type": "application/json", "X-Sync-Token": TOKEN } });
      const d = await r.json().catch(() => ({}));
      if (!r.ok) flash(d.message || "Couldn't save that setting", { ok: false });
    } catch { flash("Could not reach the server", { ok: false }); }
    schedule(100);
  };
  // The schedule runs in your time zone, not the server's (Docker runs on UTC).
  const tzSent = useRef(false);
  useEffect(() => {
    const zone = Intl.DateTimeFormat().resolvedOptions().timeZone;
    if (state?.auto_sync && !state.auto_sync.timezone && zone && !tzSent.current) { tzSent.current = true; saveSettings({ timezone: zone }); }
  }, [state?.auto_sync?.timezone]);
  const backupNow = async () => {
    try {
      const r = await fetch("/api/backup", { method: "POST", body: "{}", headers: { "Content-Type": "application/json", "X-Sync-Token": TOKEN } });
      const d = await r.json().catch(() => ({}));
      flash(d.message || (r.ok ? "Backed up" : "Backup failed"), { ok: r.ok && d.ok !== false });
    } catch { flash("Could not reach the server", { ok: false }); }
    schedule(200);
  };

  window.H.setUnits(state?.summary?.units);
  const running = !!state?.sync?.running;
  const detail = ["workout", "metric", "field", "day", "group", "week", "training"].includes(route.page);
  const tab = route.page === "workout" ? "workouts" : route.page === "field" || route.page === "group" ? "data" : ["metric", "week", "training"].includes(route.page) ? "trends" : route.page === "day" ? "" : route.page;
  const common = { state, nav, prefs, openCustomise: setCustomise };

  let body;
  if (!state) body = html`<div class="page" style=${{ paddingTop: "20px" }}>${[60, 220, 160].map((h, i) => html`<div key=${i} class="skel" style=${{ height: h + "px", marginBottom: "12px" }}></div>`)}</div>`;
  else if (route.page === "trends") body = html`<${Trends} ...${common} arg=${route.arg}/>`;
  else if (route.page === "recovery") body = html`<${window.Recovery.Recovery} syncFinished=${state.sync?.finished_at}/>`;
  else if (route.page === "workouts") body = html`<${Workouts} key=${location.hash} nav=${nav} query=${route.query}/>`;
  else if (route.page === "workout") body = html`<${Workout} key=${route.arg} id=${route.arg} nav=${nav}/>`;
  else if (route.page === "training") body = html`<${window.Training.TrainingMetric} key=${route.arg} arg=${route.arg} query=${route.query} nav=${nav} syncFinished=${state.sync?.finished_at}/>`;
  else if (route.page === "metric") body = html`<${Metric} key=${route.arg} name=${route.arg} nav=${nav}/>`;
  else if (route.page === "field") body = html`<${Metric} key=${route.arg} field=${decodeURIComponent(route.arg)} nav=${nav}/>`;
  else if (route.page === "data") body = html`<${Browse} nav=${nav}/>`;
  else if (route.page === "group") body = html`<${window.Views.GroupPage} key=${route.arg} name=${route.arg} nav=${nav}/>`;
  else if (route.page === "week") body = html`<${window.Views.WeekView} key=${route.arg || "last"} start=${route.arg} nav=${nav}/>`;
  else if (route.page === "day") body = html`<${window.Views.DayView} key=${route.arg} date=${route.arg} nav=${nav}/>`;
  else if (route.page === "sources") body = html`<${Sources} ...${common} log=${log} onUnits=${() => schedule(0)} onImport=${importFile} onBackup=${backupNow} onUpload=${uploadExport} onSettings=${saveSettings} running=${running} setPrefs=${setPrefs}/>`;
  else body = html`<${Today} ...${common} onImport=${importFile} running=${running}/>`;

  const canSync = !!state?.key_present && !running && cooldown <= 0;
  const status = !state ? "" : running ? "Syncing…" : state.key_present ? `Synced ${ago(state.summary?.last_sync)}` : "No Garmin key";
  const navBtn = ([k, label, icon], cls = "") => html`<button key=${k} class=${(tab === k ? "on " : "") + cls} onClick=${() => nav(k)}
      aria-label=${label} aria-current=${tab === k ? "page" : undefined}>
    <span class="ic"><${Icon} name=${icon} size=${21} stroke=${tab === k ? 2.3 : 1.9}/></span>${label}</button>`;

  return html`<div class=${"shell" + (prefs.density === "compact" ? " compact" : "")}>
    <nav class="rail" aria-label="Main">
      <div class="mark" title=${NAME}><${BrandMark} size=${34}/></div>
      ${NAV.map(n => navBtn(n))}
      <div class="spacer"></div>
      ${navBtn(SOURCES)}
    </nav>

    <header class=${"topbar" + (scrolled ? " scrolled" : "")}>
      <div class="topbar-in">
        ${detail ? html`<button class="iconbtn" onClick=${() => history.length > 1 ? history.back() : nav(tab)} aria-label="Back"><${Icon} name="chevL" size=${22}/></button>`
                 : html`<div style=${{ display: "flex", alignItems: "center", gap: "9px" }}><span class="mobile-only"><${BrandMark} size=${26}/></span><span class="t">${NAME}</span></div>`}
        <div style=${{ flex: 1 }}></div>
        ${state && html`<button class="chip" style=${{ border: 0, cursor: "pointer", padding: "6px 11px" }} onClick=${() => nav("sources")}
            title="Sources, sync log and API budget"><i class=${"dot " + (running ? "busy" : state.key_present ? "ok" : "err")}></i>${status}</button>`}
      </div>
    </header>

    <main class="wrap">
      <${window.MetricGuide.GuideProvider} refreshKey=${`${state?.sync?.finished_at || ""}|${state?.summary?.units || ""}`}>
        <div key=${route.page + route.arg}>${body}</div>
      <//>
    </main>

    <nav class="bnav" aria-label="Main">${[...NAV, SOURCES].map(n => navBtn(n))}</nav>
    ${state && html`<${SyncButton} running=${running} cooldown=${cooldown} canSync=${canSync} keyPresent=${state.key_present} onSync=${sync}/>`}
    ${snack && html`<div class="snack" key=${snack.text} role="status">
      <span style=${{ color: snack.ok ? "var(--teal)" : "var(--amber)", display: "grid" }}><${Icon} name=${snack.ok ? "check" : "alert"} size=${17} stroke=${2.6}/></span>
      <span>${snack.text}</span>
      ${snack.action && html`<button onClick=${() => { nav(snack.action.go); setSnack(null); }}>${snack.action.label}</button>`}</div>`}
    ${customise && html`<${Customise} which=${customise} prefs=${prefs} setPrefs=${setPrefs} state=${state} onClose=${() => setCustomise(null)}/>`}
  </div>`;
}

ReactDOM.createRoot(document.getElementById("root")).render(html`<${App}/>`);
})();
