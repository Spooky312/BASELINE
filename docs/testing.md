# Testing Baseline

The tests use made-up data in throwaway folders. They never open your real
database or contact Garmin. The only network use is in the browser tests: the
page loads its fonts and libraries as usual, and `test_browser.py` also loads
real map tiles, of a public park.

## Quick start

Set up once, in the repository folder (Node 20 or newer runs the web tests):

```bash
python3 -m venv .venv
```

```bash
.venv/bin/pip install -r requirements.txt -r tests/requirements.txt
```

Make the sample database. It's built from today's date, so make it again if
it's a few days old:

```bash
.venv/bin/python tests/make_fixture.py --out /tmp/fx
```

While you work, run the unit tests. They take about a second:

```bash
.venv/bin/python -m unittest discover -s tests/unit && node --test tests/unit/lib.test.mjs
```

Before you push, run the rest.

## The tests

| Tests | What they're for | Needs | Time |
|---|---|---|---|
| `tests/unit/` | One function at a time, including limits, time zones and damaged input | – | 1 s |
| `tests/unit/lib.test.mjs` | The real `web/lib.js`: map tiles, distances, how numbers are shown | Node | 1 s |
| `selftest.py` | The main calculations and storage, start to finish | – | 1 s |
| `tests/integration/` | Real commands and a real server working together | `FIXTURE_DIR` for some | 1 min |
| `tests/test_api.py` | Every API page, and who may read and write | `FIXTURE_DIR` | 1 s |
| `tests/test_browser.py` | Every page on desktop and phone, in light and dark mode | `FIXTURE_DIR`, a browser | 40 s |
| `tests/test_maps.py` | Map tiles on the phone and the laptop | `FIXTURE_DIR`, a browser | 10 s |
| `tests/test_regressions.py` | Page bugs fixed before, and that only `web/` files are served | `FIXTURE_DIR`, a browser | 10 s |

Tests that don't have what they need are **skipped**, so look for `skipped` in
the last line.

```bash
.venv/bin/python selftest.py
```

```bash
FIXTURE_DIR=/tmp/fx .venv/bin/python -m unittest discover -s tests/integration
```

```bash
FIXTURE_DIR=/tmp/fx .venv/bin/python -m unittest tests/test_api.py
```

```bash
FIXTURE_DIR=/tmp/fx BROWSER_CHANNEL=chrome .venv/bin/python -m unittest tests/test_browser.py tests/test_maps.py tests/test_regressions.py
```

`BROWSER_CHANNEL=chrome` uses the Chrome you already have. Without it, first run
`.venv/bin/python -m playwright install chromium`.

To run just some tests, give the file and part of their names (capitals matter):

```bash
.venv/bin/python -m unittest discover -s tests/unit -p 'test_backup.py' -k Mirror -v
```

### What the integration tests cover

- **Imports:** a small, hand-written Apple Health export with every result
  worked out by hand. It covers units, steps counted by two devices, midnight,
  a +05:30 time zone, sleep nights, which map belongs to which workout, older
  formats, damaged records, importing again and importing an older export.
- **Syncs:** the real `pull.py` and Garmin's real SDK, talking to a stand-in
  Garmin on this computer (`fake_garmin.py`). It can refuse the key, answer
  429, drop the connection or send nonsense.
- **The server:** first run with no data, syncing, cancelling, one job at a
  time, the daily sync, uploads, and undoing a bad import from its backup.

### How your data stays safe

- `tests/unit/common.py` sets up a throwaway database, removes any Garmin key
  and blocks network connections. **Every unit test imports it before the
  app's own files.**
- Integration tests run commands in a temporary folder, with a temporary home
  folder and your Garmin settings removed. Only the stand-in Garmin is used.
- `tests/support.py` starts the server on a copy of the sample database.

## Coverage

Coverage shows which code the tests run. It counts **branches** (both ways an
`if` can go), and follows the server and commands the tests start.

| File | Before | Now |
|---|---|---|
| `autosync.py` | 97% | 100% |
| `routes.py` | 77% | 98% |
| `pull.py` | 58% | 97% |
| `backup.py` | 75% | 96% |
| `import_apple_health.py` | 42% | 95% |
| `server.py` | 81% | 91% |
| **Total** | **68%** | **94%** |

The "before" figures didn't count the importer building the sample database, so
some of its gain comes from measuring that too.

CI fails below **90%** (`fail_under` in `.coveragerc`). To measure it yourself,
run this in one go:

```bash
export FIXTURE_DIR=/tmp/fx PATH="$PWD/.venv/bin:$PATH" &&
coverage erase &&
coverage run tests/make_fixture.py --out "$FIXTURE_DIR" &&
coverage run selftest.py &&
coverage run -m unittest discover -s tests/unit &&
coverage run -m unittest discover -s tests/integration &&
coverage run -m unittest tests/test_api.py &&
coverage combine -q && coverage report
```

94% of the code being run doesn't mean 94% of the bugs are caught, and it only
covers Python. The pages in `web/` are tested in Node and a real browser, but
not measured. Check a new test the way described below.

## Adding a test

| You changed | Add it to |
|---|---|
| A calculation, or how something is read or stored | `tests/unit/test_<file>.py` |
| How numbers are shown, or the map tiles | `tests/unit/lib.test.mjs` |
| A command, a sync, an import or a server job | `tests/integration/` |
| Who may read or write | `tests/unit/test_server.py` and `tests/test_api.py` |
| A page's layout or what it does | `tests/test_browser.py` |
| **You fixed a bug** | `test_fixed_bugs.py` in `tests/unit/` or `tests/integration/`, or `tests/test_regressions.py` for a page |

**When you fix a bug:**

1. Write the test first, and check that it **fails for the right reason**.
2. Fix the bug, and check that the test passes.
3. Say what went wrong in the test's description, so nobody deletes it later.

A test that has never failed might not be testing anything. Copy a service's
real replies too: [the phone map bug](phone-map-401.md) only showed up because
its `401` was also a real image.

## Bugs these tests found

All six are fixed, with tests that failed first.

| Bug | Now |
|---|---|
| The daily sync's failure count was never saved, so its limit of three a day never applied | The limit works. After three failures it waits until the next day, but **Sync** still works |
| Bad requests, such as an impossible date, closed the connection with no reply | They get a normal answer, a clear error or a refusal. Any other error gets a short reply, with the details kept in the app's log |
| A malformed number in an Apple workout's details stopped the whole import | That value is skipped |
| The page stopped getting new log lines after 2,000, so long syncs looked frozen | Every new line arrives |
| 7 h 59 m 40 s of sleep showed as "7h 60m" | It shows "8h 00m" |
| One dropped connection stopped the whole sync | It's tried three times. If the connection is still down, the sync stops |

**Why a lost connection stops the sync:** each sync starts from the newest day
that worked for each kind of data. Skipping a day and carrying on would move
that point past the gap, and the missing day would never be fetched.
