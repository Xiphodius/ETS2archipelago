"""Pure-Python GDeflate decoder (the compression SCS uses for packed textures in HashFS v2).

GDeflate is DEFLATE with its bitstream spread round-robin over 32 interleaved lanes, and match copies
deferred to the lane's next turn. This follows NVIDIA's reference decoder in libdeflate
(lib/gdeflate_decompress_template.h). Like Deflate64, length symbol 285 is base 3 + 16 extra bits and
distance symbols 30/31 are valid (64 KB window). Slow but dependency-free; the caller caches results.
"""
from __future__ import annotations

import struct
from typing import List, Optional, Tuple

NUM_STREAMS = 32
LOW_WATERMARK_BITS = 32
TILE_SIZE = 65536
MAX_BITS = 15

LENGTH_BASE = [3, 4, 5, 6, 7, 8, 9, 10, 11, 13, 15, 17, 19, 23, 27, 31, 35, 43, 51, 59, 67, 83, 99, 115,
               131, 163, 195, 227, 3]
LENGTH_EXTRA = [0, 0, 0, 0, 0, 0, 0, 0, 1, 1, 1, 1, 2, 2, 2, 2, 3, 3, 3, 3, 4, 4, 4, 4, 5, 5, 5, 5, 16]
DIST_BASE = [1, 2, 3, 4, 5, 7, 9, 13, 17, 25, 33, 49, 65, 97, 129, 193, 257, 385, 513, 769, 1025, 1537,
             2049, 3073, 4097, 6145, 8193, 12289, 16385, 24577, 32769, 49153]
DIST_EXTRA = [0, 0, 0, 0, 1, 1, 2, 2, 3, 3, 4, 4, 5, 5, 6, 6, 7, 7, 8, 8, 9, 9, 10, 10, 11, 11, 12, 12, 13, 13,
              14, 14]
PRECODE_ORDER = [16, 17, 18, 0, 8, 7, 9, 6, 10, 5, 11, 4, 12, 3, 13, 2, 14, 1, 15]


class GDeflateError(ValueError):
    pass


def _build_table(lengths: List[int], max_bits: int = MAX_BITS) -> List[int]:
    """Lookup table indexed by the next `max_bits` input bits -> (symbol << 4) | code length."""
    size = 1 << max_bits
    table = [0] * size
    counts = [0] * (MAX_BITS + 1)
    for n in lengths:
        counts[n] += 1
    counts[0] = 0
    code = 0
    next_code = [0] * (MAX_BITS + 2)
    for bits in range(1, MAX_BITS + 1):
        code = (code + counts[bits - 1]) << 1
        next_code[bits] = code
    for sym, n in enumerate(lengths):
        if n == 0:
            continue
        c = next_code[n]
        next_code[n] += 1
        rev = int(f"{c:0{n}b}"[::-1], 2)
        entry = (sym << 4) | n
        for k in range(rev, size, 1 << n):
            table[k] = entry
    return table


_STATIC: Optional[Tuple[List[int], List[int]]] = None


def _static_tables() -> Tuple[List[int], List[int]]:
    global _STATIC
    if _STATIC is None:
        lit = [8] * 144 + [9] * 112 + [7] * 24 + [8] * 8
        _STATIC = (_build_table(lit), _build_table([5] * 32))
    return _STATIC


def decompress_page(data: bytes, out_size: int) -> bytes:
    """Decode one GDeflate page (tile) into at most out_size bytes."""
    out = bytearray(out_size)
    pos = 0                       # input position (shared by all lanes)
    bitbuf = [0] * NUM_STREAMS
    bitsleft = [0] * NUM_STREAMS
    copy_len = [0] * NUM_STREAMS
    copy_out = [0] * NUM_STREAMS
    pending = [False] * NUM_STREAMS
    data = bytes(data) + b"\0" * 8  # reference reads whole 32-bit packets

    def ensure(i: int) -> None:
        nonlocal pos
        if bitsleft[i] < LOW_WATERMARK_BITS:
            bitbuf[i] |= (data[pos] | data[pos + 1] << 8 | data[pos + 2] << 16 | data[pos + 3] << 24) << bitsleft[i]
            pos += 4
            bitsleft[i] += 32

    def pop(i: int, n: int) -> int:
        v = bitbuf[i] & ((1 << n) - 1)
        bitbuf[i] >>= n
        bitsleft[i] -= n
        return v

    def decode(i: int, table: List[int]) -> int:
        entry = table[bitbuf[i] & 0x7FFF]
        n = entry & 15
        if n == 0:
            raise GDeflateError("invalid Huffman code")
        bitbuf[i] >>= n
        bitsleft[i] -= n
        return entry >> 4

    def do_copy(i: int, dist_table: List[int]) -> None:
        length, dst = copy_len[i], copy_out[i]
        sym = decode(i, dist_table)
        if sym >= 32:
            raise GDeflateError("invalid distance symbol")
        offset = DIST_BASE[sym] + pop(i, DIST_EXTRA[sym])
        src = dst - offset
        if src < 0:
            raise GDeflateError("distance before start of output")
        if offset >= length:
            out[dst:dst + length] = out[src:src + length]
        else:
            for k in range(length):
                out[dst + k] = out[src + k]

    idx = 0
    for _ in range(NUM_STREAMS):          # initial fill: one packet per lane
        ensure(idx)
        idx = (idx + 1) % NUM_STREAMS

    out_next = 0
    while True:
        idx = 0
        final = pop(idx, 1)
        btype = pop(idx, 2)
        ensure(idx)

        if btype == 0:                     # stored block
            length = pop(idx, 16)
            if length > out_size - out_next:
                raise GDeflateError("stored block too long")
            for _ in range(length):
                out[out_next] = pop(idx, 8)
                out_next += 1
                ensure(idx)
                idx = (idx + 1) % NUM_STREAMS
        else:
            if btype == 2:                 # dynamic Huffman
                hlit = pop(idx, 5) + 257
                hdist = pop(idx, 5) + 1
                hclen = pop(idx, 4) + 4
                ensure(idx)
                pre = [0] * 19
                for k in range(hclen):
                    pre[PRECODE_ORDER[k]] = pop(idx, 3)
                    ensure(idx)
                    idx = (idx + 1) % NUM_STREAMS
                pre_table = _build_table(pre)
                idx = 0
                lens: List[int] = []
                total = hlit + hdist
                while len(lens) < total:
                    sym = decode(idx, pre_table)
                    if sym < 16:
                        lens.append(sym)
                    elif sym == 16:
                        if not lens:
                            raise GDeflateError("repeat with no previous length")
                        lens += [lens[-1]] * (3 + pop(idx, 2))
                    elif sym == 17:
                        lens += [0] * (3 + pop(idx, 3))
                    else:
                        lens += [0] * (11 + pop(idx, 7))
                    ensure(idx)
                    idx = (idx + 1) % NUM_STREAMS
                lit_table = _build_table(lens[:hlit])
                dist_table = _build_table(lens[hlit:total])
            elif btype == 1:
                lit_table, dist_table = _static_tables()
            else:
                raise GDeflateError("invalid block type")

            idx = 0
            while True:
                if not pending[idx]:
                    sym = decode(idx, lit_table)
                    if sym < 256:
                        if out_next >= out_size:
                            raise GDeflateError("output overflow")
                        out[out_next] = sym
                        out_next += 1
                    elif sym == 256:
                        break
                    else:
                        s = sym - 257
                        if s >= 29:
                            raise GDeflateError("invalid length symbol")
                        length = LENGTH_BASE[s] + pop(idx, LENGTH_EXTRA[s])
                        if length > out_size - out_next:
                            raise GDeflateError("match past end of output")
                        copy_len[idx] = length
                        copy_out[idx] = out_next
                        pending[idx] = True
                        out_next += length
                else:
                    do_copy(idx, dist_table)
                    pending[idx] = False
                ensure(idx)
                idx = (idx + 1) % NUM_STREAMS

            # block done: run outstanding deferred copies, continuing the lane rotation
            for _ in range(NUM_STREAMS):
                if pending[idx]:
                    do_copy(idx, dist_table)
                    pending[idx] = False
                ensure(idx)
                idx = (idx + 1) % NUM_STREAMS

        if final:
            break
    return bytes(out[:out_next])


def decompress(stream: bytes, progress=None) -> bytes:
    """Decode a whole GDeflate tile stream (8-byte header, tile offsets, tiles)."""
    ident, magic, num_tiles, flags = struct.unpack_from("<BBHI", stream, 0)
    if ident != (magic ^ 0xFF):
        raise GDeflateError("not a GDeflate stream")
    last_tile_size = (flags >> 2) & 0x3FFFF
    offsets = struct.unpack_from(f"<{num_tiles}I", stream, 8)
    base = 8 + 4 * num_tiles
    parts: List[bytes] = []
    for t in range(num_tiles):
        start = offsets[t] if t > 0 else 0
        size = offsets[t + 1] - start if t < num_tiles - 1 else offsets[0]
        out_size = last_tile_size if (t == num_tiles - 1 and last_tile_size) else TILE_SIZE
        parts.append(decompress_page(stream[base + start:base + start + size], out_size))
        if progress:
            progress(t + 1, num_tiles)
    return b"".join(parts)
