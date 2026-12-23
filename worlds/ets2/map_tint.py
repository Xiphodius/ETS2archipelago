"""Colour unlocked countries on the ETS2 world map, and mark locked ones in their names.

The world map background is five textures in base.scs: material/ui/map/map0..map3 (a 4096x4096 map
split into four 2048 quarters) and map.tobj (the whole map at 2048x2048, for zoomed-out views). Playable
land is dark grey and countries are separated by light border lines, so each country is found by
splitting the land along the borders (widened a little to close dashed borders such as Serbia/Kosovo)
and picking the areas that contain the country's position from def/country. Islands and exclaves go to
the nearest seed point; SEEDS_PX adds seeds where the nearest country would be wrong.

The mod then contains tinted copies of the textures that changed (as uncompressed DDS + .tobj) and
country definitions whose display name says "(locked)" for countries without a permit.
"""
from __future__ import annotations

import re
import struct
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Tuple

from .scs_archive import ScsArchive, read_packed_texture

N = 4096                       # combined size of map0..map3
Q = 2048                       # size of one quarter, and of map.tobj
QUARTERS = {"map0": (0, 0), "map2": (1, 0), "map1": (0, 1), "map3": (1, 1)}  # name -> (qx, qy)
TEXTURE_DIR = "material/ui/map"
DXGI_B8G8R8A8_UNORM_SRGB = 91

TINT_BGRA = bytes((0x3c, 0x86, 0x3a, 0xc1))   # green, same opacity as the game's land colour
LOCKED_SUFFIX = " (locked)"

# Map settings from def/map_data.sii (ui_map_center / ui_map_size in real km at the game's 1:19 scale).
MAP_CENTER = (-13500.0, -4950.0)
MAP_SCALE = (5308200 / 19 / N, 5200000 / 19 / N)   # world metres per pixel on the 4096 map
BORDER_GROW = 2                                     # pixels; closes gaps in dashed borders

# Extra seeds (pixels on the 4096 map) for islands and exclaves whose nearest country seed is wrong.
SEEDS_PX: Dict[str, List[Tuple[int, int]]] = {
    "italy": [(2400, 3240), (2100, 3000)],                     # Sicily, Sardinia
    "france": [(2120, 2860)],                                  # Corsica
    "spain": [(1720, 2992), (1760, 2990), (1600, 3040)],       # Balearic Islands
    "russia": [(2760, 1760)],                                  # Kaliningrad
    "sweden": [(2655, 1540), (2565, 1620)],                    # Gotland, Oland
    "greece": [(3100, 2930), (2800, 3050), (3208, 3048), (3230, 3110), (3250, 3180),
               (3330, 3250), (3360, 3288)],                    # Thasos, Corfu, east Aegean islands
}

_LAND = bytes(1 if 0x28 <= v <= 0x40 else 0 for v in range(256))   # land grey (red channel)
_BORDER = bytes(1 if v >= 0x60 else 0 for v in range(256))         # light border lines
_OPAQUE = bytes(1 if v >= 0xb0 else 0 for v in range(256))
_ONE_TO_FF = bytes([0, 0xff] + [0] * 254)
_ONE_TO_FF_NONZERO = bytes([0] + [0xff] * 255)

Spans = List[Tuple[int, int, int]]   # (y, x0, x1) with x1 exclusive


def _channel_mask(bgra: bytes, table: bytes) -> int:
    """1-byte-per-pixel mask (as an int) where the red channel matches `table` and alpha is opaque."""
    red = bgra[2::4].translate(table)
    alpha = bgra[3::4].translate(_OPAQUE)
    return int.from_bytes(red, "little") & int.from_bytes(alpha, "little")


def _stitch(parts: Dict[str, bytes]) -> bytearray:
    full = bytearray(N * N)
    for name, (qx, qy) in QUARTERS.items():
        part = parts[name]
        for y in range(Q):
            o = (qy * Q + y) * N + qx * Q
            full[o:o + Q] = part[y * Q:(y + 1) * Q]
    return full


def _grow(mask: int, width: int, r: int) -> int:
    grown = mask
    for k in range(1, r + 1):
        grown |= (mask << (8 * k)) | (mask >> (8 * k))
    rows = grown
    for k in range(1, r + 1):
        grown |= (rows << (8 * width * k)) | (rows >> (8 * width * k))
    return grown & ((1 << (8 * width * width)) - 1)


def _fill(mask: bytearray, width: int, sx: int, sy: int) -> Spans:
    """Scanline flood fill over bytes equal to 1; filled bytes are set to 0."""
    spans: Spans = []
    stack = [(sx, sy)]
    while stack:
        x, y = stack.pop()
        row = y * width
        if mask[row + x] != 1:
            continue
        left = mask.rfind(b"\x00", row, row + x)
        x0 = left + 1 - row if left >= 0 else 0
        right = mask.find(b"\x00", row + x, row + width)
        x1 = right - row if right >= 0 else width
        mask[row + x0:row + x1] = bytes(x1 - x0)
        spans.append((y, x0, x1))
        for ny in (y - 1, y + 1):
            if 0 <= ny < width:
                nrow = ny * width
                i = nrow + x0
                while True:
                    i = mask.find(b"\x01", i, nrow + x1)
                    if i < 0:
                        break
                    stack.append((i - nrow, ny))
                    i = mask.find(b"\x00", i, nrow + x1)
                    if i < 0:
                        break
    return spans


def _runs(labels: bytearray, width: int) -> Dict[int, Spans]:
    """Spans per label value in a label image."""
    out: Dict[int, Spans] = {}
    run = re.compile(rb"([\x01-\xff])\1*")
    for y in range(width):
        row = bytes(labels[y * width:(y + 1) * width])
        for m in run.finditer(row):
            out.setdefault(row[m.start()], []).append((y, m.start(), m.end()))
    return out


class MapTinter:
    """Holds the decoded map textures and which pixels belong to which country."""

    def __init__(self, game: Path):
        with ScsArchive(str(game / "base.scs")) as base:
            self.textures: Dict[str, bytes] = {}
            for name in list(QUARTERS) + ["map"]:
                found = read_packed_texture(base, f"{TEXTURE_DIR}/{name}.tobj")
                if not found or found[:3] != (Q, Q, DXGI_B8G8R8A8_UNORM_SRGB):
                    raise ValueError(f"unexpected map texture {name}: {found[:3] if found else None}")
                self.textures[name] = found[3]
        self.country_files = self._read_country_files(game)
        self.tokens: List[str] = sorted(self.country_files)
        self.spans: Dict[str, Dict[str, Spans]] = {}   # token -> texture name -> spans in that texture
        self._label()

    # ---- game data ---------------------------------------------------------------------------

    @staticmethod
    def _read_country_files(game: Path) -> Dict[str, Tuple[str, str]]:
        """token -> (path, text) for every def/country/*.sui (later archives override earlier ones)."""
        files: Dict[str, Tuple[str, str]] = {}
        for scs in [game / "def.scs"] + sorted(game.glob("dlc_*.scs")):
            try:
                with ScsArchive(str(scs)) as archive:
                    listing = archive.listdir("def/country")
                    for name in (listing[1] if listing else []):
                        if name.endswith(".sui"):
                            data = archive.read(f"def/country/{name}")
                            if data:
                                files[name[:-4]] = (f"def/country/{name}",
                                                    data.decode("utf-8", "replace").lstrip("\ufeff"))
            except (OSError, ValueError):
                continue
        return files

    def _positions(self) -> Dict[str, Tuple[int, int]]:
        out = {}
        for token, (_, text) in self.country_files.items():
            m = re.search(r"pos:\s*\(\s*(-?[\d.]+)\s*,\s*-?[\d.]+\s*,\s*(-?[\d.]+)\s*\)", text)
            if m:
                x, z = float(m.group(1)), float(m.group(2))
                px = int(N / 2 + (x - MAP_CENTER[0]) / MAP_SCALE[0])
                py = int(N / 2 + (z - MAP_CENTER[1]) / MAP_SCALE[1])
                if 0 <= px < N and 0 <= py < N:
                    out[token] = (px, py)
        return out

    # ---- segmentation ------------------------------------------------------------------------

    def _label(self) -> None:
        land_q = {n: _channel_mask(self.textures[n], _LAND).to_bytes(Q * Q, "little") for n in QUARTERS}
        border_q = {n: _channel_mask(self.textures[n], _BORDER).to_bytes(Q * Q, "little") for n in QUARTERS}
        land = _stitch(land_q)
        walls = _grow(int.from_bytes(_stitch(border_q), "little"), N, BORDER_GROW)
        core = bytearray((int.from_bytes(land, "little") & ~walls).to_bytes(N * N, "little"))

        seeds = [(t, px, py) for t, (px, py) in self._positions().items()]
        seeds += [(t, px, py) for t, pts in SEEDS_PX.items() if t in self.country_files for px, py in pts]
        index = {t: i + 1 for i, t in enumerate(self.tokens)}

        labels = bytearray(N * N)
        claimed = set()
        for token, px, py in seeds:                       # areas that contain a seed
            if core[py * N + px] == 1:
                for y, x0, x1 in _fill(core, N, px, py):
                    labels[y * N + x0:y * N + x1] = bytes([index[token]]) * (x1 - x0)
                claimed.add(token)
        i = 0
        while True:                                       # everything else: nearest seed
            i = core.find(b"\x01", i)
            if i < 0:
                break
            spans = _fill(core, N, i % N, i // N)
            n = sum(x1 - x0 for _, x0, x1 in spans)
            cx = sum((x0 + x1) / 2 * (x1 - x0) for _, x0, x1 in spans) / n
            cy = sum(y * (x1 - x0) for y, x0, x1 in spans) / n
            token = min(seeds, key=lambda s: (s[1] - cx) ** 2 + (s[2] - cy) ** 2)[0]
            for y, x0, x1 in spans:
                labels[y * N + x0:y * N + x1] = bytes([index[token]]) * (x1 - x0)

        # give the land pixels next to borders (removed by the widening) to the neighbouring country
        land_ff = int.from_bytes(land.translate(_ONE_TO_FF), "little")
        for _ in range(BORDER_GROW + 1):
            spread = bytearray(labels)
            for shift in (1, -1, N, -N):
                self._spread(spread, labels, shift)
            labels = bytearray((int.from_bytes(spread, "little") & land_ff).to_bytes(N * N, "little"))

        by_label = _runs(labels, N)
        for token, value in index.items():
            spans = by_label.get(value, [])
            per_texture: Dict[str, Spans] = {}
            for name, (qx, qy) in QUARTERS.items():
                sub = [(y - qy * Q, max(x0, qx * Q) - qx * Q, min(x1, qx * Q + Q) - qx * Q)
                       for y, x0, x1 in spans
                       if qy * Q <= y < qy * Q + Q and x0 < qx * Q + Q and x1 > qx * Q]
                if sub:
                    per_texture[name] = sub
            small = self._downscale(spans)
            if small:
                per_texture["map"] = small
            if per_texture:
                self.spans[token] = per_texture

    @staticmethod
    def _spread(out: bytearray, labels: bytearray, shift: int) -> None:
        """Copy labels into unlabelled pixels of `out` from the neighbour `shift` bytes away."""
        size = len(labels)
        if shift > 0:
            src, dst = labels[shift:], slice(0, size - shift)
        else:
            src, dst = labels[:size + shift], slice(-shift, size)
        current = out[dst]
        keep = int.from_bytes(current.translate(_ONE_TO_FF_NONZERO), "little")
        merged = (int.from_bytes(current, "little") & keep) | (int.from_bytes(src, "little") & ~keep)
        out[dst] = (merged & ((1 << (8 * len(current))) - 1)).to_bytes(len(current), "little")

    def _downscale(self, spans: Spans) -> Spans:
        """Spans on map.tobj (half resolution) for pixels that are land there too."""
        land = self._small_land
        out: Spans = []
        for y, x0, x1 in spans:
            if y % 2:
                continue
            sy = y // 2
            sx0, sx1 = (x0 + 1) // 2, x1 // 2
            row = sy * Q
            x = sx0
            while x < sx1:
                start = land.find(b"\x01", row + x, row + sx1)
                if start < 0:
                    break
                end = land.find(b"\x00", start, row + sx1)
                end = end if end >= 0 else row + sx1
                out.append((sy, start - row, end - row))
                x = end - row
        return out

    @property
    def _small_land(self) -> bytes:
        if not hasattr(self, "_small_land_cache"):
            self._small_land_cache = _channel_mask(self.textures["map"], _LAND).to_bytes(Q * Q, "little")
        return self._small_land_cache

    # ---- output ------------------------------------------------------------------------------

    def tinted_textures(self, unlocked_tokens: Iterable[str]) -> Dict[str, bytes]:
        """name -> tinted BGRA pixels, only for textures that contain an unlocked country."""
        out: Dict[str, bytearray] = {}
        for token in unlocked_tokens:
            for name, spans in self.spans.get(token, {}).items():
                pixels = out.get(name)
                if pixels is None:
                    pixels = out[name] = bytearray(self.textures[name])
                for y, x0, x1 in spans:
                    o = (y * Q + x0) * 4
                    pixels[o:o + (x1 - x0) * 4] = TINT_BGRA * (x1 - x0)
        return {name: bytes(p) for name, p in out.items()}

    def mod_files(self, unlocked_tokens: Iterable[str], locked_names: Dict[str, str]) -> Dict[str, bytes]:
        """Files to add to the mod: tinted map textures and renamed locked countries.

        locked_names: game token -> English name, for countries in this game without a permit.
        """
        files: Dict[str, bytes] = {}
        for name, pixels in self.tinted_textures(unlocked_tokens).items():
            files[f"{TEXTURE_DIR}/{name}.tobj"] = make_tobj(f"/{TEXTURE_DIR}/{name}.dds")
            files[f"{TEXTURE_DIR}/{name}.dds"] = make_dds(Q, Q, pixels)
        for token, english in locked_names.items():
            found = self.country_files.get(token)
            if not found:
                continue
            path, text = found
            label = (english + LOCKED_SUFFIX).replace('"', "")
            new, n = re.subn(r'^([ \t]*name_localized:\s*)"[^"\n]*"', lambda m: f'{m.group(1)}"{label}"',
                             text, count=1, flags=re.M)
            if n:
                files[path] = new.encode("utf-8")
        return files



def make_dds(width: int, height: int, bgra: bytes) -> bytes:
    """Uncompressed B8G8R8A8_UNORM_SRGB DDS with a DX10 header, one mip level."""
    flags = 0x1 | 0x2 | 0x4 | 0x8 | 0x1000 | 0x20000   # caps, height, width, pitch, pixelformat, mipcount
    pixel_format = struct.pack("<II4s5I", 32, 0x4, b"DX10", 0, 0, 0, 0, 0)
    header = struct.pack("<7I", 124, flags, height, width, width * 4, 0, 1) + bytes(44) + pixel_format
    header += struct.pack("<5I", 0x1000, 0, 0, 0, 0)    # caps: texture
    dx10 = struct.pack("<5I", DXGI_B8G8R8A8_UNORM_SRGB, 3, 0, 1, 0)   # 2D texture, array size 1
    return b"DDS " + header + dx10 + bgra


def make_tobj(dds_path: str) -> bytes:
    """Binary .tobj (version 0x70b10a01) for a 2D UI texture: linear filter, no mipmaps, clamp to edge."""
    head = struct.pack("<I4IHBBBB", 0x70b10a01, 0, 0, 0, 0, 1, 0, 0, 2, 0)
    head += bytes((3, 3, 2, 0,            # mag / min filter default (linear), mip filter: no mips, pad
                   2, 2, 0,               # addr u, v: clamp to edge; addr w: repeat
                   1, 0, 1, 0, 1, 0, 0))  # nocompress, pad, noanisotropic, pad, unknown(1), sRGB, pad
    path = dds_path.encode("utf-8")
    return head + struct.pack("<Q", len(path)) + path
