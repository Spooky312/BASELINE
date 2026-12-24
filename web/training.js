/* Sport pages and the graphs of calculated metrics. The server decides what
   applies to each sport (metrics.py); this only draws it, always the same way. */
(function () {
const { html, useState, useEffect, useFetch, postJson, useWidth, useRef, nf, dur, dayLabel, dayMonth, pretty, press, Icon, Badge, Skel, LineChart, Bars, Readout,
  SPORT_COLOR, typeIcon, show, raceClock, readClock, kmOrMiles, MILE, unitsNow, usePicker, sliderProps, PickBar, nearest } = window.H;

const { WeekStructure, ZoneReference, IntensityMix, runDays } = window.RunningTrends;

const { MetricHelp, MetricKey } = window.MetricGuide;
const SPORTS = { running: ["Running", "run"], cycling: ["Cycling", "bike"], swimming: ["Swimming", "swim"], other: ["Other", "sparkle"] };
const TABS = { overview: ["Overview", "home"], ...SPORTS, health: ["Health", "heart"] };
const ASKS = { Overview: "How much am I doing?", Performance: "How fast or strong am I?", "Training load": "How hard has my training been?",
  Technique: "How am I moving?", Advanced: "More detailed or experimental numbers, and their limits" };
const ZONE = ["var(--ash)", "var(--c-lightblue)", "var(--c-blue)", "var(--c-green)", "var(--amber)", "var(--c-red)"];
const ADDS_UP = new Set(["distance", "distance_m", "duration", "count", "kcal", "climb", "points", "zones"]);
const FASTER_IS_LOWER = new Set(["pace", "pace_100", "race_time"]);
const LEVEL = { not_enough: ["Not enough data", "timer"], rough: ["Rough", "gauge"], reliable: ["More reliable", "check"], no_period: ["No data in this period", "calendar"] };

function Level({ state }) {
  const l = LEVEL[state];
  return l ? html`<span class="chip" style=${{ display: "inline-flex", alignItems: "center", gap: "4px", whiteSpace: "nowrap" }}><${Icon} name=${l[1]} size=${12}/>${l[0]}</span>` : null;
}

/* What's missing, and how far along it is. */
function Missing({ m }) {
  return html`<div class="muted" style=${{ fontSize: "13px", lineHeight: 1.5 }}>${m.reason}
    ${m.progress && html`<div style=${{ marginTop: "8px" }}>
      <div role="progressbar" aria-valuemin="0" aria-valuemax=${m.progress.need} aria-valuenow=${m.progress.have} aria-label=${`${m.progress.have} of ${m.progress.need}`}
        style=${{ height: "6px", borderRadius: "3px", background: "var(--surface-3)", overflow: "hidden" }}>
        <div style=${{ width: `${m.progress.have / m.progress.need * 100}%`, height: "100%", background: "var(--teal)" }}></div></div>
      <div class="num" style=${{ fontSize: "12px", marginTop: "4px" }}>${`${m.progress.have} of ${m.progress.need}`}</div></div>`}</div>`;
}

/* A warning that has to be read with the number, so it's never behind a tap. */
function Warning({ text }) {
  return text ? html`<div role="note" class="note" style=${{ fontSize: "12.5px", lineHeight: 1.5, marginTop: "10px" }}>${text}</div>` : null;
}

/* The two amounts a ratio compares. */
const compared = (m, p) => m.amount_fmt && p ? `${show(m.amount_fmt, p.week)} in 7 days, against ${show(m.amount_fmt, p.usual)} a week before` : null;

/* A few recent values. The graph page has the detail. */
function Recent({ card, color }) {
  const points = card.recent || [], vals = points.map(p => p.value);
  if (points.length < 2) return html`<div style=${{ height: "34px" }}></div>`;
  const W = 160, H = 34, hi = Math.max(...vals), lo = ADDS_UP.has(card.fmt) ? 0 : Math.min(...vals), span = hi - lo || 1;
  const slot = W / points.length, bars = card.shown_by === "week" && ADDS_UP.has(card.fmt);
  const y = v => { const f = (v - lo) / span; return 3 + (FASTER_IS_LOWER.has(card.fmt) ? f : 1 - f) * (H - 6); };
  return html`<svg viewBox=${`0 0 ${W} ${H}`} preserveAspectRatio="none" aria-hidden="true" style=${{ width: "100%", height: H + "px", display: "block" }}>
    ${points.map((p, i) => bars ? html`<rect key=${i} x=${i * slot + slot * .12} width=${slot * .76} y=${H - Math.max(p.value ? 2 : 0, (p.value - lo) / span * (H - 2))}
        height=${Math.max(p.value ? 2 : 0, (p.value - lo) / span * (H - 2))} rx="1.5" fill=${color} opacity=${p.so_far ? 1 : .55}/>`
      : html`<circle key=${i} cx=${(i + .5) * slot} cy=${y(p.value)} r="2.6" fill=${color} opacity=${i === points.length - 1 ? 1 : .5}/>`)}</svg>`;
}

/* Race times, best power and other lists of results. Each row says how reliable it is and why. */
const rowValue = r => r.value != null ? show(r.fmt, r.value, r) : r.seconds != null ? raceClock(r.seconds) : null;
function ResultRows({ rows, nav, brief }) {
  return html`<div>${rows.map(r => html`<div key=${r.target} style=${{ padding: "9px 0", borderTop: "1px solid var(--outline)" }}>
    <div style=${{ display: "flex", gap: "10px", alignItems: "center", flexWrap: "wrap" }}>
      <span style=${{ fontWeight: 650, flex: 1, minWidth: "96px" }}>${r.target}</span>
      ${r.state && (r.kind === "result" ? html`<span class="chip">Your result</span>` : html`<${Level} state=${r.state}/>`)}
      <span class="num" style=${{ fontWeight: 750, fontSize: "18px" }}>${rowValue(r) == null ? "—" : `${r.kind === "estimate" ? "about " : ""}${rowValue(r)}`}</span></div>
    ${!brief && html`<div class="muted" style=${{ fontSize: "12.5px", lineHeight: 1.5, marginTop: "3px" }}>
      ${r.low != null && html`<div>${`${raceClock(r.low)}–${raceClock(r.high)}: how much the formula varies, not your chance of finishing in that time`}</div>`}
      ${r.reason && html`<div>${r.reason}${r.needs_m ? ` At least ${kmOrMiles(r.needs_m)} is needed.` : ""}</div>`}
      ${r.hint && html`<div style=${{ color: "var(--text)" }}>${r.hint}</div>`}
      ${r.source && html`<div><button class="linkish" style=${{ color: "var(--primary-ink)", fontWeight: 600, fontSize: "inherit" }} onClick=${() => nav("workout/" + r.source.id)}>
        ${`Based on ${r.source.over ? `${rowValue(r.source)} for ${r.source.over}` : `${kmOrMiles(r.source.metres, 2)} in ${raceClock(r.source.seconds)}`}, ${dayLabel(r.source.date, true)}`}</button>${r.expires ? ` · used until ${dayMonth(r.expires)}` : ""}</div>`}
      ${r.used?.length > 0 && html`<div>Based on ${r.used.map((u, i) => html`<span key=${u.id + "-" + u.distance}>${i ? ", " : ""}<button class="linkish"
          style=${{ color: "var(--primary-ink)", fontWeight: 600, fontSize: "inherit" }} onClick=${() => nav("workout/" + u.id)}>${`${u.distance} ${u.unit} in ${raceClock(u.seconds)}, ${dayMonth(u.date)}`}</button></span>`)}${r.expires ? ` · used until ${dayMonth(r.expires)}` : ""}</div>`}
      ${r.id && html`<div><button class="linkish" style=${{ color: "var(--primary-ink)", fontWeight: 600, fontSize: "inherit" }} onClick=${() => nav("workout/" + r.id)}>${dayLabel(r.date, true)}</button>
        ${r.recent ? r.recent.id !== r.id && html` · last 16 weeks: <button class="linkish" style=${{ color: "var(--primary-ink)", fontWeight: 600, fontSize: "inherit" }} onClick=${() => nav("workout/" + r.recent.id)}>${rowValue({ fmt: r.fmt, ...r.recent })}</button>` : " · none in the last 16 weeks"}</div>`}
    </div>`}</div>`)}</div>`;
}

/* Say that a workout was a race, all-out or a test, so estimates can rely on it. */
const MARKS = [[null, "No"], ["race", "Race"], ["all_out", "All-out effort"], ["test", "Test"]];
const MARK_HELP = { running: "Race times become more reliable when they're based on a race or all-out run. If only part of the run was all-out, add just that part's distance and time.",
  cycling: "Mark a 20-minute all-out test to make your 20-minute threshold estimate more reliable.",
  swimming: "Mark all-out 200, 400 and 800 m swims to make your critical swim speed more reliable." };
function EffortMark({ w, onSaved }) {
  const note = w.note || {}, unit = unitsNow() === "imperial" ? MILE : 1000;
  const [distance, setDistance] = useState(note.official_distance_m ? String(Number((note.official_distance_m / unit).toFixed(4))) : "");
  const [time, setTime] = useState(note.official_seconds ? raceClock(note.official_seconds) : "");
  const [message, setMessage] = useState(null);
  const [busy, setBusy] = useState(false);
  if (!MARK_HELP[w.sport]) return null;
  const save = async (body, done) => {
    setBusy(true); setMessage(null);
    const d = await postJson("/api/activity-note", { id: w.id, ...body });
    setBusy(false);
    if (d.ok) { onSaved(); setMessage(done); } else setMessage(d.message);
  };
  const result = () => {
    if (!distance.trim() && !time.trim()) return save({ official_distance_m: null, official_seconds: null }, "Official result removed.");
    const metres = Number(distance.replace(",", ".")) * unit, seconds = readClock(time);
    if (!(metres > 0)) return setMessage(`Enter the distance in ${unit === MILE ? "miles" : "kilometres"}, such as ${unit === MILE ? "3.1" : "5"}.`);
    if (!seconds) return setMessage("Enter the time like 25:00 or 1:56:40.");
    save({ official_distance_m: Math.round(metres * 10) / 10, official_seconds: seconds }, "Official result saved.");
  };
  return html`<div class="card pad" style=${{ marginTop: "12px" }}>
    <div style=${{ fontWeight: 650, fontSize: "14px" }}>Was this all-out?</div>
    <div class="muted" style=${{ fontSize: "12.5px", lineHeight: 1.5, margin: "3px 0 10px" }}>${MARK_HELP[w.sport]}</div>
    <div role="radiogroup" aria-label="Was this all-out?" style=${{ display: "flex", gap: "8px", flexWrap: "wrap" }}>${MARKS.map(([v, l]) => html`<button key=${l} role="radio"
      class=${"filter" + ((note.effort || null) === v ? " on" : "")} aria-checked=${(note.effort || null) === v} disabled=${busy} onClick=${() => save({ effort: v }, v ? `Marked as: ${l.toLowerCase()}.` : "Mark removed.")}>${l}</button>`)}</div>
    ${note.effort && w.sport === "running" && html`<div style=${{ display: "flex", gap: "8px", flexWrap: "wrap", alignItems: "flex-end", marginTop: "12px", fontSize: "12.5px" }}>
      <label style=${{ display: "grid", gap: "4px" }}>${`Official distance (${unit === MILE ? "miles" : "km"})`}<input class="filter" inputmode="decimal" style=${{ width: "124px", font: "inherit", fontSize: "14px" }} value=${distance} onInput=${e => setDistance(e.target.value)}/></label>
      <label style=${{ display: "grid", gap: "4px" }}>Official time<input class="filter" placeholder="25:00" style=${{ width: "124px", font: "inherit", fontSize: "14px" }} value=${time} onInput=${e => setTime(e.target.value)}/></label>
      <button class="btn sm outline" disabled=${busy} onClick=${result}>Save result</button></div>`}
    ${message && html`<div role="status" class="muted" style=${{ fontSize: "12.5px", marginTop: "8px" }}>${message}</div>`}
  </div>`;
}

/* Every metric's card: name, plain sentence, value, and what it's based on. */
function MetricCard({ card, sport, nav, i }) {
  const color = SPORT_COLOR[sport], p = card.latest, week = card.shown_by === "week";
  const display = q => card.name === "week_structure" ? runDays(q.value) : show(card.fmt, q.value, q);
  return html`<div class="card rise explained-card"><div class="pad tap" style=${{ animationDelay: `${i * 30}ms`, display: "flex", flexDirection: "column" }}
      ...${press(() => nav(`training/${sport}/${card.name}`), `${card.label}: open graph`)}>
    <div style=${{ display: "flex", gap: "8px", alignItems: "center", justifyContent: "space-between" }}>
      <span style=${{ fontWeight: 650, fontSize: "14px" }}>${card.label}</span><${Level} state=${card.state}/></div>
    <div class="muted" style=${{ fontSize: "12.5px", lineHeight: 1.4, margin: "3px 0 10px", flex: 1 }}>${card.what}</div>
    ${card.state === "not_enough" ? html`<${Missing} m=${card}/>` : card.rows ? html`<${ResultRows} rows=${card.name === "best_efforts" ? card.rows.slice(-4) : card.rows.slice(0, 5)} nav=${nav} brief=${true}/>` : p && html`<div>
      <div class="big" style=${{ fontSize: "25px" }}>${display(p)}</div>
      <div class="dim" style=${{ fontSize: "12px", marginBottom: "8px" }}>${[week ? (p.so_far ? "this week so far" : `week of ${dayMonth(p.date)}`) : dayLabel(p.start || p.date, true),
        card.groups?.length > 1 && p.group, card.previous && `last week ${display(card.previous)}`, compared(card, p)].filter(Boolean).join(" · ")}</div>
      ${!card.warning && html`<${Recent} card=${card} color=${color}/>`}</div>`}
    <${Warning} text=${card.warning}/>
  </div><div class="metric-info-inset"><${MetricHelp} category="sport" metric=${`${sport}/${card.name}`} label=${card.label}
    fallback=${{ meaning: card.what, method: card.how.method, limitations: card.how.limits, sources: card.how.sources }} compact=${true}/></div></div>`;
}

function SportPage({ sport, nav }) {
  const { data } = useFetch(`/api/trends?sport=${sport}&units=${unitsNow()}`);
  if (!data || data.sport !== sport) return html`<div class="grid g3" style=${{ marginTop: "16px" }}>${[0, 1, 2].map(i => html`<${Skel} key=${i} h=${150}/>`)}</div>`;
  if (!data.tabs?.includes(sport)) return html`<div class="card pad" style=${{ marginTop: "16px" }}><b>${`No ${SPORTS[sport][0].toLowerCase()} workouts yet`}</b>
    <div class="muted" style=${{ fontSize: "13.5px", marginTop: "4px" }}>This page fills in after the first one. Sync or import to add it.</div></div>`;
  const cards = rows => html`<div class="grid g3 stack">${rows.map((c, i) => html`<${MetricCard} key=${c.name} card=${c} sport=${sport} nav=${nav} i=${i}/>`)}</div>`;
  return html`<div>
    ${data.sections.map(({ section, cards: rows }) => section === "Advanced"
      ? html`<details key=${section} class="section-fold"><summary><h2>Advanced</h2><span class="sub">${ASKS.Advanced}</span></summary>${cards(rows)}</details>`
      : html`<section key=${section} aria-label=${section}>
        <div class="section"><div><h2>${section}</h2><div class="sub">${ASKS[section]}</div></div></div>
        ${section === "Training load" && html`<div style=${{ marginBottom: "12px" }}><${window.Views.LoadChart} nav=${nav} sport=${sport}/></div>`}
        ${cards(rows)}
        ${sport === "other" && section === "Overview" && html`<${OtherTypes} types=${data.types} nav=${nav}/>`}
      </section>`)}
  </div>`;
}

/* Walking, strength and everything else, side by side. Distance is only added up within one activity. */
function OtherTypes({ types, nav }) {
  if (!types?.length) return null;
  return html`<div class="card" style=${{ marginTop: "12px" }}>
    <div class="pad" style=${{ paddingBottom: "4px" }}><span class="label">Each activity · last 90 days</span></div>
    ${types.map(t => html`<button class="row" key=${t.type} onClick=${() => nav(`workouts?type=${encodeURIComponent(t.type)}&days=90`)}>
      <${Badge} name=${typeIcon(t.type)} color=${SPORT_COLOR.other} size=${30}/>
      <div class="row-main"><div style=${{ fontWeight: 600 }}>${pretty(t.type)}</div>
        <div class="row-sub">${[`${t.sessions} session${t.sessions === 1 ? "" : "s"}`, dur(t.seconds), t.meters > 0 && show("distance", t.meters), t.points > 0 && `effort ${nf(t.points)}`].filter(Boolean).join(" · ")}</div></div>
      <${Icon} name="chevR" size=${15}/></button>`)}
    <${MetricKey} items=${[["count", "Sessions"], ["workout_time", "Workout time"], ["workout_distance", "Distance"], ["effort", "Effort"]]}/>
    <div class="pad dim" style=${{ fontSize: "12px", paddingTop: "10px" }}>Heart rate misses much of what makes strength training hard, so its effort can look low.</div></div>`;
}

/* This week in each sport. Tap one to open its page. */
function WeekBySport({ nav }) {
  const { data } = useFetch(`/api/trends?sport=overview`);
  if (!data?.week?.length) return null;
  return html`<div class="card" style=${{ marginTop: "12px" }}>
    <div class="pad" style=${{ paddingBottom: "4px" }}><span class="label">This week, by sport</span></div>
    ${data.week.map(w => html`<button class="row" key=${w.sport} onClick=${() => nav("trends/" + w.sport)} aria-label=${`${SPORTS[w.sport][0]}: open`}>
      <${Badge} name=${SPORTS[w.sport][1]} color=${SPORT_COLOR[w.sport]} size=${30}/>
      <div class="row-main"><div style=${{ fontWeight: 600 }}>${SPORTS[w.sport][0]}</div>
        <div class="row-sub">${w.sessions ? [`${w.sessions} workout${w.sessions === 1 ? "" : "s"}`, dur(w.seconds), w.with_hr ? `effort ${nf(w.points)}` : "no heart rate"].join(" · ") : "Nothing yet this week"}</div></div>
      <${Icon} name="chevR" size=${15}/></button>`)}
    <${MetricKey} items=${[["count", "Workouts"], ["workout_time", "Training time"], ["effort", "Effort"]]}/></div>`;
}

const TAB_KEY = "baseline.trends.tab";
const savedTab = () => { try { return localStorage.getItem(TAB_KEY); } catch { return null; } };
const saveTab = tab => { try { localStorage.setItem(TAB_KEY, tab); } catch {} };
function TrendTabs({ tab, sports, nav }) {
  const row = useRef(null);
  useEffect(() => {
    saveTab(tab);                              // for links; a tap is saved straight away, below
    const on = row.current?.querySelector('[aria-current="page"]');      // on a phone, it may be off to one side
    if (on) row.current.scrollLeft = on.offsetLeft - (row.current.clientWidth - on.offsetWidth) / 2;
  }, [tab, sports.length]);
  return html`<nav ref=${row} class="scroller sport-tabs" aria-label="Trends by sport">${["overview", ...sports, "health"].map(k => html`<button key=${k} class=${"filter" + (tab === k ? " on" : "")}
      aria-current=${tab === k ? "page" : undefined} onClick=${() => { saveTab(k); nav("trends/" + k); }}
      style=${SPORT_COLOR[k] ? { borderBottom: `3px solid ${SPORT_COLOR[k]}` } : {}}><${Icon} name=${TABS[k][1]} size=${15}/>${TABS[k][0]}</button>`)}</nav>`;
}

/* Minutes in each zone, stacked by week. */
function ZoneBars({ m, loading }) {
  const [box, W] = useWidth();
  const pts = m.points, picker = usePicker(pts.length, { resetKey: `${pts.length}|${pts[0]?.date}` });
  const H = 170, gap = Math.min(6, W / pts.length / 5), bw = (W - gap * (pts.length - 1)) / pts.length, max = Math.max(1, ...pts.map(p => p.value));
  const xs = pts.map((_, i) => i * (bw + gap) + bw / 2);
  const at = e => { const r = e.currentTarget.getBoundingClientRect(); return nearest(xs, (e.clientX - r.left) / r.width * W); };
  const p = pts[picker.shown ?? pts.length - 1], name = k => k ? `Zone ${k}` : "Below zone 1";
  const week = q => `Week of ${dayMonth(q.date)}${q.so_far ? " (so far)" : ""}: ${dur(q.value * 60)}`;
  return html`<div ref=${box} data-loading=${loading ? "true" : "false"}>
    <${PickBar} picker=${picker}>${picker.shown != null && week(p)}<//>
    <svg class="chart hit" viewBox=${`0 0 ${W} ${H + 18}`} style=${{ height: H + 18 + "px", touchAction: "pan-y", opacity: loading ? .4 : 1 }}
      ...${sliderProps(picker, "Time in heart-rate zones each week. Arrow keys move one week.", `${week(p)}. ${p.parts.map((v, k) => `${name(k)} ${dur(v * 60)}`).join(", ")}`)} ...${picker.on(at)}>
      ${pts.map((q, i) => { let y = H; return html`<g key=${q.date} opacity=${picker.shown == null || picker.shown === i ? 1 : .4}>${q.parts.map((v, k) => {
        const h = v / max * H; y -= h; return h > 0 ? html`<rect key=${k} x=${i * (bw + gap)} width=${Math.max(.5, bw)} y=${y} height=${h} fill=${ZONE[k]}/>` : ""; })}</g>`; })}
      <text x="0" y=${H + 14} font-size="11" fill="var(--dim)">${dayMonth(pts[0].date)}</text>
      ${pts.length > 1 && html`<text x=${W} y=${H + 14} text-anchor="end" font-size="11" fill="var(--dim)">${dayMonth(pts[pts.length - 1].date)}</text>`}
    </svg>
    <div class="dim" style=${{ fontSize: "12px", margin: "8px 0 4px" }}>${picker.shown == null ? `Latest week${p.so_far ? " (so far)" : ""}` : week(p)}</div>
    <div style=${{ display: "grid", gap: "4px", fontSize: "13px" }}>${[5, 4, 3, 2, 1, 0].map(k => html`<div key=${k} style=${{ display: "flex", gap: "8px", alignItems: "center" }}>
      <i style=${{ width: "11px", height: "11px", borderRadius: "3px", background: ZONE[k] }}></i>
      <span style=${{ flex: 1 }}>${name(k)}<span class="dim">${m.floors ? k ? ` · ${m.floors[k - 1]}${k < 5 ? `–${m.floors[k] - 1}` : "+"} bpm` : ` · under ${m.floors[0]} bpm` : ""}</span></span>
      <span class="num">${`${dur(p.parts[k] * 60)} · ${p.value ? Math.round(p.parts[k] / p.value * 100) : 0} %`}</span></div>`)}</div>
  </div>`;
}

const PERIODS = [["98", "14W"], ["30", "1M"], ["90", "3M"], ["365", "1Y"], ["0", "All"]];
function TrainingMetric({ arg, query, nav, syncFinished }) {
  const [sport, name] = arg.split("/");
  const weekStructure = sport === "running" && name === "week_structure", intensity = sport === "running" && name === "zones";
  const [version, setVersion] = useState(0);
  const [by, setBy] = useState(query.by || "");
  const [days, setDays] = useState(PERIODS.some(p => p[0] === query.days) ? query.days : "");
  const [group, setGroup] = useState(query.group || "");
  const { data: first, loading: starting } = useFetch(`/api/derived?name=${encodeURIComponent(name)}&sport=${encodeURIComponent(sport)}&days=1`);
  const shownBy = by || first?.by?.[0] || "", period = days || (shownBy === "week" ? "98" : "365");
  const refresh = intensity ? `&v=${version}&sync=${encodeURIComponent(syncFinished || "")}` : "";
  const { data: m, loading } = useFetch(first && !first.error ? `/api/derived?name=${encodeURIComponent(name)}&sport=${sport}&by=${shownBy}&days=${period}${refresh}` : null);
  useEffect(() => {      // keep the choices in the link, so refresh and sharing it keep them
    const q = new URLSearchParams(Object.entries({ by, days, group }).filter(([, v]) => v)).toString();
    history.replaceState(null, "", `#/training/${arg}${q ? "?" + q : ""}`);
  }, [by, days, group]);
  const color = SPORT_COLOR[sport] || "var(--teal)";
  if (first?.error || (first && !SPORTS[sport])) return html`<div class="page"><h1 class="page-title">Not found</h1><div class="muted">There's no such graph for that sport.</div></div>`;
  if (starting || !m) return html`<div class="page"><${Skel} h=${48} style=${{ margin: "18px 0", width: "60%" }}/><${Skel} h=${300}/></div>`;
  const groups = m.groups || [], current = groups.includes(group) ? group : groups[0];
  const points = groups.length ? m.points.filter(p => p.group === current) : m.points;
  const fmt = v => show(m.fmt, v, points[points.length - 1]), last = points[points.length - 1];
  const open = p => m.shown_by === "day" ? { label: "Open day", onClick: () => nav("day/" + p.date) } : p.id ? { label: "Open workout", onClick: () => nav("workout/" + p.id) }
    : { label: "View week", onClick: () => nav(`workouts?from=${p.date}&to=${p.end}`) };
  const weekName = p => `Week of ${dayMonth(p.date)}${p.so_far ? " (so far)" : ""}`;
  const seg = (items, value, set, label) => html`<div class="seg" role="group" aria-label=${label}>${items.map(([v, l]) => html`<button key=${v} class=${value === v ? "on" : ""}
      aria-pressed=${value === v} onClick=${() => set(v)} style=${{ padding: "6px 11px" }}>${l}</button>`)}</div>`;
  return html`<div class="page">
    <div style=${{ display: "flex", alignItems: "center", gap: "14px", marginTop: "16px" }}>
      <${Badge} name=${SPORTS[sport][1]} color=${color} size=${46}/>
      <div style=${{ minWidth: 0 }}><button class="linkish" style=${{ color: "var(--primary-ink)", fontSize: "13px", fontWeight: 600 }} onClick=${() => nav("trends/" + sport)}>${SPORTS[sport][0]}</button>
        <h1 class="page-title" style=${{ margin: 0, fontSize: "26px" }}>${m.label}</h1></div></div>
    <p class="muted" style=${{ fontSize: "14px", margin: "10px 0 0" }}>${m.what}</p>
    ${m.rows && html`<div class="card pad rise" style=${{ marginTop: "14px" }}><span class="label">${m.rows.some(r => r.kind) ? "Today" : "Your bests"}</span>
      <div style=${{ marginTop: "8px" }}><${ResultRows} rows=${m.rows} nav=${nav}/></div></div>`}
    <div class="card pad rise" style=${{ marginTop: "14px" }}>
      ${m.rows?.some(r => r.kind) && html`<span class="label">How your estimates have changed</span>`}
      <div style=${{ display: "flex", gap: "10px", flexWrap: "wrap", alignItems: "center", justifyContent: "space-between" }}>
        <div>${last && !weekStructure && !intensity && html`<div class="label">${m.shown_by === "week" ? weekName(last) : `Latest · ${dayLabel(last.start || last.date, true)}`}</div>
          <div class="big" style=${{ fontSize: "32px" }}>${show(m.fmt, last.value, last)}</div>
          ${compared(m, last) && html`<div class="muted" style=${{ fontSize: "13px" }}>${compared(m, last)}</div>`}`}</div><${Level} state=${m.state}/></div>
      <${Warning} text=${m.warning}/>
      <div style=${{ display: "flex", gap: "8px", flexWrap: "wrap", margin: "12px 0 6px" }}>
        ${m.by.length > 1 && seg(m.by.map(b => [b, b === "week" ? "Each week" : "Each workout"]), m.shown_by, setBy, "Show")}
        ${m.state !== "hidden" && m.state !== "not_enough" && seg(PERIODS, period, setDays, "Period")}</div>
      ${groups.length > 1 && html`<div class="scroller" role="group" aria-label="Compare within" style=${{ margin: "4px 0 8px" }}>${groups.map(g => html`<button key=${g} class=${"filter" + (g === current ? " on" : "")}
          aria-pressed=${g === current} onClick=${() => setGroup(g)}>${g}</button>`)}</div>`}
      ${intensity && m.state !== "hidden" && html`<${ZoneReference} m=${m} loading=${loading} onSaved=${() => setVersion(v => v + 1)}/>`}
      ${m.state === "hidden" ? html`<div class="muted" style=${{ padding: "24px 0" }}>Nothing has been recorded that this needs.</div>`
        : m.state === "not_enough" ? html`<${Missing} m=${m}/>`
        : !points.length ? html`<div class="muted" style=${{ padding: "24px 0", textAlign: "center" }}>No data in this period.</div>`
        : weekStructure ? html`<${WeekStructure} key=${`${points[0].date}|${last.date}`} points=${points} loading=${loading} color=${color} open=${open} nav=${nav}/>`
        : intensity ? html`<${IntensityMix} m=${m} points=${points} colours=${ZONE} loading=${loading}/>`
        : m.fmt === "zones" ? html`<${ZoneBars} m=${{ ...m, points }} loading=${loading}/>`
        : m.shown_by === "week" && ADDS_UP.has(m.fmt) ? html`<${Bars} data=${points} value=${p => p.value} color=${color} fmt=${fmt} height=${170} loading=${loading} name=${m.label}
            unfinished=${!!last.so_far} label=${p => dayMonth(p.date)} action=${open} hint="Dashed: average of finished weeks"
            detail=${p => html`<strong style=${{ color: "var(--text)" }}>${fmt(p.value)}</strong>${` · ${weekName(p)} · ${p.n} workout${p.n === 1 ? "" : "s"}`}`}/>`
        : html`<${LineChart} points=${points} kind=${m.shown_by === "session" ? "dots" : "line"} color=${color} fmt=${fmt} loading=${loading} label=${m.label} height=${220}
            axis=${v => fmt(v).split(" ")[0]} invert=${FASTER_IS_LOWER.has(m.fmt)} action=${open} refs=${m.refs}
            describe=${p => [p.so_far && "so far", p.how === "average" && "estimated from average heart rate", p.pace && show("pace", p.pace),
              m.fmt === "strokes_min" && `${show("per_stroke", p.per_stroke, p)} a stroke`, m.fmt === "per_stroke" && show("strokes_min", p.rate),
              compared(m, p), p.longest && `${kmOrMiles(p.metres)}, against ${kmOrMiles(p.longest)} before`, p.note].filter(Boolean).join(" · ")}/>`}
      ${FASTER_IS_LOWER.has(m.fmt) && points.length > 0 && html`<div class="dim" style=${{ fontSize: "12px" }}>Higher on the graph is faster.</div>`}
      ${m.reason && m.state !== "not_enough" && html`<div class="note info" style=${{ marginTop: "10px", fontSize: "13px" }}>${m.reason}</div>`}
      ${m.coverage && html`<div class="muted" style=${{ fontSize: "12.5px", marginTop: "8px" }}>${`Heart rate on ${m.coverage.samples + m.coverage.average} of ${m.coverage.sessions} workouts.`}</div>`}
      <${MetricHelp} category="sport" metric=${`${sport}/${name}`} label=${m.label}
        summary="How this works" comparison=${m.zones_from} fallback=${{ meaning: m.what, method: m.how.method, studied: m.how.studied,
          limitations: m.how.limits, choices: m.how.choices, sources: m.how.sources }}/>
    </div></div>`;
}

function GarminZoneProfiles({ profiles }) {
  return html`<section aria-labelledby="garmin-zone-profiles">
    <h3 id="garmin-zone-profiles" style=${{ fontSize: "15px", margin: 0 }}>Garmin heart-rate zones</h3>
    <div class="muted" style=${{ fontSize: "13px", lineHeight: 1.5, marginTop: "4px" }}>
      ${profiles.length ? "Current zone starts in bpm." : "No Garmin zone profiles synced yet."}${" "}
      Sync your watch with Garmin Connect, then sync Baseline to refresh these settings.
    </div>
    ${profiles.map(profile => html`<div key=${profile.sport} style=${{ borderTop: "1px solid var(--outline)", paddingTop: "8px", marginTop: "10px" }}>
      <div style=${{ display: "flex", flexWrap: "wrap", alignItems: "baseline", gap: "4px 10px" }}>
        <h4 style=${{ fontSize: "13.5px", margin: 0 }}>${pretty(profile.sport)}</h4>
        <span class="muted" style=${{ fontSize: "12px" }}>${[profile.method, profile.max_hr != null && `Max ${nf(profile.max_hr)} bpm`].filter(Boolean).join(" · ")}</span>
      </div>
      <dl style=${{ display: "grid", gridTemplateColumns: "repeat(5, minmax(0, 1fr))", gap: "4px", margin: "7px 0 0" }}>
        ${profile.floors.map((floor, i) => html`<div key=${i}>
          <dt class="muted" style=${{ fontSize: "11.5px" }}>${`Zone ${i + 1}`}</dt>
          <dd class="num" style=${{ margin: 0, fontWeight: 650, fontSize: "13px" }}>${nf(floor)}</dd></div>`)}
      </dl>
    </div>`)}
    ${profiles.length > 0 && html`<${MetricHelp} category="measures" metric="zones" label="Garmin heart-rate zones"/>`}
  </section>`;
}

/* Units, maximum heart rate and the profiles synced from Garmin Connect. */
function TrainingSettings({ onUnits, syncFinished }) {
  const [version, setVersion] = useState(0);
  const { data } = useFetch(`/api/training-settings?v=${version}&sync=${encodeURIComponent(syncFinished || "")}`);
  const [draft, setDraft] = useState({});
  const [message, setMessage] = useState(null);
  if (data?.error === "no database yet") return html`<div><div class="section"><h2>Training</h2></div>
    <div class="card pad"><${GarminZoneProfiles} profiles=${[]}/></div></div>`;
  if (!data || data.error) return null;
  const save = async body => {
    setMessage(null);
    const d = await postJson("/api/training-settings", body);
    setMessage(d.ok ? "Saved. Training load now uses it, including for past workouts." : d.message);
    if (d.ok) { setDraft({}); setVersion(v => v + 1); if (body.units !== undefined) { onUnits(d.units); setMessage("Saved."); } }
  };
  return html`<div><div class="section"><h2>Training</h2></div><div class="card pad">
    <div style=${{ fontWeight: 650 }}>Units</div>
    <div class="seg" role="group" aria-label="Units" style=${{ marginTop: "8px" }}>${[["metric", "Kilometres"], ["imperial", "Miles"]].map(([v, l]) => html`<button key=${v} class=${data.units === v ? "on" : ""}
      aria-pressed=${data.units === v} onClick=${() => save({ units: v })}>${l}</button>`)}</div>
    <div class="dim" style=${{ fontSize: "12px", marginTop: "6px" }}>Pool swims always use the pool's own units. Workout splits and maps stay in kilometres.</div>
    <div style=${{ fontWeight: 650, marginTop: "18px" }}>Maximum heart rate (bpm)</div>
    <div class="muted" style=${{ fontSize: "13px", lineHeight: 1.5, margin: "4px 0 10px" }}>Leave these empty if you're not sure: it isn't guessed from your age. Many people reach a lower maximum when swimming, so a running number can make swim effort look too low.</div>
    <div style=${{ display: "grid", gap: "10px" }}>${["general", "running", "cycling", "swimming"].map(k => {
      const used = data.max_hr[k], set = data.max_hr_chosen[k];
      return html`<label key=${k} style=${{ display: "flex", gap: "10px", alignItems: "center", flexWrap: "wrap", fontSize: "13.5px" }}>
        <span style=${{ width: "76px" }}>${pretty(k)}</span>
        <input type="number" inputmode="numeric" min="80" max="250" aria-label=${`${pretty(k)} maximum heart rate`} value=${draft[k] ?? set ?? ""} placeholder="not set" class="filter"
          style=${{ width: "104px", font: "inherit" }} onInput=${e => setDraft({ ...draft, [k]: e.target.value })}/>
        ${used && html`<span class="dim" style=${{ fontSize: "12px", flex: "1 1 160px" }}>${used.bpm ? `Using ${nf(used.bpm)}: ${used.source}` : "Not known yet, so effort isn't shown"}</span>`}</label>`; })}</div>
    <${MetricHelp} category="measures" metric="max_hr_setting" label="Maximum heart rate"/>
    <button class="btn sm primary" style=${{ marginTop: "12px" }} disabled=${!Object.keys(draft).length}
      onClick=${() => save({ max_hr: Object.fromEntries(Object.entries(draft).map(([k, v]) => [k, v === "" ? null : Number(v)])) })}>Save heart rates</button>
    ${message && html`<div role="status" class="muted" style=${{ fontSize: "13px", marginTop: "8px" }}>${message}</div>`}
    <div style=${{ borderTop: "1px solid var(--outline)", marginTop: "16px", paddingTop: "14px" }}>
      <${GarminZoneProfiles} profiles=${data.garmin_zones || []}/>
    </div>
  </div></div>`;
}

window.Training = { EffortMark, SportPage, TrendTabs, WeekBySport, TrainingMetric, TrainingSettings, savedTab, TABS, SPORTS };
})();
