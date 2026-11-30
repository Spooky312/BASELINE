"""Workout maps load their tiles on the computer and on the phone.

The tile servers are stand-ins that answer like the real ones, so nothing here
needs them. The important part: away from localhost Stadia answers 401 with a
*valid PNG* of an error message. Browsers show it as if it were a map and never
report an error, so the app mustn't ask Stadia for tiles there at all.

    FIXTURE_DIR=/tmp/fx python -m unittest tests/test_maps.py -v
"""
from __future__ import annotations

import json
import os
import sys
import unittest
import urllib.request
from pathlib import Path
from urllib.parse import urlparse

sys.path.insert(0, str(Path(__file__).resolve().parent))
from support import PHONE_ORIGIN, ROOT, LiveServer, fixture_dir  # noqa: E402

try:
    from playwright.sync_api import sync_playwright
except ImportError:  # pragma: no cover
    sync_playwright = None

STADIA, OSM = "tiles.stadiamaps.com", "tile.openstreetmap.org"
PHONE_HOST = urlparse(PHONE_ORIGIN).hostname
PNG = (ROOT / "web" / "icon-180.png").read_bytes()   # any real image will do
PHONE = {"width": 390, "height": 844}
DESKTOP = {"width": 1280, "height": 800}


class MapTilesTest(unittest.TestCase):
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
        # The phone's address leads to the test server, as Tailscale would.
        cls.browser = pw.chromium.launch(channel=os.environ.get("BROWSER_CHANNEL") or None,
                                         args=[f"--host-resolver-rules=MAP {PHONE_HOST} 127.0.0.1"])
        cls.addClassCleanup(cls.browser.close)

    def open_workout(self, host: str, viewport: dict, scheme: str = "light", stadia_down: bool = False):
        """Open a workout at `host`. Returns the page and the list of (tile host, status) answered."""
        phone = viewport["width"] < 700
        ctx = self.browser.new_context(viewport=viewport, color_scheme=scheme, is_mobile=phone, has_touch=phone)
        self.addCleanup(ctx.close)
        page = ctx.new_page()
        answered: list[tuple[str, int]] = []

        def stadia(route):
            if stadia_down:
                answered.append((STADIA, 0))
                return route.abort()
            status = 200 if urlparse(page.url).hostname in ("localhost", "127.0.0.1") else 401
            answered.append((STADIA, status))
            route.fulfill(status=status, content_type="image/png", body=PNG)

        def osm(route):
            answered.append((OSM, 200))
            route.fulfill(status=200, content_type="image/png", body=PNG)

        page.route(f"https://{STADIA}/**", stadia)
        page.route(f"https://{OSM}/**", osm)
        page.goto(f"http://{host}:{self.srv.port}/#/workout/{self.workout}")
        self.wait_for_tiles(page, ".map")
        return page, answered

    def wait_for_tiles(self, page, within: str) -> None:
        page.wait_for_function(
            """sel => { const t = [...document.querySelectorAll(sel + ' img.leaflet-tile')];
                        return t.length && t.every(i => i.complete && i.naturalWidth > 0); }""",
            arg=within, timeout=10000)
        page.wait_for_timeout(300)

    def shown(self, page, within: str = ".map") -> set[str]:
        srcs = page.eval_on_selector_all(f"{within} img.leaflet-tile", "els => els.map(i => i.src)")
        self.assertTrue(srcs, "no map tiles on the page")
        return {urlparse(s).hostname for s in srcs}

    def test_phone_never_asks_stadia(self):
        for scheme in ("light", "dark"):
            with self.subTest(scheme=scheme):
                page, answered = self.open_workout(PHONE_HOST, PHONE, scheme)
                self.assertEqual(self.shown(page), {OSM})
                self.assertEqual({a for a in answered if a[1] != 200}, set(), "a tile server refused a tile")
                self.assertNotIn(STADIA, {h for h, _ in answered})
                credit = page.inner_text(".map .leaflet-control-attribution")
                self.assertIn("OpenStreetMap", credit)
                self.assertNotIn("Stadia", credit)

    def test_phone_full_screen_map(self):
        page, answered = self.open_workout(PHONE_HOST, PHONE)
        page.get_by_role("button", name="Open the full map").click()
        self.wait_for_tiles(page, ".modal .map")
        self.assertEqual(self.shown(page, ".modal .map"), {OSM})
        self.assertNotIn(STADIA, {h for h, _ in answered})

    def test_computer_keeps_stadia(self):
        for host in ("127.0.0.1", "localhost"):
            for scheme, style in (("light", "alidade_smooth/"), ("dark", "alidade_smooth_dark/")):
                with self.subTest(host=host, scheme=scheme):
                    page, answered = self.open_workout(host, DESKTOP, scheme)
                    self.assertEqual(self.shown(page), {STADIA})
                    self.assertEqual({s for _, s in answered}, {200})
                    self.assertIn(style, page.get_attribute(".map img.leaflet-tile", "src"))

    def test_falls_back_when_stadia_is_down(self):
        page, answered = self.open_workout("127.0.0.1", DESKTOP, stadia_down=True)
        self.assertEqual(self.shown(page), {OSM})
        self.assertIn((STADIA, 0), answered)


if __name__ == "__main__":
    unittest.main()
