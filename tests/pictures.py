"""Pictures and GPS logs of known tracks, made up for the tests."""

import io

import numpy as np
from PIL import Image, ImageDraw, ImageFilter


def outline(track):
    x, y = track.outline(0.25)
    return (x[:-1], y[:-1]) if track.closed else (x, y)


def picture(x, y, kind="map", width=5, closed=True, markers=(), size=(900, 800)):
    """(uint8 array, metres per pixel, line in pixels) of a track drawn on an invented map or photo."""
    random = np.random.default_rng(3)
    scale = min((size[0] - 160) / np.ptp(x), (size[1] - 160) / np.ptp(y))
    line = list(zip(80 + (x - x.min()) * scale, size[1] - 80 - (y - y.min()) * scale))
    ring = line + line[:2] if closed else line
    if kind == "photo":
        image = Image.new("RGB", size, (96, 120, 70))
        ImageDraw.Draw(image).line(ring, fill=(120, 120, 124), width=16, joint="curve")
        noisy = np.array(image, float) + random.normal(0, 14, (size[1], size[0], 3))
        image = Image.fromarray(np.clip(noisy, 0, 255).astype(np.uint8))
    else:
        image = Image.new("RGB", size, (242, 239, 233))
        draw = ImageDraw.Draw(image)
        for _ in range(12):
            draw.line(random.integers(0, 900, 4).tolist(), fill=(255, 255, 255), width=9)
        for i in range(5):
            a, b = random.integers(0, 800, 2).tolist()
            draw.ellipse([a, b, a + 130, b + 90], fill=(200, 223, 175) if i % 2 else (170, 211, 223))
        if kind == "speed":  # green to red along the lap
            for i, (p, q) in enumerate(zip(ring, ring[1:])):
                share = 0.5 + 0.5 * np.sin(i / 90)
                draw.line([p, q], fill=(int(235 * share), int(235 * (1 - share)), 0), width=width)
        else:
            draw.line(ring, fill=(252, 76, 2), width=width, joint="curve")
    draw = ImageDraw.Draw(image)
    for i in markers:
        a, b = line[i]
        draw.ellipse([a - 9, b - 9, a + 9, b + 9], fill=(20, 140, 60), outline=(255, 255, 255), width=2)
    return np.array(image.filter(ImageFilter.GaussianBlur(0.7))), 1 / scale, line


def png(array):
    file = io.BytesIO()
    Image.fromarray(array).save(file, "PNG")
    return file.getvalue()


def gps(x, y, laps=1, noise=0.0, every=4, seed=0):
    """(latitude, longitude) in degrees of someone driving the line `laps` times. Far out at sea on purpose."""
    x, y = np.tile(x, laps)[::every], np.tile(y, laps)[::every]
    random = np.random.default_rng(seed)
    x, y = x + random.normal(0, noise, len(x)), y + random.normal(0, noise, len(y))
    lat = -30 + np.degrees(y / 6_371_000)
    return lat, 5 + np.degrees(x / (6_371_000 * np.cos(np.radians(-30))))


def gpx(lat, lon):
    points = "".join(f'<trkpt lat="{a:.8f}" lon="{b:.8f}"><ele>0</ele></trkpt>' for a, b in zip(lat, lon))
    return f'<?xml version="1.0"?><gpx xmlns="http://www.topografix.com/GPX/1/1"><trk><trkseg>{points}</trkseg></trk></gpx>'
