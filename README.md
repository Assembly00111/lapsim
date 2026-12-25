# lapsim

A quasi-steady-state, point-mass lap-time simulator for a Formula Bharat electric car.
Its main job is to help decide whether extra downforce is worth its drag and mass.

**Most values in `car.yaml` are placeholders.** Until you replace them, every number and plot is
illustrative. Each run and each plot lists the placeholders that are left.

## Website

Open it at https://assembly00111.github.io/lapsim/. The same model runs in the browser, with screens for setup, tracks, lap, compare and sensitivity. Setups stay in
the visitor's own browser. To build it and open it on this computer:

```bash
python web/build.py
python -m http.server -d _site 8000   # then open http://localhost:8000
```

`.github/workflows/site.yml` runs all tests on every push. It publishes to GitHub Pages only from `master`,
only if the tests pass, and only while the repository variable `PUBLISH_SITE` is `yes`.

## Run it

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements-dev.txt   # requirements.txt alone is enough to run without the tests

python -m pytest -n 8 --ignore tests/browser   # model checks
python -m pytest -n 8 tests/browser            # website checks, in the installed Google Chrome

python -m lapsim lap                  # every built-in track
python -m lapsim lap --track autocross
python -m lapsim sweep                # 1% sensitivities and the ClA-CdA map
python -m lapsim sweep --track skidpad --cla 0 4 --cda 0.5 2.0

# Compare packages: ClA (m^2), CdA (m^2), mass relative to the mass in car.yaml (kg)
python -m lapsim compare --a 2.5 1.2 0 --b 3.5 1.5 6
```

Every command also takes `--car FILE`, `--step METRES` (default 0.25) and `--out FOLDER`
(default `results`). `lap` writes a plot and a CSV trace per track; `sweep` writes two plots.

## Reading the results

- **sweep** prints the time and energy change for +1% ClA, CdA, mass and mu. It also prints how much
  CdA or mass, alone, would cancel the gain from +0.1 m² of ClA. A package that adds less than
  that is worth it on that track, in this model.
- **Aero map:** the dashed line joins all ClA-CdA pairs that are as fast as the current car.
  Packages on its high-ClA side are faster. The map holds mass constant; use `compare` to include mass.
- **compare** names the faster package on each track and the energy it costs. Differences under
  0.005 s are reported as too close to call.
- **"The advantage is gone if ..."** in `compare` is the check to take most seriously. It says how
  much mu the faster package could lose before the gain disappears. See the limits below.

## Equations

The car is a point mass on a line of known curvature. `N` is the total normal load.

| Quantity | Equation |
|---|---|
| Normal load | `N = m g + 0.5 rho ClA v²` (ClA positive = downforce) |
| Lateral grip | `mu N` |
| Corner speed | `m v²/R = mu N`, so `v² = mu m g / (m/R - 0.5 mu rho ClA)` |
| Friction ellipse | `(Fy / (mu N))² + (Fx / (r mu N))² <= 1`, `r = longitudinal_grip_ratio` |
| Resistance | `0.5 rho CdA v² + Crr N` |
| Drive force | lowest of: spare grip × `driven_axle_share`, `T G / r_wheel`, `P_battery × efficiency / v` |
| Brake force | spare grip on all four wheels |
| Top speed | motor maximum speed / gear ratio × wheel radius |
| Battery power | `drive force × v / efficiency` while driving; zero while braking unless regen is on |
| Endurance energy | energy per lap × endurance distance / lap length |

If `m/R - 0.5 mu rho ClA` is zero or negative, downforce grows faster than the cornering load and
there is no finite corner speed. The model then uses the top speed. The same cap applies on straights.

**Solution.** The track is cut into equal cells. A forward pass accelerates as hard as the limits
allow, a backward pass does the same for braking, and the speed is the lower of the two. In each
cell the force is evaluated at the cell's mean speed, and the end speed is solved to be consistent
with it. Closed laps repeat each pass until start and end speeds match.

**Limiting factor.** Each cell is labelled braking, grip, torque, power, or top speed (running at
maximum motor speed).

**Corners with drag.** Holding speed in a corner needs some drive force, and that uses some grip.
A steady corner is therefore driven slightly below the corner-speed formula.

**Regen** (off by default) recovers braking power from the driven axle only, up to the motor torque
limit and `regen_power_limit`. It changes energy, never lap time.

## Assumptions

- mu, ClA, CdA and rolling resistance are constant.
- The driving line is fixed. It does not change with the car.
- `driven_axle_share` is constant and stands in for rear weight transfer under acceleration.
- Brake balance is perfect, so all four wheels reach their limit together.
- Motor torque is constant up to maximum speed. One efficiency covers battery to wheel at every
  operating point, and it is not applied to the torque limit.
- Rotating inertia is ignored, which makes acceleration slightly optimistic.
- The track is flat and there is no wind.
- The acceleration run starts from rest at the timing line.

## What a point-mass model cannot show

These matter for an aero decision. The first four all make downforce look better than it is.

- **Tyre load sensitivity.** Real tyres lose mu as load rises. Here mu is constant, so the model
  overstates the gain from downforce and understates the cost of mass.
- **Aero balance.** It cannot tell whether downforce sits on the correct axle. A package that makes
  the car understeer can be slower than this model says.
- **ClA changing with ride height, pitch, roll, yaw and steering.** Use a value that represents
  cornering, not the best straight-line CFD number.
- **Centre-of-gravity height.** A high rear wing adds load transfer. Only its mass counts here.
- **Transients.** Yaw inertia, turn-in and slalom response are missing. Changes of direction are instant.
- **Setup.** Springs, dampers, anti-roll bars, camber and differential have no effect.
- **Heat and battery state.** No tyre temperature, motor or battery derating, or voltage sag.
- **Real endurance driving.** The estimate assumes every lap is flat out and identical. It leaves out
  energy saving, traffic and the restart. It does not check whether your battery can supply it.

Trust the *difference* between two packages more than the absolute lap time.
Numerically, the default step leaves the invented autocross lap about 0.03 s short of a 0.05 m step, but
differences between packages change by about 0.001 s or less. The physics above is the larger uncertainty.

## Entering real data

Copy `car.yaml` to `car.local.yaml`, edit the copy, and run with `--car car.local.yaml`. Git ignores
`*.local.*` files, and a test fails if `car.yaml` itself holds anything but placeholders. Each entry has a value, a unit and a source:

```yaml
CdA:
  value: 1.2
  unit: m^2
  source: "PLACEHOLDER - from CFD or coast-down test"
```

Convert your number to the unit shown, then replace the source text with where it came from. The
warning stops listing a value once its source no longer contains `PLACEHOLDER`. Missing entries, wrong
units and impossible values stop the run with a message.

Start with the values that matter most:

1. **mu** has by far the largest effect. Get it from a timed skidpad: `mu = m v² / (R N)`, where N
   includes downforce. A tyre-rig value is usually too high for a real surface.
2. **mass** from corner scales, with driver and the current aero package.
3. **ClA and CdA** from CFD, then a coast-down test (CdA) and suspension loads at constant speed (ClA).
   If you have separate coefficients, multiply by the *same* reference area used to calculate them.
4. **Motor torque, maximum speed, gear ratio and wheel radius** from data sheets and measurement.
5. **drivetrain_efficiency** from logged battery power against wheel power.

Values marked *verify in current rulebook* (power limit, endurance distance, skidpad and acceleration
geometry) have not been checked against any rulebook. Check them yourself.

### Tracks

A track is a CSV file. Give its path to `--track`, or put it in `tracks/` and give its name.

```
# name: My track
# closed: yes
# endurance: yes
# note: Measured from GPS on <date>
length_m,radius_m
40,inf
15.7,10
12.6,-8
```

Left turns are positive, right turns negative and straights `inf`. The radius is that of the driven
line, not the cone line. `closed: no` is a run from `start_speed` (m/s, default 0) with a free finish.
`endurance: yes` prints the endurance estimate.

`skidpad.csv` is one steady circle and `acceleration.csv` is 75 m from rest. `autocross.csv`,
`tight_autocross.csv`, `fast_autocross.csv` and `endurance.csv` are invented layouts. None is a real circuit.

The website's Tracks screen can also make a track from straights and corners, from a GPS log (GPX, or CSV with
latitude and longitude), from a satellite map or from a picture of the track. Download the result as a CSV to use it here. The satellite map is the
only part that contacts other servers, and only when someone uses it: Photon for place names, Esri for pictures.
Each user enters their own free Esri key, which stays in their browser. Never commit a key. Track files
of private test venues belong in `*.local.csv`, which Git ignores.

## Comparing with OptimumLap

This has not been done yet. OptimumLap's documentation could not be opened while this was written, so
check its own definitions of each input before copying numbers across.

1. **Match the inputs.** Use the same mass, air density, tyre radius, gear ratio and rolling resistance.
   - If it takes coefficients and a frontal area, use `Cl = ClA / area` and `Cd = CdA / area`. Check its
     sign convention for downforce.
   - If it does not limit traction to the driven axle, set `driven_axle_share: 1.0` here for the comparison.
   - If it takes a torque curve, enter `min(motor_max_torque, 80 kW × efficiency / motor speed)` up to
     maximum motor speed, in rad/s. The efficiency is then already included, so set any efficiency there to 100%.
2. **Use the same track.** Build it from the same segment lengths and radii.
3. **Compare in this order**, and fix each step before going on:
   - Skidpad: checks mu, ClA and mass. The corner-speed formula above gives a third answer by hand.
   - 75 m acceleration: checks torque, power, gearing, drag and traction.
   - Autocross: checks braking and combined grip.
4. **Overlay speed against distance** using `results/lap_<track>.csv`. A gap in corners points to grip,
   on straights to power or drag, and before corners to braking.
5. **Compare the change between two aero packages** as well as the lap times. That is the number you
   will use.

Expect small differences even with equal inputs: tools may treat drag in corners, combined grip and
track smoothing differently. Agreement shows that the equations match, not that the car is right. Only
track data can show that.

## Tests

`python -m pytest` checks the model against closed-form answers (constant radius, constant force with
drag, constant power, constant braking, skidpad sensitivities). It also checks that power and grip limits
hold in every cell, that energy balances over a lap, and that halving the step changes lap time by less
than 0.2%.

## Files

| Path | Contents |
|---|---|
| `car.yaml` | every car value, with unit and source |
| `tracks/` | sample tracks |
| `lapsim/car.py` | config loading and forces |
| `lapsim/track.py` | track loading and resampling |
| `lapsim/solver.py` | corner speed, passes, energy, limiting factor |
| `lapsim/study.py` | sensitivities, map, comparison |
| `lapsim/plots.py`, `lapsim/cli.py` | figures and commands |
| `lapsim/trace.py` | GPS logs and points to track segments, closing a loop |
| `lapsim/vision.py` | finding a track line in a picture, following a road between clicks |
| `lapsim/web.py` | bridge for the website: JSON in, JSON out, same model |
| `web/` | the page, its scripts and `build.py`; `vendor.json` pins the libraries |
| `tests/` | model tests; `tests/browser/` tests the website in a real browser |
