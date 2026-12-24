# Baseline

**A private health dashboard for Apple Watch, Garmin, or both.**

Baseline answers three questions quickly — *how am I today, how am I
trending, how did that workout go* — and keeps every number traceable to the
reading it came from. Baseline runs on your computer and stores imported data
locally. It compares readings with your own usual range and shows the methods
behind its calculations.

- [Getting started](#getting-started)
- [Using Baseline](#using-baseline)
- [Running Trends](docs/running-trends.md)
- [Recovery](docs/recovery.md)
- [Metric explanations](docs/metric-explanations.md)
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
  Python 3.12 or later for a local Python installation.

Choose the setup that matches the devices you use. Start the app first, then
follow the steps for your source.

| Setup | What to do |
| --- | --- |
| **Apple Watch only** | [Import an Apple Health export](#4-bring-in-your-apple-health-history) from the iPhone paired with your watch. The same import works for data recorded by your iPhone. |
| **Garmin only** | Sync your watch to Garmin Connect, [add your Personal API key](#2-add-your-garmin-key), then [sync from Baseline](#3-sync). |
| **Apple Watch and Garmin** | Configure Garmin sync and import Apple Health into the same dashboard. Baseline reconciles overlapping daily readings and links duplicate workouts it identifies. |

Available metrics depend on what your devices record and what each source
supplies. Garmin Body Battery and synced Garmin zone profiles need the
corresponding Garmin records. Apple Watch sleep timelines need sleep stages in
the Apple Health export.

### 1. Start the app

```bash
git clone https://github.com/Spooky312/BASELINE.git baseline && cd baseline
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

This step and the next apply to Garmin Connect. For Apple Health alone, go to
[step 4](#4-bring-in-your-apple-health-history).

Create a key at
<https://connect.garmin.com/app/settings/personalApiToken>. It's shown only
once, so copy it straight away. [Garmin Personal API instructions](https://developer.garmin.com/gc-developer-program/personal/personal-api/)

Save the key using either of these options.

- **`.env` (recommended)** — `cp .env.example .env`, uncomment the
  `GARMIN_PERSONAL_API_KEY=` line, paste the key after `=` (no quotes), and run
  `./start.sh --rebuild`.
- **A file** — put only the key in
  `data/.config/garmin/connect-personal-api-key`. No restart needed.

If both are set, `.env` wins. The key is read by the server only and never
sent to the browser; `.env` and `data/` are never committed.

### 3. Sync

Press **Sync** (bottom right). The first Garmin sync fetches up to 30 days and
can take a few minutes. A notice tells you what came in. With [Automatic sync](#automatic-sync)
enabled, Baseline fetches new Garmin data daily and checks recent days again.
For anything older, see
[Older Garmin data](#older-garmin-data).

### 4. Bring in your Apple Health history

1. On your iPhone: **Health** → your photo (top right) → **Export All Health
   Data**. This can take several minutes and makes `export.zip`.
   [Apple Health export instructions](https://support.apple.com/guide/iphone/share-health-and-fitness-data-iph5ede58c3d/ios)
2. Get the zip onto this computer (AirDrop works well).
3. Drag it onto **Sources → Apple Health**, or put it in the `data/` folder and
   press **Import** (it appears on Today and in Sources).

Years of data can take a few minutes to import. Repeat the export and import to
refresh Apple Health data. Baseline deduplicates imported records and preserves
newer data when you import an older export. Sources shows the most recent
imported day.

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
  it are marked *higher* or *lower* where applicable. A range needs at least
  seven readings in the preceding 30 days.
- **Your latest workout** and **recent workouts**.
- **Hour by hour** opens today's [Day view](#day-view).
- **Customise** hides and reorders the cards.

### Trends

How things are moving, with a page for each sport you do:
**Overview · Running · Cycling · Swimming · Other · Health**. A sport's page
appears after its first workout. Walking, strength and everything else are
under **Other**.

Each sport has the same sections. Empty ones are hidden, and **Advanced**
starts closed.

| Section | The question it answers | Examples |
|---|---|---|
| **Overview** | How much am I doing? | Distance, time, pace or speed, climb |
| **Performance** | How fast or strong am I? | Race times, best power, critical swim speed |
| **Training load** | How hard has my training been? | Load, effort, time in heart-rate zones, long runs |
| **Technique** | How am I moving? | Cadence, stroke rate. There are no targets |
| **Advanced** | More detailed or experimental numbers | Decoupling, SWOLF, ACWR, experimental critical speed |

- **Every metric works the same way:** a plain sentence, its latest value, and
  its own graph. **How this works** gives the method, its limits and who it was
  studied on, and says which limits are the app's own choice.
- **There are no skill levels.** What you see depends on what you've recorded.
  Metrics you've never recorded data for, such as power without a power meter,
  are hidden. Otherwise they say what's missing. Missing data is never shown as 0.
- **Estimates say how reliable they are:** *Not enough data*, *Rough* or
  *More reliable*, with the reason. To improve one, open a workout and mark it
  as a **race**, **all-out effort** or **test**. For runs, you can add the
  official distance and time. Marathon estimates are always rough.
- **Training load** shows each sport's share. Pick a day to see how each workout
  was counted. Sessions that were probably left running are left out, with the
  reason and a **Count it** button. Being long is never enough on its own.
- **ACWR always shows a warning next to it.** It isn't an injury predictor,
  and you shouldn't use it to decide whether it's safe to train.
- **Health** has the things that describe your whole day or body, such as sleep,
  HRV and steps, so they're never split by sport. **Highlights** compare your
  last 30 days with the 90 before. **Customise** picks which metrics appear.
- **Last week** is a one-page recap: each metric against your usual week (the
  median of the previous 8), workouts by sport, training load, sleep and
  anything that stood out. Step through weeks with the arrows or **←** / **→**.

**Picking a point on a graph:** drag, tap, or use the previous and next buttons or
the arrow keys. It stays picked, and its value is shown above the graph. Tap it
again, press **×** or **Esc** to clear it. Lines break at long gaps and when the
device changes.

#### Plan your running week

Open **Trends → Running** after your first sync or import.

1. In **Overview**, open **Week structure**. Pick a week to see run days,
   session count, running time, indoor and outdoor distances, and the longest
   outdoor run's share of the week. Use the previous week's column to compare
   totals, and look for **so far** on the current week.
2. In **Training load**, open **Intensity mix**. Choose **Time** or
   **Estimated distance** and check how many runs contributed. Choose
   **Save current zones** to use one set of BPM boundaries across the series.
   If Garmin changes the current boundaries, choose **Use updated zones** when
   you want to apply those boundaries to all weeks.
3. To take these calculations with you, download the CSV from
   **Sources → Export data**. [Running Trends guide](docs/running-trends.md)

### Recovery

Open **Recovery** in the main navigation.

1. Enter the hours shown on your Garmin watch under **Watch recovery hours**
   and select **Save timer**. The countdown shows how long is left on that
   watch estimate. It shows **Timer ended** at zero.
2. Set a **Weekly intensity goal**. Progress counts Garmin moderate minutes
   once and vigorous minutes twice, from Monday through today. Check how
   many days supplied both values.
3. Check today's logged fluids and your latest weight, sleep, heart-rate
   variability, resting heart rate, Body Battery and stress. Open any **About**
   box for its source, interpretation and limitations.
4. Under **Age and height references**, provide optional local settings to
   see age-based sleep guidance and adult BMI screening context. Your usual
   heart-rate ranges come from your own recent readings.

The countdown uses a manually entered Garmin watch estimate. The weekly
intensity tally uses Garmin's recorded intensity minutes. Apple Health can
supply sleep, weight, heart-rate readings and logged water when present in the
export. [Recovery guide](docs/recovery.md)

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
- **Zones** — the watch's recorded heart-rate zones and times when its FIT file
  includes them. Garmin Connect workout times are shown when only the summary is
  available. Otherwise Baseline calculates time from samples using the current
  sport profile, general profile, or 50–90 % of maximum heart rate. Where samples
  can be paired to the displayed zones, this tab also shows distance, pace or
  speed, heart rate, and available elevation, power, cadence and running
  dynamics. The extra figures are labelled **Cross-engineered**.
- **Was this all-out?** — mark a run, ride or swim as a race, all-out effort or
  test. Estimates become more reliable when they can use it.
- **Analysis** — pace, heart rate, cadence, power, running dynamics and
  elevation, stacked, over distance or time.
- **Matched runs** — your pace in similar sessions over time, and how this one ranks.
- **All data** — which sensors recorded, every stored field, and downloads of
  the samples (CSV) and the whole record (JSON).

### Data

Search the measurements imported from Apple Health and received from Garmin.
The **Mobility**, **Nutrition** and **Hearing** groups show charts of each
measure, recent change and what each one means. Groups appear when there is
data for them.

**Garmin topics** show everything Garmin sends, by topic:
- Sleep
- Heart and HRV
- Stress and Body Battery
- Breathing and blood oxygen
- Daily activity
- Fitness
- Body
- Food and water
- Cycle
- Garmin's daily summary
- Garmin's workout scores
- Garmin settings

Each topic has:
- a card and trend for every number Garmin sends, with the most useful first;
- Garmin's statuses, such as your sleep score rating or HRV status, and how
  often each came up in the last 30 days;
- each list on its latest day, such as Body Battery events, naps and meals;
- readings such as hourly SpO₂, as a table of the latest day and a trend of
  each day's average. Readings kept only as a count on some days, such as
  heart rate every two minutes, are left out here, because an average of the
  other days would come from part-days. They're on each day's page;
- settings, such as your heart-rate zones.

A topic is listed only on days Garmin sent something to show. Garmin sends a
reply for every day, even when nothing was logged.

Sleep score, Body Battery, stress, training effect and fitness age are Garmin's
own calculations, shown as Garmin gives them. Labels and units come from Garmin's
API documentation. Values whose units Garmin doesn't state are shown without one.
Notes you wrote, names and image links aren't shown.

Each Garmin workout also shows Garmin's own figures, splits, strength sets and
the steps of any structured workout.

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
- **Export data → Download CSV** — download your full saved Garmin and Apple
  Health history in one file for analysis in another app or chat. See [Exporting
  your data](#exporting-your-data).
- **Training** — kilometres or miles, and your maximum heart rate for each
  sport. Leave it empty if you're not sure: it's never guessed from your age.
  Pool swims always use the pool's own units. **Garmin heart-rate zones** shows
  each profile Garmin Connect returned, including the current BPM floors and
  the calculation method when provided.
- **Older Garmin data** — gets data from before the last 30 days. See
  [Older Garmin data](#older-garmin-data).
- **Older workouts** — updates workouts saved before newer features. It asks
  before downloading from Garmin, makes a backup first, and does up to 40 at a time.
- **Backups** — the copies kept, **Back up now**, and the off-machine copy's status.
- **Display** — theme (system, light or dark), compact layout, and Customise
  for Today and Trends.
- **Stop** — beside the sync log while a Garmin job is running. Everything
  fetched so far is saved.

Preferences like theme and card order are kept per browser.

### Exporting your data

Open **Sources → Export data → Download CSV**. The file is named
`baseline-export-YYYY-MM-DD.csv` and includes all history available on your
computer. Its `record_type` column identifies daily and hourly readings,
sleep intervals and summaries, workouts (including linked duplicate records),
GPS tracks, splits, sensor analysis, Garmin's saved replies, field definitions,
training settings and workout notes. Calculated health trends, sport metrics,
and training load are included with their sources and methods.

The `date`, `source`, `dataset`, `activity_id`, `field`, `label`, `value` and `unit`
columns help with filtering and analysis. Nested readings and complete records
are preserved as JSON in the `details_json` column. Blank values are missing;
zeroes are real values. The `daily_trend` rows are the reconciled daily numbers
shown by Baseline. Use these for daily totals rather than adding up overlapping
source readings. Workouts with a `duplicate_of` link are copies of another
recording. `workout_measurement` rows give common workout statistics as numeric
values. Training metrics include their aggregation period. `workout_zone` rows
preserve Garmin's reported times. The `cross_engineered` rows in the
`heart_rate_zone` dataset identify Baseline's zone calculations, with the zone,
source, bounds when known, duplicate link, and matched sample times in `details_json`.
Filter the same record type to `running_week_structure` or `running_intensity_mix`
for weekly running calculations, including the zone reference and sample coverage.
Recovery's weekly intensity, timer, normalised fluid log and optional BMI
screening context are also included under `cross_engineered`.
The training metric inventory explains the calculations and their limits.
[Training metric inventory](docs/training-metric-inventory.md)

The download is generated from the locally synced database. It does not contact
Garmin again or upload anything. The CSV can contain private health information,
workout locations and personal profile information. It is excluded from Git by
filename, along with backups and private notes. A repository privacy check also
rejects these file types and private paths if added to Git. Keep saved copies
private.

### Reading the numbers

- Open **About** beside a metric, or **Metric explanations** below a chart or
  table, to see what the value measures, what higher and lower mean, and the
  applicable reference and sources. [Metric explanations](docs/metric-explanations.md)
- **Your usual range** is the mean ± one standard deviation of the 30 days
  before the latest reading. It describes you; it isn't a medical norm.
- **Metric details show when readings were taken and where they came from.**
  The latest reading is marked stale when it is more than two days old.
- **Source matters for comparisons.** Usual ranges for HRV and resting heart
  rate use the source of the latest reading. Highlights and the usual week
  compare like sources where the metric requires it. Daily counters such as
  steps use reconciled readings, and weight can use either source.
- **Methods are shown where they're used**, with their sources where there are
  any, who they were studied on and their limits.
- **A value that's still changing says "so far".** Today's steps aren't compared
  with whole days, and this week is compared with the same days last week.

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

Updating the app on your computer also updates what you see on your phone.
Wait for active syncs and imports to finish and use **Sources → Back up now**
before restarting. Then run these commands from the repository folder.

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

It works exactly like the Sync button: the same rate limits, the same days
and a backup first. The container restarts with Docker
(`restart: unless-stopped`), so the schedule survives reboots. `AUTO_SYNC=0`
in `.env` turns the scheduler off completely.

### Late data and failed requests

A watch can upload days late, and you can add food or weight to a past day. So
the first full sync each day also checks the 14 days before where the last one
left off. Later syncs that day skip this. Anything added after that isn't picked
up unless you raise `SYNC_OVERLAP_DAYS`, which changes the 14 for syncs and
older data. A sync still never goes back more than 30 days.

Requests that failed are tried again by later syncs, until they've failed on
seven different days. A workout's file, details and structured workout are each
tried again separately.

### Older Garmin data

A sync covers up to the last 30 days. For anything before that, or if you
haven't synced for over 30 days, use **Sources → Older Garmin data**. Choose how
far back to go, check the estimate, and confirm.

- It gets the newest data first, then any missing workout files and details.
- A year of daily data is about **3,500 requests, or a little over two hours**.
  Workout downloads take extra time.
- It makes a backup first. If the backup fails, nothing is downloaded.
- **Stop** it whenever you like. Starting it again carries on from there.
- Syncs, including the daily one, wait until it's finished or stopped. It uses
  up to 80 % of the hourly limit, so there's room for a sync afterwards.
- If ten requests in a row fail, it stops. Try again later.
- It also checks days again if they were fetched less than 14 days afterwards,
  because data could still have arrived late. Versions before this one often
  stopped checking a day too soon.
- Where Garmin and Apple both have a day, the usual rules decide which is used
  ([Keeping them honest](#keeping-them-honest)), so some older numbers may
  change from Apple's to Garmin's.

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

**The status says "No Garmin key".** This is expected for an Apple Health-only
setup. If you want Garmin sync, see [Add your Garmin key](#2-add-your-garmin-key)
and run `./start.sh --rebuild` after changing `.env` for Docker.

**Sync shows a countdown.** There's a 60-second pause between syncs to stay
inside Garmin's limits. If Garmin itself says "too many requests", Baseline
slows down and retries; **Sources** shows the budget used this hour.

**Sync finished with errors.** **Sources** lists every request and its
outcome. Data that failed is fetched again next time automatically.

**Blood oxygen is empty.** Your watch's Pulse Ox is probably off. Turn it on
for sleep (or all day) in Garmin Connect → your device → health settings, then
sync after a night.

**I changed my heart-rate zones.** Sync the watch with Garmin Connect, then
press **Sync** in Baseline. Check the profiles under **Sources → Training**.
Garmin may adjust thresholds as your maximum, resting or lactate-threshold
heart rate changes, depending on your chosen method. Workouts with saved watch
zones keep the thresholds and times from that recording. Running's
**Intensity mix** uses your saved reference when you have one. Use **Use updated
zones** to apply the latest thresholds to the series. Effort and load use a
percentage-of-maximum method. A change to the selected maximum heart rate can
affect past load.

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

**Training load looks too high or too low.** Pick a day on the load graph to
see each workout's part. If a session was left running, choose **Leave it out**,
and if one was wrongly left out, choose **Count it**. Check your maximum heart
rate in **Sources → Training**, too: changing it recalculates past load. In the
first 84 days with heart rate, load is marked **still building**.

**A metric says "Not enough data".** It also says what's missing. Older runs and
pool swims may need updating in **Sources → Older workouts**.

**A race time or swim estimate looks slow.** It may be based on a workout that
wasn't all-out. Mark a race or all-out effort on its workout page.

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

**Some Garmin days are missing.** First check they're in the Garmin Connect
app. If they aren't, sync your watch. Then:

- **From the last 30 days:** sync again, which also retries failed requests.
- **From before that:** use [Older Garmin data](#older-garmin-data).
- **Uploaded more than two weeks late:** those days already count as finished. Set
  `SYNC_OVERLAP_DAYS` to more than the number of days they were late, run
  `./start.sh --rebuild`, then do one of the above. You can remove it afterwards.

**Older Garmin data says it's waiting.** It's reached its hourly limit, and
carries on by itself when the hour is up. You can also stop it and carry on later.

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

**Garmin** — Baseline uses the Garmin Personal API to sync daily summaries,
steps, stress, Body Battery, sleep, HRV, heart rate, SpO₂, respiration, VO₂
max, fitness age, hydration, weight (every entry), weight goals, food logs,
wellness summaries, women's health with cycle analysis, profile, heart-rate
zones, activity types, and your activities. Each activity includes its details,
any structured workout, and its file (FIT, TCX or GPX). Legs of multisport
workouts are included. Each request stays within the limits Garmin documents.

Optional settings keep their defaults, except for three that would leave data
out: all weight entries, multisport legs and cycle analysis are turned on.
Body Battery's extra highs and lows for parts of the day aren't asked for, but
the readings Garmin sends are kept. Available weight goals appear in the
**Body** topic under **Data**.

**Apple Health** — Baseline imports supported records from the export, including
Apple Watch and iPhone measurements. Counters (steps, distance,
energy, nutrition) are summed per day; readings (heart rate, walking speed,
audio level…) keep the day's average plus its low and high. Also sleep stages,
activity goals, workout statistics and GPX routes where the export contains them.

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

### Sports

- **Each workout belongs to one sport**, so each sport's load adds up to the total. A
  multisport workout counts as its parts, or under Other if only the whole
  recording was synced.
- **Effort** is minutes in each heart-rate zone (50, 60, 70, 80 and 90 % of your
  maximum) × the zone number. It doesn't use your Garmin zones, but it does use
  Garmin's maximum heart rate if you haven't set your own. When workouts
  overlap, each minute counts once.
- **Load** is a 42-day (long-term) and 7-day (short-term) average. **Balance** is
  yesterday's long-term load minus yesterday's short-term load. Other apps call
  them fitness, fatigue and form.
- **Workouts without GPS keep their other data**, such as heart rate, power and
  pool lengths. They never get a made-up map.
- **Only fair comparisons.** Power uses one power meter at a time. Pool lengths,
  strokes and open water are separate, and so are handcycles and recumbents.
  E-bikes count towards totals, but not speed or power records. Indoor
  distance is separate from outdoor, and sports' distances are never added together.

> **Still being tested:** cycling, swimming and multisport have only been tested
> with made-up files so far, not real recordings. So have TCX files and multisport
> legs. If Garmin sends the whole race's file for a leg, only that leg's heart rate
> is used, so it has no map or power. Apple swim lengths and strokes aren't read yet.

### Methods used

Every training metric explains its method under **How this works**. In short:
effort (Edwards); load, a simplified model based on Banister's; race times (Riegel,
tested by Vickers & Vertosick 2016); hill adjustment (Minetti 2002); long runs and
ACWR (Schuster Brandt Frandsen 2025, Impellizzeri 2020); experimental critical
speed (Smyth & Muniz-Pumares 2020); 95 % of 20-minute power; and critical swim
speed from 200, 400 and 800.

**Left out on purpose:** injury-risk scores, "safe" ACWR ranges, a 180 cadence
target, readiness scores and 80/20 targets. The evidence doesn't support them, no
single target suits everyone, or it isn't clear what the score means. Critical
power isn't included either, because we couldn't check its full method.

For health data: the HRV 7-day trend and weekly variation (Plews; AIS), with a
normal range that's this app's own choice; unusually high resting heart rate
(this app's own rule, inspired by Mishra 2020); weight trend (exponential
smoothing); Sleep Regularity Index; headphone sound dose against the WHO
allowance (80 dB for 40 h a week); and relationships by Spearman correlation,
with their likely range.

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
- **only the days needed** — a sync starts from the newest day each data set was
  fetched, and goes up to today in your time zone. That newest day is fetched
  again, because it wasn't over yet. Once a day, the 14 days before it are too
  ([why](#late-data-and-failed-requests)). It never goes back more than 30 days;
- **a limited number of retries** — up to 100 earlier failures in each sync, and
  two in a row leave that data set for the next one;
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

Garmin API results and Apple Health imports are stored in your own SQLite
database. Docker uses `data/garmin.db` on your computer. A local Python run uses
`garmin.db` unless you set `GARMIN_DB`. Garmin's original files are kept in
`data/fit/` (with `--local`, in `fit/`), so future improvements
don't need to download them again. They can include where you were, so Git and
Docker ignore them, and the app never serves them. **Backups don't include these
files**, but they do include the results.

What leaves your computer:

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
| `SYNC_OVERLAP_DAYS` | `14` | Days before the last sync that are checked again once a day for late data. `0` turns this off |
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

### Repository layout

| Path | Purpose |
| --- | --- |
| [`baseline/dashboard/`](baseline/dashboard/) | HTTP routes, JSON and CSV views, daily scheduling, Garmin field labels and the `SyncJob` worker |
| [`baseline/ingest/`](baseline/ingest/) | Garmin API sync and rate limiting, plus the Apple Health importer |
| [`baseline/storage/`](baseline/storage/) | Database backups and `UserPreferences` for local settings and workout notes |
| [`baseline/training/`](baseline/training/) | Workout file parsing, sensor analysis, sport calculations and the metric registry |
| [`web/`](web/) | React and htm pages, shared charts and maps, styles and static assets |
| [`tests/`](tests/) | Synthetic fixtures and unit, integration, API and browser suites |
| [`docs/`](docs/) | Usage guides, the metric inventory and the testing guide |

Use `./start.sh` for Docker or `./start.sh --local` for Python. The Python server
can also start with `python -m baseline.dashboard.server`. The root
`server.py`, `pull.py`, `import_apple_health.py` and `backup.py` commands
delegate to their packages. Run `python selftest.py` for the offline checks.
[Running Trends release plan](docs/trends-training-plan.md)
· [Recovery release plan](docs/recovery-plan.md)

### Database (`data/garmin.db`, SQLite)

| Table | Holds |
|---|---|
| `raw_json` | Every payload exactly as received |
| `daily_metrics` | One row per source, day and field, with `observed_at` |
| `hourly_metrics`, `sleep_intervals` | Intraday readings and sleep segments |
| `field_info` | Label, unit and kind for each Apple field |
| `activities` | Workouts, with `source`, `source_name`, `duplicate_of` |
| `routes` | Per-workout track, splits, chart series |
| `activity_analysis` | Per-workout heart rate, power, pool lengths and timeline |
| `user_notes`, `user_settings` | Marked efforts, official results, counting choices, units, maximum heart rates, running zone reference and Recovery preferences |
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
