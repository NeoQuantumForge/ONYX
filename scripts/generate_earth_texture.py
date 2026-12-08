#!/usr/bin/env python3
"""Deterministically generate ONYX's bundled offline dark-cartographic Earth texture.

Outputs a 2048x1024 equirectangular PNG at `frontend/public/textures/earth-dark.png`
with zero external CDN or third-party asset dependencies.

Equirectangular coordinate convention (matches Three.js SphereGeometry UV mapping):
  - x in [0, width)  -> lon = (x / width) * 360 - 180   (left = -180°, center = 0°, right = +180°)
  - y in [0, height) -> lat = 90 - (y / height) * 180   (top = +90° N, center = 0°, bottom = -90° S)
"""

from __future__ import annotations

import math
import struct
import zlib
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
OUT_PATH = REPO_ROOT / "frontend" / "public" / "textures" / "earth-dark.png"

WIDTH = 2048
HEIGHT = 1024

# Simplified cartographic landmass polygons in (lon, lat) degrees.
# Accurate enough for a crisp dark technical globe at 2048x1024 without bloated geometry.
LAND_POLYGONS: list[list[tuple[float, float]]] = [
    # North & Central America
    [
        (-168, 66), (-162, 70), (-150, 71), (-136, 69), (-124, 70), (-110, 69),
        (-95, 68), (-82, 66), (-79, 62), (-77, 55), (-68, 59), (-63, 60),
        (-56, 52), (-60, 46), (-66, 45), (-70, 42), (-75, 39), (-76, 35),
        (-81, 31), (-80, 25), (-82, 25), (-84, 30), (-89, 29), (-95, 29),
        (-97, 26), (-97, 21), (-90, 21), (-87, 21), (-88, 16), (-83, 15),
        (-83, 10), (-78, 8), (-81, 7), (-85, 10), (-92, 14), (-100, 17),
        (-105, 20), (-110, 24), (-114, 31), (-117, 32), (-121, 35), (-124, 40),
        (-124, 48), (-130, 54), (-138, 59), (-148, 61), (-156, 58), (-163, 55),
        (-166, 60),
    ],
    # Greenland
    [
        (-44, 60), (-36, 66), (-22, 71), (-18, 77), (-22, 82), (-36, 83),
        (-52, 82), (-64, 80), (-72, 77), (-60, 72), (-54, 66), (-51, 61),
    ],
    # Baffin / Arctic Islands
    [(-82, 73), (-68, 70), (-64, 65), (-72, 63), (-78, 67)],
    [(-118, 74), (-102, 74), (-100, 69), (-115, 70)],
    # Cuba / Hispaniola
    [(-85, 22), (-75, 20), (-77, 19), (-84, 21)],
    [(-74, 19), (-68, 18), (-71, 17), (-74, 18)],
    # South America
    [
        (-78, 9), (-72, 12), (-62, 10), (-52, 5), (-48, 0), (-35, -6),
        (-35, -10), (-39, -15), (-41, -22), (-48, -26), (-53, -33), (-58, -38),
        (-65, -42), (-67, -50), (-69, -55), (-73, -54), (-75, -46), (-73, -38),
        (-71, -30), (-71, -18), (-77, -12), (-81, -5), (-80, 1), (-77, 5),
    ],
    # Iceland
    [(-24, 65), (-14, 66), (-14, 64), (-22, 63)],
    # Great Britain & Ireland
    [(-6, 58), (-2, 58), (1, 53), (1, 51), (-5, 50), (-5, 54)],
    [(-10, 54), (-6, 55), (-6, 52), (-10, 51)],
    # Europe + Asia (Eurasia main body)
    [
        (-9, 37), (-9, 43), (-2, 43), (-4, 48), (2, 51), (8, 54), (9, 57),
        (12, 55), (15, 54), (20, 55), (24, 57), (28, 60), (22, 60), (21, 64),
        (25, 66), (29, 71), (42, 67), (52, 69), (66, 70), (74, 73), (88, 74),
        (104, 77), (122, 74), (140, 73), (160, 70), (178, 66), (170, 60),
        (162, 55), (156, 51), (160, 58), (145, 59), (138, 54), (141, 49),
        (135, 44), (131, 42), (129, 35), (126, 35), (126, 39), (121, 40),
        (118, 38), (122, 37), (120, 34), (122, 30), (120, 24), (114, 22),
        (109, 21), (109, 12), (105, 9), (101, 13), (100, 6), (104, 1),
        (100, 3), (98, 10), (96, 16), (92, 21), (88, 22), (85, 19), (80, 13),
        (78, 8), (75, 11), (72, 20), (68, 23), (62, 25), (56, 26), (50, 29),
        (51, 25), (59, 22), (53, 16), (44, 13), (40, 19), (35, 28), (33, 31),
        (36, 36), (28, 37), (26, 40), (32, 41), (41, 42), (38, 46), (31, 46),
        (28, 41), (24, 38), (20, 39), (16, 43), (13, 45), (15, 41), (16, 38),
        (12, 41), (8, 44), (4, 43), (0, 39), (-5, 36),
    ],
    # Scandinavia peninsula (west coast detail)
    [(5, 61), (10, 64), (15, 68), (25, 71), (22, 65), (18, 60), (15, 56), (11, 58), (8, 58)],
    # Italy / Sicily / Greece detail
    [(12, 38), (15, 38), (15, 37), (13, 37)],
    # Africa
    [
        (-6, 35), (3, 37), (11, 37), (11, 33), (20, 32), (25, 32), (32, 31),
        (34, 26), (39, 17), (43, 12), (51, 11), (49, 6), (41, -2), (40, -11),
        (35, -18), (35, -24), (31, -30), (26, -34), (18, -34), (15, -26),
        (12, -16), (13, -6), (9, 2), (5, 5), (-3, 5), (-8, 5), (-13, 9),
        (-17, 15), (-16, 21), (-13, 28), (-9, 32),
    ],
    # Madagascar
    [(49, -12), (50, -16), (47, -25), (44, -25), (44, -18), (47, -14)],
    # Sri Lanka
    [(80, 9.5), (81.8, 7.5), (80.5, 6.0), (79.8, 7.5)],
    # Japan (Honshu + Hokkaido + Kyushu)
    [(141, 45), (145, 44), (142, 42), (140, 43)],
    [(140, 41), (141, 36), (137, 34), (131, 34), (130, 31), (133, 33), (136, 36), (139, 38)],
    # Taiwan & Philippines
    [(121, 25), (122, 23), (120.5, 22), (120.2, 24)],
    [(120, 18), (123, 15), (126, 8), (124, 6), (121, 9), (119, 14)],
    # Sumatra / Java / Borneo / Sulawesi / New Guinea
    [(95, 5), (99, 3), (105, -5), (103, -6), (98, -1)],
    [(105, -6), (114, -8), (114, -8.8), (106, -7.2)],
    [(109, 2), (117, 7), (119, 1), (116, -4), (111, -3)],
    [(119, 1), (124, 1), (122, -4), (119, -5)],
    [(131, -1), (141, -3), (150, -10), (147, -10), (140, -8), (134, -4)],
    # Australia & Tasmania
    [
        (114, -22), (122, -18), (130, -12), (136, -12), (136, -15), (141, -16),
        (142, -11), (146, -17), (151, -23), (154, -28), (151, -34), (149, -38),
        (141, -38), (136, -35), (130, -32), (122, -34), (115, -34), (114, -27),
    ],
    [(145, -41), (148, -41), (147, -43.5), (145.5, -43)],
    # New Zealand
    [(173, -35), (178, -38), (175, -41), (172, -39)],
    [(172, -41), (174, -42), (168, -46.5), (166.5, -45.5)],
    # Antarctica shelf
    [
        (-180, -72), (-140, -74), (-100, -73), (-62, -64), (-56, -65),
        (-40, -74), (-10, -71), (30, -69), (70, -68), (110, -67),
        (150, -68), (172, -72), (180, -72), (180, -90), (-180, -90),
    ],
]


def _lon_to_x(lon: float) -> float:
    return ((lon + 180.0) / 360.0) * WIDTH


def _lat_to_y(lat: float) -> float:
    return ((90.0 - lat) / 180.0) * HEIGHT


def _rasterize_polygons(polygons: list[list[tuple[float, float]]]) -> bytearray:
    """Scanline rasterizer producing a 1-byte land mask (WIDTH * HEIGHT)."""
    mask = bytearray(WIDTH * HEIGHT)
    px_polys = [[(_lon_to_x(lon), _lat_to_y(lat)) for lon, lat in poly] for poly in polygons]

    for poly in px_polys:
        n = len(poly)
        if n < 3:
            continue
        ys = [p[1] for p in poly]
        y_min = max(0, math.floor(min(ys)))
        y_max = min(HEIGHT - 1, math.ceil(max(ys)))
        for y in range(y_min, y_max + 1):
            sy = y + 0.5
            xs: list[float] = []
            for i in range(n):
                x1, y1 = poly[i]
                x2, y2 = poly[(i + 1) % n]
                if (y1 <= sy < y2) or (y2 <= sy < y1):
                    t = (sy - y1) / (y2 - y1)
                    xs.append(x1 + t * (x2 - x1))
            if not xs:
                continue
            xs.sort()
            row_off = y * WIDTH
            for k in range(0, len(xs) - 1, 2):
                x_start = max(0, math.floor(xs[k]))
                x_end = min(WIDTH - 1, math.ceil(xs[k + 1]))
                for x in range(x_start, x_end + 1):
                    mask[row_off + x] = 1
    return mask


def _write_png_rgb(path: Path, width: int, height: int, rgb_rows: list[bytes]) -> None:
    def chunk(tag: bytes, data: bytes) -> bytes:
        crc = zlib.crc32(tag + data) & 0xFFFFFFFF
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", crc)

    raw = b"".join(b"\x00" + row for row in rgb_rows)
    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    png = (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", ihdr)
        + chunk(b"IDAT", zlib.compress(raw, level=9))
        + chunk(b"IEND", b"")
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(png)


def generate_earth_texture(out_path: Path = OUT_PATH) -> Path:
    land = _rasterize_polygons(LAND_POLYGONS)

    # Precompute 3-pixel coastline halo mask for crisp cyan cartographic outlines.
    coast = bytearray(WIDTH * HEIGHT)
    for y in range(1, HEIGHT - 1):
        row = y * WIDTH
        for x in range(WIDTH):
            if land[row + x]:
                xm = (x - 1) % WIDTH
                xp = (x + 1) % WIDTH
                if (
                    not land[row + xm]
                    or not land[row + xp]
                    or not land[(y - 1) * WIDTH + x]
                    or not land[(y + 1) * WIDTH + x]
                ):
                    coast[row + x] = 2
                    for dy in (-1, 0, 1):
                        ny = y + dy
                        if 0 <= ny < HEIGHT:
                            nrow = ny * WIDTH
                            for dx in (-1, 0, 1):
                                nx = (x + dx) % WIDTH
                                if coast[nrow + nx] == 0:
                                    coast[nrow + nx] = 1

    # Render scanlines with deep navy bathymetry, slate landmasses, cyan coastlines & subtle graticule.
    rgb_rows: list[bytes] = []
    for y in range(HEIGHT):
        lat = 90.0 - (y / HEIGHT) * 180.0
        lat_rad = math.radians(lat)
        lat_band = abs(math.cos(lat_rad))
        is_equator = abs(lat) < 0.25
        is_lat_grid = abs(((lat + 90.0) % 30.0) - 0.0) < 0.22 or abs(((lat + 90.0) % 30.0) - 30.0) < 0.22
        row_off = y * WIDTH
        row = bytearray(WIDTH * 3)

        for x in range(WIDTH):
            lon = (x / WIDTH) * 360.0 - 180.0
            is_prime = abs(lon) < 0.22
            lon_mod = (lon + 180.0) % 30.0
            is_lon_grid = lon_mod < 0.22 or lon_mod > 29.78

            is_land = land[row_off + x]
            c_val = coast[row_off + x]

            if is_land:
                # Subtle latitude gradient on landmasses (deep onyx-slate)
                r = int(20 + 10 * lat_band)
                g = int(34 + 14 * lat_band)
                b = int(56 + 18 * lat_band)
            else:
                # Deep navy ocean with subtle polar darkening
                r = int(6 + 4 * lat_band)
                g = int(12 + 8 * lat_band)
                b = int(24 + 14 * lat_band)

            # Subtle bathymetry / graticule lines
            if is_equator or is_prime:
                r = min(255, r + 10)
                g = min(255, g + 28)
                b = min(255, b + 38)
            elif is_lat_grid or is_lon_grid:
                r = min(255, r + 5)
                g = min(255, g + 14)
                b = min(255, b + 20)

            # Crisp cyan-teal coastline edge
            if c_val == 2:
                r, g, b = 34, 152, 196
            elif c_val == 1:
                r = min(255, int(r * 0.65 + 34 * 0.35))
                g = min(255, int(g * 0.65 + 140 * 0.35))
                b = min(255, int(b * 0.65 + 185 * 0.35))

            idx = x * 3
            row[idx] = r
            row[idx + 1] = g
            row[idx + 2] = b

        rgb_rows.append(bytes(row))

    _write_png_rgb(out_path, WIDTH, HEIGHT, rgb_rows)
    return out_path


if __name__ == "__main__":
    path = generate_earth_texture()
    size_kb = path.stat().st_size / 1024.0
    print(f"Generated offline Earth texture: {path} ({WIDTH}x{HEIGHT}, {size_kb:.1f} KiB)")
