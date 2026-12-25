"""The car: configuration loading and the forces on a point mass. SI units inside."""

import math
from dataclasses import dataclass
from pathlib import Path

import yaml

DEFAULT_CAR = Path(__file__).resolve().parent.parent / "car.yaml"

# name: (unit required in car.yaml, factor to SI)
UNITS = {
    "mass": ("kg", 1.0),
    "gravity": ("m/s^2", 1.0),
    "mu": ("-", 1.0),
    "longitudinal_grip_ratio": ("-", 1.0),
    "rolling_resistance": ("-", 1.0),
    "ClA": ("m^2", 1.0),
    "CdA": ("m^2", 1.0),
    "air_density": ("kg/m^3", 1.0),
    "driven_axle_share": ("-", 1.0),
    "motor_max_torque": ("N*m", 1.0),
    "motor_max_speed": ("rpm", 2 * math.pi / 60),
    "gear_ratio": ("-", 1.0),
    "wheel_radius": ("m", 1.0),
    "drivetrain_efficiency": ("-", 1.0),
    "battery_power_limit": ("kW", 1000.0),
    "regen_enabled": ("-", None),
    "regen_efficiency": ("-", 1.0),
    "regen_power_limit": ("kW", 1000.0),
    "endurance_distance": ("km", 1000.0),
}
MAY_BE_ZERO = {"rolling_resistance", "CdA", "regen_efficiency", "regen_power_limit"}
FRACTIONS = {"driven_axle_share", "drivetrain_efficiency", "regen_efficiency"}


@dataclass(frozen=True)
class Car:
    mass: float
    gravity: float
    mu: float
    longitudinal_grip_ratio: float
    rolling_resistance: float
    ClA: float  # positive = downforce
    CdA: float
    air_density: float
    driven_axle_share: float
    motor_max_torque: float
    motor_max_speed: float  # rad/s
    gear_ratio: float
    wheel_radius: float
    drivetrain_efficiency: float
    battery_power_limit: float  # W
    regen_enabled: bool
    regen_efficiency: float
    regen_power_limit: float  # W
    endurance_distance: float  # m
    placeholders: tuple = ()
    verify_in_rulebook: tuple = ()

    @property
    def top_speed(self):
        """Road speed at maximum motor speed."""
        return self.motor_max_speed / self.gear_ratio * self.wheel_radius

    def normal_load(self, v):
        """Weight plus downforce. Not below zero if ClA is negative (lift)."""
        return max(0.0, self.mass * self.gravity + 0.5 * self.air_density * self.ClA * v * v)

    def resistance(self, v):
        """Aerodynamic drag plus rolling resistance."""
        drag = 0.5 * self.air_density * self.CdA * v * v
        return drag + self.rolling_resistance * self.normal_load(v)

    def braking_grip(self, v, curvature):
        """Longitudinal tyre force left on all four wheels after cornering (friction ellipse)."""
        lateral_grip = self.mu * self.normal_load(v)
        if lateral_grip <= 0:
            return 0.0
        lateral_use = self.mass * v * v * abs(curvature) / lateral_grip
        if lateral_use >= 1:
            return 0.0
        return self.longitudinal_grip_ratio * lateral_grip * math.sqrt(1 - lateral_use**2)

    def drive_limits(self, v, curvature):
        """Largest wheel force allowed by (grip, torque, power)."""
        grip = self.driven_axle_share * self.braking_grip(v, curvature)
        torque = self.motor_max_torque * self.gear_ratio / self.wheel_radius
        wheel_power = self.battery_power_limit * self.drivetrain_efficiency
        power = wheel_power / v if v > 0 else math.inf
        return grip, torque, power


def read_config(text, path):
    """Parse the text of a car file into a dictionary."""
    try:
        config = yaml.safe_load(text)
    except yaml.YAMLError as error:
        raise ValueError(f"{path}: not a valid car file ({error})") from None
    if not isinstance(config, dict):
        raise ValueError(f"{path}: not a car file")
    return config


def load_car(path=DEFAULT_CAR):
    """Read a car file, check it and convert to SI."""
    return parse_car(read_config(Path(path).read_text(encoding="utf-8"), path), path)


def parse_car(config, path="setup"):
    """Check names, units and ranges of a car configuration and convert to SI."""
    names = config.keys() - {"name"}  # an optional title, used by the website
    missing = UNITS.keys() - names
    unknown = names - UNITS.keys()
    if missing or unknown:
        problems = [f"missing {', '.join(sorted(missing))}"] if missing else []
        problems += [f"unknown {', '.join(sorted(map(str, unknown)))}"] if unknown else []
        raise ValueError(f"{path}: {'; '.join(problems)}")

    values, placeholders, verify = {}, [], []
    for name, (unit, factor) in UNITS.items():
        entry = config[name]
        if not isinstance(entry, dict) or not {"value", "unit", "source"} <= entry.keys():
            raise ValueError(f"{path}: {name} needs value, unit and source")
        value, source = entry["value"], str(entry["source"] or "").strip()
        if entry["unit"] != unit:
            raise ValueError(f"{path}: {name} must be in {unit}, not {entry['unit']}")
        if not source:
            raise ValueError(f"{path}: {name} has no source")
        if name == "regen_enabled":
            if not isinstance(value, bool):
                raise ValueError(f"{path}: regen_enabled must be true or false")
        else:
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
                raise ValueError(f"{path}: {name} must be a number, not {value!r}")
            if name != "ClA" and (value < 0 or (value == 0 and name not in MAY_BE_ZERO)):
                raise ValueError(f"{path}: {name} must be positive")
            if name in FRACTIONS and value > 1:
                raise ValueError(f"{path}: {name} is a fraction and cannot exceed 1")
            value = value * factor
        values[name] = value
        if "PLACEHOLDER" in source.upper():
            placeholders.append(name)
        if "verify in current rulebook" in source.lower():
            verify.append(name)
    return Car(**values, placeholders=tuple(placeholders), verify_in_rulebook=tuple(verify))
