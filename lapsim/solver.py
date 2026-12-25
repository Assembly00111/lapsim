"""Quasi-steady-state lap solver.

The track is a row of equal cells, each with constant curvature. Speeds are stored at
the cell ends (nodes). Inside a cell the force is constant and evaluated at the cell's
mean speed, so force * mean speed is exactly the average power in that cell.
"""

from dataclasses import dataclass

import numpy as np

DEFAULT_STEP = 0.25  # m
SPEED_TOLERANCE = 1e-9  # m/s
MAX_LAPS = 200  # passes allowed for start and end speed to agree
BRAKING, GRIP, TORQUE, POWER, TOP_SPEED = "braking", "grip", "torque", "power", "top speed"
LIMITS = (BRAKING, GRIP, TORQUE, POWER, TOP_SPEED)


@dataclass(frozen=True)
class Lap:
    """Result. `distance` and `speed` are at nodes, everything else is per cell."""

    distance: np.ndarray  # m
    speed: np.ndarray  # m/s
    curvature: np.ndarray  # 1/m
    mean_speed: np.ndarray  # m/s
    cell_time: np.ndarray  # s
    force: np.ndarray  # N at the tyres; positive = drive, negative = brakes
    battery_power: np.ndarray  # W; negative = regen
    grip_use: np.ndarray  # fraction of the friction ellipse, 1 = at the limit
    limit: np.ndarray  # what stops the car going faster, one of LIMITS

    @property
    def time(self):
        return float(self.cell_time.sum())

    @property
    def length(self):
        return float(self.distance[-1])

    @property
    def energy(self):
        """Battery energy for the lap in joules (net of regen, if enabled)."""
        return float((self.battery_power * self.cell_time).sum())

    def limit_share(self, name):
        """Fraction of lap time spent at one limiting factor."""
        return float(self.cell_time[self.limit == name].sum()) / self.time


def corner_speed(car, curvature):
    """Highest steady speed at each curvature, from m*v^2/R = mu*(m*g + 0.5*rho*ClA*v^2).

    If downforce grows at least as fast as the cornering load there is no finite answer,
    and the car's top speed is used.
    """
    curvature = np.abs(np.asarray(curvature, dtype=float))
    # v^2 * need = mu*m*g
    need = car.mass * curvature - 0.5 * car.mu * car.air_density * car.ClA
    weight_grip = car.mu * car.mass * car.gravity
    limited = need * car.top_speed**2 > weight_grip  # also guarantees need > 0
    safe_need = np.where(limited, need, 1.0)
    return np.where(limited, np.sqrt(weight_grip / safe_need), car.top_speed)


def next_speed(v0, cap, ds, acceleration):
    """Speed one cell on: v1^2 = v0^2 + 2*ds*acceleration(mean speed), at most `cap`.

    Solved by false position with the Illinois correction, which keeps the answer
    bracketed and so cannot diverge.
    """

    def error(v1):
        return v0 * v0 + 2 * ds * acceleration(0.5 * (v0 + v1)) - v1 * v1

    high, error_high = cap, error(cap)
    if error_high >= 0:
        return cap
    low, error_low = 0.0, error(0.0)
    if error_low <= 0:
        return 0.0
    side = 0
    for _ in range(200):
        v1 = (low * error_high - high * error_low) / (error_high - error_low)
        e = error(v1)
        if abs(e) < SPEED_TOLERANCE * v1 or high - low < SPEED_TOLERANCE:
            break
        if e > 0:
            low, error_low = v1, e
            if side == 1:
                error_high *= 0.5
            side = 1
        else:
            high, error_high = v1, e
            if side == -1:
                error_low *= 0.5
            side = -1
    return v1


def one_pass(v_start, caps, curvature, ds, acceleration, previous=None):
    """March along the cells from v_start. `acceleration` is a function of (speed, curvature).

    `previous` is an earlier pass over the same cells. Once this pass meets it exactly, the
    rest would be the same too, so it is copied.
    """
    speed = [min(v_start, caps[0])]
    for i, (cap, k) in enumerate(zip(caps[1:], curvature), start=1):
        v = next_speed(speed[-1], cap, ds, lambda v: acceleration(v, k))
        if previous is not None and v == previous[i]:
            return speed + previous[i:]
        speed.append(v)
    return speed


def closed_pass(caps, curvature, ds, acceleration):
    """Repeat a pass until the lap starts at the speed it ends with."""
    v_start, speed = caps[0], None
    for _ in range(MAX_LAPS):
        speed = one_pass(v_start, caps, curvature, ds, acceleration, previous=speed)
        if abs(speed[-1] - speed[0]) < 1e-6:
            speed[0] = speed[-1]
            return speed
        v_start = speed[-1]
    raise RuntimeError("start and end speeds did not converge")


def simulate(car, track, step=DEFAULT_STEP):
    """Drive one lap (closed track) or one run (open track) at the limit."""
    ds, curvature = track.resample(step)

    # Each node must respect the corners on both sides of it.
    cell_cap = corner_speed(car, curvature)
    before = np.concatenate([[cell_cap[-1] if track.closed else car.top_speed], cell_cap])
    after = np.concatenate([cell_cap, [cell_cap[0] if track.closed else car.top_speed]])
    caps = np.minimum(before, after).tolist()
    k = curvature.tolist()

    def accelerate(v, curv):
        return (min(car.drive_limits(v, curv)) - car.resistance(v)) / car.mass

    def brake(v, curv):
        return (car.braking_grip(v, curv) + car.resistance(v)) / car.mass

    if track.closed:
        forward = closed_pass(caps, k, ds, accelerate)
        backward = closed_pass(caps[::-1], k[::-1], ds, brake)[::-1]
    else:
        forward = one_pass(track.start_speed, caps, k, ds, accelerate)
        backward = one_pass(caps[-1], caps[::-1], k[::-1], ds, brake)[::-1]
        if backward[0] < forward[0]:
            raise ValueError(f"{track.name}: start speed is too high to brake for the first corner")
    speed = np.minimum(forward, backward)
    if np.any(speed[1:] <= 0):
        raise ValueError(f"{track.name}: the car cannot keep moving (drive force too low)")
    return _describe(car, ds, curvature, speed)


def _describe(car, ds, curvature, speed):
    """Work out forces, power, grip use and the limiting factor from the speed profile."""
    mean = 0.5 * (speed[:-1] + speed[1:])
    acceleration = np.diff(speed**2) / (2 * ds)
    cell_time = ds / mean
    force = car.mass * acceleration + np.array([car.resistance(v) for v in mean])
    at_top_speed = mean > car.top_speed * (1 - 1e-6)

    battery_power, grip_use, limit = [], [], []
    for v, k, f, at_top in zip(mean, curvature, force, at_top_speed):
        driving = f >= 0
        drive_limits = car.drive_limits(v, k)

        if driving:
            battery_power.append(f * v / car.drivetrain_efficiency)
        elif car.regen_enabled:
            # Only the driven axle can recover energy, up to the motor torque limit.
            wheel_force = min(-f * car.driven_axle_share, drive_limits[1])
            battery_power.append(-min(wheel_force * v * car.regen_efficiency, car.regen_power_limit))
        else:
            battery_power.append(0.0)

        lateral_grip = car.mu * car.normal_load(v)
        longitudinal_grip = car.longitudinal_grip_ratio * lateral_grip
        if driving:
            longitudinal_grip *= car.driven_axle_share
        lateral_use = car.mass * v * v * abs(k) / lateral_grip
        grip_use.append(np.hypot(lateral_use, f / longitudinal_grip))

        if f < -1.0:  # more than 1 N of brake force; less is rounding
            limit.append(BRAKING)
        elif at_top:
            limit.append(TOP_SPEED)
        else:
            limit.append((GRIP, TORQUE, POWER)[int(np.argmin(drive_limits))])

    return Lap(
        distance=ds * np.arange(len(speed)),
        speed=speed,
        curvature=curvature,
        mean_speed=mean,
        cell_time=cell_time,
        force=force,
        battery_power=np.array(battery_power),
        grip_use=np.array(grip_use),
        limit=np.array(limit),
    )
