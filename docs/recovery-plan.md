# Recovery release plan

Add **Recovery** as a top-level tab. It will bring a workout recovery timer, a weekly intensity goal and recent recovery context into one view, with a source and explanation for each number.

## Phases

| Phase | Branch | Deliverable |
| --- | --- | --- |
| 1. Plan | `feature/recovery` | Confirm which supported Garmin and Apple fields exist, how each number is calculated, and which targets are backed by evidence. |
| 2. Regression audit | `testing` | Keep a dedicated unit and regression branch. Audit the recent CSV, recorded Garmin zones, Running Trends and packaged entry points. Add synthetic tests for concrete gaps. Merge the reviewed tests through the integration branch. |
| 3. Recovery data and settings | `feature/recovery-data` | Build a local Recovery API and CSV provenance. Persist personal inputs with the existing preferences store. Test blank, zero, stale and partial data plus settings validation. |
| 4. Recovery interface | `feature/recovery-ui` | Add the desktop and mobile tab, countdown gauge, goal input and metric cards. Show missing data and the date of each recorded value. |
| 5. Metric explanations | `feature/recovery-explanations` | Give every Recovery metric a box explaining what it measures, how to interpret changes, which reference applies and what the source supports. |
| 6. Integration and release | `feature/recovery` | Merge the phase branches, exercise the complete page with synthetic API and browser tests, update README and public documentation, and verify the outgoing files and commit history. Merge the exact CI-tested head to main and verify the local Docker deployment after backup and idle checks. Keep the testing branch available. |
| 7. First-sync follow-up | `testing`, `feature/recovery-first-sync-status` | The first post-merge CI run reproduced an earlier sync-status failure. Add its regression test to `testing`, make SQLite schema setup atomic and keep the job status available during initialisation. Verify the fix in CI and redeploy through the same gates. |

## Data and interpretation

| Metric | Data and method | Range or comparison |
| --- | --- | --- |
| Recovery timer | The current supported Garmin Personal API schema and saved field catalogue have no documented time-until-recovery value. Accept the remaining hours currently displayed on a compatible Garmin watch as an optional user entry. Count down from the time it was saved. | Show when the estimate was entered and when the timer ends. At expiry show that the timer ended. Garmin describes this estimate in relation to a subsequent hard workout. [Garmin Recovery Time](https://support.garmin.com/en-US/?faq=8ImmxVkZMh4EYYq5Zp2bR8) · [Personal API schema](https://developer.garmin.com/gc-developer-program/personal/swagger-docs/) |
| Weekly intensity | Garmin daily moderate minutes + 2 × vigorous minutes, using one reading per type and calendar date. Monday through today, with complete-pair day coverage. | Compare to a self-set goal. Show the public-health equivalent of 150 minutes of moderate or 75 minutes of vigorous aerobic activity as general adult context. [Garmin Intensity Minutes](https://support.garmin.com/en-GB/?faq=pNU9nnDzzGAHmEavp9rpY8) · [CDC adult activity guidance](https://www.cdc.gov/physical-activity-basics/guidelines/adults.html) |
| Hydration | Today's explicitly logged Garmin fluid and, when present, Garmin's own goal. Use Apple Health logged water as a fallback for today without adding both sources together. | Fluid logs measure intake. Exercise needs vary with losses, conditions and duration. Apply the goal only to a reading it accompanies. [NATA fluid replacement position statement](https://pubmed.ncbi.nlm.nih.gov/28985128/) |
| Weight | Use the latest app-reconciled scale value and date. Offer BMI screening context with an optional adult age and height. | Weight alone has no preferred direction. For adults 20 and older the CDC screening reference is BMI 18.5 to below 25. The weight interval derived from height is a screening reference and can misclassify muscular athletes. [CDC adult BMI categories](https://www.cdc.gov/bmi/adult-calculator/bmi-categories.html) |
| Sleep duration | Use the latest completed overnight total and its source. | Show an age-appropriate population reference when age is entered. Sleep needs vary, including for athletes. [National Sleep Foundation recommendations](https://pubmed.ncbi.nlm.nih.gov/29073398/) · [Athlete sleep consensus](https://pubmed.ncbi.nlm.nih.gov/33144349/) |
| Overnight HRV and resting heart rate | Use Baseline's existing daily source reconciliation. Compare the latest value with the preceding 30 days from the same data source when there are at least seven readings. | Interpret trends against a personal range and preserve source dates. A change can have several causes. [HRV in endurance training](https://pubmed.ncbi.nlm.nih.gov/23852425/) · [Daily resting HR cohort](https://pubmed.ncbi.nlm.nih.gov/32023264/) |
| Garmin Body Battery and stress | When available, show Garmin's own latest energy estimate and daily average stress, with source and date. | Use the scale only in the sense Garmin defines. A day's average can be partial. These measurements are context alongside sleep and training. |

Weekly intensity, fluid logs, HRV and resting pulse have no validated individual target that can be calculated from age, weight and height alone. The page will use personal baselines, explicit goals or labelled population references where they apply. Age and height are optional settings saved locally.

## Acceptance

- Each visible metric has a source, timeframe and explanation. Missing or unmeasured values stay blank. A genuine zero remains zero when the source provides it.
- The timer distinguishes a running countdown, expiry and missing entry. Sources and user settings stay local. Mutations use existing Origin and token checks.
- UI and CSV retain the calculation method and provenance. Tests use synthetic records. Actual workout records, keys, context and backups stay outside outgoing changes.
- Run unit and regression tests for previous features, synthetic Recovery API and browser tests on desktop and phone, then CI and a synthetic Docker smoke test. Verify the published tree and image revision. Log phase decisions, tests and deployment in the private activity log.
