"""Coverage and applicability of the shared metric explanations."""
from __future__ import annotations

import re
import unittest

import common  # noqa: F401 - isolate the test process before loading Baseline

from baseline.dashboard.metric_evidence import metric_guide
from baseline.dashboard.recovery_evidence import explanations as recovery_explanations
from baseline.dashboard.server import SERIES
from baseline.training.metrics import METRICS


class MetricEvidenceTest(unittest.TestCase):
    def setUp(self):
        self.snapshot = {"settings": {"age": None, "height_cm": None}, "readings": {}, "units": "metric"}
        self.guide = metric_guide(self.snapshot)

    def test_every_series_and_sport_card_has_an_explanation(self):
        self.assertLessEqual(SERIES.keys(), self.guide["health"].keys())
        self.assertEqual(self.guide["sport"].keys(), {f"{sport}/{m.name}" for m in METRICS for sport in m.sports})
        for category in ("health", "sport", "measures"):
            for key, info in self.guide[category].items():
                with self.subTest(category=category, key=key):
                    self.assertTrue(all(info[field] for field in ("meaning", "direction", "limitations")))
                    self.assertTrue(info["sources"])
        for m in METRICS:
            for sport in m.sports:
                info = self.guide["sport"][f"{sport}/{m.name}"]
                self.assertEqual((info["method"], info["studied"], info["choices"]), (m.how, m.studied, m.choices))
                if m.sources:
                    self.assertEqual([(s["title"], s["url"]) for s in info["sources"]], list(m.sources))

    def test_brief_copy_and_sources_for_every_explanation(self):
        populated = {"settings": {"age": 65, "height_cm": 180}, "readings": {"weight": {"value": 72}}, "units": "imperial"}
        for settings in (self.snapshot, populated):
            guide = metric_guide(settings)
            for category, entries in (("health", guide["health"]), ("sport", guide["sport"]),
                                      ("measures", guide["measures"]), ("recovery", recovery_explanations(settings))):
                for key, info in entries.items():
                    with self.subTest(category=category, key=key):
                        prose = " ".join(info[part] for part in ("meaning", "direction", "reference") if info[part])
                        # One sentence of per-view context can follow this shared copy.
                        self.assertLessEqual(len(re.split(r"(?<=[.!?])\s+", prose)), 4)
                        self.assertLessEqual(len(prose.split()), 60)
                        self.assertTrue(info["sources"])
                        self.assertTrue(all(s["title"] and s["url"].startswith("https://") for s in info["sources"]))

    def test_context_for_published_references_and_device_values(self):
        health, measures = self.guide["health"], self.guide["measures"]
        self.assertIn("60–100 bpm", health["resting_hr"]["reference"])
        self.assertIn("calm resting adults", health["resting_hr"]["reference"])
        self.assertIn("wearable overnight", health["spo2"]["reference"].lower())
        self.assertIn("clinical treadmill protocol", measures["hr_recovery"]["reference"])
        self.assertIn("adult listening reference", measures["sound_dose"]["reference"])
        self.assertIn("Garmin's 0–100 scale", measures["sleep_score"]["reference"])
        self.assertIn("1.2–2.0 g per kg", measures["protein"]["reference"])
        self.assertIn("1,300 mg", measures["calcium"]["reference"])
        recovery = recovery_explanations(self.snapshot)
        for key in ("hrv", "body_battery", "stress", "hydration", "weight", "sleep_seconds", "resting_hr"):
            self.assertEqual(health[key], recovery[key])

    def test_raw_reference_targets_exist_and_are_exact(self):
        fields = self.guide["fields"]
        for field, (target, unit) in fields.items():
            with self.subTest(field=field):
                self.assertTrue(target in self.guide["health"] or target in self.guide["measures"])
                self.assertIsInstance(unit, (str, tuple))
        self.assertEqual(fields["hk.WalkingSpeed"], ("walking_speed", "m/s"))
        for unknown in ("value", "hk.WalkingSpeed.max", "dailySleepDTO.sleepScores.deepPercentage.optimalStart"):
            self.assertNotIn(unknown, fields)
