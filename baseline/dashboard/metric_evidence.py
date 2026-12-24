"""Interpretation used across the dashboard. A reference describes its own population and method."""
from __future__ import annotations

from baseline.dashboard.recovery_evidence import Explanation, explanations as recovery_explanations
from baseline.training import metrics

STEP_STUDY = ("Paluch et al., daily steps and mortality", "https://pubmed.ncbi.nlm.nih.gov/35247352/")
ADULT_ACTIVITY = ("CDC adult physical activity", "https://www.cdc.gov/physical-activity-basics/guidelines/adults.html")
GARMIN = ("Garmin Personal API", "https://developer.garmin.com/gc-developer-program/personal/swagger-docs/")
APPLE = ("Apple HealthKit data types", "https://developer.apple.com/documentation/healthkit/data-types")
WHO_AUDIO = ("WHO–ITU safe listening standard", "https://www.who.int/publications/i/item/9789241515276")
GAIT = ("Studenski et al., gait speed in older adults", "https://pubmed.ncbi.nlm.nih.gov/21205910/")
COLE = ("Cole et al., clinical treadmill recovery", "https://pubmed.ncbi.nlm.nih.gov/10536127/")
MACROS = ("National Academies dietary reference ranges", "https://www.nationalacademies.org/read/27957/chapter/5")
SLEEP_STUDY = ("Phillips et al., sleep regularity", "https://doi.org/10.1038/s41598-017-03171-4")
DEFAULT_REF = "Compare with your own readings under similar conditions. A universal target does not apply."
DEVICE_LIMIT = "Devices, environments and recording coverage can affect the estimate."


def guide(meaning, direction, reference=DEFAULT_REF, limitations=DEVICE_LIMIT, *sources) -> Explanation:
    return Explanation(meaning, direction, reference, limitations, sources)


HEALTH = {
    "steps": guide("Steps recorded across the day. Baseline reconciles overlapping device totals.",
                   "Higher means more recorded steps. A low count can also reflect time without a device.",
                   "In 15 adult cohorts the mortality association levelled off at about 6,000–8,000 steps from age 60 and 8,000–10,000 below 60.",
                   "These are group observations, separate from the displayed device or default goal. The study cannot establish a personal threshold.", STEP_STUDY),
    "distance": guide("Walking and running distance recorded for the day, including movement outside workouts.",
                      "Higher means more distance recorded. Compare similar days and coverage.",
                      "Compare your own days in the same units and with similar device coverage.",
                      "Your dedicated workout distance covers a different time window."),
    "active_energy": guide("Estimated energy used for movement and exercise, in kcal.",
                           "Higher means greater estimated expenditure. Session length, activity and body size influence it.",
                           "Use your own like-for-like days or the source goal when shown.",
                           "Wearables estimate expenditure. Different devices can produce different estimates.", APPLE, GARMIN),
    "total_energy": guide("Estimated combined resting and active energy expenditure, in kcal.",
                          "Higher means a higher estimate of energy use. Day length and activity affect the total.",
                          "Compare complete days from the same device.",
                          "This is expenditure estimated from wearable inputs. Food logs use a separate measurement.", APPLE, GARMIN),
    "exercise_minutes": guide("Device-credited active minutes. Apple Exercise and Garmin intensity minutes use different criteria.",
                              "Higher means more time or credit was recorded. Compare within the same device.",
                              "Adult public-health guidance uses 150 minutes of moderate or 75 minutes of vigorous activity per week.",
                              "The daily goal and each device's counting algorithm differ from the public-health guideline.", ADULT_ACTIVITY),
    "floors": guide("The number of floors climbed estimated by the device.",
                    "Higher means more recorded ascent on that device's floor scale.",
                    "Use your own typical days. There is no general floor-count target.",
                    "Pressure changes, equipment and how you move affect the estimate.", GARMIN, APPLE),
    "walking_hr": guide("Average heart rate while walking.",
                        "Higher means a faster pulse at the recorded walking workload. Compare at similar pace, slope and temperature.",
                        "Use your own same-source history at comparable walking effort.",
                        "A resting pulse range applies to a different measurement.", APPLE),
    "respiration": guide("Breaths per minute estimated during the recorded period. Baseline favours sleep averages when available.",
                         "Higher means faster breathing in that period. Check source, sleep or waking state and changes from your usual range.",
                         "MedlinePlus lists 12–18 breaths/min for a healthy resting adult. A wearable sleep average has its own measurement conditions.",
                         "Sleep stage, altitude and sensor conditions can change a reading. Use the same recording method for trends.",
                         ("MedlinePlus adult vital signs", "https://medlineplus.gov/ency/article/002341.htm")),
    "spo2": guide("Estimated percentage of haemoglobin carrying oxygen, usually an overnight average in Baseline.",
                  "Lower means a lower estimate of oxygen saturation. Compare the same device, conditions and altitude.",
                  "The FDA gives 95–100% for most healthy people using pulse oximetry. Wearable overnight measurements have different conditions.",
                  "Movement, circulation, sensor fit and skin pigmentation can affect oximetry accuracy.",
                  ("FDA Pulse Oximeter Basics", "https://www.fda.gov/consumers/consumer-updates/pulse-oximeter-basics")),
    "vo2max": guide("The device estimates maximal oxygen uptake relative to body mass, in mL/kg/min.",
                    "A higher like-for-like estimate can reflect better aerobic fitness. Weight can also change the relative value.",
                    "Compare your trend within the same device and activity. Laboratory references depend on age, sex and protocol.",
                    "A wearable prediction can differ from a laboratory exercise test.", GARMIN, APPLE),
}

PULSE = guide("Heart rate during the recorded activity, measured in beats per minute.",
              "Higher means faster beating during this activity. Compare with the activity demand, conditions and your own profile.",
              "Use your sport-specific watch zones or your saved BPM reference when one is shown.",
              "A resting reference is measured under different conditions. Sensor quality, heat and activity affect this value.", GARMIN)
DURATION = guide("The time attributed to the activity or portion shown.",
                 "Higher means a longer interval. When comparing sessions, check whether pauses and rest are included.")
PACE = guide("Time required to cover the specified distance.",
             "A lower pace value is faster over the same distance. A higher value takes longer.",
             "Compare the same distance, terrain and conditions. There is no universal training pace.")
WORK = guide("Mechanical output accumulated over the portions with measured power.",
             "Higher means more recorded work, which can reflect higher power, longer duration or both.",
             "Compare recordings from the same power source and workout type.")
AUDIO = guide("The recorded A-weighted sound level. The dose combines exposure level and duration.",
              "A higher level or longer exposure raises the dose. Decibels are logarithmic.",
              "The WHO–ITU adult listening reference is 80 dB(A) for 40 hours per week. At 83 dB(A) the equivalent time is 20 hours.",
              "The app can only include recorded exposure. 100% is the reference dose, not a guarantee about individual hearing risk.", WHO_AUDIO)

MEASURES = {
    "workout_distance": guide("Distance recorded for this workout or its selected part.",
                              "Higher means farther travelled. Indoor, device and GPS measurements can differ."),
    "workout_time": DURATION,
    "moving_time": guide("Time judged to be moving in the recording.", "Higher means more time in motion. Device stop detection can affect it."),
    "elapsed_time": guide("Clock time from start to finish, including stops.", "A higher value means more elapsed clock time."),
    "rest_time": guide("Time recorded between bouts or pool lengths.", "Higher means longer rest in this recording. Desired rest depends on the session."),
    "pace": PACE,
    "speed": guide("Distance travelled per unit time.", "Higher means faster movement. Compare similar conditions and the same sport."),
    "heart_rate": PULSE,
    "cadence": guide("The rate of steps, pedal revolutions or strokes for the activity.",
                     "Higher means more cycles per minute. Efficient cadence depends on speed, sport and technique.",
                     "Compare the same sport and similar effort. There is no universal cadence target."),
    "power": guide("Mechanical output per second, in watts.", "Higher means higher output, with time and device affecting comparisons.",
                   "Compare the same power meter, sport and effort duration."),
    "weighted_power": guide("A power summary that gives greater influence to harder intervals.",
                            "A higher value reflects greater weighted output. Surges can raise it even when mean power is similar.",
                            "Compare the same meter, method and session type."),
    "work": WORK,
    "elevation": guide("Altitude at the recorded point.", "Higher means higher altitude. Use the route and terrain for context."),
    "climb": guide("The sum of upward or downward elevation changes, as labelled.",
                   "Higher means more cumulative vertical travel in that direction. It is distinct from altitude.",
                   "Compare similar routes and elevation sources."),
    "stride": guide("Distance per step or stride as reported by the recording device.",
                    "Higher means more distance per reported step or stride. Pace, terrain and body dimensions affect it."),
    "contact": guide("Time your foot was in contact with the ground during a recorded step.",
                     "Higher means longer contact. Shorter values often accompany faster running, so compare at similar pace."),
    "oscillation": guide("Estimated up-and-down displacement during running.",
                         "Higher means more vertical movement. Pace, body dimensions and sensors affect the comparison."),
    "pool": guide("Pool length and the number of lengths recorded.",
                  "A larger length count means more recorded lengths. Compare distance using the same pool unit and length."),
    "temperature": guide("Temperature reported with the activity.",
                         "Higher means warmer conditions at the sensor. Sun, body heat and air movement can affect wearable readings."),
    "gps_points": guide("The number of stored location samples.", "More points means denser or longer recording. Sample count alone says little about accuracy."),
    "zones": guide("Time or a sampled measurement assigned to heart-rate bands.",
                   "More time in a band means more covered time there. Higher bands represent higher recorded heart rate.",
                   "Use the BPM boundaries and source shown for this workout or for the saved running comparison.",
                   "Different boundaries, pauses, missing heart rate and matched-sensor coverage can change the distribution.", GARMIN),
    "zone_share": guide("Share of the covered time or distance assigned to a zone.",
                        "A higher share means more of the measured total fell in that band. Check the denominator and coverage."),
    "metres_per_beat": guide("Matched distance divided by the estimated heartbeats during those windows.",
                            "Higher means more distance per recorded heartbeat. Compare the same terrain, pace band and recording method."),
    "watts_per_bpm": guide("Time-weighted power relative to heart rate across the paired windows.",
                           "Higher means more output for the recorded pulse. Compare the same meter and similar conditions."),
    "effort": guide("Sum of minutes weighted by heart-rate zone, with overlap handled by training counting rules.",
                    "Higher normally means harder, longer or both. Unrecorded heart rate can leave a gap.",
                    "Compare your own sessions using the same maximum heart-rate method.",
                    "Average-HR fallbacks miss intensity changes within a workout.",
                    ("Shaw et al., session load methods", "https://doi.org/10.3389/fphys.2020.00480")),
    "long_load": guide("A 42-day exponentially weighted average of daily training effort.",
                       "Higher reflects more accumulated effort over recent weeks. It changes gradually.",
                       "Compare to your own recent training with similar heart-rate coverage."),
    "short_load": guide("A 7-day exponentially weighted average of daily training effort.",
                        "Higher reflects more recent effort. It responds more quickly than the long-term value."),
    "balance": guide("Long-term load minus short-term load before that day's effort.",
                     "A negative value means recent effort is above the longer-term average. Positive means the reverse.",
                     "Use the two load curves together. No universal balance threshold applies."),
    "count": guide("The number of included records in the selected group or period.",
                   "Higher means more included records. Check missing days and duplicate handling before comparing."),
    "coverage": guide("The portion of the selected period or activity represented by valid observations.",
                      "Higher means more of the period was measured. Missing observations are unknown.",
                      "Compare coverage alongside the quantity or percentage that was calculated."),
    "sleep_timing": guide("Bed, wake and related clock times inferred from sleep records.",
                          "A later bedtime or wake time shifts the clock time. A larger spread means less consistent timing.",
                          "Compare to your own schedule and the devices that measured each night.",
                          "Shift work, travel, naps and gaps in recording change the interpretation.", SLEEP_STUDY),
    "sleep_stages": guide("Wearable estimates of time asleep, awake and in each sleep stage.",
                          "Higher means more time assigned to that stage. More of one stage is not automatically beneficial.",
                          "Compare sleep across several nights from the same device. Wearable stage percentages have no universal personal target.",
                          "Consumer sensors infer stages from indirect signals.", SLEEP_STUDY),
    "regularity": guide("Sleep Regularity Index compares whether you're asleep or awake at the same clock time on consecutive days.",
                       "A higher score indicates more consistent timing in the recorded periods.",
                       "Compare across weeks with similar recording coverage. A universal personal target does not apply.",
                       "Long gaps, naps and irregular shift schedules can affect the measurement.", SLEEP_STUDY),
    "hrv_variation": guide("How much the recorded HRV values varied in the week relative to their average.",
                           "Higher means more day-to-day variation. Compare only values measured using the same source and method.",
                           "Use your own recorded pattern. There is no universal weekly variability target.",
                           "A few days can be unrepresentative; the app lists coverage.",
                           ("Plews et al., repeated HRV measurements", "https://pubmed.ncbi.nlm.nih.gov/24334285/")),
    "association": guide("Spearman rank association compares how two recorded series move across matched dates.",
                         "Positive values mean higher ranks tend to occur together. Negative values mean one tends to rank lower as the other ranks higher.",
                         "The scale runs from −1 to +1. A value near zero means little monotonic association in these matched readings.",
                         "Timing, device changes, common trends and unmeasured factors can affect the result. This is an association."),
    "walking_speed": guide("Estimated walking speed in m/s.",
                           "Higher means faster walking. Compare similar terrain and mobility conditions.",
                           "Studenski et al. measured usual gait speed on short walks in adults aged 65 and older. About 0.8 m/s corresponded to median life expectancy in their pooled data.",
                           "Short clinical walk tests and free-living device estimates have different protocols.", GAIT),
    "hr_recovery": guide("The drop in heart rate after exercise over the stated interval.",
                         "A higher drop means heart rate fell more during that interval. Effort level and the cool-down protocol matter.",
                         "Cole et al. used a drop of 12 bpm or less after one minute in a specific clinical treadmill protocol.",
                         "Apply that comparison only in its original clinical setting. Use the same pause and measurement method for your own workouts.", COLE),
    "audio": AUDIO,
    "sound_dose": AUDIO,
    "macro_share": guide("The proportions of logged energy attributed to carbohydrate, fat and protein.",
                         "A higher share means more of the logged calories came from that macronutrient. The other shares then make up less.",
                         "National Academies adult references are 45–65% carbohydrate, 20–35% fat and 10–35% protein, as shares of energy.",
                         "This compares logged proportions. Total intake and completeness of the food log still matter.", MACROS),
    "food_intake": guide("The amount of energy or nutrients logged in food records.",
                         "Higher means more was logged. Missing meals and serving estimates change the comparison.",
                         "An appropriate intake depends on the nutrient, life stage and overall diet.",
                         "Logged amounts describe recorded intake, and can differ from actual intake.", MACROS),
}

# Exact field names are important. For example, the generic Garmin `value`
# field occurs in many unrelated datasets and cannot inherit a clinical range.
FIELD_KEYS = {
    "hk.WalkingSpeed": ("walking_speed", "m/s"),
    "hk.HeartRateRecoveryOneMinute": ("hr_recovery", "bpm"),
    "hk.HeadphoneAudioExposure": ("audio", "dBASPL"),
    "hk.EnvironmentalAudioExposure": ("audio", "dBASPL"),
    "hk.DietaryProtein": ("food_intake", "g"),
    "hk.DietaryCarbohydrates": ("food_intake", "g"),
    "hk.DietaryFatTotal": ("food_intake", "g"),
    "hk.DietaryEnergyConsumed": ("food_intake", "kcal"),
    "hk.DietaryWater": ("hydration", ("mL", "L", "fl_oz_us", "fl_oz_imp")),
}

TRAINING_DIRECTIONS = {
    **dict.fromkeys(("pace", "swim_pace", "gap", "steady_pace", "race_times", "best_efforts", "best_swims"),
                    ("A lower time is faster over the same distance. Compare the same conditions or eligible effort.", None)),
    **dict.fromkeys(("speed", "critical_speed", "critical_swim_speed"),
                    ("Higher means faster movement or a higher estimated sustainable speed.", None)),
    **dict.fromkeys(("avg_power", "weighted_power", "best_power", "threshold", "weight_power", "run_power"),
                    ("Higher means greater output or greater output relative to mass, as labelled.",
                     "Compare the same meter and effort duration. There is no universal power target.")),
    **dict.fromkeys(("cadence", "stroke_rate", "stroke_distance"),
                    ("A higher value means more cycles per minute or farther per stroke, as labelled. Match the pace and technique first.",
                     "Compare like equipment and conditions. There is no universal technique target.")),
    **dict.fromkeys(("distance", "indoor_distance", "swim_distance", "time", "sessions", "climb", "calories"),
                    ("Higher means more recorded volume in the displayed period. The useful amount depends on your training plan.", None)),
    "week_structure": ("More run days means more days containing included runs. A larger longest-run share concentrates more outdoor distance in one run.",
                       "Compare completed weeks. Use the recorded day pattern alongside your own schedule."),
    "effort": ("Higher means more heart-rate-weighted work. Check the coverage and the comparison period.", None),
    "long_run": ("Positive values mean the run was longer than the longest eligible run in the preceding 30 days.",
                 "The comparison describes recent training. It cannot predict an individual's injury risk."),
    "zones": ("More time or distance in a band means a larger measured contribution from that band.",
              "Use the displayed BPM boundaries and sensor coverage. There is no prescribed mix."),
    "efficiency": ("Higher means more grade-adjusted distance per heartbeat in eligible data.",
                   "Compare similar intensity and conditions on the same device."),
    "acwr": ("Above 1 means more recent training than the weekly average in the earlier period. Below 1 means less.",
             "There is no validated personal safe range for this ratio."),
    "swolf": ("Lower means fewer seconds plus strokes per length. Compare the same stroke and pool length.", None),
    "decoupling": ("A positive value means less speed for the measured heart rate later in the session. Negative values mean the opposite.",
                   "Compare similar steady workouts. The app's display thresholds are not a universal cut-off."),
    "stride": ("Higher means farther travelled per step. Compare similar pace and terrain.", None),
    "ground_contact": ("Higher means the foot spent more time on the ground. Compare at a similar pace.", None),
    "vertical_oscillation": ("Higher means more up-and-down movement. Pace and body dimensions affect the result.", None),
}


def metric_guide(snapshot: dict) -> dict:
    recovery = recovery_explanations(snapshot)
    health = {key: info.payload() for key, info in HEALTH.items()}
    health.update({key: recovery[key] for key in ("sleep_seconds", "hrv", "resting_hr", "weight", "body_battery", "stress", "hydration")})
    health["resting_hr"] = {
        **health["resting_hr"],
        "reference": health["resting_hr"]["reference"] + " The American Heart Association gives 60–100 bpm for most calm resting adults. Trained people can be lower.",
        "sources": [*health["resting_hr"]["sources"], {"title": "AHA resting pulse",
                    "url": "https://www.heart.org/en/health-topics/high-blood-pressure/the-facts-about-high-blood-pressure/all-about-heart-rate-pulse"}],
    }
    sport = {}
    for metric in metrics.METRICS:
        direction, reference = TRAINING_DIRECTIONS[metric.name]
        info = guide(metric.what, direction, reference or DEFAULT_REF, metric.limits or DEVICE_LIMIT, *metric.sources).payload()
        info.update(method=metric.how, studied=metric.studied, choices=metric.choices)
        for name in metric.sports:
            sport[f"{name}/{metric.name}"] = info
    return {"health": health, "sport": sport, "measures": {key: info.payload() for key, info in MEASURES.items()},
            "fields": FIELD_KEYS}
