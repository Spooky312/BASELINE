/* Pages, organised by how the app is used:
   Today (the morning check) · Trends (the weekly review) · Workouts (after a
   session) · Data (curiosity) · Sources (setup, kept out of the way). */
(function () {
const { html, useState, useEffect, useMemo, useRef, useWidth, nf, dur, clock, ago, dayLabel, isoDay, mondayOf, timeOf, pretty, esc,
  metaOf, fmtVal, unitOf, CountUp, useFetch, postJson, kmOrMiles, paceText, unitsNow, MILE, show: formatTraining, press, Readout, Icon, Badge, Dial, RangeBar, Sparkline, LineChart,
  Bars, Donut, typeColor, typeIcon, RouteThumb, RouteMap, MapModal, Skel, Delta, SourceChip } = window.H;

const { MetricHelp, MetricKey } = window.MetricGuide;
const BODY = ["sleep_seconds", "hrv", "resting_hr", "walking_hr", "respiration", "vo2max", "body_battery", "stress", "spo2", "weight"];
const ACTIVITY = ["steps", "distance", "active_energy", "exercise_minutes", "total_energy", "floors"];
const GOALS = [["steps", "Steps", "steps", "var(--c-blue)"], ["active_energy", "Active energy", "kcal", "var(--c-red)"],
               ["exercise_minutes", "Active minutes", "min", "var(--c-green)"]];
const SHORT = { hrv: "HRV", resting_hr: "Resting HR", walking_hr: "Walking HR", respiration: "Respiration",
                vo2max: "VO₂ max", spo2: "Blood oxygen", sleep_seconds: "Sleep", active_energy: "Active energy",
                exercise_minutes: "Active minutes", total_energy: "Total energy", floors: "Floors",
                distance: "Distance", body_battery: "Body Battery", steps: "Steps", stress: "Stress", weight: "Weight" };
const qs = o => Object.entries(o).filter(([, v]) => v != null && v !== "").map(([k, v]) => `${k}=${encodeURIComponent(v)}`).join("&");
const fmtDay = iso => {
  const d = new Date(iso + "T12:00");
  const opts = { weekday: "short", day: "numeric", month: "short" };
  if (d.getFullYear() !== new Date().getFullYear()) opts.year = "numeric";
  return d.toLocaleDateString(undefined, opts);
};
const show = (k, v, s) => `${fmtVal(k, v, s?.unit)}${unitOf(k, v, s?.unit) ? " " + unitOf(k, v, s?.unit) : ""}`;

function Section({ title, sub, action, onAction, children }) {
  return html`<section>
    <div class="section"><div><h2>${title}</h2>${sub && html`<div class="sub">${sub}</div>`}</div>
      ${action && html`<button class="more" onClick=${onAction}>${action}</button>`}</div>
    ${children}
  </section>`;
}
function hello() {
  const h = new Date().getHours();
  return h < 5 ? "Late night" : h < 12 ? "Good morning" : h < 18 ? "Good afternoon" : "Good evening";
}

/* ------------------------------------------------------------- goals */
function Goals({ s, nav }) {
  const rings = s.rings || {}, goals = rings.goals || {}, week = rings.week || [];
  const [day, setDay] = useState(week.length - 1);
  const d = week[day] || rings.today || {};
  const isToday = day === week.length - 1;
  const narrow = innerWidth < 520;
  return html`<div class="card pad rise" style=${{ animationDelay: "50ms" }}>
    <div style=${{ display: "flex", justifyContent: "space-between", alignItems: "baseline", gap: "8px" }}>
      <span class="label">${isToday ? "Daily goals · today" : `Daily goals · ${fmtDay(d.date)}`}</span>
      ${!isToday && html`<button class="more" onClick=${() => setDay(week.length - 1)}>Back to today</button>`}
    </div>
    <div style=${{ display: "flex", flexWrap: "wrap", alignItems: "center", gap: "12px 32px", marginTop: "12px" }}>
    <div style=${{ flex: "1 1 300px", minWidth: 0, display: "grid", gridTemplateColumns: "repeat(3, minmax(0,1fr))", gap: "6px" }}>
      ${GOALS.map(([k, label, u, c], i) => html`<div key=${k + day}><${Dial} value=${d[k] || 0} goal=${goals[k]} color=${c}
          size=${narrow ? 96 : 128} label=${label} unitLabel=${u} delay=${i * 90}
          sub=${`goal ${nf(goals[k])}${rings.goal_from?.[k] === "default" ? " · default" : ""}`} title=${rings.goal_from?.[k] === "default" ? "Default goal" : `Goal ${rings.goal_from?.[k]}`}
          onClick=${() => nav("metric/" + k)}/>
        <${MetricHelp} metric=${k} label=${label} compact=${true}
          comparison=${`${rings.goal_from?.[k] === "default" ? "Baseline default" : "Source goal"} · ${nf(goals[k])} ${u}`}/>
        </div>`)}
    </div>
    <div style=${{ flex: "1 1 260px", minWidth: 0, display: "flex", gap: "4px" }}>
      ${week.map((w, i) => html`<div key=${w.date} class=${"pick" + (i === day ? " on" : "")} ...${press(() => setDay(i), `${fmtDay(w.date)} goals`)}
          style=${{ flex: 1, padding: "8px 0 6px", display: "flex", flexDirection: "column", alignItems: "center", gap: "6px" }}>
        <div style=${{ display: "flex", gap: "3px", alignItems: "flex-end", height: "34px" }}>
          ${GOALS.map(([k, , , c]) => {
            const f = Math.min(1, (w[k] || 0) / goals[k]);
            return html`<i key=${k} style=${{ width: "6px", height: "34px", borderRadius: "3px", background: "var(--surface-3)", position: "relative", overflow: "hidden" }}>
              <i style=${{ position: "absolute", left: 0, right: 0, bottom: 0, height: `${f * 100}%`, background: c, borderRadius: "3px",
                           transition: "height .8s var(--ease)", transitionDelay: `${i * 40}ms` }}></i></i>`;
          })}
        </div>
        <span style=${{ fontSize: "11.5px", fontWeight: i === day ? 700 : 500, color: i === day ? "var(--text)" : "var(--dim)" }}>
          ${new Date(w.date + "T12:00").toLocaleDateString(undefined, { weekday: "narrow" })}</span>
      </div>`)}
    </div>
    </div>
  </div>`;
}

/* -------------------------------------------------------- body check */
function BodyCheck({ s, nav }) {
  const sr = s.series || {};
  // Apple readings only arrive with an export, and some (walking heart rate)
  // only an Apple Watch takes. Once one is a few days old it's history, not
  // today's body: list it under the card instead of flagging it as late.
  const historyOnly = k => sr[k].latest_source === "apple" && sr[k].stale_days > 2;
  const past = BODY.filter(k => sr[k]?.count && historyOnly(k));
  const rows = BODY.filter(k => sr[k]?.count && !historyOnly(k));
  const placed = rows.filter(k => sr[k].position && sr[k].stale_days <= 2);
  const usual = placed.filter(k => sr[k].position.status === "usual").length;
  const [box, W] = useWidth();
  const narrow = W && W < 560;
  return html`<div class="card rise" ref=${box} style=${{ animationDelay: "90ms" }}>
    <div class="pad" style=${{ paddingBottom: "8px", display: "flex", alignItems: "baseline", justifyContent: "space-between", gap: "10px", flexWrap: "wrap" }}>
      <span class="label">Body check</span>
      <span class="muted" style=${{ fontSize: "13px" }}>${placed.length ? `${usual} of ${placed.length} recent readings in your usual range` : "Builds once you have a few weeks of data"}</span>
    </div>
    ${rows.map(k => {
      const v = sr[k], m = metaOf(k), pos = v.position, stale = v.stale_days > 2;
      const chip = !v.baseline ? html`<span class="chip" title="Needs 7+ days in the last 30 to learn your usual range">learning</span>`
        : stale ? html`<span class="chip">${`${v.stale_days}d old`}</span>`
        : !pos ? html`<span class="chip" title="Today isn't over, so this isn't compared yet">so far</span>`
        : pos.status === "usual" ? html`<span class="chip usual">usual</span>`
        : html`<span class=${"chip " + (pos.favourable ? "good" : "watch")}>${pos.status}</span>`;
      const value = html`${fmtVal(k, v.latest, v.unit)}<span class="dim" style=${{ fontSize: "12px", fontWeight: 600, marginLeft: "3px" }}>${unitOf(k, v.latest, v.unit) === "ml/kg/min" ? "" : unitOf(k, v.latest, v.unit)}</span>`;
      const bar = html`<${RangeBar} value=${v.latest} base=${v.baseline} color=${m.color}/>`;
      const help = html`<div class="metric-info-inset"><${MetricHelp} metric=${k} label=${SHORT[k]} compact=${true}
        comparison=${v.baseline && `Usual range · ${show(k, v.baseline.low, v)} to ${show(k, v.baseline.high, v)}`}/></div>`;
      if (narrow) return html`<div key=${k}><button class="row" onClick=${() => nav("metric/" + k)} style=${{ flexDirection: "column", alignItems: "stretch", gap: "8px" }}>
        <div style=${{ display: "flex", alignItems: "center", gap: "11px" }}>
          <${Badge} name=${m.icon} color=${m.color} size=${28}/>
          <div style=${{ flex: 1, minWidth: 0 }}><div style=${{ fontWeight: 600, fontSize: "14px" }}>${SHORT[k]}</div><div class="row-sub">${dayLabel(v.latest_date)}</div></div>
          <div class="num" style=${{ fontWeight: 700, fontSize: "16px", whiteSpace: "nowrap" }}>${value}</div>
          <div style=${{ width: "64px", textAlign: "right" }}>${chip}</div>
        </div>
        ${v.baseline && html`<div style=${{ opacity: stale ? .45 : 1, padding: "0 2px 0 39px" }}>${bar}</div>`}
      </button>${help}</div>`;
      return html`<div key=${k}><button class="row" onClick=${() => nav("metric/" + k)}>
        <${Badge} name=${m.icon} color=${m.color} size=${30}/>
        <div style=${{ width: "150px", flex: "none" }}>
          <div style=${{ fontWeight: 600, fontSize: "14px" }}>${SHORT[k]}</div>
          <div class="row-sub">${dayLabel(v.latest_date)}</div>
        </div>
        <div class="num" style=${{ width: "120px", flex: "none", fontWeight: 700, fontSize: "16px", whiteSpace: "nowrap" }}>${value}</div>
        <div style=${{ flex: 1, minWidth: "50px", opacity: stale ? .45 : 1 }}>${bar}</div>
        <div style=${{ width: "72px", flex: "none", textAlign: "right" }}>${chip}</div>
      </button>${help}</div>`;
    })}
    ${past.length > 0 && html`<div class="pad dim" style=${{ paddingTop: "10px", fontSize: "12.5px", borderTop: "1px solid var(--outline)" }}>
      ${"History only, not measured lately: "}${past.map((k, i) => html`<span key=${k}>${i ? " · " : ""}<button class="linkish" style=${{ color: "var(--primary-ink)", fontSize: "inherit", fontWeight: 600 }} onClick=${() => nav("metric/" + k)}
        title=${`Last reading ${dayLabel(sr[k].latest_date)}, from Apple Health`}>${SHORT[k]}</button>
        <${MetricHelp} metric=${k} label=${SHORT[k]} compact=${true}/></span>`)}</div>`}
  </div>`;
}

function WorkoutCard({ w, onOpen, i = 0, note }) {
  const c = typeColor(w.type);
  const pace = w.distance_m && w.duration_s && ["running", "walking", "hiking"].includes(w.type) ? w.duration_s / (w.distance_m / 1000) : null;
  return html`<div class="card tap rise" ...${press(() => onOpen(w.id), `${pretty(w.type)}, ${dayLabel(w.start, true)}`)}
                   style=${{ animationDelay: `${i * 40}ms`, padding: "12px", display: "flex", gap: "13px", alignItems: "center" }}>
    <${RouteThumb} thumb=${w.route?.thumb} color=${c} size=${68} quality=${w.route?.quality}/>
    <div style=${{ flex: 1, minWidth: 0 }}>
      <div style=${{ display: "flex", alignItems: "center", gap: "7px" }}>
        <span style=${{ color: c }}><${Icon} name=${typeIcon(w.type)} size=${17} stroke=${2.2}/></span>
        <span style=${{ fontWeight: 650 }}>${pretty(w.type)}</span>
        ${w.duplicate_of ? html`<span class="chip">duplicate</span>` : ""}
      </div>
      <div class="muted" style=${{ fontSize: "12.5px" }}>${`${dayLabel(w.start)} · ${timeOf(w.start)}`}</div>
      <div class="num" style=${{ display: "flex", gap: "14px", marginTop: "5px", fontSize: "13.5px", fontWeight: 600, alignItems: "center", flexWrap: "wrap" }}>
        ${w.distance_m ? html`<span>${kmOrMiles(w.distance_m, 2)}</span>` : ""}
        <span>${dur(w.duration_s)}</span>
        ${pace ? html`<span>${paceText(pace)}</span>` : w.calories ? html`<span>${nf(w.calories)} <span class="dim">kcal</span></span>` : ""}
        ${w.avg_hr ? html`<span style=${{ color: "var(--red-ink)", display: "inline-flex", alignItems: "center", gap: "3px" }}><${Icon} name="heart" size=${13} stroke=${2.4}/>${Math.round(w.avg_hr)}</span>` : ""}
      </div>
      ${note && html`<div style=${{ fontSize: "12.5px", marginTop: "5px", color: "var(--teal-ink)", fontWeight: 600 }}>${note}</div>`}
    </div>
    <span style=${{ color: "var(--dim)" }}><${Icon} name="chevR" size=${18}/></span>
  </div>`;
}

/* After a workout: the most recent one, judged against your similar sessions. */
function LatestWorkout({ w, nav }) {
  const { data } = useFetch(`/api/workout?id=${w.id}`);
  const sim = data?.similar;
  const note = sim?.count >= 3 ? `Faster than ${sim.faster_than} of your last ${sim.count} similar ${pretty(w.type).toLowerCase()} sessions` : null;
  return html`<${WorkoutCard} w=${w} onOpen=${id => nav("workout/" + id)} note=${note}/><${MetricKey} items=${WORKOUT_CARD_METRICS}/>`;
}

/* ------------------------------------------------------------- today */
// A saved order may come from an older version: drop unknown cards, append new ones.
function todayOrder(prefs) {
  const known = TODAY_SECTIONS.map(x => x[0]);
  const saved = (prefs.today?.order || []).filter(k => known.includes(k));
  return [...saved, ...known.filter(k => !saved.includes(k))];
}
const TODAY_SECTIONS = [["goals", "Daily goals"], ["body", "Body check"], ["latest", "Latest workout"], ["recent", "Recent workouts"]];

function Today({ state, nav, prefs, onImport, running, openCustomise }) {
  const s = state.summary || {};
  const pending = (state.imports || []).filter(f => !f.imported);
  if (!s.exists) return html`<div class="page">
    <div class="hello">${hello()}</div><h1 class="page-title">Today</h1>
    <div class="card pad" style=${{ textAlign: "center", padding: "52px 20px", marginTop: "20px" }}>
      <${Badge} name="watch" color="var(--cyan)" size=${56}/>
      <div class="display" style=${{ fontSize: "22px", fontWeight: 700, margin: "14px 0 4px" }}>Let's bring your data in</div>
      <div class="muted" style=${{ maxWidth: "420px", margin: "0 auto 16px" }}>Add a Garmin key and press Sync, or drop an Apple Health export into the data folder.</div>
      <button class="btn primary" onClick=${() => nav("sources")}>Set up sources</button>
    </div></div>`;
  const recent = s.recent || [];
  const latest = recent[0] && (Date.now() - new Date(recent[0].start.replace(" ", "T"))) < 3 * 864e5 ? recent[0] : null;
  const order = todayOrder(prefs).filter(k => !(prefs.today?.hidden || []).includes(k));
  const blocks = {
    goals: html`<${Goals} s=${s} nav=${nav}/>`,
    body: html`<${BodyCheck} s=${s} nav=${nav}/>`,
    latest: latest && html`<${Section} title="Your latest workout"><${LatestWorkout} w=${latest} nav=${nav}/><//>`,
    recent: recent.length > 0 && html`<${Section} title="Recent workouts" action="All workouts" onAction=${() => nav("workouts")}>
      <div class="grid gauto gw">${recent.slice(latest ? 1 : 0, latest ? 4 : 3).map((w, i) => html`<${WorkoutCard} key=${w.id} w=${w} i=${i} onOpen=${id => nav("workout/" + id)}/>`)}</div><//>`,
  };
  const rows = order.filter(k => blocks[k]);
  return html`<div class="page">
    <div style=${{ display: "flex", alignItems: "flex-end", gap: "12px" }}>
      <div style=${{ flex: 1 }}><div class="hello">${hello()}</div><h1 class="page-title">Today</h1></div>
      <button class="btn outline sm" onClick=${() => nav("day/" + new Date().toLocaleDateString("en-CA"))} style=${{ marginBottom: "4px" }}>
        <${Icon} name="calendar" size=${14}/>Hour by hour</button>
      <button class="btn outline sm" onClick=${() => openCustomise("today")} style=${{ marginBottom: "4px" }}>
        <${Icon} name="grid" size=${14}/>Customise</button>
    </div>
    <div class="page-sub">${`${new Date().toLocaleDateString(undefined, { weekday: "long", day: "numeric", month: "long" })} · synced ${ago(s.last_sync)}`}</div>
    ${pending.length > 0 && html`<div class="note info rise" style=${{ display: "flex", gap: "12px", alignItems: "center", marginBottom: "14px", flexWrap: "wrap" }}>
      <${Badge} name="watch" color="var(--cyan)" size=${32}/>
      <div style=${{ flex: 1, minWidth: "200px" }}><b>New Apple Health export found.</b>${` ${pending[0].name} · ${pending[0].mb} MB. Older data never overwrites newer.`}</div>
      <button class="btn primary sm" disabled=${running} onClick=${() => onImport(pending[0].name)}>Import</button></div>`}
    ${rows.map((k, i) => html`<div key=${k} style=${{ marginTop: i && !["latest", "recent"].includes(k) ? "14px" : 0 }}>${blocks[k]}</div>`)}
  </div>`;
}

/* ------------------------------------------------------------ trends */
function MetricTile({ k, s, onOpen, i = 0 }) {
  const m = metaOf(k), narrow = innerWidth < 430, stale = s.stale_days > 2;
  return html`<div class="card rise"><div class="pad tap" ...${press(() => onOpen(k), `${s.label}: open details`)}
                   style=${{ animationDelay: `${40 + i * 35}ms`, padding: "14px 16px 10px" }}>
    <div style=${{ display: "flex", alignItems: "center", gap: "7px", marginBottom: "8px", color: m.ink }}>
      <${Icon} name=${m.icon} size=${16} stroke=${2.2}/>
      <span style=${{ fontWeight: 650, fontSize: "13.5px", flex: 1, minWidth: 0, whiteSpace: "nowrap", overflow: "hidden", textOverflow: "ellipsis" }}>${SHORT[k] || s.label}</span>
      <${SourceChip} src=${s.latest_source}/>
    </div>
    <div style=${{ whiteSpace: "nowrap" }}><span class="big" style=${{ fontSize: narrow ? "23px" : "27px" }}>
      <${CountUp} value=${s.latest} format=${v => fmtVal(k, v, s.unit)}/></span><span class="unit">${unitOf(k, s.latest, s.unit)}</span></div>
    <div style=${{ fontSize: "12px", marginTop: "2px", color: stale ? "var(--watch)" : "var(--muted)", fontWeight: stale ? 600 : 400 }}>
      ${`${dayLabel(s.latest_date)}${stale ? ` · ${s.stale_days}d old` : ""}`}</div>
    <div style=${{ margin: "8px -2px 0" }}><${Sparkline} points=${s.points.slice(-30)} color=${m.color} height=${34}/></div>
    <div style=${{ minHeight: "18px" }}><${Delta} cur=${s.week_avg} prev=${s.prev_week_avg} lowerBetter=${s.lower_better}/></div>
  </div><div class="metric-info-inset"><${MetricHelp} metric=${k} label=${s.label} compact=${true}/></div></div>`;
}

function Highlight({ h, nav, i }) {
  const m = metaOf(h.metric), c = h.favourable ? "var(--good)" : "var(--watch)";
  const max = Math.max(h.recent, h.prior) || 1;
  return html`<div class="card rise"><div class="pad tap" ...${press(() => nav("metric/" + h.metric), `${h.label} trend`)} style=${{ animationDelay: `${i * 50}ms` }}>
    <div style=${{ display: "flex", alignItems: "center", gap: "8px", color: m.ink }}>
      <${Icon} name=${m.icon} size=${16} stroke=${2.2}/><span style=${{ fontWeight: 650, fontSize: "13.5px" }}>${SHORT[h.metric] || h.label}</span></div>
    <div style=${{ display: "flex", alignItems: "baseline", gap: "8px", margin: "8px 0 10px" }}>
      <span class="big" style=${{ fontSize: "30px", color: c, display: "inline-flex", alignItems: "center", gap: "4px" }}>
        <${Icon} name=${h.pct > 0 ? "up" : "down"} size=${22} stroke=${2.6}/>${`${Math.abs(h.pct).toFixed(0)}%`}</span>
      <span class="muted" style=${{ fontSize: "12.5px" }}>${h.favourable ? "trending well" : "worth a look"}</span>
    </div>
    ${[["Last 30 days", h.recent, m.color], ["90 days before", h.prior, "var(--surface-3)"]].map(([lbl, v, col]) => html`
      <div key=${lbl} style=${{ marginTop: "6px" }}>
        <div style=${{ display: "flex", justifyContent: "space-between", fontSize: "12px" }} class="muted"><span>${lbl}</span>
          <span class="num" style=${{ color: "var(--text)", fontWeight: 650 }}>${show(h.metric, v, { unit: h.unit })}</span></div>
        <div style=${{ height: "7px", borderRadius: "4px", background: "var(--surface-2)", marginTop: "4px", overflow: "hidden" }}>
          <div style=${{ height: "100%", width: `${(v / max) * 100}%`, background: col, borderRadius: "4px", transition: "width .9s var(--ease)" }}></div></div>
      </div>`)}
  </div><div class="metric-info-inset"><${MetricHelp} metric=${h.metric} label=${h.label} compact=${true}
    method="Compares the most recent 30 days with the preceding 90 days."/></div></div>`;
}

/* Weekly volume as time or effort. Distance is on each sport's own page, because
   adding running and cycling kilometres together doesn't mean anything. Effort is Edwards' training load:
   minutes in each heart-rate zone x the zone number, so intensity counts. */
const VOLUME_KEY = "baseline.volume";
const VOLUME = {
  time:     { label: "Time",     unit: "hours",          v: w => w.seconds / 3600, fmt: v => nf(v, 1) + " h", color: "var(--c-blue)" },
  effort:   { label: "Effort",   unit: "training load",  v: w => w.effort || 0,    fmt: v => nf(v),          color: "var(--c-red)" },
};
function WeeklyVolume({ t, nav }) {
  const [mode, setModeRaw] = useState(() => { try { return VOLUME[localStorage.getItem(VOLUME_KEY)] ? localStorage.getItem(VOLUME_KEY) : "time"; } catch { return "time"; } });
  const setMode = m => { setModeRaw(m); try { localStorage.setItem(VOLUME_KEY, m); } catch {} };
  const M = VOLUME[mode], weeks = t.weeks || [];
  const missing = weeks.reduce((a, w) => a + (w.no_hr || 0), 0), estimated = weeks.reduce((a, w) => a + (w.estimated || 0), 0);
  return html`<div>
    <div style=${{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: "10px", flexWrap: "wrap" }}>
      <span class="label">Weekly volume · 14 weeks</span>
      <div class="seg" role="radiogroup" aria-label="Measure weekly volume by">${Object.entries(VOLUME).map(([k, x]) => html`<button key=${k} role="radio"
          aria-checked=${mode === k} class=${mode === k ? "on" : ""} onClick=${() => setMode(k)} style=${{ padding: "5px 12px" }}>${x.label}</button>`)}</div>
    </div>
    <div class="dim" style=${{ fontSize: "12px", marginTop: "6px" }}>${`${M.unit} · dashed = average of finished weeks`}</div>
    <div style=${{ marginTop: "8px" }}><${Bars} key=${mode} data=${weeks} value=${M.v} label=${w => w.label}
       color=${M.color} fmt=${M.fmt} hint="Tap a week for details" unfinished=${true}
       detail=${w => html`<strong style=${{ color: "var(--text)" }}>${`Week of ${w.label}${w === weeks[weeks.length - 1] ? " (so far)" : ""}`}</strong>${` · ${dur(w.seconds)} · ${w.sessions} session${w.sessions === 1 ? "" : "s"} · ${kmOrMiles(w.meters)} · effort ${nf(w.effort || 0)}`
         + (mode === "effort" && (w.no_hr || w.estimated) ? ` (${[w.estimated && `${w.estimated} from average HR`, w.no_hr && `${w.no_hr} without heart rate`].filter(Boolean).join(", ")})` : "")}`}
       action=${w => w.sessions ? { label: "View workouts", onClick: () => nav(`workouts?${qs({ from: w.start, to: w.end })}`) } : null}/></div>
    ${mode === "effort" && html`<div class="dim" style=${{ fontSize: "11.5px", marginTop: "8px", lineHeight: 1.45 }}>
      ${`Effort = minutes in each heart-rate zone (50, 60, 70, 80 and 90 % of your maximum) × the zone number (Edwards' training load), so an easy hour scores about 60–120 and a hard one 240–300.`}
      ${(missing || estimated) ? ` ${[estimated && `${estimated} session${estimated === 1 ? "" : "s"} used average heart rate`, missing && `${missing} had no heart rate and add nothing`].filter(Boolean).join("; ")}.` : ""}</div>`}
    <${MetricKey} items=${[["workout_time", "Weekly workout time"], ["workout_distance", "Weekly workout distance"],
      ["effort", "Weekly effort"], ["count", "Workout count"]]}/>
  </div>`;
}

function Trends({ state, nav, prefs, openCustomise, arg }) {
  const T = window.Training, sports = state.summary?.sports || [];
  const saved = T.savedTab(), ok = k => k === "overview" || k === "health" || sports.includes(k);
  const tab = T.TABS[arg] ? arg : !arg && ok(saved) ? saved : "overview";
  return html`<div class="page">
    <div style=${{ display: "flex", alignItems: "flex-end", gap: "12px" }}>
      <div style=${{ flex: 1 }}><div class="hello">Your review</div><h1 class="page-title">Trends</h1></div>
      <button class="btn outline sm" onClick=${() => nav("week")} style=${{ marginBottom: "4px" }}><${Icon} name="calendar" size=${14}/>Last week</button>
      ${tab === "health" && html`<button class="btn outline sm" onClick=${() => openCustomise("trends")} style=${{ marginBottom: "4px" }}><${Icon} name="grid" size=${14}/>Customise</button>`}
    </div>
    <${T.TrendTabs} tab=${tab} sports=${sports} nav=${nav}/>
    ${tab === "overview" ? html`<${TrendsOverview} state=${state} nav=${nav}/>`
      : tab === "health" ? html`<${TrendsHealth} state=${state} nav=${nav} prefs=${prefs}/>`
      : html`<${T.SportPage} key=${tab} sport=${tab} nav=${nav}/>`}
  </div>`;
}

/* Whole days and your body. None of this can be split between sports. */
function TrendsHealth({ state, nav, prefs }) {
  const s = state.summary || {}, series = s.series || {}, hidden = prefs.trends?.hidden || [];
  const tiles = [...ACTIVITY, ...BODY].filter(k => series[k]?.count > 0 && !hidden.includes(k));
  return html`<div>
    <div class="page-sub">${`Your whole day and your body, so these can't be split by sport · ${nf(s.counts?.days)} days of history`}</div>
    <${Section} title="Highlights" sub="Your last 30 days against the 90 before them">
      ${(s.highlights || []).length > 0
        ? html`<div class="grid g3 stack">${s.highlights.slice(0, 6).map((h, i) => html`<${Highlight} key=${h.metric} h=${h} nav=${nav} i=${i}/>`)}</div>`
        : html`<div class="card pad dim" style=${{ fontSize: "13px" }}>No highlights right now. Each one needs 10 days in the last 30 and 30 in the 90 before, all from the same device (so a new device isn't mistaken for a change in you), and a change of at least 5 %.</div>`}<//>
    ${tiles.length > 0 && html`<${Section} title="Every metric" sub="30-day trend, latest reading and change against the week before">
      <div class="grid g4">${tiles.map((k, i) => html`<${MetricTile} key=${k} k=${k} s=${series[k]} i=${i} onOpen=${x => nav("metric/" + x)}/>`)}</div><//>`}
  </div>`;
}

function TrendsOverview({ state, nav }) {
  const s = state.summary || {}, t = s.training || {};
  const [heatDay, setHeatDay] = useState(null);
  const wk = t.this_week || {}, lw = t.last_week_so_far || {};      // the same days of both weeks
  const monday = mondayOf(new Date());
  return html`<div>
    <${window.Training.WeekBySport} nav=${nav}/>
    <${Section} title="Training" sub="Every sport together" action="All workouts" onAction=${() => nav("workouts")}>
      <div class="stats rise">
        ${[["Time", dur(wk.seconds), wk.seconds, lw.seconds, dur], ["Sessions", nf(wk.sessions), wk.sessions, lw.sessions, nf],
           ["Energy", wk.calories == null ? "—" : nf(wk.calories) + " kcal", wk.calories, wk.calories == null ? null : lw.calories, nf],
           ["Streak", (t.streak || 0) + (t.streak === 1 ? " day" : " days")]].map(([k, v, cur, prev, f]) => html`
          <div class="stat" key=${k} ...${press(() => nav(`workouts?${qs({ from: monday })}`), `${k} this week: view workouts`)}>
            <div class="k">${k} · this week</div><div class="v">${v}</div>
            ${prev != null ? html`<div class="d" style=${{ color: (cur || 0) >= prev ? "var(--good)" : "var(--muted)", display: "flex", alignItems: "center", gap: "3px" }}>
              <${Icon} name=${(cur || 0) >= prev ? "up" : "down"} size=${11} stroke=${2.6}/>${`${f(prev)} by now last week`}</div>` : ""}
          </div>`)}
      </div>
      <div class="grid g2 stack" style=${{ marginTop: "12px", gridTemplateColumns: "minmax(0,1.6fr) minmax(0,1fr)" }}>
        <div class="card pad rise"><${WeeklyVolume} t=${t} nav=${nav}/></div>
        <div class="card pad rise" style=${{ animationDelay: "60ms" }}>
          <div style=${{ display: "flex", justifyContent: "space-between" }}><span class="label">Mix · last 90 days</span><span class="dim" style=${{ fontSize: "12px" }}>tap a sport</span></div>
          ${(t.mix_90 || []).length ? html`<div style=${{ display: "flex", gap: "16px", alignItems: "center", marginTop: "12px", flexWrap: "wrap" }}>
            <${Donut} size=${118} parts=${t.mix_90.map(m => ({ value: m.seconds, color: typeColor(m.type), label: pretty(m.type), type: m.type }))}
              onSelect=${p => nav(`workouts?${qs({ type: p.type, days: 90 })}`)}
              center=${html`<div><div class="num" style=${{ fontWeight: 800, fontSize: "19px" }}>${nf(t.mix_90.reduce((a, m) => a + m.sessions, 0))}</div><div class="dim" style=${{ fontSize: "10.5px" }}>sessions</div></div>`}/>
            <div style=${{ flex: 1, minWidth: "130px", display: "grid", gap: "2px" }}>
              ${t.mix_90.slice(0, 5).map(m => html`<div key=${m.type} class="pick" ...${press(() => nav(`workouts?${qs({ type: m.type, days: 90 })}`), `${pretty(m.type)} workouts`)}
                  style=${{ display: "flex", gap: "8px", alignItems: "center", fontSize: "13px", padding: "4px 6px", margin: "0 -6px" }}>
                <i style=${{ width: "10px", height: "10px", borderRadius: "3px", background: typeColor(m.type) }}></i>
                <span style=${{ flex: 1 }}>${pretty(m.type)}</span><span class="muted num">${`${nf(m.seconds / 3600, 1)}h`}</span></div>`)}
            </div></div>` : html`<div class="muted" style=${{ marginTop: "12px", fontSize: "13.5px" }}>No workouts in the last 90 days.</div>`}
        </div>
      </div>
    <//>

    <${Section} title="Training load" sub="Every sport together, and each one's share">
      <${window.Views.LoadChart} nav=${nav}/><//>

    <${Section} title="Consistency" sub="Every sport">
      <div class="card pad rise"><${Heat} perDay=${t.per_day || {}} sel=${heatDay} onSelect=${setHeatDay} nav=${nav}/></div><//>
  </div>`;
}

function Heat({ perDay, sel, onSelect, nav }) {
  const end = new Date(); end.setHours(12, 0, 0, 0);
  end.setDate(end.getDate() + (6 - ((end.getDay() + 6) % 7)));
  const days = [];
  for (let i = 52 * 7 + 6; i >= 0; i--) { const d = new Date(end); d.setDate(d.getDate() - i); days.push(d); }
  const hi = Math.max(1, ...Object.values(perDay).map(v => v.seconds));
  const today = new Date(), active = Object.keys(perDay).length, rec = sel ? perDay[sel] : null;
  return html`<div>
    <div style=${{ display: "flex", justifyContent: "space-between", marginBottom: "10px" }}>
      <span class="label">53 weeks</span><span class="dim" style=${{ fontSize: "12px" }}>${`${active} active days · tap a day`}</span></div>
    <div style=${{ overflowX: "auto" }}><div class="heat" style=${{ minWidth: "640px" }}>
      ${days.map((d, i) => {
        const key = isoDay(d), r = perDay[key];
        const future = d > today, a = r ? .3 + .7 * Math.min(1, r.seconds / hi) : 0;
        return html`<i key=${key} class=${future ? "" : "hit" + (sel === key ? " on" : "")}
          ...${future ? {} : r ? press(() => onSelect(sel === key ? null : key), `${key}: ${dur(r.seconds)}`) : { onClick: () => onSelect(sel === key ? null : key) }}
          style=${{ background: future ? "transparent" : r ? `color-mix(in srgb, var(--c-green) ${Math.round(a * 100)}%, var(--surface-3))` : undefined,
                    animationDelay: `${Math.floor(i / 7) * 8}ms`, transition: "transform .12s" }}></i>`;
      })}
    </div></div>
    <${Readout} hint="Each square is a day; brighter means more training"
      action=${sel ? { label: "Open day", onClick: () => nav("day/" + sel) } : null}>
      ${sel && html`<strong style=${{ color: "var(--text)" }}>${fmtDay(sel)}</strong>${rec ? ` · ${dur(rec.seconds)} · ${rec.sessions} session${rec.sessions === 1 ? "" : "s"}${rec.meters ? ` · ${kmOrMiles(rec.meters)}` : ""}` : " · rest day"}`}
    <//>
  </div>`;
}

/* ---------------------------------------------------------- workouts */
const RANGES = [["30", "1M"], ["90", "3M"], ["365", "1Y"], ["0", "All"]];

function Workouts({ nav, query = {} }) {
  const [type, setType] = useState(query.type || "all");
  const [days, setDays] = useState(query.days || "0");
  const [span, setSpan] = useState(query.from ? { from: query.from, to: query.to || "" } : null);
  const [dupes, setDupes] = useState(false);
  const { data, loading } = useFetch(`/api/workouts?${qs({ type, days: span ? 0 : days, dupes: dupes ? 1 : 0, from: span?.from, to: span?.to })}`);
  const t = data?.totals;
  const groups = useMemo(() => {
    const g = [];
    for (const w of data?.items || []) {
      const key = (w.start || "").slice(0, 7);
      if (!g.length || g[g.length - 1].key !== key) g.push({ key, items: [] });
      g[g.length - 1].items.push(w);
    }
    return g;
  }, [data]);
  const spanLabel = span ? (span.to && span.to !== span.from ? `${fmtDay(span.from)} – ${fmtDay(span.to)}` : span.to ? fmtDay(span.from) : `Since ${fmtDay(span.from)}`) : null;
  return html`<div class="page">
    <div class="hello">After your session</div><h1 class="page-title">Workouts</h1>
    <div class="page-sub">${t ? `${nf(t.sessions)} sessions · ${dur(t.seconds)} · ${nf(t.mapped)} with maps` : "Loading…"}</div>
    <div style=${{ display: "flex", gap: "10px", alignItems: "center", flexWrap: "wrap", marginBottom: "10px" }}>
      ${span ? html`<button class="filter on" onClick=${() => setSpan(null)}><${Icon} name="calendar" size=${14}/>${spanLabel}<${Icon} name="x" size=${13}/></button>`
        : html`<div class="seg">${RANGES.map(([v, l]) => html`<button key=${v} class=${days === v ? "on" : ""} onClick=${() => setDays(v)}>${days === v ? html`<${Icon} name="check" size=${13} stroke=${2.6}/>` : ""}${l}</button>`)}</div>`}
    </div>
    <div class="scroller">
      <button class=${"filter" + (type === "all" ? " on" : "")} onClick=${() => setType("all")}>All</button>
      ${(data?.types || []).map(x => html`<button key=${x.type} class=${"filter" + (type === x.type ? " on" : "")} onClick=${() => setType(x.type)}>
        <span style=${{ color: typeColor(x.type) }}><${Icon} name=${typeIcon(x.type)} size=${15}/></span>${`${pretty(x.type)} ${x.n}`}</button>`)}
    </div>
    ${t && html`<div class="stats rise" style=${{ marginTop: "10px" }}>
      ${[["Time", dur(t.seconds)], ["Distance", kmOrMiles(t.meters)], ["Energy", nf(t.calories) + " kcal"],
         ["Average", dur(t.avg_seconds)], ["Longest", dur(t.longest_seconds)], ["Furthest", kmOrMiles(t.furthest_meters, 2)]]
        .map(([k, v]) => html`<div class="stat" key=${k}><div class="k">${k}</div><div class="v">${v}</div></div>`)}
    </div>`}
    ${data?.duplicates_hidden > 0 && html`<div class="note info" style=${{ marginTop: "12px", display: "flex", gap: "10px", alignItems: "center", flexWrap: "wrap" }}>
      <div style=${{ flex: 1, minWidth: "200px" }}><b>${`${data.duplicates_hidden} duplicate recordings hidden.`}</b>${" The same session logged by two apps counts once; the watch's own recording is kept."}</div>
      <button class="btn ghost sm" onClick=${() => setDupes(!dupes)}>${dupes ? "Hide them" : "Show them"}</button></div>`}
    ${loading && !data ? html`<div class="grid gauto gw" style=${{ marginTop: "16px" }}>${[0, 1, 2, 3].map(i => html`<${Skel} key=${i} h=${92}/>`)}</div>`
      : groups.map(g => html`<div key=${g.key}>
          <div class="section"><h2 style=${{ fontSize: "17px" }}>${new Date(g.key + "-15").toLocaleDateString(undefined, { month: "long", year: "numeric" })}</h2>
            <span class="dim" style=${{ fontSize: "13px" }}>${g.items.length}</span></div>
          <div class="grid gauto gw">${g.items.map((w, i) => html`<${WorkoutCard} key=${w.id} w=${w} i=${Math.min(i, 8)} onOpen=${id => nav("workout/" + id)}/>`)}</div>
        </div>`)}
    ${data?.items?.length > 0 && html`<${MetricKey} items=${WORKOUT_CARD_METRICS}/>`}
    ${data && !data.items?.length && html`<div class="card pad muted" style=${{ marginTop: "16px", textAlign: "center" }}>No workouts in this range.</div>`}
  </div>`;
}

/* ------------------------------------------------------------ workout
   Modelled on what runners use most on Strava's activity page — headline
   stats, splits, best efforts with medals, zones, stacked analysis charts and
   matched runs — then pushed further: every chart, effort and split is tied
   to the map, nothing is behind a paywall, and every recorded value is listed
   (and downloadable) so you can draw your own conclusions. */
const deviceOf = w => {
  const n = w.source_name || "";
  return /apple\s*watch/i.test(n) ? "Apple Watch" : /iphone/i.test(n) ? "iPhone" : n || (w.source === "garmin" ? "Garmin" : "Apple Health");
};
const hms = s => {
  if (s == null) return "—";
  const t = Math.round(s), h = Math.floor(t / 3600), m = Math.floor(t % 3600 / 60), x = t % 60;
  return h ? `${h}:${String(m).padStart(2, "0")}:${String(x).padStart(2, "0")}` : `${m}:${String(x).padStart(2, "0")}`;
};
const SPORT_NOUN = { running: "run", trail_running: "trail run", walking: "walk", hiking: "hike", cycling: "ride",
                     swimming: "swim", strength_training: "strength session" };
const sessions = t => (SPORT_NOUN[t] || pretty(t).toLowerCase() + " session") + "s";
const ordinal = n => n + (["th", "st", "nd", "rd"][(n % 100 - 20) % 10] || ["th", "st", "nd", "rd"][n % 100] || "th");
const MEDAL = { 1: ["PR", "var(--amber)", "#3A2A00"], 2: ["2nd", "var(--ash)", "#1E2523"], 3: ["3rd", "var(--tangerine)", "#fff"] };

function Medal({ rank, of }) {
  const m = MEDAL[rank];
  if (!m) return html`<span class="dim num" style=${{ fontSize: "12px", fontWeight: 650, whiteSpace: "nowrap" }}>${`${ordinal(rank)} of ${of}`}</span>`;
  return html`<span class="num" title=${rank === 1 ? "Your fastest ever" : `${ordinal(rank)} fastest of ${of}`}
    style=${{ display: "inline-grid", placeItems: "center", minWidth: "34px", height: "22px", padding: "0 7px", borderRadius: "11px",
              background: m[1], color: m[2], fontSize: "11.5px", fontWeight: 800 }}>${m[0]}</span>`;
}

const WORKOUT_CARD_METRICS = [["workout_distance", "Distance"], ["workout_time", "Duration"], ["pace", "Pace"],
  ["active_energy", "Active energy", { category: "health" }], ["heart_rate", "Average heart rate"]];
const WORKOUT_LABELS = {
  "Distance": "workout_distance", "GPS distance": "workout_distance", "Time": "workout_time", "Duration": "workout_time",
  "Moving time": "moving_time", "Elapsed time": "elapsed_time", "Rest": "rest_time", "Pace": "pace",
  "Average pace": "pace", "Swimming pace": "pace", "Best km": "pace", "Grade-adjusted pace": "grade_pace",
  "Speed": "speed", "Average speed": "speed", "Energy": "active_energy", "Active energy": "active_energy",
  "Avg HR": "heart_rate", "Avg heart rate": "heart_rate", "Average heart rate": "heart_rate",
  "Max heart rate": "heart_rate", "Maximum heart rate": "heart_rate", "Average HR": "heart_rate", "Peak HR": "heart_rate",
  "Avg cadence": "cadence", "Average cadence": "cadence", "Avg power": "power", "Average power": "power",
  "Weighted power": "weighted_power", "Mechanical work": "work", "Elevation gain": "climb", "Climb": "climb",
  "Elevation loss": "climb", "Descent": "climb", "Avg stride": "stride", "Average stride": "stride",
  "Average ground contact": "contact", "Average vertical oscillation": "oscillation", "Effort": "effort",
  "Pool": "pool", "Temperature": "temperature", "Points": "gps_points", "Share of matched distance": "zone_share",
  "Metres per beat": "metres_per_beat", "Power per bpm": "watts_per_bpm", "Running efficiency": "running_efficiency",
  "Aerobic decoupling": "aerobic_decoupling",
};
const SENSOR_METRICS = { pace: "pace", hr: "heart_rate", cadence: "cadence", power: "power", stride: "stride",
  gct: "contact", vosc: "oscillation", ele: "elevation" };

function WorkoutHelp({ label, field, unit, source, kind }) {
  const key = WORKOUT_LABELS[label];
  return html`<${MetricHelp} category=${key === "active_energy" ? "health" : "measures"} metric=${key} field=${field}
    label=${label} source=${source} unit=${unit} kind=${kind} compact=${true}/>`;
}

const SENSOR_CHARTS = [
  ["hr", "Heart rate", "var(--c-red)", v => Math.round(v) + " bpm"],
  ["cadence", "Cadence", "var(--c-lightblue)", v => Math.round(v) + " spm"],
  ["power", "Power", "var(--c-blue)", v => Math.round(v) + " W"],
  ["stride", "Stride length", "var(--c-lightblue)", v => nf(v, 2) + " m"],
  ["gct", "Ground contact", "var(--c-lightblue)", v => Math.round(v) + " ms"],
  ["vosc", "Vertical oscillation", "var(--c-lightblue)", v => nf(v, 1) + " cm"],
  ["ele", "Elevation", "var(--c-green)", v => nf(v) + " m"],
];

/* One stacked chart; the cursor (a distance in km) is shared by every chart
   and the map, so hovering anywhere shows the same moment everywhere. */
function StreamChart({ data, field, color, fmt, invert, label, xKey, cursor, onCursor, onPick, avg: avgOverride, height = 120 }) {
  const [box, W] = useWidth();
  const pts = useMemo(() => (data || []).filter(p => p[field] != null && p[xKey] != null), [data, field, xKey]);
  if (pts.length < 2) return null;
  const H = height, L = W < 500 ? 46 : 52, R = 8, T = 10, B = 20;
  const vals = pts.map(p => p[field]);
  let lo = Math.min(...vals), hi = Math.max(...vals);
  if (field === "pace" || field === "cadence") { const s = [...vals].sort((a, b) => a - b); lo = s[Math.floor(s.length * .03)]; hi = s[Math.floor(s.length * .97)]; }
  if (lo === hi) { lo -= 1; hi += 1; }
  const x0 = pts[0][xKey], x1 = pts[pts.length - 1][xKey] || 1;
  const x = v => L + ((v - x0) / ((x1 - x0) || 1)) * (W - L - R);
  const y = v => { let t = (Math.max(lo, Math.min(hi, v)) - lo) / (hi - lo); if (invert) t = 1 - t; return H - B - t * (H - T - B); };
  const line = pts.map((p, i) => `${i ? "L" : "M"}${x(p[xKey]).toFixed(1)},${y(p[field]).toFixed(1)}`).join("");
  const id = "sg" + field;
  const avg = avgOverride ?? vals.reduce((a, b) => a + b, 0) / vals.length;
  const near = e => {
    const r = e.currentTarget.getBoundingClientRect();
    const v = x0 + Math.max(0, ((e.clientX - r.left) / r.width * W - L) / (W - L - R)) * (x1 - x0);
    return pts.reduce((b, p) => Math.abs(p[xKey] - v) < Math.abs(b[xKey] - v) ? p : b, pts[0]);
  };
  const at = cursor != null ? pts.reduce((b, p) => Math.abs(p.d - cursor) < Math.abs(b.d - cursor) ? p : b, pts[0]) : null;
  const xLabel = v => xKey === "t" ? hms(v) : `${nf(v, 1)} km`;
  return html`<div class="card pad rise" style=${{ padding: "12px 14px 8px" }}>
    <div style=${{ display: "flex", justifyContent: "space-between", alignItems: "baseline", gap: "8px" }}>
      <span class="label" style=${{ color }}>${label}</span>
      <span class="muted num" style=${{ fontSize: "12.5px" }}>${at ? html`<b style=${{ color: "var(--text)" }}>${fmt(at[field])}</b>` : `avg ${fmt(avg)}`}</span></div>
    <div ref=${box}><svg class="chart hit" viewBox=${`0 0 ${W} ${H}`} style=${{ height: H + "px", marginTop: "4px", touchAction: "pan-y" }}
        role="img" aria-label=${`${label} over ${xKey === "t" ? "time" : "distance"}`}
        onPointerMove=${e => onCursor(near(e).d)} onPointerLeave=${() => onCursor(null)}
        onClick=${e => onPick(near(e).d)}>
      <defs><linearGradient id=${id} x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color=${color} stop-opacity=".28"/><stop offset="1" stop-color=${color} stop-opacity="0"/></linearGradient></defs>
      ${[lo + (hi - lo) * .15, hi - (hi - lo) * .15].map((v, i) => html`<g key=${i}>
        <line x1=${L} x2=${W - R} y1=${y(v)} y2=${y(v)} stroke="var(--outline)"/>
        <text x=${L - 7} y=${y(v) + 4} text-anchor="end" font-size="11" fill="var(--dim)">${fmt(v).replace(/\s*(\/km|bpm|spm|m|W|ms|cm)$/, "")}</text></g>`)}
      <line x1=${L} x2=${W - R} y1=${y(avg)} y2=${y(avg)} stroke=${color} stroke-dasharray="4 4" stroke-opacity=".55"/>
      <path d=${`${line}L${x(x1)},${H - B}L${L},${H - B}Z`} fill=${`url(#${id})`}/>
      <path class="draw" pathLength="1" d=${line} fill="none" stroke=${color} stroke-width="1.8" stroke-linejoin="round"/>
      ${at && html`<g style=${{ pointerEvents: "none" }}><line x1=${x(at[xKey])} x2=${x(at[xKey])} y1=${T} y2=${H - B} stroke="var(--text)" stroke-opacity=".35"/>
        <circle cx=${x(at[xKey])} cy=${y(at[field])} r="4.5" fill=${color} stroke="var(--surface)" stroke-width="2"/></g>`}
      <text x=${L} y=${H - 4} font-size="11" fill="var(--dim)">${xLabel(x0)}</text>
      <text x=${W - R} y=${H - 4} text-anchor="end" font-size="11" fill="var(--dim)">${xLabel(x1)}</text>
    </svg></div>
    <${MetricHelp} category="measures" metric=${SENSOR_METRICS[field]} label=${label}/>
  </div>`;
}

/* Matched runs: pace of your similar sessions over time, this one highlighted. */
function Matched({ w, nav }) {
  const sim = w.similar;
  const [box, W] = useWidth();
  if (!sim || sim.count < 3) return null;
  const pts = [...sim.items.map(i => ({ ...i, me: false })), { id: w.id, start: w.start, pace: sim.pace, me: true }]
    .map(p => ({ ...p, ts: new Date(p.start.replace(" ", "T")).getTime() })).sort((a, b) => a.ts - b.ts);
  const H = 120, L = 44, R = 10, T = 12, B = 20;
  const lo = Math.min(...pts.map(p => p.pace)), hi = Math.max(...pts.map(p => p.pace));
  const t0 = pts[0].ts, t1 = pts[pts.length - 1].ts;
  const x = t => L + ((t - t0) / ((t1 - t0) || 1)) * (W - L - R);
  const y = p => T + ((p - lo) / ((hi - lo) || 1)) * (H - T - B);   // faster sits higher
  const better = sim.pace < sim.avg_pace;
  return html`<div class="card pad rise">
    <span class="label">Matched runs</span>
    <div class="display" style=${{ fontSize: "18px", fontWeight: 600, margin: "6px 0 2px", lineHeight: 1.35 }}>
      ${"Faster than "}<b style=${{ color: "var(--c-green-ink)" }}>${`${sim.faster_than} of ${sim.count}`}</b>${` similar ${sessions(w.type)} (${sim.range_km[0]}–${sim.range_km[1]} km).`}</div>
    <div class="muted" style=${{ fontSize: "12.5px" }}>${`Your average there is ${clock(sim.avg_pace)}/km — this one was ${clock(Math.abs(sim.pace - sim.avg_pace))} ${better ? "quicker" : "slower"} per km.`}</div>
    <div ref=${box} style=${{ marginTop: "8px" }}><svg viewBox=${`0 0 ${W} ${H}`} style=${{ width: "100%", height: H + "px", display: "block" }}>
      <line x1=${L} x2=${W - R} y1=${y(sim.avg_pace)} y2=${y(sim.avg_pace)} stroke="var(--outline-2)" stroke-dasharray="4 4"/>
      <text x=${L - 6} y=${y(lo) + 4} text-anchor="end" font-size="11" fill="var(--dim)">${clock(lo)}</text>
      <text x=${L - 6} y=${y(hi) + 4} text-anchor="end" font-size="11" fill="var(--dim)">${clock(hi)}</text>
      <path d=${pts.map((p, i) => `${i ? "L" : "M"}${x(p.ts).toFixed(1)},${y(p.pace).toFixed(1)}`).join("")} fill="none" stroke="var(--c-blue)" stroke-opacity=".35" stroke-width="1.5"/>
      ${pts.map(p => html`<circle key=${p.id} cx=${x(p.ts)} cy=${y(p.pace)} r=${p.me ? 7 : 5} fill=${p.me ? "var(--c-blue)" : "var(--surface)"}
          stroke=${p.me ? "var(--surface)" : "var(--c-blue)"} stroke-width=${p.me ? 3 : 2} style=${{ cursor: p.me ? "default" : "pointer" }}
          onClick=${() => !p.me && nav("workout/" + p.id)}><title>${`${dayLabel(p.start, true)} · ${clock(p.pace)}/km`}</title></circle>`)}
      <text x=${L} y=${H - 4} font-size="11" fill="var(--dim)">${dayLabel(pts[0].start, true)}</text>
      <text x=${W - R} y=${H - 4} text-anchor="end" font-size="11" fill="var(--dim)">${dayLabel(pts[pts.length - 1].start, true)}</text>
    </svg></div>
    <div class="dim" style=${{ fontSize: "11.5px" }}>Faster is higher · dashed line is your average · tap a dot to open that run</div>
    <${MetricHelp} category="measures" metric="pace" label="Matched run pace"
      method="Compares this run with the pace of your recorded runs in a similar distance band."/>
  </div>`;
}

const ZONE_COLOR = ["var(--ash)", "var(--c-lightblue)", "var(--c-blue)", "var(--c-green)",
                    "color-mix(in srgb, var(--c-red) 62%, var(--surface))", "var(--c-red)", "var(--c-red)"];

function zoneRange({ zone, from, to }) {
  if (from != null && to != null) return `${nf(from)}–${nf(to)} bpm`;
  if (from != null) return zone === 6 ? `Above ${nf(from)} bpm` : `${nf(from)} bpm and up`;
  return to != null ? `Below ${nf(to)} bpm` : null;
}

function ZoneSamples({ samples: m, sport, type }) {
  const swim = sport === "swimming";
  const onFoot = sport === "running" || /walk|hik/.test(type || "");
  const cadenceUnit = sport === "cycling" ? "rpm" : onFoot ? "steps/min" : "per min";
  const readings = [
    ["Distance", m.distance_m, v => swim ? `${nf(v, 1)} m` : kmOrMiles(v, 2)],
    ["Share of matched distance", m.distance_share_pct, v => `${nf(v, 1)}%`],
    ["Average pace", (swim || onFoot) ? m.pace_s_per_km : null, v => swim ? formatTraining("pace_100", v / 10) : paceText(v)],
    ["Average speed", !swim && !onFoot ? m.speed_mps : null, v => formatTraining("speed", v)],
    ["Average HR", m.avg_hr, v => `${nf(v, 1)} bpm`],
    ["Peak HR", m.max_hr, v => `${nf(v)} bpm`],
    ["Average cadence", m.avg_cadence, v => `${nf(v, 1)} ${cadenceUnit}`],
    ["Average power", m.avg_power_w, v => `${nf(v, 1)} W`],
    ["Mechanical work", m.work_kj, v => `${nf(v, 1)} kJ`],
    ["Metres per beat", m.metres_per_beat, v => `${nf(v, 2)} m/beat`],
    ["Power per bpm", m.watts_per_bpm, v => `${nf(v, 2)} W/bpm`],
    ["Elevation gain", m.gain_m, v => formatTraining("climb", v)],
    ["Elevation loss", m.loss_m, v => formatTraining("climb", v)],
    ["Average stride", m.avg_stride_m, v => `${nf(v, 2)} m`],
    ["Average ground contact", m.avg_ground_contact_ms, v => `${nf(v, 1)} ms`],
    ["Average vertical oscillation", m.avg_vertical_oscillation_cm, v => `${nf(v, 1)} cm`],
  ].filter(([, value]) => Number.isFinite(value));
  const coverage = [m.sample_s != null && `${dur(m.sample_s)} of paired samples`,
                    m.distance_sample_s != null && `distance matched for ${dur(m.distance_sample_s)}`].filter(Boolean);
  return html`<div style=${{ padding: "10px 12px", background: "var(--surface-2)", borderRadius: "var(--r-md)", marginTop: "8px" }}>
    <dl style=${{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(105px, 1fr))", gap: "8px 12px", margin: 0 }}>
      ${readings.map(([label, value, format]) => html`<div key=${label}>
        <dt class="muted" style=${{ fontSize: "11.5px" }}>${label}</dt>
        <dd class="num" style=${{ margin: 0, fontWeight: 650, fontSize: "13px" }}>${format(value)}</dd><${WorkoutHelp} label=${label}/></div>`)}
    </dl>
    ${coverage.length > 0 && html`<div class="muted" style=${{ fontSize: "11.5px", marginTop: "6px" }}>${coverage.join(" · ")}</div>`}
  </div>`;
}

function WorkoutZones({ zones, sport, type }) {
  const sourceNote = zones.origin === "garmin_watch" ? "Time and BPM cut-offs saved with this workout."
    : zones.origin === "garmin_summary" ? "Garmin reported time per zone. Historical BPM cut-offs are unavailable."
    : "Time estimated from workout heart-rate samples using these zone cut-offs.";
  return html`<section class="card pad rise" aria-label="Workout heart-rate zones">
    <div style=${{ display: "flex", justifyContent: "space-between", alignItems: "baseline", flexWrap: "wrap", gap: "4px 8px" }}>
      <h2 class="label" style=${{ margin: 0 }}>Heart-rate zones</h2>
      <span class="muted num" style=${{ fontSize: "12.5px" }}>${`${hms(zones.total_s)} in shown zones`}</span>
    </div>
    <div class="muted" style=${{ fontSize: "12.5px", marginTop: "6px", lineHeight: 1.45 }}>
      <b>${[zones.source, zones.method].filter(Boolean).join(" · ")}</b>${". "}${sourceNote}
    </div>
    ${zones.sample_basis && html`<div class="muted" style=${{ fontSize: "12.5px", marginTop: "8px", lineHeight: 1.45 }}>
      <b>Cross-engineered metrics</b>${` use ${zones.sample_basis} matched to heart rate. Sample coverage can differ from time in each zone.`}
    </div>`}
    <${MetricKey} items=${[["zones", "Time in heart-rate zones"], ["zone_share", "Share of measured zone time"],
      ["coverage", "Paired sample coverage"]]}/>
    <ul style=${{ display: "grid", gap: "14px", padding: 0, margin: "14px 0 0", listStyle: "none" }}>
      ${[...zones.zones].reverse().map(z => {
        const range = zoneRange(z);
        return html`<li key=${z.zone}>
          <div style=${{ display: "flex", justifyContent: "space-between", fontSize: "13px", gap: "8px", flexWrap: "wrap" }}>
            <span><b>${z.name}</b>${range && html`<span class="muted">${" · "}${range}</span>`}</span>
            <span class="num"><b>${hms(z.seconds)}</b><span class="muted">${` · ${z.pct}%`}</span></span>
          </div>
          <div aria-hidden="true" style=${{ height: "8px", borderRadius: "5px", background: "var(--surface-2)", marginTop: "5px", overflow: "hidden" }}>
            <div style=${{ height: "100%", width: `${z.pct}%`, background: ZONE_COLOR[z.zone], borderRadius: "5px", transition: "width .9s var(--ease)" }}></div>
          </div>
          ${z.cross_engineered && html`<${ZoneSamples} samples=${z.cross_engineered} sport=${sport} type=${type}/>`}
        </li>`;
      })}
    </ul>
  </section>`;
}

function download(name, text, type) {
  const url = URL.createObjectURL(new Blob([text], { type }));
  const a = Object.assign(document.createElement("a"), { href: url, download: name });
  document.body.appendChild(a); a.click(); a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

function Workout({ id, nav }) {
  const [version, setVersion] = useState(0);
  const { data: w } = useFetch(`/api/workout?id=${id}&v=${version}`);
  const [open, setOpen] = useState(false);
  const [span, setSpan] = useState(null);         // highlighted stretch: {from, to, label} in metres
  const [cursor, setCursor] = useState(null);     // hovered distance, km
  const [pin, setPin] = useState(null);           // tapped distance, km
  const [tab, setTab] = useState("splits");
  const [xKey, setXKey] = useState("d");
  const mapBox = useRef(null);
  const [box, W] = useWidth();
  // The measured box is the same <div class="page"> from the skeleton onward, so it is observed from the first render.
  if (!w) return html`<div class="page" ref=${box}><${Skel} h=${40} style=${{ margin: "18px 0", width: "50%" }}/><${Skel} h=${300}/></div>`;
  if (w.error) return html`<div class="page" ref=${box}><h1 class="page-title">Not found</h1></div>`;
  const r = w.route, q = w.route_quality, c = typeColor(w.type);
  const showMap = r && q?.kind !== "stationary";
  const splits = r?.splits || [];
  const sensors = r?.sensors || {};
  const full = splits.filter(s => !s.partial);
  const fastest = full.length ? Math.min(...full.map(s => s.pace)) : null, slowest = full.length ? Math.max(...full.map(s => s.pace)) : null;
  const pace = w.pace_s_per_km, elev = w.elev_gain ?? r?.gain_m, narrow = W < 560, stacked = innerWidth <= 1000;
  const efforts = w.best_efforts || [];
  const podium = efforts.filter(e => e.rank <= 3);
  const shown = cursor ?? pin;
  const marker = shown != null ? shown * 1000 : null;
  const focusMap = () => { if (showMap && mapBox.current && innerWidth <= 1000) mapBox.current.scrollIntoView({ behavior: "smooth", block: "center" }); };
  const highlightSpan = next => { setSpan(next); setPin(null); if (next) focusMap(); };
  const pick = d => setPin(pin != null && Math.abs(pin - d) < 1e-9 ? null : d);

  const hero = w.distance_m
    ? [["Distance", ...kmOrMiles(w.distance_m, 2).split(" ")], [pace ? "Pace" : "Speed", ...(pace ? paceText(pace).split(" ")
        : unitsNow() === "imperial" ? [nf(w.distance_m / w.duration_s * 3600 / MILE, 1), "mph"] : [nf(w.distance_m / w.duration_s * 3.6, 1), "km/h"])],
       [w.moving_s && !narrow ? "Moving time" : "Time", hms(w.moving_s || w.duration_s), ""]]
    : [["Time", hms(w.duration_s), ""], ["Energy", w.calories ? nf(w.calories) : "—", "kcal"], ["Avg HR", w.avg_hr ? Math.round(w.avg_hr) : "—", "bpm"]];
  const more = [
    ["Elapsed time", hms(w.elapsed_s || r?.elapsed_s || w.duration_s)], r?.gap_pace && ["Grade-adjusted pace", paceText(r.gap_pace)],
    elev != null && ["Elevation gain", nf(elev) + " m"], w.calories && ["Active energy", nf(w.calories) + " kcal"],
    w.avg_hr && ["Avg heart rate", Math.round(w.avg_hr) + " bpm"], w.max_hr && ["Max heart rate", Math.round(w.max_hr) + " bpm"],
    sensors.cadence && ["Avg cadence", Math.round(sensors.cadence.avg) + (/cycl|bik|ride|bmx|mtb/.test(w.type) ? " rpm" : " spm")], sensors.power && ["Avg power", Math.round(sensors.power.avg) + " W"],
    w.effort?.points != null && ["Effort", `${nf(w.effort.points)}${w.effort.how === "average" ? " (estimate)" : ""}`],
    !sensors.power && w.analysis?.power && ["Avg power", Math.round(w.analysis.power.avg) + " W"],
    w.analysis?.power?.weighted && ["Weighted power", Math.round(w.analysis.power.weighted) + " W"],
    w.analysis?.swim && ["Pool", `${w.analysis.swim.pool.group} · ${w.analysis.swim.lengths} lengths`],
    w.analysis?.swim && ["Swimming pace", `${clock(w.analysis.swim.pace_100)} /100 ${w.analysis.swim.pool.unit}`],
    w.analysis?.swim?.rest_s > 0 && ["Rest", hms(w.analysis.swim.rest_s)],
    sensors.stride && ["Avg stride", nf(sensors.stride.avg, 2) + " m"], fastest && ["Best km", clock(fastest) + " /km"],
    q?.distance_off && ["GPS distance", `${nf(r.distance_m / 1000, 2)} km: more than 2 % off your watch, so best efforts may be off too`],
    w.efficiency && ["Running efficiency", nf(w.efficiency.ef, 2)],
    w.efficiency?.decoupling != null && ["Aerobic decoupling", `${w.efficiency.decoupling > 0 ? "+" : ""}${w.efficiency.decoupling} %`],
    w.temp_c != null && ["Temperature", nf(w.temp_c, 0) + " °C"],
  ].filter(Boolean);
  const tabs = [["splits", "Splits", splits.length], ["efforts", "Best efforts", efforts.length], ["zones", "Zones", w.zones],
                ["analysis", "Analysis", r?.series], ["data", "All data", true]].filter(t => t[2]);
  const active = tabs.find(t => t[0] === tab) ? tab : tabs[0][0];
  const sample = shown != null && r?.series ? r.series.reduce((b, p) => Math.abs(p.d - shown) < Math.abs(b.d - shown) ? p : b, r.series[0]) : null;

  const csv = () => {
    const keys = ["d", "t", "pace", "hr", "ele", ...Object.keys(sensors)];
    const head = { d: "distance_km", t: "elapsed_s", pace: "pace_s_per_km", hr: "heart_rate_bpm", ele: "elevation_m",
                   cadence: "cadence_spm", power: "power_w", stride: "stride_m", gct: "ground_contact_ms", vosc: "vertical_oscillation_cm" };
    download(`workout-${w.id}-samples.csv`, [keys.map(k => head[k] || k).join(","), ...(r.series || []).map(p => keys.map(k => p[k] ?? "").join(","))].join("\n"), "text/csv");
  };
  const json = () => download(`workout-${w.id}.json`, JSON.stringify(w, null, 2), "application/json");

  return html`<div class="page" ref=${box}>
    <div style=${{ display: "flex", alignItems: "center", gap: "14px", marginTop: "16px" }}>
      <${Badge} name=${typeIcon(w.type)} color=${c} size=${48}/>
      <div style=${{ minWidth: 0 }}><h1 class="page-title" style=${{ margin: 0, fontSize: "28px" }}>${w.title || pretty(w.type)}</h1>
        <div class="muted" style=${{ fontSize: "14px" }}>${`${dayLabel(w.start, true)} · ${timeOf(w.start)} · ${deviceOf(w)}`}</div></div>
    </div>
    ${(podium.length > 0 || w.similar?.count >= 3) && html`<div class="scroller" style=${{ marginTop: "12px" }}>
      ${podium.map(e => html`<button key=${e.name} class="filter" onClick=${() => { setTab("efforts"); highlightSpan({ from: e.start_m, to: e.end_m, label: e.name }); }}>
        <${Medal} rank=${e.rank}/>${e.rank === 1 ? `Fastest ${e.name} ever · ${hms(e.seconds)}` : `${ordinal(e.rank)} fastest ${e.name} · ${hms(e.seconds)}`}</button>`)}
    </div>`}

    <div class="card rise" style=${{ marginTop: "14px", display: "grid", gridTemplateColumns: narrow ? "1fr 1fr 1fr" : "repeat(3, minmax(0, 1fr)) minmax(0, 2.2fr)" }}>
      ${hero.map(([k, v, u], i) => html`<div key=${k} style=${{ padding: narrow ? "14px 12px" : "18px 20px", borderRight: "1px solid var(--outline)" }}>
        <div class="label">${k}</div>
        <div style=${{ marginTop: "4px", whiteSpace: "nowrap" }}><span class="big" style=${{ fontSize: narrow ? "24px" : "34px" }}>${v}</span><span class="unit">${u}</span></div><${WorkoutHelp} label=${k}/></div>`)}
      <div style=${{ gridColumn: narrow ? "1 / -1" : "auto", padding: narrow ? "12px" : "14px 18px", borderTop: narrow ? "1px solid var(--outline)" : 0,
                     display: "grid", gridTemplateColumns: "repeat(auto-fill, minmax(128px, 1fr))", gap: "8px 14px", alignContent: "center" }}>
        ${more.map(([k, v]) => html`<div key=${k}><div class="muted" style=${{ fontSize: "11.5px", fontWeight: 600 }}>${k}</div>
          <div class="num" style=${{ fontWeight: 700, fontSize: "15px" }}>${v}</div><${WorkoutHelp} label=${k}/></div>`)}
      </div>
    </div>

    <div class="wk-split" style=${{ marginTop: "14px" }}>
      <div class="sticky">
        <div ref=${mapBox}>${showMap ? html`<div class="card rise">
            <${RouteMap} route=${r} height=${innerWidth < 760 ? 280 : 380} onOpen=${() => setOpen(true)} highlight=${span} marker=${marker}/>
            <div class="muted" style=${{ display: "flex", alignItems: "center", gap: "8px", padding: "10px 14px", fontSize: "12px", flexWrap: "wrap", minHeight: "42px" }}>
              ${span ? html`<span style=${{ color: "var(--c-blue-ink)", fontWeight: 650 }}>${span.label}</span><button class="btn ghost sm" onClick=${() => setSpan(null)}>Show whole route</button>`
                : sample ? html`<span class="num" style=${{ color: "var(--text)", fontWeight: 650 }}>${[`${nf(sample.d, 2)} km`, sample.t != null && hms(sample.t), sample.pace && `${clock(sample.pace)}/km`,
                    sample.hr && `${Math.round(sample.hr)} bpm`, sample.cadence && `${Math.round(sample.cadence)} spm`, sample.power && `${Math.round(sample.power)} W`].filter(Boolean).join(" · ")}</span>`
                : html`Slower<span class="legend-bar"></span>Faster`}
              <span style=${{ flex: 1 }}></span>${`GPS ${nf(r.distance_m / 1000, 2)} km${w.route_borrowed ? " · from the duplicate recording" : ""}`}
            </div></div>`
          : html`<div class="card pad" style=${{ textAlign: "center", padding: "26px" }}>
              <div style=${{ color: "var(--dim)" }}><${Icon} name=${q?.kind === "stationary" ? "home" : "map"} size=${32} stroke=${1.7}/></div>
              <div class="muted" style=${{ marginTop: "6px", fontSize: "14px" }}>${q?.kind === "stationary" ? q.note : "No GPS route was recorded for this workout."}</div></div>`}</div>
        ${q?.kind === "partial" && html`<div class="note" style=${{ marginTop: "10px" }}>${q.note}</div>`}
        <${window.Training.EffortMark} key=${w.id} w=${w} onSaved=${() => setVersion(v => v + 1)}/>
        ${(w.effort?.flag || w.effort?.choice) && html`<div class="note" style=${{ marginTop: "10px" }}>
          <b>${w.effort.included ? "Counted in your training" : "Left out of your training totals and load"}</b>
          <${window.Views.CountChoice} s=${w.effort} onSaved=${() => setVersion(v => v + 1)}/></div>`}
        ${!stacked && html`<div style=${{ marginTop: "12px" }}><${Matched} w=${w} nav=${nav}/></div>`}
      </div>

      <div>
        <div class="tabs" role="tablist">${tabs.map(([k, l]) => html`<button key=${k} role="tab" aria-selected=${active === k} class=${active === k ? "on" : ""} onClick=${() => setTab(k)}>${l}</button>`)}</div>

        ${active === "splits" && html`<div class="card rise"><table><thead><tr><th>KM</th><th>Pace</th>${!narrow && html`<th style=${{ width: "30%" }}></th>`}
            <th class="r" title="Grade-adjusted pace: what this km would have been on the flat">GAP</th><th class="r">Elev</th><th class="r">HR</th>
            ${sensors.cadence && html`<th class="r">Cad</th>`}${sensors.power && html`<th class="r">Pwr</th>`}</tr></thead>
          <tbody>${splits.map(s => {
            const f = fastest && slowest && slowest > fastest ? (slowest - s.pace) / (slowest - fastest) : .5;
            const on = span?.label === `Km ${s.km}`;
            return html`<tr key=${s.km} class=${"hit" + (on ? " on" : "")} ...${press(() => highlightSpan(on ? null : { from: (s.km - 1) * 1000, to: (s.km - 1) * 1000 + s.metres, label: `Km ${s.km}` }), `Kilometre ${s.km}: show on map`)}>
              <td style=${{ fontWeight: 650 }}>${s.partial ? nf(s.metres / 1000, 2) : s.km}</td>
              <td class="num" style=${{ fontWeight: 650 }}>${clock(s.pace)}</td>
              ${!narrow && html`<td><div style=${{ height: "8px", borderRadius: "4px", background: "var(--surface-3)" }}>
                <div style=${{ height: "100%", borderRadius: "4px", width: `${30 + 70 * Math.max(0, Math.min(1, f))}%`,
                               background: on ? "var(--c-blue)" : s.pace === fastest ? "var(--c-green)" : s.pace === slowest ? "var(--c-red)" : "var(--c-lightblue)", transition: "width .8s var(--ease)" }}></div></div></td>`}
              <td class="r muted num">${s.gap ? clock(s.gap) : "—"}</td>
              <td class="r muted">${s.elev == null ? "—" : Math.round(s.elev) === 0 ? "0" : (s.elev > 0 ? "+" : "") + nf(s.elev)}</td>
              <td class="r" style=${{ color: "var(--c-red-ink)" }}>${s.hr || "—"}</td>
              ${sensors.cadence && html`<td class="r muted num">${s.cadence ? Math.round(s.cadence) : "—"}</td>`}
              ${sensors.power && html`<td class="r muted num">${s.power ? Math.round(s.power) : "—"}</td>`}</tr>`;
          })}</tbody></table>
          <${MetricKey} items=${[["workout_distance", "Split distance"], ["pace", "Split pace"], ["grade_pace", "Grade-adjusted pace"],
            ["climb", "Elevation change"], ["heart_rate", "Split heart rate"], ...sensors.cadence ? [["cadence", "Cadence"]] : [],
            ...sensors.power ? [["power", "Power"]] : []]}/>
          <div class="dim" style=${{ fontSize: "11.5px", padding: "10px 14px" }}>Tap a kilometre to outline it on the map. GAP adjusts each km for its slope (Minetti 2002), so hilly kms compare fairly with flat ones.</div></div>`}

        ${active === "efforts" && html`<div class="card rise">
          ${efforts.map(e => {
            const on = span?.label === e.name;
            return html`<div key=${e.name} class=${"row hit" + (on ? " on" : "")} ...${press(() => highlightSpan(on ? null : { from: e.start_m, to: e.end_m, label: e.name }), `${e.name}: show on map`)}
                style=${{ background: on ? "color-mix(in srgb, var(--c-blue) 10%, transparent)" : undefined }}>
              <div style=${{ width: "70px", flex: "none" }}><${Medal} rank=${e.rank} of=${e.of}/></div>
              <div class="row-main"><div style=${{ fontWeight: 650 }}>${e.name}</div>
                <div class="row-sub">${e.rank === 1 ? `Your fastest of ${e.of}` : e.record ? `Your best ${hms(e.record.seconds)} · ${dayLabel(e.record.start, true)}` : ""}</div></div>
              <div style=${{ textAlign: "right" }}><div class="num" style=${{ fontWeight: 700 }}>${hms(e.seconds)}</div>
                <div class="row-sub num">${`${clock(e.pace)}/km`}</div></div>
            </div>`;
          })}
          <${MetricKey} items=${[["pace", "Best effort time and pace"], ["count", "Ranked efforts"]]}/>
          <div class="dim" style=${{ fontSize: "11.5px", padding: "10px 18px 14px" }}>${`Fastest stretch of each distance inside this run, by elapsed time like a race clock, ranked against your other ${sessions(w.type)} with GPS. Tap one to see where it was.`}</div></div>`}

        ${active === "zones" && w.zones && html`<${WorkoutZones} zones=${w.zones} sport=${w.sport || window.H.sportOf(w.type)} type=${w.type}/>`}

        ${active === "analysis" && r?.series && html`<div>
          <div style=${{ display: "flex", alignItems: "center", gap: "10px", marginBottom: "10px", flexWrap: "wrap" }}>
            <div class="seg">${[["d", "Distance"], ["t", "Time"]].map(([k, l]) => html`<button key=${k} class=${xKey === k ? "on" : ""} onClick=${() => setXKey(k)}>${l}</button>`)}</div>
            <span class="dim" style=${{ fontSize: "12px" }}>Hover or drag across any chart — the map follows. Tap to pin.</span>
            ${pin != null && html`<button class="btn ghost sm" onClick=${() => setPin(null)}>Clear pin</button>`}
          </div>
          <div class="grid" style=${{ gap: "10px" }}>
            <${StreamChart} data=${r.series} field="pace" color="var(--c-blue)" label="Pace" invert=${true} fmt=${v => clock(v) + " /km"}
              xKey=${xKey} cursor=${shown} onCursor=${setCursor} onPick=${pick} avg=${pace || (r.moving_s && r.distance_m ? r.moving_s / (r.distance_m / 1000) : null)}/>
            ${SENSOR_CHARTS.map(([f, l, col, fmt]) => html`<${StreamChart} key=${f} data=${r.series} field=${f} color=${col} label=${l} fmt=${fmt}
              xKey=${xKey} cursor=${shown} onCursor=${setCursor} onPick=${pick}/>`)}
          </div></div>`}

        ${active === "data" && html`<div>
          <div class="card rise">
            <div class="pad" style=${{ paddingBottom: "6px", display: "flex", alignItems: "center", gap: "8px", flexWrap: "wrap" }}>
              <span class="label" style=${{ flex: 1 }}>What this workout recorded</span>
              ${r?.series && html`<button class="btn outline sm" onClick=${csv}>Samples (CSV)</button>`}
              <button class="btn outline sm" onClick=${json}>Everything (JSON)</button></div>
            ${(w.collected || []).map(sx => html`<div class="row" key=${sx.key}>
              <span style=${{ color: sx.recorded ? "var(--c-green)" : "var(--dim)", display: "grid" }}><${Icon} name=${sx.recorded ? "check" : "x"} size=${16} stroke=${2.6}/></span>
              <div class="row-main"><div style=${{ fontWeight: 600, color: sx.recorded ? "var(--text)" : "var(--muted)" }}>${sx.label}</div>
                <div class="row-sub">${!sx.recorded ? sx.note || "Not recorded" : [sx.samples && `${nf(sx.samples)} samples`, sx.coverage != null && `${sx.coverage}% of the run`, sx.note].filter(Boolean).join(" · ")}</div>
                <${MetricHelp} category="measures" metric=${SENSOR_METRICS[sx.key]} label=${sx.label} unit=${sx.unit} compact=${true}/></div>
              ${sx.avg != null && html`<div class="num muted" style=${{ fontSize: "12.5px", textAlign: "right" }}>${`avg ${nf(sx.avg, sx.avg < 10 ? 2 : 0)} · ${nf(sx.min, sx.min < 10 ? 2 : 0)}–${nf(sx.max, sx.max < 10 ? 2 : 0)} ${sx.unit || ""}`}</div>`}
            </div>`)}
          </div>
          ${Object.entries((w.record || []).reduce((g, x) => ((g[x.group] = g[x.group] || []).push(x), g), {})).map(([group, rows]) => html`<div key=${group}>
            <div class="section" style=${{ marginTop: "20px" }}><h2 style=${{ fontSize: "16px" }}>${group}</h2><span class="dim" style=${{ fontSize: "12px" }}>${rows.length}</span></div>
            <div class="card">${rows.map((x, i) => html`<div class="row" key=${i} style=${{ padding: "10px 16px" }}>
              <div class="row-main" style=${{ fontSize: "13.5px", minWidth: 0 }}>${x.label}
                <${WorkoutHelp} label=${x.label} field=${x.field} unit=${x.unit} kind=${x.kind} source=${x.group === "Garmin" ? "garmin" : undefined}/></div>
              <div style=${{ textAlign: "right" }}><div class="num" style=${{ fontSize: "13.5px", fontWeight: 600 }}>${x.value}</div>
                ${x.raw && html`<div class="dim num" style=${{ fontSize: "11px" }}>${`stored as ${x.raw}`}</div>`}</div></div>`)}</div></div>`)}
          ${(w.garmin_lists || []).map(t => html`<${window.Views.Table} key=${t.title} t=${t}/>`)}
          ${w.copies?.length > 0 && html`<div class="section" style=${{ marginTop: "20px" }}><h2 style=${{ fontSize: "16px" }}>Also recorded by</h2></div>
            <div class="card">${w.copies.map((cp, i) => html`<div class="row" key=${i}><div class="row-main">${cp.source_name}<div class="row-sub">hidden as a duplicate of this session</div></div><div class="muted num">${dur(cp.duration_s)}</div></div>`)}</div>`}
        </div>`}
        ${stacked && html`<div style=${{ marginTop: "14px" }}><${Matched} w=${w} nav=${nav}/></div>`}
      </div>
    </div>
    ${open && html`<${MapModal} route=${r} title=${w.title || pretty(w.type)} highlight=${span} marker=${marker}
                    subtitle=${`${nf(r.distance_m / 1000, 2)} km GPS · ${dur(w.duration_s)} · press Esc to close`} onClose=${() => setOpen(false)}/>`}
  </div>`;
}

/* ------------------------------------------------------------ metric */
/* Finer-grained views for a metric: its year as a calendar, when in the day
   and week it happens, and — for sleep — the timing of every night. */
function MetricExtras({ name, d, nav }) {
  const V = window.Views;
  const blocks = [];
  if (name === "hrv" && d.weekly) blocks.push(html`<${V.HrvWeekly} key="hw" weekly=${d.weekly}/>`);
  if (name === "sleep_seconds") blocks.push(html`<${V.SleepStages} key="ss"/>`, html`<${V.SleepTiming} key="st" nav=${nav}/>`);
  if (V.RHYTHM[name]) {
    blocks.push(html`<${V.CalendarHeat} key="cal" name=${name} nav=${nav}/>`);
    blocks.push(html`<${V.Rhythm} key="rh" name=${name} label="When in the day and week"/>`);
  }
  if (name === "resting_hr" || name === "walking_hr") blocks.push(html`<${V.Rhythm} key="hr" name="heart_rate" label="Heart rate through the day and week"/>`);
  if (!blocks.length) return null;
  return html`<div class="grid" style=${{ gap: "12px", marginTop: "12px" }}>${blocks}</div>`;
}

function Metric({ name, field, nav }) {
  const [days, setDays] = useState("90");
  const [zoom, setZoom] = useState(null);
  const [marks, setMarks] = useState(null);
  const [pin, setPin] = useState(null);
  const url = field ? `/api/metric?field=${encodeURIComponent(field)}&days=${days}` : `/api/metric?name=${name}&days=${days}`;
  const { data: d, loading } = useFetch(url);
  useEffect(() => { setZoom(null); setMarks(null); setPin(null); }, [url]);
  const key = name || "field", m = name ? metaOf(name) : metaOf(null);
  const fmt = v => `${fmtVal(key, v, d?.unit)}${unitOf(key, v, d?.unit) && key !== "sleep_seconds" ? " " + unitOf(key, v, d?.unit) : ""}`;
  const s = d?.stats;
  const points = d?.points ? (zoom ? d.points.filter(p => p.date.startsWith(zoom)) : d.points) : [];
  const monthName = mo => new Date(mo + "-15").toLocaleDateString(undefined, { month: "long", year: "numeric" });
  const WEEKDAY = ["Mondays", "Tuesdays", "Wednesdays", "Thursdays", "Fridays", "Saturdays", "Sundays"];
  return html`<div class="page">
    <div style=${{ display: "flex", alignItems: "center", gap: "14px", marginTop: "16px" }}>
      <${Badge} name=${m.icon} color=${m.color} size=${48}/>
      <div><h1 class="page-title" style=${{ margin: 0, fontSize: "28px" }}>${d?.label || (loading ? " " : name || field)}</h1>
        <div class="muted" style=${{ fontSize: "14px" }}>${d?.found === false ? "No data for this yet." : d?.found ? `${nf(d.total_days)} days recorded since ${dayLabel(d.first_date, true)}` : "Loading…"}</div></div>
    </div>
    ${d?.found && html`<div class="card pad rise" style=${{ marginTop: "16px" }}>
      <div style=${{ display: "flex", alignItems: "flex-end", gap: "14px", flexWrap: "wrap" }}>
        <div style=${{ flex: 1 }}>
          <div class="label">${`Latest · ${dayLabel(d.latest_date, true)}${d.so_far ? " so far" : ""}`}</div>
          <div style=${{ marginTop: "3px" }}><span class="big" style=${{ fontSize: "46px", color: m.ink }}><${CountUp} value=${d.latest} format=${v => fmtVal(key, v, d.unit)}/></span>
            <span class="unit" style=${{ fontSize: "18px" }}>${unitOf(key, d.latest, d.unit)}</span></div>
          ${d.stale_days > 2 && html`<div style=${{ color: "var(--watch)", fontSize: "13px", fontWeight: 650, marginTop: "2px" }}>${`Most recent reading is ${d.stale_days} days old`}</div>`}
        </div>
        ${d.baseline && html`<div><div class="label">Your usual</div><div class="num" style=${{ fontSize: "20px", fontWeight: 700 }}>${`${fmt(d.baseline.low)} – ${fmt(d.baseline.high)}`}</div>
          <div class="dim" style=${{ fontSize: "11.5px" }}>${`mean ± 1 SD of ${d.baseline.days} days before the latest`}</div></div>`}
        ${s && html`<div style=${{ textAlign: "right" }}><div class="label">${`Average · ${days === "0" ? "all time" : RANGES.find(r => r[0] === days)?.[1]}`}</div>
          <div class="num" style=${{ fontSize: "20px", fontWeight: 700 }}>${fmt(s.mean)}</div></div>`}
      </div>
      <div style=${{ display: "flex", gap: "8px", margin: "16px 0 6px", flexWrap: "wrap", alignItems: "center" }}>
        ${zoom ? html`<button class="filter on" onClick=${() => setZoom(null)}><${Icon} name="calendar" size=${14}/>${monthName(zoom)}<${Icon} name="x" size=${13}/></button>`
          : html`<div class="seg">${RANGES.map(([v, l]) => html`<button key=${v} class=${days === v ? "on" : ""} onClick=${() => setDays(v)}>${days === v ? html`<${Icon} name="check" size=${13} stroke=${2.6}/>` : ""}${l}</button>`)}</div>`}
        ${marks && html`<button class="filter on" onClick=${() => setMarks(null)}>${`Marked: ${marks.label}`}<${Icon} name="x" size=${13}/></button>`}
      </div>
      <${LineChart} points=${points} band=${d.has_band} color=${m.color} fmt=${v => fmtVal(key, v, d.unit)} loading=${loading} label=${d.label}
                    marks=${marks?.set} pinDate=${pin} onPick=${p => setPin(p ? p.date : null)} usual=${d.has_band || d.trend ? null : d.baseline}
                    refs=${d.refs} trend=${d.trend} flags=${d.flags} action=${p => ({ label: "Open day", onClick: () => nav("day/" + p.date) })}
                    hint=${d.trend ? `Line: ${d.trend.label} · dots: each reading` : d.flags?.length ? "Red rings: unusually high days" : undefined}/>
      ${(d.facts?.length > 0 || d.trend?.note || d.flags_note) && html`<div class="note info" style=${{ marginTop: "12px", fontSize: "13px", lineHeight: 1.5 }}>
        ${(d.facts || []).map((f, i) => html`<div key=${i}><b>${f}</b></div>`)}
        ${d.trend?.note && html`<div class="muted" style=${{ marginTop: d.facts?.length ? "4px" : 0 }}>${d.trend.note}</div>`}
        ${d.flags_note && html`<div class="muted" style=${{ marginTop: "4px" }}>${`${(d.flags || []).length} unusually high day${(d.flags || []).length === 1 ? "" : "s"} in this range. ${d.flags_note}`}</div>`}</div>`}
    </div>`}
    ${d && html`<div class="card pad" style=${{ marginTop: "12px" }}><${MetricHelp} metric=${name} field=${field}
      label=${d.label || field || name} unit=${d.unit} source=${d.latest_source}
      comparison=${d.baseline && `Usual range · ${fmt(d.baseline.low)} to ${fmt(d.baseline.high)}`}/></div>`}
    ${d?.found && name && html`<${MetricExtras} name=${name} d=${d} nav=${nav}/>`}
    ${field && window.Views.groupOf(field) && html`<button class="filter" style=${{ marginTop: "12px" }} onClick=${() => nav("group/" + window.Views.groupOf(field))}>
      ${`See all of ${window.Views.groupOf(field)[0].toUpperCase() + window.Views.groupOf(field).slice(1)}`}<${Icon} name="chevR" size=${13}/></button>`}
    ${s && html`<div class="section"><h2>Statistics</h2></div>
      <div class="stats">${[["Average", s.mean], ["Median", s.median], ["Lowest", s.min], ["Highest", s.max], ["25th pct", s.p25], ["75th pct", s.p75]]
        .map(([k, v]) => html`<div class="stat" key=${k}><div class="k">${k}</div><div class="v" style=${{ fontSize: "18px" }}>${fmt(v)}</div></div>`)}
        <div class="stat"><div class="k">Days shown</div><div class="v" style=${{ fontSize: "18px" }}>${nf(s.count)}</div></div>
        <div class="stat"><div class="k">Coverage</div><div class="v" style=${{ fontSize: "18px" }}>${`${d.coverage?.percent}%`}</div></div></div>
      <${MetricHelp} category="measures" metric="statistics" label="Statistics and coverage"/>`}
    ${d?.weekday && html`<div class="grid g2 stack" style=${{ marginTop: "12px" }}>
      <div class="card pad rise"><span class="label">By weekday</span><div style=${{ marginTop: "10px" }}><${Bars} data=${d.weekday} value=${x => x.mean} label=${x => x.day}
          color=${m.color} fmt=${fmt} highlightLast=${false} height=${110} hint="Tap a weekday to mark those days on the chart"
          detail=${x => html`<strong style=${{ color: "var(--text)" }}>${WEEKDAY[d.weekday.indexOf(x)]}</strong>${` · average ${fmt(x.mean)} over ${x.days} days`}`}
          onSelect=${(x, i) => setMarks(x == null ? null : { label: WEEKDAY[i], set: new Set(d.points.filter(p => (new Date(p.date + "T12:00").getDay() + 6) % 7 === i).map(p => p.date)) })}/></div></div>
      <div class="card pad rise"><span class="label">By month</span><div style=${{ marginTop: "10px" }}><${Bars} data=${(d.monthly || []).slice(-12)} value=${x => x.mean}
          label=${x => new Date(x.month + "-15").toLocaleDateString(undefined, { month: "narrow" })} color=${m.color} fmt=${fmt} height=${110} hint="Tap a month to zoom the chart"
          detail=${x => html`<strong style=${{ color: "var(--text)" }}>${monthName(x.month)}</strong>${` · average ${fmt(x.mean)} · ${x.days} days`}`}
          action=${x => ({ label: zoom === x.month ? "Show all" : "Zoom chart", onClick: () => setZoom(zoom === x.month ? null : x.month) })}/></div></div>
    </div>`}
    ${d?.histogram && html`<div class="card pad rise" style=${{ marginTop: "12px" }}><span class="label">Distribution</span>
      <div style=${{ marginTop: "10px" }}><${Bars} data=${d.histogram} value=${x => x.count} label=${x => fmtVal(key, x.from, d.unit)} color=${m.color}
        highlightLast=${false} height=${100} fmt=${v => nf(v) + " days"} hint="Tap a range to mark those days on the chart"
        detail=${x => html`<strong style=${{ color: "var(--text)" }}>${`${nf(x.count)} days`}</strong>${` between ${fmt(x.from)} and ${fmt(x.to)}`}`}
        onSelect=${x => setMarks(x == null ? null : { label: `${fmt(x.from)} – ${fmt(x.to)}`, set: new Set(d.points.filter(p => p.value >= x.from && p.value <= x.to).map(p => p.date)) })}/></div></div>`}
    ${d?.best && html`<div class="section"><div><h2>Records</h2><div class="sub">tap to find on the chart</div></div></div>
      <div class="card">${[["Highest", d.best, "up"], ["Lowest", d.worst, "down"]].map(([k, rec, ic]) => html`<button key=${k} class="row"
          onClick=${() => { setZoom(null); setPin(pin === rec.date ? null : rec.date); window.scrollTo({ top: 0, behavior: "smooth" }); }}>
        <span style=${{ color: ic === "up" ? "var(--good)" : "var(--muted)" }}><${Icon} name=${ic} size=${18}/></span>
        <div class="row-main">${k}<div class="row-sub">${dayLabel(rec.date, true)}</div></div><b class="num">${fmt(rec.value)}</b>
        <span style=${{ color: "var(--dim)" }}><${Icon} name="chevR" size=${15}/></span></button>`)}</div>`}
    ${d?.found && html`<div class="section"><h2>Where this comes from</h2></div>
      <div class="card">
        ${(d.by_source || []).map(x => html`<div class="row" key=${x.source}><span class=${"chip " + (x.source === "Garmin" ? "g" : "a")}>${x.source}</span>
          <div class="row-main"><div class="row-sub">${`${x.first} → ${x.last}`}</div></div><b class="num">${`${nf(x.days)} days`}</b></div>`)}
        ${(d.fields_used || []).map(x => html`<div class="row" key=${x.field + x.source}><div class="row-main"><code style=${{ fontFamily: "var(--mono)", fontSize: "12.5px" }}>${x.field}</code>
          <div class="row-sub">${`${x.source} field`}</div></div><span class="muted num">${`${nf(x.days)} days`}</span></div>`)}
        <div class="row"><div class="row-main">When both sources have a day<div class="row-sub">${d.combine === "max" ? "The larger reading wins — a partial day from one device is an undercount."
            : d.combine === "raw" ? "Shown exactly as recorded." : "Garmin's reading wins; Apple fills the days Garmin doesn't have."}</div></div></div>
      </div>`}
  </div>`;
}

/* -------------------------------------------------------------- data */
function Browse({ nav }) {
  const { data } = useFetch("/api/catalog");
  const [q, setQ] = useState("");
  const groups = (data?.groups || []).map(g => ({ ...g, fields: g.fields.filter(f => !q || (f.label + " " + f.field + " " + f.source).toLowerCase().includes(q.toLowerCase())) })).filter(g => g.fields.length);
  return html`<div class="page">
    <div class="hello">Everything recorded</div><h1 class="page-title">Data</h1>
    <div class="page-sub">${data ? `${data.total} measurements from Apple Health and Garmin` : "Loading…"}</div>
    <div style=${{ position: "relative" }}>
      <span style=${{ position: "absolute", left: "13px", top: "50%", transform: "translateY(-50%)", color: "var(--dim)" }}><${Icon} name="search" size=${17}/></span>
      <input class="search" placeholder="Search — walking speed, protein, VO2…" value=${q} onInput=${e => setQ(e.target.value)} aria-label="Search measurements"/>
    </div>
    <${window.Views.GroupLinks} nav=${nav}/>
    <div style=${{ marginTop: "14px" }}><${window.Views.Correlate}/></div>
    ${!data && html`<div style=${{ marginTop: "16px" }}><${Skel} h=${300}/></div>`}
    ${groups.map((g, gi) => html`<div key=${g.group}>
      <div class="section"><h2>${g.group}</h2><span class="dim" style=${{ fontSize: "13px" }}>${g.fields.length}</span></div>
      <div class="card rise" style=${{ animationDelay: `${gi * 40}ms` }}>${g.fields.slice(0, q ? 200 : 60).map(f => html`<div class="explained-row" key=${f.field + f.source}><button class="row"
          onClick=${() => nav("field/" + encodeURIComponent(f.field))}>
        <div class="row-main"><div style=${{ fontWeight: 550 }}>${f.label}</div>
          <div class="row-sub">${`${nf(f.days)} days · ${dayLabel(f.first, true)} → ${dayLabel(f.last, true)}${f.unit ? " · " + f.unit : ""}`}</div></div>
        <span class=${"chip " + (f.source === "Garmin" ? "g" : "a")}>${f.source === "Garmin" ? "Garmin" : "Apple"}</span>
        <span style=${{ color: "var(--dim)" }}><${Icon} name="chevR" size=${16}/></span></button>
        <div class="metric-info-inset"><${MetricHelp} field=${f.field} label=${f.label} unit=${f.unit} source=${f.source} compact=${true}/></div>
        </div>`)}</div></div>`)}
  </div>`;
}

/* ----------------------------------------------------------- sources */
function ExportDrop({ onUpload, running }) {
  const [over, setOver] = useState(false), [pct, setPct] = useState(null);
  const input = useRef(null);
  const send = async f => {
    if (!f || running || pct != null) return;
    if (!/\.(zip|xml)$/i.test(f.name)) { setOver(false); return alert("Choose the export.zip (or export.xml) from Apple Health."); }
    setPct(0); await onUpload(f, setPct); setPct(null);
  };
  return html`<div onDragOver=${e => { e.preventDefault(); setOver(true); }} onDragLeave=${() => setOver(false)}
      onDrop=${e => { e.preventDefault(); setOver(false); send(e.dataTransfer.files[0]); }}
      onClick=${() => pct == null && !running && input.current.click()} role="button" tabindex="0"
      onKeyDown=${e => (e.key === "Enter" || e.key === " ") && input.current.click()}
      aria-label="Add an Apple Health export"
      style=${{ marginTop: "12px", border: `1.5px dashed ${over ? "var(--primary)" : "var(--outline-strong, var(--outline))"}`, borderRadius: "12px",
                padding: "14px", textAlign: "center", cursor: running ? "not-allowed" : "pointer", fontSize: "13px",
                background: over ? "color-mix(in srgb, var(--primary) 8%, transparent)" : "transparent", transition: "background .15s, border-color .15s" }}>
    <input ref=${input} type="file" accept=".zip,.xml" style=${{ display: "none" }} onChange=${e => { send(e.target.files[0]); e.target.value = ""; }}/>
    ${pct != null ? html`<div><b>${pct < 1 ? `Uploading… ${Math.round(pct * 100)} %` : "Uploaded — importing"}</b>
        <div style=${{ height: "6px", borderRadius: "3px", background: "var(--surface-3)", marginTop: "8px", overflow: "hidden" }}>
          <div style=${{ height: "100%", width: `${pct * 100}%`, background: "var(--primary)", transition: "width .2s" }}></div></div></div>`
      : html`<div><b>Drop export.zip here</b><span class="muted"> or click to choose it</span></div>
        <div class="dim" style=${{ fontSize: "12px", marginTop: "4px" }}>iPhone → Health → your photo → Export All Health Data. It's backed up and imported straight away.</div>`}
  </div>`;
}

function AutoSync({ a, keyPresent, onSettings }) {
  if (!a || a.error) return null;
  const when = iso => { const d = new Date(iso), today = new Date();
    const day = d.toDateString() === today.toDateString() ? "today" : d.toDateString() === new Date(today.getTime() + 864e5).toDateString() ? "tomorrow" : d.toLocaleDateString(undefined, { weekday: "long" });
    return `${day} at ${d.toLocaleTimeString(undefined, { hour: "2-digit", minute: "2-digit" })}`; };
  const status = !keyPresent ? "Needs a Garmin key first." : !a.enabled ? "Off — Garmin only syncs when you press Sync."
    : a.status === "failed 3 times today" ? "Failed 3 times today; it'll try again tomorrow. See the sync log."
    : a.next ? `Next: ${when(a.next)}.` : "";
  const last = a.last_finished ? `Last automatic sync ${ago(a.last_finished)}${a.last_result && !a.last_result.ok ? ` — failed (exit code ${a.last_result.exit_code})` : ""}.` : "";
  return html`<div style=${{ marginTop: "14px", paddingTop: "12px", borderTop: "1px solid var(--outline)" }}>
    <div style=${{ display: "flex", alignItems: "center", gap: "10px", flexWrap: "wrap" }}>
      <div style=${{ flex: 1, minWidth: "160px" }}><div style=${{ fontWeight: 650, fontSize: "14px" }}>Sync automatically every day</div>
        <div class="muted" style=${{ fontSize: "12.5px", marginTop: "2px" }}>${status} ${last}</div></div>
      <div style=${{ display: "flex", alignItems: "center", gap: "10px", marginLeft: "auto" }}>
      <input type="time" value=${a.time || "06:30"} disabled=${!a.enabled} aria-label="Time of the daily sync"
        onChange=${e => e.target.value && onSettings({ auto_sync_time: e.target.value })}
        style=${{ font: "inherit", fontSize: "13px", padding: "5px 8px", borderRadius: "8px", border: "1px solid var(--outline)", background: "var(--surface)", color: "var(--text)" }}/>
      <button class=${"switch" + (a.enabled ? " on" : "")} aria-label="Sync automatically every day" aria-pressed=${a.enabled}
        onClick=${() => onSettings({ auto_sync: !a.enabled })}></button></div>
    </div>
    <div class="dim" style=${{ fontSize: "12px", marginTop: "6px" }}>Runs while this app is running. If the computer was asleep, it catches up when it wakes; a sync you ran in the 2 hours before counts.</div>
  </div>`;
}

/* Old workouts, worked out again with the current methods. Only when asked. */
function RedoWorkouts({ r, keyPresent, running }) {
  const [sure, setSure] = useState(false);
  const [reply, setReply] = useState(null);
  if (!r || (!r.garmin && !r.apple)) return null;
  const batch = Math.min(r.garmin, r.batch), download = Math.max(0, r.garmin - r.kept);
  const start = async () => { setSure(false); const d = await postJson("/api/redo-workouts", {}); setReply(d.ok ? "Started. Follow it in the sync log." : d.message); };
  return html`<div><div class="section"><h2>Older workouts</h2></div>
    <div class="card pad" style=${{ fontSize: "13.5px", lineHeight: 1.5 }}>
      ${r.garmin > 0 && html`<div>
        <b>${`${nf(r.garmin)} Garmin workout${r.garmin === 1 ? "" : "s"} can be updated`}</b>
        <div class="muted">${`This adds details such as heart rate for workouts without GPS, correct average power, and pool lengths. ${download ? `${nf(download)} need downloading again. ` : ""}It does up to ${r.batch} at a time, makes a backup first, and you can stop it and carry on later.`}</div>
        ${!sure ? html`<button class="btn sm outline" style=${{ marginTop: "10px" }} disabled=${running || !keyPresent} onClick=${() => setSure(true)}>${keyPresent ? `Update ${batch}…` : "Add your Garmin key first"}</button>`
          : html`<div style=${{ display: "flex", gap: "8px", flexWrap: "wrap", marginTop: "10px", alignItems: "center" }}>
            <span>${download ? "Download these from Garmin now?" : "Update these now?"}</span>
            <button class="btn sm primary" disabled=${running} onClick=${start}>${`Yes, update ${batch}`}</button><button class="btn sm ghost" onClick=${() => setSure(false)}>Cancel</button></div>`}
        ${reply && html`<div role="status" class="muted" style=${{ marginTop: "8px" }}>${reply}</div>`}</div>`}
      ${r.apple > 0 && html`<div style=${{ marginTop: r.garmin ? "14px" : 0 }}><b>${`${nf(r.apple)} Apple workout${r.apple === 1 ? "" : "s"} can be updated`}</b>
        <div class="muted">Import your Apple Health export again. Your data isn't duplicated, and your choices are kept.</div></div>`}
    </div></div>`;
}

/* Garmin data from before the days a sync covers. Only when asked. */
function OlderData({ keyPresent, running, trigger }) {
  const [start, setStart] = useState("");
  const [sure, setSure] = useState(false);
  const [reply, setReply] = useState(null);
  const mine = running && trigger === "older";
  // Asked again when a job ends, so it shows what's left. Opened during a job,
  // there's nothing to show yet except the Stop button.
  const { data, loading } = useFetch(running ? null : `/api/older${start ? `?start=${start}` : ""}`);
  const d = data || {}, todo = d.requests + d.workouts || 0;
  const time = m => m < 60 ? `${m} minute${m === 1 ? "" : "s"}` : `${nf(m / 60, 1)} hours`;
  const go = async () => { setSure(false); const r = await postJson("/api/older", { start: start || d.start }); setReply(r.ok ? "Started. Follow it in the sync log." : r.message); };
  return html`<div><div class="section"><h2>Older Garmin data</h2></div>
    <div class="card pad" style=${{ fontSize: "13.5px", lineHeight: 1.5 }}>
      <div class="muted">A sync covers up to the last 30 days. This gets everything before that, newest first, and checks days that were fetched too soon for late data. It makes a backup first, and you can stop it and carry on later. Syncs wait until it's finished or stopped.</div>
      <label style=${{ display: "flex", gap: "10px", alignItems: "center", flexWrap: "wrap", marginTop: "12px" }}><span>Back to</span>
        <input type="date" value=${start || d.start || ""} min=${d.oldest} max=${d.end} disabled=${running}
          onChange=${e => { setStart(e.target.value); setSure(false); setReply(null); }}
          style=${{ font: "inherit", fontSize: "13px", padding: "5px 8px", borderRadius: "8px", border: "1px solid var(--outline)", background: "var(--surface)", color: "var(--text)" }}/></label>
      ${!running && html`<div role="status" style=${{ marginTop: "10px" }}>${loading ? "Checking…" : d.error || (!todo ? "There's nothing left to get for those dates."
        : `About ${nf(d.requests)} request${d.requests === 1 ? "" : "s"}${d.workouts ? `, and ${nf(d.workouts)} workout${d.workouts === 1 ? "" : "s"} that still need${d.workouts === 1 ? "s" : ""} a file or details` : ""}. That's about ${time(d.minutes)}, plus time for any workouts it finds.`)}</div>`}
      ${todo > 0 && !loading && !mine && (!sure ? html`<button class="btn sm outline" style=${{ marginTop: "10px" }} disabled=${running || !keyPresent} onClick=${() => setSure(true)}>${keyPresent ? "Get older data…" : "Add your Garmin key first"}</button>`
        : html`<div style=${{ display: "flex", gap: "8px", flexWrap: "wrap", marginTop: "10px", alignItems: "center" }}>
          <span>Download this from Garmin now?</span>
          <button class="btn sm primary" disabled=${running} onClick=${go}>Yes, get it</button><button class="btn sm ghost" onClick=${() => setSure(false)}>Cancel</button></div>`)}
      ${mine ? html`<div style=${{ display: "flex", gap: "10px", flexWrap: "wrap", marginTop: "10px", alignItems: "center" }}><span role="status">Getting older data…</span><${StopButton}/></div>`
        : reply && html`<div role="status" class="muted" style=${{ marginTop: "8px" }}>${reply}</div>`}
    </div></div>`;
}

/* Only for Garmin jobs: they save as they go, so stopping one loses nothing. */
function StopButton() {
  const [asked, setAsked] = useState(false);
  return html`<button class="btn sm outline" disabled=${asked} onClick=${async () => { setAsked(true); const r = await postJson("/api/cancel", {}); if (!r.ok) setAsked(false); }}>${asked ? "Stopping…" : "Stop"}</button>`;
}

function Sources({ state, log, onUnits, onImport, onBackup, onUpload, onSettings, running, prefs, setPrefs, openCustomise }) {
  const bk = state.backups || { count: 0, latest: [] };
  const apple = (state.summary?.sources || []).find(y => y.source === "apple_health");
  const appleAge = apple ? Math.round((Date.now() - new Date(apple.last + "T12:00")) / 864e5) : null;
  const rate = state.rate || {}, s = state.summary || {};
  const theme = prefs.theme || "system";
  return html`<div class="page">
    <div class="hello">Setup</div><h1 class="page-title">Sources</h1>
    <div class="page-sub">Where your data comes from, and how this dashboard looks.</div>
    <div class="grid g2 stack">
      <div class="card pad">
        <div style=${{ display: "flex", alignItems: "center", gap: "12px" }}>
          <${Badge} name="watch" color="var(--cyan)" size=${38}/>
          <div style=${{ flex: 1 }}><div style=${{ fontWeight: 700 }}>Garmin Connect</div>
            <div class="muted" style=${{ fontSize: "13px" }}>${state.key_present ? `Connected · synced ${ago(s.last_sync)}` : "No API key yet"}</div></div>
          <i class=${"dot " + (running ? "busy" : state.key_present ? "ok" : "err")}></i>
        </div>
        ${!state.key_present && html`<div class="note" style=${{ marginTop: "12px" }}>Create a key at${" "}<a href="https://connect.garmin.com/app/settings/personalApiToken" target="_blank" rel="noopener">Garmin Connect</a>${", then put it in "}<code>.env</code>${" or "}<code>data/.config/garmin/connect-personal-api-key</code>.</div>`}
        <div style=${{ marginTop: "14px" }}>
          <div style=${{ display: "flex", justifyContent: "space-between", fontSize: "13px" }}><span class="muted">API budget this hour</span>
            <span class="num" style=${{ fontWeight: 650 }}>${`${nf(rate.used_this_hour || 0)} / ${nf(rate.per_hour || 0)}`}</span></div>
          <div style=${{ height: "8px", borderRadius: "4px", background: "var(--surface-3)", marginTop: "6px", overflow: "hidden" }}>
            <div style=${{ height: "100%", width: `${Math.min(100, (rate.used_this_hour || 0) / (rate.per_hour || 1) * 100)}%`, background: "var(--c-blue)", borderRadius: "4px" }}></div></div>
          <div class="dim" style=${{ fontSize: "12px", marginTop: "6px" }}>${`Paced at ${nf(rate.per_minute)}/min${rate.slowed_until ? " — slowed after Garmin asked us to back off" : ""}.`} ${(() => { const w = state.next_window; if (!w) return "";
            const f = iso => new Date(iso + "T12:00").toLocaleDateString(undefined, { day: "numeric", month: "short" });
            return w.start === w.end ? `Next sync fetches just ${f(w.start)}, ${w.why}.` : `Next sync fetches ${f(w.start)} – ${f(w.end)}, ${w.why}.`; })()}</div>
          <${MetricHelp} category="measures" metric="api_budget" label="Garmin API budget" compact=${true}/>
        </div>
        <${AutoSync} a=${state.auto_sync} keyPresent=${state.key_present} onSettings=${onSettings}/>
      </div>
      <div class="card pad">
        <div style=${{ display: "flex", alignItems: "center", gap: "12px" }}>
          <${Badge} name="heart" color="var(--orange)" size=${38}/>
          <div style=${{ flex: 1 }}><div style=${{ fontWeight: 700 }}>Apple Health</div>
            <div class="muted" style=${{ fontSize: "13px" }}>${apple ? `${nf(apple.days)} days · ${apple.first} → ${apple.last}` : "Not imported yet"}</div></div>
        </div>
        ${apple && html`<div class=${appleAge > 21 ? "note" : "dim"} style=${{ fontSize: "12.5px", marginTop: "10px" }}>${appleAge <= 1 ? "Apple data is up to date."
          : `Newest Apple data is ${appleAge} days old${appleAge > 21 ? " — export again from your iPhone to bring it up to date." : "."}`}</div>`}
        ${apple && html`<${MetricHelp} category="measures" metric="import_age" label="Apple Health import coverage" compact=${true}/>`}
        <${ExportDrop} onUpload=${onUpload} running=${running}/>
        ${(state.imports || []).map(f => html`<div class="row" key=${f.name} style=${{ padding: "12px 0 0", borderTop: 0 }}>
          <div class="row-main"><div style=${{ fontWeight: 600 }}>${f.name}</div><div class="row-sub">${`${f.mb} MB · ${f.imported ? "already imported" : "not imported yet"}`}</div></div>
          <button class=${"btn sm " + (f.imported ? "outline" : "primary")} disabled=${running} onClick=${() => onImport(f.name)}>${f.imported ? "Re-import" : "Import"}</button></div>`)}
        <div class="dim" style=${{ fontSize: "12px", marginTop: "10px" }}>Importing an older export never overwrites newer data.</div>
      </div>
    </div>

    <div class="section"><h2>Export data</h2></div>
    <div class="card pad">
      <div style=${{ display: "flex", alignItems: "center", gap: "12px", flexWrap: "wrap" }}>
        <div style=${{ flex: 1, minWidth: "200px" }}>
          <div style=${{ fontWeight: 650 }}>Full health and workout history</div>
          <div class="muted" style=${{ fontSize: "13px", marginTop: "2px" }}>Download every saved reading, trend, sleep record, workout and its available sensor and route data in one CSV for analysis elsewhere.</div>
          <div class="dim" style=${{ fontSize: "12px", marginTop: "5px" }}>The CSV contains personal health and location data. It is saved to your device.</div>
        </div>
        <a class="btn sm outline" href="/api/export.csv" download style=${{ textDecoration: "none" }}>Download CSV</a>
      </div>
    </div>

    <${window.Training.TrainingSettings} onUnits=${onUnits} syncFinished=${state.sync?.finished_at}/>
    <${OlderData} keyPresent=${state.key_present} running=${running} trigger=${state.sync?.trigger}/>
    <${RedoWorkouts} r=${state.redo} keyPresent=${state.key_present} running=${running}/>
    <div class="section"><h2>Backups</h2><span class="dim" style=${{ fontSize: "12.5px" }}>${bk.count ? `${bk.count} kept · ${nf(bk.mb, 1)} MB` : "none yet"}</span></div>
    <div class="card pad">
      <div style=${{ display: "flex", alignItems: "center", gap: "12px", flexWrap: "wrap" }}>
        <div style=${{ flex: 1, minWidth: "220px" }}>
          <div style=${{ fontWeight: 650 }}>${bk.latest[0] ? `Last copy ${ago(bk.latest[0].made)}` : "No copies yet"}</div>
          <div class="muted" style=${{ fontSize: "13px", marginTop: "2px" }}>${`A copy is saved before every Apple Health import and before the first sync of the day. The newest ${bk.keep || 10} are kept; copies you make by hand in the folder are never removed.`}</div></div>
        <button class="btn sm outline" disabled=${running} onClick=${onBackup}>Back up now</button>
      </div>
      ${bk.latest.length > 0 && html`<div style=${{ marginTop: "10px" }}>${bk.latest.map(b => html`<div key=${b.name} class="row" style=${{ padding: "8px 0", borderTop: "1px solid var(--outline)" }}>
        <div class="row-main"><div class="num" style=${{ fontSize: "13px" }}>${new Date(b.made).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" })}</div>
          <div class="row-sub">${`${b.reason === "sync" ? "before a sync" : b.reason === "import" ? "before an import" : b.reason === "older" ? "before getting older data" : b.reason === "redo" ? "before updating workouts" : b.reason === "before_restore" ? "before a restore" : b.reason === "redo" ? "before updating workouts" : "by hand"} · ${nf(b.mb, 1)} MB`}</div></div></div>`)}</div>`}
      ${(() => { const m = bk.mirror || {};
        const body = !m.configured ? html`<span class="muted">Off-machine copies aren't set up. Add <code>BACKUP_MIRROR</code> to <code>.env</code> (an iCloud Drive or external-disk folder) — see “Backups” in the README.</span>`
          : m.last_error && (!m.last_ok || m.last_error_at > m.last_ok) ? html`<span><b>Off-machine copy failed</b> ${ago(m.last_error_at)}: ${m.last_error} Local backups are unaffected.</span>`
          : html`<span><b>Also copied off-machine</b><span class="muted">${` · ${m.copies} kept · last copy ${m.last_ok ? ago(m.last_ok) : "not yet"}`}</span></span>`;
        return html`<div class=${m.configured && m.last_error && (!m.last_ok || m.last_error_at > m.last_ok) ? "note" : ""} style=${{ fontSize: "13px", marginTop: "12px", paddingTop: "10px", borderTop: "1px solid var(--outline)" }}>${body}</div>`; })()}
      <div class="dim" style=${{ fontSize: "12px", marginTop: "10px" }}>Stored in <code>data/backups</code>. To roll back, follow “Backups” in the README; the current database is copied first, so a restore can be undone.</div>
      <${MetricHelp} category="measures" metric="backup_storage" label="Backup count and size" compact=${true}/>
    </div>

    <div class="section"><h2>Display</h2></div>
    <div class="card">
      <div class="row"><div class="row-main">Theme<div class="row-sub">Follows your system unless you pick one</div></div>
        <div class="seg">${[["system", "Auto"], ["light", "Light"], ["dark", "Dark"]].map(([v, l]) => html`<button key=${v} class=${theme === v ? "on" : ""} onClick=${() => setPrefs({ ...prefs, theme: v })}>${l}</button>`)}</div></div>
      <div class="row"><div class="row-main">Compact layout<div class="row-sub">Tighter spacing to see more at once</div></div>
        <button class=${"switch" + (prefs.density === "compact" ? " on" : "")} aria-label="Compact layout" aria-pressed=${prefs.density === "compact"}
          onClick=${() => setPrefs({ ...prefs, density: prefs.density === "compact" ? "comfortable" : "compact" })}></button></div>
      <button class="row" onClick=${() => openCustomise("today")}><div class="row-main">Customise Today<div class="row-sub">Show, hide and reorder cards</div></div><${Icon} name="chevR" size=${16}/></button>
      <button class="row" onClick=${() => openCustomise("trends")}><div class="row-main">Customise Trends<div class="row-sub">Choose which metrics appear</div></div><${Icon} name="chevR" size=${16}/></button>
    </div>

    <div class="section"><h2>Sync log</h2>${running && (state.sync?.command || []).includes("pull.py") ? html`<${StopButton}/>` : html`<span class="dim" style=${{ fontSize: "12.5px" }}>this session</span>`}</div>
    <div class="card pad"><pre class="log" style=${{ margin: 0 }}>${log.length ? log.map((l, i) => {
      const t = l.toLowerCase();
      const cls = /^(error|!|could not)|returned http [45]\\d\\d|exit code [1-9]|traceback/.test(t) ? "l-err" : /^warning|http 429|rate limit/.test(t) ? "l-warn" : /exit code 0|summary/.test(t) ? "l-ok" : /^\\$|^---/.test(t) ? "l-dim" : "";
      return html`<span key=${i} class=${cls}>${l + "\n"}</span>`;
    }) : "Nothing synced in this session yet."}</pre></div>

    <div class="section"><h2>Privacy</h2></div>
    <div class="card pad muted" style=${{ fontSize: "13.5px" }}>Everything is stored in your own database on this machine. The only things that leave it are requests to Garmin's API, map tiles while you view a route, and the web fonts and libraries this page loads.</div>
  </div>`;
}

window.Pages = { todayOrder, Today, Trends, Workouts, Workout, Metric, Browse, Sources, TODAY_SECTIONS, ACTIVITY, BODY, SHORT };
})();
