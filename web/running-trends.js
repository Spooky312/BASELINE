/* Running-specific details on top of the shared sport pages and chart controls. */
(function () {
const { MetricKey } = window.MetricGuide;
const { html, useState, useWidth, nf, dur, dayMonth, kmOrMiles, usePicker, sliderProps, PickBar, nearest, Bars, postJson } = window.H;

const DATE = new Intl.DateTimeFormat(undefined, { day: "numeric", month: "short", year: "numeric" });
const DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"];
const dateLabel = iso => DATE.format(new Date(iso + "T12:00"));
const weekLabel = p => `Week of ${dateLabel(p.date)}${p.so_far ? " (so far)" : ""}`;
const runDays = n => `${nf(n)} run day${n === 1 ? "" : "s"}`;
const distance = m => kmOrMiles(m, 2);
const share = p => p == null ? "—" : `${nf(p, 1)}%`;
const measured = (v, fmt) => v == null ? "Missing" : fmt(v);
const dayStates = {
  true: { className: " logged", label: "Run logged" },
  false: { className: "", label: "No run logged" },
  null: { className: " upcoming", label: "Upcoming" },
};

function WeekStructure({ points, loading, color, open, nav }) {
  const [selected, setSelected] = useState(null);
  const index = points.findIndex(p => p.date === selected);
  const i = index < 0 ? points.length - 1 : index;
  const p = points[i], previous = points[i - 1];
  const rows = w => [
    nf(w.value), nf(w.n), measured(w.seconds, dur), measured(w.outdoor_distance_m, distance),
    measured(w.indoor_distance_m, distance), nf(w.gap_days),
    w.longest_run_m == null ? "—" : distance(w.longest_run_m), share(w.longest_share_pct),
  ];
  const latest = rows(p), earlier = previous && rows(previous);
  const labels = ["Run days", "Included runs", "Running time", "Outdoor distance", "Indoor distance", "Longest gap (days)",
    "Longest outdoor run", "Share of outdoor distance"];
  return html`
    <${Bars} data=${points} value=${w => w.value} label=${w => dayMonth(w.date)} color=${color} height=${150} fmt=${runDays}
      name="Run days by week" unfinished=${points[points.length - 1].so_far} loading=${loading}
      onSelect=${w => setSelected(w?.date ?? null)} action=${open} hint="Dashed line shows the average for finished weeks"
      detail=${w => `${weekLabel(w)} · ${runDays(w.value)}`}/>
    <h2 class="running-week-title">${weekLabel(p)}</h2>
    <ul class="run-days" aria-label="Logged runs by day">${p.days.map((run, k) => {
      const state = dayStates[run];
      const text = `${DAYS[k]}, ${state.label}`;
      return html`<li key=${DAYS[k]} aria-label=${text} title=${text}>
        <span aria-hidden="true">${DAYS[k].slice(0, 3)}</span>
        <span aria-hidden="true" class=${"run-day-mark" + state.className}></span>
      </li>`;
    })}</ul>
    <div class="run-days-key dim" aria-hidden="true">${[true, false, ...(p.days.includes(null) ? [null] : [])].map(state => dayStates[state]).map(state => html`<span key=${state.label}>
      <i class=${"run-day-mark" + state.className}></i>${state.label}</span>`)}</div>
    <table class="running-week-table" aria-label="Weekly running totals">
      <thead><tr><th scope="col">Metric</th><th scope="col" class="r">${dayMonth(p.date)}${p.so_far && html`<br/>So far`}</th>
        ${previous && html`<th scope="col" class="r">${dayMonth(previous.date)}<br/>Previous week</th>`}</tr></thead>
      <tbody>${labels.map((label, k) => html`<tr key=${label}><th scope="row">${label}</th>
        <td class="r">${label === "Longest outdoor run" && p.longest_run_id != null
          ? html`<button class="linkish running-workout-link" aria-label=${`Open longest outdoor run, ${latest[k]}`} onClick=${() => nav(`workout/${p.longest_run_id}`)}>${latest[k]}</button>`
          : latest[k]}</td>
        ${previous && html`<td class="r">${earlier[k]}</td>`}</tr>`)}</tbody>
    </table>
    <${MetricKey} items=${[["count", "Run days and included runs"], ["workout_time", "Running time"],
      ["workout_distance", "Outdoor and indoor distance"], ["run_gap", "Longest gap"], ["long_run_share", "Longest outdoor run and share"]]}/>`;
}

function ZoneReference({ m, loading, onSaved }) {
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState(null);
  const { reference, current_floors: current } = m;
  const changed = reference && current?.some((floor, i) => floor !== reference.floors[i]);
  const save = async () => {
    setBusy(true);
    setMessage(null);
    const d = await postJson("/api/training-settings", { running_zone_reference: "save_current" });
    setBusy(false);
    if (d.ok) onSaved();
    setMessage(d.ok ? "Running zone reference saved." : d.message);
  };
  const heading = reference ? "Saved zone reference" : current ? "Preview with current zones" : "No running zone reference available";
  let detail = "Sync your Garmin zones or set your maximum heart rate in Sources.";
  if (current && !reference) detail = "Save these boundaries to compare weeks using the same zones.";
  if (reference) detail = changed ? `Applying the updated floors (${current.join(", ")} bpm) recalculates every week.`
    : "Every week uses these boundaries. Sync can bring in new zones for you to apply.";
  return html`<section class="note info running-reference" aria-label="Running zone reference" aria-busy=${busy || loading}>
    <div class="running-reference-row">
      <div>
        <strong>${heading}</strong>
        <div class="muted">${detail}</div>
      </div>
      ${current && (!reference || changed) && html`<button class="btn sm primary" disabled=${busy || loading} onClick=${save}>
        ${reference ? "Use updated zones" : "Save current zones"}</button>`}
    </div>
    ${message && html`<div role="status" class="running-reference-status">${message}</div>`}
  </section>`;
}

const INTENSITY = {
  time: { button: "Time", label: "Time in heart-rate zones", value: "time_s", parts: "time_parts_s", shares: "time_share_pct", format: dur, totalLabel: "sampled time",
    missing: "No qualifying heart-rate samples this week." },
  distance: { button: "Estimated distance", label: "Estimated distance in heart-rate zones", value: "distance_m", parts: "distance_parts_m",
    shares: "distance_share_pct", format: distance, totalLabel: "estimated distance", missing: "No qualifying heart-rate and speed samples this week." },
};
const ZONES = ["Below zone 1", "Zone 1", "Zone 2", "Zone 3", "Zone 4", "Zone 5"];
function zoneRange(floors, i) {
  if (!floors) return "";
  if (!i) return `Under ${floors[0]} bpm`;
  return i === 5 ? `${floors[4]}+ bpm` : `${floors[i - 1]} to <${floors[i]} bpm`;
}

function IntensityMix({ m, points, colours, loading }) {
  const [mode, setMode] = useState("time");
  const [box, width] = useWidth();
  const picker = usePicker(points.length, { resetKey: `${points[0].date}|${points[points.length - 1].date}` });
  const { value, parts, shares, format, label, totalLabel, missing } = INTENSITY[mode];
  const p = points[picker.shown ?? points.length - 1], active = points[picker.sel ?? points.length - 1];
  const selectionText = q => `${weekLabel(q)} · ${q[value] == null ? "No data" : format(q[value])}`;
  const height = 140, gap = Math.min(6, width / points.length / 5);
  const bar = (width - gap * (points.length - 1)) / points.length;
  const max = Math.max(1, ...points.map(q => q[parts]?.reduce((a, b) => a + b, 0) || 0));
  const centres = points.map((_, i) => i * (bar + gap) + bar / 2);
  const indexAt = e => {
    const r = e.currentTarget.getBoundingClientRect();
    return nearest(centres, (e.clientX - r.left) / r.width * width);
  };
  return html`<div class="running-intensity" data-loading=${loading ? "true" : "false"}>
    <div class="seg" role="group" aria-label="Intensity metric">${Object.entries(INTENSITY).map(([key, item]) => html`
      <button key=${key} class=${mode === key ? "on" : ""} aria-pressed=${mode === key} onClick=${() => setMode(key)}>${item.button}</button>`)}</div>
    <div ref=${box}>
      <${PickBar} picker=${picker} hint="Dashes show weeks with missing data">${picker.shown != null && selectionText(p)}<//>
      <svg class="chart hit" viewBox=${`0 0 ${width} ${height + 20}`} style=${{ height: height + 20, touchAction: "pan-y", opacity: loading ? .4 : 1 }}
        ...${sliderProps(picker, `${label} each week. Arrow keys move one week.`, selectionText(active))} ...${picker.on(indexAt)}>
        ${points.map((q, i) => {
          let y = height;
          const x = i * (bar + gap);
          const dim = picker.shown != null && picker.shown !== i;
          return html`<g key=${q.date} opacity=${dim ? .35 : 1}>
            ${q[value] == null && html`<line x1=${x} x2=${x + bar} y1=${height - 2} y2=${height - 2} stroke="var(--dim)" stroke-width="2"/>`}
            ${q[parts]?.map((amount, k) => {
              const h = amount / max * height;
              y -= h;
              return h > 0 && html`<rect key=${k} x=${x} y=${y} width=${bar} height=${h} fill=${colours[k]}/>`;
            })}
            ${picker.sel === i && html`<rect x=${x} y=${Math.min(y, height - 4)} width=${bar} height=${Math.max(4, height - y)}
                fill="none" stroke="var(--text)" stroke-width="1.5"/>`}
          </g>`;
        })}
        <text x="0" y=${height + 15} font-size="11" fill="var(--dim)">${dayMonth(points[0].date)}</text>
        ${points.length > 1 && html`<text x=${width} y=${height + 15} text-anchor="end" font-size="11" fill="var(--dim)">
          ${dayMonth(points[points.length - 1].date)}</text>`}
      </svg>
    </div>
    <h2 class="running-week-title">${weekLabel(p)}</h2>
    ${p[value] != null && html`<div class="running-intensity-total"><strong>${format(p[value])}</strong> <span class="muted">${totalLabel}</span></div>`}
    <div class="running-coverage muted">
      <div>${`Heart-rate time from ${nf(p.hr_runs)} of ${nf(p.n)} runs`}</div>
      <div>${`Estimated distance from ${nf(p.distance_runs)} of ${nf(p.n)} runs${p.distance_runs ? ` · ${dur(p.distance_sample_s)} paired` : ""}`}</div>
    </div>
    ${p.n === 0 && html`<p class="muted">No runs logged this week.</p>`}
    ${p.n > 0 && p[value] == null && html`<p class="muted">${missing}</p>`}
    <dl class="zone-values" aria-label=${`${INTENSITY[mode].button} by zone`}>
      ${ZONES.map((zone, i) => html`<div class="zone-value" key=${zone}>
        <dt><i aria-hidden="true" style=${{ background: colours[i] }}></i>
          <span>${zone}<span class="dim zone-range">${zoneRange(m.floors, i)}</span></span>
        </dt>
        <dd>${p[parts]?.[i] == null ? "—" : format(p[parts][i])}
          ${p[shares]?.[i] != null && html`<span class="dim zone-share">${share(p[shares][i])}</span>`}</dd>
      </div>`)}
    </dl>
    <${MetricKey} items=${[["zones", "Time by zone"], ["estimated_zone_distance", "Estimated distance"],
      ["zone_share", "Share of the selected measure"], ["coverage", "Time and distance sample coverage"]]}/>
  </div>`;
}

window.RunningTrends = { WeekStructure, ZoneReference, IntensityMix, runDays };
})();
