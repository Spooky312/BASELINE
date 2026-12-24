# Site-wide metric explanations plan

Extend Recovery's **About** boxes to the metrics on Today, Trends, individual metric pages, day and week recaps, Workouts and the Data catalogue. A metric has the same interpretation wherever it is displayed. A table with repeated measurements explains each metric once in its column or section.

## Phases

| Phase | Branch | Deliverable |
| --- | --- | --- |
| Plan | `feature/metric-explanations` | Inventory the metric surfaces and agree on what qualifies as a reference range. |
| Evidence | `feature/metric-explanations-evidence` | Add shared source metadata, reviewed health reference text, sport-specific direction and specialist metric descriptions. Reuse Recovery and the training registry. |
| Interface | `feature/metric-explanations-ui` | Apply the shared, keyboard-accessible component to overview cards, detail views, workout charts and tables, and source fields. Keep it outside existing navigation actions. |
| Verification | `feature/metric-explanations-tests` | Check registry completeness, reference applicability and unfamiliar fields, then exercise the surfaces with synthetic browser and API data. |
| Integration | `feature/metric-explanations` | Merge the branches, update the README and evidence guide, verify the outgoing files and CI, and open the PR for review. Record meaningful steps in private local context. |

## Reference rules

- **Published references** state the population, units and measurement conditions. For example, a resting pulse reference applies to a calm resting adult, and clinical pulse oximetry context comes with limits for wearable overnight readings. Chart comparisons and explanatory references stay distinct.
- **Personal references** use the existing source-compatible usual ranges. A usual range describes recent readings. Training comparisons use the recorded pace, power meter, pool condition, time period or explicit zone profile that applies to the result.
- **Device scales and goals** name the device or the user goal. A device scale, app threshold or population observation should never be presented as a universal target.
- **Source fields** always have an explanation of their label, unit and provenance where available. Unknown fields remain identifiable even when the device provides too little context to interpret what is favourable. Direction and numerical references are assigned only when the measurement and units are known.
- **Repeated readings** use one explanation per metric in the relevant view. Statuses, identifiers and dates can explain their source or role without implying a high or low interpretation.

## Acceptance

- Explain meaning, high versus low, relevant references and important limits. Include primary guidance, a study or the underlying device documentation when a comparison depends on it.
- Preserve the visible data, chart calculations, links, navigation behaviour and existing study detail. Verify collapsed and expanded boxes with keyboard and touch layouts.
- Use synthetic scenarios to test documented ranges, unknown fields, different sources, zero and missing values, and existing Recovery and workout features. Check Git history and CI before review.
