/* Shared metric evidence and keyboard-accessible disclosures. */
(function () {
const { html, useEffect, useState, useFetch } = window.H;
const { createContext, useContext } = window.React;
const Guide = createContext(null);
const GARMIN = { title: "Garmin Personal API", url: "https://developer.garmin.com/gc-developer-program/personal/swagger-docs/" };
const APPLE = { title: "Apple HealthKit data types", url: "https://developer.apple.com/documentation/healthkit/data-types" };
const BASELINE = { title: "Baseline metric guide", url: "https://github.com/Spooky312/BASELINE/blob/main/docs/metric-explanations.md" };

function GuideProvider({ refreshKey, children }) {
  const [version, setVersion] = useState(0);
  const { data } = useFetch(`/api/metric-guide?v=${version}&sync=${encodeURIComponent(refreshKey)}`);
  useEffect(() => {
    const refresh = () => setVersion(v => v + 1);
    window.addEventListener("baseline:metric-guide", refresh);
    return () => window.removeEventListener("baseline:metric-guide", refresh);
  }, []);
  return html`<${Guide.Provider} value=${data}>${children}<//>`;
}

function ExplanationBox({ evidence, label, context, compact = false, summary }) {
  const [open, setOpen] = useState(false);
  if (!evidence) return null;
  const title = `About ${label}`;
  const sources = evidence.sources?.length ? evidence.sources.slice(0, 2) : [BASELINE];
  return html`<details class=${"metric-explanation" + (compact ? " compact-help" : "")} onToggle=${e => setOpen(e.currentTarget.open)}>
    <summary aria-label=${summary || compact ? title : undefined}>${summary || (compact ? "About" : title)}</summary>
    ${open && html`<div class="metric-explanation-content">
      <p class="metric-explanation-text">${[evidence.meaning, evidence.direction, evidence.reference].filter(Boolean).join(" ")}</p>
      ${context && html`<p class="metric-explanation-context">${context}</p>`}
      <ul class="metric-references" role="list" aria-label="References">${sources.map(({ title: name, url }) =>
        html`<li key=${url}><a href=${url} target="_blank" rel="noopener noreferrer">${name}</a></li>`)}</ul>
    </div>`}
  </details>`;
}

function sourceFallback({ label, field, unit, source, kind }) {
  const src = String(source || "").toLowerCase();
  const provider = src.includes("garmin") ? "Garmin" : src.includes("apple") || field?.startsWith("hk.") ? "Apple Health" : "";
  const unitText = unit ? ` in ${unit}` : "";
  const id = field && field !== label ? ` (source field ${field})` : "";
  return {
    meaning: `${label}${id} is recorded${unitText}${provider ? ` by ${provider}` : ""}.`,
    direction: kind === "status"
      ? "Compare the reported category with earlier readings."
      : "Compare readings from the same source and unit. A validated target range is unavailable.",
    sources: [provider === "Garmin" ? GARMIN : provider === "Apple Health" ? APPLE : BASELINE],
  };
}

function lookup(data, category, key, field, unit, label) {
  if (!data) return null;
  if (field) {
    const entry = Object.hasOwn(data.fields || {}, field) ? data.fields[field] : null;
    if (!entry) return null;
    const [measure, supported] = entry;
    const units = [supported].flat().map(u => u.toLowerCase());
    const actual = String(unit || "").toLowerCase().trim();
    if (!units.includes(actual)) return null;
    return data.measures?.[measure] || data.health?.[measure];
  }
  const section = data[category];
  return section && Object.hasOwn(section, key || label) ? section[key || label] : null;
}

function MetricHelp({ metric, category = "health", field, label, unit, source, kind, method, comparison, compact, summary, fallback }) {
  const data = useContext(Guide);
  const title = label || field || metric;
  const entry = kind === "status" ? null : lookup(data, category, metric, field, unit, title);
  const evidence = entry || fallback ||
    sourceFallback({ label: title, field, unit, source, kind });
  return html`<${ExplanationBox} label=${title} evidence=${evidence} context=${method || comparison} compact=${compact} summary=${summary}/>`;
}

function MetricKey({ items, title = "Metric explanations" }) {
  if (!items.length) return null;
  return html`<details class="metric-key">
    <summary>${title}</summary>
    <div class="metric-key-items">${items.map(([metric, label, options]) => html`<${MetricHelp} key=${metric}
      category="measures" metric=${metric} label=${label} ...${options || {}}/>`)}</div>
  </details>`;
}

window.MetricGuide = { GuideProvider, ExplanationBox, MetricHelp, MetricKey };
})();
