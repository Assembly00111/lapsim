"""The repository and website are public: no real car data may be committed."""

import subprocess
from pathlib import Path

import pytest
import yaml

from lapsim.track import SAMPLE_TRACKS

ROOT = Path(__file__).resolve().parent.parent
# Values that are not assumptions about our car.
NOT_CAR_DATA = {"gravity": 9.81, "battery_power_limit": 80, "regen_enabled": False}


def test_committed_car_file_has_only_placeholders():
    for name, entry in yaml.safe_load((ROOT / "car.yaml").read_text()).items():
        if name in NOT_CAR_DATA:
            assert entry["value"] == NOT_CAR_DATA[name], name
        else:
            assert entry["source"].startswith("PLACEHOLDER"), f"{name} looks like real data; keep it in car.local.yaml"


def test_no_private_files_are_tracked():
    if not (ROOT / ".git").exists():
        pytest.skip("not a git checkout")
    tracked = subprocess.run(["git", "ls-files"], cwd=ROOT, capture_output=True, text=True, check=True).stdout.split("\n")
    allowed_yaml = {"car.yaml", ".github/workflows/site.yml"}
    allowed_csv = {f"tracks/{name}.csv" for name in SAMPLE_TRACKS}
    for name in tracked:
        assert ".local." not in name and ".setup." not in name, name
        if name.endswith((".yaml", ".yml")):
            assert name in allowed_yaml, name
        if name.endswith(".csv"):
            assert name in allowed_csv, name


@pytest.mark.parametrize("name", ["car.local.yaml", "wing.local.yml", "Baseline.setup.yaml", "track.local.csv", "private/a.txt"])
def test_private_names_are_ignored_by_git(name):
    if not (ROOT / ".git").exists():
        pytest.skip("not a git checkout")
    assert subprocess.run(["git", "check-ignore", "-q", name], cwd=ROOT).returncode == 0
