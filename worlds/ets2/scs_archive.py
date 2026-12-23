"""Minimal read-only reader for SCS Software HashFS v2 archives (.scs files of ETS2/ATS 1.50+).

Only what the city extractor needs: list directories and read plain (text) files.
Pure Python, no dependencies.
"""
from __future__ import annotations

import struct
import zlib
from typing import BinaryIO, Dict, List, Optional, Tuple

M64 = 0xFFFFFFFFFFFFFFFF
K0 = 0xC3A5C85C97CB3127
K1 = 0xB492B66FBE98F273
K2 = 0x9AE16A3B2F90404F
KMUL = 0x9DDFEA08EB382D69


# ---- CityHash64 (v1.0.3, the version SCS uses) ---------------------------------

K3 = 0xC949D7C7509E6557


def _f64(s: bytes, i: int) -> int:
    return struct.unpack_from("<Q", s, i)[0]


def _f32(s: bytes, i: int) -> int:
    return struct.unpack_from("<I", s, i)[0]


def _rot(v: int, s: int) -> int:
    return v if s == 0 else ((v >> s) | (v << (64 - s))) & M64


def _smix(v: int) -> int:
    return v ^ (v >> 47)


def _h16(u: int, v: int) -> int:
    a = ((u ^ v) * KMUL) & M64
    a ^= a >> 47
    b = ((v ^ a) * KMUL) & M64
    b ^= b >> 47
    return (b * KMUL) & M64


def _len0to16(s: bytes) -> int:
    n = len(s)
    if n > 8:
        a = _f64(s, 0)
        b = _f64(s, n - 8)
        return _h16(a, _rot((b + n) & M64, n)) ^ b
    if n >= 4:
        a = _f32(s, 0)
        return _h16((n + (a << 3)) & M64, _f32(s, n - 4))
    if n > 0:
        a, b, c = s[0], s[n >> 1], s[n - 1]
        y = (a + (b << 8)) & 0xFFFFFFFF
        z = (n + (c << 2)) & 0xFFFFFFFF
        return (_smix(((y * K2) ^ (z * K3)) & M64) * K2) & M64
    return K2


def _len17to32(s: bytes) -> int:
    n = len(s)
    a = (_f64(s, 0) * K1) & M64
    b = _f64(s, 8)
    c = (_f64(s, n - 8) * K2) & M64
    d = (_f64(s, n - 16) * K0) & M64
    return _h16((_rot((a - b) & M64, 43) + _rot(c, 30) + d) & M64,
                (a + _rot(b ^ K3, 20) - c + n) & M64)


def _len33to64(s: bytes) -> int:
    n = len(s)
    z = _f64(s, 24)
    a = (_f64(s, 0) + (n + _f64(s, n - 16)) * K0) & M64
    b = _rot((a + z) & M64, 52)
    c = _rot(a, 37)
    a = (a + _f64(s, 8)) & M64
    c = (c + _rot(a, 7)) & M64
    a = (a + _f64(s, 16)) & M64
    vf = (a + z) & M64
    vs = (b + _rot(a, 31) + c) & M64
    a = (_f64(s, 16) + _f64(s, n - 32)) & M64
    z = _f64(s, n - 8)
    b = _rot((a + z) & M64, 52)
    c = _rot(a, 37)
    a = (a + _f64(s, n - 24)) & M64
    c = (c + _rot(a, 7)) & M64
    a = (a + _f64(s, n - 16)) & M64
    wf = (a + z) & M64
    ws = (b + _rot(a, 31) + c) & M64
    r = _smix(((vf + ws) * K2 + (wf + vs) * K0) & M64)
    return (_smix((r * K0 + vs) & M64) * K2) & M64


def _weak32(s: bytes, i: int, a: int, b: int) -> Tuple[int, int]:
    w, x, y, z = _f64(s, i), _f64(s, i + 8), _f64(s, i + 16), _f64(s, i + 24)
    a = (a + w) & M64
    b = _rot((b + a + z) & M64, 21)
    c = a
    a = (a + x + y) & M64
    b = (b + _rot(a, 44)) & M64
    return (a + z) & M64, (b + c) & M64


def cityhash64(s: bytes) -> int:
    n = len(s)
    if n <= 16:
        return _len0to16(s)
    if n <= 32:
        return _len17to32(s)
    if n <= 64:
        return _len33to64(s)
    x = _f64(s, n - 40)
    y = (_f64(s, n - 16) + _f64(s, n - 56)) & M64
    z = _h16((_f64(s, n - 48) + n) & M64, _f64(s, n - 24))
    v = _weak32(s, n - 64, n, z)
    w = _weak32(s, n - 32, (y + K1) & M64, x)
    x = (x * K1 + _f64(s, 0)) & M64
    remaining = (n - 1) & ~63
    i = 0
    while True:
        x = (_rot((x + y + v[0] + _f64(s, i + 8)) & M64, 37) * K1) & M64
        y = (_rot((y + v[1] + _f64(s, i + 48)) & M64, 42) * K1) & M64
        x ^= w[1]
        y = (y + v[0] + _f64(s, i + 40)) & M64
        z = (_rot((z + w[0]) & M64, 33) * K1) & M64
        v = _weak32(s, i, (v[1] * K1) & M64, (x + w[0]) & M64)
        w = _weak32(s, i + 32, (z + w[1]) & M64, (y + _f64(s, i + 16)) & M64)
        z, x = x, z
        i += 64
        remaining -= 64
        if remaining == 0:
            break
    return _h16((_h16(v[0], w[0]) + _smix(y) * K1 + z) & M64, (_h16(v[1], w[1]) + x) & M64)


# ---- HashFS v2 ------------------------------------------------------------------

CHUNK_PLAIN = 0x80
CHUNK_DIRECTORY = 0x81


class ScsArchive:
    def __init__(self, path: str):
        self.path = path
        self._f: BinaryIO = open(path, "rb")
        header = self._f.read(0x35)
        magic, version, self.salt, method = struct.unpack_from("<4sHH4s", header, 0)
        if magic != b"SCS#" or version != 2 or method != b"CITY":
            raise ValueError(f"{path}: not a HashFS v2 archive (magic={magic!r}, version={version})")
        (entry_count, entry_size, meta_count, meta_size,
         entry_start, meta_start) = struct.unpack_from("<IIIIQQ", header, 12)

        self._f.seek(entry_start)
        entries = zlib.decompress(self._f.read(entry_size))
        self._f.seek(meta_start)
        self._meta = zlib.decompress(self._f.read(meta_size))

        # hash -> (metadata index, metadata count, flags)
        self.entries: Dict[int, Tuple[int, int, int]] = {}
        for i in range(entry_count):
            h, idx, cnt, flags = struct.unpack_from("<QIHH", entries, i * 16)
            self.entries[h] = (idx, cnt, flags)

    def close(self) -> None:
        self._f.close()

    def __enter__(self) -> "ScsArchive":
        return self

    def __exit__(self, *_) -> None:
        self.close()

    def _hash(self, path: str) -> int:
        path = path.strip("/")
        if self.salt:
            path = str(self.salt) + path
        return cityhash64(path.encode("utf-8"))

    def _locate(self, path: str) -> Optional[Tuple[int, bytes]]:
        """Return (chunk type, raw file data) for a path, or None if missing."""
        entry = self.entries.get(self._hash(path))
        if entry is None:
            return None
        idx, cnt, _ = entry
        for k in range(cnt):
            word = struct.unpack_from("<I", self._meta, (idx + k) * 4)[0]
            chunk_type, chunk_index = word >> 24, word & 0x00FFFFFF
            if chunk_type in (CHUNK_PLAIN, CHUNK_DIRECTORY):
                comp_word, size_word, _unk, offset_block = struct.unpack_from("<IIII", self._meta, chunk_index * 4)
                comp_size = comp_word & 0x0FFFFFFF
                compression = comp_word >> 28
                size = size_word & 0x0FFFFFFF
                self._f.seek(offset_block * 16)
                raw = self._f.read(comp_size)
                if compression == 1:
                    raw = zlib.decompress(raw)
                elif compression != 0:
                    raise ValueError(f"{path}: unsupported compression {compression}")
                return chunk_type, raw[:size]
        return None

    def exists(self, path: str) -> bool:
        return self._hash(path) in self.entries

    def read(self, path: str) -> Optional[bytes]:
        found = self._locate(path)
        return found[1] if found and found[0] == CHUNK_PLAIN else None

    def listdir(self, path: str) -> Optional[Tuple[List[str], List[str]]]:
        """Return (subdirectories, files) of a directory, or None if it is not in this archive."""
        found = self._locate(path)
        if not found or found[0] != CHUNK_DIRECTORY:
            return None
        data = found[1]
        count = struct.unpack_from("<I", data, 0)[0]
        lengths = data[4:4 + count]
        pos = 4 + count
        dirs: List[str] = []
        files: List[str] = []
        for length in lengths:
            name = data[pos:pos + length].decode("utf-8", "replace")
            pos += length
            (dirs if name.startswith("/") else files).append(name.lstrip("/"))
        return dirs, files


# ---- packed textures (HashFS v2 stores .tobj + .dds as one entry) ------------------

CHUNK_IMAGE = 0x01
CHUNK_MIP_TAIL = 0x84


def read_packed_texture(archive: "ScsArchive", path: str) -> Optional[Tuple[int, int, int, bytes]]:
    """Return (width, height, DXGI format, raw pixel data of mip 0+) for a packed .tobj, or None.

    Only single-image textures stored in one mip-tail chunk are supported (enough for UI maps).
    """
    entry = archive.entries.get(archive._hash(path))
    if entry is None:
        return None
    idx, cnt, _ = entry
    width = height = fmt = None
    tail = None
    for k in range(cnt):
        word = struct.unpack_from("<I", archive._meta, (idx + k) * 4)[0]
        chunk_type, chunk_index = word >> 24, word & 0x00FFFFFF
        if chunk_type == CHUNK_IMAGE:
            size_word, image_word = struct.unpack_from("<II", archive._meta, chunk_index * 4)
            width, height = (size_word & 0xFFFF) + 1, (size_word >> 16) + 1
            fmt = (image_word >> 4) & 0xFF
        elif chunk_type == CHUNK_MIP_TAIL:
            tail = struct.unpack_from("<IIII", archive._meta, chunk_index * 4)
    if width is None or tail is None:
        return None
    comp_word, _size_word, _unk, offset_block = tail
    comp_size, compression = comp_word & 0x0FFFFFFF, comp_word >> 28
    archive._f.seek(offset_block * 16)
    raw = archive._f.read(comp_size)
    if compression == 0:
        data = raw
    elif compression == 1:
        data = zlib.decompress(raw)
    elif compression == 3:
        from .gdeflate import decompress as gdeflate_decompress
        data = gdeflate_decompress(raw)
    else:
        raise ValueError(f"{path}: unsupported texture compression {compression}")
    return width, height, fmt, data
