"""Game data for Euro Truck Simulator 2.

The countries and cities come from generated_cities.py, which tools/extract_cities.py builds
from the game files. IDs are stable: they come from the append-only tools/id_registry.json.
"""
from __future__ import annotations

import unicodedata
from dataclasses import dataclass
from typing import Dict, List, Tuple

from .generated_cities import CITIES, COUNTRY_ORDER

GAME = "Euro Truck Simulator 2"

ITEM_BASE_ID = 7_812_000
LOCATION_BASE_ID = 7_812_000

# The most "Delivery k" locations a single country can have (option upper bound).
MAX_DELIVERIES_PER_COUNTRY = 20

# DLC names, as used in the `map_dlcs` option. "Base Game" is always owned.
BASE = "Base Game"
MAP_DLCS: List[str] = [
    "Going East!", "Scandinavia", "Vive la France!", "Italia", "Beyond the Baltic Sea",
    "Road to the Black Sea", "Iberia", "West Balkans", "Greece", "Nordic Horizons", "Iceland",
    "Krone Trailer Pack", "Feldbinder Trailer Pack",
]


@dataclass(frozen=True)
class Country:
    name: str
    dlc: str                             # DLC of its first city (base game if it has any base city)
    cities: Tuple[Tuple[str, str], ...]  # (city name, DLC that adds it)


_DLC_RANK = {dlc: i for i, dlc in enumerate([BASE] + MAP_DLCS)}
_by_country: Dict[str, List[Tuple[str, str]]] = {name: [] for name in COUNTRY_ORDER}
for _id, _name, _local, _country, _dlc, _ in CITIES:
    _by_country[_country].append((_name, _dlc))

COUNTRIES: List[Country] = [
    Country(name, min((d for _, d in cities), key=_DLC_RANK.__getitem__), tuple(sorted(cities)))
    for name, cities in _by_country.items() if cities
]
COUNTRY_BY_NAME: Dict[str, Country] = {c.name: c for c in COUNTRIES}
BASE_COUNTRIES: List[str] = [c.name for c in COUNTRIES if c.dlc == BASE]

# game city id ("prague") -> (display name, country)
CITY_BY_ID: Dict[str, Tuple[str, str]] = {cid: (name, country) for cid, name, _, country, _, _ in CITIES}

def normalize(name: str) -> str:
    """Casefold and strip accents so 'Kraków', 'krakow' and 'KRAKOW' all match."""
    decomposed = unicodedata.normalize("NFKD", name.strip().casefold())
    stripped = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    return (stripped.replace("ı", "i").replace("ł", "l").replace("ø", "o").replace("æ", "ae")
            .replace("ð", "d").replace("þ", "th").replace("_", " "))


# normalized English name, local name or game id -> (English name, country)
CITY_LOOKUP: Dict[str, Tuple[str, str]] = {}
for _cid, _name, _local, _country, _, _ in CITIES:
    CITY_LOOKUP[normalize(_name)] = (_name, _country)
for _cid, _name, _local, _country, _, _ in CITIES:
    CITY_LOOKUP.setdefault(normalize(_local), (_name, _country))
    CITY_LOOKUP.setdefault(normalize(_cid), (_name, _country))


def find_city(name_or_id: str) -> Tuple[str, str] | None:
    """Return (English city name, country) for a game city id, an English name or a local name."""
    if name_or_id in CITY_BY_ID:
        return CITY_BY_ID[name_or_id]
    return CITY_LOOKUP.get(normalize(name_or_id))


# ---- Names -------------------------------------------------------------------

def permit_name(country: str) -> str:
    return f"{country} Permit"


def delivery_location_name(country: str, index: int) -> str:
    return f"{country}: Delivery {index}"


def city_location_name(city: str) -> str:
    return f"Deliver to {city}"


FINAL_DELIVERY = "Final Delivery"
VICTORY = "Victory"

# ---- Items -------------------------------------------------------------------

SKILL_POINT = "Skill Point"
CASH_BONUS = "Cash Bonus"
FUEL_VOUCHER = "Fuel Voucher"
REPAIR_VOUCHER = "Repair Voucher"
FILLER_ITEMS = [CASH_BONUS, FUEL_VOUCHER, REPAIR_VOUCHER]
TRAP_ITEMS = ["Speed Limit Trap", "Night Shift Trap", "Weather Warning Trap"]

# Permits use the country's registry index; other items start at +200.
ITEM_NAME_TO_ID: Dict[str, int] = {}
for _i, _country in enumerate(COUNTRY_ORDER):
    ITEM_NAME_TO_ID[permit_name(_country)] = ITEM_BASE_ID + _i
for _i, _name in enumerate([SKILL_POINT] + FILLER_ITEMS + TRAP_ITEMS):
    ITEM_NAME_TO_ID[_name] = ITEM_BASE_ID + 200 + _i

# ---- Locations ---------------------------------------------------------------
# country i, delivery k -> BASE + i*MAX + (k-1); city with registry index j -> BASE + 10_000 + j.

LOCATION_NAME_TO_ID: Dict[str, int] = {}
for _i, _country in enumerate(COUNTRY_ORDER):
    for _k in range(1, MAX_DELIVERIES_PER_COUNTRY + 1):
        LOCATION_NAME_TO_ID[delivery_location_name(_country, _k)] = (
            LOCATION_BASE_ID + _i * MAX_DELIVERIES_PER_COUNTRY + (_k - 1))
for _cid, _name, _local, _country, _dlc, _index in CITIES:
    LOCATION_NAME_TO_ID[city_location_name(_name)] = LOCATION_BASE_ID + 10_000 + _index

LOCATION_ID_TO_NAME: Dict[int, str] = {v: k for k, v in LOCATION_NAME_TO_ID.items()}
ITEM_ID_TO_NAME: Dict[int, str] = {v: k for k, v in ITEM_NAME_TO_ID.items()}
