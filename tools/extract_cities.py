"""Read every city (and its country) straight from your ETS2 install and write
worlds/ets2/generated_cities.py for the APWorld.

    python tools/extract_cities.py                       # finds ETS2 through Steam
    python tools/extract_cities.py "F:/SteamLibrary/steamapps/common/Euro Truck Simulator 2"

Location IDs stay stable between runs: tools/id_registry.json remembers the number given to every
city and country and is only ever appended to. Commit it together with generated_cities.py.
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from typing import Dict, List, Optional, Tuple

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "worlds" / "ets2"))
from game_link import steam_dirs  # noqa: E402
from scs_archive import ScsArchive  # noqa: E402  (shared with the client)

ROOT = Path(__file__).resolve().parent.parent
OUTPUT = ROOT / "worlds" / "ets2" / "generated_cities.py"
REGISTRY = Path(__file__).resolve().parent / "id_registry.json"

BASE = "Base Game"
# archive name -> DLC name used in the YAML. Order matters: a city belongs to the first archive it is in.
ARCHIVES: List[Tuple[str, str]] = [
    ("def", BASE),
    ("dlc_east", "Going East!"),
    ("dlc_north", "Scandinavia"),
    ("dlc_fr", "Vive la France!"),
    ("dlc_it", "Italia"),
    ("dlc_balt", "Beyond the Baltic Sea"),
    ("dlc_balkan_e", "Road to the Black Sea"),
    ("dlc_iberia", "Iberia"),
    ("dlc_balkan_w", "West Balkans"),
    ("dlc_greece", "Greece"),
    ("dlc_polar", "Nordic Horizons"),
    ("dlc_iceland", "Iceland"),
    ("dlc_krone", "Krone Trailer Pack"),
    ("dlc_feldbinder", "Feldbinder Trailer Pack"),
]

# Country ids used inside the game files -> English names used in the APWorld.
COUNTRY_NAMES: Dict[str, str] = {
    "austria": "Austria", "belgium": "Belgium", "czech": "Czech Republic", "france": "France",
    "germany": "Germany", "italy": "Italy", "luxembourg": "Luxembourg", "netherlands": "Netherlands",
    "poland": "Poland", "switzerland": "Switzerland", "uk": "United Kingdom", "hungary": "Hungary",
    "slovakia": "Slovakia", "denmark": "Denmark", "norway": "Norway", "sweden": "Sweden",
    "estonia": "Estonia", "latvia": "Latvia", "lithuania": "Lithuania", "finland": "Finland",
    "russia": "Russia", "romania": "Romania", "bulgaria": "Bulgaria", "turkey": "Turkey", "spain": "Spain",
    "portugal": "Portugal", "croatia": "Croatia", "slovenia": "Slovenia", "bosnia": "Bosnia and Herzegovina",
    "serbia": "Serbia", "montenegro": "Montenegro", "albania": "Albania", "macedonia": "North Macedonia",
    "kosovo": "Kosovo", "greece": "Greece", "iceland": "Iceland",
}
SKIP_COUNTRIES = {"x_land"}  # test/event countries

CITY_RE = re.compile(r"city_data\s*:\s*city\.(\w+)\s*\{(.*?)\n\s*\}", re.S)
INCLUDE_RE = re.compile(r'@include\s+"([^"]+)"')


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


def text(data: bytes) -> str:
    return data.decode("utf-8", "replace").lstrip("\ufeff")


def english_names(game: Path) -> Dict[str, str]:
    """Localization key -> English (en_us) text, from locale.scs."""
    path = game / "locale.scs"
    if not path.exists():
        return {}
    with ScsArchive(str(path)) as archive:
        data = archive.read("locale/en_us/localization.sui")
    if data is None:
        return {}
    return dict(re.findall(r'key\[\]:\s*"([^"]*)"\s*val\[\]:\s*"([^"]*)"', text(data)))


def cities_in_archive(archive: ScsArchive, base: bool) -> List[Tuple[str, str, str, str]]:
    """Return (city id, local name, localization key, country id) for every city the archive defines."""
    listing = archive.listdir("def")
    if not listing:
        return []
    if base:
        lists = ["city.sii"]
    else:
        lists = [f for f in listing[1] if f.startswith("city.") and f.endswith(".sii")]
    found: List[Tuple[str, str, str, str]] = []
    for list_file in lists:
        data = archive.read(f"def/{list_file}")
        if data is None:
            continue
        for include in INCLUDE_RE.findall(text(data)):
            path = include.lstrip("/") if include.startswith("/") else f"def/{include}"
            sui = archive.read(path)
            if sui is None:
                print(f"  ! {archive.path}: missing {path}")
                continue
            for city_id, body in CITY_RE.findall(text(sui)):
                name = re.search(r'city_name\s*:\s*"([^"]*)"', body)
                key = re.search(r'city_name_localized\s*:\s*"@@([^"@]*)@@"', body)
                country = re.search(r"country\s*:\s*(\w+)", body)
                if name and country:
                    found.append((city_id, name.group(1), key.group(1) if key else city_id,
                                  country.group(1).lower()))
    return found


def main() -> None:
    game = Path(sys.argv[1]) if len(sys.argv) > 1 else find_game_dir()
    if not game or not (game / "def.scs").exists():
        sys.exit("Euro Truck Simulator 2 not found. Pass its folder as an argument.")
    print(f"Reading {game}")

    known = {name for name, _ in ARCHIVES}
    for scs in sorted(game.glob("dlc_*.scs")):
        if scs.stem in known:
            continue
        with ScsArchive(str(scs)) as archive:
            listing = archive.listdir("def")
            if listing and any(f.startswith("city.") for f in listing[1]):
                print(f"  ? {scs.name} defines cities but is not in ARCHIVES. Add it if it is a new map DLC.")

    english = english_names(game)
    cities: Dict[str, Tuple[str, str, str, str]] = {}  # city id -> (english, local, country id, dlc)
    for archive_name, dlc in ARCHIVES:
        path = game / f"{archive_name}.scs"
        if not path.exists():
            print(f"  - {archive_name}.scs not installed, skipping {dlc}")
            continue
        with ScsArchive(str(path)) as archive:
            new = 0
            for city_id, local, key, country in cities_in_archive(archive, base=archive_name == "def"):
                if country in SKIP_COUNTRIES or city_id in cities:
                    continue
                if country not in COUNTRY_NAMES:
                    print(f"  ? unknown country '{country}' for city {city_id}; add it to COUNTRY_NAMES")
                    continue
                cities[city_id] = (english.get(key, local), local, country, dlc)
                new += 1
            print(f"  {dlc:26} {new:3} cities")

    registry = json.loads(REGISTRY.read_text("utf-8")) if REGISTRY.exists() else {"countries": [], "cities": []}
    for country in COUNTRY_NAMES.values():
        if country not in registry["countries"]:
            registry["countries"].append(country)
    for city_id in sorted(cities):
        if city_id not in registry["cities"]:
            registry["cities"].append(city_id)
    REGISTRY.write_text(json.dumps(registry, indent=1, ensure_ascii=False), "utf-8")

    city_index = {c: i for i, c in enumerate(registry["cities"])}
    rows = sorted(cities.items(), key=lambda kv: city_index[kv[0]])
    lines = [
        '"""GENERATED by tools/extract_cities.py from the game files. Do not edit by hand."""',
        "",
        "# Country names in ID order (index = permit/location number). Append-only.",
        f"COUNTRY_ORDER = {json.dumps(registry['countries'], ensure_ascii=False, indent=4)}",
        "",
        "# (city id, English name, local name, country, DLC, stable index)",
        "CITIES = [",
    ]
    for city_id, (name, local, country, dlc) in rows:
        lines.append(f"    ({city_id!r}, {name!r}, {local!r}, {COUNTRY_NAMES[country]!r}, {dlc!r}, "
                     f"{city_index[city_id]}),")
    lines.append("]")
    lines += ["", "# English country name -> country id used in the game files",
              f"COUNTRY_TOKENS = {json.dumps({v: k for k, v in COUNTRY_NAMES.items()}, ensure_ascii=False, indent=4)}"]
    OUTPUT.write_text("\n".join(lines) + "\n", "utf-8")
    print(f"Wrote {len(rows)} cities in {len({c[2] for c in cities.values()})} countries to {OUTPUT}")


if __name__ == "__main__":
    main()
