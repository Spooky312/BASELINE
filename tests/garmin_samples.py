"""Made-up Garmin replies, shaped as Garmin's Personal API documents them.
Nothing here is real data. Used by the unit tests and the sample database."""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone


def sleep(d: str, n: int) -> dict:
    """Garmin's dailySleep reply wraps the night in dailySleepDTO, which its docs leave out."""
    return {"dailySleepDTO": {
        "calendarDate": d, "sleepTimeSeconds": 27000 + n * 60, "napTimeSeconds": 1200, "deepSleepSeconds": 5400,
        "lightSleepSeconds": 15000, "remSleepSeconds": 6600, "awakeSleepSeconds": 900, "awakeCount": 2, "avgSleepStress": 18.0,
        "sleepScores": {"overall": {"value": 70 + n % 10, "qualifierKey": "GOOD" if n % 3 else "FAIR"},
                        "deepPercentage": {"value": 20, "qualifierKey": "EXCELLENT", "optimalStart": 16.0, "optimalEnd": 33.0}},
        "sleepNeed": {"calendarDate": d, "baseline": 480, "actual": 470 + n % 20, "feedback": "NO_CHANGE_BALANCED"},
        "dailyNapDTOS": [{"calendarDate": d, "napTimeSec": 1200, "napFeedback": "IDEAL_TIMING_IDEAL_DURATION", "napSource": 0}],
        "breathingDisruptionSeverity": "NONE", "userNote": "a private note that is never shown"}}


def body_battery(d: str, n: int) -> list:
    # Only the list naming the columns of the readings: the readings, every few minutes, are too many to keep.
    return [{"date": d, "charged": 60 + n, "drained": 55 + n,
             "bodyBatteryValueDescriptorDTOList": [{"bodyBatteryValueDescriptorIndex": 0, "bodyBatteryValueDescriptorKey": "timestamp"},
                                                   {"bodyBatteryValueDescriptorIndex": 1, "bodyBatteryValueDescriptorKey": "bodyBatteryLevel"}],
             "bodyBatteryActivityEvent": [
                 {"eventType": "SLEEP", "durationInMilliseconds": 27_000_000, "bodyBatteryImpact": 60, "shortFeedback": "RESTFUL_SLEEP"},
                 {"eventType": "ACTIVITY", "durationInMilliseconds": 2_700_000, "bodyBatteryImpact": -12}]}]


def stress(d: str, n: int) -> list:
    return [{"calendarDate": d, "values": {"overallStressLevel": 25 + n % 5, "highStressDuration": 1800,
                                           "mediumStressDuration": 3600, "lowStressDuration": 7200, "restStressDuration": 28800}}]


def spo2(d: str, n: int) -> dict:
    """Hourly readings are rows of bare numbers; a second list says which column is which, here not in order."""
    start = datetime.fromisoformat(d) - timedelta(hours=8)                   # local midnight, eight hours ahead of UTC
    ms = int(start.replace(tzinfo=timezone.utc).timestamp() * 1000)
    return {"calendarDate": d, "lowestSpO2": 90 + n % 3, "latestSpO2": 96, "avgSleepSpO2": 95,
            "startTimestampGMT": start.isoformat() + ".0", "startTimestampLocal": d + "T00:00:00.0",
            "spO2HourlyAveragesDescriptorList": [{"spo2ValueDescIndex": 0, "spo2ValueDescKey": "timestamp"},
                                                 {"spo2ValueDescIndex": 2, "spo2ValueDescKey": "spo2Level"},
                                                 {"spo2ValueDescIndex": 1, "spo2ValueDescKey": "monitoringEnvironmentLevel"}],
            "spO2HourlyAverages": [[ms + h * 3_600_000, 0, 94 + h % 3] for h in range(1, 4)]}


def fitness_age(n: int) -> dict:
    return {"chronologicalAge": 40, "fitnessAge": 35.5 - n / 100, "achievableFitnessAge": 33.0, "previousFitnessAge": 36.0}


def hydration(d: str, n: int) -> list:
    return [{"calendarDate": d, "valueInML": 2000 + n * 10, "goalInML": 2500, "sweatLossInML": 400}]


def food(d: str, n: int) -> dict:
    return {"mealDate": d, "dayStartTime": d + "T00:00:00", "dailyNutritionContent": {"calories": 2200 + n, "protein": 120.0, "carbs": 250.0, "fat": 70.0},
            "dailyNutritionGoals": {"calories": 2400, "protein": 130.0},
            "mealDetails": [{"meal": {"mealName": "Breakfast"}, "mealNutritionContent": {"calories": 500},
                             "loggedFoods": [{"foodMetaData": {"foodName": "Porridge"}}]}],
            "loggedFoodsWithServingSizes": [
                {"foodMetaData": {"foodName": "Porridge", "foodImageUrl": "https://example.test/image.jpg"},
                 "nutritionContents": [{"calories": 300, "protein": 10.0}]}]}


def cycle(d: str, n: int) -> dict:
    return {"dayInCycle": n % 28 + 1, "predictedCycleLength": 28, "periodLength": 5, "currentPhase": 2,
            "analysis": {"cycleTypeAnalysis": {"medianCycleLength": 28, "cycleVariabilityClassifier": "REGULAR"}}}


def weight(d: str, kg: float) -> dict:
    return {"dailyWeightSummaries": [{"summaryDate": d, "latestWeight": {"calendarDate": d, "weight": kg, "bodyFat": 18.0}}]}


PROFILE = {"id": 1, "userData": {"gender": "FEMALE", "weight": 70000.0, "height": 170.0, "measurementSystem": "metric",
                                 "lactateThresholdHeartRate": 165}}
ZONES = [{"sport": "DEFAULT", "trainingMethod": "HR_MAX", "zone1Floor": 95, "zone2Floor": 114, "zone3Floor": 133,
          "zone4Floor": 152, "zone5Floor": 171, "maxHeartRateUsed": 190}]
GOALS = {"userGoalRanges": [{"lowWeightGoalInGrams": 68000, "highWeightGoalInGrams": 70000}]}

ACTIVITY = {"activityId": 501, "activityName": "Session", "activityType": {"typeKey": "strength_training"},
            "startTimeLocal": "2026-03-01 08:00:00", "startTimeGMT": "2026-03-01 08:00:00", "duration": 2400.0,
            "aerobicTrainingEffect": 2.4, "anaerobicTrainingEffect": 1.1, "activityTrainingLoad": 55.0,
            "differenceBodyBattery": -9, "waterEstimated": 350.0, "trainingEffectLabel": "AEROBIC_BASE",
            "summarizedExerciseSets": [{"category": "SQUAT", "reps": 30, "volume": 1500.0, "sets": 3}]}
DETAIL = {"activityId": 501, "summaryDTO": {"averageHR": 120.0, "maxHR": 150.0, "trainingEffect": 2.4, "elapsedDuration": 2460.0},
          "splitSummaries": [{"splitType": "INTERVAL_ACTIVE", "noOfSplits": 3, "duration": 1500.0, "distance": 0.0},
                             {"splitType": "RWD_REST", "noOfSplits": 2, "duration": 900.0, "distance": 0.0}]}
WORKOUTS = [{"workoutName": "Legs", "sport": "STRENGTH_TRAINING",
             "steps": [{"stepOrder": 1, "intensity": "WARMUP", "durationType": "TIME", "durationValue": 300.0},
                       {"stepOrder": 2, "intensity": "ACTIVE", "durationType": "REPS", "durationValue": 10.0}]}]


# Fields that other pages already use, such as sleep time on Sleep.
SHARED = ("sleepTimeSeconds", "deepSleepSeconds", "lightSleepSeconds", "remSleepSeconds", "awakeSleepSeconds", "avgSleepSpO2")


def store_days(store, end: date, days: int, *, everything: bool = True) -> None:
    """Every daily Garmin reply for `days` days. `store` is pull.store bound to a database.
    everything=False leaves out what changes other pages: weigh-ins, zones, the profile and SHARED."""
    for n in range(days):
        d = (end - timedelta(days=days - 1 - n)).isoformat()
        night, oxygen = sleep(d, n), spo2(d, n)
        if not everything:
            for part in (night["dailySleepDTO"], oxygen):
                for key in SHARED:
                    part.pop(key, None)
        store("sleep", d, night)
        store("body_battery", f"{d}..{d}", body_battery(d, n))
        store("stress", f"{d}..{d}", stress(d, n))
        store("spo2", d, oxygen)
        store("fitness_age", d, fitness_age(n))
        store("hydration", f"{d}..{d}", hydration(d, n))
        store("food_logs", d, food(d, n))
        store("menstrual_cycle_summary", d, cycle(d, n))
        if everything:
            store("weight", f"{d}..{d}", weight(d, 70 - n / 10))
    if everything:
        store("profile_settings", "static", PROFILE)
        store("heart_rate_zones", "static", ZONES)
        store("weight_goals", f"{end}..{end}", GOALS)
