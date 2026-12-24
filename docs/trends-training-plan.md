# Running Trends release plan

The Running tab will help you review how consistently you trained and how much of your recorded training fell into each heart-rate zone. Both views use your saved workouts and run locally.

## Delivery

| Phase | Branch | Acceptance |
| --- | --- | --- |
| 1. Project layout and refactor | `feature/baseline-layout` | Group Python modules by responsibility. Separate stateful services from the HTTP entry point. Verify the launcher, command-line tools, static assets and tests against the new layout before starting the features. |
| 2. Week structure | `feature/trends-week-structure` | Show a Monday–Sunday history with session counts, run days, gaps, duration and separate outdoor and indoor totals. Link to the longest outdoor run when its distance is known. Mark the current week as in progress. |
| 3. Intensity mix | `feature/trends-intensity-mix` | Reclassify samples against one set of BPM floors. Allow an explicit save or replacement of that reference. Show sampled time and estimated distance with separate coverage. |
| 4. Trends interface | `feature/trends-planning-ui` | Put both views on Trends → Running. Match the existing period controls, support keyboard and touch, and make missing measurements, preview zones and the incomplete week visible. |
| 5. Integration and documentation | `feature/trends-training-planning` | Merge the sub-branches locally. Add typed CSV rows for calculated values, exercise both features end to end with synthetic data, and update the README and metric documentation. |
| 6. Publication | PR to `main` | Review outgoing commit trees and scan for credentials before pushing. Require GitHub CI, including the privacy, coverage, browser and Docker jobs. Merge the verified head, build the merged source, back up local data, confirm the server and container are idle, and redeploy. |

## Calculation rules

### Week structure

- Use workouts included by the existing counting rules. Assign each to the local Monday–Sunday week in which it started. Count the distinct local dates and show consecutive days without a logged run within that week, through today for the current week.
- Sum the existing overlap-adjusted workout seconds. Add outdoor and indoor distance separately, and keep a distance total unknown when that group has a run without a reported distance.
- Take the maximum recorded outdoor distance in a complete set of outdoor distances. Divide it by that week's outdoor distance for its share. Use zero for an empty total, and leave undefined shares blank.
- Provide completed weeks for comparison and flag the current one as partial. A day without a saved run says only that the app has no run for that date.

### Intensity mix

- Use the saved running reference when available. Before saving, preview with the current running profile, then the general Garmin profile, then the maximum-heart-rate fallback already used by Baseline. Saving copies the five BPM floors and their source to local settings. Replacing the reference explicitly recalculates the whole Trends series with the new set. Workout pages continue to show the boundaries and zone times recorded on the watch when available. [Garmin zone settings and auto detection](https://support.garmin.com/en-PH/?faq=w8qlOr7BQ16Z82HVrevpw9&identifier=886785&tab=topics)
- Assign heart-rate histogram seconds to the highest floor reached, including a bucket below zone 1. Divide a zone's seconds by all classified seconds for its time share.
- Estimate distance using compact 15-second windows with both HR and speed estimates. Multiply recorded seconds in each qualifying window by its mean speed and sum the metres by zone. A run must have at least half of its recorded duration in co-available windows. This threshold governs display coverage. The resulting distance share uses the total estimated distance in those windows as the denominator.
- Display how many runs contributed to time and distance separately. Window averages can smooth zone crossings and may include gaps within a window. A blank distance means there were no qualifying windows. Distance across those windows can differ from the total saved with the workout.
- A five-zone chart shows recorded intensity distribution. It gives no prescribed zone split.

## Verification

Use synthetic workouts for the zero, missing, partial-week, mixed indoor/outdoor and duplicate cases. Verify pinning survives a change to the synced Garmin profile and that replacing it changes the historical comparison as a single series. Check existing workout zone and export behaviour alongside the new CSV provenance. Exercise the page and controls on desktop and phone. Verify the merge and Docker startup from the tested tree.

The next research candidate is a descriptive view of next-morning sleep, HRV and resting heart rate when sources and dates align. Repeat-route benchmarks, interval scoring and additional sport estimates need a representative sample before implementation.
