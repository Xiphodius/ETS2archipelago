"""Things the client does to the game from the outside: see if it runs, start it, add money to a save.

Money is added by editing the newest save while ETS2 is closed. A save (game.sii) is normally a "ScsC"
container: AES-256-CBC encrypted, zlib-compressed "BSII" (binary) or "SiiNunit" (text) data. The game
also reads the unpacked forms, so the edited save is written back unpacked; the game packs it again the
next time it saves. The original save is copied to a backup folder first.
"""
from __future__ import annotations

import ctypes
import os
import re
import shutil
import struct
import subprocess
import sys
import time
import zlib
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator, List, Optional, Tuple

GAME_EXE = "eurotrucks2.exe"
STEAM_URL = "steam://rungameid/227300"
MOD_MARKER = b"archipelago_permits"   # in profile.sii when the permit mod is active in that profile
KEEP_BACKUPS = 20

# The fixed key every ETS2/ATS install uses for its save files (public knowledge, used by all save tools).
_SII_KEY = bytes.fromhex("2a5fcb1791d22fb60245b3d8369ed0b2c27371563fbf1f3c9edf6b11825a5d0a")

_BSII_INT64 = 0x31


class SaveError(ValueError):
    """The save is not in a form we can edit safely."""


# ---- process -----------------------------------------------------------------------------------

def steam_dirs() -> List[Path]:
    """Where Steam is installed: from the registry, then the default folder."""
    found: List[Path] = []
    if sys.platform == "win32":
        import winreg
        for root, key, value in ((winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam", "SteamPath"),
                                 (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Valve\Steam", "InstallPath")):
            try:
                with winreg.OpenKey(root, key) as handle:
                    found.append(Path(winreg.QueryValueEx(handle, value)[0]))
            except OSError:
                pass
    found.append(Path("C:/Program Files (x86)/Steam"))
    unique = {str(path).lower(): path for path in reversed(found)}
    return [path for path in reversed(list(unique.values())) if path.is_dir()]


def is_running() -> bool:
    if sys.platform != "win32":
        return False
    result = subprocess.run(["tasklist", "/FI", f"IMAGENAME eq {GAME_EXE}", "/NH", "/FO", "CSV"],
                            capture_output=True, creationflags=subprocess.CREATE_NO_WINDOW, timeout=20)
    return GAME_EXE.encode() in result.stdout.lower()


def start_game() -> None:
    os.startfile(STEAM_URL)  # type: ignore[attr-defined]


@contextmanager
def single_owner(lock: Path) -> Iterator[bool]:
    """True for the one client that may proceed; locks left behind by a crash expire after a minute."""
    try:
        if time.time() - lock.stat().st_mtime > 60:
            lock.unlink()
    except OSError:
        pass
    try:
        os.close(os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY))
    except FileExistsError:
        yield False
        return
    try:
        yield True
    finally:
        lock.unlink(missing_ok=True)


# ---- save container ----------------------------------------------------------------------------

def _aes_cbc_decrypt(data: bytes, iv: bytes) -> bytes:
    if sys.platform != "win32":
        raise SaveError("save editing only works on Windows")
    bcrypt = ctypes.WinDLL("bcrypt")
    algorithm, key = ctypes.c_void_p(), ctypes.c_void_p()

    def check(status: int) -> None:
        if status != 0:
            raise SaveError(f"decryption failed ({status & 0xffffffff:#x})")

    check(bcrypt.BCryptOpenAlgorithmProvider(ctypes.byref(algorithm), ctypes.c_wchar_p("AES"), None, 0))
    try:
        mode = "ChainingModeCBC"
        check(bcrypt.BCryptSetProperty(algorithm, ctypes.c_wchar_p("ChainingMode"), ctypes.c_wchar_p(mode),
                                       (len(mode) + 1) * 2, 0))
        check(bcrypt.BCryptGenerateSymmetricKey(algorithm, ctypes.byref(key), None, 0, _SII_KEY, len(_SII_KEY), 0))
        out, size = ctypes.create_string_buffer(len(data)), ctypes.c_ulong()
        check(bcrypt.BCryptDecrypt(key, data, len(data), None, ctypes.create_string_buffer(iv, 16), 16,
                                   out, len(data), ctypes.byref(size), 0))
        return out.raw
    finally:
        if key:
            bcrypt.BCryptDestroyKey(key)
        bcrypt.BCryptCloseAlgorithmProvider(algorithm, 0)


def unpack(raw: bytes) -> bytes:
    """Return the BSII or text content of a .sii file, whatever container it is in."""
    if raw[:4] != b"ScsC":
        return raw
    size = struct.unpack_from("<I", raw, 52)[0]
    body = raw[56:]
    try:
        data = zlib.decompressobj().decompress(_aes_cbc_decrypt(body[:len(body) // 16 * 16], raw[36:52]))
    except zlib.error as e:
        raise SaveError(f"cannot unpack the save: {e}") from e
    if len(data) != size:
        raise SaveError("unpacked save has the wrong size")
    return data


# ---- money -------------------------------------------------------------------------------------

def _money_offset(data: bytes) -> int:
    """Offset of bank.money_account in BSII data."""
    # The schema of the "bank" structure: u32 0, valid=1, u32 id, name, then (u32 type, name) fields.
    schema = re.search(rb"\x00\x00\x00\x00\x01(.{4})\x04\x00\x00\x00bank(.{4})\x0d\x00\x00\x00money_account",
                       data, re.S)
    if not schema or struct.unpack("<I", schema.group(2))[0] != _BSII_INT64:
        raise SaveError("bank data not found in the save")
    # Its data block: u32 structure id, 0xFF (nameless id), u64 id, then the fields; money is first.
    # The nameless id is the one the economy unit points to in its first field ("bank").
    economy = re.search(rb"\x00\x00\x00\x00\x01(.{4})\x07\x00\x00\x00economy", data, re.S)
    if not economy:
        raise SaveError("economy data not found in the save")
    pointer = re.search(re.escape(economy.group(1)) + rb"\xff.{8}\xff(.{8})", data[economy.end():], re.S)
    if not pointer:
        raise SaveError("bank pointer not found in the save")
    needle = schema.group(1) + b"\xff" + pointer.group(1)
    if data.count(needle) != 1:
        raise SaveError("bank data is ambiguous in the save")
    return data.index(needle) + len(needle)


def read_money(data: bytes) -> int:
    if data[:4] == b"BSII":
        return struct.unpack_from("<q", data, _money_offset(data))[0]
    found = re.search(rb"^\s*money_account:\s*(-?\d+)", data, re.M)
    if not found:
        raise SaveError("bank data not found in the save")
    return int(found.group(1))


def add_money(data: bytes, amount: int) -> bytes:
    money = read_money(data) + amount
    if data[:4] == b"BSII":
        offset = _money_offset(data)
        return data[:offset] + struct.pack("<q", money) + data[offset + 8:]
    return re.sub(rb"^(\s*money_account:\s*)-?\d+", lambda m: m.group(1) + str(money).encode(), data,
                  count=1, flags=re.M)


# ---- finding the save --------------------------------------------------------------------------

def _profile_dirs(documents: Path) -> List[Path]:
    ets2 = documents / "Euro Truck Simulator 2"
    roots = [ets2 / "profiles", ets2 / "steam_profiles"]
    for steam in steam_dirs():
        roots += steam.glob("userdata/*/227300/remote/profiles")
    return [p for root in roots if root.is_dir() for p in root.iterdir() if (p / "profile.sii").is_file()]


def find_save(documents: Path, not_before: float) -> Optional[Path]:
    """Newest game.sii of a profile that uses the permit mod, saved after `not_before`."""
    best: Optional[Tuple[float, Path]] = None
    for profile in _profile_dirs(documents):
        try:
            if MOD_MARKER not in unpack((profile / "profile.sii").read_bytes()):
                continue
        except (OSError, SaveError):
            continue
        for save in profile.glob("save/*/game.sii"):
            modified = save.stat().st_mtime
            if modified >= not_before and (best is None or modified > best[0]):
                best = (modified, save)
    return best[1] if best else None


def profile_name(save: Path) -> str:
    folder = save.parents[2].name
    try:
        return bytes.fromhex(folder).decode("utf-8")
    except ValueError:
        return folder


def pay_into_save(save: Path, amount: int, backup_dir: Path) -> Tuple[int, int]:
    """Add money to a save, or take it when negative but never below 0 (game must be closed).
    Returns (old balance, new balance)."""
    raw = save.read_bytes()
    data = unpack(raw)
    if amount < 0:
        amount = -min(-amount, max(read_money(data), 0))
    if amount == 0:
        return read_money(data), read_money(data)
    edited = add_money(data, amount)
    old, new = read_money(data), read_money(edited)
    if new != old + amount:
        raise SaveError("money check failed, save left alone")

    backup_dir.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y%m%d_%H%M%S")
    shutil.copy2(save, backup_dir / f"{save.parents[2].name}_{save.parent.name}_{stamp}.sii")
    for stale in sorted(backup_dir.glob("*.sii"), key=lambda p: p.stat().st_mtime)[:-KEEP_BACKUPS]:
        stale.unlink(missing_ok=True)

    temp = save.with_suffix(".aptmp")
    temp.write_bytes(edited)
    try:
        os.replace(temp, save)
    except OSError:
        temp.unlink(missing_ok=True)
        raise
    return old, new
