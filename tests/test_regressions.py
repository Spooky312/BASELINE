"""One test per bug that was fixed and must not come back. Each says
what went wrong. The rest of the fixes are guarded in selftest.py (maths,
storage, sync, backups), test_api.py (who may read and write) and test_maps.py
(Stadia's 401 tiles on the phone).

    FIXTURE_DIR=/tmp/fx python -m unittest tests/test_regressions.py -v
"""
from __future__ import annotations

import contextlib
import http.client
import json
import os
import sqlite3
import sys
import unittest
import urllib.request
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from support import ROOT, LiveServer, fixture_dir  # noqa: E402

try:
    from playwright.sync_api import sync_playwright
except ImportError:  # pragma: no cover
    sync_playwright = None

PNG = (ROOT / "web" / "icon-180.png").read_bytes()


class StaticFilesTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        fx = fixture_dir()
        if not fx:
            raise unittest.SkipTest("needs FIXTURE_DIR")
        cls.srv = LiveServer(fx)
        cls.addClassCleanup(cls.srv.stop)

    def test_only_web_files_are_served(self):
        """Not a past bug, but the worst one to introduce: .env holds the Garmin key."""
        for path in ("/.env", "/server.py", "/static/../server.py", "/static/../.env", "/static/..%2fserver.py",
                     "/static/../README.md", "/static/../baseline/dashboard/server.py",
                     "/baseline/dashboard/garmin_fields.json", "/static//etc/passwd", "/garmin.db", "/data/garmin.db"):
            # http.client sends the path as written; urllib and browsers tidy it first.
            conn = http.client.HTTPConnection("127.0.0.1", self.srv.port, timeout=5)
            try:
                conn.request("GET", path)
                r = conn.getresponse()
                r.read()
                self.assertEqual(r.status, 404, path)
            finally:
                conn.close()


class Pages(unittest.TestCase):
    """A browser and a server for page tests. No tests of its own."""

    @classmethod
    def setUpClass(cls):
        fx = fixture_dir()
        if not fx or sync_playwright is None:
            raise unittest.SkipTest("needs FIXTURE_DIR and playwright")
        cls.srv = LiveServer(fx)
        cls.addClassCleanup(cls.srv.stop)
        acts = json.loads(urllib.request.urlopen(cls.srv.base + "/api/activities?type=all&days=0").read())
        items = acts.get("activities") or acts.get("items") or []
        cls.workout = next(a["id"] for a in items if a.get("type") == "running")
        pw = sync_playwright().start()
        cls.addClassCleanup(pw.stop)
        cls.browser = pw.chromium.launch(channel=os.environ.get("BROWSER_CHANNEL") or None)
        cls.addClassCleanup(cls.browser.close)

    def page(self, width: int, height: int):
        ctx = self.browser.new_context(viewport={"width": width, "height": height}, reduced_motion="reduce")
        self.addCleanup(ctx.close)
        page = ctx.new_page()
        for host in ("tiles.stadiamaps.com", "tile.openstreetmap.org"):
            page.route(f"https://{host}/**", lambda r: r.fulfill(status=200, content_type="image/png", body=PNG))
        return page


class PageTest(Pages):
    def test_sync_icon_spins_in_place(self):
        """The icon's wrapper was 0x0, so the icon circled a corner."""
        page = self.page(1280, 800)

        def syncing(route):
            r = route.fetch()
            d = r.json()
            d["sync"]["running"] = True
            route.fulfill(response=r, json=d)

        page.route("**/api/state*", syncing)
        page.goto(self.srv.base + "/")
        page.wait_for_selector(".fab .spin svg")
        # Measured with the animation off: a turned box has a bigger outline.
        page.add_style_tag(content=".fab .spin { animation: none !important }")
        box = page.evaluate("""() => {
            const mid = e => { const r = e.getBoundingClientRect(); return [r.x + r.width / 2, r.y + r.height / 2, r.width]; };
            return { spin: mid(document.querySelector('.fab .spin')), icon: mid(document.querySelector('.fab .spin svg')) }; }""")
        self.assertGreater(box["spin"][2], 10, "the spinning wrapper has no size")
        for axis in (0, 1):
            self.assertAlmostEqual(box["spin"][axis], box["icon"][axis], delta=1, msg="the icon is off the wrapper's centre")

    def test_hovering_a_chart_never_rezooms_the_map(self):
        """Every hover re-zoomed the map and dropped the chosen kilometre."""
        page = self.page(1280, 1000)
        page.goto(self.srv.base + "/")
        page.wait_for_selector(".page")
        page.evaluate("""() => { const make = L.map; window.zooms = 0;
            L.map = (...a) => { const m = make(...a), fly = m.flyToBounds;
                                m.flyToBounds = function (...b) { window.zooms++; return fly.apply(this, b); };
                                return m; }; }""")
        page.evaluate("id => { location.hash = '#/workout/' + id; }", self.workout)
        page.get_by_role("button", name="Kilometre 2: show on map").click()
        page.get_by_role("button", name="Show whole route").wait_for()
        self.assertGreater(page.evaluate("window.zooms"), 0, "choosing a kilometre should zoom to it")
        page.get_by_role("tab", name="Analysis", exact=True).click()
        chart = page.locator("svg.hit, svg.chart").first
        chart.scroll_into_view_if_needed()
        page.wait_for_timeout(300)
        page.evaluate("window.zooms = 0; window.dots = 0")
        # Count the marker's moves, so a hover that missed the chart can't pass.
        page.evaluate("""() => { const set = L.CircleMarker.prototype.setLatLng;
            L.CircleMarker.prototype.setLatLng = function (p) { window.dots++; return set.call(this, p); }; }""")
        b = chart.bounding_box()
        for f in (0.3, 0.45, 0.6, 0.75):
            page.mouse.move(b["x"] + b["width"] * f, b["y"] + b["height"] / 2)
            page.wait_for_timeout(80)
        page.mouse.move(2, 2)
        page.wait_for_timeout(200)
        self.assertGreater(page.evaluate("window.dots"), 0, "hovering didn't move the marker")
        self.assertEqual(page.evaluate("window.zooms"), 0, "hovering re-zoomed the map")
        self.assertTrue(page.get_by_role("button", name="Show whole route").count(), "the chosen kilometre was dropped")

    def test_charts_fit_their_card(self):
        """Charts drawn after their data loaded kept a default 800 px width."""
        for width in (390, 1280):
            page = self.page(width, 900)
            for route in ("metric/steps", "metric/hrv", "trends"):
                with self.subTest(width=width, route=route):
                    page.goto(f"{self.srv.base}/#/{route}")
                    page.wait_for_selector("svg.chart")
                    page.wait_for_load_state("networkidle")
                    page.wait_for_timeout(500)
                    sizes = page.eval_on_selector_all("svg.chart", """els => els
                        // Sparklines (preserveAspectRatio="none") stretch on purpose.
                        .filter(e => e.getAttribute('preserveAspectRatio') !== 'none' && e.getBoundingClientRect().width)
                        .map(e => [e.viewBox.baseVal.width, e.getBoundingClientRect().width])""")
                    self.assertTrue(sizes, "no charts on the page")
                    off = [s for s in sizes if abs(s[0] - s[1]) > 2]
                    self.assertEqual(off, [], "charts drawn at [drawn, shown] widths that differ")

    def test_monday_is_monday_before_8am_in_utc_plus_8(self):
        """Trends used the UTC date, so "this week" started on Sunday until 08:00."""
        ctx = self.browser.new_context(viewport={"width": 1280, "height": 900}, timezone_id="Asia/Singapore", reduced_motion="reduce")
        self.addCleanup(ctx.close)
        page = ctx.new_page()
        page.clock.set_fixed_time("2026-03-17T23:30:00Z")             # Wednesday 18 March, 07:30 in Singapore
        page.goto(self.srv.base + "/#/trends")
        page.get_by_role("button", name="Time this week: view workouts").click()
        page.wait_for_url("**/#/workouts?*")
        self.assertIn("from=2026-03-16", page.url)

    def test_a_value_so_far_doesnt_break_today(self):
        """Body Battery has a usual range, but today's value isn't compared with it yet."""
        page = self.page(390, 844)
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))

        def so_far(route):
            r = route.fetch()
            d = r.json()
            d["summary"]["series"]["body_battery"].update(
                baseline={"mean": 50, "sd": 5, "low": 45, "high": 55, "days": 20, "window": 30}, position=None, so_far=True, stale_days=0)
            route.fulfill(response=r, json=d)

        page.route("**/api/state*", so_far)
        page.goto(self.srv.base + "/")
        page.get_by_text("so far", exact=True).first.wait_for(timeout=5000)
        self.assertEqual(errors, [])

    def test_a_session_left_running_is_explained_and_can_be_counted(self):
        """A 10-hour session raised training load with no explanation and no way to fix it."""
        with contextlib.closing(sqlite3.connect(self.srv.db)) as db:
            day = db.execute("SELECT date('now', '-20 day')").fetchone()[0]
            db.execute("INSERT INTO activities (activity_id, type, start_time_local, duration_s, avg_hr, max_hr, source)"
                       " VALUES (4242, 'yoga', ?, 36000, 130, 150, 'apple_health')", (day + " 06:00:00",))
            db.commit()
        page = self.page(390, 844)
        page.goto(self.srv.base + "/#/trends")
        page.get_by_role("button", name="1 session left out").click()
        page.get_by_text("It was probably left running.").first.wait_for()

        def effort():
            d = json.loads(urllib.request.urlopen(f"{self.srv.base}/api/load/day?date={day}").read())
            return next(s["points"] for s in d["sessions"] if s["id"] == 4242)

        self.assertIsNone(effort())
        page.get_by_role("button", name="Count it", exact=True).click()
        page.get_by_role("button", name="Undo my choice").wait_for()
        self.assertGreater(effort(), 100)
        page.goto(self.srv.base + "/#/workout/4242")
        page.get_by_text("Counted in your training").wait_for()
        page.get_by_role("button", name="Undo my choice").click()
        page.get_by_text("Left out of your training totals and load").wait_for()
        self.assertIsNone(effort())

    def test_tapping_load_shows_that_days_workouts(self):
        page = self.page(390, 844)
        page.goto(self.srv.base + "/#/trends")
        chart = page.get_by_role("slider", name="Training load:")
        chart.scroll_into_view_if_needed()
        chart.click(position={"x": 250, "y": 60})
        page.get_by_role("button", name="Open day").wait_for()
        for label in ("Long-term load", "Short-term load", "Balance"):
            self.assertTrue(page.get_by_text(label, exact=True).count(), label)

    def test_one_click_never_starts_a_download(self):
        """Updating old workouts downloads them from Garmin, so it asks first."""
        page = self.page(390, 844)
        sent = []

        def outdated(route):
            r = route.fetch()
            d = r.json()
            d.update(key_present=True, redo={"garmin": 90, "kept": 10, "apple": 0, "batch": 40})
            route.fulfill(response=r, json=d)

        page.route("**/api/state*", outdated)
        page.route("**/api/redo-workouts", lambda r: (sent.append(1), r.fulfill(json={"ok": True, "message": "started"})))
        page.goto(self.srv.base + "/#/sources")
        page.get_by_text("90 Garmin workouts can be updated").wait_for()
        page.get_by_text("80 need downloading again").wait_for()
        page.get_by_role("button", name="Update 40").click()
        page.get_by_role("button", name="Cancel").click()
        self.assertEqual(sent, [])
        page.get_by_role("button", name="Update 40").click()
        self.assertEqual(sent, [], "it must ask first")
        page.get_by_role("button", name="Yes, update 40").click()
        page.get_by_text("Started. Follow it in the sync log.").wait_for()
        self.assertEqual(sent, [1])


    def sources(self, **state):
        page = self.page(390, 844)

        def changed(route):
            r = route.fetch()
            d = r.json()
            d.update(key_present=True)
            d["sync"].update(state)
            route.fulfill(response=r, json=d)

        page.route("**/api/state*", changed)
        return page

    def test_older_data_shows_its_size_and_asks_first(self):
        page, sent = self.sources(), []
        page.route("**/api/older*", lambda r: (sent.append(r.request.post_data_json), r.fulfill(json={"ok": True, "message": "started"}))
                   if r.request.method == "POST" else r.continue_())
        page.goto(self.srv.base + "/#/sources")
        page.get_by_text("About 3,467 requests").wait_for()
        box = page.get_by_label("Back to")
        day = (date.fromisoformat(box.get_attribute("max")) - timedelta(days=1)).isoformat()
        box.fill(day)
        page.get_by_text("About 31 requests").wait_for()
        page.get_by_role("button", name="Get older data").click()
        page.get_by_role("button", name="Cancel").click()
        page.get_by_role("button", name="Get older data").click()
        self.assertEqual(sent, [], "it must ask first")
        page.get_by_role("button", name="Yes, get it").click()
        page.get_by_text("Started. Follow it in the sync log.").wait_for()
        self.assertEqual(sent, [{"start": day}])
        self.assertFalse(page.evaluate("document.documentElement.scrollWidth > innerWidth"))

    def test_an_old_estimate_cant_be_agreed_to(self):
        """After the date changed, the last date's smaller estimate still had its button."""
        page, waiting = self.sources(), []
        page.route("**/api/older?start=*", lambda r: waiting.append(r))      # this reply never comes
        page.goto(self.srv.base + "/#/sources")
        page.get_by_text("About 3,467 requests").wait_for()
        page.get_by_label("Back to").fill("2010-01-01")
        page.get_by_text("Checking…").wait_for()
        self.assertEqual(page.get_by_text("About 3,467 requests").count(), 0)
        self.assertEqual(page.get_by_role("button", name="Get older data").count(), 0)
        for route in waiting:
            route.abort()

    def test_a_garmin_job_can_be_stopped_but_not_an_import(self):
        """The page said a long job could be stopped, but had no button for it."""
        page, sent = self.sources(running=True, trigger="older", command=["python", "-u", "pull.py", "--older"]), []
        page.route("**/api/cancel", lambda r: (sent.append(1), r.fulfill(json={"ok": True})))
        page.goto(self.srv.base + "/#/sources")
        page.get_by_text("Getting older data…").wait_for()
        page.get_by_role("button", name="Stop", exact=True).first.click()
        page.get_by_role("button", name="Stopping…").wait_for()
        self.assertEqual(sent, [1])

        page = self.sources(running=True, trigger="manual", command=["python", "-u", "import_apple_health.py", "x"])
        page.goto(self.srv.base + "/#/sources")
        page.get_by_role("heading", name="Sync log").wait_for()
        self.assertEqual(page.get_by_role("button", name="Stop", exact=True).count(), 0)


class ChartTest(Pages):
    """Charts were confusing when the period changed, and hard to use on a phone."""

    def chart(self, page, route="metric/steps"):
        page.goto(f"{self.srv.base}/#/{route}")
        chart = page.get_by_role("slider").first
        chart.wait_for()
        page.wait_for_load_state("networkidle")
        chart.scroll_into_view_if_needed()
        return chart

    @staticmethod
    def lines(page):
        return page.eval_on_selector_all('[role="slider"] path[data-line]', """els => els.map(e =>
            [e.dataset.line, Number(getComputedStyle(e).opacity), getComputedStyle(e).visibility])""")

    def period(self, page, name):
        page.get_by_role("button", name=name, exact=True).first.click()
        page.wait_for_load_state("networkidle")
        page.wait_for_function("() => !document.querySelector('[data-loading=\"true\"]')")

    def test_every_period_shows_one_full_strength_line(self):
        """From 3M up, the line faded to 40 % under a thick average that started from scratch in each period."""
        page = self.page(390, 844)
        self.chart(page)
        for name in ("1M", "3M", "1Y", "All", "1M"):
            self.period(page, name)
            self.assertEqual(self.lines(page), [["main", 1, "visible"]], name)
        self.assertFalse(page.get_by_text("30-day average").count())

    def test_nothing_moves_when_the_period_changes(self):
        """The old period's line slowly turned into the new one."""
        ctx = self.browser.new_context(viewport={"width": 390, "height": 844}, reduced_motion="no-preference")
        self.addCleanup(ctx.close)
        page = ctx.new_page()
        self.chart(page)
        page.wait_for_timeout(1500)
        shapes = page.evaluate("""async () => {
            const seen = new Set(), button = [...document.querySelectorAll('button')].find(b => b.textContent.trim() === '1Y');
            const stop = performance.now() + 1500;
            button.click();
            while (performance.now() < stop) {
                await new Promise(requestAnimationFrame);
                for (const p of document.querySelectorAll('[role="slider"] path[fill="none"]')) seen.add(p.getAttribute('d'));
            }
            return seen.size; }""")
        self.assertLessEqual(shapes, 2, "only the old line, then the new one")

    def test_hrv_keeps_its_trend_line_in_every_period(self):
        page = self.page(390, 844)
        self.chart(page, "metric/hrv")
        for name in ("1M", "3M", "All"):
            self.period(page, name)
            self.assertEqual({line[0] for line in self.lines(page)}, {"trend"}, name)
            self.assertGreater(page.locator('[role="slider"] circle[data-reading]').count(), 10)

    def test_only_one_shaded_band_and_no_cut_off_labels(self):
        """Two green bands overlapped, and the label ran off the edge."""
        page = self.page(390, 844)
        self.chart(page)
        self.assertEqual(page.locator('[role="slider"] [data-band]').count(), 1)
        self.assertEqual(page.eval_on_selector_all('[role="slider"] text', """els => els.filter(e => {
            const t = e.getBoundingClientRect(), c = e.ownerSVGElement.getBoundingClientRect();
            return t.left < c.left - 1 || t.right > c.right + 1; }).map(e => e.textContent)"""), [])
        page.get_by_text("where the mortality benefit levels off").first.wait_for()

    def test_every_day_can_be_picked_on_a_phone(self):
        """A finger covers about 10 days of a 3-month chart, so one step must move exactly one day."""
        page = self.page(375, 812)
        chart = self.chart(page)
        total = int(chart.get_attribute("aria-valuemax"))
        self.assertGreater(total, 80)
        back, on = page.get_by_role("button", name="Previous point").first, page.get_by_role("button", name="Next point").first
        back.click()
        for button in (back, on, page.get_by_role("button", name="Clear selection")):
            box = button.bounding_box()
            self.assertGreaterEqual(min(box["width"], box["height"]), 44)
        seen = [chart.get_attribute("aria-valuetext")]
        while not back.is_disabled():
            back.click()
            seen.append(chart.get_attribute("aria-valuetext"))
        self.assertEqual((len(seen), len(set(seen))), (total, total), "every day, once each")
        on.click()
        self.assertEqual(chart.get_attribute("aria-valuetext"), seen[-2])
        self.assertIn(page.get_by_test_id("picked").first.inner_text().split(" · ")[0], seen[-2])

    def test_dragging_picks_points_and_the_choice_stays(self):
        page = self.page(375, 812)
        chart = self.chart(page)
        box = chart.bounding_box()
        middle = box["y"] + box["height"] / 2
        page.mouse.move(box["x"] + 100, middle)
        page.mouse.down()
        picked = []
        for x in (140, 190, 240):
            page.mouse.move(box["x"] + x, middle)
            picked.append(int(chart.get_attribute("aria-valuenow")))
        page.mouse.up()
        page.mouse.move(2, 2)
        self.assertEqual(picked, sorted(set(picked)))
        self.assertEqual(int(chart.get_attribute("aria-valuenow")), picked[-1])
        self.assertLess(page.get_by_test_id("picked").first.bounding_box()["y"], chart.bounding_box()["y"], "a finger mustn't cover it")
        page.get_by_role("button", name="Clear selection").click()
        self.assertFalse(page.get_by_role("button", name="Clear selection").count())

    def test_a_touch_still_scrolls_the_page(self):
        ctx = self.browser.new_context(viewport={"width": 375, "height": 700}, has_touch=True, is_mobile=True, reduced_motion="reduce")
        self.addCleanup(ctx.close)
        page = ctx.new_page()
        chart = self.chart(page)
        self.assertEqual(chart.evaluate("e => getComputedStyle(e).touchAction"), "pan-y")
        box, start = chart.bounding_box(), page.evaluate("scrollY")
        x, y = box["x"] + 150, box["y"] + box["height"] - 30
        cdp = ctx.new_cdp_session(page)
        cdp.send("Input.dispatchTouchEvent", {"type": "touchStart", "touchPoints": [{"x": x, "y": y}]})
        for step in range(1, 9):
            cdp.send("Input.dispatchTouchEvent", {"type": "touchMove", "touchPoints": [{"x": x, "y": y - step * 18}]})
        cdp.send("Input.dispatchTouchEvent", {"type": "touchEnd", "touchPoints": []})
        page.wait_for_timeout(500)
        self.assertGreater(page.evaluate("scrollY"), start + 40)
        self.assertFalse(page.get_by_role("button", name="Clear selection").count(), "scrolling mustn't pick a point")

    def test_the_keyboard_moves_one_point(self):
        page = self.page(1280, 800)
        chart = self.chart(page)
        chart.focus()
        page.keyboard.press("End")
        last = int(chart.get_attribute("aria-valuenow"))
        self.assertEqual(last, int(chart.get_attribute("aria-valuemax")))
        page.keyboard.press("ArrowLeft")
        self.assertEqual(int(chart.get_attribute("aria-valuenow")), last - 1)
        page.keyboard.press("Home")
        self.assertEqual(chart.get_attribute("aria-valuenow"), "1")
        page.keyboard.press("Escape")
        self.assertFalse(page.get_by_role("button", name="Clear selection").count())

    def test_a_slow_older_reply_never_replaces_a_newer_one(self):
        page = self.page(390, 844)
        self.chart(page)
        held = []
        page.route("**/api/metric?name=steps&days=365", lambda r: held.append(r))
        page.get_by_role("button", name="1Y", exact=True).first.click()
        page.locator('[data-loading="true"]').wait_for()
        page.get_by_text("Loading…", exact=True).first.wait_for()
        page.get_by_role("button", name="1M", exact=True).first.click()
        page.wait_for_function("() => Number(document.querySelector('[role=\"slider\"]').getAttribute('aria-valuemax')) <= 31")
        held[0].continue_()
        page.wait_for_timeout(600)
        self.assertLessEqual(int(page.get_by_role("slider").first.get_attribute("aria-valuemax")), 31)


if __name__ == "__main__":
    unittest.main()
