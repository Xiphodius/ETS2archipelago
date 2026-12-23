"""Build the "Archipelago Permits" ETS2 mod from the player's unlocked permits.

How it locks countries: every trailer definition in the game (def/vehicle/trailer_defs) gets a
`country_validity` list that only contains unlocked countries. The game only generates company jobs
for trailers that are valid in the job's countries, so Quick Jobs and the Freight Market stop offering
jobs from or to locked countries. Trailers that already had a country list keep only the unlocked part
of it; if nothing is left they are limited to the game's hidden test country, so they never appear.

The mod also colours unlocked countries green on the world map and adds "(locked)" to the names
of locked countries (see map_tint.py).

With the skill point lock it also caps the player level at the number of Skill Point items received, by
making the XP for the next level unreachable (def/economy_data_xp.sii). XP you earn is kept, so the
level goes up as soon as the next Skill Point arrives and the mod is rebuilt.

What it cannot do: hide countries on the world map, or filter Cargo Market jobs for your own trailer.
The client still refuses checks for deliveries in locked countries.

ETS2 keeps an active mod file locked until the game closes, so an update is written (and seen)
after restarting the game.
"""
from __future__ import annotations

import ctypes
import io
import os
import re
import sys
import zipfile
from pathlib import Path
from typing import Dict, Iterable, List, Optional

from .game_link import steam_dirs
from .scs_archive import ScsArchive

MOD_FILE_NAME = "archipelago_permits.scs"
TRAILER_DEF_DIR = "def/vehicle/trailer_defs"
NOWHERE_COUNTRY = "x_land"  # exists in the game's country list but has no roads
UNIT_RE = re.compile(r"(trailer_def\s*:\s*[\w.]+\s*\{)(.*?)(\n\s*\})", re.S)
VALIDITY_RE = re.compile(r"^[ \t]*country_validity\[\]\s*:\s*(\w+)[^\n]*\n?", re.M)

XP_FILE = "def/economy_data_xp.sii"
UNREACHABLE_XP = 10_000_000   # per level; small enough that the sum over all levels fits in 32 bits
LEVEL_RE = re.compile(r"^([ \t]*level_xp\[(\d+)\]:[ \t]*)\d+", re.M)

MANIFEST = """SiiNunit
{
mod_package : .package_name
{
	package_version: "{version}"
	display_name: "Archipelago Permits"
	author: "Archipelago ETS2 client"
	category[]: "other"
	compatible_versions[]: "{game_version}"
	description_file: "description.txt"
}
}
"""


def find_game_dir() -> Optional[Path]:
    libraries = steam_dirs()
    for steam in list(libraries):
        vdf = steam / "steamapps" / "libraryfolders.vdf"
        if vdf.exists():
            libraries += [Path(p.replace("\\\\", "/"))
                          for p in re.findall(r'"path"\s+"([^"]+)"', vdf.read_text("utf-8", "replace"))]
    for lib in libraries:
        game = lib / "steamapps" / "common" / "Euro Truck Simulator 2"
        if (game / "def.scs").exists():
            return game
    return None


def find_mod_dir() -> Path:
    documents = Path.home() / "Documents"
    if sys.platform == "win32":
        buf = ctypes.create_unicode_buffer(260)
        if ctypes.windll.shell32.SHGetFolderPathW(None, 5, None, 0, buf) == 0:  # CSIDL_PERSONAL
            documents = Path(buf.value)
    return documents / "Euro Truck Simulator 2" / "mod"


def game_version_mask(game: Path) -> str:
    """The installed game's version as a manifest mask, e.g. "1.62.*" (read from version.scs)."""
    try:
        with ScsArchive(str(game / "version.scs")) as archive:
            data = archive.read("version.sii") or b""
        found = re.search(rb'version:\s*"(\d+)\.(\d+)', data)
        if found:
            return f"{found.group(1).decode()}.{found.group(2).decode()}.*"
    except (OSError, ValueError):
        pass
    return "1.62.*"


def _walk(archive: ScsArchive, path: str, out: List[str]) -> None:
    listing = archive.listdir(path)
    if not listing:
        return
    dirs, files = listing
    out += [f"{path}/{f}" for f in files if f.endswith(".sii")]
    for d in dirs:
        _walk(archive, f"{path}/{d}", out)


def read_trailer_defs(game: Path) -> Dict[str, str]:
    """All trailer definition files from the base game and every installed DLC (path -> text)."""
    archives = [game / "def.scs"] + sorted(game.glob("dlc_*.scs"))
    files: Dict[str, str] = {}
    for scs in archives:
        try:
            with ScsArchive(str(scs)) as archive:
                paths: List[str] = []
                _walk(archive, TRAILER_DEF_DIR, paths)
                for path in paths:
                    data = archive.read(path)
                    if data:
                        files[path] = data.decode("utf-8", "replace").lstrip("\ufeff")
        except (OSError, ValueError):
            continue  # not a HashFS v2 archive or unreadable: skip
    return files


def read_xp_table(game: Path) -> Optional[str]:
    with ScsArchive(str(game / "def.scs")) as archive:
        data = archive.read(XP_FILE)
    return data.decode("utf-8", "replace").lstrip("\ufeff") if data else None


def cap_level(xp_table: str, level: int) -> str:
    """Level table in which `level` is the highest level that can be reached."""
    return LEVEL_RE.sub(lambda m: m.group(1) + str(UNREACHABLE_XP) if int(m.group(2)) >= level else m.group(0),
                        xp_table)


def restrict(text: str, allowed: Iterable[str]) -> str:
    """Rewrite every trailer_def unit in a file so it is only valid in `allowed` countries."""
    allowed = list(allowed)

    def fix(match: "re.Match[str]") -> str:
        head, body, tail = match.groups()
        existing = VALIDITY_RE.findall(body)
        body = VALIDITY_RE.sub("", body)
        countries = [c for c in existing if c in allowed] if existing else allowed
        if not countries:
            countries = [NOWHERE_COUNTRY]
        lines = "".join(f"\n\tcountry_validity[]: {c}" for c in countries)
        return f"{head}{lines}{body}{tail}"

    return UNIT_RE.sub(fix, text)


def build_mod(trailer_defs: Dict[str, str], allowed_tokens: List[str], unlocked_names: List[str],
              version: int, game_version: str = "1.62.*",
              extra_files: Optional[Dict[str, bytes]] = None) -> bytes:
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("manifest.sii", MANIFEST.replace("{version}", str(version)).replace("{game_version}", game_version))
        zf.writestr("description.txt",
                    "Generated by the Archipelago ETS2 client. Countries you hold a permit for are green\n"
                    "on the world map." + (" Company jobs are only offered there." if trailer_defs else "") + "\n\n"
                    "Unlocked: " + ", ".join(sorted(unlocked_names)) + "\n")
        for path, text in trailer_defs.items():
            zf.writestr(path, restrict(text, allowed_tokens))
        for path, data in (extra_files or {}).items():
            zf.writestr(path, data)
    return out.getvalue()


def write_mod(mod_dir: Path, data: bytes) -> Path:
    """Write the mod atomically. Raises PermissionError if the game holds the old file open."""
    mod_dir.mkdir(parents=True, exist_ok=True)
    target = mod_dir / MOD_FILE_NAME
    temp = mod_dir / (MOD_FILE_NAME + ".tmp")
    temp.write_bytes(data)
    try:
        os.replace(temp, target)
    except PermissionError:
        temp.unlink(missing_ok=True)
        raise
    return target
