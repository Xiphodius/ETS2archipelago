"""Which countries connect to each other, by road or by ferry.

Used by the "connected" travel logic: a country only counts as reachable when you hold its permit and
can get there through other countries you hold permits for. Ferry links come from def/ferry/connection
in the game files (1.62); a third value names the DLC that adds the ferry when owning both countries
does not already imply it.
"""
from __future__ import annotations

from typing import Dict, Iterable, List, Set, Tuple

_ROADS: Dict[str, List[str]] = {
    "Netherlands": ["Belgium", "Germany"],
    "Belgium": ["Germany", "Luxembourg", "France"],
    "Luxembourg": ["Germany", "France"],
    "France": ["Germany", "Switzerland", "Italy", "Spain"],
    "Spain": ["Portugal"],
    "Germany": ["Switzerland", "Austria", "Czech Republic", "Poland", "Denmark"],
    "Switzerland": ["Italy", "Austria"],
    "Austria": ["Italy", "Slovenia", "Hungary", "Slovakia", "Czech Republic"],
    "Italy": ["Slovenia"],
    "Czech Republic": ["Poland", "Slovakia"],
    "Slovakia": ["Poland", "Hungary"],
    "Poland": ["Lithuania", "Russia"],
    "Lithuania": ["Latvia", "Russia"],
    "Latvia": ["Estonia", "Russia"],
    "Estonia": ["Russia"],
    "Finland": ["Russia", "Sweden", "Norway"],
    "Sweden": ["Norway", "Denmark"],
    "Hungary": ["Romania", "Serbia", "Croatia", "Slovenia"],
    "Romania": ["Bulgaria", "Serbia"],
    "Bulgaria": ["Serbia", "North Macedonia", "Greece", "Turkey"],
    "Greece": ["Turkey", "North Macedonia", "Albania"],
    "Slovenia": ["Croatia"],
    "Croatia": ["Bosnia and Herzegovina", "Serbia", "Montenegro"],
    "Bosnia and Herzegovina": ["Serbia", "Montenegro"],
    "Serbia": ["Montenegro", "Kosovo", "North Macedonia"],
    "Montenegro": ["Kosovo", "Albania"],
    "Kosovo": ["Albania", "North Macedonia"],
    "Albania": ["North Macedonia"],
}

_FERRIES: List[Tuple[str, str, str]] = [
    ("France", "United Kingdom", ""),            # Calais - Dover, Channel Tunnel, Roscoff - Plymouth
    ("Netherlands", "United Kingdom", ""),       # Europoort - Harwich / Hull, IJmuiden - Tyne
    ("Germany", "Denmark", ""),                  # Rostock - Gedser
    ("Germany", "Sweden", ""),                   # Rostock - Trelleborg
    ("Denmark", "United Kingdom", ""),           # Esbjerg - Hull
    ("Denmark", "Norway", ""),                   # Hirtshals - Kristiansand / Bergen / Stavanger
    ("Denmark", "Sweden", ""),                   # Frederikshavn - Goteborg
    ("Poland", "Sweden", "Going East!"),         # Gdansk - Nynashamn, Gdynia - Karlskrona
    ("Germany", "Finland", "Beyond the Baltic Sea"),   # Travemunde - Helsinki
    ("Germany", "Latvia", ""),                   # Travemunde - Liepaja
    ("Sweden", "Latvia", ""),                    # Nynashamn - Ventspils
    ("Sweden", "Estonia", ""),                   # Kapellskar - Paldiski
    ("Finland", "Estonia", ""),                  # Helsinki - Tallinn
    ("Italy", "Albania", ""),                    # Bari / Ancona - Durres
    ("Italy", "Croatia", ""),                    # Ancona - Split
    ("Italy", "Greece", ""),                     # Ancona / Bari / Trieste - Igoumenitsa / Patras
    ("Italy", "Spain", ""),                      # Napoli / Porto Torres - Barcelona, Palermo - Valencia
    ("Spain", "United Kingdom", ""),             # Bilbao / Santander - Plymouth
    ("Netherlands", "Iceland", ""),              # Europoort - Thorlakshofn
    ("Denmark", "Iceland", ""),                  # Hirtshals - Seydisfjordur
    ("Norway", "Iceland", "Nordic Horizons"),    # Alesund - Seydisfjordur
]


def neighbours(countries: Iterable[str], owned_dlcs: Iterable[str]) -> Dict[str, Set[str]]:
    """Links between the given countries, in both directions."""
    links: Dict[str, Set[str]] = {c: set() for c in countries}
    owned = set(owned_dlcs)
    pairs = [(a, b, "") for a, others in _ROADS.items() for b in others] + _FERRIES
    for a, b, dlc in pairs:
        if a in links and b in links and (not dlc or dlc in owned):
            links[a].add(b)
            links[b].add(a)
    return links


def reachable(links: Dict[str, Set[str]], start: Iterable[str]) -> Set[str]:
    """Every country that can be reached from `start` when all permits are held."""
    seen, todo = set(start), list(start)
    while todo:
        for other in links[todo.pop()] - seen:
            seen.add(other)
            todo.append(other)
    return seen
