"""Assemble the website: python web/build.py [output folder, default _site].

Copies the page, packs the Python model exactly as the command line uses it, and adds the
pinned third-party files listed in vendor.json. Every download is checked against its hash.
"""

import hashlib
import io
import json
import shutil
import sys
import tarfile
import urllib.request
import zipfile
from pathlib import Path

WEB = Path(__file__).resolve().parent
ROOT = WEB.parent
CACHE = ROOT / ".vendor-cache"
MODEL_FILES = ["__init__.py", "car.py", "track.py", "solver.py", "study.py", "trace.py", "vision.py", "web.py"]


def download(item):
    """Return the pinned file, from the cache if it is already there."""
    cached = CACHE / item["sha256"]
    if not cached.exists():
        print(f"downloading {item['name']}")
        request = urllib.request.Request(item["url"], headers={"User-Agent": "python-urllib"})
        with urllib.request.urlopen(request, timeout=60) as response:
            data = response.read()
        check(data, item)
        CACHE.mkdir(exist_ok=True)
        cached.write_bytes(data)
    data = cached.read_bytes()
    check(data, item)
    return data


def check(data, item):
    if hashlib.sha256(data).hexdigest() != item["sha256"]:
        raise SystemExit(f"{item['name']}: the file does not match its pinned hash")


def add_vendor_files(site):
    for item in json.loads((WEB / "vendor.json").read_text()):
        data, folder = download(item), site / item["to"]
        folder.mkdir(parents=True, exist_ok=True)
        if "members" not in item:
            (folder / item["url"].rsplit("/", 1)[1]).write_bytes(data)
            continue
        with tarfile.open(fileobj=io.BytesIO(data)) as archive:
            for member in item["members"]:
                (folder / Path(member).name).write_bytes(archive.extractfile(member).read())


def pack_model(path):
    """The model as one zip, laid out like the repository."""
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as archive:
        files = [ROOT / "lapsim" / name for name in MODEL_FILES]
        files += [ROOT / "car.yaml", *sorted((ROOT / "tracks").glob("*.csv"))]
        for file in files:
            if ".local." not in file.name:
                archive.writestr(zipfile.ZipInfo(str(file.relative_to(ROOT))), file.read_bytes())


def build(site):
    sys.path.insert(0, str(ROOT))
    from lapsim.web import defaults

    if site.exists():
        if not (site / "vendor").exists() and any(site.iterdir()):
            raise SystemExit(f"{site} exists and does not look like a built site; not replacing it")
        shutil.rmtree(site)
    shutil.copytree(WEB, site, ignore=shutil.ignore_patterns("build.py", "vendor.json", "__pycache__"))
    add_vendor_files(site)

    data = site / "data"
    data.mkdir()
    pack_model(data / "model.zip")
    # Files the page fetches while loading, so it can show how far it has got.
    engine = [p for p in (site / "vendor/pyodide").iterdir() if p.suffix != ".mjs"] + [data / "model.zip"]
    content = defaults() | {"engineBytes": sum(p.stat().st_size for p in engine)}
    (data / "defaults.json").write_text(json.dumps(content, ensure_ascii=False), encoding="utf-8")
    (site / ".nojekyll").touch()  # GitHub Pages: serve the files as they are
    size = sum(p.stat().st_size for p in site.rglob("*") if p.is_file())
    print(f"built {site} ({size / 1e6:.1f} MB)")


if __name__ == "__main__":
    build(Path(sys.argv[1] if len(sys.argv) > 1 else ROOT / "_site").resolve())
