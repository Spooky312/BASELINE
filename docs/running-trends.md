# Running Trends

Open **Trends → Running** after syncing Garmin or importing Apple Health. Select a card to open its graph. Use the period buttons to change how much history you see, then pick a week on the graph. You can also focus the graph and use the arrow keys.

## Week structure

Use **Week structure** under **Overview** to see how your runs were spread across each Monday–Sunday week.

- **Run days** counts the dates with at least one included run. **Runs** counts the workouts. A day with two runs counts once as a run day.
- **Running time** adds the time used by the workout counting rules, which count overlapping minutes once. The week is taken from each workout's local start date.
- **Outdoor distance** and **Indoor distance** add the distances reported for their respective activities. If a run in a group is missing its distance, that group's total is blank.
- **Longest outdoor run** shows the distance, links to the workout and shows its share of the outdoor total. The share is blank when the total is zero or incomplete.
- **Longest gap** counts consecutive days without a logged run within the selected week. The day labels show which dates had a run. For the current week, the gap counts only through today.

The current week is labelled **so far**. Pick completed weeks to compare their totals on equal calendar periods. A day without a logged run reflects the records available to Baseline.

## Intensity mix

Use **Intensity mix** under **Training load** to compare the heart-rate distribution of your logged runs. Use **Time** for recorded heart-rate time or **Estimated distance** for the distance in windows with both heart rate and speed estimates. The zone share uses the total for the selected measure. The coverage below the graph tells you how many runs contributed to each measure.

### Save a reference for comparisons

1. Sync your watch to Garmin Connect, then press **Sync** in Baseline. **Sources → Training** shows the profiles that Garmin sent. Baseline uses the running profile first, then the general profile, then a maximum-heart-rate fallback.
2. Open **Intensity mix**. The preview uses the current profile. Select **Save current zones** to store those five BPM thresholds in your local database.
3. If the current thresholds change, use **Use updated zones** when you want to compare the full history at the new thresholds. Until then, the saved reference also applies to new runs.

Garmin can update zone boundaries after detecting a new maximum heart rate or lactate threshold on compatible watches. A saved reference compares every week at the same thresholds. The **Zones** tab on an individual workout shows what the watch actually recorded when those details are available. [Garmin heart-rate zone settings](https://support.garmin.com/en-PH/?faq=w8qlOr7BQ16Z82HVrevpw9&identifier=886785&tab=topics)

### Read the coverage

Time comes from stored heart-rate samples. Estimated distance adds mean speed × recorded seconds in the same 15-second windows as heart-rate estimates. A run contributes distance when at least half its recorded duration has usable windows. These averages can smooth short changes in intensity, and the estimated distance can differ from the distance saved by the device. A missing measurement stays blank. A measured zero is shown as zero.

Compare weeks with similar coverage when using the results to inform your own plan. The percentages describe your recordings and use the displayed BPM boundaries.

## Take the data with you

Open **Sources → Export data → Download CSV** and filter `record_type` to `cross_engineered` in the downloaded file.

| Dataset | What it contains |
| --- | --- |
| `running_week_structure` | Run days, workout count, longest gap, counted time, indoor and outdoor distances, longest outdoor distance and share. The day flags and longest workout ID are in `details_json`. |
| `running_intensity_mix` | Coverage and totals plus each zone's seconds, time share, estimated metres and distance share. The BPM floors, zone bounds, reference and coverage are in `details_json`. The lower bound is inclusive and the upper bound is exclusive. Zone 0 is below the first floor. |

The CSV uses metres and seconds. It preserves blank values for unavailable measurements and includes the rest of your saved health and workout history. Review it before sharing.

For implementation details, see the [release plan](trends-training-plan.md) and [training metric inventory](training-metric-inventory.md).
