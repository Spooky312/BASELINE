/* The evidence and readings come from the local Recovery API. */
(function () {
const { html, useState, useEffect, useFetch, postJson, nf, dur, Badge, Ring, Skel, SourceChip } = window.H;

const READINGS = {
  weight: ["Weight", "scale", "blue"],
  sleep_seconds: ["Sleep duration", "moon", "blue"],
  hrv: ["Heart rate variability", "pulse", "green"],
  resting_hr: ["Resting heart rate", "heart", "red"],
  body_battery: ["Body Battery", "battery", "green"],
  stress: ["Stress", "wave", "red"],
};
const EVIDENCE = [["meaning", "What it measures"], ["direction", "How to read it"], ["reference", "Reference"],
  ["limitations", "What affects it"]];
const dateFormat = new Intl.DateTimeFormat(undefined, { dateStyle: "medium" });
const timeFormat = new Intl.DateTimeFormat(undefined, { dateStyle: "medium", timeStyle: "short" });
const dateText = d => dateFormat.format(new Date(d + "T12:00:00"));
const timeText = d => timeFormat.format(new Date(d));
const numericInput = value => value === "" ? null : Number(value);
const volume = ml => ml < 1000 ? `${nf(ml)} mL` : `${nf(ml / 1000, ml % 100 === 0 ? 1 : 2)} L`;
const minutes = value => `${nf(value, value % 1 === 0 ? 0 : 1)} min`;
const COLOUR = {
  teal: "var(--teal)", blue: "var(--c-blue)", green: "var(--c-green)", red: "var(--c-red)", lightblue: "var(--c-lightblue)",
};

function ExplanationBox({ evidence, label }) {
  if (!evidence) return null;
  return html`<details class="recovery-explanation">
    <summary>${`About ${label}`}</summary>
    <dl>${EVIDENCE.filter(([key]) => evidence[key]).map(([key, title]) => html`<div key=${key}>
      <dt>${title}</dt><dd>${evidence[key]}</dd></div>`)}</dl>
    ${evidence.sources?.length > 0 && html`<ul aria-label="Sources">${evidence.sources.map(({ title, url }) =>
      html`<li key=${url}><a href=${url} target="_blank" rel="noreferrer">${title}</a></li>`)}</ul>`}
  </details>`;
}

function RecoveryCard({ title, icon, colour, as = "h3", evidence, children }) {
  return html`<article class="card pad recovery-card">
    <div class="recovery-card-heading">
      <${Badge} name=${icon} color=${COLOUR[colour]} size=${33}/>
      <${as}>${title}<//>
    </div>
    <div class="recovery-card-body">${children}</div>
    <${ExplanationBox} label=${title} evidence=${evidence}/>
  </article>`;
}

function GoalProgress({ value, goal, label, valueText }) {
  if (value == null || !(goal > 0)) return null;
  return html`<progress class="recovery-progress" value=${Math.min(value, goal)} max=${goal}
    aria-label=${label} aria-valuetext=${valueText}></progress>`;
}

function TimerReadout({ timer }) {
  const [seconds, setSeconds] = useState(timer.seconds_left);
  useEffect(() => {
    if (timer.state !== "counting" || timer.seconds_left <= 0) return;
    const since = performance.now();
    const tick = setInterval(() => {
      const elapsed = Math.floor((performance.now() - since) / 1000);
      const remaining = Math.max(0, timer.seconds_left - elapsed);
      setSeconds(remaining);
      if (!remaining) clearInterval(tick);
    }, 1000);
    return () => clearInterval(tick);
  }, [timer.state, timer.seconds_left]);

  const missing = timer.state === "missing";
  const ended = timer.state === "ended" || (!missing && seconds <= 0);
  const status = missing ? "No timer entered" : ended ? "Timer ended" : dur(seconds);
  return html`<div class="recovery-timer">
    <div aria-hidden="true"><${Ring} pct=${seconds != null && timer.duration_s ? seconds / timer.duration_s : 0}
      color=${COLOUR.teal} sw=${6} size=${116}>
      <span class="num recovery-timer-face">${missing ? "—" : ended ? "0m" : dur(seconds)}</span><//></div>
    <div>
      <div class="recovery-timer-status" role="timer" aria-label="Watch recovery timer">${status}</div>
      ${timer.ends_at && html`<div class="muted">${ended ? "Ended " : "Ends "}<time dateTime=${timer.ends_at}>${timeText(timer.ends_at)}</time></div>`}
      ${timer.entered_at && html`<div class="muted">Watch reading entered <time dateTime=${timer.entered_at}>${timeText(timer.entered_at)}</time></div>`}
    </div>
  </div>`;
}

function SaveNotice({ notice, section }) {
  if (notice?.section !== section) return null;
  return html`<p class=${"recovery-notice " + (notice.error ? "recovery-error" : "muted")}
    role=${notice.error ? "alert" : "status"}>${notice.message}</p>`;
}

function TimerCard({ timer, asOf, evidence, save, busy, notice }) {
  const [hours, setHours] = useState("");
  const update = async e => {
    e.preventDefault();
    if (hours !== "" && await save("timer", { timer_hours: Number(hours) }, "Watch recovery timer saved.")) setHours("");
  };
  return html`<${RecoveryCard} title="Recovery timer" as="h2" icon="timer" colour="teal" evidence=${evidence}>
    <${TimerReadout} key=${`${timer.ends_at || ""}|${asOf}`} timer=${timer}/>
    <form class="recovery-form" onSubmit=${update}>
      <label htmlFor="recovery-timer-hours">Watch recovery hours</label>
      <p class="muted" id="recovery-timer-help">Enter the hours remaining on your Garmin watch.</p>
      <div class="recovery-form-row">
        <input id="recovery-timer-hours" aria-describedby="recovery-timer-help" type="number" step="any"
          min="0" max="96" inputMode="decimal" placeholder="Hours" value=${hours} onChange=${e => setHours(e.target.value)}/>
        <button class="btn primary sm" type="submit" disabled=${busy || hours === ""}>Save timer</button>
        ${timer.state !== "missing" && html`<button class="btn ghost sm" type="button" disabled=${busy}
          onClick=${() => save("timer", { timer_hours: null }, "Recovery timer cleared.")}>Clear timer</button>`}
      </div>
      <${SaveNotice} notice=${notice} section="timer"/>
    </form>
  <//>`;
}

function IntensityCard({ intensity, evidence, save, busy, notice }) {
  const [draft, setDraft] = useState(null);
  const { weighted_minutes: weighted, goal_minutes: goal, days, elapsed_days: elapsed, start, end } = intensity;
  const input = draft ?? goal ?? "";
  const setGoal = async e => {
    e.preventDefault();
    if (await save("intensity", { weekly_intensity_goal: numericInput(input) }, input === "" ? "Weekly goal cleared." : "Weekly goal saved.")) {
      setDraft(null);
    }
  };
  return html`<${RecoveryCard} title="Weekly intensity" as="h2" icon="bolt" colour="teal" evidence=${evidence}>
    <div class="recovery-meta"><${SourceChip} src=${days ? "garmin" : null}/>${start && end && html`
      <span>${dateText(start)} – ${dateText(end)} · so far</span>`}</div>
    ${weighted == null ? html`<p class="muted">No intensity minutes recorded this week.</p>` : html`
      <div class="recovery-value num">${minutes(weighted)}${goal != null && html`<span class="unit"> / ${minutes(goal)}</span>`}</div>
      <${GoalProgress} value=${weighted} goal=${goal} label="Progress toward weekly intensity goal"
        valueText=${`${minutes(weighted)} of ${minutes(goal)}`}/>
      <p class="muted">${minutes(intensity.moderate_minutes)} moderate · ${minutes(intensity.vigorous_minutes)} vigorous</p>`}
    <p class="muted">${days} of ${elapsed} days this week have both minute counts.</p>
    <form class="recovery-form" onSubmit=${setGoal}>
      <label htmlFor="weekly-intensity-goal">Weekly intensity goal (minutes)</label>
      <p class="muted" id="weekly-intensity-goal-help">Leave blank to clear your goal.</p>
      <div class="recovery-form-row">
        <input id="weekly-intensity-goal" aria-describedby="weekly-intensity-goal-help" type="number"
          min="1" max="20160" inputMode="numeric" placeholder="Minutes" value=${input} onChange=${e => setDraft(e.target.value)}/>
        <button class="btn primary sm" type="submit" disabled=${busy || numericInput(input) === goal}>Save goal</button>
      </div>
      <${SaveNotice} notice=${notice} section="intensity"/>
    </form>
  <//>`;
}

function ReadingMeta({ reading, today }) {
  return html`<div class="recovery-meta">
    <${SourceChip} src=${reading.source}/>
    ${reading.date && html`<time dateTime=${reading.date}>${reading.date === today ? "Today" : dateText(reading.date)}${reading.so_far ? " · so far" : ""}</time>`}
  </div>`;
}

function HydrationCard({ hydration, today, evidence }) {
  const { value_ml: value, goal_ml: goal } = hydration;
  return html`<${RecoveryCard} title="Hydration" icon="drop" colour="lightblue" evidence=${evidence}>
    ${value == null ? html`<p class="muted">No fluid logged today.</p>` : html`
      <${ReadingMeta} reading=${hydration} today=${today}/>
      <div class="recovery-value num">${volume(value)} ${goal != null && html`<span class="unit"> / ${volume(goal)} Garmin goal</span>`}</div>
      <${GoalProgress} value=${value} goal=${goal} label="Progress toward Garmin hydration goal"
        valueText=${`${volume(value)} of ${volume(goal)}`}/>`}
  <//>`;
}

function readingText(key, value, unit, units) {
  if (key === "sleep_seconds") return dur(value);
  if (key === "weight") return units === "imperial" ? `${nf(value / 0.45359237, 1)} lb` : `${nf(value, 1)} kg`;
  const shown = nf(value, value % 1 === 0 ? 0 : 1);
  return unit ? `${shown} ${unit}` : shown;
}

function ReadingCard({ metric, reading, today, units, evidence }) {
  const [title, icon, colour] = READINGS[metric];
  const fmt = n => readingText(metric, n, reading.unit, units);
  return html`<${RecoveryCard} title=${title} icon=${icon} colour=${colour} evidence=${evidence}>
    ${reading?.value == null ? html`<p class="muted">No reading recorded.</p>` : html`
      <${ReadingMeta} reading=${reading} today=${today}/>
      <div class="recovery-value num">${fmt(reading.value)}</div>
      ${reading.usual && html`<p class="muted">Your usual range ${fmt(reading.usual.low)}–${fmt(reading.usual.high)}
        · ${reading.usual.days} readings in ${reading.usual.window} days</p>`}`}
  <//>`;
}

function PersonalReferences({ settings, save, busy, notice }) {
  const [draft, setDraft] = useState({});
  const fields = [["age", "Age (years)", 18, 120, "1"], ["height_cm", "Height (cm)", 100, 250, "any"]];
  const changes = Object.fromEntries(Object.entries(draft).map(([k, v]) => [k, numericInput(v)]).filter(([k, v]) => v !== settings[k]));
  const submit = async e => {
    e.preventDefault();
    if (Object.keys(changes).length && await save("references", changes, "Personal references saved.")) setDraft({});
  };
  return html`<section class="card pad">
    <details class="recovery-references">
      <summary>Age and height references</summary>
      <p class="muted">Optional. Baseline stores these on this computer to show age and height references where they apply.</p>
      <form class="recovery-form" onSubmit=${submit}>
        <div class="recovery-form-row">
          ${fields.map(([key, label, min, max, step]) => html`<label key=${key} class="recovery-reference-field">${label}
            <input type="number" min=${min} max=${max} step=${step} inputMode=${step === "1" ? "numeric" : "decimal"}
              value=${draft[key] ?? settings[key] ?? ""} onChange=${e => setDraft({ ...draft, [key]: e.target.value })}/>
          </label>`)}
          <button class="btn primary sm" type="submit" disabled=${busy || Object.keys(changes).length === 0}>Save references</button>
        </div>
        <${SaveNotice} notice=${notice} section="references"/>
      </form>
    </details>
  </section>`;
}

function Recovery({ syncFinished }) {
  const [revision, setRevision] = useState(0);
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState(null);
  const { data, loading } = useFetch(`/api/recovery?v=${revision}&sync=${encodeURIComponent(syncFinished || "")}`);
  const refresh = () => setRevision(v => v + 1);
  const save = async (section, fields, message) => {
    if (busy) return false;
    setBusy(true);
    setNotice(null);
    const reply = await postJson("/api/recovery", fields);
    const ok = reply.ok !== false && !!reply.settings;
    if (ok) refresh();
    setNotice({ section, message: ok ? message : reply.message || "Could not save the changes.", error: !ok });
    setBusy(false);
    return ok;
  };
  const explanations = data?.explanations || {};
  const disabled = busy || loading;
  return html`<div class="page recovery-page">
    <h1 class="page-title">Recovery</h1>
    ${!data && loading ? html`<${Skel} h=${300}/>`
      : !data?.readings ? html`<div class="note" role="alert">Could not load Recovery.
          <button class="btn ghost sm" type="button" onClick=${refresh}>Retry</button></div>` : html`
      <div class="grid g2 stack recovery-actions">
        <${TimerCard} timer=${data.timer} asOf=${data.as_of} evidence=${explanations.timer} save=${save} busy=${disabled} notice=${notice}/>
        <${IntensityCard} intensity=${data.intensity} evidence=${explanations.intensity} save=${save} busy=${disabled} notice=${notice}/>
      </div>
      <section class="recovery-readings" aria-labelledby="recovery-readings-title">
        <div class="section"><h2 id="recovery-readings-title">Recovery readings</h2></div>
        <div class="grid g3">
          <${HydrationCard} hydration=${data.hydration} today=${data.today} evidence=${explanations.hydration}/>
          ${Object.keys(READINGS).map(metric => html`<${ReadingCard} key=${metric} metric=${metric} reading=${data.readings[metric]}
            today=${data.today} units=${data.units} evidence=${explanations[metric]}/>`)}
        </div>
      </section>
      <${PersonalReferences} settings=${data.settings} save=${save} busy=${disabled} notice=${notice}/>
    `}
  </div>`;
}

window.Recovery = { Recovery };
})();
