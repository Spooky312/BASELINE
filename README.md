# Baseline

**A private health dashboard for your own Garmin and Apple Health data.**

Baseline answers three questions quickly — *how am I today, how am I
trending, how did that workout go* — and keeps every number traceable to the
reading it came from. It runs on your own computer in Docker. There are no
accounts, no cloud and no AI-generated summaries: just your readings, compared
with your own usual range, with the method shown wherever a number is worked out.

- [Getting started](#getting-started)
- [Using Baseline](#using-baseline)
- [On your phone](#on-your-phone)
- [Automatic sync](#automatic-sync)
- [Backups](#backups)
- [Troubleshooting](#troubleshooting)
- [How the numbers work](#how-the-numbers-work)
- [Privacy and security](#privacy-and-security)
- [Settings](#settings)
- [For developers](#for-developers)

---

## Getting started

### What you need

- A Mac, Linux or Windows (WSL) computer with
  [Docker Desktop](https://www.docker.com/products/docker-desktop/) — or
  Python 3.10+ if you'd rather not use Docker.
- A **Garmin** watch and account, for daily syncing (optional).
- An **iPhone** with Apple Health, for your history (optional).

Either source works on its own; together they're reconciled day by day.

### 1. Start the app

```bash
git clone <this repo> baseline && cd baseline
./start.sh
```

Open **<http://127.0.0.1:8765/>**. The first start builds the Docker image,
which takes a minute or two; after that it starts in seconds.

| Command | Does |
|---|---|
| `./start.sh` | Start (or restart) the app |
| `./start.sh --stop` | Stop it |
| `./start.sh --logs` | Follow what the server is doing |
| `./start.sh --rebuild` | Rebuild after updating the code or changing `.env` |
| `./start.sh --local` | Run with plain Python instead of Docker |

If Docker isn't running, `start.sh` says so and uses Python for that run.

### 2. Add your Garmin key

Create a key at
<https://connect.garmin.com/app/settings/personalApiToken>. It's shown only
once, so copy it straight away. Then pick one:

- **`.env` (recommended)** — `cp .env.example .env`, uncomment the
  `GARMIN_PERSONAL_API_KEY=` line, paste the key after `=` (no quotes), and run
  `./start.sh --rebuild`.
- **A file** — put only the key in
  `data/.config/garmin/connect-personal-api-key`. No restart needed.

If both are set, `.env` wins. The key is read by the server only and never
sent to the browser; `.env` and `data/` are never committed.

### 3. Sync

Press **Sync** (bottom right). The first sync fetches the last 30 days and can
take a few minutes. A notice tells you what came in. After that, Baseline
syncs by itself every morning ([Automatic sync](#automatic-sync)), and each
sync only fetches what's new.

### 4. Bring in your Apple Health history

1. On your iPhone: **Health** → your photo (top right) → **Export All Health
   Data**. This can take several minutes and makes `export.zip`.
2. Get the zip onto this computer (AirDrop works well).
3. Drag it onto **Sources → Apple Health**, or put it in the `data/` folder and
   press **Import** (it appears on Today and in Sources).

Years of data take a few minutes to import. Importing again later only adds
what's new — it never duplicates, and an older export never overwrites newer
data. Sources shows how old your Apple data is, so you know when to export again.

---

## Using Baseline

On a computer the pages are in the rail on the left; on a phone, in the bar at
the bottom. Everything visual can be tapped or clicked for detail, and every
control works from the keyboard. **Esc** closes sheets; **←** and **→** step
through days and weeks.

### Today

Your day at a glance.

- **Goals** — steps, active energy, exercise minutes and the like as dials,
  each with a strip of the last 7 days.
- **Body check** — each recovery reading (HRV, resting heart rate, sleep,
  respiration, VO₂ max…) placed against **your usual range**. Readings outside
  it are marked *higher* or *lower*, coloured green or red by whether that
  direction is good for you. A reading needs 7+ days in the last 30 before it
  gets a range.
- **Your latest workout** and **recent workouts**.
- **Hour by hour** opens today's [Day view](#day-view).
- **Customise** hides and reorders the cards.

### Trends

How things are moving.

- **Highlights** — your last 30 days against the 90 before them.
- **Training** — weekly volume as time, distance or **effort** (minutes in each
  heart-rate zone × the zone number, so a hard hour counts for more than an
  easy one), plus your sport mix.
- **Load and efficiency** — fitness, fatigue and form; running efficiency.
- **Every metric** — a tile for each, opening its own page.
- **Consistency** — a 53-week grid of the days you trained.
- **Last week** — a one-page recap of the week: each metric against your usual
  week (the median of the previous 8), workouts by sport, training load, sleep
  and anything that stood out, in plain sentences. Step back and forward with
  the arrows or **←** / **→**.
- **Customise** picks which metrics appear.

### Workouts

Every session, newest first, with a route sketch. Filter by sport and period.
Open one for:

- **Headline stats** — distance, pace, time and every secondary stat, with a
  medal when a run sets one of your top-3 best efforts.
- **Map** — shares one cursor with the charts: hover a chart, see the spot.
- **Splits** — per km, with grade-adjusted pace (GAP: what that km would have
  been on the flat), heart rate, cadence and power.
- **Best efforts** — 400 m to 50 K, ranked against all your runs. Tap one to
  see where on the route it happened.
- **Zones** — time in each heart-rate zone, from your Garmin Connect zones.
- **Analysis** — pace, heart rate, cadence, power, running dynamics and
  elevation, stacked, over distance or time.
- **Matched runs** — your pace in similar sessions over time, and how this one ranks.
- **All data** — which sensors recorded, every stored field, and downloads of
  the samples (CSV) and the whole record (JSON).

### Data

Every measurement either platform records (~180), searchable. The group cards
at the top — **Mobility**, **Nutrition**, **Hearing** — show a whole family
together: small charts of each measure, recent change, and what each one means.
Groups you have no data for are hidden.

Each **measurement page** has its history (1M / 3M / 1Y / All), statistics,
your usual range, and, where it applies:

- a **year calendar** and an **hour × weekday** heatmap;
- **sleep stages** night by night and a hypnogram (Apple Watch nights), and
  sleep timing with the Sleep Regularity Index;
- **weekly HRV** — the week's average and how much it varied;
- **methods in place** — HRV trend against your normal range, unusually high
  resting heart-rate days, weight trend, heart-rate recovery, reference lines;
- a **relationship explorer** — how this measure moves with another, the same
  or the next day, which says plainly when there are too few days and that
  association isn't cause.

### Day view

Any day hour by hour: steps per hour, the heart-rate band, workouts as spans,
the sleep either side, the day's totals, and Garmin's stress through the day. Open it
from **Today → Hour by hour**, or by tapping a day anywhere — a calendar
square, a bar, a night of sleep.

### Sources

The engine room.

- Garmin key status, the last syncs and their log, and the **API budget** used
  this hour.
- **Sync automatically every day** and its time.
- **Apple Health** — drop an export, import, and how old your Apple data is.
- **Backups** — the copies kept, **Back up now**, and the off-machine copy's status.
- **Display** — theme (system, light or dark), compact layout, and Customise
  for Today and Trends.

Preferences like theme and card order are kept per browser.

### Reading the numbers

- **Your usual range** is the mean ± one standard deviation of the 30 days
  before the latest reading. It describes you; it isn't a medical norm.
- **Every reading shows its date**; anything more than two days old is flagged.
- **Every number shows its source** — Garmin, Apple Watch, iPhone or another app.
- **Comparisons never mix devices.** Usual ranges, highlights, the usual week
  and the HRV and resting-HR methods compare a device only with itself, so a
  new device isn't mistaken for a change in you.
- **Methods are shown where they're used**, with their source paper, so you can
  check any inference yourself.

Baseline is not a medical device. Talk to a doctor about anything that worries you.

---

## On your phone

Baseline only listens on your computer. To use it on your phone — at home or
away — without putting it on the internet, use
[Tailscale](https://tailscale.com): a free private network between your own
devices. Only devices signed in to your Tailscale account can reach it.

**You need:** about 15 minutes, and the computer awake with Baseline running
whenever you want to use the phone.

### 1. Install Tailscale on both devices

1. **Computer** — download Tailscale from <https://tailscale.com/download> and
   sign in (with Google, Apple, Microsoft or GitHub). On a Mac, check the
   command line works: `tailscale version` in Terminal. If it isn't found,
   install it from the Tailscale menu-bar icon → **Settings**, or use the full
   path `/Applications/Tailscale.app/Contents/MacOS/Tailscale`.
2. **Phone** — install Tailscale from the App Store or Play Store, sign in with
   the **same account**, and switch it on.

### 2. Prepare your tailnet

In the admin console at <https://login.tailscale.com/admin>:

1. **Machines** → your computer → **⋯** → **Edit machine name** → something
   generic such as `baseline`. *(The HTTPS certificate in the next step is
   recorded in public certificate logs, so the machine and tailnet names
   become public. A default like "yourname-macbook" would publish your name.)*
2. **DNS** → check **MagicDNS** is on → **Enable HTTPS**.
3. **Machines** → your computer → **⋯** → **Disable key expiry**, so the
   connection doesn't lapse after 180 days.

### 3. Share Baseline with your devices

On the computer:

```bash
tailscale serve --bg 8765
```

```bash
tailscale serve status
```

The second command shows your address, like
`https://baseline.tail1234.ts.net`. Allow it by adding this line to `.env`
(with your address), then restart:

```bash
ALLOWED_ORIGINS=https://baseline.tail1234.ts.net
```

```bash
./start.sh --rebuild
```

### 4. Open it on the phone

Open the address in Safari, then **Share → Add to Home Screen** (Chrome on
Android: **⋮ → Add to Home screen**). It opens full-screen with its own icon.

Check that a workout map loads and that **Sync** works. Then switch Tailscale
off on the phone and reload: the page should not load. That's the protection
working.

### 5. Keep it reachable

- **Mac** — in System Settings (**Energy**, or **Battery → Options** on a
  laptop), turn on *prevent automatic sleeping when the display is off* while
  on power. Otherwise the phone can only reach Baseline while the Mac is awake.
- **Docker Desktop** → Settings → **Start Docker Desktop when you sign in**.
  The app itself restarts with Docker.
- **Tailscale** → Settings → **Launch at login**.

### Updating

Tailscale just forwards the phone to the app on your computer, so updating the
app there updates both. Make sure no sync or import is running, because a
restart would cut it off. Then, in this folder:

```bash
git switch main && git pull
```

```bash
./start.sh
```

Close and reopen Baseline on the phone.

### Security

- **Never use `tailscale funnel`** for Baseline — that publishes it to the
  whole internet. `tailscale funnel status` should show nothing.
- Anyone who can open the page can read your data and press Sync, so keep
  your Tailscale account to your own devices.
- Every request must name an allowed address (localhost, or what's in
  `ALLOWED_ORIGINS` / `ALLOWED_HOSTS`), which also stops a malicious website
  reaching the app through your browser (DNS rebinding). Anything that changes
  data also needs the page's token and an allowed origin.
- On the phone, maps use OpenStreetMap tiles. The nicer Stadia tiles only work
  on localhost without an account; anywhere else Stadia sends a "401" picture
  in place of the map, so the app never asks it there
  ([why, and how to check](docs/phone-map-401.md)).
- To stop sharing: `tailscale serve reset`, remove the `ALLOWED_ORIGINS` line
  and `./start.sh --rebuild`.

---

## Automatic sync

While the app is running it syncs Garmin once a day by itself — at 06:30 in
your time zone by default. **Sources → Sync automatically every day** changes
the time or turns it off.

- **Asleep at that time?** It catches up when the computer wakes, as soon as
  nothing has synced for 20 hours.
- **Synced by hand just before?** A sync in the 2 hours before the set time
  counts as that day's.
- **Failed?** It retries hourly, at most three times a day. After that it waits
  until the next day, but **Sync** still works.

It works exactly like the Sync button: the same rate limits, only what's new,
and a backup first. The container restarts with Docker
(`restart: unless-stopped`), so the schedule survives reboots. `AUTO_SYNC=0`
in `.env` turns the scheduler off completely.

---

## Backups

A consistent copy of the database is saved to `data/backups/` before every
Apple Health import and before the first sync of the day — or whenever you
press **Sources → Back up now**. The newest 10 automatic copies (`auto-*.db`)
are kept (`BASELINE_BACKUPS_KEEP` changes that). Files you put in the folder
yourself are never removed.

### Off-machine copies

Backups on the same disk don't survive a dead disk or a lost laptop. Set
`BACKUP_MIRROR` in `.env` to a folder somewhere safer and every backup is also
copied there, checked and rotated:

```bash
# iCloud Drive (create the folder first)
BACKUP_MIRROR="/Users/you/Library/Mobile Documents/com~apple~CloudDocs/Baseline backups"
# or an external disk
BACKUP_MIRROR="/Volumes/Backup disk/Baseline"
```

Then `./start.sh --rebuild`. **Sources → Backups** shows the last copy or what
went wrong. If the folder is missing (disk unplugged) the local backup is still
made and the problem is shown. With Docker, keep the disk plugged in when the
app starts — Docker creates an empty folder at a missing path.

### Restoring

Stop the app, then:

```bash
python3 backup.py --list --db data/garmin.db
```

```bash
python3 backup.py --restore auto-20261128-090000-sync.db --db data/garmin.db
```

```bash
./start.sh
```

The database being replaced is copied first, so a restore can itself be
undone. `--restore` also finds copies that only exist in the off-machine folder.

---

## Troubleshooting

**The status says "No Garmin key".** The key isn't set, or `.env` was changed
without `./start.sh --rebuild`. See [Add your Garmin key](#2-add-your-garmin-key).

**Sync shows a countdown.** There's a 60-second pause between syncs to stay
inside Garmin's limits. If Garmin itself says "too many requests", Baseline
slows down and retries; **Sources** shows the budget used this hour.

**Sync finished with errors.** **Sources** lists every request and its
outcome. Data that failed is fetched again next time automatically.

**Blood oxygen is empty.** Your watch's Pulse Ox is probably off. Turn it on
for sleep (or all day) in Garmin Connect → your device → health settings, then
sync after a night.

**I changed my heart-rate zones.** Press **Sync**. Baseline works out zones
when you open a run, so every run — old ones too — and the effort numbers on
Trends follow your new zones. Garmin Connect's own zone chart may still show
the zones the watch had during the run, so update the watch too.

**A reading moved to "History only" under Body check.** It comes only from
Apple Health and hasn't had a new reading for a few days — for example because
the device that measures it has stopped sending readings (only an Apple Watch
measures walking heart rate). Its history stays on its own page; export again to
bring it back.

**A reading says "learning" after changing device.** Devices measure readings
like HRV differently (Apple's is SDNN, Garmin's overnight RMSSD, roughly
double), so your usual range is built only from the device that took the
latest reading. It needs 7 days from that device. For the same reason Trends
highlights, the week recap's "usual week", the HRV normal range and the
resting-heart-rate flags only compare readings from one device, so highlights
come back once the new device has about 40 days of history.

**Apple data stops at an old date.** Apple data only arrives when you export
it. Export again and import; only new data is added.

**A sleep shows on the wrong night.** Sleep is filed under the morning you
woke up (the "night" runs 18:00 to 18:00). Exports imported before this rule
was added are fixed by importing again (**Sources → Re-import**).

**The phone says "This address isn't allowed".** Its address isn't in
`ALLOWED_ORIGINS`, or the app wasn't rebuilt after adding it. See
[On your phone](#3-share-baseline-with-your-devices).

**The phone's map shows "401 Error".** It's running an older version. See
[The phone map showed "401 Error"](docs/phone-map-401.md#if-it-comes-back).

**A sync says "Lost the connection to Garmin".** It had already tried three
times. What arrived is saved. Sync again once you're back online, and it
carries on from there.

**The phone can't load the page at all.** Check Tailscale is on (phone and
computer), the computer is awake, and Baseline is running. `tailscale serve
status` on the computer should list port 8765.

**Docker isn't running.** Start Docker Desktop, or run `./start.sh --local`.

**Something looks wrong after an import.** Restore the backup taken just
before it ([Restoring](#restoring)).

**Start completely fresh.** Stop the app, move `data/garmin.db` and `data/csv`
aside, start again, then **Import** and **Sync**.

---

## How the numbers work

### Where the data comes from

**Garmin** — all 28 endpoints of Garmin's Personal API: daily summaries,
steps, stress, Body Battery, sleep, HRV, heart rate, SpO₂, respiration, VO₂
max, fitness age, hydration, weight (every entry), weight goals, food logs,
wellness summaries, women's health, profile, heart-rate zones, activity types,
your activities with full detail and structured workouts, and each activity's
FIT file for the route. Each request respects the window Garmin documents for
that endpoint.

**Apple Health** — every record type in the export. Counters (steps, distance,
energy, nutrition) are summed per day; readings (heart rate, walking speed,
audio level…) keep the day's average plus its low and high. Also sleep stages,
activity goals, workout statistics and each workout's GPX route.

### Keeping them honest

- **Overlapping Apple devices are counted once.** Carrying an iPhone while
  wearing a Watch logs most walks twice in the raw export. Like Apple Health,
  each moment counts once, preferring Watch, then iPhone, then other apps.
- **Garmin and Apple are reconciled per day** across every field measuring the
  same thing. Counters take the larger reading (a partial day is an
  undercount); point-in-time readings prefer the Garmin watch.
- **Daily heart rate is time-weighted**, so dense workout sampling doesn't
  inflate the day's average.
- **Average pace is total time ÷ distance**, not a mean of pace samples.
- **Workout duration is the watch's stated duration**, not end − start (a
  session left open would otherwise count for days).
- **Duplicate recordings are collapsed, not deleted** — the same session from
  the watch and another app counts once; `activities.duplicate_of` keeps the link.
- **A route is only attached if it overlaps the workout in time**, and routes
  that don't represent the workout (indoor GPS drift, partial tracks) are labelled.
- **Grade-adjusted pace** uses the Minetti et al. (2002) energy-cost curve on
  elevation smoothed over 100 m, so GPS altitude jitter doesn't read as hills.
- **Cadence on Apple Watch** comes from the watch's own step samples, counted
  over a rolling 30 s window; power and running dynamics are used when
  recorded and marked "not recorded" when not.
- **Units are normalised** (miles → m, lb → kg, °F → °C, fractions → %).

### Methods used

Fitness, fatigue and form (Banister); training effort (Edwards' TRIMP); HRV
7-day trend against your normal range and weekly HRV variation (Plews, AIS);
unusually high resting heart-rate days (Mishra 2020); weight trend
(exponential smoothing); running efficiency and aerobic decoupling (Friel);
Sleep Regularity Index; headphone sound dose against the WHO allowance
(80 dB for 40 h a week); relationships by Spearman correlation. Each is
explained on the page that uses it.

### No duplicates, and old data never overwrites new

Every stored value carries `observed_at` — when its source produced it. A write
only lands if it is at least as new as what's stored. So importing an older
Apple export fills gaps but changes nothing newer; re-syncing adds no rows;
an empty field in a newer record never wipes a stored value; and a "no GPS"
placeholder never replaces a real route.

### Staying inside Garmin's limits

Garmin doesn't publish its limits, so requests are paced before it objects:

- a **token bucket** — `GARMIN_RATE_BURST` (10) back-to-back, then
  `GARMIN_RATE_PER_MINUTE` (90);
- an **hourly cap** — `GARMIN_RATE_PER_HOUR` (1,500), shared across runs;
- on a **429**, growing waits, and the rate halves for ten minutes;
- **only what's new** — each sync starts from the newest day each data set was
  fetched (that day again, since it was still in progress) through today in
  your time zone, up to 30 days. Synced this morning → just today; synced
  yesterday → yesterday and today. `SYNC_OVERLAP_DAYS` (0) re-checks extra days;
- a **cooldown** on the Sync button — `SYNC_COOLDOWN_SECONDS` (60).

### Design

The layout follows what people praise and complain about in the big
platforms: no opaque scores or generated summaries, a compact home you can
rearrange, trends that are always visible, maps and splits that are never
removed, and one obvious primary action (Sync). The interface is teal and
orange; charts use four colours (red, green, blue, light blue) in light and
dark variants. Type is Space Grotesk and Inter. It follows your system's
light/dark and reduced-motion settings.

---

## Privacy and security

Your data stays in `data/garmin.db` on your computer. What leaves it:

- requests to **Garmin's API**, with your key;
- **map tiles** from Stadia Maps (or OpenStreetMap) while you view a route —
  like any web map, they see your IP address and the area viewed;
- the page's **fonts and libraries** from public CDNs (jsDelivr, cdnjs, unpkg).

The server listens on 127.0.0.1 only. Requests must name an allowed address,
and anything that changes data needs a per-start token and an allowed origin.

If you share screenshots, remember route maps show where you run.

---

## Settings

Set these in `.env`, then `./start.sh --rebuild`.

| Setting | Default | What it does |
|---|---|---|
| `GARMIN_PERSONAL_API_KEY` | — | Your Garmin key |
| `AUTO_SYNC` | `1` | `0` turns the daily sync off completely |
| `AUTO_SYNC_POLL_SECONDS` | `60` | How often the scheduler checks the clock |
| `SYNC_OVERLAP_DAYS` | `0` | Extra days re-fetched before where the last sync left off |
| `SYNC_COOLDOWN_SECONDS` | `60` | Pause between syncs |
| `GARMIN_RATE_PER_MINUTE` | `90` | Request pace |
| `GARMIN_RATE_PER_HOUR` | `1500` | Hourly request cap |
| `GARMIN_RATE_BURST` | `10` | Requests allowed back-to-back |
| `BACKUP_MIRROR` | — | Folder for off-machine backup copies |
| `BASELINE_BACKUPS_KEEP` | `10` | Automatic backups kept |
| `BASELINE_MAX_UPLOAD` | 4 GB | Largest Apple export accepted |
| `ALLOWED_ORIGINS` | — | Extra addresses allowed to use the app, e.g. your Tailscale address |
| `ALLOWED_HOSTS` | — | Extra host names allowed to read it |
| `PORT` | `8765` | Port |
| `HOST` | `127.0.0.1` | Listen address (the container uses 0.0.0.0 but publishes to loopback only) |
| `GARMIN_DB`, `GARMIN_CSV_DIR`, `GARMIN_KEY_FILE` | `data/…` | File locations |
| `NO_BROWSER` | — | `1` stops `--local` opening a browser |

---

## For developers

### Files

| File | Purpose |
|---|---|
| `start.sh` | The one command |
| `Dockerfile`, `compose.yaml` | Container; data mounted from `./data` |
| `server.py` | Web server, reconciliation, baselines, scheduler, all API endpoints |
| `pull.py` | Garmin puller (all endpoints, routes, rate limiter) |
| `import_apple_health.py` | Apple Health importer |
| `routes.py` | GPX/FIT parsing, splits, elevation, route geometry |
| `autosync.py` | When the daily sync should run |
| `backup.py` | Rotating database copies, mirror, list and restore |
| `web/` | `index.html` (design tokens and styles), `lib.js` (charts, dials, maps), `views.js`, `pages.js`, `app.js` |
| `selftest.py` | Offline checks |
| `tests/` | Synthetic-data generator; unit, integration, API, browser, map and regression tests |
| `docs/` | Testing guide, and how the phone map was fixed |

### Database (`data/garmin.db`, SQLite)

| Table | Holds |
|---|---|
| `raw_json` | Every payload exactly as received |
| `daily_metrics` | One row per source, day and field, with `observed_at` |
| `hourly_metrics`, `sleep_intervals` | Intraday readings and sleep segments |
| `field_info` | Label, unit and kind for each Apple field |
| `activities` | Workouts, with `source`, `source_name`, `duplicate_of` |
| `routes` | Per-workout track, splits, chart series |
| `fetch_log` | Outcome of every request |
| `rate_limit` | The shared request budget |

### Checks

[docs/testing.md](docs/testing.md) explains every kind of test, how to run
them and where to add new ones. Real data is never used. After its one-time
setup, this quick check takes about a second:

```bash
.venv/bin/python -m unittest discover -s tests/unit && node --test tests/unit/lib.test.mjs
```

GitHub Actions (`.github/workflows/ci.yml`) runs on every push, pull request
and weekly; Dependabot proposes dependency updates monthly.

| Job | Checks |
|---|---|
| Privacy | no databases, exports, keys or private notes committed; no credential-looking strings |
| Lint | `ruff` for real bugs, Python compiles, every `web/*.js` parses, `start.sh` parses; web unit tests in Node |
| Tests | unit tests, integration tests, `selftest.py` and the API suite on Python 3.12, 3.13 and 3.15 (the Docker image) |
| Coverage | at least 90% of the Python code, counting branches. The report is on the run's summary page |
| Browser | every page on desktop and phone, light and dark: no script or console errors, no sideways scroll; key interactions; reduced motion. Failure screenshots are uploaded |
| Browser: maps | the phone's address never asks Stadia for tiles; localhost still uses it; OpenStreetMap takes over if Stadia is down. Uses stand-in tile servers |
| Browser: regressions | one test per page bug fixed before, and only files in `web/` are served |
| Docker | the image builds, imports synthetic data, passes its health check and serves the API |

---

## Reference

- [Garmin Personal API](https://developer.garmin.com/gc-developer-program/personal/personal-api) · [OpenAPI docs](https://developer.garmin.com/gc-developer-program/personal/swagger-docs/) · [official Python SDK](https://github.com/garmin/connect-personal-api-python)
- [Tailscale serve](https://tailscale.com/kb/1312/serve) · [HTTPS certificates](https://tailscale.com/kb/1153/enabling-https)
- Map tiles © [Stadia Maps](https://stadiamaps.com/), © [OpenMapTiles](https://openmaptiles.org/), © [OpenStreetMap](https://www.openstreetmap.org/copyright) contributors

Not affiliated with Garmin, Apple or Tailscale.

## Licence

Proprietary — all rights reserved. See [LICENSE](LICENSE). Not a medical device.
