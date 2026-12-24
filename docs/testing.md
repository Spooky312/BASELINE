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
| `tests/unit/test_training.py`, `test_metrics.py`, `test_running.py`, `test_cycling.py`, `test_swimming.py`, `test_analysis.py` | Every training rule, mostly just inside, on and just outside its limits, with answers worked out by hand | – | 1 s |
| `tests/unit/test_garmin.py` | Garmin's topic pages: labels and units, every topic, statuses, lists, readings, settings, workout figures, and that notes and image links stay hidden | – | 1 s |
| `tests/unit/test_gaps.py` | Garmin data that syncs used to miss: late days, failed requests, long lists, missing workout parts, multisport legs, TCX files, older data and weight | – | 1 s |
| `selftest.py` | The main calculations and storage, start to finish | – | 1 s |
| `tests/integration/` | Real commands and a real server working together, and every made-up person | `FIXTURE_DIR` for some | 2 min |
| `tests/test_api.py` | Every API page, and who may read and write | `FIXTURE_DIR` | 1 s |
| `tests/test_browser.py` | Every page on desktop and phone, in light and dark mode, and the sport pages for eight made-up people | `FIXTURE_DIR`, a browser | 5 min |
| `tests/test_maps.py` | Map tiles on the phone and the laptop | `FIXTURE_DIR`, a browser | 10 s |
| `tests/test_regressions.py` | Page bugs fixed before, picking points on charts, and that only `web/` files are served | `FIXTURE_DIR`, a browser | 30 s |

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

### The made-up people

`tests/people.py` has 15 made-up people, including new, amateur, professional,
ultra, adaptive, older and returning athletes, a triathlete, people with no devices
and someone with no workouts. Most of their workouts are **real FIT files** made by
`tests/fit_writer.py`, so the app's actual FIT reader is tested.

The app has no skill levels, so each person should see only what their own data
supports. If you add a metric, `test_people.py` checks it for everyone. If it's new
to a sport, add tests for who should and shouldn't see it.

**Never put real data in these files, or use one person's data to set a limit.**
`tests/garmin_samples.py` has made-up replies for every Garmin topic, in the
shapes Garmin documents. The sample database gets the ones that can't change
other pages. Give Garmin data the same names and layout Garmin uses. One made-up cyclist's
weight had Apple's name instead, which hid that Garmin weight wasn't used.

### What the integration tests cover

- **Imports:** a small, hand-written Apple Health export with every result
  worked out by hand. It covers units, steps counted by two devices, midnight,
  a +05:30 time zone, sleep nights, which map belongs to which workout, older
  formats, damaged records, importing again and importing an older export.
- **Syncs:** the real `baseline/ingest/pull.py` and Garmin's real SDK, talking to a stand-in
  Garmin on this computer (`fake_garmin.py`). It can refuse the key, answer
  429, drop the connection or send nonsense. It only lists a multisport workout's
  legs when they're asked for, as Garmin does.
- **The server:** first run with no data, syncing, cancelling, one job at a
  time, the daily sync, uploads, and undoing a bad import from its backup. Older
  data only starts when asked, makes a backup first, and can be stopped and
  carried on to the end.

### Running Trends

The unit tests hand-check Monday–Sunday grouping, unknown distance, and the
separate time and estimated distance denominators. The API test uses a
synthetic Garmin FIT recording and a Connect profile. It updates the profile
to verify that the saved reference stays fixed until replaced, and checks the
CSV against the graph data. The browser test exercises week selection, distance
coverage and saving the reference on desktop and phone.

### Recovery and regression work

Recovery unit tests cover the watch-entry countdown, same-week aggregation,
duplicate source selection, blank versus zero readings and the evidence
references. The API test uses made-up Garmin replies and checks a clean start,
protected settings writes, weekly CSV totals and the saved timer. The browser
test opens the Recovery tab on desktop and phone, changes settings and uses the
keyboard to open an explanation.

Use the `testing` branch for focused unit and regression work. The previous
release audit covered CSV snapshot consistency during an import, zero versus
missing estimates, workout deduplication and overlap, watch-zone fallback
coverage and the legacy launcher. New tests use synthetic data and reach
`main` through the release integration branch after review.

The first-sync regression checks the HTTP status response while a database
file exists with no schema and while base tables await migrations. A failed
schema setup rolls back, and the status response keeps exposing the sync job
until the summary is ready.

### Site-wide metric explanations

Registry tests check every health series and sport metric, including the
original sport calculation methods and citations. They enforce a brief
explanation and a source link for every definition. The API test verifies a
read-only first launch, optional Recovery references and source provenance.
The desktop and phone browser test opens explanation boxes on Today, metric
details, training, Garmin tables and workout splits. It also changes a known
field to an incompatible unit to verify that the reference is withheld.

### How your data stays safe

- `tests/unit/common.py` sets up a throwaway database, removes any Garmin key
  and blocks network connections. **Every unit test imports it before the
  app's own files.**
- Integration tests run commands in a temporary folder, with a temporary home
  folder and your Garmin settings removed. Only the stand-in Garmin is used.
- `tests/support.py` starts the server on a copy of the sample database.
- The server only looks for Apple Health exports in the project's folders if its
  database is there too, so test servers can't find a real one. **Tests must
  import the exact file they uploaded**, never the first one in the list. An early
  version of one test picked the first, and could import a real export into its
  temporary database.

## Coverage

Coverage shows which code the tests run. It counts **branches** (both ways an
`if` can go), and follows the server and commands the tests start.

| File | Before | Now |
|---|---|---|
| `baseline/dashboard/autosync.py` | 97% | 100% |
| `baseline/training/routes.py` | 77% | 98% |
| `baseline/ingest/pull.py` | 58% | 98% |
| `baseline/storage/backup.py` | 75% | 96% |
| `baseline/ingest/import_apple_health.py` | 42% | 95% |
| `baseline/dashboard/server.py` | 81% | 94% |
| `baseline/training/rules.py`, `swimming.py` | new | 100% |
| `baseline/training/analysis.py`, `metrics.py` | new | 99% |
| `baseline/training/running.py`, `cycling.py` | new | 98% |
| **Total** | **68%** | **96%** |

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

96% of the code being run doesn't mean 96% of the bugs are caught, and it only
covers Python. The pages in `web/` are tested in Node and a real browser, but
not measured. Check a new test the way described below.

## Adding a test

| You changed | Add it to |
|---|---|
| A calculation, or how something is read or stored | `tests/unit/test_<file>.py` |
| A training metric | `baseline/training/metrics.py` for what it needs and its explanation, then the unit tests for its sport |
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

These six were fixed first, with tests that failed beforehand.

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

### Training metrics

Found while splitting Trends by sport, by checking each calculation, testing with
the made-up people or looking at the pages. All are fixed.

| Bug | Now |
|---|---|
| A workout left running for hours added to training load, and a run during it counted twice | Sessions probably left running are left out, with the reason and a **Count it** button. Each minute counts once |
| Workouts without heart rate counted as rest | They're unknown, and the app says so |
| A workout with heart rate for only part of it could be scored as if it had all of it | Heart rate must cover at least half of it |
| Average cycling power left out coasting | Coasting counts as zero |
| A change of device could join two unrelated readings with a line | The line breaks |
| Unknown values could show as 0, and tiny negative ones as "-0" | Unknown stays unknown, and "-0" shows as 0 |
| Today crashed when there was too little of the day to compare | It shows "so far" |
| Some chart labels were cut off | They fit, and the browser tests check them |
| A test could import a real Apple Health export from `data/` into its temporary database | Tests import only the file they uploaded, and test servers don't look in the project's folders |
| No made-up runner could get a critical speed, so the end-to-end test only checked "not enough data" | One now has fast efforts, and the test checks the exact result |

### Missing Garmin data

Found by comparing the app with Garmin's official API description. The app already
made all 28 kinds of request, but that didn't mean it got all the data. All are fixed.

| Bug | Now |
|---|---|
| An empty day counted as finished, so a late upload was missed | The 14 days before the last sync are checked again once a day |
| A day that failed was skipped once a later day worked | Later syncs try it again |
| Nothing older than 30 days could be fetched from the page | **Older Garmin data** gets it when asked, and can be stopped and carried on |
| Lists stopped at 500 workouts, or at any page shorter than 100, but were recorded as complete | They carry on until nothing new arrives |
| Workout details that failed weren't tried again, and workouts without a file never got any | Each part is asked for separately |
| 40 downloads that kept failing blocked every older one | Workouts that haven't been tried come first, then the least recently tried |
| Multisport legs weren't asked for | They are, and the race's distance still counts once |
| TCX files couldn't be read and weren't kept | They're read and kept |
| Garmin weight was saved but not used | The Weight metric and cycling use it |
| Two syncs in the same second looked like one, so the second didn't retry failures | Start times are kept to the millisecond |
| A workout ID such as `20150315` could be read as a date in the sync log | IDs are saved as `id:…` |
| Long jobs "could be stopped", but there was no button | There's a **Stop** button |
| Most Garmin data was saved but only shown as raw fields on the Data page, or not at all | Garmin topics show all of it, with labels and units |
| The Docker image would have left out the new field list, and the app would have quietly run without labels | It's copied, and the app won't start without it |
| While building Older Garmin data: reloading the page hid its **Stop** button, and changing the date left the old estimate's button on screen | Both are fixed and tested |
| Food and water was listed with no meals or water logged: Garmin's reply for each day had only its date and clocks | Topics count only days with something to show |
| Lists that only name the columns of Garmin's readings were shown as tables | They label the readings instead |
| Hourly SpO₂ readings weren't shown anywhere | Shown with their trend. Columns Garmin leaves empty are hidden |

### Garmin watch zones

Earlier workout charts always reclassified samples against the current profile.
A workout's original FIT can include the watch's own thresholds and time in each
zone, which can differ from its current profile. Synthetic FIT tests check that
workout-specific thresholds and times survive later profile changes, only a
single-session zone message is used, and Garmin summary times work without
inventing BPM limits. The paired-sample tests cover pauses, missing heart rate,
zero power and distance, and the limits of compact 15-second data. The API and
browser tests cover the workout and Sources views and labelled CSV export.
