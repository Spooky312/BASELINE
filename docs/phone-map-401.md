# The phone map showed "401 Error"

| | |
|---|---|
| **What you saw** | On the phone, workout maps were tiled with "401 Error – Invalid Authentication". The same maps were fine on the laptop. |
| **Affected** | Every address except `localhost` and `127.0.0.1`, so every phone using Tailscale. Both the workout map and the full-screen map. |
| **Not affected** | Your data, the route line and everything else on the page. No data was exposed. |
| **Fixed in** | `web/lib.js` |

## Why it happened

A map is a grid of small images, called tiles. Baseline gets them from one of
two places:

- **Stadia Maps** looks nicer. Without an account, it only works when the page
  is on `localhost` or `127.0.0.1`, which is how the laptop opens it.
- **OpenStreetMap** works from any address.

The phone opens `https://<machine>.<tailnet>.ts.net`, so Stadia refuses. That
was expected: the old code asked Stadia first, and switched to OpenStreetMap
once three tiles had failed.

But **no tile ever failed**. Stadia's `401` reply contains a real PNG image
with the error drawn on it. For an `<img>`, browsers look at whether the image
can be shown, not at the status code. Each error picture counted as a loaded
tile, so Leaflet (the map library) never sent its `tileerror` event, and the
switch never happened.

```mermaid
sequenceDiagram
    participant P as Phone (ts.net address)
    participant S as Stadia
    participant O as OpenStreetMap
    Note over P,S: Before
    P->>S: tile, from a page on ts.net
    S-->>P: 401, with a PNG of the error
    Note over P: The image can be shown, so it "loaded".<br/>No tileerror, so no switch.
    Note over P,O: After
    P->>O: tile (Stadia is never asked)
    O-->>P: 200, the map
```

What the servers returned when checked, using a made-up `ts.net` address:

| Page address | Stadia | OpenStreetMap |
|---|---|---|
| `http://127.0.0.1:8765`, `http://localhost:8765` | `200 image/png` | not needed |
| `https://<machine>.<tailnet>.ts.net` | **`401 image/png`** | `200 image/png` |

## The fix

The app now chooses from the page's address **before** asking for any tiles:

| Page address | Tiles |
|---|---|
| `localhost`, `127.0.0.1` | Stadia. If three tiles really fail, such as when Stadia is down, it switches to OpenStreetMap |
| Anything else | OpenStreetMap from the start |

Any address that isn't on the short list gets the map that works everywhere.
The credit in the corner of the map matches whichever is used.

**The trade-off:** on the phone the map looks different from the laptop's, and
stays light in dark mode, because OpenStreetMap's tiles have no dark version.

### Other options

| Option | Why not |
|---|---|
| A Stadia account, with the `ts.net` address allowed or an API key | It needs an account, and an API key in the page can be read by anyone who can open it. It's the one to choose if you want Stadia's maps on the phone |
| Fetch each tile with code and check its status | Much more complicated, and every map would still make requests that are bound to fail |
| Fetch tiles through Baseline's server | The server would have to pretend that requests come from localhost, to get around Stadia's rule |

## How to check it

**On the phone**, once the computer is running the fix: reload Baseline, or close and
reopen it if it's on your home screen. Open a workout with a route, then tap
the map. Both maps should show streets, with "OpenStreetMap" in the corner.

**On the computer**, at `http://localhost:8765`: the same workout should still
say "Stadia Maps" in the corner.

**With tests**, after the setup in [testing.md](testing.md):

```bash
node --test tests/unit/lib.test.mjs
```

```bash
FIXTURE_DIR=/tmp/fx python3 -m unittest tests/test_maps.py -v
```

**What Stadia returns now** (the address is made up, and the tile is a public
park):

```bash
curl -s -o /dev/null -w '%{http_code} %{content_type}\n' -e 'https://mac.example-tailnet.ts.net/' https://tiles.stadiamaps.com/tiles/alidade_smooth/14/8184/5448.png
```

`401 image/png` means it still works as described here.

### If it comes back

- **"401 Error" on the phone:** the computer is running an older version.
  [Update it](../README.md#updating), then close and reopen the app on the
  phone.
- **"401 Error" on the laptop:** check the address bar. If it says `localhost`
  or `127.0.0.1`, Stadia has changed its rules. Until you've looked into it,
  remove both names from `STADIA_OK` in `web/lib.js`, and every address will
  use OpenStreetMap.
- **Grey squares, but no "401":** the tiles aren't arriving at all. Check the
  phone's internet connection. The route line doesn't need tiles, so it still
  shows.

## What stops it coming back

| Test | What it checks |
|---|---|
| `tests/unit/lib.test.mjs` | Runs the real map code in Node. Only `localhost` and `127.0.0.1` use Stadia; lookalikes such as `localhost.evil.example`, and network addresses, don't. Three failed tiles switch maps once |
| `tests/test_maps.py` | In a real browser, at the phone's size and a `ts.net` address, Stadia is never asked. Covers both maps, light and dark mode, the laptop, and Stadia being down |

The stand-in for Stadia in `test_maps.py` also sends its `401` as a real PNG.
A stand-in that sent an ordinary error would have set off the old switch, and
the test would have passed with the bug still there. Both files were run
against the old code. Only the tests for addresses other than localhost
failed, as they should.

**The lesson:** an image that loads doesn't mean the request worked. If
something depends on a request failing, test it with the exact reply the real
service sends.
