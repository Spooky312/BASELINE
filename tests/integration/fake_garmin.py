"""A stand-in for Garmin's API on this computer. The real sync command and
Garmin's real SDK talk to it through GARMIN_PERSONAL_API_BASE_URL."""
from __future__ import annotations

import base64
import io
import json
import socket
import threading
import time
import zipfile
from datetime import date, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

KEY = "stand-in-key"


def token() -> str:
    def part(d):
        return base64.urlsafe_b64encode(json.dumps(d).encode()).decode().rstrip("=")

    return f"{part({'alg': 'none'})}.{part({'exp': time.time() + 86400})}.x"


def route_zip() -> bytes:
    """A five-minute run, due north at 3 m/s."""
    points = "".join(f'<trkpt lat="{51.5 + i * 30 / 111195:.6f}" lon="-0.16"><ele>20</ele>'
                     f"<time>2026-03-01T07:{i // 6:02d}:{i % 6 * 10:02d}Z</time></trkpt>" for i in range(31))
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("101.gpx", f"<gpx><trk><trkseg>{points}</trkseg></trk></gpx>")
    return buf.getvalue()


class FakeGarmin:
    def __init__(self):
        self.requests: list[tuple[str, dict]] = []
        self.unauthorised: list[str] = []
        # part of a path -> what to answer with first: a status, "drop" or "garbage"
        self.fail: dict[str, list[int | str]] = {}
        self.refuse_key = False
        self.hold = threading.Event()               # clear it to keep a sync waiting
        self.hold.set()
        self.steps = 8000
        self.file: bytes | None = None              # what a download returns, instead of the short run
        self.legs: list[dict] = []                  # only listed when they're asked for, as Garmin does
        fake = self

        class Handler(BaseHTTPRequestHandler):
            def reply(self, status: int, body: bytes = b"", kind: str = "application/json"):
                self.send_response(status)
                self.send_header("Content-Type", kind)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                try:
                    self.wfile.write(body)
                except OSError:
                    pass                             # a cancelled sync has gone

            def do_POST(self):  # noqa: N802
                if fake.refuse_key or self.headers.get("Authorization") != f"ApiKey {KEY}":
                    return self.reply(401, b"bad key")
                self.reply(200, token().encode(), "text/plain")

            def do_GET(self):  # noqa: N802
                url = urlparse(self.path)
                fake.requests.append((url.path, {k: v[0] for k, v in parse_qs(url.query).items()}))
                if not (self.headers.get("Authorization") or "").startswith("Bearer "):
                    fake.unauthorised.append(url.path)
                    return self.reply(401)
                fake.hold.wait(30)
                for part, answers in fake.fail.items():
                    if part in url.path and answers:
                        bad = answers.pop(0)
                        if bad == "drop":            # the connection goes away mid-request
                            self.close_connection = True
                            return self.connection.shutdown(socket.SHUT_RDWR)
                        return self.reply(200, b"<html>") if bad == "garbage" else self.reply(bad, b"no")
                if url.path.startswith("/download-service/"):
                    return self.reply(200, fake.file or route_zip(), "application/zip")
                data = fake.answer(url.path, fake.requests[-1][1])
                self.reply(200 if data is not None else 204, json.dumps(data).encode() if data is not None else b"")

            def log_message(self, *_):
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.server.daemon_threads = True
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.url = f"http://127.0.0.1:{self.server.server_port}"
        self.env = {"GARMIN_PERSONAL_API_BASE_URL": self.url, "GARMIN_PERSONAL_API_KEY": KEY,
                    "GARMIN_RATE_PER_MINUTE": "100000", "GARMIN_RATE_PER_HOUR": "100000", "GARMIN_RATE_BURST": "1000"}

    def answer(self, path: str, query: dict):
        if "/stats/steps/daily/" in path:
            start, end = (date.fromisoformat(d) for d in path.split("/")[-2:])
            return [{"calendarDate": (start + timedelta(days=i)).isoformat(), "totalSteps": self.steps + i}
                    for i in range((end - start).days + 1)]
        if path.endswith("/activity-service/activity/101"):
            return {"summaryDTO": {"maxHR": 181, "averageHR": 152}}
        if path.endswith("/activities/search/activities"):
            return [] if query.get("start", "0") != "0" else [
                {"activityId": 101, "activityName": "Morning Run", "activityType": {"typeKey": "running"},
                 "startTimeLocal": "2026-03-01 07:00:00", "distance": 900.0, "duration": 300.0},
                *(self.legs if query.get("excludeChildren") == "false" else [])]
        return None                                  # nothing recorded

    def paths(self, part: str) -> list[str]:
        return [p for p, _ in self.requests if part in p]

    def stop(self):
        self.hold.set()
        self.server.shutdown()
        self.server.server_close()
