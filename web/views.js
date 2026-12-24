/* Views that show data at finer grain: a single day hour by hour, the
   time-of-day rhythm of a metric, a year as a calendar, and sleep timing. */
(function () {
const { html, useState, useEffect, useMemo, useRef, useWidth, nf, signed, dur, clock, dayLabel, isoDay, mondayOf, timeOf, pretty,
  metaOf, fmtVal, unitOf, useFetch, postJson, kmOrMiles, press, Icon, Badge, Skel, typeColor, typeIcon, Readout,
  LineChart, nearest, usePicker, sliderProps, PickBar, SPORT_COLOR } = window.H;

const hhmm = m => { m = ((Math.round(m) % 1440) + 1440) % 1440; return `${String(Math.floor(m / 60)).padStart(2, "0")}:${String(m % 60).padStart(2, "0")}`; };
const sleepClock = m => hhmm(m + 1080);          // sleep minutes count from 18:00 the evening before
const { MetricHelp, MetricKey } = window.MetricGuide;
const WD = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];
const WD_LONG = ["Mondays", "Tuesdays", "Wednesdays", "Thursdays", "Fridays", "Saturdays", "Sundays"];
const fmtDate = iso => new Date(iso + "T12:00").toLocaleDateString(undefined, { weekday: "long", day: "numeric", month: "long", year: "numeric" });
const tint = (color, f) => `color-mix(in srgb, ${color} ${Math.round(12 + f * 88)}%, var(--surface-2))`;
const STAGE = { AsleepDeep: ["Deep", "var(--c-blue)"], AsleepCore: ["Core", "var(--c-lightblue)"], AsleepREM: ["REM", "var(--c-green)"],
                AsleepUnspecified: ["Asleep", "var(--c-lightblue)"], Awake: ["Awake", "var(--c-red)"],
                InBed: ["In bed", "color-mix(in srgb, var(--c-lightblue) 45%, var(--surface-2))"] };
const RHYTHM = { steps: "totalSteps", distance: "distanceMeters", active_energy: "activeCalories",
                 exercise_minutes: "exerciseMinutes", floors: "floorsClimbed" };

/* ------------------------------------------------------------ day timeline */
function DayTimeline({ d, nav }) {
  const [box, W] = useWidth();
  const [hover, setHover] = useState(null);
  const H = 220, L = 40, R = 40, T = 26, B = 22, inner = H - T - B;
  const x = h => L + (h / 24) * (W - L - R);
  const steps = d.hourly.totalSteps || [], hrAvg = d.hourly["heartRate.avg"] || [], hrMin = d.hourly["heartRate.min"] || [], hrMax = d.hourly["heartRate.max"] || [];
  const maxSteps = Math.max(100, ...steps.filter(v => v != null));
  const hrVals = [...hrMin, ...hrMax, ...(d.intraday.heart_rate || []).map(p => p.v)].filter(v => v != null);
  const hrLo = hrVals.length ? Math.min(...hrVals) - 5 : 40, hrHi = hrVals.length ? Math.max(...hrVals) + 5 : 180;
  const yS = v => T + inner - (v / maxSteps) * inner;
  const yH = v => T + inner - ((v - hrLo) / (hrHi - hrLo)) * inner;
  const bw = (W - L - R) / 24;
  const hrIdx = hrAvg.map((v, i) => v != null ? i : null).filter(i => i != null);
  const band = hrIdx.length > 1 ? hrIdx.map(i => `${x(i + .5)},${yH(hrMax[i])}`).join(" ") + " " + [...hrIdx].reverse().map(i => `${x(i + .5)},${yH(hrMin[i])}`).join(" ") : null;
  const avgLine = hrIdx.map((i, k) => `${k ? "L" : "M"}${x(i + .5).toFixed(1)},${yH(hrAvg[i]).toFixed(1)}`).join("");
  const garmin = d.intraday.heart_rate || [];
  // sleep either side of the day, in this day's hours
  const sleepSpans = [...(d.sleep.last_night[0]?.segments || []).map(sg => ({ ...sg, a: (sg.from - 360) / 60, b: (sg.to - 360) / 60 })),
                      ...(d.sleep.tonight[0]?.segments || []).map(sg => ({ ...sg, a: 18 + sg.from / 60, b: 18 + sg.to / 60 }))]
    .map(sg => ({ ...sg, a: Math.max(0, sg.a), b: Math.min(24, sg.b) })).filter(sg => sg.b > sg.a);
  const work = (d.workouts || []).map(w => { const h = +w.start.slice(11, 13) + +w.start.slice(14, 16) / 60; return { ...w, a: h, b: Math.min(24, h + (w.duration_s || 0) / 3600) }; });
  const onMove = e => { const r = e.currentTarget.getBoundingClientRect(); const h = Math.floor(((e.clientX - r.left) / r.width * W - L) / (W - L - R) * 24); setHover(h >= 0 && h < 24 ? h : null); };
  return html`<div ref=${box}>
    <svg class="chart hit" viewBox=${`0 0 ${W} ${H}`} style=${{ height: H + "px", touchAction: "pan-y" }} onPointerMove=${onMove} onPointerLeave=${() => setHover(null)}
         role="img" aria-label="Steps per hour and heart rate across the day">
      ${[0, 6, 12, 18, 24].map(h => html`<g key=${h}><line x1=${x(h)} x2=${x(h)} y1=${T - 6} y2=${H - B} stroke="var(--outline)"/>
        <text x=${x(h)} y=${H - 6} text-anchor=${h === 0 ? "start" : h === 24 ? "end" : "middle"} font-size="11" fill="var(--dim)">${String(h % 24).padStart(2, "0") + ":00"}</text></g>`)}
      ${sleepSpans.map((sg, i) => html`<rect key=${"s" + i} x=${x(sg.a)} width=${Math.max(1, x(sg.b) - x(sg.a))} y=${H - B - 8} height="8" rx="2" fill=${(STAGE[sg.stage] || STAGE.InBed)[1]}><title>${`${(STAGE[sg.stage] || STAGE.InBed)[0]} ${hhmm(sg.a * 60)}–${hhmm(sg.b * 60)}`}</title></rect>`)}
      ${work.map(w => html`<g key=${w.id} style=${{ cursor: "pointer" }} onClick=${() => nav("workout/" + w.id)}>
        <rect x=${x(w.a)} width=${Math.max(3, x(w.b) - x(w.a))} y=${T - 14} height=${inner + 14} fill=${typeColor(w.type)} opacity=".13" rx="3"/>
        <rect x=${x(w.a)} width=${Math.max(3, x(w.b) - x(w.a))} y=${T - 14} height="5" fill=${typeColor(w.type)} rx="2"/>
        <title>${`${pretty(w.type)} ${timeOf(w.start)} · ${dur(w.duration_s)}`}</title></g>`)}
      ${steps.map((v, i) => v ? html`<rect key=${"b" + i} class="grow" x=${x(i) + bw * .14} width=${bw * .72} y=${yS(v)} height=${T + inner - yS(v)} rx="2"
          fill="var(--c-blue)" opacity=${hover == null || hover === i ? .9 : .45} style=${{ animationDelay: `${i * 18}ms`, transition: "opacity .15s" }}/>` : "")}
      ${band && html`<polygon points=${band} fill="var(--c-red)" opacity=".14"/>`}
      ${avgLine && html`<path class="draw" pathLength="1" d=${avgLine} fill="none" stroke="var(--c-red)" stroke-width="2" stroke-linejoin="round"/>`}
      ${garmin.length > 2 && html`<path d=${garmin.map((p, k) => `${k ? "L" : "M"}${x(p.m / 60).toFixed(1)},${yH(p.v).toFixed(1)}`).join("")} fill="none" stroke="var(--c-red)" stroke-width="1" opacity=".7"/>`}
      <text x=${L - 6} y=${T + 4} text-anchor="end" font-size="10.5" fill="var(--c-blue-ink)">${nf(maxSteps)}</text>
      ${hrVals.length > 0 && html`<text x=${W - R + 6} y=${T + 4} font-size="10.5" fill="var(--c-red-ink)">${Math.round(hrHi)}</text>
        <text x=${W - R + 6} y=${T + inner} font-size="10.5" fill="var(--c-red-ink)">${Math.round(hrLo)}</text>`}
      ${hover != null && html`<line x1=${x(hover + .5)} x2=${x(hover + .5)} y1=${T - 6} y2=${H - B} stroke="var(--text)" stroke-opacity=".3" style=${{ pointerEvents: "none" }}/>`}
    </svg>
    <${Readout} hint="Bars: steps per hour · line and band: heart rate (average, low–high) · shaded: workouts · bottom strip: sleep">
      ${hover != null && html`<strong style=${{ color: "var(--text)" }}>${`${hhmm(hover * 60)}–${hhmm(hover * 60 + 60)}`}</strong>${
        ` · ${nf(steps[hover] || 0)} steps` + (hrAvg[hover] != null ? ` · heart rate ${Math.round(hrAvg[hover])} bpm (${Math.round(hrMin[hover])}–${Math.round(hrMax[hover])})` : "")
        + ((d.hourly.activeCalories || [])[hover] ? ` · ${nf(d.hourly.activeCalories[hover])} kcal` : "")}`}
    <//>
    <${MetricKey} items=${[["steps", "Steps per hour", { category: "health" }], ["heart_rate", "Hourly heart rate"],
      ["sleep_stages", "Sleep stages"], ["active_energy", "Hourly active energy", { category: "health" }]]}/>
  </div>`;
}

function HourStrip({ values, color, metric, label, fmt }) {
  const vals = values || [];
  const max = Math.max(...vals.filter(v => v != null), 0);
  if (!max) return null;
  const total = vals.reduce((a, v) => a + (v || 0), 0);
  return html`<div class="card pad rise" style=${{ padding: "12px 14px" }}>
    <div style=${{ display: "flex", justifyContent: "space-between", fontSize: "12.5px" }}><span class="label">${label}</span><b class="num">${fmt(total)}</b></div>
    <div style=${{ display: "grid", gridTemplateColumns: "repeat(24, minmax(0, 1fr))", gap: "2px", alignItems: "end", height: "44px", marginTop: "8px" }}>
      ${vals.map((v, i) => html`<i key=${i} title=${`${hhmm(i * 60)} · ${fmt(v || 0)}`} class="grow"
          style=${{ display: "block", height: `${Math.max(v ? 6 : 2, (v || 0) / max * 100)}%`, background: v ? color : "var(--surface-3)", borderRadius: "2px", animationDelay: `${i * 15}ms` }}></i>`)}
    </div>
    <${MetricHelp} metric=${metric} label=${label} compact=${true} method="Adds the observed hourly values on this day."/>
  </div>`;
}

function DayView({ date, nav }) {
  const { data: d, loading } = useFetch(`/api/day?date=${date}`);
  const go = to => to && nav("day/" + to);
  useEffect(() => {
    const k = e => { if (e.target.tagName === "INPUT") return; if (e.key === "ArrowLeft") go(d?.prev); if (e.key === "ArrowRight") go(d?.next); };
    addEventListener("keydown", k); return () => removeEventListener("keydown", k);
  }, [d]);
  if (!d) return html`<div class="page"><${Skel} h=${40} style=${{ margin: "18px 0", width: "50%" }}/><${Skel} h=${260}/></div>`;
  const t = d.totals || {}, n = d.sleep.last_night[0];
  const chips = [["steps", "Steps"], ["distance", "Distance"], ["active_energy", "Active energy"], ["exercise_minutes", "Active minutes"],
                 ["floors", "Floors"], ["resting_hr", "Resting HR"], ["hrv", "HRV"], ["walking_hr", "Walking HR"], ["respiration", "Respiration"],
                 ["vo2max", "VO₂ max"], ["weight", "Weight"], ["body_battery", "Body Battery"], ["stress", "Stress"]].filter(([k]) => t[k]);
  const sb = d.stress_breakdown;
  return html`<div class="page">
    <div style=${{ display: "flex", alignItems: "center", gap: "10px", marginTop: "16px" }}>
      <button class="iconbtn" disabled=${!d.prev} onClick=${() => go(d.prev)} aria-label="Previous day"><${Icon} name="chevL" size=${20}/></button>
      <div style=${{ flex: 1, minWidth: 0, textAlign: "center" }}>
        <div class="hello" style=${{ margin: 0 }}>${dayLabel(date)}</div>
        <h1 class="page-title" style=${{ fontSize: "24px" }}>${fmtDate(date)}</h1></div>
      <button class="iconbtn" disabled=${!d.next} onClick=${() => go(d.next)} aria-label="Next day"><${Icon} name="chevR" size=${20}/></button>
    </div>
    ${chips.length > 0 && html`<div class="stats rise" style=${{ marginTop: "16px" }}>${chips.map(([k, l]) => html`<div class="stat" key=${k}><div ...${press(() => nav("metric/" + k), `${l}: open`)}>
      <div class="k" style=${{ color: metaOf(k).ink }}>${l}</div><div class="v" style=${{ fontSize: "19px" }}>${fmtVal(k, t[k].value, t[k].unit)}<span class="unit">${unitOf(k, t[k].value, t[k].unit)}</span></div></div>
      <${MetricHelp} metric=${k} label=${l} compact=${true}/></div>`)}</div>`}
    <div class="section"><div><h2>Hour by hour</h2><div class="sub">←/→ keys move between days</div></div></div>
    <div class="card pad rise">${Object.keys(d.hourly).length || (d.intraday.heart_rate || []).length ? html`<${DayTimeline} d=${d} nav=${nav}/>`
      : html`<div class="muted" style=${{ fontSize: "14px" }}>No hourly data for this day.</div>`}</div>
    <div class="grid g4" style=${{ marginTop: "12px" }}>
      <${HourStrip} values=${d.hourly.distanceMeters} metric="distance" color="var(--c-lightblue)" label="Distance" fmt=${v => nf(v / 1000, 2) + " km"}/>
      <${HourStrip} values=${d.hourly.activeCalories} metric="active_energy" color="var(--c-red)" label="Active energy" fmt=${v => nf(v) + " kcal"}/>
      <${HourStrip} values=${d.hourly.exerciseMinutes} metric="exercise_minutes" color="var(--c-green)" label="Active minutes" fmt=${v => nf(v) + " min"}/>
      <${HourStrip} values=${d.hourly.floorsClimbed} metric="floors" color="var(--c-lightblue)" label="Floors" fmt=${v => nf(v)}/>
    </div>
    ${(n || sb) && html`<div class="grid g2 stack" style=${{ marginTop: "12px" }}>
      ${n && html`<div class="card pad rise"><div ...${press(() => nav("metric/sleep_seconds"), "Sleep details")}>
        <span class="label">Last night</span>
        <div class="num" style=${{ fontSize: "22px", fontWeight: 700, marginTop: "4px" }}>${`${sleepClock(n.bed)} → ${sleepClock(n.wake)}`}</div>
        <div class="muted" style=${{ fontSize: "13px" }}>${`${dur((n.asleep_min ?? n.in_bed_min) * 60)} ${n.asleep_min != null ? "asleep" : "in bed"} · ${n.source === "stages" ? "with sleep stages" : "from bedtime tracking"}`}</div></div>
        <${MetricHelp} metric="sleep_seconds" label="Last night’s sleep"/></div>`}
      ${sb && html`<div class="card pad rise"><span class="label">Stress through the day · Garmin</span>
        <div style=${{ display: "flex", height: "14px", borderRadius: "7px", overflow: "hidden", marginTop: "12px" }}>
          ${[["rest", "var(--c-lightblue)"], ["low", "var(--c-green)"], ["medium", "color-mix(in srgb, var(--c-red) 55%, var(--surface))"], ["high", "var(--c-red)"]].map(([k, c]) => sb[k] ? html`<i key=${k} title=${`${k}: ${dur(sb[k])}`} style=${{ flex: sb[k], background: c }}></i>` : "")}</div>
        <div class="muted" style=${{ fontSize: "12.5px", marginTop: "8px" }}>${["rest", "low", "medium", "high"].filter(k => sb[k]).map(k => `${k} ${dur(sb[k])}`).join(" · ") + (sb.overall != null ? ` · overall ${sb.overall}` : "")}</div><${MetricHelp} metric="stress" label="Garmin stress"/></div>`}
    </div>`}
    ${d.workouts.length > 0 && html`<div class="section"><h2>Workouts</h2></div>
      <div class="card">${d.workouts.map(w => html`<button class="row" key=${w.id} onClick=${() => nav("workout/" + w.id)}>
        <${Badge} name=${typeIcon(w.type)} color=${typeColor(w.type)} size=${30}/>
        <div class="row-main"><div style=${{ fontWeight: 600 }}>${pretty(w.type)}</div><div class="row-sub">${`${timeOf(w.start)} · ${dur(w.duration_s)}${w.distance_m ? ` · ${kmOrMiles(w.distance_m, 2)}` : ""}`}</div></div>
        <${Icon} name="chevR" size=${16}/></button>`)}</div>`}

    ${d.workouts.length > 0 && html`<${MetricKey} items=${[["workout_time", "Duration"], ["workout_distance", "Workout distance"]]}/>`}
  </div>`;
}

/* --------------------------------------------------------- calendar heatmap */
function CalendarHeat({ name, nav }) {
  const { data } = useFetch(`/api/metric?name=${name}&days=371`);
  const [sel, setSel] = useState(null);
  const m = metaOf(name);
  const byDay = useMemo(() => Object.fromEntries((data?.points || []).map(p => [p.date, p.value])), [data]);
  if (!data?.points?.length) return null;
  const end = new Date(); end.setHours(12, 0, 0, 0); end.setDate(end.getDate() + (6 - ((end.getDay() + 6) % 7)));
  const days = []; for (let i = 52 * 7 + 6; i >= 0; i--) { const d = new Date(end); d.setDate(d.getDate() - i); days.push(d); }
  const vals = Object.values(byDay).sort((a, b) => a - b), hi = vals[Math.floor(vals.length * .95)] || 1;
  const today = new Date(), fmt = v => `${fmtVal(name, v, data.unit)} ${unitOf(name, v, data.unit)}`.trim();
  const months = days.filter((d, i) => i % 7 === 0 && d.getDate() <= 7);
  return html`<div class="card pad rise">
    <div style=${{ display: "flex", justifyContent: "space-between" }}><span class="label">The last year</span><span class="dim" style=${{ fontSize: "12px" }}>darker = more · tap a day</span></div>
    <div style=${{ overflowX: "auto", marginTop: "10px" }}><div style=${{ minWidth: "640px" }}>
      <div style=${{ display: "grid", gridTemplateColumns: "repeat(53, 1fr)", fontSize: "10.5px", color: "var(--dim)", marginBottom: "4px" }}>
        ${days.filter((_, i) => i % 7 === 0).map((d, i) => html`<span key=${i}>${months.includes(d) ? d.toLocaleDateString(undefined, { month: "short" }) : ""}</span>`)}</div>
      <div class="heat">${days.map((d, i) => {
        const key = isoDay(d), v = byDay[key], future = d > today;
        return html`<i key=${key} class=${future ? "" : "hit" + (sel === key ? " on" : "")} title=${v != null ? `${key}: ${fmt(v)}` : key}
          ...${future ? {} : { onClick: () => setSel(sel === key ? null : key) }}
          style=${{ background: future ? "transparent" : v != null ? tint(m.color, Math.min(1, v / hi)) : undefined, animationDelay: `${Math.floor(i / 7) * 6}ms` }}></i>`;
      })}</div></div></div>
    <${Readout} hint="Each square is a day" action=${sel ? { label: "Open day", onClick: () => nav("day/" + sel) } : null}>
      ${sel && html`<strong style=${{ color: "var(--text)" }}>${dayLabel(sel, true)}</strong>${byDay[sel] != null ? ` · ${fmt(byDay[sel])}` : " · no data"}`}<//>
    <${MetricHelp} metric=${name} label=${metaOf(name).label || name.replace(/_/g, " ")}
      method="Each cell is the recorded daily value. Compare colour shades within this chart."/>
  </div>`;
}

/* ---------------------------------------------------------- time-of-day rhythm */
function Rhythm({ name, label }) {
  const [days, setDays] = useState(180);
  const { data } = useFetch(`/api/rhythm?name=${name}&days=${days}`);
  const [cell, setCell] = useState(null);
  const color = name === "heart_rate" ? "var(--c-red)" : metaOf(name).color;
  if (!data?.found) return null;
  const all = data.grid.flat().filter(v => v != null), lo = data.counter ? 0 : Math.min(...all), hi = Math.max(...all) || 1;
  const f = v => v == null ? null : (v - lo) / ((hi - lo) || 1);
  const unit = name === "heart_rate" ? " bpm" : name === "distance" ? " m" : name === "active_energy" ? " kcal" : name === "exercise_minutes" ? " min" : "";
  const peak = data.hours.indexOf(Math.max(...data.hours.filter(v => v != null)));
  return html`<div class="card pad rise">
    <div style=${{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: "8px", flexWrap: "wrap" }}>
      <span class="label">${label || "When it happens"}</span>
      <div class="seg">${[[90, "3M"], [180, "6M"], [365, "1Y"]].map(([v, l]) => html`<button key=${v} class=${days === v ? "on" : ""} onClick=${() => setDays(v)} style=${{ padding: "5px 12px" }}>${l}</button>`)}</div></div>
    <div class="muted" style=${{ fontSize: "13px", marginTop: "6px" }}>${`Busiest hour: ${hhmm(peak * 60)}–${hhmm(peak * 60 + 60)} · averaged over ${data.days} days`}</div>
    <div style=${{ display: "grid", gridTemplateColumns: "30px repeat(24, minmax(0, 1fr))", gap: "2px", marginTop: "12px" }}>
      ${data.grid.map((row, w) => html`<${React.Fragment} key=${w}>
        <span style=${{ fontSize: "10.5px", color: "var(--dim)", alignSelf: "center" }}>${WD[w]}</span>
        ${row.map((v, h) => html`<i key=${h} class="hit" ...${press(() => setCell(cell && cell[0] === w && cell[1] === h ? null : [w, h]), `${WD_LONG[w]} ${hhmm(h * 60)}`)}
          style=${{ display: "block", aspectRatio: "1", borderRadius: "3px", background: v == null ? "var(--surface-2)" : tint(color, f(v)),
                    boxShadow: cell && cell[0] === w && cell[1] === h ? "0 0 0 2px var(--text)" : "none", animation: "fade .5s var(--ease) both", animationDelay: `${(w * 24 + h) * 2}ms` }}></i>`)}
      <//>`)}
      <span></span>${Array.from({ length: 24 }, (_, h) => html`<span key=${h} style=${{ fontSize: "10px", color: "var(--dim)", textAlign: "center" }}>${h % 6 === 0 ? h : ""}</span>`)}
    </div>
    <${Readout} hint=${data.counter ? "Average per hour across those days" : "Average heart rate measured in each hour"}>
      ${cell && html`<strong style=${{ color: "var(--text)" }}>${`${WD_LONG[cell[0]]} ${hhmm(cell[1] * 60)}–${hhmm(cell[1] * 60 + 60)}`}</strong>${
        data.grid[cell[0]][cell[1]] == null ? " · no data" : ` · average ${nf(data.grid[cell[0]][cell[1]])}${unit}`}`}<//>
    <${MetricHelp} category=${name === "heart_rate" ? "measures" : "health"} metric=${name} label=${label || name.replace(/_/g, " ")}
      method="Each cell averages the available measurements for the same hour and weekday."/>
  </div>`;
}

/* ------------------------------------------------------------- sleep timing */
function SleepTiming({ nav }) {
  const { data } = useFetch(`/api/sleep?days=0`);
  const [box, W] = useWidth();
  const [hover, setHover] = useState(null);
  if (!data?.found) return null;
  const nights = data.nights.slice(-60);
  const lo = Math.max(0, Math.min(...nights.map(n => n.bed)) - 30), hi = Math.min(1440, Math.max(...nights.map(n => n.wake)) + 30);
  const rowH = 5, gap = 2, L = 76, R = 10, T = 18, H = T + nights.length * (rowH + gap) + 20;
  const x = m => L + ((m - lo) / (hi - lo)) * (W - L - R);
  const ticks = []; for (let m = Math.ceil(lo / 120) * 120; m <= hi; m += 120) ticks.push(m);
  const r = data.regularity, n = hover != null ? nights[hover] : null;
  const sd = v => v ? `± ${dur(v.sd * 60)}` : "";
  return html`<div class="card pad rise">
    <div style=${{ display: "flex", justifyContent: "space-between", flexWrap: "wrap", gap: "8px" }}><span class="label">Sleep timing · last ${nights.length} nights</span>
      <span class="dim" style=${{ fontSize: "12px" }}>${data.has_stages ? "stages where the watch recorded them" : "from bedtime tracking"}</span></div>
    <div class="stats" style=${{ marginTop: "12px" }}>
      ${[["Bedtime", data.bed && sleepClock(data.bed.mean), sd(data.bed)], ["Wake", data.wake && sleepClock(data.wake.mean), sd(data.wake)],
         ["Midpoint", data.midpoint && sleepClock(data.midpoint.mean), sd(data.midpoint)], ["In bed", data.in_bed && dur(data.in_bed.mean * 60), sd(data.in_bed)],
         [r?.basis ? "Bedtime regularity" : "Regularity", r ? `${r.sri}` : "—", r?.basis ? `${r.pairs} night pairs, from time in bed` : r ? `${r.pairs} night pairs` : "needs 5+ consecutive nights"]].map(([k, v, s]) => html`<div class="stat" key=${k}>
        <div class="k">${k}</div><div class="v" style=${{ fontSize: "19px" }}>${v || "—"}</div><div class="d muted">${s}</div></div>`)}
    </div>
    <div ref=${box} style=${{ marginTop: "12px" }}><svg viewBox=${`0 0 ${W} ${H}`} style=${{ width: "100%", height: H + "px", display: "block" }} onPointerLeave=${() => setHover(null)}>
      ${ticks.map(m => html`<g key=${m}><line x1=${x(m)} x2=${x(m)} y1=${T - 4} y2=${H - 18} stroke="var(--outline)"/>
        <text x=${x(m)} y=${H - 4} text-anchor="middle" font-size="10.5" fill="var(--dim)">${sleepClock(m)}</text></g>`)}
      ${nights.map((nt, i) => { const y = T + i * (rowH + gap); return html`<g key=${nt.night} style=${{ cursor: "pointer" }}
          onPointerEnter=${() => setHover(i)} onClick=${() => nav("day/" + nt.night)}>
        <rect x=${L - 72} y=${y - 1} width=${W - R - L + 72} height=${rowH + 2} fill=${hover === i ? "var(--surface-2)" : "transparent"}/>
        ${i % 7 === 0 && html`<text x=${L - 8} y=${y + rowH} text-anchor="end" font-size="10" fill="var(--dim)">${new Date(nt.night + "T12:00").toLocaleDateString(undefined, { day: "numeric", month: "short" })}</text>`}
        ${nt.segments.map((sg, k) => html`<rect key=${k} x=${x(sg.from)} y=${y} width=${Math.max(1, x(sg.to) - x(sg.from))} height=${rowH} rx="1.5"
            fill=${(STAGE[sg.stage] || STAGE.InBed)[1]} style=${{ animation: "fade .4s var(--ease) both", animationDelay: `${i * 8}ms` }}/>`)}</g>`; })}
    </svg></div>
    <${Readout} hint="Each row is a night, oldest at the top · tap one to open that day">
      ${n && html`<strong style=${{ color: "var(--text)" }}>${dayLabel(n.night, true)}</strong>${` · ${sleepClock(n.bed)} → ${sleepClock(n.wake)} · ${dur((n.asleep_min ?? n.in_bed_min) * 60)} ${n.asleep_min != null ? "asleep" : "in bed"}`}`}<//>
    ${data.regularity_months.length > 1 && html`<div class="muted" style=${{ fontSize: "12.5px", marginTop: "10px", lineHeight: 1.5 }}>
      ${`Regularity by month: ${data.regularity_months.slice(-6).map(x => `${new Date(x.month + "-15").toLocaleDateString(undefined, { month: "short" })} ${Math.round(x.sri)}`).join(" · ")}. `}
      <span class="dim">Sleep Regularity Index: how likely you are to be asleep (or awake) at the same clock time on consecutive days, −100 to 100. In a large UK study, more regular sleepers had a lower risk of death than less regular ones — a stronger link than sleep length.</span></div>`}
    <${MetricKey} items=${[["sleep_timing", "Bedtime, wake time and midpoint"], ["regularity", "Sleep regularity"],
      ["sleep_seconds", "Recorded sleep duration", { category: "health" }]]}/>
  </div>`;
}

/* ------------------------------------------------------------- week recap */
function WeekTile({ m: raw, days, nav, i }) {
  const whole = raw.how === "per_day" && raw.key !== "distance", r = v => v == null ? v : whole ? Math.round(v) : v;
  const m = { ...raw, value: r(raw.value), usual: r(raw.usual) };
  const meta = metaOf(m.key), daily = m.daily, max = Math.max(...daily.filter(v => v != null), 0) || 1;
  const min = m.how === "mean" ? Math.min(...daily.filter(v => v != null)) : 0, span = (max - min) || 1;
  const chip = m.pct == null ? null : html`<span class="num" style=${{ fontSize: "12px", fontWeight: 650, padding: "2px 7px", borderRadius: "999px", whiteSpace: "nowrap", flex: "none",
      color: m.favourable == null ? "var(--muted)" : m.favourable ? "var(--c-green-ink)" : "var(--c-red-ink)",
      background: m.favourable == null ? "var(--surface-2)" : m.favourable ? "color-mix(in srgb, var(--c-green) 14%, transparent)" : "color-mix(in srgb, var(--c-red) 14%, transparent)" }}>
      ${`${m.pct > 0 ? "+" : ""}${Math.round(m.pct)} %`}</span>`;
  return html`<div class="card pad rise" style=${{ animationDelay: `${i * 40}ms` }}>
    <div style=${{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: "8px" }}>
      <button class="label linkish" onClick=${() => nav("metric/" + m.key)} style=${{ color: meta.ink }}>${m.label}</button>${chip}</div>
    <div style=${{ marginTop: "6px" }}><span class="num" style=${{ fontSize: "24px", fontWeight: 700 }}>${fmtVal(m.key, m.value, m.unit)}</span>
      <span class="unit muted" style=${{ marginLeft: "4px" }}>${`${unitOf(m.key, m.value, m.unit)}${m.how === "per_day" ? " a day" : ""}`}</span></div>
    <div class="muted" style=${{ fontSize: "12.5px" }}>${m.usual != null ? `usual ${fmtVal(m.key, m.usual, m.unit)} ${unitOf(m.key, m.usual, m.unit)}` : `${m.days} day${m.days === 1 ? "" : "s"} of data`}</div>
    <div style=${{ display: "grid", gridTemplateColumns: "repeat(7, minmax(0, 1fr))", gap: "4px", alignItems: "end", height: "46px", marginTop: "10px" }}>
      ${daily.map((v, j) => html`<i key=${j} class="grow hit" title=${`${WD[j]}: ${v != null ? fmtVal(m.key, v, m.unit) + " " + unitOf(m.key, v, m.unit) : "no data"}`}
          ...${press(() => nav("day/" + days[j]), `${WD[j]}: open day`)}
          style=${{ display: "block", height: `${v == null ? 6 : Math.max(10, m.how === "mean" ? 25 + (v - min) / span * 75 : v / max * 100)}%`,
                    background: v == null ? "var(--surface-3)" : meta.color, borderRadius: "3px", animationDelay: `${j * 30}ms`, cursor: "pointer" }}></i>`)}
    </div>
    <div style=${{ display: "grid", gridTemplateColumns: "repeat(7, minmax(0, 1fr))", fontSize: "10px", color: "var(--dim)", textAlign: "center", marginTop: "3px" }}>
      ${WD.map(d => html`<span key=${d}>${d[0]}</span>`)}</div>
    <${MetricHelp} metric=${m.key} label=${m.label} comparison=${m.usual == null ? undefined :
      `Usual week · ${fmtVal(m.key, m.usual, m.unit)} ${unitOf(m.key, m.usual, m.unit)}`} compact=${true}/>
  </div>`;
}

function WeekView({ start, nav }) {
  const { data: d } = useFetch(`/api/week${start ? `?start=${start}` : ""}`);
  const go = to => to && nav("week/" + to);
  useEffect(() => {
    const k = e => { if (e.target.tagName === "INPUT") return; if (e.key === "ArrowLeft") go(d?.prev); if (e.key === "ArrowRight") go(d?.next); };
    addEventListener("keydown", k); return () => removeEventListener("keydown", k);
  }, [d]);
  if (!d) return html`<div class="page"><${Skel} h=${40} style=${{ margin: "18px 0", width: "50%" }}/><${Skel} h=${160}/><div class="grid g3" style=${{ marginTop: "12px" }}>${[0, 1, 2].map(i => html`<${Skel} key=${i} h=${150}/>`)}</div></div>`;
  if (d.error) return html`<div class="page"><div class="card pad muted" style=${{ marginTop: "20px" }}>That week couldn't be shown.</div></div>`;
  const a = new Date(d.start + "T12:00"), b = new Date(d.end + "T12:00");
  const fmt = new Intl.DateTimeFormat(undefined, { day: "numeric", month: "short", year: "numeric" });
  const title = fmt.formatRange ? fmt.formatRange(a, b) : `${fmt.format(a)} – ${fmt.format(b)}`;
  const dot = f => f == null ? "var(--dim)" : f ? "var(--c-green)" : "var(--c-red)";
  const L = d.load, maxLoad = L ? Math.max(...L.daily.filter(v => v != null), 1) : 1;
  return html`<div class="page">
    <div style=${{ display: "flex", alignItems: "center", gap: "10px", marginTop: "16px" }}>
      <button class="iconbtn" disabled=${!d.prev} onClick=${() => go(d.prev)} aria-label="Previous week"><${Icon} name="chevL" size=${20}/></button>
      <div style=${{ flex: 1, minWidth: 0, textAlign: "center" }}>
        <div class="hello" style=${{ margin: 0 }}>${d.partial ? "This week so far" : "Week in review"}</div>
        <h1 class="page-title" style=${{ fontSize: "24px" }}>${title}</h1></div>
      <button class="iconbtn" disabled=${!d.next} onClick=${() => go(d.next)} aria-label="Next week"><${Icon} name="chevR" size=${20}/></button>
    </div>
    <div class="card pad rise" style=${{ marginTop: "16px" }}>
      <span class="label">What stood out</span>
      ${d.sentences.length ? html`<div style=${{ marginTop: "8px" }}>${d.sentences.map((x, i) => {
          const to = x.day ? "day/" + x.day : x.workout ? "workout/" + x.workout : x.metric ? "metric/" + x.metric : null;
          return html`<div key=${i} class=${to ? "tap" : ""} ...${to ? press(() => nav(to), x.text) : {}}
              style=${{ display: "flex", gap: "10px", alignItems: "baseline", padding: "8px 0", borderTop: i ? "1px solid var(--outline)" : 0, fontSize: "14px", lineHeight: 1.45 }}>
            <i style=${{ width: "8px", height: "8px", borderRadius: "50%", background: dot(x.favourable), flex: "none", transform: "translateY(-1px)" }}></i>
            <span style=${{ flex: 1 }}>${x.text}</span>${to && html`<${Icon} name="chevR" size=${14}/>`}</div>`; })}</div>`
        : html`<div class="muted" style=${{ fontSize: "14px", marginTop: "8px" }}>Nothing moved much from your usual this week.</div>`}
      <div class="dim" style=${{ fontSize: "12px", marginTop: "8px" }}>Written by fixed rules from your own numbers. "Usual" is the middle value of the previous 8 weeks that have data.</div>
    </div>
    <div class="grid g3" style=${{ marginTop: "12px" }}>${d.metrics.map((m, i) => html`<${WeekTile} key=${m.key} m=${m} days=${d.days} nav=${nav} i=${i}/>`)}</div>
    ${L && html`<div class="section"><h2>Training</h2></div>
      <div class="card pad rise">
        <div class="stats">${[["Effort", nf(L.effort), "zone minutes × zone"], ["Long-term load", nf(L.fitness, 1), L.fitness_change != null ? `${L.fitness_change >= 0 ? "+" : ""}${nf(L.fitness_change, 1)} this week` : ""],
            ["Short-term load", nf(L.fatigue, 1), "7-day average"], ["Balance", signed(L.form, 1), "before the last day's training"]].map(([k, v, sub]) => html`<div class="stat" key=${k}>
          <div class="k">${k}</div><div class="v" style=${{ fontSize: "19px" }}>${v}</div><div class="d muted">${sub}</div></div>`)}</div>
        <div style=${{ display: "grid", gridTemplateColumns: "repeat(7, minmax(0, 1fr))", gap: "6px", alignItems: "end", height: "60px", marginTop: "14px" }}>
          ${L.daily.map((v, j) => html`<i key=${j} class="grow" title=${`${WD[j]}: effort ${v ?? 0}`} style=${{ display: "block", height: `${v ? Math.max(8, v / maxLoad * 100) : 4}%`,
              background: v ? "var(--c-red)" : "var(--surface-3)", borderRadius: "3px", animationDelay: `${j * 30}ms` }}></i>`)}</div>
        <div style=${{ display: "grid", gridTemplateColumns: "repeat(7, minmax(0, 1fr))", fontSize: "10.5px", color: "var(--dim)", textAlign: "center", marginTop: "4px" }}>${WD.map(x => html`<span key=${x}>${x}</span>`)}</div>
        <${MetricKey} items=${LOAD_METRICS}/>
      </div>`}
    ${d.workouts.length > 0 && html`<div class="section"><h2>Workouts</h2><span class="dim" style=${{ fontSize: "12.5px" }}>${d.by_type.map(t => `${t.count} ${pretty(t.type).toLowerCase()}`).join(" · ")}</span></div>
      <div class="card">${d.workouts.map(w => html`<button class="row" key=${w.id} onClick=${() => nav("workout/" + w.id)}>
        <${Badge} name=${typeIcon(w.type)} color=${typeColor(w.type)} size=${30}/>
        <div class="row-main"><div style=${{ fontWeight: 600 }}>${pretty(w.type)}</div>
          <div class="row-sub">${`${new Date(w.start.replace(" ", "T")).toLocaleDateString(undefined, { weekday: "short" })} ${timeOf(w.start)} · ${dur(w.duration_s)}${w.left_out ? " (left out of totals)" : ""}${w.distance_m ? ` · ${kmOrMiles(w.distance_m, 2)}` : ""}${w.avg_hr ? ` · ${Math.round(w.avg_hr)} bpm` : ""}`}</div></div>
        <${Icon} name="chevR" size=${16}/></button>`)}</div>`}
    ${d.sleep && html`<div class="section"><h2>Sleep timing</h2></div>
      <div class="card pad rise"><div class="stats">${[["Bedtime", sleepClock(d.sleep.bed), "average"], ["Wake", sleepClock(d.sleep.wake), "average"],
          ["Bedtime spread", d.sleep.bed_spread >= 60 ? `${Math.floor(d.sleep.bed_spread / 60)}h ${String(d.sleep.bed_spread % 60).padStart(2, "0")}m` : `${d.sleep.bed_spread} min`, "earliest to latest"], ["Nights", d.sleep.nights, "with sleep data"]].map(([k, v, sub]) => html`<div class="stat" key=${k}>
        <div class="k">${k}</div><div class="v" style=${{ fontSize: "19px" }}>${v}</div><div class="d muted">${sub}</div></div>`)}</div></div>`}
    <${MetricKey} items=${[...d.workouts.length ? [["workout_time", "Workout time"], ["workout_distance", "Distance"],
      ["heart_rate", "Workout heart rate"], ["count", "Workout count"]] : [],
      ...d.sleep ? [["sleep_timing", "Sleep timing"], ["coverage", "Nights with sleep data"]] : []]}/>
    <div class="dim" style=${{ fontSize: "12px", textAlign: "center", margin: "18px 0 4px" }}>←/→ keys move between weeks · tap a day's bar to open it</div>
  </div>`;
}

/* ------------------------------------------------------------- sleep stages */
const STAGES = [["deep", "Deep", "var(--c-blue)"], ["light", "Core / light", "var(--c-lightblue)"], ["rem", "REM", "var(--c-green)"], ["awake", "Awake", "var(--c-red)"]];
const LEVEL = { Awake: 0, AsleepREM: 1, AsleepCore: 2, AsleepDeep: 3 };

function Hypnogram({ n }) {
  const [box, W] = useWidth();
  const segs = n.segments, lo = Math.min(...segs.map(s => s.from)), hi = Math.max(...segs.map(s => s.to));
  const L = 64, R = 8, T = 6, row = 22, H = T + 4 * row + 22;
  const x = m => L + ((m - lo) / ((hi - lo) || 1)) * (W - L - R), y = st => T + LEVEL[st] * row;
  const ticks = []; for (let m = Math.ceil(lo / 60) * 60; m <= hi; m += (hi - lo > 480 ? 120 : 60)) ticks.push(m);
  const steps = segs.slice(1).map((s, i) => [segs[i], s]).filter(([a, b]) => Math.abs(b.from - a.to) < 2 && a.stage !== b.stage);
  return html`<div ref=${box} style=${{ marginTop: "12px" }}><svg viewBox=${`0 0 ${W} ${H}`} style=${{ width: "100%", height: H + "px", display: "block" }}
      role="img" aria-label=${`Sleep stages through the night of ${n.night}`}>
    ${["Awake", "REM", "Core", "Deep"].map((l, i) => html`<g key=${l}><line x1=${L} x2=${W - R} y1=${T + i * row + row / 2} y2=${T + i * row + row / 2} stroke="var(--outline)" stroke-dasharray="2 4"/>
      <text x=${L - 8} y=${T + i * row + row / 2 + 4} text-anchor="end" font-size="11" fill="var(--dim)">${l}</text></g>`)}
    ${ticks.map(m => html`<text key=${m} x=${x(m)} y=${H - 4} text-anchor="middle" font-size="10.5" fill="var(--dim)">${sleepClock(m)}</text>`)}
    ${steps.map(([a, b], i) => html`<line key=${"v" + i} x1=${x(b.from)} x2=${x(b.from)} y1=${y(a.stage) + row / 2} y2=${y(b.stage) + row / 2}
        stroke="var(--muted)" stroke-opacity=".35" stroke-width="1"/>`)}
    ${segs.map((s, i) => { const st = STAGE[s.stage]; return html`<rect key=${i} x=${x(s.from)} width=${Math.max(1.5, x(s.to) - x(s.from))} y=${y(s.stage) + 4} height=${row - 8} rx="3"
        fill=${st[1]} style=${{ animation: "fade .45s var(--ease) both", animationDelay: `${i * 12}ms` }}><title>${`${st[0]} ${sleepClock(s.from)}–${sleepClock(s.to)}`}</title></rect>`; })}
  </svg></div>`;
}

function SleepStages() {
  const { data } = useFetch(`/api/sleep?days=0`);
  const [box, W] = useWidth();
  const [sel, setSel] = useState(null);
  const nights = data?.stage_nights || [];
  if (!nights.length) return null;
  const i = sel ?? nights.length - 1, n = nights[i];
  const total = nt => STAGES.reduce((a, [k]) => a + (nt[k] || 0), 0);
  const asleep = nt => nt.deep + nt.light + nt.rem;
  const max = Math.max(...nights.map(total)), H = 150, B = 20, slot = W / nights.length, bw = Math.min(34, slot * .7);
  const hm = m => m >= 60 ? `${Math.floor(m / 60)}h ${String(m % 60).padStart(2, "0")}m` : `${m}m`;
  const pct = (nt, k) => asleep(nt) ? Math.round(nt[k] / asleep(nt) * 100) : 0;
  const avg = k => Math.round(nights.reduce((a, nt) => a + nt[k], 0) / Math.max(1, nights.reduce((a, nt) => a + asleep(nt), 0)) * 100);
  const short = iso => new Date(iso + "T12:00").toLocaleDateString(undefined, { day: "numeric", month: "short" });
  const sources = [...new Set(nights.map(nt => nt.source))].join(" and ");
  return html`<div class="card pad rise">
    <div style=${{ display: "flex", justifyContent: "space-between", flexWrap: "wrap", gap: "8px" }}>
      <span class="label">${`Sleep stages · ${nights.length} night${nights.length === 1 ? "" : "s"}`}</span>
      <span class="dim" style=${{ fontSize: "12px" }}>${`from ${sources} · tap a night`}</span></div>
    <div style=${{ display: "flex", gap: "12px", flexWrap: "wrap", fontSize: "12px", marginTop: "8px" }} class="muted">
      ${STAGES.map(([k, l, c]) => html`<span key=${k} style=${{ display: "inline-flex", alignItems: "center", gap: "5px" }}><i style=${{ width: "10px", height: "10px", borderRadius: "3px", background: c, display: "inline-block" }}></i>${l}</span>`)}</div>
    <div ref=${box} style=${{ marginTop: "10px" }}><svg viewBox=${`0 0 ${W} ${H}`} style=${{ width: "100%", height: H + "px", display: "block" }} role="img" aria-label="Minutes in each sleep stage per night">
      ${nights.map((nt, j) => { let acc = 0; const cx = slot * j + slot / 2, on = j === i;
        return html`<g key=${nt.night} style=${{ cursor: "pointer" }} onClick=${() => setSel(j)}>
          <rect x=${cx - slot / 2} width=${slot} y="0" height=${H} fill=${on ? "var(--surface-2)" : "transparent"} rx="6"/>
          ${STAGES.map(([k, , c]) => { const h = (nt[k] || 0) / max * (H - B - 6); const yy = H - B - acc - h; acc += h;
            return h > 0 ? html`<rect key=${k} class="grow" x=${cx - bw / 2} width=${bw} y=${yy} height=${Math.max(0, h - 1)} rx="2" fill=${c}
              opacity=${on ? 1 : .55} style=${{ animationDelay: `${j * 30}ms`, transition: "opacity .15s" }}/>` : ""; })}
          ${(on || j === 0 || j === nights.length - 1) && html`<text x=${cx} y=${H - 5} text-anchor="middle" font-size="10.5" fill=${on ? "var(--text)" : "var(--dim)"}>${short(nt.night)}</text>`}
        </g>`; })}
    </svg></div>
    <div style=${{ display: "flex", justifyContent: "space-between", alignItems: "baseline", gap: "8px", flexWrap: "wrap", marginTop: "12px" }}>
      <strong>${dayLabel(n.night, true)}</strong>
      <span class="muted" style=${{ fontSize: "13px" }}>${`${hm(asleep(n))} asleep · ${n.source}`}</span></div>
    <div class="stats" style=${{ marginTop: "10px" }}>
      ${STAGES.map(([k, l, c]) => html`<div class="stat" key=${k}>
        <div class="k" style=${{ color: c.replace(")", "-ink)") }}>${l}</div>
        <div class="v" style=${{ fontSize: "19px" }}>${k === "awake" ? hm(n[k]) : pct(n, k) + " %"}</div>
        <div class="d muted">${k === "awake" ? "awake in the night" : n.target?.[k] ? `${hm(n[k])} · aim ${n.target[k][0]}–${n.target[k][1]} %` : hm(n[k])}</div></div>`)}
    </div>
    ${n.target && html`<div class="dim" style=${{ fontSize: "12px", marginTop: "6px" }}>"Aim" ranges are Garmin's own targets for each stage.</div>`}
    ${n.segments ? html`<${Hypnogram} key=${n.night} n=${n}/>`
      : html`<div class="dim" style=${{ fontSize: "12.5px", marginTop: "10px" }}>Garmin sends the total for each stage, not when in the night it happened, so there's no timeline for this night.</div>`}
    ${nights.length > 1 && html`<div class="muted" style=${{ fontSize: "12.5px", marginTop: "10px", lineHeight: 1.5 }}>
      ${`Across these nights: deep ${avg("deep")} %, core/light ${avg("light")} %, REM ${avg("rem")} % of sleep. `}
      <span class="dim">Watches estimate stages from movement and heart rate, so treat single nights loosely; they agree with lab sleep studies better on totals than on minute-by-minute stages.</span></div>`}
    <${MetricHelp} category="measures" metric="sleep_stages" label="Sleep stages"
      comparison=${n.target ? "The stage ranges shown are Garmin’s own targets." : undefined}/>
  </div>`;
}

/* ------------------------------------------------------- weekly HRV (Plews) */
const median = xs => { const a = [...xs].sort((p, q) => p - q), m = a.length >> 1; return a.length ? (a.length % 2 ? a[m] : (a[m - 1] + a[m]) / 2) : null; };

function HrvWeekly({ weekly }) {
  const [span, setSpan] = useState(365);
  const [box, W] = useWidth();
  const from = span ? isoDay(new Date(Date.now() - span * 864e5)) : "0000";
  const picker = usePicker((weekly || []).filter(w => w.week >= from).length, { resetKey: span });
  if (!weekly || weekly.length < 4) return null;
  const sel = picker.shown;
  const now = new Date(), thisWeek = mondayOf(now);
  const wk = weekly.filter(w => w.week >= from);
  if (wk.length < 2) return null;
  // "Usual" only uses weeks from the same device as the last full week.
  const full = weekly.filter(w => w.week < thisWeek), done = full.filter(w => w.src === full[full.length - 1].src), base = done.slice(-27, -1);
  const usualMean = median(base.map(w => w.mean)), usualCv = median(base.map(w => w.cv));
  const t = iso => new Date(iso + "T12:00").getTime(), t0 = t(wk[0].week), t1 = Math.max(t(wk[wk.length - 1].week), t0 + 864e5);
  const L = 40, R = 10, T1 = 22, H1 = 110, gapY = 24, H2 = 70, B = 20, H = T1 + H1 + gapY + H2 + B;
  const x = iso => L + ((t(iso) - t0) / (t1 - t0)) * (W - L - R);
  const lo = Math.min(...wk.map(w => w.mean)) * .9, hi = Math.max(...wk.map(w => w.mean)) * 1.05, cvHi = Math.max(...wk.map(w => w.cv), usualCv || 0) * 1.1;
  const y1 = v => T1 + H1 - ((v - lo) / (hi - lo)) * H1, top2 = T1 + H1 + gapY, y2 = v => top2 + H2 - (v / cvHi) * H2;
  const bw = Math.max(2, Math.min(12, (W - L - R) / ((t1 - t0) / (7 * 864e5) + 1) * .6));
  const line = []; wk.forEach((w, i) => { const gap = i && (t(w.week) - t(wk[i - 1].week) > 21 * 864e5 || w.src !== wk[i - 1].src); line.push(`${i && !gap ? "L" : "M"}${x(w.week).toFixed(1)},${y1(w.mean).toFixed(1)}`); });
  const s = sel != null ? wk[sel] : null;
  const xs = wk.map(w => x(w.week)), at = e => { const r = e.currentTarget.getBoundingClientRect(); return nearest(xs, (e.clientX - r.left) / r.width * W); };
  const short = iso => new Date(iso + "T12:00").toLocaleDateString(undefined, { day: "numeric", month: "short", year: span && span <= 365 ? undefined : "2-digit" });
  const say = w => `Week of ${short(w.week)}${w.week >= thisWeek ? " (so far)" : ""} · average ${w.mean} ms · variation ${w.cv.toFixed(1)} % · ${w.n} readings · ${w.src === "garmin" ? "Garmin" : "Apple"}`;
  const last = done[done.length - 1];
  let read = null;
  if (last && usualMean && base.length >= 8) {
    const r = last.mean / usualMean, level = r > 1.05 ? "higher" : r < .95 ? "lower" : "usual", jumpy = last.cv > usualCv * 1.2;
    read = `Last full week (from ${short(last.week)}): average ${last.mean} ms against your usual ${Math.round(usualMean)}, variation ${last.cv.toFixed(1)} % against ${usualCv.toFixed(1)} %. ` +
      (level === "lower" && jumpy ? "Lower and more up-and-down than usual — in athletes this pattern often came with accumulated fatigue, illness or stress."
       : level === "lower" ? "Lower than usual, though fairly steady through the week."
       : jumpy ? `${level === "higher" ? "Higher" : "About usual"} on average, but more up-and-down than usual.`
       : `${level === "higher" ? "Higher than usual" : "About usual"} and steady — the pattern linked with coping well with training and stress.`);
  }
  return html`<div class="card pad rise">
    <div style=${{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: "8px", flexWrap: "wrap" }}>
      <span class="label">Week by week</span>
      <div class="seg">${[[182, "6M"], [365, "1Y"], [0, "All"]].map(([v, l]) => html`<button key=${l} class=${span === v ? "on" : ""} onClick=${() => setSpan(v)} style=${{ padding: "5px 12px" }}>${l}</button>`)}</div></div>
    ${read && html`<div class="muted" style=${{ fontSize: "13px", marginTop: "8px", lineHeight: 1.5 }}>${read}</div>`}
    <${PickBar} picker=${picker}>${s && say(s)}<//>
    <div ref=${box}><svg viewBox=${`0 0 ${W} ${H}`} style=${{ height: H + "px", display: "block", touchAction: "pan-y" }}
        class="chart hit" ...${sliderProps(picker, "Weekly HRV average and its variation. Arrow keys move one week.", say(wk[picker.sel ?? wk.length - 1]))} ...${picker.on(at)}>
      <text x=${L} y=${T1 - 10} font-size="10.5" fill="var(--c-blue-ink)">Weekly average · ms</text>
      ${[lo, (lo + hi) / 2, hi].map((v, i) => html`<g key=${"a" + i}><line x1=${L} x2=${W - R} y1=${y1(v)} y2=${y1(v)} stroke="var(--outline)"/>
        <text x=${L - 6} y=${y1(v) + 4} text-anchor="end" font-size="10.5" fill="var(--dim)">${Math.round(v)}</text></g>`)}
      ${usualMean && html`<line x1=${L} x2=${W - R} y1=${y1(usualMean)} y2=${y1(usualMean)} stroke="var(--c-blue)" stroke-dasharray="4 4" opacity=".6"/>`}
      <path class="draw" pathLength="1" key=${"l" + span} d=${line.join("")} fill="none" stroke="var(--c-blue)" stroke-width="2" stroke-linejoin="round"/>
      ${wk.map((w, i) => html`<circle key=${w.week} cx=${x(w.week)} cy=${y1(w.mean)} r=${sel === i ? 4.5 : 2.5} fill=${w.week >= thisWeek ? "var(--surface)" : "var(--c-blue)"} stroke="var(--c-blue)" stroke-width="1.5"/>`)}
      <text x=${L} y=${top2 - 8} font-size="10.5" fill="var(--c-lightblue-ink)">Variation within the week · CV %</text>
      <line x1=${L} x2=${W - R} y1=${top2 + H2} y2=${top2 + H2} stroke="var(--outline)"/>
      ${usualCv && html`<line x1=${L} x2=${W - R} y1=${y2(usualCv)} y2=${y2(usualCv)} stroke="var(--c-lightblue)" stroke-dasharray="4 4"/>
        <text x=${L - 6} y=${y2(usualCv) + 4} text-anchor="end" font-size="10.5" fill="var(--dim)">${usualCv.toFixed(0)}</text>`}
      ${wk.map((w, i) => html`<rect key=${w.week} class="grow" x=${x(w.week) - bw / 2} width=${bw} y=${y2(w.cv)} height=${top2 + H2 - y2(w.cv)} rx="1.5"
          fill=${usualCv && w.n >= 4 && w.cv > usualCv * 1.5 ? "var(--c-red)" : "var(--c-lightblue)"} opacity=${sel == null || sel === i ? 1 : .45}
          style=${{ animationDelay: `${i * 8}ms`, transition: "opacity .15s" }}/>`)}
      ${[wk[0], wk[wk.length - 1]].map((w, i) => html`<text key=${"d" + i} x=${x(w.week)} y=${H - 4} text-anchor=${i ? "end" : "start"} font-size="10.5" fill="var(--dim)">${short(w.week)}</text>`)}
    </svg></div>
    <div class="dim" style=${{ fontSize: "12px", marginTop: "4px", lineHeight: 1.5 }}>Dashed lines: your usual (median of the previous 26 weeks with readings). Red bars: variation 1.5× your usual (weeks with 4+ readings). Hollow dot: this week so far.</div>
    <div class="dim" style=${{ fontSize: "12px", marginTop: "8px", lineHeight: 1.5 }}>Each week's HRV is averaged on a log scale and its variation is the coefficient of variation of those log values — the weekly pair sports scientists track (Plews et al. 2012, 2013). That work used RMSSD. Garmin measures RMSSD overnight; Apple Watch measures SDNN at varying times of day, so expect more noise. The line breaks when you switch devices, and they're never compared. The 1.5× cut-off for red bars is this app's choice.</div>
    <${MetricHelp} metric="hrv" label="Weekly heart rate variability"/>
    <${MetricHelp} category="measures" metric="hrv_variation" label="Variation within the week"/>
  </div>`;
}

/* -------------------------------------------------------------- training load */
const LOAD_METRICS = [["effort", "Training effort"], ["long_load", "Long-term load"],
  ["short_load", "Short-term load"], ["balance", "Balance"], ["coverage", "Heart-rate coverage"]];
const SPORT_LABEL = { running: "Running", cycling: "Cycling", swimming: "Swimming", other: "Other" };
const HOW = { samples: "every heart-rate sample", average: "average heart rate (estimate)", "no heart rate": "no heart rate, so no effort", "left out": "left out" };

/* Why a session looks wrong, and the person's choice about it. */
function CountChoice({ s, onSaved }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const choose = async counting => {
    setBusy(true); setError(null);
    const r = await postJson("/api/activity-note", { id: s.id, counting });
    setBusy(false);
    if (r.ok) onSaved(); else setError(r.message);
  };
  return html`<div style=${{ marginTop: "6px" }}>
    <div style=${{ fontSize: "12.5px", lineHeight: 1.45 }}>${s.choice === "include" ? "You chose to count this." : s.choice === "exclude" ? "You chose to leave this out." : s.flag?.reason}</div>
    <div style=${{ display: "flex", gap: "8px", flexWrap: "wrap", marginTop: "6px" }}>
      <button class="btn outline sm" disabled=${busy} onClick=${() => choose(s.included ? "exclude" : "include")}>${s.included ? "Leave it out" : "Count it"}</button>
      ${s.choice && html`<button class="btn ghost sm" disabled=${busy} onClick=${() => choose("auto")}>Undo my choice</button>`}
    </div>
    ${error && html`<div role="alert" style=${{ color: "var(--watch)", fontSize: "12.5px", marginTop: "4px" }}>${error}</div>`}
  </div>`;
}

/* Each session's part in one day's effort. */
function DayWorking({ date, sport, version, nav, onSaved }) {
  const { data } = useFetch(`/api/load/day?date=${date}${sport ? `&sport=${sport}` : ""}&v=${version}`);
  if (!data || data.date !== date) return html`<div class="muted" style=${{ fontSize: "13px", padding: "8px 0" }}>Loading…</div>`;
  return html`<div style=${{ borderTop: "1px solid var(--outline)", marginTop: "8px", paddingTop: "8px" }}>
    <div style=${{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: "8px" }}>
      <strong style=${{ fontSize: "13.5px" }}>${`${dayLabel(date, true)}: effort ${nf(data.points)}`}</strong>
      <button class="btn ghost sm" onClick=${() => nav("day/" + date)}>Open day</button></div>
    ${!data.sessions.length && html`<div class="muted" style=${{ fontSize: "13px" }}>No workouts${sport ? " in this sport" : ""}.</div>`}
    ${data.sessions.map(s => html`<div key=${s.id} style=${{ padding: "8px 0", fontSize: "13px" }}>
      <div style=${{ display: "flex", gap: "8px", justifyContent: "space-between" }}>
        <button class="linkish" style=${{ color: "var(--primary-ink)", fontWeight: 600, fontSize: "inherit", textAlign: "left" }} onClick=${() => nav("workout/" + s.id)}>${s.title}</button>
        <span class="num" style=${{ fontWeight: 700 }}>${s.points == null ? "—" : nf(s.points)}</span></div>
      <div class="muted" style=${{ fontSize: "12.5px" }}>${`${dur(s.seconds)} · ${HOW[s.how]}${s.overlap_s > 59 ? ` · ${dur(s.overlap_s)} already counted in another session` : ""}`}</div>
      ${(s.flag || s.choice) && html`<${CountChoice} s=${s} onSaved=${onSaved}/>`}
    </div>`)}
  </div>`;
}

function LoadChart({ nav, sport }) {
  const [days, setDays] = useState(180);
  const [version, setVersion] = useState(0);
  const { data, loading } = useFetch(`/api/load?days=${days}${sport ? `&sport=${sport}` : ""}&v=${version}`);
  const [box, W] = useWidth();
  const [showFlagged, setShowFlagged] = useState(false);
  const all = data?.series || [];
  const picker = usePicker(all.length, { resetKey: `${sport}|${all[0]?.date}|${all.length}` });
  if (!data || data.error) return null;
  const c = data.coverage || {}, limits = data.max_hr || {}, limit = sport ? limits[sport] : limits.running;
  const title = sport ? `${SPORT_LABEL[sport]} load` : "Training load";
  if (!data.found) return html`<div class="card pad rise"><span class="label">${title}</span>
    <div class="display" style=${{ fontSize: "17px", fontWeight: 600, margin: "8px 0 4px" }}>Not enough data</div>
    <div class="muted" style=${{ fontSize: "13px", lineHeight: 1.5 }}>${!c.sessions ? "This appears after your first workout with heart rate."
      : Object.values(limits).every(l => !l.bpm) ? "Load needs your maximum heart rate. It's used once Garmin Connect has it, or when two workouts reach nearly the same peak."
      : "None of your workouts have heart rate yet."}</div></div>`;
  const S = data.series, last = S[S.length - 1], idx = picker.shown, pin = picker.sel, p = idx != null ? S[idx] : last;
  const L = 40, R = 10, T = 12, h1 = 130, y2 = T + h1 + 34, h2 = 44, y3 = y2 + h2 + 26, h3 = 46, H = y3 + h3 + 22;
  const top = Math.max(10, ...S.map(q => Math.max(q.fitness, q.fatigue))), most = Math.max(1, ...S.map(q => q.load)), bal = Math.max(5, ...S.map(q => Math.abs(q.form)));
  const x = i => L + i / Math.max(1, S.length - 1) * (W - L - R), y = v => T + (1 - v / top) * h1, yb = v => y2 + h2 / 2 - v / bal * h2 / 2, ye = v => y3 + h3 - v / most * h3;
  const line = k => S.map((q, i) => `${i ? "L" : "M"}${x(i).toFixed(1)},${y(q[k]).toFixed(1)}`).join("");
  const area = S.map((q, i) => `${i ? "L" : "M"}${x(i).toFixed(1)},${yb(q.form).toFixed(1)}`).join("") + `L${x(S.length - 1)},${yb(0)}L${x(0)},${yb(0)}Z`;
  const xs = S.map((_, i) => x(i));                // one point a day, so this is a real time axis
  const at = e => { const r = e.currentTarget.getBoundingClientRect(); return nearest(xs, (e.clientX - r.left) / r.width * W); };
  const find = d => S.findIndex(q => q.date >= d);
  const shades = (data.building || []).map(b => [Math.max(0, find(b.from)), b.until > last.date ? S.length - 1 : find(b.until)]).filter(([a, b]) => b > a);
  const reload = () => setVersion(v => v + 1);
  const flagged = data.flagged || [], out = flagged.filter(s => !s.included).length;
  return html`<div class="card pad rise">
    <div style=${{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: "8px", flexWrap: "wrap" }}>
      <span class="label">${title}</span>
      <div class="seg">${[[90, "3M"], [180, "6M"], [365, "1Y"]].map(([v, l]) => html`<button key=${v} class=${days === v ? "on" : ""} aria-pressed=${days === v} onClick=${() => setDays(v)} style=${{ padding: "5px 12px" }}>${l}</button>`)}</div></div>
    <${PickBar} picker=${picker} hint=${loading ? "Loading…" : `Today · ${"drag, tap or use ‹ › to pick a day"}`}>${!loading && idx != null && html`<strong style=${{ color: "var(--text)" }}>${dayLabel(p.date, true)}</strong>`}<//>
    <div style=${{ display: "flex", gap: "18px", marginTop: "4px", flexWrap: "wrap" }}>
      ${[["Long-term load", nf(p.fitness), "var(--c-blue)"], ["Short-term load", nf(p.fatigue), "var(--c-red)"], ["Balance", signed(p.form), "var(--c-green)"], ["Effort", nf(p.load), "var(--dim)"]].map(([k, v, col]) => html`<div key=${k}>
        <div class="muted" style=${{ fontSize: "11.5px", fontWeight: 650, display: "flex", alignItems: "center", gap: "5px" }}><i style=${{ width: "10px", height: "3px", borderRadius: "2px", background: col }}></i>${k}</div>
        <div class="num" style=${{ fontSize: "21px", fontWeight: 700 }}>${v}</div></div>`)}
    </div>
    <div ref=${box} data-loading=${loading ? "true" : "false"}><svg class="chart hit" viewBox=${`0 0 ${W} ${H}`} style=${{ height: H + "px", marginTop: "8px", touchAction: "pan-y", opacity: loading ? .4 : 1 }}
        ...${sliderProps(picker, `${title}: long-term and short-term load, balance, and daily effort. Arrow keys move one day.`,
          (q => `${dayLabel(q.date, true)}: long-term ${nf(q.fitness)}, short-term ${nf(q.fatigue)}, balance ${signed(q.form)}, effort ${nf(q.load)}`)(S[pin ?? S.length - 1]))} ...${picker.on(at)}>
      ${shades.map(([a, b], i) => html`<g key=${"s" + i}><rect x=${x(a)} width=${x(b) - x(a)} y=${T} height=${h1} fill="var(--dim)" opacity=".13"/>
        <text x=${x(a) + 5} y=${T + 12} font-size="10.5" font-weight="600" fill="var(--muted)">still building</text></g>`)}
      ${[0, top].map((v, i) => html`<g key=${"t" + i}><line x1=${L} x2=${W - R} y1=${y(v)} y2=${y(v)} stroke="var(--outline)"/>
        <text x=${L - 6} y=${y(v) + 4} text-anchor="end" font-size="10.5" fill="var(--dim)">${nf(v)}</text></g>`)}
      <path d=${line("fatigue")} fill="none" stroke="var(--c-red)" stroke-width="1.8"/>
      <path d=${line("fitness")} fill="none" stroke="var(--c-blue)" stroke-width="2.6"/>
      <text x=${L} y=${y2 - 8} font-size="10.5" fill="var(--muted)">Balance</text>
      <line x1=${L} x2=${W - R} y1=${yb(0)} y2=${yb(0)} stroke="var(--outline-2)"/><text x=${L - 6} y=${yb(0) + 4} text-anchor="end" font-size="10.5" fill="var(--dim)">0</text>
      <path d=${area} fill="var(--c-green)" opacity=".4"/>
      <text x=${L} y=${y3 - 8} font-size="10.5" fill="var(--muted)">Effort each day</text>
      <line x1=${L} x2=${W - R} y1=${y3 + h3} y2=${y3 + h3} stroke="var(--outline)"/>
      <text x=${L - 6} y=${y3 + 8} text-anchor="end" font-size="10.5" fill="var(--dim)">${nf(most)}</text>
      ${S.map((q, i) => q.load ? html`<rect key=${q.date} x=${x(i) - 1} width="2" y=${ye(q.load)} height=${y3 + h3 - ye(q.load)} fill="var(--muted)"/>` : "")}
      ${idx != null && S[idx] && html`<line x1=${x(idx)} x2=${x(idx)} y1=${T} y2=${y3 + h3} stroke="var(--text)" stroke-opacity=".4" style=${{ pointerEvents: "none" }}/>`}
      <text x=${L} y=${H - 4} font-size="11" fill="var(--dim)">${dayLabel(S[0].date, true)}</text>
      <text x=${W - R} y=${H - 4} text-anchor="end" font-size="11" fill="var(--dim)">${dayLabel(last.date, true)}</text>
    </svg></div>
    ${pin != null ? html`<${DayWorking} date=${S[pin].date} sport=${sport} version=${version} nav=${nav} onSaved=${reload}/>`
      : html`<div class="dim" style=${{ fontSize: "12.5px", textAlign: "center" }}>Pick a day to see how its effort was worked out</div>`}
    ${!sport && html`<div style=${{ display: "flex", gap: "6px 14px", flexWrap: "wrap", marginTop: "10px", fontSize: "12.5px" }}>
      <span class="muted">Long-term load by sport:</span>${Object.entries(p.by_sport).filter(([, v]) => v.fitness >= .05).map(([k, v]) => html`<span key=${k}><i style=${{ display: "inline-block", width: "9px", height: "9px", borderRadius: "3px", marginRight: "5px", background: SPORT_COLOR[k] }}></i>${SPORT_LABEL[k]} <b class="num">${nf(v.fitness, 1)}</b></span>`)}</div>
      ${data.other_types?.length > 0 && html`<div class="dim" style=${{ fontSize: "12px", marginTop: "4px" }}>${`Effort in Other: ${data.other_types.map(o => `${pretty(o.type)} ${nf(o.points)}`).join(" · ")}`}</div>`}`}
    <div class="muted" style=${{ fontSize: "12.5px", marginTop: "10px", lineHeight: 1.5 }}>
      ${`Heart rate on ${c.samples + c.average} of ${c.sessions} sessions${c.average ? ` (${c.average} estimated from the average)` : ""}. Sessions without it add no effort, which doesn't mean they were easy.`}
      ${limit?.bpm ? ` Maximum heart rate${sport ? "" : " for running"}: ${nf(limit.bpm)} bpm, from ${limit.source}${limit.estimated ? " (estimated)" : ""}.` : ""}
      ${sport === "swimming" && limit && !limit.for_sport ? " That isn't a swimming maximum, so swim effort may be too low. Heart rate is also less certain in water." : ""}</div>
    ${flagged.length > 0 && html`<div style=${{ marginTop: "8px" }}>
      <button class="filter" aria-expanded=${showFlagged} onClick=${() => setShowFlagged(!showFlagged)}>${out ? `${out} session${out === 1 ? "" : "s"} left out` : `${flagged.length} session${flagged.length === 1 ? "" : "s"} to check`}<${Icon} name="chevR" size=${13}/></button>
      ${showFlagged && flagged.map(s => html`<div key=${s.id} style=${{ padding: "10px 0", borderBottom: "1px solid var(--outline)" }}>
        <button class="linkish" style=${{ color: "var(--primary-ink)", fontWeight: 600, fontSize: "13.5px" }} onClick=${() => nav("workout/" + s.id)}>${`${s.title} · ${dayLabel(s.start, true)}`}</button>
        <${CountChoice} s=${s} onSaved=${reload}/></div>`)}</div>`}
    <details style=${{ marginTop: "10px", fontSize: "12.5px" }}><summary style=${{ cursor: "pointer", fontWeight: 600 }}>How this works</summary>
      <div class="muted" style=${{ lineHeight: 1.5, marginTop: "6px" }}>${data.note} ${"Shaded: the first 84 days with heart rate, while load is still filling up, so a rise there isn't all training. When sessions overlap, each minute counts once."}</div></details>
    <${MetricKey} items=${LOAD_METRICS}/>
  </div>`;
}

/* -------------------------------------------------- relationships between measures */
const PAIRS = [["sleep_seconds", "hrv", 1, "Sleep → next-day HRV"], ["steps", "resting_hr", 0, "Steps and resting HR"],
               ["exercise_minutes", "hrv", 1, "Active minutes → next-day HRV"], ["active_energy", "sleep_seconds", 1, "Activity → that night's sleep"],
               ["stress", "body_battery", 0, "Stress and Body Battery"]];
function Correlate() {
  const SHORT = window.Pages.SHORT;
  const keys = Object.keys(SHORT);
  const [a, setA] = useState("sleep_seconds"), [b, setB] = useState("hrv"), [lag, setLag] = useState(1);
  const { data } = useFetch(`/api/correlate?a=${a}&b=${b}&lag=${lag}`);
  const [box, W] = useWidth();
  const pairs = data?.pairs || [];
  const H = 240, L = 50, R = 10, T = 10, B = 30;
  const ext = k => { const v = pairs.map(p => p[k]); return [Math.min(...v), Math.max(...v)]; };
  const [ax0, ax1] = pairs.length ? ext("a") : [0, 1], [by0, by1] = pairs.length ? ext("b") : [0, 1];
  const x = v => L + (v - ax0) / ((ax1 - ax0) || 1) * (W - L - R), y = v => T + (1 - (v - by0) / ((by1 - by0) || 1)) * (H - T - B);
  const fa = v => `${fmtVal(a, v, data?.a_unit)} ${unitOf(a, v, data?.a_unit)}`.trim(), fb = v => `${fmtVal(b, v, data?.b_unit)} ${unitOf(b, v, data?.b_unit)}`.trim();
  const sel = (v, set) => html`<select value=${v} onChange=${e => set(e.target.value)} class="filter" style=${{ padding: "7px 10px", font: "inherit", fontSize: "13.5px" }}>
    ${keys.map(k => html`<option key=${k} value=${k}>${SHORT[k]}</option>`)}</select>`;
  const few = data && data.n < 30;
  return html`<div class="card pad rise">
    <span class="label">Explore relationships</span>
    <div class="scroller" style=${{ marginTop: "10px" }}>${PAIRS.map(([pa, pb, pl, l]) => html`<button key=${l} class=${"filter" + (a === pa && b === pb && lag === pl ? " on" : "")}
        onClick=${() => { setA(pa); setB(pb); setLag(pl); }}>${l}</button>`)}</div>
    <div style=${{ display: "flex", gap: "8px", alignItems: "center", flexWrap: "wrap", marginTop: "8px", fontSize: "13.5px" }}>
      ${sel(a, setA)}<span class="muted">${"against"}</span>${sel(b, setB)}
      <div class="seg">${[[0, "same day"], [1, "next day"]].map(([v, l]) => html`<button key=${v} class=${lag === v ? "on" : ""} onClick=${() => setLag(v)} style=${{ padding: "5px 12px" }}>${l}</button>`)}</div>
    </div>
    ${data && html`<div class="display" style=${{ fontSize: "18px", fontWeight: 600, margin: "12px 0 2px" }}>${data.rho == null ? "Not enough days with both to compare."
        : data.strength === "no clear" ? `No clear relationship (ρ ${data.rho > 0 ? "+" : ""}${data.rho})`
        : `${data.strength[0].toUpperCase() + data.strength.slice(1)} ${data.rho > 0 ? "positive" : "negative"} relationship (ρ ${data.rho > 0 ? "+" : ""}${data.rho})`}</div>
      <div class=${few ? "" : "muted"} style=${{ fontSize: "12.5px", color: few ? "var(--watch)" : undefined, fontWeight: few ? 650 : 400 }}>${`${data.n} days with both${few ? " — too few to trust; treat as a hint" : ""}${data.ci ? `, likely between ${data.ci[0]} and ${data.ci[1]}` : ""}. `}<span class="dim" style=${{ fontWeight: 400 }}>Spearman rank correlation, from one device for each. Nearby days aren't independent, so it's less certain than that range suggests. A link isn't proof that one causes the other.</span></div>`}
    <div ref=${box} style=${{ marginTop: "8px" }}>${pairs.length > 1 && html`<svg viewBox=${`0 0 ${W} ${H}`} style=${{ width: "100%", height: H + "px", display: "block" }}>
      <line x1=${L} x2=${W - R} y1=${H - B} y2=${H - B} stroke="var(--outline-2)"/><line x1=${L} x2=${L} y1=${T} y2=${H - B} stroke="var(--outline-2)"/>
      ${pairs.map((p, i) => html`<circle key=${p.date} cx=${x(p.a)} cy=${y(p.b)} r="3.6" fill="var(--c-blue)" opacity=".55"
          style=${{ animation: "pop .35s var(--spring) both", animationDelay: `${Math.min(i, 200) * 3}ms` }}><title>${`${p.date}: ${fa(p.a)} · ${fb(p.b)}`}</title></circle>`)}
      <text x=${L} y=${H - 10} font-size="10.5" fill="var(--dim)">${fa(ax0)}</text><text x=${W - R} y=${H - 10} text-anchor="end" font-size="10.5" fill="var(--dim)">${`${fa(ax1)} · ${SHORT[a]}`}</text>
      <text x=${L - 6} y=${y(by1) + 4} text-anchor="end" font-size="10.5" fill="var(--dim)">${fmtVal(b, by1, data?.b_unit)}</text>
      <text x=${L - 6} y=${y(by0)} text-anchor="end" font-size="10.5" fill="var(--dim)">${fmtVal(b, by0, data?.b_unit)}</text>
      <text x=${L + 6} y=${T + 10} font-size="10.5" fill="var(--dim)">${SHORT[b] + (lag ? " (next day)" : "")}</text>
    </svg>`}</div>
    <${MetricHelp} category="measures" metric="association" label="Relationship between measures"/>
    <${MetricHelp} metric=${a} label=${SHORT[a] || a} compact=${true}/>
    ${b !== a && html`<${MetricHelp} metric=${b} label=${SHORT[b] || b} compact=${true}/>`}
  </div>`;
}

/* ---------------------------------------------------------------- group pages
   Small multiples: one consistent mini chart per field so a family of
   measures can be compared at a glance, each opening its full page. */
const GROUP_META = { mobility: ["walk", "var(--c-blue)"], nutrition: ["leaf", "var(--c-green)"], hearing: ["wave", "var(--c-lightblue)"] };
const GROUP_FIELDS = { mobility: ["hk.Walking", "hk.AppleWalkingSteadiness", "hk.Stair", "hk.SixMinuteWalk"],
                       nutrition: ["hk.Dietary"], hearing: ["hk.HeadphoneAudio", "hk.EnvironmentalAudio", "hk.AudioExposureEvent"] };
const groupOf = field => Object.keys(GROUP_FIELDS).find(g => GROUP_FIELDS[g].some(p => (field || "").startsWith(p)));
const fmtN = (v, unit) => v == null ? "—" : `${Number.isInteger(v) || Math.abs(v) >= 100 ? nf(v) : Math.abs(v) >= 10 ? nf(v, 1) : nf(v, 2)}${unit ? " " + unit : ""}`;

function MiniLine({ data, color, refs = [] }) {
  const [box, W] = useWidth(300);
  const [hover, setHover] = useState(null);
  const H = 70, P = 4;
  if (!data || data.length < 2) return html`<div ref=${box} class="dim" style=${{ fontSize: "12px", height: H + "px", display: "grid", placeItems: "center" }}>Not enough months yet</div>`;
  const vals = [...data.map(d => d.value), ...refs.map(r => r.value)];
  const lo = Math.min(...vals), hi = Math.max(...vals), span = (hi - lo) || 1;
  const x = i => P + i / (data.length - 1) * (W - 2 * P), y = v => P + (1 - (v - lo) / span) * (H - 2 * P);
  const line = data.map((d, i) => `${i ? "L" : "M"}${x(i).toFixed(1)},${y(d.value).toFixed(1)}`).join("");
  const id = "ml" + Math.random().toString(36).slice(2, 7);
  const h = hover != null ? data[hover] : null;
  return html`<div ref=${box} style=${{ position: "relative" }}>
    <svg viewBox=${`0 0 ${W} ${H}`} style=${{ width: "100%", height: H + "px", display: "block", touchAction: "pan-y" }}
      onPointerMove=${e => { const r = e.currentTarget.getBoundingClientRect(); const i = Math.round(((e.clientX - r.left) / r.width * W - P) / (W - 2 * P) * (data.length - 1)); setHover(i >= 0 && i < data.length ? i : null); }}
      onPointerLeave=${() => setHover(null)}>
      <defs><linearGradient id=${id} x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color=${color} stop-opacity=".25"/><stop offset="1" stop-color=${color} stop-opacity="0"/></linearGradient></defs>
      ${refs.map((r, k) => html`<line key=${k} x1="0" x2=${W} y1=${y(r.value)} y2=${y(r.value)} stroke="var(--text)" stroke-opacity=".3" stroke-dasharray="4 3"/>`)}
      <path d=${`${line}L${x(data.length - 1)},${H}L${x(0)},${H}Z`} fill=${`url(#${id})`} style=${{ animation: "fade .8s ease both" }}/>
      <path class="draw" pathLength="1" d=${line} fill="none" stroke=${color} stroke-width="2" stroke-linejoin="round"/>
      ${h && html`<circle cx=${x(hover)} cy=${y(h.value)} r="4" fill=${color} stroke="var(--surface)" stroke-width="2"/>`}
    </svg>
    ${h && html`<div class="num" style=${{ position: "absolute", top: 0, right: 0, fontSize: "11px", background: "var(--surface)", padding: "1px 5px", borderRadius: "6px", color: "var(--muted)" }}>
      ${`${new Date(h.month + "-15").toLocaleDateString(undefined, { month: "short", year: "numeric" })} · ${fmtN(h.value)}`}</div>`}
  </div>`;
}

function FieldCard({ c, color, nav, i, source }) {
  const ch = c.change;
  const chip = !ch || ch.pct == null ? null
    : html`<span class=${"chip " + (ch.favourable == null ? "" : ch.favourable ? "good" : "watch")}>${`${ch.pct > 0 ? "▲" : "▼"} ${Math.abs(ch.pct)}%`}</span>`;
  // Garmin's per-workout figures and daily reading averages have no page of their own: their trend is here.
  const fixed = /^(workout|reading):/.test(c.field);
  const open = fixed ? {} : press(() => nav("field/" + encodeURIComponent(c.field)), `${c.label}: open`);
  const timed = ["s", "m"].includes(c.unit);
  return html`<div class="card rise explained-card"><div class=${"pad" + (fixed ? "" : " tap")} ...${open}
      style=${{ animationDelay: `${i * 40}ms`, padding: "14px 16px 12px" }}>
    <div style=${{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: "8px" }}>
      <span style=${{ fontWeight: 650, fontSize: "13.5px" }}>${c.label}</span>${chip}</div>
    <div style=${{ margin: "4px 0 6px" }}><span class="big" style=${{ fontSize: "24px" }}>${timed ? fmtVal(null, c.latest, c.unit) : fmtN(c.latest)}</span><span class="unit">${timed ? unitOf(null, c.latest, c.unit) : c.unit}</span>
      <span class="dim" style=${{ fontSize: "11.5px", marginLeft: "8px" }}>${dayLabel(c.latest_date, true)}</span></div>
    <${MiniLine} data=${c.monthly} color=${color} refs=${c.refs}/>
    <div class="dim" style=${{ fontSize: "11px", display: "flex", justifyContent: "space-between", marginTop: "2px" }}>
      <span>${new Date(c.first + "T12:00").toLocaleDateString(undefined, { month: "short", year: "numeric" })}</span><span>${`${nf(c.days)} days · monthly average`}</span></div>
    ${c.note && html`<div class="muted" style=${{ fontSize: "12px", marginTop: "8px", lineHeight: 1.45 }}>${c.note}</div>`}
  </div><div class="metric-info-inset"><${MetricHelp} field=${c.field} label=${c.label} unit=${c.unit}
    source=${source} compact=${true}/></div></div>`;
}

const MACRO = [["protein", "Protein", "var(--c-blue)"], ["carbs", "Carbs", "var(--c-green)"], ["fat", "Fat", "var(--c-lightblue)"]];
function NutritionHero({ d, nav }) {
  const { Donut } = window.H;
  const days = (d.macros || []).slice(-30);
  const [box, W] = useWidth();
  const [hover, setHover] = useState(null);
  if (!days.length) return null;
  const H = 150, max = Math.max(...days.map(m => m.kcal)), bw = W / days.length;
  const bal = (d.balance || []).slice(-30);
  const h = hover != null ? days[hover] : null;
  return html`<div class="grid g2 stack" style=${{ gridTemplateColumns: "minmax(0,1fr) minmax(0,1.6fr)" }}>
    <div class="card pad rise"><span class="label">Average split · logged days</span>
      <div style=${{ display: "flex", gap: "18px", alignItems: "center", marginTop: "12px", flexWrap: "wrap" }}>
        <${Donut} size=${120} parts=${MACRO.map(([k, l, c]) => ({ value: d.split[k], color: c, label: l }))}
          center=${html`<div><div class="num" style=${{ fontWeight: 800, fontSize: "18px" }}>${nf(d.macros.length)}</div><div class="dim" style=${{ fontSize: "10.5px" }}>days</div></div>`}/>
        <div style=${{ display: "grid", gap: "6px" }}>${MACRO.map(([k, l, c]) => html`<div key=${k} style=${{ display: "flex", gap: "8px", alignItems: "center", fontSize: "13.5px" }}>
          <i style=${{ width: "10px", height: "10px", borderRadius: "3px", background: c }}></i><span style=${{ width: "70px" }}>${l}</span><b class="num">${d.split[k] + " %"}</b></div>`)}</div>
      </div>
      <div class="dim" style=${{ fontSize: "11.5px", marginTop: "10px" }}>Share of energy from each macronutrient (protein and carbs 4 kcal/g, fat 9 kcal/g).</div>
      <${MetricHelp} category="measures" metric="macro_share" label="Macronutrient shares"/></div>
    <div class="card pad rise"><div style=${{ display: "flex", justifyContent: "space-between" }}><span class="label">Each logged day · kcal</span><span class="dim" style=${{ fontSize: "12px" }}>last ${days.length} logs</span></div>
      <div ref=${box} style=${{ marginTop: "10px" }}><svg viewBox=${`0 0 ${W} ${H}`} style=${{ width: "100%", height: H + "px", display: "block" }} onPointerLeave=${() => setHover(null)}>
        ${days.map((m, i) => { let acc = 0; return html`<g key=${m.date} onPointerEnter=${() => setHover(i)} onClick=${() => nav("day/" + m.date)} style=${{ cursor: "pointer" }}>
          <rect x=${i * bw} width=${bw} y="0" height=${H} fill="transparent"/>
          ${MACRO.map(([k, , c]) => { const hgt = m[k] / max * (H - 4); acc += hgt; return html`<rect key=${k} class="grow" x=${i * bw + bw * .15} width=${bw * .7} y=${H - acc} height=${hgt} fill=${c}
              opacity=${hover == null || hover === i ? 1 : .5} style=${{ animationDelay: `${i * 15}ms` }}/>`; })}</g>`; })}
      </svg></div>
      <${Readout} hint="Tap a day to open it">${h && html`<strong style=${{ color: "var(--text)" }}>${dayLabel(h.date, true)}</strong>${` · ${nf(h.kcal)} kcal from macros · protein ${nf(h.protein / 4)} g, carbs ${nf(h.carbs / 4)} g, fat ${nf(h.fat / 9)} g`}`}<//>
      ${bal.length > 0 && html`<div class="muted" style=${{ fontSize: "12.5px", marginTop: "6px" }}>${`On ${bal.length} days with both, you logged ${nf(bal.reduce((a, b) => a + b.eaten, 0) / bal.length)} kcal eaten against ${nf(bal.reduce((a, b) => a + b.burned, 0) / bal.length)} kcal burned on average. Unlogged snacks and meals make intake look lower than it was.`}</div>`}
      <${MetricHelp} category="measures" metric="food_intake" label="Logged food energy"/>
      <${MetricHelp} metric="total_energy" label="Estimated energy burned"/>
    </div>
  </div>`;
}

function HearingHero({ d }) {
  const weeks = d.dose_weeks || [];
  const [box, W] = useWidth();
  const [hover, setHover] = useState(null);
  if (!weeks.length) return null;
  // Cap the scale so one very loud week doesn't flatten the rest; capped bars are labelled.
  const peak = Math.max(...weeks.map(w => Math.max(w.headphone, w.environment)));
  const H = 150, top = Math.max(150, Math.min(300, peak)), bw = W / weeks.length;
  const y = v => H - (v / top) * (H - 6);
  const h = hover != null ? weeks[hover] : null;
  return html`<div class="card pad rise">
    <div style=${{ display: "flex", justifyContent: "space-between", flexWrap: "wrap", gap: "8px" }}><span class="label">Weekly sound dose · share of the WHO allowance</span>
      <span class="dim" style=${{ fontSize: "12px" }}>${`Over 100 % in the last year: surroundings ${d.weeks_over_env} week${d.weeks_over_env === 1 ? "" : "s"}, headphones ${d.weeks_over}`
        + (d.headphone_last_week && d.headphone_last_week < weeks[0].week ? ` (no headphone data since ${dayLabel(d.headphone_last_week, true)})` : "")}</span></div>
    <div ref=${box} style=${{ marginTop: "10px" }}><svg viewBox=${`0 0 ${W} ${H}`} style=${{ width: "100%", height: H + "px", display: "block" }} onPointerLeave=${() => setHover(null)}>
      ${weeks.map((w, i) => html`<g key=${w.week} onPointerEnter=${() => setHover(i)}>
        <rect x=${i * bw} width=${bw} y="0" height=${H} fill="transparent"/>
        <rect class="grow" x=${i * bw + bw * .1} width=${bw * .38} y=${y(Math.min(top, w.headphone))} height=${H - y(Math.min(top, w.headphone))} fill="var(--c-blue)" style=${{ animationDelay: `${i * 10}ms` }}/>
        <rect class="grow" x=${i * bw + bw * .52} width=${bw * .38} y=${y(Math.min(top, w.environment))} height=${H - y(Math.min(top, w.environment))} fill="var(--c-lightblue)" style=${{ animationDelay: `${i * 10}ms` }}/>
        ${Math.max(w.headphone, w.environment) > top && html`<path d=${`M${i * bw + bw / 2 - 4},8 L${i * bw + bw / 2},2 L${i * bw + bw / 2 + 4},8`} fill="none" stroke="var(--text)" stroke-width="1.6" stroke-linecap="round"/>`}</g>`)}
      <line x1="0" x2=${W} y1=${y(100)} y2=${y(100)} stroke="var(--c-red)" stroke-dasharray="5 4"/>
      <text x="4" y=${y(100) - 5} font-size="10.5" font-weight="600" fill="var(--c-red-ink)">100 % = 80 dB for 40 h</text>
    </svg></div>
    <${Readout} hint="Blue: headphones · light blue: surroundings · ^ marks a week beyond the scale — tap it for the value">${h && html`<strong style=${{ color: "var(--text)" }}>${`Week of ${dayLabel(h.week, true)}`}</strong>${` · headphones ${nf(h.headphone, 1)} % · surroundings ${nf(h.environment, 1)} %`}`}<//>
    <div class="dim" style=${{ fontSize: "11.5px", lineHeight: 1.5 }}>${d.dose_note}</div>
    <${MetricHelp} category="measures" metric="sound_dose" label="Weekly sound dose"/>
  </div>`;
}

/* Garmin's statuses, lists and settings, on its topic pages. */
function GarminExtras({ d }) {
  return html`<div>
    ${d.states?.length > 0 && html`<div><div class="section"><div><h2>Status</h2><div class="sub">Garmin's latest word for each, and how often each came up in the last 30 days</div></div></div>
      <div class="card pad"><div class="grid g2 stack" style=${{ gap: "10px 24px" }}>${d.states.map(s => html`<div key=${s.field}>
        <div class="muted" style=${{ fontSize: "12.5px" }}>${s.label}</div>
        <div style=${{ fontWeight: 650 }}>${s.latest} <span class="dim" style=${{ fontSize: "11.5px", fontWeight: 400 }}>${dayLabel(s.date, true)}</span></div>
        ${s.recent.length > 1 && html`<div style=${{ display: "flex", gap: "6px", flexWrap: "wrap", marginTop: "4px" }}>${s.recent.map(r => html`<span key=${r.value} class="chip">${`${r.value} · ${r.days}`}</span>`)}</div>`}
        <${MetricHelp} field=${s.field} label=${s.label} source="garmin" kind="status" compact=${true}/>
      </div>`)}</div></div></div>`}
    ${(d.lists || []).map(t => html`<${Table} key=${t.title} t=${t} sub=${`Latest: ${dayLabel(t.date, true)}`}/>`)}
    ${(d.snapshot || []).map(s => html`<div key=${s.title}><div class="section"><h2>${s.title}</h2></div>
      <div class="card">${s.rows.map((r, i) => html`<div key=${i} class="row"><div class="row-main">${r.label}
        <${MetricHelp} field=${r.field} label=${r.label} source="garmin" unit=${r.unit} kind=${r.kind} compact=${true}/>
        </div><div style=${{ textAlign: "right" }}>${r.value}</div></div>`)}</div></div>`)}
  </div>`;
}

/* A list from Garmin, such as splits or naps: every row, scrolling sideways on a phone. */
function Table({ t, sub }) {
  return html`<div><div class="section"><div><h2>${t.title}</h2>${sub && html`<div class="sub">${sub}</div>`}</div><span class="dim" style=${{ fontSize: "12.5px" }}>${t.rows.length}</span></div>
    <div class="card" style=${{ overflowX: "auto" }}><table class="tbl" style=${{ width: "100%", borderCollapse: "collapse", fontSize: "13px" }}>
      <thead><tr>${t.columns.map(c => html`<th key=${c} style=${{ textAlign: "left", padding: "10px 12px", whiteSpace: "nowrap", color: "var(--muted)", fontWeight: 600 }}>${c}</th>`)}</tr></thead>
      <tbody>${t.rows.map((r, i) => html`<tr key=${i} style=${{ borderTop: "1px solid var(--outline)" }}>${r.map((v, j) => html`<td key=${j} style=${{ padding: "8px 12px", whiteSpace: "nowrap" }}>${v}</td>`)}</tr>`)}</tbody>
    </table></div>
    <${MetricKey} title="Column explanations" items=${t.columns.map((label, i) => {
      const info = t.column_info?.[i];
      return [label, label, { field: info?.field, unit: info?.unit, kind: info?.kind, source: "garmin" }];
    })}/></div>`;
}

function GroupPage({ name, nav }) {
  const { data: d } = useFetch(`/api/group?name=${name}`);
  const source = name.startsWith("garmin.") ? "garmin" : "apple";
  const [icon, color] = GROUP_META[name] || (d?.icon ? [d.icon, d.color] : ["chart", "var(--c-blue)"]);
  if (!d) return html`<div class="page"><${Skel} h=${40} style=${{ margin: "18px 0", width: "40%" }}/><div class="grid g3">${[0, 1, 2].map(i => html`<${Skel} key=${i} h=${190}/>`)}</div></div>`;
  if (d.error) return html`<div class="page"><h1 class="page-title">Not found</h1></div>`;
  return html`<div class="page">
    <div style=${{ display: "flex", alignItems: "center", gap: "14px", marginTop: "16px" }}>
      <${Badge} name=${icon} color=${color} size=${48}/>
      <div><h1 class="page-title" style=${{ margin: 0, fontSize: "28px" }}>${d.title}</h1>
        <div class="muted" style=${{ fontSize: "14px", maxWidth: "640px" }}>${d.intro}</div></div></div>
    <div style=${{ marginTop: "16px" }}>
      ${name === "nutrition" && html`<${NutritionHero} d=${d} nav=${nav}/>`}
      ${name === "hearing" && html`<${HearingHero} d=${d}/>`}
    </div>
    ${d.cards.length > 0 && html`<div class="section"><div><h2>${name === "nutrition" ? "Every nutrient" : "Every measure"}</h2><div class="sub">Chip: last 30 days vs the 90 before · green is the better direction · tap for the full history</div></div></div>
    <div class="grid g3">${d.cards.map((c, i) => html`<${FieldCard} key=${c.field} c=${c} color=${color} nav=${nav} i=${i} source=${source}/>`)}</div>`}
    ${source === "garmin" && html`<${GarminExtras} d=${d}/>`}
  </div>`;
}

function GroupLinks({ nav }) {
  const { data } = useFetch("/api/group");
  const has = data?.groups || {};
  const shown = [["mobility", "Mobility", "Walking speed, steadiness, gait and stairs"], ["nutrition", "Nutrition", "Macros, intake against energy burned, nutrients"],
                 ["hearing", "Hearing", "Sound levels and weekly WHO dose"]].filter(([k]) => has[k] > 0).map(g => [...g, ...GROUP_META[g[0]]]);
  // Garmin's topics, for whatever it has sent.
  const garmin = (data?.garmin || []).map(g => [g.name, g.title, `Garmin · ${nf(g.days)} day${g.days === 1 ? "" : "s"}`, g.icon, g.color]);
  if (!shown.length && !garmin.length) return null;
  return html`<div class="grid g3" style=${{ marginTop: "14px" }}>
    ${[...shown, ...garmin].map(([k, t, sub, icon, color], i) => html`<div key=${k} class="card pad tap rise"
        ...${press(() => nav("group/" + k), `${t}: open`)} style=${{ display: "flex", gap: "12px", alignItems: "center", animationDelay: `${i * 50}ms` }}>
      <${Badge} name=${icon} color=${color} size=${38}/>
      <div style=${{ flex: 1, minWidth: 0 }}><div style=${{ fontWeight: 700 }}>${t}</div><div class="muted" style=${{ fontSize: "12.5px" }}>${sub}</div></div>
      <${Icon} name="chevR" size=${16}/></div>`)}
  </div>`;
}

window.Views = { GroupPage, GroupLinks, Table, groupOf, DayView, WeekView, CalendarHeat, Rhythm, SleepTiming, SleepStages, HrvWeekly, LoadChart, CountChoice, Correlate, RHYTHM, hhmm };
})();
