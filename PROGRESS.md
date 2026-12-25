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
