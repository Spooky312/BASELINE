"""Interpretation used across the dashboard. A reference describes its own population and method."""
from __future__ import annotations

from baseline.dashboard.recovery_evidence import Explanation, explanations as recovery_explanations
from baseline.training import metrics

STEP_STUDY = ("Paluch et al., daily steps and mortality", "https://pubmed.ncbi.nlm.nih.gov/35247352/")
ADULT_ACTIVITY = ("CDC adult physical activity", "https://www.cdc.gov/physical-activity-basics/guidelines/adults.html")
GARMIN = ("Garmin Personal API", "https://developer.garmin.com/gc-developer-program/personal/swagger-docs/")
GARMIN_SLEEP = ("Garmin sleep tracking and scores", "https://support.garmin.com/en-US/?faq=mBRMf4ks7XAQ03qtsbI8J6")
APPLE = ("Apple HealthKit data types", "https://developer.apple.com/documentation/healthkit/data-types")
APPLE_SUPPORT = ("Apple walking double support", "https://developer.apple.com/documentation/healthkit/hkquantitytypeidentifier/walkingdoublesupportpercentage")
APPLE_STEADINESS = ("Apple walking steadiness", "https://developer.apple.com/documentation/healthkit/hkquantitytypeidentifier/applewalkingsteadiness")
WHO_AUDIO = ("WHO–ITU safe listening standard", "https://www.who.int/publications/i/item/9789241515276")
GAIT = ("Studenski et al., gait speed in older adults", "https://pmc.ncbi.nlm.nih.gov/articles/PMC3080184/")
COLE = ("Cole et al., clinical treadmill recovery", "https://pubmed.ncbi.nlm.nih.gov/10536127/")
MACROS = ("National Academies dietary reference ranges", "https://www.nationalacademies.org/read/27957/chapter/5")
FDA_VALUES = ("FDA Nutrition Facts Daily Values", "https://www.fda.gov/food/nutrition-facts-label/daily-value-nutrition-and-supplement-facts-labels")
SPORT_NUTRITION = ("Thomas et al., nutrition and athletic performance", "https://pubmed.ncbi.nlm.nih.gov/26891166/")
SLEEP_STUDY = ("Phillips et al., sleep regularity", "https://doi.org/10.1038/s41598-017-03171-4")
SLEEP_STAGES = ("Chinoy et al., wearable sleep tracking", "https://pubmed.ncbi.nlm.nih.gov/33378539/")
FIT_ACTIVITY = ("Garmin workout file guide", "https://developer.garmin.com/fit/articles/file-types/activity.html")
RUNNING_DYNAMICS = ("Garmin running dynamics", "https://support.garmin.com/en-IN/?faq=2dHRQGwu9G7u5yfFkNDIV7&tab=topics")
README_URL = "https://github.com/Spooky312/BASELINE/blob/main/README.md"
GUIDE_URL = "https://github.com/Spooky312/BASELINE/blob/main/docs/metric-explanations.md"
WORKOUT_GUIDE = ("Baseline workout metrics", f"{README_URL}#workouts")
LOAD_GUIDE = ("Baseline training load", f"{README_URL}#sports")
RUNNING_GUIDE = ("Baseline running week", "https://github.com/Spooky312/BASELINE/blob/main/docs/running-trends.md")
STATS_GUIDE = ("Baseline chart statistics", f"{GUIDE_URL}#chart-statistics")
PAIRED_GUIDE = ("Baseline paired workout measurements", f"{GUIDE_URL}#paired-workout-measurements")
DEFAULT_REF = ""
DEVICE_LIMIT = "Devices, environments and recording coverage can affect the estimate."


def guide(meaning, direction, reference=DEFAULT_REF, limitations=DEVICE_LIMIT, *sources) -> Explanation:
    return Explanation(meaning, direction, reference, limitations, sources)


def daily_value(nutrient: str, amount: str) -> Explanation:
    return guide(f"Logged intake of {nutrient} from food records.", "Higher means more was logged.",
                 f"The US nutrition label uses {amount} as the Daily Value.",
                 "The log can miss ingredients and meals. Individual intake needs can differ by life stage.", FDA_VALUES)


HEALTH = {
    "steps": guide("Steps your devices recorded across the day.",
                   "A low count can also mean you wore your device less.",
                   "In a large study, the link with lower mortality levelled off around 6,000–8,000 steps from age 60 and 8,000–10,000 below 60.",
                   "These are group observations, separate from the displayed device or default goal. The study cannot establish a personal threshold.", STEP_STUDY),
    "distance": guide("How far you walked or ran across the day.",
                      "Higher means more distance, including movement outside workouts.",
                      DEFAULT_REF,
                      "Your dedicated workout distance covers a different time window."),
    "active_energy": guide("Calories your device estimates you burned through movement.",
                           "Higher usually reflects more or harder activity. Compare days from the same device.",
                           DEFAULT_REF,
                           "Wearables estimate expenditure. Different devices can produce different estimates.", APPLE, GARMIN),
    "total_energy": guide("Estimated calories burned at rest and during activity combined.",
                          "Higher means more estimated energy used. Compare complete days from the same device.",
                          DEFAULT_REF,
                          "This is expenditure estimated from wearable inputs. Food logs use a separate measurement.", APPLE, GARMIN),
    "exercise_minutes": guide("Minutes your device credits as activity.",
                              "Higher means more credited activity. Apple and Garmin count minutes differently.",
                              "Adult guidance suggests at least 150 minutes of moderate or 75 minutes of vigorous activity per week.",
                              "The daily goal and each device's counting algorithm differ from the public-health guideline.", ADULT_ACTIVITY),
    "floors": guide("Estimated number of floors climbed.",
                    "Higher means more recorded climbing. Compare days on the same device.",
                    DEFAULT_REF,
                    "Pressure changes, equipment and how you move affect the estimate.", GARMIN, APPLE),
    "walking_hr": guide("Your average pulse while walking.",
                        "Higher means your heart beat faster. Compare walks at a similar pace and slope.",
                        DEFAULT_REF,
                        "A resting pulse range applies to a different measurement.", APPLE),
    "respiration": guide("Breaths per minute, usually measured during sleep here.",
                         "Higher means faster breathing. Compare with your usual readings in the same conditions.",
                         "A healthy awake adult at rest typically takes 12–18 breaths per minute.",
                         "Sleep stage, altitude and sensor conditions can change a reading. Use the same recording method for trends.",
                         ("MedlinePlus adult vital signs", "https://medlineplus.gov/ency/article/002341.htm")),
    "spo2": guide("Estimated share of haemoglobin in your blood carrying oxygen.",
                  "A lower reading means less estimated blood oxygen.",
                  "The FDA cites 95–100% for most healthy people using pulse oximetry. Wearable overnight readings can differ.",
                  "Movement, circulation, sensor fit and skin pigmentation can affect oximetry accuracy.",
                  ("FDA Pulse Oximeter Basics", "https://www.fda.gov/consumers/consumer-updates/pulse-oximeter-basics")),
    "vo2max": guide("An estimate of how much oxygen you can use during hard exercise, per kilogram.",
                    "A higher result on the same device can reflect better aerobic fitness. Changes in weight also affect it.",
                    DEFAULT_REF,
                    "A wearable prediction can differ from a laboratory exercise test.", GARMIN, APPLE),
}

PULSE = guide("Heartbeats per minute during the recorded period.",
              "Higher means a faster pulse. During exercise, use your own heart-rate zones for context.",
              DEFAULT_REF,
              "A resting reference is measured under different conditions. Sensor quality, heat and activity affect this value.", GARMIN)
DURATION = guide("How long the activity or segment lasted.",
                 "Check whether the time includes pauses before comparing sessions.")
PACE = guide("Time taken per unit of distance, such as minutes per kilometre.",
             "A lower pace value is faster. Compare similar terrain and conditions.",
             DEFAULT_REF)
WORK = guide("Energy delivered as mechanical work, measured in kilojoules.",
             "Higher means more recorded work from greater power, longer time, or both.",
             DEFAULT_REF)
AUDIO = guide("The sound level recorded by your device in A-weighted decibels.",
              "Louder sound uses your weekly allowance faster.",
              "The WHO–ITU adult listening reference is 80 dB(A) for 40 hours per week.",
              "The app can only include recorded exposure. 100% is the reference dose, not a guarantee about individual hearing risk.", WHO_AUDIO)

MEASURES = {
    "workout_distance": guide("How far you travelled in this workout or segment.",
                              "Higher means farther. GPS and indoor equipment can measure distance differently."),
    "workout_time": DURATION,
    "moving_time": guide("Time your device counted you as moving.", "More time in motion means a higher value. Stop detection can differ by device."),
    "elapsed_time": guide("Time from start to finish, including stops.", "A long pause raises elapsed time even when moving time stays the same."),
    "rest_time": guide("Time recorded between bouts or pool lengths.", "Higher means longer breaks. The useful amount depends on the session."),
    "pace": PACE,
    "grade_pace": guide("Estimated pace if you had run on level ground.",
                       "A lower time is faster. Steep descents and uneven GPS elevation can distort the estimate.",
                       DEFAULT_REF,
                       "The terrain model comes from treadmill measurements.",
                       ("Minetti et al., energy cost of walking and running", "https://pubmed.ncbi.nlm.nih.gov/12183501/")),
    "speed": guide("Distance covered per unit of time.", "Higher means faster. Compare the same sport and similar conditions."),
    "heart_rate": PULSE,
    "cadence": guide("Steps, pedal turns or strokes per minute, depending on the sport.",
                     "Higher means more cycles per minute. Compare efforts at a similar speed.",
                     DEFAULT_REF),
    "power": guide("How much mechanical energy you deliver each second, in watts.", "Higher means more output. Compare efforts of similar length from the same meter.",
                   DEFAULT_REF),
    "weighted_power": guide("An estimate of session power that gives harder bursts more weight.",
                            "Surges can raise it even when two workouts have the same average power.",
                            DEFAULT_REF),
    "work": WORK,
    "running_efficiency": guide("Estimated flat-ground distance covered per heartbeat.",
                                "Higher means more distance for the same number of heartbeats. Compare runs at similar effort and in similar weather."),
    "aerobic_decoupling": guide("How your speed for a given heart rate changed during a steady effort.",
                                "A positive value means you covered less distance per heartbeat later. Heat, hills and pacing can affect it."),
    "elevation": guide("Height above sea level at the recorded point.", "Higher means greater altitude. Elevation readings can vary by device or route source."),
    "climb": guide("The total elevation gained or lost, as labelled.",
                   "Higher means more climbing or descending across the route.",
                   DEFAULT_REF),
    "stride": guide("Distance per recorded step or stride, depending on the device.",
                    "Higher means longer steps or strides. Compare at a similar pace."),
    "contact": guide("How long your foot stays on the ground during a step.",
                     "Higher means longer contact. Compare runs at a similar pace."),
    "oscillation": guide("How far your body moves up and down with each running step.",
                         "Higher means more vertical movement. Compare at similar speeds."),
    "pool": guide("The pool size and number of lengths your device recorded.",
                  "More lengths mean more distance in the same pool."),
    "temperature": guide("Temperature recorded at the workout sensor.",
                         "Higher means the sensor was warmer. Sun and body heat can affect the reading."),
    "gps_points": guide("How many GPS positions the workout recorded.", "More points may mean a longer workout or more frequent samples. GPS accuracy can vary at any sample count."),
    "zones": guide("Heart-rate bands that group your workout by intensity.",
                   "Higher zones mean a faster pulse. Check the displayed boundaries and how much of the workout was measured.",
                   DEFAULT_REF,
                   "Different boundaries, pauses, missing heart rate and matched-sensor coverage can change the distribution.", GARMIN),
    "max_hr_setting": guide("The maximum heart rate used to set percentage-based effort bands.",
                           "A higher setting raises the boundaries for those bands. Check where the setting came from.",
                           DEFAULT_REF,
                           "Device estimates and a maximum achieved during an ordinary workout have their own limits.", GARMIN),
    "zone_share": guide("The percentage of measured time or distance in one heart-rate zone.",
                        "Higher means more of the measured workout fell in that zone."),
    "metres_per_beat": guide("Distance covered per estimated heartbeat while speed and pulse were both recorded.",
                            "Higher means more metres per beat. Compare similar terrain and effort."),
    "watts_per_bpm": guide("Average power divided by heart rate when both were recorded.",
                           "Higher means more watts for the measured pulse. Compare the same meter and similar effort."),
    "effort": guide("Points earned from time spent in each heart-rate zone.",
                    "Harder zones earn more points per minute. Missing heart-rate data can reduce coverage.",
                    DEFAULT_REF,
                    "Average-HR fallbacks miss intensity changes within a workout.",
                    ("Shaw et al., session load methods", "https://doi.org/10.3389/fphys.2020.00480")),
    "long_load": guide("Your training effort over roughly six weeks, with recent days counting more.",
                       "Higher means more sustained effort. The value moves gradually.",
                       DEFAULT_REF),
    "short_load": guide("Your training effort over roughly one week, with recent days counting more.",
                        "Higher means a bigger recent workload. It moves faster than long-term load."),
    "balance": guide("Long-term load minus short-term load before today’s training.",
                     "Below zero means recent effort is above your longer-term level. Above zero means recent effort is lower.",
                     DEFAULT_REF),
    "count": guide("Number of eligible records in the selected period.",
                   "Higher means more records were included. Check for gaps before comparing."),
    "coverage": guide("How much of the selected time or activity had usable data.",
                      "Higher means more was measured. Use it to judge how representative the result is.",
                      DEFAULT_REF),
    "sleep_timing": guide("When you went to bed, woke up and reached the middle of your sleep period.",
                          "A bigger spread means your timing varied more from night to night.",
                          DEFAULT_REF,
                          "Shift work, travel, naps and gaps in recording change the interpretation.", SLEEP_STUDY),
    "sleep_stages": guide("How much time your device estimated you spent in each sleep stage.",
                          "Higher means more time in that stage. Use the same device when comparing nights.",
                          DEFAULT_REF,
                          "Consumer sensors infer stages from indirect signals.", SLEEP_STAGES),
    "sleep_score": guide("Garmin’s estimate of how well you slept.",
                         "A higher score means a better night on Garmin’s scale.",
                         "Garmin's 0–100 scale rates 90–100 excellent, 80–89 good, 60–79 fair and below 60 poor.",
                         "The categories describe the watch's estimates. The same sleep can be assessed differently by another device.", GARMIN_SLEEP),
    "sleep_need": guide("Garmin’s estimate of how much sleep you need.",
                        "A higher value means the device suggests a longer night. Compare it with your recorded sleep.",
                        DEFAULT_REF,
                        "Recommendations depend on supported device features and available history.", GARMIN_SLEEP),
    "regularity": guide("How consistently you slept or were in bed at the same times on consecutive days.",
                       "A higher score means more consistent timing. Compare weeks with similar data coverage.",
                       DEFAULT_REF,
                       "Long gaps, naps and irregular shift schedules can affect the measurement.", SLEEP_STUDY),
    "hrv_variation": guide("How much heart-rate variability changed from day to day within a week.",
                           "A higher value means more variation. Compare readings from the same device.",
                           DEFAULT_REF,
                           "A few days can be unrepresentative; the app lists coverage.",
                           ("Plews et al., repeated HRV measurements", "https://pubmed.ncbi.nlm.nih.gov/24334285/")),
    "association": guide("How closely two readings move together across the days both were recorded.",
                         "Positive scores mean values tend to rise together, while negative scores mean one rises as the other falls.",
                         "The scale is −1 to +1. A link alone cannot establish cause.",
                         "Timing, device changes, common trends and unmeasured factors can affect the result. This is an association."),
    "walking_speed": guide("How fast you usually walk, estimated by your device.",
                           "Higher means faster walking. Compare similar routes and conditions.",
                           "In a study of adults aged 65 and older, about 0.8 m/s on a short walk corresponded to median life expectancy.",
                           "Short clinical walk tests and free-living device estimates have different protocols.", GAIT),
    "step_length": guide("Estimated distance between foot placements while walking.",
                         "Higher means longer steps. Compare walks at a similar pace.",
                         DEFAULT_REF, DEVICE_LIMIT, APPLE),
    "double_support": guide("Percentage of walking time with both feet on the ground.",
                            "Higher means more time on both feet. Slower walking can raise it.",
                            "Apple describes 20–40% as typical during a walk.",
                            "Speed, terrain and carrying position affect the estimate.", APPLE_SUPPORT),
    "walking_asymmetry": guide("How often one foot moves at a different speed from the other when walking.",
                               "Higher means less even steps. Compare similar walks.",
                               DEFAULT_REF, DEVICE_LIMIT, APPLE),
    "walking_steadiness": guide("Apple’s estimate of stability while walking.",
                                "Higher means steadier walking on Apple’s scale. Use your device’s category and trend for context.",
                                DEFAULT_REF,
                                "This is a device estimate of walking patterns. It can vary with coverage and setup.", APPLE_STEADINESS),
    "stairs_speed": guide("How quickly you climb or descend stairs, measured vertically.",
                          "Higher means faster movement in the direction shown.",
                          DEFAULT_REF, DEVICE_LIMIT, APPLE),
    "six_minute_walk": guide("How far Apple estimates you could walk in six minutes.",
                              "Higher means a longer estimated distance. Compare your readings from the same method over time.",
                              DEFAULT_REF,
                              "Apple estimates this from everyday walking. A supervised six-minute walk is measured separately.", APPLE),
    "hr_recovery": guide("How much your pulse dropped after exercise.",
                         "A bigger drop means your heart rate came down faster. Compare similar efforts and cool-downs.",
                         "A drop of 12 bpm or less was the cutoff in one clinical treadmill protocol.",
                         "Apply that comparison only in its original clinical setting. Use the same pause and measurement method for your own workouts.", COLE),
    "audio": AUDIO,
    "sound_dose": guide("Your weekly sound exposure from recorded listening time and volume.",
                        "Higher means more exposure.",
                        "Baseline uses the adult listening reference of 80 dB(A) for 40 hours per week as 100%.", AUDIO.limitations, WHO_AUDIO),
    "sound_time": guide("Time covered by the recorded sound exposure.",
                         "More time at the same volume raises your weekly dose.",
                         "The WHO–ITU adult listening reference is 80 dB(A) for 40 hours per week.", AUDIO.limitations, WHO_AUDIO),
    "macro_share": guide("The share of logged calories from each of carbohydrate, fat and protein.",
                         "A higher share means more of the logged energy came from that nutrient.",
                         "Adult references are 45–65% carbohydrate, 20–35% fat and 10–35% protein.",
                         "This compares logged proportions. Total intake and completeness of the food log still matter.", MACROS),
    "food_intake": guide("Calories or nutrients recorded in your food log.",
                         "Higher means more was logged. Missing meals can make intake look lower.",
                         DEFAULT_REF,
                         "Logged amounts describe recorded intake, and can differ from actual intake.", MACROS),
    "protein": guide("Grams of protein in your logged food.", "Higher means more was logged.",
                     "A sports nutrition guideline gives 1.2–2.0 g per kg of body mass per day for athletes.",
                     "Needs depend on training and nutrition context. This is an athlete reference and the food log can be incomplete.", SPORT_NUTRITION),
    "sodium": guide("Milligrams of sodium in your logged food.", "Higher means more was logged.",
                    "The US nutrition label uses 2,300 mg as the Daily Value.",
                    "The log can miss ingredients and meals. Individual needs and clinical guidance may differ.", FDA_VALUES),
    "fibre": guide("Grams of fibre in your logged food.", "Higher means more was logged.",
                   "The US nutrition label uses a Daily Value of 28 g for a 2,000 kcal diet.",
                   "The Daily Value describes the label reference. Food logs can be incomplete.", FDA_VALUES),
    "saturated_fat": daily_value("saturated fat", "20 g"),
    "cholesterol": daily_value("cholesterol", "300 mg"),
    "potassium": daily_value("potassium", "4,700 mg"),
    "calcium": daily_value("calcium", "1,300 mg"),
    "iron": daily_value("iron", "18 mg"),
    "vitamin_c": daily_value("vitamin C", "90 mg"),
    "statistics": guide("A summary of readings in the selected period.",
                        "The median is the middle reading and the 25th to 75th percentiles span the middle half. Use coverage to see how many days were recorded.",
                        DEFAULT_REF,
                        "Missing days are tracked in coverage. An incomplete interval can change the distribution."),
    "api_budget": guide("Garmin API requests used against the current hourly allowance.",
                        "At the hourly cap, syncing waits for the next window.",
                        DEFAULT_REF,
                        "The request count describes sync traffic. It does not measure how many health readings were found."),
    "import_age": guide("How much Apple Health history was imported and how recent it is.",
                        "More days means more history. An older last date means your recent history is missing.",
                        DEFAULT_REF,
                        "Each imported day may contain a different mix of readings."),
    "backup_storage": guide("How many database copies Baseline kept and how much space they use.",
                            "More copies take more space and can provide more restore points. Use their dates to choose a copy.",
                            DEFAULT_REF,
                            "Counts and sizes describe saved copies. Check the copy date for the restore point you need."),
    "run_gap": guide("Longest stretch of days in the displayed week without a counted run.",
                     "Higher means a longer gap. Rest days and unrecorded runs both count as gaps."),
    "long_run_share": guide("The longest outdoor run as a percentage of the week’s outdoor running distance.",
                            "Higher means more of the week’s distance came from that one run.",
                            DEFAULT_REF),
    "estimated_zone_distance": guide("Estimated distance covered at each heart-rate intensity.",
                                     "Higher means more measured distance in that zone. The estimate uses periods with both speed and heart rate.",
                                     DEFAULT_REF,
                                     "Speed averages can smooth changes and unmatched windows are omitted."),
}

# Exact field names are important. For example, the generic Garmin `value`
# field occurs in many unrelated datasets and cannot inherit a clinical range.
FIELD_KEYS = {
    "hk.WalkingSpeed": ("walking_speed", "m/s"),
    "hk.WalkingStepLength": ("step_length", "cm"),
    "hk.WalkingDoubleSupportPercentage": ("double_support", "%"),
    "hk.WalkingAsymmetryPercentage": ("walking_asymmetry", "%"),
    "hk.AppleWalkingSteadiness": ("walking_steadiness", "%"),
    "hk.StairAscentSpeed": ("stairs_speed", "m/s"),
    "hk.StairDescentSpeed": ("stairs_speed", "m/s"),
    "hk.SixMinuteWalkTestDistance": ("six_minute_walk", "m"),
    "hk.HeartRateRecoveryOneMinute": ("hr_recovery", "bpm"),
    "hk.HeadphoneAudioExposure": ("audio", ("dBASPL", "dB")),
    "hk.EnvironmentalAudioExposure": ("audio", ("dBASPL", "dB")),
    "hk.HeadphoneAudioExposure.hours": ("sound_time", "h"),
    "hk.EnvironmentalAudioExposure.hours": ("sound_time", "h"),
    "hk.DietaryProtein": ("protein", "g"),
    "hk.DietaryCarbohydrates": ("food_intake", "g"),
    "hk.DietaryFatTotal": ("food_intake", "g"),
    "hk.DietaryFatSaturated": ("saturated_fat", "g"),
    "hk.DietaryFatMonounsaturated": ("food_intake", "g"),
    "hk.DietaryFatPolyunsaturated": ("food_intake", "g"),
    "hk.DietarySugar": ("food_intake", "g"),
    "hk.DietaryCholesterol": ("cholesterol", "mg"),
    "hk.DietaryPotassium": ("potassium", "mg"),
    "hk.DietaryCalcium": ("calcium", "mg"),
    "hk.DietaryIron": ("iron", "mg"),
    "hk.DietaryVitaminC": ("vitamin_c", "mg"),
    "hk.DietaryEnergyConsumed": ("food_intake", "kcal"),
    "hk.DietarySodium": ("sodium", "mg"),
    "hk.DietaryFiber": ("fibre", "g"),
    "hk.DietaryWater": ("hydration", ("mL", "L", "fl_oz_us", "fl_oz_imp")),
    "dailySleepDTO.sleepTimeSeconds": ("sleep_seconds", "s"),
    "sleepTimeSeconds": ("sleep_seconds", "s"),
    "dailySleepDTO.sleepScores.overall.value": ("sleep_score", ""),
    "sleepScores.overall.value": ("sleep_score", ""),
    "dailySleepDTO.sleepNeed.actual": ("sleep_need", "s"),
    "dailySleepDTO.sleepNeed.baseline": ("sleep_need", "s"),
    "restingHeartRate": ("resting_hr", "bpm"),
    "heartRate.restingValue": ("resting_hr", "bpm"),
    "hrvSummary.lastNightAvg": ("hrv", "ms"),
    "avgSleepSpO2": ("spo2", "%"),
    "latestWeight.weight": ("weight", "kg"),
    "bodyBatteryMostRecentValue": ("body_battery", ("", "of 100")),
}

TRAINING_DIRECTIONS = {
    **dict.fromkeys(("pace", "swim_pace", "gap", "steady_pace", "race_times", "best_efforts", "best_swims"),
                    ("A lower time is faster over the same distance. Compare like conditions.", "")),
    **dict.fromkeys(("critical_speed", "critical_swim_speed"),
                    ("A lower time per distance means a faster estimated pace.", "The estimate depends on how hard the test efforts were.")),
    **dict.fromkeys(("avg_power", "weighted_power", "best_power", "run_power"),
                    ("Higher means more power. Compare similar efforts from the same meter.", "")),
    **dict.fromkeys(("cadence", "stroke_rate"),
                    ("Higher means more movement cycles per minute. Compare at a similar speed.", "")),
    **dict.fromkeys(("distance", "indoor_distance", "swim_distance"),
                    ("Higher means farther. Compare totals within one sport and setting.", "")),
    "speed": ("Higher means faster. Compare similar terrain and conditions.", ""),
    "time": ("Higher means more time spent training in the selected period.", ""),
    "sessions": ("Higher means more workouts were counted in the selected period.", ""),
    "climb": ("Higher means more total elevation gained over the route.", ""),
    "calories": ("Higher means more estimated energy used. Compare readings from the same device.", ""),
    "threshold": ("Higher means more estimated power. In one study, riders lasted about 34 minutes at this estimate.",
                  "The app uses 95% of a recent 20-minute effort and favours marked tests."),
    "weight_power": ("Higher means more watts per kilogram. A change in body weight can also move the result.", ""),
    "stroke_distance": ("Higher means each stroke took you farther. Compare at a similar pace with the same stroke.", ""),
    "week_structure": ("A larger longest-run share means one run made up more of the week’s distance.", "Compare completed weeks."),
    "effort": ("Harder heart-rate zones earn more points per minute. Missing heart rate can affect the result.", ""),
    "long_run": ("Above zero means you ran farther than your longest eligible run in the previous 30 days.",
                 "Below zero means you ran a shorter distance."),
    "zones": ("Higher bands mean a faster pulse. Check the zone boundaries and how much data was recorded.", ""),
    "efficiency": ("Higher means more distance per heartbeat after adjusting for hills.", "Compare similar conditions and effort."),
    "acwr": ("Above 1 means more in the last week than your weekly average for the three weeks before. Below 1 means less.", ""),
    "swolf": ("Lower means fewer seconds or strokes for a length. Compare the same stroke and pool size.", ""),
    "decoupling": ("Above zero means you covered less distance per heartbeat later in the run. Below zero means you covered more.", ""),
    "stride": ("Higher means longer steps. Compare runs at similar pace.", ""),
    "ground_contact": ("Higher means the foot stayed on the ground longer. Compare at a similar pace.", ""),
    "vertical_oscillation": ("Higher means more up-and-down movement. Compare at a similar pace.", ""),
}


MEASURE_REFERENCES = {
    **dict.fromkeys(("stride", "contact", "oscillation"), RUNNING_DYNAMICS),
    **dict.fromkeys(("long_load", "short_load", "balance"), LOAD_GUIDE),
    **dict.fromkeys(("run_gap", "long_run_share", "estimated_zone_distance", "zone_share"), RUNNING_GUIDE),
    **dict.fromkeys(("count", "coverage"), STATS_GUIDE),
    **dict.fromkeys(("metres_per_beat", "watts_per_bpm", "running_efficiency", "aerobic_decoupling"), PAIRED_GUIDE),
    "association": ("NIST guide to rank correlation", "https://itl.nist.gov/div898/software/dataplot/refman2/ch2/rankcorr.pdf"),
    "statistics": ("NIST guide to percentiles", "https://itl.nist.gov/div898/handbook/prc/section2/prc262.htm"),
    "api_budget": ("Baseline sync settings", f"{README_URL}#automatic-sync"),
    "import_age": ("Baseline Apple Health import", f"{README_URL}#4-bring-in-your-apple-health-history"),
    "backup_storage": ("Baseline backup guide", f"{README_URL}#backups"),
}


def cited(info: Explanation, fallback: tuple[str, str]) -> dict:
    data = info.payload()
    if not data["sources"]:
        title, url = fallback
        data["sources"] = [{"title": title, "url": url}]
    return data


def metric_guide(snapshot: dict) -> dict:
    recovery = recovery_explanations(snapshot)
    health = {key: cited(info, APPLE) for key, info in HEALTH.items()}
    health.update({key: recovery[key] for key in ("sleep_seconds", "hrv", "resting_hr", "weight", "body_battery", "stress", "hydration")})
    sport = {}
    for metric in metrics.METRICS:
        direction, reference = TRAINING_DIRECTIONS[metric.name]
        explanation = guide(metric.what, direction, reference, metric.limits or DEVICE_LIMIT, *metric.sources)
        is_running_plan = metric.sports == ("running",) and metric.name in ("week_structure", "zones")
        fallback = RUNNING_GUIDE if is_running_plan else WORKOUT_GUIDE
        info = cited(explanation, fallback)
        info.update(method=metric.how, studied=metric.studied, choices=metric.choices)
        for name in metric.sports:
            sport[f"{name}/{metric.name}"] = info
    measures = {key: cited(info, MEASURE_REFERENCES.get(key, FIT_ACTIVITY)) for key, info in MEASURES.items()}
    return {"health": health, "sport": sport, "measures": measures, "fields": FIELD_KEYS}
