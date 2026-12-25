# Progress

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

## Open items for the team
- Replace the placeholders in `car.yaml`, starting with mu, mass, ClA and CdA.
- Check power limit, endurance distance, skidpad and acceleration geometry against the current rulebook.
- The OptimumLap comparison has not been done, and its documentation could not be opened to check input definitions.
- Not compared with any track data.
