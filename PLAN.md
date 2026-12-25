# Plan

Goal: tell the aero lead whether extra downforce is worth its drag and mass.

## Layout
- `car.yaml` - every car value with unit and source; `tracks/*.csv` - segments (length, signed radius)
- `lapsim/car.py` - load and check the config, forces on the point mass
- `lapsim/track.py` - load the CSV, resample to a uniform step
- `lapsim/solver.py` - corner speed, forward/backward passes, time, energy, limiting factor
- `lapsim/study.py` - sensitivities, ClA-CdA grid, package comparison
- `lapsim/plots.py`, `lapsim/cli.py` - figures and commands
- `tests/` - one file per stage

## Method
- The track is cut into equal cells of constant curvature; speeds live on the cell ends.
- In each cell the forces are evaluated at the cell's mean speed and the end speed is
  solved for. That is second-order accurate, stable at the grip limit, and makes average
  cell power and grip use exact, so "limit never exceeded" can be tested directly.
- Speed = min(forward pass, backward pass), both capped by corner speed and motor top speed.
- Closed laps repeat each pass until start and end speeds match.

## Stages
1. Model and closed-form tests
2. Skidpad, 75 m acceleration, invented autocross: CLI, traces, energy
3. Aero study: 1% sensitivities, sweeps, ClA-CdA grid, package comparison
4. README

Each stage: run all tests, look at every plot, update PROGRESS.md, commit locally.

# Website (in progress)

Teammates open the simulator from a link. This is the full brief.

## Architecture
- Static site for GitHub Pages. No backend, login, database or analytics.
- The Python model runs in the browser with Pyodide inside a Web Worker, so the page never freezes.
  No physics in JavaScript: command line and website use the same model code.
- Model importable without matplotlib. Charts in JavaScript with one well-maintained library.
  All versions pinned.
- Plain HTML, CSS and JavaScript modules, no framework. Relative paths, so it works under `/<repo-name>/`.
- Loading progress on the first visit, and a clear message if loading fails.

## Screens
1. Setup: edit car values grouped as aero, mass, tyres, powertrain, battery, with units and range
   checks. Badge every PLACEHOLDER. Editing a value changes its source to "user-entered".
2. Lap: choose a track or upload a CSV. Lap time, energy per lap, endurance energy, speed trace, and a
   track map coloured by speed or limiting factor. If segments do not form a closed map, say so; never
   distort the data to close it.
3. Compare (the main screen for aero decisions): two setups side by side, lap time and energy
   difference, overlaid speed traces, and where time is gained or lost.
4. Sensitivity: effect of a 1% change in ClA, CdA, mass and mu, plus the ClA-CdA map, with progress
   and cancelling.
5. About: assumptions, limits of a point-mass model, how to use it, for someone who has never used a
   lap simulator.

## Privacy
- Only placeholder values are committed. Real data stays in `*.local.yaml` or the user's browser.
- Setups are saved in the browser, with import and export as a file. No setup data is sent anywhere
  and no car values go in the URL.
- Before publishing, check the full git history for real data.

## Design
- A clean engineering tool, not a marketing page. Readable on laptop and phone.
- Sensible precision, always with units. A visible warning while any placeholder is in use.

## Tests
- For at least three setups, browser lap time and energy match the command line within 0.01%.
- Every screen in a real browser at desktop and phone widths; take screenshots, inspect them, fix problems.
- Bad input, malformed CSV, page refresh, setup export and import, and serving under `/<repo-name>/`.

## Order and publishing
- Build Setup + Lap, then Compare, Sensitivity, About. Test and commit after each.
- GitHub Actions workflow that runs the tests and deploys only if they pass.
- Publishing (public repository, GitHub Pages) needs the owner's approval first: show the file list,
  the privacy check result and the exact commands, then wait. After it deploys, open the live link, run
  one lap, and give the owner the link plus a short message for teammates.
