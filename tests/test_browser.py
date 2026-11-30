"""Browser smoke test: every page, on desktop and phone, light and dark.
Fails on uncaught errors, console errors, sideways scroll, or a page that
renders nothing. Also drives the main interactions.

    pip install playwright && playwright install chromium
    FIXTURE_DIR=/tmp/fx python -m unittest tests/test_browser.py -v
    (BROWSER_CHANNEL=chrome uses an installed Chrome instead)
"""
from __future__ import annotations

import json
import os
import re
import sys
import unittest
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from support import LiveServer, fixture_dir  # noqa: E402

try:
    from playwright.sync_api import sync_playwright
except ImportError:  # pragma: no cover
    sync_playwright = None

# Console noise that isn't ours: map tiles and fonts from the network.
IGNORE = ("tile.openstreetmap", "basemaps.cartocdn", "arcgisonline", "fonts.", "favicon", "net::ERR_")

# Set ARTIFACT_DIR to keep a full-page screenshot and the console of every failure.
ARTIFACTS = Path(os.environ["ARTIFACT_DIR"]) if os.environ.get("ARTIFACT_DIR") else None


def keep_evidence(page, label: str, problems: list[str], error: BaseException) -> None:
    if ARTIFACTS is None:
        return
    ARTIFACTS.mkdir(parents=True, exist_ok=True)
    stem = re.sub(r"[^a-z0-9]+", "-", label.lower()).strip("-") or "page"
    try:
        page.screenshot(path=str(ARTIFACTS / f"{stem}.png"), full_page=True)
    except Exception as e:  # noqa: BLE001 - evidence is best effort
        problems = [*problems, f"(screenshot failed: {e})"]
    (ARTIFACTS / f"{stem}.txt").write_text(f"{label}\nurl: {page.url}\nfailure: {error}\n\n" + "\n".join(problems))


VIEWS = [("desktop", {"width": 1280, "height": 800}, "light"), ("phone", {"width": 390, "height": 844}, "dark")]


class BrowserTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        fx = fixture_dir()
        if not fx or sync_playwright is None:
            raise unittest.SkipTest("needs FIXTURE_DIR and playwright")
        cls.srv = LiveServer(fx)
        state = json.loads(urllib.request.urlopen(cls.srv.base + "/api/state").read())
        last = state["summary"]["date_range"]["last"]
        acts = json.loads(urllib.request.urlopen(cls.srv.base + "/api/activities?type=all&days=0").read())
        items = acts.get("activities") or acts.get("items") or []
        run = next(a for a in items if a.get("type") == "running")
        cls.routes = ["", "trends", "workouts", "data", "sources", "week", "metric/steps", "metric/hrv",
                      "metric/sleep_seconds", "metric/resting_hr", "metric/weight", "metric/vo2max",
                      "field/hk.WalkingSpeed", "field/hk.HeartRateRecoveryOneMinute",
                      "group/mobility", "group/nutrition", "group/hearing", f"day/{last}", f"workout/{run['id']}"]
        cls.pw = sync_playwright().start()
        channel = os.environ.get("BROWSER_CHANNEL") or None
        cls.browser = cls.pw.chromium.launch(channel=channel)

    @classmethod
    def tearDownClass(cls):
        cls.browser.close()
        cls.pw.stop()
        cls.srv.stop()

    def open(self, viewport, scheme, reduced=False):
        ctx = self.browser.new_context(viewport=viewport, color_scheme=scheme,
                                       reduced_motion="reduce" if reduced else "no-preference",
                                       is_mobile=viewport["width"] < 700, has_touch=viewport["width"] < 700)
        page = ctx.new_page()
        problems: list[str] = []
        page.on("pageerror", lambda e: problems.append(f"uncaught: {e}"))
        page.on("console", lambda m: m.type == "error" and not any(x in m.text for x in IGNORE)
                and problems.append(f"console: {m.text}"))
        return ctx, page, problems

    def visit(self, page, route):
        page.goto(f"{self.srv.base}/#/{route}")
        page.wait_for_load_state("networkidle")
        page.wait_for_selector(".page", timeout=10000)
        page.wait_for_timeout(500)

    def test_every_page(self):
        for name, vp, scheme in VIEWS:
            ctx, page, problems = self.open(vp, scheme)
            try:
                for route in self.routes:
                    with self.subTest(view=name, route=route or "today"):
                        problems.clear()
                        try:
                            self.visit(page, route)
                            text = page.inner_text(".page")
                            self.assertGreater(len(text.strip()), 40, "page rendered almost nothing")
                            self.assertNotIn("couldn't be shown", text)
                            over = page.evaluate("document.documentElement.scrollWidth - innerWidth")
                            self.assertLessEqual(over, 1, f"{over}px of sideways scroll")
                            self.assertEqual(problems, [])
                        except Exception as e:
                            keep_evidence(page, f"{name} {route or 'today'}", problems, e)
                            raise
            finally:
                ctx.close()

    def test_interactions(self):
        ctx, page, problems = self.open(VIEWS[0][1], "light")
        try:
            # Range switch on a metric morphs the chart without errors.
            self.visit(page, "metric/steps")
            for label in ("1M", "1Y", "All", "3M"):
                page.get_by_role("button", name=label, exact=True).first.click()
                page.wait_for_timeout(500)
            # Week recap: step back a week with the keyboard, then forward with the arrow.
            self.visit(page, "week")
            title = page.inner_text("h1")
            page.keyboard.press("ArrowLeft")
            page.wait_for_function("t => document.querySelector('h1')?.innerText !== t", arg=title)
            page.get_by_role("button", name="Next week").click()
            page.wait_for_function("t => document.querySelector('h1')?.innerText === t", arg=title)
            # Workout tabs.
            self.visit(page, self.routes[-1])
            for tab in ("Best efforts", "Zones", "Analysis", "All data", "Splits"):
                page.get_by_role("tab", name=tab, exact=True).first.click()
                page.wait_for_timeout(250)
            # Sleep page: pick a night with a timeline.
            self.visit(page, "metric/sleep_seconds")
            self.assertTrue(page.locator('svg[aria-label^="Sleep stages through"]').count()
                            or page.get_by_text("no timeline for this night").count())
            # Backup button on Sources.
            self.visit(page, "sources")
            page.get_by_role("button", name="Back up now").click()
            page.get_by_text("Backed up").first.wait_for(timeout=5000)
            # Data tab group cards open their pages.
            self.visit(page, "data")
            page.get_by_role("button", name="Hearing: open").click()
            page.wait_for_url("**/#/group/hearing")
            self.assertEqual(problems, [])
        except Exception as e:
            keep_evidence(page, "interactions", problems, e)
            raise
        finally:
            ctx.close()

    def test_reduced_motion(self):
        ctx, page, problems = self.open(VIEWS[0][1], "dark", reduced=True)
        try:
            for route in ("", "trends", "metric/hrv"):
                self.visit(page, route)
            self.assertEqual(problems, [])
        finally:
            ctx.close()


if __name__ == "__main__":
    unittest.main()
