# Progress

Read this first, then PLAN.md. It is written so that someone with no other context can continue.

## Where things stand

- **Works, on `master`:** the simulator and command line (stages 1 to 4 below), plus the model side of the
  website: `lapsim/web.py`, `tests/test_web.py`, `tests/test_privacy.py`. All 83 tests pass.
- **Unfinished, on `wip`:** the website in `web/`. There is no page yet, so it cannot be opened.
- **Next step:** on `wip`, finish the website's Setup + Lap step (see "Website status").
- **Not started:** Compare, Sensitivity and About screens, browser tests, GitHub Actions workflow.

## Set up, run, test

Developed with Python 3.12.3. Versions are pinned.

```bash
python3 -m venv .venv
source .venv/bin/activate             # Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt

python -m pytest -n 8                 # everything, about 5 s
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
- The repository is private. Do not make it public or turn on GitHub Pages without the owner's approval.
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

## Website status (`wip`)

| File in `web/` | State |
|---|---|
| `build.py`, `vendor.json` | Work; the site is assembled and hashes are checked |
| `js/worker.js`, `js/engine.js` | Written, never run in a browser |
| `js/store.js`, `js/fields.js`, `js/setup.js`, `js/dom.js`, `js/format.js` | Written, never run in a browser |
| `index.html`, `css/app.css`, `js/main.js`, `js/charts.js`, `js/lap.js` | Not written |
| `js/compare.js`, `js/sensitivity.js`, About text | Not written |

To finish Setup + Lap:
1. Write the page, styles, `main.js` (load `data/defaults.json`, navigation by `#hash`, placeholder warning,
   loading progress, failure message with retry), `charts.js` and `lap.js`.
2. Add a strict Content-Security-Policy in a `<meta>` tag (`default-src 'self'`; Plotly needs inline styles).
3. Add browser tests that build the site, serve it under `/lapsim/`, and also check that no request leaves the site.
4. Inspect screenshots at desktop and phone widths, then merge `wip` into `master`.

Versions looked up for the workflow (pin by commit): checkout v7.0.1 `3d3c42e5aac5ba805825da76410c181273ba90b1`,
setup-python v7.1.0 `6d4fd22b20465ccc0f7354476588e8df7c9ca0e0`, configure-pages v6.0.0
`45bfe0192ca1faeb007ade9deae92b16b8254a0d`, upload-pages-artifact v5.0.1
`184611a949513b20f61dfa428290541c8711cfdf`, deploy-pages v5.0.1 `368f82528645a54fb793d4d04e342629a3f51346`.

Before the repository is ever made public: commit author emails are visible in the history, and there is no
licence file yet. Both are the owner's decision.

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
