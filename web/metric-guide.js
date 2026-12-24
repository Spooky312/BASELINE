/* Shared metric evidence and keyboard-accessible disclosures. */
(function () {
const { html, useEffect, useState, useFetch } = window.H;
const { createContext, useContext } = window.React;
const Guide = createContext(null);
const SECTIONS = [
  ["meaning", "What it measures"], ["direction", "How to read it"], ["reference", "Reference"],
  ["comparison", "Your comparison"], ["method", "Method"], ["studied", "Who it was studied on"],
  ["limitations", "What affects it"], ["choices", "This app's own choices"],
];
const GARMIN = { title: "Garmin Personal API", url: "https://developer.garmin.com/gc-developer-program/personal/swagger-docs/" };
const APPLE = { title: "Apple HealthKit data types", url: "https://developer.apple.com/documentation/healthkit/data-types" };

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

function ExplanationBox({ evidence, label, compact = false, summary }) {
  const [open, setOpen] = useState(false);
  if (!evidence) return null;
  const title = `About ${label}`;
  return html`<details class=${"metric-explanation" + (compact ? " compact-help" : "")} onToggle=${e => setOpen(e.currentTarget.open)}>
    <summary aria-label=${summary || compact ? title : undefined}>${summary || (compact ? "About" : title)}</summary>
    ${open && html`<div class="metric-explanation-content">
      <dl>${SECTIONS.filter(([key]) => evidence[key]).map(([key, heading]) => html`<div key=${key}>
        <dt>${heading}</dt><dd>${evidence[key]}</dd></div>`)}</dl>
      ${evidence.sources?.length > 0 && html`<ul aria-label="Sources">${evidence.sources.map(({ title: name, url }) =>
        html`<li key=${url}><a href=${url} target="_blank" rel="noopener noreferrer">${name}</a></li>`)}</ul>`}
    </div>`}
  </details>`;
}

function sourceFallback({ label, field, unit, source, kind }) {
  const src = String(source || "").toLowerCase();
  const provider = src.includes("garmin") ? "Garmin" : src.includes("apple") || field?.startsWith("hk.") ? "Apple Health" : "";
  const unitText = unit ? ` in ${unit}` : "";
  const id = field && field !== label ? ` (source field ${field})` : "";
  return {
    meaning: `${label}${id} is reported${unitText}${provider ? ` by ${provider}` : " in this view"}.`,
    direction: kind === "status"
      ? "This is a reported category. Compare its label and date with the device's other categories."
      : "Higher and lower describe the reported value. Compare the same field, source, units and recording conditions.",
    reference: "A validated target range is unavailable for this field.",
    limitations: "The interpretation depends on how this field was measured, estimated or recorded.",
    sources: provider === "Garmin" ? [GARMIN] : provider === "Apple Health" ? [APPLE] : [],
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
  return html`<${ExplanationBox} label=${title} evidence=${{ ...evidence, method: method || evidence.method, comparison }}
    compact=${compact} summary=${summary}/>`;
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
