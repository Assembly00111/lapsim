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
