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
import shutil
import sys
import tempfile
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
        cls.routes = ["", "trends", "trends/running", "trends/other", "trends/health", "trends/swimming", "training/running/distance",
                      "training/running/pace", "training/running/zones", "workouts", "data", "sources", "week", "metric/steps", "metric/hrv",
                      "metric/sleep_seconds", "metric/resting_hr", "metric/weight", "metric/vo2max",
                      "field/hk.WalkingSpeed", "field/hk.HeartRateRecoveryOneMinute",
                      "group/mobility", "group/nutrition", "group/hearing",
                      *(f"group/garmin.{t}" for t in ("sleep", "heart", "stress", "breathing", "fitness", "food", "cycle", "summary",
                                                         "workouts", "settings")),
                      "field/dailySleepDTO.sleepScores.overall.value",
                      f"day/{last}", f"workout/{run['id']}"]           # other tests use these last two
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
            # Download the full CSV from the Sources page, then test backups.
            self.visit(page, "sources")
            with page.expect_download(timeout=60000) as downloading:
                page.get_by_role("link", name="Download CSV").click()
            download = downloading.value
            self.assertTrue(download.suggested_filename.startswith("baseline-export-"))
            with download.path().open(encoding="utf-8") as f:
                self.assertTrue(f.readline().startswith("record_type,date,source,"))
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

    def test_garmin_watch_zone_display(self):
        from make_fixture import WATCH_ZONE_WORKOUT_ID, add_watch_zone_workouts  # noqa: PLC0415

        watch_server = LiveServer(None)
        self.addCleanup(watch_server.stop)
        add_watch_zone_workouts(watch_server.db)
        for view, viewport, scheme in VIEWS:
            with self.subTest(view=view):
                ctx, page, problems = self.open(viewport, scheme)
                try:
                    page.goto(f"{watch_server.base}/#/workout/{WATCH_ZONE_WORKOUT_ID}")
                    page.get_by_role("tab", name="Zones", exact=True).press("Enter")
                    zones = page.get_by_role("region", name="Workout heart-rate zones")
                    zones.get_by_text("Garmin watch recording · Lactate threshold", exact=True).wait_for()
                    zones.get_by_text("Cross-engineered metrics", exact=True).wait_for()
                    zone = zones.get_by_role("listitem").filter(has_text="Zone 2")
                    zone.get_by_text("118–142 bpm").wait_for()
                    zone.get_by_text("Distance", exact=True).wait_for()
                    zone.get_by_text("0.21 km", exact=True).wait_for()
                    self.assertLessEqual(page.evaluate("document.documentElement.scrollWidth - innerWidth"), 1)

                    page.goto(f"{watch_server.base}/#/sources")
                    page.get_by_role("heading", name="Garmin heart-rate zones").wait_for()
                    page.get_by_role("heading", name="Running", exact=True).wait_for()
                    page.get_by_text("Maximum heart rate · Max 210 bpm", exact=True).wait_for()
                    self.assertLessEqual(page.evaluate("document.documentElement.scrollWidth - innerWidth"), 1)
                    self.assertEqual(problems, [])
                except Exception as e:
                    keep_evidence(page, f"{view} Garmin watch zones", problems, e)
                    raise
                finally:
                    ctx.close()

    def test_running_trends_planning(self):
        from make_fixture import add_watch_zone_workouts  # noqa: PLC0415

        for view, viewport, scheme in VIEWS:
            with self.subTest(view=view):
                watch_server = LiveServer(None)
                self.addCleanup(watch_server.stop)
                add_watch_zone_workouts(watch_server.db)
                ctx, page, problems = self.open(viewport, scheme, reduced=True)
                try:
                    page.goto(f"{watch_server.base}/#/trends/running")
                    page.get_by_role("button", name="Week structure: open graph", exact=True).wait_for()
                    page.get_by_role("button", name="Intensity mix: open graph", exact=True).wait_for()
                    page.goto(f"{watch_server.base}/#/training/running/week_structure?days=0")
                    week = page.get_by_role("slider", name=re.compile("^Run days by week"))
                    week.press("Home")
                    self.assertEqual(week.get_attribute("aria-valuenow"), "1")
                    page.get_by_role("table", name="Weekly running totals").wait_for()
                    self.assertLessEqual(page.evaluate("document.documentElement.scrollWidth - innerWidth"), 1)

                    page.goto(f"{watch_server.base}/#/training/running/zones?days=0")
                    time = page.get_by_role("slider", name=re.compile("^Time in heart-rate zones each week"))
                    time.press("Home")
                    page.get_by_text(re.compile("^Heart-rate time from 1 of 1")).wait_for()
                    page.get_by_role("button", name="Estimated distance", exact=True).click()
                    distance = page.get_by_role("slider", name=re.compile("^Estimated distance in heart-rate zones each week"))
                    distance.press("Home")
                    page.get_by_text(re.compile("^Estimated distance from 1 of 1")).wait_for()
                    page.get_by_role("button", name="Save current zones", exact=True).click()
                    page.get_by_text("Running zone reference saved.", exact=True).wait_for()
                    saved = json.loads(urllib.request.urlopen(f"{watch_server.base}/api/training-settings").read())
                    self.assertEqual(saved["running_zone_reference"]["floors"], [105, 120, 145, 165, 185])
                    self.assertLessEqual(page.evaluate("document.documentElement.scrollWidth - innerWidth"), 1)
                    self.assertEqual(problems, [])
                except Exception as e:
                    keep_evidence(page, f"{view} Running Trends planning", problems, e)
                    raise
                finally:
                    ctx.close()

    def test_recovery_tab_and_metric_explanations(self):
        from datetime import date  # noqa: PLC0415
        from recovery_samples import add_recovery_days  # noqa: PLC0415

        for view, viewport, scheme in VIEWS:
            with self.subTest(view=view):
                srv = LiveServer(None)
                self.addCleanup(srv.stop)
                endpoint = srv.base + "/api/recovery"
                with urllib.request.urlopen(endpoint) as response:
                    today = date.fromisoformat(json.load(response)["today"])
                add_recovery_days(srv.db, today)
                ctx, page, problems = self.open(viewport, scheme, reduced=True)
                try:
                    page.goto(srv.base)
                    page.get_by_role("button", name="Recovery", exact=True).click()
                    page.get_by_role("heading", name="Recovery", exact=True).wait_for()
                    timer = page.get_by_role("timer", name="Watch recovery timer")
                    timer.filter(has_text="No timer entered").wait_for()

                    def save(button):
                        with page.expect_response(lambda r: r.url == endpoint and r.request.method == "POST") as response:
                            page.get_by_role("button", name=button, exact=True).click()
                        self.assertTrue(response.value.ok)
                        return response.value.json()

                    page.get_by_label("Watch recovery hours").fill("2")
                    self.assertEqual(save("Save timer")["timer"]["state"], "counting")
                    page.get_by_label("Weekly intensity goal (minutes)").fill("170")
                    intensity = save("Save goal")["intensity"]
                    self.assertEqual((intensity["goal_minutes"], intensity["weighted_minutes"]), (170, 50))

                    page.get_by_text("Age and height references", exact=True).click()
                    page.get_by_label("Age (years)").fill("65")
                    page.get_by_label("Height (cm)").fill("180")
                    self.assertEqual(save("Save references")["settings"]["age"], 65)
                    for label in ("Recovery timer", "Weekly intensity", "Hydration", "Weight", "Sleep duration",
                                  "Heart rate variability", "Resting heart rate", "Body Battery", "Stress"):
                        page.get_by_text(f"About {label}", exact=True).wait_for()
                    sleep = page.get_by_text("About Sleep duration", exact=True)
                    sleep.press("Enter")
                    box = sleep.locator("..").locator(".metric-explanation-content")
                    box.locator(".metric-explanation-text").filter(has_text="7–8 hours").wait_for()
                    box.get_by_role("link", name="National Sleep Foundation recommendations").wait_for()
                    self.assertLessEqual(page.evaluate("document.documentElement.scrollWidth - innerWidth"), 1)
                    self.assertEqual(problems, [])
                except Exception as e:
                    keep_evidence(page, f"{view} Recovery tab", problems, e)
                    raise
                finally:
                    ctx.close()

    def test_site_wide_metric_explanations(self):
        def incompatible_speed_unit(route):
            response = route.fetch()
            route.fulfill(response=response, json={**response.json(), "unit": "km/h"})

        for view, viewport, scheme in VIEWS:
            with self.subTest(view=view):
                ctx, page, problems = self.open(viewport, scheme, reduced=True)
                page.set_default_timeout(10000)
                try:
                    self.visit(page, "")
                    steps = page.locator('summary[aria-label="About Steps"]').first
                    steps.press("Enter")
                    box = steps.locator("..").locator(".metric-explanation-content")
                    box.get_by_text(re.compile("6,000–8,000 steps")).wait_for()
                    self.assertLessEqual(len(re.split(r"(?<=[.!?])\s+", box.locator(".metric-explanation-text").inner_text())), 4)
                    links = box.get_by_role("list", name="References").get_by_role("link")
                    self.assertEqual(links.count(), 1)
                    self.assertEqual(links.first.get_attribute("href"), "https://pubmed.ncbi.nlm.nih.gov/35247352/")
                    self.assertEqual(box.locator("dl").count(), 0, "use a short paragraph instead of a glossary")
                    self.assertTrue(page.url.endswith("#/"), "opening help should leave the metric card in place")
                    steps.press("Enter")
                    steps.locator("..").get_by_text(re.compile("6,000–8,000 steps")).wait_for(state="hidden")

                    self.visit(page, "metric/resting_hr")
                    page.locator(".metric-explanation > summary").filter(has_text=re.compile("About Resting Heart Rate", re.I)).first.click()
                    page.get_by_text(re.compile("60–100 bpm for most calm resting adults")).wait_for()
                    page.get_by_role("link", name="AHA resting pulse").wait_for()

                    self.visit(page, "training/running/pace")
                    sport = page.get_by_text("How this works", exact=True)
                    sport.click()
                    sport_box = sport.locator("..").locator(".metric-explanation-content")
                    sport_box.get_by_text(re.compile("lower.*faster", re.I)).wait_for()
                    sport_box.get_by_role("list", name="References").get_by_role("link").first.wait_for()

                    self.visit(page, "field/hk.WalkingSpeed")
                    page.get_by_text("About Walking Speed", exact=True).click()
                    page.get_by_role("link", name="Studenski et al., gait speed in older adults").wait_for()
                    speed = re.compile(r"/api/metric\?field=hk\.WalkingSpeed&days=")
                    page.route(speed, incompatible_speed_unit)
                    page.reload(wait_until="networkidle")
                    page.get_by_text("About Walking Speed", exact=True).click()
                    page.get_by_text(re.compile("A validated target range is unavailable")).wait_for()
                    self.assertEqual(page.get_by_role("link", name="Studenski et al., gait speed in older adults").count(), 0)
                    page.unroute(speed, incompatible_speed_unit)
                    self.visit(page, "field/dailySleepDTO.sleepScores.overall.value")
                    page.get_by_text("About Sleep score", exact=True).click()
                    page.get_by_text(re.compile("90–100 excellent")).wait_for()
                    page.get_by_role("link", name="Garmin sleep tracking and scores").wait_for()
                    self.visit(page, "field/dailySleepDTO.sleepScores.deepPercentage.optimalStart")
                    page.get_by_text("About Deep percentage: optimal start", exact=True).click()
                    page.get_by_text(re.compile("A validated target range is unavailable")).wait_for()
                    page.get_by_role("link", name="Garmin Personal API").wait_for()

                    self.visit(page, "group/garmin.sleep")
                    columns = page.locator(".metric-key > summary").filter(has_text="Column explanations").first
                    columns.click()
                    column = columns.locator("..").locator(".metric-explanation > summary").first
                    column.click()
                    column.locator("..").locator(".metric-explanation-text").wait_for()
                    column.locator("..").get_by_role("list", name="References").get_by_role("link").first.wait_for()

                    self.visit(page, self.routes[-1])
                    page.get_by_role("tab", name="Splits", exact=True).click()
                    page.locator(".metric-key > summary").first.click()
                    page.get_by_text("About Split pace", exact=True).click()
                    page.get_by_text(re.compile("lower pace value is faster")).first.wait_for()
                    self.assertLessEqual(page.evaluate("document.documentElement.scrollWidth - innerWidth"), 1)

                    self.visit(page, "sources")
                    page.locator('summary[aria-label="About Garmin API budget"]').click()
                    page.get_by_text(re.compile("At the hourly cap, syncing waits")).wait_for()
                    self.assertEqual(problems, [])
                except Exception as e:
                    keep_evidence(page, f"{view} metric explanations", problems, e)
                    raise
                finally:
                    ctx.close()


# Chart text that runs past the edge of its chart, so part of it can't be read.
CUT_OFF = """els => els.filter(e => {
    const t = e.getBoundingClientRect(), c = e.ownerSVGElement.getBoundingClientRect();
    return t.width && (t.left < c.left - 1 || t.right > c.right + 1); }).map(e => e.textContent)"""


class PeopleTest(BrowserTest):
    """Trends for made-up people (tests/people.py), from a first run to a professional."""

    WHO = ("new_runner", "pro_cyclist", "competitive_swimmer", "amateur_runner", "triathlete", "adaptive_athletes", "no_devices", "nothing_yet")
    test_every_page = test_interactions = test_reduced_motion = test_garmin_watch_zone_display = None  # tested above
    test_running_trends_planning = None
    test_recovery_tab_and_metric_explanations = test_site_wide_metric_explanations = None

    @classmethod
    def setUpClass(cls):
        if sync_playwright is None:
            raise unittest.SkipTest("needs playwright")
        import people  # noqa: PLC0415 - only needed here

        cls.tmp = Path(tempfile.mkdtemp())
        cls.addClassCleanup(shutil.rmtree, cls.tmp, ignore_errors=True)
        for name in cls.WHO:
            people.build(name, cls.tmp / name)
        cls.pw = sync_playwright().start()
        cls.addClassCleanup(cls.pw.stop)
        cls.browser = cls.pw.chromium.launch(channel=os.environ.get("BROWSER_CHANNEL") or None)
        cls.addClassCleanup(cls.browser.close)

    @classmethod
    def tearDownClass(cls):
        pass

    def person(self, name):
        self.srv = LiveServer(self.tmp / name)
        self.addCleanup(self.srv.stop)
        return json.loads(urllib.request.urlopen(self.srv.base + "/api/trends").read())["tabs"]

    def test_every_tab_and_graph(self):
        for who in self.WHO:
            tabs = self.person(who)
            routes = ["", "sources", *(f"trends/{t}" for t in ("overview", *tabs, "health"))]
            for sport in tabs:
                page = json.loads(urllib.request.urlopen(f"{self.srv.base}/api/trends?sport={sport}").read())
                routes += [f"training/{sport}/{c['name']}" for s in page["sections"] for c in s["cards"]]
            for name, vp, scheme in VIEWS:
                ctx, page, problems = self.open(vp, scheme, reduced=True)
                try:
                    for route in routes:
                        with self.subTest(who=who, view=name, route=route):
                            problems.clear()
                            try:
                                self.visit(page, route)
                                for fold in page.locator("details:not(.metric-explanation, .metric-key) > summary").all():
                                    fold.click()
                                text = page.inner_text(".page")
                                for bad in ("NaN", "undefined", "Infinity", "[object"):
                                    self.assertNotIn(bad, text)
                                self.assertLessEqual(page.evaluate("document.documentElement.scrollWidth - innerWidth"), 1)
                                self.assertEqual(page.eval_on_selector_all("svg.chart text", CUT_OFF), [], "cut-off chart labels")
                                self.assertEqual(problems, [])
                            except Exception as e:
                                keep_evidence(page, f"{who} {name} {route}", problems, e)
                                raise
                finally:
                    ctx.close()

    def test_tabs_show_only_what_fits(self):
        for who, want in (("pro_cyclist", ["Overview", "Cycling", "Health"]), ("nothing_yet", ["Overview", "Health"]),
                          ("triathlete", ["Overview", "Running", "Cycling", "Swimming", "Other", "Health"])):
            self.person(who)
            ctx, page, _ = self.open(VIEWS[1][1], "dark", reduced=True)
            self.visit(page, "trends")
            tabs = page.get_by_role("navigation", name="Trends by sport").get_by_role("button")
            self.assertEqual([t.strip() for t in tabs.all_inner_texts()], want, who)
            self.assertTrue(all(t.bounding_box()["height"] >= 44 for t in tabs.all()))
            ctx.close()

    def test_sport_and_health_pages_never_mix(self):
        self.person("triathlete")
        ctx, page, _ = self.open(VIEWS[0][1], "light", reduced=True)
        for sport in ("running", "cycling", "swimming"):
            self.visit(page, "trends/" + sport)
            page.get_by_role("region", name="Overview").wait_for()
            text = page.inner_text(".page")
            for other in ("Resting HR", "HRV", "Steps", "Body Battery"):
                self.assertNotIn(other, text, sport)
            self.assertEqual("Average pace" in text, sport == "running")
            self.assertEqual("Average speed" in text, sport == "cycling")
            self.assertEqual("Pace per 100" in text, sport == "swimming")
        self.visit(page, "trends/health")
        self.assertEqual(page.get_by_text("can't be split by sport").count(), 1)
        self.assertNotIn("Average pace", page.inner_text(".page"))
        ctx.close()

    def test_the_chosen_tab_is_in_view_on_a_phone(self):
        self.person("triathlete")
        ctx, page, _ = self.open(VIEWS[1][1], "dark", reduced=True)
        for tab in ("Health", "Swimming", "Overview"):
            self.visit(page, "trends/" + tab.lower())
            box = page.get_by_role("navigation", name="Trends by sport").get_by_role("button", name=tab, exact=True).bounding_box()
            self.assertGreaterEqual(box["x"], 0, tab)
            self.assertLessEqual(box["x"] + box["width"], VIEWS[1][1]["width"], tab)
        ctx.close()

    def test_distances_from_different_sports_arent_added_together(self):
        """Running and cycling kilometres were one total, which doesn't mean anything."""
        self.person("triathlete")
        ctx, page, _ = self.open(VIEWS[0][1], "light", reduced=True)
        self.visit(page, "trends/overview")
        self.assertEqual(page.get_by_role("radio", name="Distance").count(), 0)
        self.assertEqual(page.get_by_text("Distance · this week").count(), 0)
        self.assertEqual(page.get_by_text("0 kcal").count(), 0, "nobody recorded any energy")
        self.visit(page, "training/running/distance")
        self.assertEqual(page.get_by_text("Week of Yesterday").count() + page.get_by_text("Week of Today").count(), 0)
        ctx.close()

    def test_the_tab_and_graph_choices_are_kept(self):
        self.person("triathlete")
        ctx, page, problems = self.open(VIEWS[1][1], "dark", reduced=True)
        self.visit(page, "trends")
        page.get_by_role("button", name="Cycling", exact=True).click()
        page.wait_for_url("**/#/trends/cycling")
        self.visit(page, "workouts")
        self.visit(page, "trends")
        self.assertEqual(page.get_by_role("button", name="Cycling", exact=True).get_attribute("aria-current"), "page")
        page.get_by_role("button", name="Distance: open graph").click()
        page.get_by_role("button", name="Each workout").click()
        page.get_by_role("button", name="3M", exact=True).click()
        page.wait_for_url("**by=session&days=90")
        page.reload()
        page.get_by_role("slider").first.wait_for()
        for choice in ("Each workout", "3M"):
            self.assertEqual(page.get_by_role("button", name=choice, exact=True).get_attribute("aria-pressed"), "true", choice)
        page.get_by_role("button", name="Previous point").click()
        page.get_by_role("button", name="Open workout").click()
        page.wait_for_url("**/#/workout/*")
        page.go_back()
        page.wait_for_url("**/#/training/cycling/distance*")
        self.assertEqual(problems, [])
        ctx.close()

    def test_race_times_and_marking_a_run(self):
        self.person("triathlete")
        ctx, page, problems = self.open(VIEWS[1][1], "dark", reduced=True)
        self.visit(page, "training/running/race_times")
        rows = page.locator(".card").first
        self.assertEqual([rows.get_by_text(level, exact=True).count() for level in ("Rough", "Not enough data")], [3, 1],
                         "training runs only, and none long enough for a marathon")
        page.get_by_text("At least 9.4 km is needed").wait_for()
        rows.get_by_role("button", name=re.compile("^Based on")).first.click()
        page.wait_for_url("**/#/workout/*")
        page.get_by_role("radio", name="Race", exact=True).click()
        page.get_by_text("Marked as: race.").wait_for()
        page.get_by_label("Official distance (km)").fill("5")
        page.get_by_label("Official time").fill("25:99")
        page.get_by_role("button", name="Save result").click()
        page.get_by_text("Enter the time like 25:00 or 1:56:40.").wait_for()
        page.get_by_label("Official time").fill("25:00")
        page.get_by_role("button", name="Save result").click()
        page.get_by_text("Official result saved.").wait_for()
        self.visit(page, "training/running/race_times")
        for text in ("Your result", "More reliable", "about 52:29", "51:46–52:51"):
            page.get_by_text(text).first.wait_for()
        page.get_by_role("slider").first.wait_for()
        self.assertEqual(problems, [])
        ctx.close()

    def test_cycling_power_is_clear_about_each_meter(self):
        self.person("pro_cyclist")
        ctx, page, problems = self.open(VIEWS[1][1], "dark", reduced=True)
        self.visit(page, "trends/cycling")
        self.assertEqual(page.get_by_role("region", name="Performance").count(), 1)
        self.visit(page, "training/cycling/threshold")
        for text in ("about 380 W", "about 247 W", "Based on 400 W for 20 minutes", "probably too low"):
            page.get_by_text(text).first.wait_for()
        page.get_by_role("group", name="Compare within").get_by_role("button", name="Power meter 2").click()
        page.wait_for_url("**group=Power+meter+2")
        page.get_by_text("How this works").click()
        page.get_by_text("riders lasted about 34 minutes").wait_for()
        self.assertEqual(problems, [])
        ctx.close()

    def test_critical_swim_speed_shows_the_swims_it_used(self):
        self.person("competitive_swimmer")
        ctx, page, problems = self.open(VIEWS[1][1], "dark", reduced=True)
        self.visit(page, "trends/swimming")
        self.assertEqual(page.get_by_role("button", name="SWOLF: open graph").count(), 0, "Advanced starts closed")
        page.get_by_text("Advanced", exact=True).click()
        page.get_by_role("button", name="SWOLF: open graph").wait_for()
        self.visit(page, "training/swimming/critical_swim_speed")
        for text in ("More reliable", "about 1'12\" /100 m", "200 m in 2:08", "400 m in 4:32"):
            page.get_by_text(text).first.wait_for()
        page.get_by_role("button", name=re.compile("800 m in 9:20")).click()
        page.wait_for_url("**/#/workout/*")
        self.assertEqual(page.get_by_role("radio", name="All-out effort").get_attribute("aria-checked"), "true")
        self.assertEqual(page.get_by_label("Official distance (km)").count(), 0, "a swim's lengths already give its distance")
        self.visit(page, "training/swimming/stroke_rate")
        page.get_by_role("button", name="Previous point").click()
        page.get_by_text(" m a stroke").wait_for()
        self.assertEqual(problems, [])
        ctx.close()

    def test_the_acwr_warning_is_always_beside_the_number(self):
        """It must never need a tap to see, and the number is never coloured."""
        self.person("triathlete")
        for view, vp, scheme in VIEWS:
            ctx, page, problems = self.open(vp, scheme, reduced=True)
            for sport in ("running", "cycling", "swimming"):
                with self.subTest(view=view, sport=sport):
                    self.visit(page, f"training/{sport}/acwr")
                    note = page.get_by_role("note").first
                    self.assertTrue(note.is_visible())
                    self.assertIn("Not an injury predictor.", note.inner_text())
                    self.assertEqual("not this sport" in note.inner_text(), sport != "running")
                    number = page.locator(".card .big").first
                    self.assertRegex(number.inner_text(), r"^\d+\.\d\d×$")
                    self.assertEqual(number.evaluate("e => getComputedStyle(e).color"),
                                     page.locator("h1").first.evaluate("e => getComputedStyle(e).color"))
                    gap = note.bounding_box()["y"] - (number.bounding_box()["y"] + number.bounding_box()["height"])
                    self.assertTrue(0 <= gap < 60, f"{gap}px from the number")
                    page.get_by_text("a week before").first.wait_for()
                    self.assertEqual(page.locator("svg.chart [data-band]").count(), 0)
                    self.visit(page, "trends/" + sport)
                    page.get_by_text("Advanced", exact=True).click()
                    card = page.get_by_role("button", name=re.compile("workload ratio"))
                    self.assertTrue(card.get_by_role("note").is_visible())
            self.assertEqual(problems, [])
            ctx.close()

    def test_a_graph_that_doesnt_exist(self):
        self.person("new_runner")
        ctx, page, problems = self.open(VIEWS[0][1], "light", reduced=True)
        for route in ("training/running/nonsense", "training/cycling/pace", "training/nonsense/time", "training"):
            self.visit(page, route)
            page.get_by_text("There's no such graph for that sport.").wait_for()
        self.visit(page, "trends/cycling")
        page.get_by_text("No cycling workouts yet").wait_for()
        self.assertEqual([p for p in problems if "400" not in p], [], "the browser logs the refused requests, and nothing else")
        ctx.close()

    def test_settings(self):
        self.person("no_devices")
        ctx, page, problems = self.open(VIEWS[1][1], "light", reduced=True)
        self.visit(page, "sources")
        box = page.get_by_label("Swimming maximum heart rate")
        box.fill("20")
        page.get_by_role("button", name="Save heart rates").click()
        page.get_by_text("maximum heart rate must be a number from 80 to 250").wait_for()
        box.fill("171")
        page.get_by_role("button", name="Save heart rates").click()
        page.get_by_text("Using 171: the swimming maximum you set").wait_for()
        page.get_by_role("button", name="Miles").click()
        page.wait_for_function("() => window.H.unitsNow() === 'imperial'")
        # The refused value is logged by the browser as a failed request, as it should be.
        self.assertEqual([p for p in problems if "400" not in p], [])
        ctx.close()


if __name__ == "__main__":
    unittest.main()
