"""Exercise the legacy launcher and the full CSV's HTTP contract."""

from __future__ import annotations

import urllib.request
import unittest

from common import LiveServer


class LegacyEntrypoint(unittest.TestCase):
    def test_the_server_wrapper_serves_assets_outside_the_checkout(self):
        server = LiveServer(None, legacy=True)
        self.addCleanup(server.stop)

        with urllib.request.urlopen(server.base + "/static/running-trends.js", timeout=5) as response:
            self.assertIn("javascript", response.headers["Content-Type"])
            self.assertGreater(len(response.read()), 500)
        self.assertFalse(server.db.exists())


class CsvDownload(unittest.TestCase):
    def test_head_matches_download_headers_without_creating_a_database(self):
        server = LiveServer(None)
        self.addCleanup(server.stop)
        url = server.base + "/api/export.csv"

        request = urllib.request.Request(url, method="HEAD")
        with urllib.request.urlopen(request, timeout=5) as head, urllib.request.urlopen(url, timeout=5) as download:
            self.assertEqual(head.status, 200)
            for name in ("Content-Type", "Content-Disposition", "Content-Length", "Cache-Control", "X-Content-Type-Options"):
                self.assertIsNotNone(head.headers[name], name)
                self.assertEqual(head.headers[name], download.headers[name], name)
            self.assertEqual(head.headers["Cache-Control"], "no-store")
            self.assertEqual(head.read(), b"")
            self.assertEqual(len(download.read()), int(head.headers["Content-Length"]))
        self.assertFalse(server.db.exists())
