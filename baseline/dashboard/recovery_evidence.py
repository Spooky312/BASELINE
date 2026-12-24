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
BMI_REFERENCE = "The CDC adult BMI screening range is 18.5 to below 25 kg/m² from age 20."
SLEEP_REFERENCE = "Recommended daily sleep is 7–9 hours at ages 18–64 and 7–8 hours from age 65."
KG_TO_LB = 1 / 0.45359237

METRICS = {
    "timer": Explanation(
        "Counts down from the Recovery Time you enter from your Garmin watch.",
        "Fewer hours means less time until Garmin estimates you can repeat a similar hard effort.",
        "Update it when your watch changes the estimate. Zero means the saved timer ended.",
        "Garmin can adjust the estimate after activity or as sleep and stress change. "
        "Enter the new watch value when it changes. An expired timer cannot confirm full recovery.",
        (("Garmin Recovery Time", "https://support.garmin.com/en-US/?faq=8ImmxVkZMh4EYYq5Zp2bR8"),
         ("Garmin Personal API", "https://developer.garmin.com/gc-developer-program/personal/swagger-docs/")),
    ),
    "intensity": Explanation(
        "Activity minutes since Monday, with vigorous minutes counted twice.",
        "A higher total means more credited activity toward your goal.",
        "Adult guidance suggests at least 150 moderate or 75 vigorous minutes per week, or a mix.",
        "Garmin's device criteria and coverage can differ from the intensity definitions in activity guidelines. "
        "The weekly total cannot tell you how recovered you are.",
        (("Garmin Intensity Minutes", "https://support.garmin.com/en-GB/?faq=pNU9nnDzzGAHmEavp9rpY8"),
         ("CDC adult activity guidance", "https://www.cdc.gov/physical-activity-basics/guidelines/adults.html")),
    ),
    "hydration": Explanation(
        "How much fluid you logged today.",
        "Higher means you logged more. Your needs vary with heat, exercise and sweat loss.",
        "The displayed goal comes from Garmin when available.",
        "Recorded drinks give only part of total water intake, which also includes food. A log cannot measure hydration status.",
        (("NATA fluid replacement position statement", "https://pubmed.ncbi.nlm.nih.gov/28985128/"),
         ("National Academies total water reference", "https://www.nationalacademies.org/projects/HMD-FNB-19-P-139/publication/10925"),
         ("Apple Health water samples", "https://developer.apple.com/documentation/healthkit/hkquantitytypeidentifier/dietarywater")),
    ),
    "weight": Explanation(
        "Your latest scale reading.",
        "Day-to-day changes often reflect fluid, so compare readings at the same time of day.",
        BMI_REFERENCE,
        "BMI is a population screening measure. It does not distinguish muscle from body fat or set a recovery or weight goal.",
        (("CDC adult BMI categories", "https://www.cdc.gov/bmi/adult-calculator/bmi-categories.html"),
         ("Cheuvront et al., daily body mass variability", "https://pubmed.ncbi.nlm.nih.gov/15673099/")),
    ),
    "sleep_seconds": Explanation(
        "How long your device estimates you slept overnight.",
        "Repeated short nights can make recovery harder.",
        SLEEP_REFERENCE,
        "Population ranges describe total daily sleep, which may include naps. Athlete sleep needs vary, and a wearable estimates sleep.",
        (("National Sleep Foundation recommendations", "https://pubmed.ncbi.nlm.nih.gov/29073398/"),
         ("Walsh et al., athlete sleep consensus", "https://pubmed.ncbi.nlm.nih.gov/33144349/")),
    ),
    "hrv": Explanation(
        "Heart-rate variability (HRV) is how much the time between heartbeats changes.",
        "A drop from your usual range can accompany fatigue or stress.",
        "Compare trends from the same device.",
        "Garmin's overnight HRV and Apple Health SDNN use different methods. " + PERSONAL_RANGE,
        (("Plews et al., interpreting HRV in trained athletes", "https://pubmed.ncbi.nlm.nih.gov/23852425/"),
         ("Plews et al., repeated HRV measurements", "https://pubmed.ncbi.nlm.nih.gov/24334285/")),
    ),
    "resting_hr": Explanation(
        "How many times your heart beats per minute at rest.",
        "Compare changes with your own usual range. Trained people often have a lower resting pulse.",
        "The American Heart Association gives 60–100 bpm for most calm resting adults.",
        "Fitness, sleep, age and other factors influence resting pulse. " + PERSONAL_RANGE,
        (("AHA resting pulse", "https://www.heart.org/en/health-topics/high-blood-pressure/the-facts-about-high-blood-pressure/all-about-heart-rate-pulse"),
         ("Quer et al., daily resting heart rate", "https://pubmed.ncbi.nlm.nih.gov/32023264/")),
    ),
    "body_battery": Explanation(
        "Garmin’s estimate of your energy reserves on a scale up to 100.",
        "Higher means more estimated energy. Compare readings at a similar time of day.",
        "Sleep, activity and stress can all change the score.",
        "The score changes during the day. It is a device estimate of energy reserves rather than a readiness test.",
        (("Garmin Body Battery", "https://support.garmin.com/en-SG/?faq=2qczgfbN00AIMJbX33dRq9"),),
    ),
    "stress": Explanation(
        "Garmin estimates your body’s stress from changes between heartbeats.",
        "Higher means more estimated stress.",
        "Garmin rates 0–25 as rest, 26–50 as low, 51–75 as medium and 76–100 as high.",
        "Exercise and gaps in wear can leave periods unmeasured. A daily average so far can change, and does not measure how you feel.",
        (("Garmin Stress Level", "https://support.garmin.com/en-IE/?faq=WT9BmhjacO4ZpxbCc0EKn9"),),
    ),
}


def _sleep_reference(age: int | None) -> str:
    if age is None:
        return SLEEP_REFERENCE
    hours = "7–8" if age >= 65 else "7–9"
    return f"The National Sleep Foundation recommends {hours} hours a day for your age group."


def weight_screening(age: int | None, height_cm: float | None, weight_kg: float | None) -> dict | None:
    """Optional CDC adult population screening context in canonical units."""
    if age is None or age < 20 or height_cm is None:
        return None
    squared_height = (height_cm / 100) ** 2
    return {"lower_weight_kg": 18.5 * squared_height, "upper_weight_kg_exclusive": 25 * squared_height,
            "bmi": weight_kg / squared_height if weight_kg is not None else None}


def _weight_reference(age: int | None, height_cm: float | None, weight_kg: float | None, imperial: bool) -> str:
    if age is not None and age < 20:
        return "The CDC adult BMI screening range applies from age 20."
    screening = weight_screening(age, height_cm, weight_kg)
    if screening is None:
        return METRICS["weight"].reference
    scale, unit = (KG_TO_LB, "lb") if imperial else (1, "kg")
    low, high = screening["lower_weight_kg"] * scale, screening["upper_weight_kg_exclusive"] * scale
    interval = f"The adult BMI screening range corresponds to about {low:.1f}–{high:.1f} {unit} at your height."
    bmi = screening["bmi"]
    latest = f" Your latest reading gives a BMI of {bmi:.1f} kg/m²." if bmi is not None else ""
    return f"{interval}{latest}"


def explanations(snapshot: dict) -> dict:
    """Use optional profile values only for the published sleep and BMI references."""
    settings, readings = snapshot["settings"], snapshot["readings"]
    age, height = settings["age"], settings["height_cm"]
    weight = (readings.get("weight") or {}).get("value")
    result = {name: info.payload() for name, info in METRICS.items()}
    result["sleep_seconds"]["reference"] = _sleep_reference(age)
    result["weight"]["reference"] = _weight_reference(age, height, weight, snapshot["units"] == "imperial")
    return result
