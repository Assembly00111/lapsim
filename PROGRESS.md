# Progress

Read this first, then PLAN.md. It is written so that someone with no other context can continue.

## Where things stand

- **Works:** the simulator and command line (stages 1 to 4 below), and the website with all five screens.
- **Live** at https://assembly00111.github.io/lapsim/ since 2026-12-25. The repository is public.
- Every push to `master` runs all tests and then publishes, if they pass. To stop publishing, set the repository
  variable `PUBLISH_SITE` to anything but `yes`.
- **Never commit real car data:** everything here is public, including the history.

## Set up, run, test

Developed with Python 3.12.3. Versions are pinned.

```bash
python3 -m venv .venv
source .venv/bin/activate             # Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt

python -m pytest -n 12 --ignore tests/browser   # model only, about 5 s
python -m pytest -n 12                # everything, with the browser tests; about 90 s
python -m lapsim lap                  # skidpad, 75 m, invented autocross
python -m lapsim sweep                # 1% sensitivities and ClA-CdA map
python -m lapsim compare --a 2.5 1.2 0 --b 3.5 1.5 6

# on wip only: assemble the website into _site/ (downloads about 16 MB once), then serve it
python web/build.py
python -m http.server -d _site 8000
```

### Linux-only or machine-specific
- Only tested on Linux (Ubuntu 24.04 packages, x86-64). The Python code has nothing Linux-specific in it
  that we know of, but Windows and macOS are untested.
- Playwright drives the installed Google Chrome with `channel="chrome"`. Firefox works after
  `python -m playwright install firefox`.
- WebKit (the iPhone engine) does not start yet on the development machine: it needs system libraries,
  which `sudo .venv/bin/python -m playwright install-deps webkit` installs on Debian and Ubuntu.
- `.venv/`, `.vendor-cache/`, `_site/` and `results/` are not in git. The commands above recreate them.

## Working rules
- Commits use only the owner's git name and email. No co-author or "generated with" lines, in commits or PRs.
- Push after every commit that passes its tests. Never force-push.
- The owner approved making the repository public and turning on GitHub Pages on 2026-12-25.
- Never commit real car data. `tests/test_privacy.py` guards this.
- Never loosen a tolerance or edit a test just to make it pass. After three real attempts, stop and explain.
- Look at every plot and screenshot, and fix anything unreadable.

## Key decisions
- One model for command line and website. `lapsim/web.py` only translates JSON; it contains no physics.
- Loading is split from parsing (`parse_car`, `parse_track`), so the browser can pass text instead of files.
- An exported setup is an ordinary car file, so `python -m lapsim lap --car file.setup.yaml` reads it.
- Pyodide, NumPy, PyYAML, Plotly and the font are served from our own site, not a CDN, and are pinned by
  SHA-256 in `web/vendor.json` (on `wip`). The page then has no reason to contact any other server.
- Charts: Plotly's cartesian bundle, because it has contour maps, equal-aspect maps and linked axes.
- `web/build.py` writes the fields, sample setups and tracks to `data/defaults.json`, so the Setup screen
  works while Python is still loading.
- The ClA-CdA map runs one lap per request so it can be cancelled. Planned: a 0.5 m step, shown as the
  change from the current car, because differences are accurate to about 1 ms at that step.
- Compare reports B minus A, split into corners, braking and accelerating. More downforce can also gain
  time on straights, because the car leaves corners faster and brakes later.
- Colour is for data: setup A blue `#257de0`, setup B orange `#f47230`, everything else neutral slate.
  Placeholder fields get amber stripes, like tape on an unverified part. Font: Barlow.

## Website status

| Part | State |
|---|---|
| `web/build.py`, `web/vendor.json` | Done |
| Setup, Tracks, Lap, Compare, Sensitivity, About | Done, with browser tests in `tests/browser/` |
| `.github/workflows/site.yml` | Tests every push; publishes from `master` if they pass |

- Tracks screen (`web/js/trackmaker.js`): pieces, GPS log or picture, all computed in `lapsim/trace.py` and
  `lapsim/vision.py`. Only NumPy, because an image library would add many MB to the page. Accuracy is tested by
  drawing a known track and comparing lap times (3% for maps, 6% for photos).
- Satellite map (`web/js/satellite.js`): Esri World Imagery tiles with the user's own key (Esri's terms ask for one),
  place search by Photon. Not OpenStreetMap's Nominatim, whose policy restricts it in apps, and not
  OpenStreetMap's race track outlines: at the one circuit checked they showed an old layout. The page's security
  policy allows only these two servers, and tests use a stand-in for them. NOT yet tried with a real Esri key.
- Automatic line finding failed on the one real satellite photo tried. `follow_road` needs rough clicks instead; five
  sets of clicks on that photo gave lap times within 1.3% of each other. The true lap time there is unknown.
- Each screen is a module in `web/js/` with `{ root, update, inUse }`, listed in `SCREENS` in `web/js/main.js`.
- Other browsers: set `LAPSIM_BROWSER=chromium`, `firefox` or `webkit` (install with `python -m playwright install`).
- The sensitivity study asks for one lap at a time, so it can show progress and be cancelled. Finished laps are
  cached, so a cancelled study carries on. Its map uses a 0.5 m step; a test checks it against 0.25 m.
- Browser tests build the site and serve it under `/lapsim/`. They fail on any console error, any request that
  leaves the site, and any sideways scrolling. Screenshots go to `test-results/`: look at them.
- The page's security policy blocks `eval`, so tests wait for selectors, not `wait_for_function`.
- Pyodide hangs without an error if its main file is missing or damaged. `web/js/worker.js` reports both cases.

There is no licence file yet. That is the owner's decision.

## Open items for the team
- Collect real values for the 16 placeholders, starting with mu, mass, ClA and CdA. Keep them in `car.local.yaml`.
- Check power limit, endurance distance, skidpad and acceleration geometry against the current rulebook.
- The OptimumLap comparison has not been done, and its documentation could not be opened to check input definitions.
- Nothing has been compared with track data.

# History

## Stage 1 - model and tests: done
- Car config, track resampling, corner speed, friction ellipse, forward/backward passes, energy, regen.
- Closed-form checks pass at the requested tolerances: constant radius (0.1%), constant
  force with drag (0.5%), constant power (0.5%). Added a constant-deceleration braking check.
- Power, torque and grip limits hold in every cell; halving the step moves lap time by well under 0.2%.
- Checked the tests themselves by breaking the model in eight ways; each was caught.
- Finding: with drag, a car on a steady circle laps slightly below the closed-form corner
  speed, because some grip has to push it against drag. The model keeps this effect.

## Stage 2 - full laps: done
- Tracks: skidpad circle, 75 m acceleration, invented autocross (662.5 m, closes on itself).
- `python -m lapsim lap` prints lap time, energy, limiting-factor shares and endurance energy,
  and writes a plot and a CSV trace per track. Every run and plot carries the placeholder warning.
- Fixed after looking at the plots: averaging signed curvature turned a left-right change of
  direction into a one-cell straight. Magnitudes are now averaged; regression test added.
- Corrected one of my own tests: it assumed the car accelerates for the full 75 m, but with the
  placeholder gearing it reaches maximum motor speed at about 72 m.
- "Top speed" is a fifth limiting factor beside the four requested, for running at maximum motor speed.

## Stage 3 - aero study: done
- `python -m lapsim sweep` prints seconds and Wh per 1% change in ClA, CdA, mass and mu, the CdA
  or mass that would cancel extra downforce, and draws the sweep and the ClA-CdA map.
- `python -m lapsim compare` says which package is faster, by how much, and the energy cost.
- Checks: skidpad sensitivities against closed-form derivatives (0.5%); break-even CdA and mass
  really cancel the gain; sensitivities change by under 2% when the step is halved.
- `compare` also reports how much mu the faster package could lose before its advantage is gone,
  because constant mu is the assumption that most flatters downforce.
- Fixed after looking at the plots of all three tracks: clipped and duplicate contour labels,
  overlapping line names, a subtitle running off the page, crowded ticks.

## Stage 4 - README: done
- Equations, assumptions, limits of a point-mass model, entering real data, comparing with OptimumLap.
- Every README command was run in a fresh clone with a new virtual environment; all 49 tests pass there.
- Step check, 0.5 m down to 0.05 m: autocross lap time drifts by about 0.07 s, but differences between
  packages move by 1 ms or less, so the 0.005 s "too close to call" threshold in `compare` is safe.

## Website, model side - done
- Car and track files can be read from text; malformed files give a clear message instead of a traceback.
- Track map from the segments, with the closing gap reported and never corrected.
- Repeated passes stop once they match the previous one. Laps are bit-identical to before.
- A wrong assumption in one of my tests was corrected: extra downforce does not always cost time on straights.
