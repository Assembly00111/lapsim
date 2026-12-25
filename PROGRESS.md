# Progress

## Stage 1 - model and tests: done
- Car config, track resampling, corner speed, friction ellipse, forward/backward passes, energy, regen.
- Closed-form checks pass at the requested tolerances: constant radius (0.1%), constant
  force with drag (0.5%), constant power (0.5%). Added a constant-deceleration braking check.
- Power, torque and grip limits hold in every cell; halving the step moves lap time by well under 0.2%.
- Checked the tests themselves by breaking the model in eight ways; each was caught.
- Finding: with drag, a car on a steady circle laps slightly below the closed-form corner
  speed, because some grip has to push it against drag. The model keeps this effect.
