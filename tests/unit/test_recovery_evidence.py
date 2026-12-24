"""Evidence metadata and population reference boundaries for Recovery."""
import unittest

import common  # noqa: F401 - keep all tests isolated
from baseline.dashboard.recovery_evidence import explanations


def snapshot(age=None, height=None, weight=None, units="metric"):
    return {
        "units": units, "settings": {"age": age, "height_cm": height},
        "readings": {"weight": {"value": weight} if weight is not None else None},
    }


class RecoveryEvidenceTest(unittest.TestCase):
    def test_each_metric_has_an_explanation_and_a_source(self):
        info = explanations(snapshot())
        self.assertEqual(set(info), {"timer", "intensity", "hydration", "weight", "sleep_seconds",
                                    "hrv", "resting_hr", "body_battery", "stress"})
        for metric, fields in info.items():
            with self.subTest(metric=metric):
                self.assertTrue(all(fields[key] for key in ("meaning", "direction", "reference", "limitations")))
                self.assertTrue(fields["sources"])
                self.assertTrue(all(s["url"].startswith("https://") and s["title"] for s in fields["sources"]))

    def test_sleep_age_boundary_and_reference_isolated_from_body_size(self):
        self.assertIn("7–9 hours", explanations(snapshot(64, 175, 80))["sleep_seconds"]["reference"])
        self.assertIn("7–8 hours", explanations(snapshot(65))["sleep_seconds"]["reference"])
        self.assertEqual(explanations(snapshot(64, 175, 80))["sleep_seconds"],
                         explanations(snapshot(64, 160, 65))["sleep_seconds"])

    def test_bmi_is_an_age_gated_screening_reference_and_respects_display_units(self):
        info = explanations(snapshot(19, 180, 81))
        self.assertIn("from age 20", info["weight"]["reference"])
        self.assertNotIn("BMI of", info["weight"]["reference"])
        self.assertNotIn("BMI of", explanations(snapshot(20, None, 81))["weight"]["reference"])
        ref = explanations(snapshot(20, 180, 81))["weight"]["reference"]
        self.assertIn("59.9–81.0 kg", ref)
        self.assertIn("BMI of 25.0", ref)
        imperial = explanations(snapshot(20, 180, 81, "imperial"))["weight"]["reference"]
        self.assertIn("132.1–178.6 lb", imperial)
        self.assertIn("BMI of 25.0", imperial)
        self.assertNotIn("BMI of", explanations(snapshot(20, 180))["weight"]["reference"])
