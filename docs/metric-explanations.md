# Metric explanations

Open **About** next to a reading for a short explanation of what it measures and how to read it. Relevant ranges and links to a study, guide or device article follow the explanation. Use **Metric explanations** or **Column explanations** for a chart or table. On sport trend details, open **How this works**. Use Enter or Space to open and close the boxes with a keyboard.

| Where | What is explained |
| --- | --- |
| Today, day and week recaps | Health readings, goals, sleep stages and timing, activity totals and weekly training load |
| Trends and metric details | Health and sport trends, weekly running volume and intensity, chart statistics and data coverage |
| Recovery | Watch countdown, weekly intensity, hydration and recovery readings |
| Workouts | Pace, time, distance, effort, zones, splits, recorded sensors and derived values |
| Data | Garmin and Apple Health fields, nutrition, mobility, hearing, correlations and source table columns |
| Sources | Garmin request budget, Apple Health import coverage, backup counts and storage |

## How to read a reference

- **A published range** describes the study population, units and measurement conditions. The box links to the source. A range measured during a clinical test applies to that test protocol. Wearable readings have their own sources of error and recording conditions.
- **Your usual range** describes the readings in Baseline. It is the mean ± one standard deviation over the preceding 30 days with at least seven observations, using the same source where required. An optional age or height saved in Recovery can add context for sleep and weight. Body mass index is an adult screening measure.
- **A scale or goal** tells you how the device, app or user defined the comparison. Garmin Body Battery and stress use vendor scores. Workout zone boundaries come from the applicable watch profile or the saved reference. Use the displayed coverage to judge the comparison.
- **An unfamiliar field** shows its feed, unit and field identifier when available. A published reference applies only to a verified measurement in compatible units. An unfamiliar status is shown as a category. Compare like-for-like recordings while its interpretation is unknown.

## Examples of evidence

| Metric | Basis of the comparison |
| --- | --- |
| Resting heart rate | Published calm adult resting pulse range. Training status, medication and other factors can affect the value. [American Heart Association](https://www.heart.org/en/health-topics/high-blood-pressure/the-facts-about-high-blood-pressure/all-about-heart-rate-pulse) |
| Respiratory rate and blood oxygen | Reference context for healthy resting adults and pulse oximetry respectively. An overnight wearable series has different measurement conditions. [MedlinePlus](https://medlineplus.gov/ency/article/002341.htm), [FDA](https://www.fda.gov/consumers/consumer-updates/pulse-oximeter-basics) |
| Steps and walking speed | Age-group step observations and a short clinical walking test in older adults, each with its study conditions. [Paluch et al.](https://pubmed.ncbi.nlm.nih.gov/35247352/), [Studenski et al.](https://pmc.ncbi.nlm.nih.gov/articles/PMC3080184/) |
| One-minute heart-rate recovery | Threshold from a specific treadmill testing protocol. Compare your wearable results after workouts with similar efforts and cool-downs. [Cole et al.](https://pubmed.ncbi.nlm.nih.gov/10536127/) |
| Hearing | Weekly adult sound exposure reference based on both level and time. [WHO–ITU standard](https://www.who.int/publications/i/item/9789241515276) |
| Nutrition | Adult energy-share ranges, athlete protein guidance and label Daily Values. The amount shown depends on the completeness of your food log. [National Academies](https://www.nationalacademies.org/read/27957/chapter/5), [Thomas et al.](https://pubmed.ncbi.nlm.nih.gov/26891166/), [FDA](https://www.fda.gov/food/nutrition-facts-label/daily-value-nutrition-and-supplement-facts-labels) |
| Garmin Sleep Score | The device's four score categories. [Garmin sleep tracking](https://support.garmin.com/en-US/?faq=mBRMf4ks7XAQ03qtsbI8J6) |

## Chart statistics

**Count** is the number of included records, such as workouts or days with a reading. **Coverage** is how much of the selected interval those records represent. Check coverage before comparing totals or averages where devices were worn for different lengths of time. [NIST guide to percentiles](https://itl.nist.gov/div898/handbook/prc/section2/prc262.htm)

## Paired workout measurements

Baseline compares speed, distance or power with heart rate over parts of a workout where both readings are available. **Metres per beat** divides matched distance by estimated heartbeats. **Watts per bpm** divides average power by average heart rate over matching samples.

**Running efficiency** adjusts speed for hills before comparing distance per heartbeat. **Aerobic decoupling** compares adjusted speed per heartbeat across the first and second halves of a steady run. Compare similar workouts with good sensor coverage. [Training metric inventory](training-metric-inventory.md)

## About this guide

The app uses the same explanation catalogue across pages. `baseline/dashboard/metric_evidence.py` links raw fields to an exact measurement and compatible units. The sport registry in `baseline/training/metrics.py` holds the full methods, study populations and limitations. Recovery references use the preferences already stored in the local database. Source pages open when you click their links.
