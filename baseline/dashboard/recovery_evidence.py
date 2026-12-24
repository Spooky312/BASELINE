"""Evidence and reference descriptions for the Recovery metrics."""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Explanation:
    meaning: str
    direction: str
    reference: str
    limitations: str
    sources: tuple[tuple[str, str], ...]

    def payload(self) -> dict:
        return {
            "meaning": self.meaning, "direction": self.direction, "reference": self.reference,
            "limitations": self.limitations,
            "sources": [{"title": title, "url": url} for title, url in self.sources],
        }


PERSONAL_RANGE = (
    "When enough history is available, your usual range is the mean plus or minus one standard deviation "
    "from the preceding 30 days, with at least seven readings."
)
BMI_REFERENCE = "For adults aged 20 and over, the CDC BMI screening interval is 18.5 to below 25 kg/m²."
SLEEP_REFERENCE = "The National Sleep Foundation recommends 7–9 hours for adults aged 18–64 and 7–8 hours from age 65."
KG_TO_LB = 1 / 0.45359237

METRICS = {
    "timer": Explanation(
        "A countdown from the remaining hours you read on your Garmin watch and entered here. "
        "Garmin estimates when you may be ready to repeat a hard effort of similar intensity.",
        "Fewer hours means less time left on that estimate. At zero, the saved timer has ended.",
        "Use the current value on your watch. Garmin describes estimates from zero hours to four days.",
        "Garmin can adjust the estimate after activity or as sleep and stress change. "
        "Enter the new watch value when it changes. An expired timer cannot confirm full recovery.",
        (("Garmin Recovery Time", "https://support.garmin.com/en-US/?faq=8ImmxVkZMh4EYYq5Zp2bR8"),
         ("Garmin Personal API", "https://developer.garmin.com/gc-developer-program/personal/swagger-docs/")),
    ),
    "intensity": Explanation(
        "Garmin moderate minutes plus twice its vigorous minutes, from Monday through today. "
        "A day is counted when both minute totals are available.",
        "A higher total means more credited activity. Progress compares it with the goal you set. Use the "
        "number of logged days to judge a partial week.",
        "General adult guidance uses at least 150 moderate minutes or 75 vigorous minutes per week, or a mix. "
        "This is a public-health reference. Your goal is the amount you choose to track.",
        "Garmin's device criteria and coverage can differ from the intensity definitions in activity guidelines. "
        "The weekly total cannot tell you how recovered you are.",
        (("Garmin Intensity Minutes", "https://support.garmin.com/en-GB/?faq=pNU9nnDzzGAHmEavp9rpY8"),
         ("CDC adult activity guidance", "https://www.cdc.gov/physical-activity-basics/guidelines/adults.html")),
    ),
    "hydration": Explanation(
        "The amount of fluid logged today. The page uses Garmin when present and Apple Health water as a fallback.",
        "A higher figure means more fluid was logged. Both too little and too much fluid can be a problem during exercise.",
        "The Garmin goal, when shown, is the value synced for that day. Exercise needs vary with sweat loss, heat and duration.",
        "Recorded drinks give only part of total water intake, which also includes food. A log cannot measure hydration status.",
        (("NATA fluid replacement position statement", "https://pubmed.ncbi.nlm.nih.gov/28985128/"),
         ("National Academies total water reference", "https://www.nationalacademies.org/projects/HMD-FNB-19-P-139/publication/10925"),
         ("Apple Health water samples", "https://developer.apple.com/documentation/healthkit/hkquantitytypeidentifier/dietarywater")),
    ),
    "weight": Explanation(
        "Your latest scale reading. Day-to-day changes can reflect fluid, stored carbohydrate and digestive contents.",
        "A higher or lower reading has no universal recovery meaning. Compare measurements taken under similar conditions.",
        BMI_REFERENCE + " Enter an adult age and height to see the equivalent screening interval.",
        "BMI is a population screening measure. It does not distinguish muscle from body fat or set a recovery or weight goal.",
        (("CDC adult BMI categories", "https://www.cdc.gov/bmi/adult-calculator/bmi-categories.html"),
         ("Cheuvront et al., daily body mass variability", "https://pubmed.ncbi.nlm.nih.gov/15673099/")),
    ),
    "sleep_seconds": Explanation(
        "The device's estimate of time asleep in the latest recorded overnight period, with the night and source shown.",
        "Regularly falling short of your sleep needs can affect recovery. A longer night alone does not tell you how restful it was.",
        SLEEP_REFERENCE,
        "Population ranges describe total daily sleep, which may include naps. Athlete sleep needs vary, and a wearable estimates sleep.",
        (("National Sleep Foundation recommendations", "https://pubmed.ncbi.nlm.nih.gov/29073398/"),
         ("Walsh et al., athlete sleep consensus", "https://pubmed.ncbi.nlm.nih.gov/33144349/")),
    ),
    "hrv": Explanation(
        "Heart-rate variability (HRV) measures the variation in time between beats, expressed here in milliseconds.",
        "A drop from your own usual range can accompany fatigue or stress. Increases and decreases can both occur with training adaptation.",
        PERSONAL_RANGE + " HRV is compared only within the same data source.",
        "Garmin's overnight HRV and Apple Health SDNN use different methods. A single high or low reading has several possible causes.",
        (("Plews et al., interpreting HRV in trained athletes", "https://pubmed.ncbi.nlm.nih.gov/23852425/"),
         ("Plews et al., repeated HRV measurements", "https://pubmed.ncbi.nlm.nih.gov/24334285/")),
    ),
    "resting_hr": Explanation(
        "A wearable's estimate of your heart rate at rest, in beats per minute.",
        "An increase compared with your own typical readings can be worth noting. A lower rate is common in trained people, "
        "and lower is not always better.",
        PERSONAL_RANGE + " Compare readings from the same source.",
        "Fitness, sleep, age and other factors influence resting pulse. The comparison cannot identify why it changed.",
        (("Quer et al., daily resting heart rate in 92,457 adults", "https://pubmed.ncbi.nlm.nih.gov/32023264/"),),
    ),
    "body_battery": Explanation(
        "Garmin's estimate of energy reserves using heart-rate variability, stress, sleep and activity.",
        "Higher means the watch estimates more reserves. A lower value may follow activity or a poor night.",
        "Garmin uses a scale up to 100. Compare the same device at a similar time of day.",
        "The score changes during the day. It is a device estimate of energy reserves rather than a readiness test.",
        (("Garmin Body Battery", "https://support.garmin.com/en-SG/?faq=2qczgfbN00AIMJbX33dRq9"),),
    ),
    "stress": Explanation(
        "The device's average Garmin stress value from measurements available for that day. The estimate uses heart-rate variability.",
        "A higher figure means Garmin detected more physiological stress. Low values commonly occur while resting.",
        "On Garmin's scale, 0–25 represents rest, 26–50 low, 51–75 medium and 76–100 high. Use these as device labels.",
        "Exercise and gaps in wear can leave periods unmeasured. A daily average so far can change, and does not measure how you feel.",
        (("Garmin Stress Level", "https://support.garmin.com/en-IE/?faq=WT9BmhjacO4ZpxbCc0EKn9"),),
    ),
}


def _sleep_reference(age: int | None) -> str:
    if age is None:
        return SLEEP_REFERENCE
    hours = "7–8" if age >= 65 else "7–9"
    return f"For your age group, the National Sleep Foundation recommends {hours} hours. This is a population reference."


def weight_screening(age: int | None, height_cm: float | None, weight_kg: float | None) -> dict | None:
    """Optional CDC adult population screening context in canonical units."""
    if age is None or age < 20 or height_cm is None:
        return None
    squared_height = (height_cm / 100) ** 2
    return {"lower_weight_kg": 18.5 * squared_height, "upper_weight_kg_exclusive": 25 * squared_height,
            "bmi": weight_kg / squared_height if weight_kg is not None else None}


def _weight_reference(age: int | None, height_cm: float | None, weight_kg: float | None, imperial: bool) -> str:
    if age is not None and age < 20:
        return "The CDC adult BMI screening interval applies from age 20. Use your own comparable weight history here."
    screening = weight_screening(age, height_cm, weight_kg)
    if screening is None:
        return METRICS["weight"].reference
    scale, unit = (KG_TO_LB, "lb") if imperial else (1, "kg")
    low, high = screening["lower_weight_kg"] * scale, screening["upper_weight_kg_exclusive"] * scale
    interval = f"At your entered height, this corresponds to approximately {low:.1f}–{high:.1f} {unit}."
    bmi = screening["bmi"]
    latest = f" Your latest reading gives a BMI of {bmi:.1f} kg/m²." if bmi is not None else ""
    return f"{BMI_REFERENCE} {interval}{latest}"


def explanations(snapshot: dict) -> dict:
    """Use optional profile values only for the published sleep and BMI references."""
    settings, readings = snapshot["settings"], snapshot["readings"]
    age, height = settings["age"], settings["height_cm"]
    weight = (readings.get("weight") or {}).get("value")
    result = {name: info.payload() for name, info in METRICS.items()}
    result["sleep_seconds"]["reference"] = _sleep_reference(age)
    result["weight"]["reference"] = _weight_reference(age, height, weight, snapshot["units"] == "imperial")
    return result
