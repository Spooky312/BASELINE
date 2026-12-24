# Recovery

Open **Recovery** in the main navigation. It brings together a watch recovery timer, your weekly intensity goal and the latest readings for recovery context. Each card has an **About** box with the method, interpretation and sources.

## Set a timer and goal

1. On a compatible Garmin watch, look up its current **Recovery Time**. Enter the remaining hours in **Watch recovery hours** and choose **Save timer**. Baseline counts down from that reading. Enter a fresh value after your watch updates it. Select **Clear timer** to remove the entry.
2. Enter **Weekly intensity goal (minutes)** and choose **Save goal**. Baseline compares this goal with Garmin moderate minutes plus twice its vigorous minutes. The week begins on Monday. The coverage count shows how many elapsed days supplied both values.
3. Open **Age and height references** to provide your age and height in centimetres if you want the matching sleep guidance and adult BMI screening context. The settings are optional and stored in your local database.

Garmin describes Recovery Time as an estimate for another hard workout of similar intensity. The supported Personal API has a field for recovery heart rate, which is a change in pulse after exercise, but has no documented Recovery Time field. A timer that ends indicates that the saved estimate has elapsed. [Garmin Recovery Time](https://support.garmin.com/en-US/?faq=8ImmxVkZMh4EYYq5Zp2bR8) · [Garmin Personal API](https://developer.garmin.com/gc-developer-program/personal/swagger-docs/)

## Read the cards

| Card | How to use it |
| --- | --- |
| Weekly intensity | Check the contributing days before comparing weekly totals. The 150-minute moderate or 75-minute vigorous adult reference is general physical activity guidance. The progress bar uses the goal you set. [Garmin Intensity Minutes](https://support.garmin.com/en-GB/?faq=pNU9nnDzzGAHmEavp9rpY8) · [CDC activity guidance](https://www.cdc.gov/physical-activity-basics/guidelines/adults.html) |
| Hydration | Shows what you logged today. Garmin and Apple Health can record the same drinks, so the view uses one source. Garmin's goal, when shown, belongs to its log for the same day. Hydration needs vary with sweat loss, duration and conditions. [NATA fluid replacement statement](https://pubmed.ncbi.nlm.nih.gov/28985128/) |
| Weight | Use the dated scale reading and compare like conditions. With age 20 or older and a height, the About box shows the CDC adult BMI screening interval in your chosen weight units and the latest BMI when you have a weigh-in. This is a screening measure with limits for muscular people. [CDC BMI categories](https://www.cdc.gov/bmi/adult-calculator/bmi-categories.html) · [Daily body mass study](https://pubmed.ncbi.nlm.nih.gov/15673099/) |
| Sleep duration | The latest overnight total is an estimate from the recorded source. The population reference is 7–9 hours at ages 18–64 and 7–8 hours from 65. Sleep needs also depend on factors such as training and travel. [National Sleep Foundation](https://pubmed.ncbi.nlm.nih.gov/29073398/) · [Athlete sleep consensus](https://pubmed.ncbi.nlm.nih.gov/33144349/) |
| Heart rate variability | Look at trends from one source. Garmin overnight HRV and Apple Health SDNN are different measures. The usual range gives your readings context. [Plews et al., repeated HRV readings](https://pubmed.ncbi.nlm.nih.gov/24334285/) |
| Resting heart rate | A change from your usual value may be more informative than comparing yourself with other people. Wearable resting pulse is influenced by fitness, sleep and other factors. [Quer et al., resting heart rate cohort](https://pubmed.ncbi.nlm.nih.gov/32023264/) |
| Body Battery and Stress | These are Garmin estimates that may change during the day. Higher Body Battery means higher estimated energy reserve. Higher stress means more physiological stress as estimated by Garmin. Refer to the dated readings and the device scale. [Garmin Body Battery](https://support.garmin.com/en-SG/?faq=2qczgfbN00AIMJbX33dRq9) · [Garmin stress levels](https://support.garmin.com/en-IE/?faq=WT9BmhjacO4ZpxbCc0EKn9) |

A usual range uses the preceding 30 days, at least seven readings from the same source, and the mean plus or minus one standard deviation. This is how Baseline describes your own recent readings. Missing days and numbers remain visible as gaps or blank values. A measured zero is shown as zero.

## Export

**Sources → Export data → Download CSV** includes your underlying records and local settings. Filter `record_type` to `cross_engineered` and use `recovery_intensity` for historical weekly totals and coverage, `recovery_timer` for the saved countdown as of export, `recovery_hydration` for today's fluid log in millilitres and `recovery_screening` for the optional adult BMI context. The intensity goal is shown with the current week because prior goal changes are not tracked as a separate history.

The CSV stays local until you share it. It can include age, height, logged fluids and other private health information.
