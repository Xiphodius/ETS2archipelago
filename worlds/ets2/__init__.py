import math
from typing import Any, Dict, List

from BaseClasses import Item, ItemClassification, Location, Region, Tutorial
from worlds.AutoWorld import WebWorld, World
from worlds.LauncherComponents import Component, Type, components, launch_subprocess

from .data import (
    BASE, BASE_COUNTRIES, CASH_BONUS, COUNTRIES, COUNTRY_BY_NAME, FINAL_DELIVERY, FUEL_VOUCHER, GAME,
    ITEM_NAME_TO_ID, LOCATION_NAME_TO_ID, REPAIR_VOUCHER, SKILL_POINT, TRAP_ITEMS, VICTORY, city_location_name,
    delivery_location_name, permit_name,
)
from .options import CountryLock, ETS2Options, PlayStyle, StartingCountry, TravelLogic, option_groups
from .traps import NIGHT
from .travel import neighbours, reachable


def launch_client(*args: str) -> None:
    from .client import launch
    launch_subprocess(launch, name="ETS2Client", args=args)


components.append(Component("Euro Truck Simulator 2 Client", func=launch_client,
                            component_type=Type.CLIENT, game_name=GAME))


class ETS2Item(Item):
    game = GAME


class ETS2Location(Location):
    game = GAME


class ETS2Web(WebWorld):
    theme = "partyTime"
    option_groups = option_groups
    tutorials = [Tutorial(
        "Multiworld Setup Guide",
        "How to set up Euro Truck Simulator 2 for Archipelago.",
        "English",
        "setup_en.md",
        "setup/en",
        ["ETS2 APWorld authors"],
    )]


class ETS2World(World):
    """
    Haul cargo across Europe in Euro Truck Simulator 2. Every country is locked behind a permit that
    is shuffled into the multiworld; finished deliveries send checks.
    """
    game = GAME
    web = ETS2Web()
    options_dataclass = ETS2Options
    options: ETS2Options
    topology_present = False

    item_name_to_id = ITEM_NAME_TO_ID
    location_name_to_id = LOCATION_NAME_TO_ID
    item_name_groups = {
        "Permits": {permit_name(c.name) for c in COUNTRIES},
        "Traps": set(TRAP_ITEMS),
    }
    location_name_groups = {
        country.name: {delivery_location_name(country.name, k) for k in range(1, 21)}
        | {city_location_name(city) for city, _ in country.cities}
        for country in COUNTRIES
    }

    def generate_early(self) -> None:
        owned = set(self.options.map_dlcs.value) | {BASE}
        # A country is in the seed when you own at least one DLC that adds cities to it.
        self.cities: Dict[str, List[str]] = {}
        for country in COUNTRIES:
            cities = [city for city, dlc in country.cities if dlc in owned]
            if cities:
                self.cities[country.name] = cities
        self.countries: List[str] = list(self.cities)

        if self.options.starting_country == StartingCountry.option_random:
            self.start_country = self.random.choice(BASE_COUNTRIES)
        else:
            key = self.options.starting_country.current_key  # e.g. "united_kingdom"
            self.start_country = next(c for c in BASE_COUNTRIES if c.lower().replace(" ", "_") == key)

        chosen = [c for c in BASE_COUNTRIES
                  if c in self.options.extra_starting_countries.value and c != self.start_country]
        self.starting_permits: List[str] = [self.start_country] + chosen
        others = [c for c in BASE_COUNTRIES if c not in self.starting_permits]
        extra = min(self.options.extra_starting_permits.value, len(others))
        self.starting_permits += self.random.sample(others, extra)

        self.quick_jobs_only = self.options.play_style == PlayStyle.option_quick_jobs_only
        self.connected_logic = self.quick_jobs_only or self.options.travel_logic == TravelLogic.option_connected

        goal_candidates = [c for c in self.countries if c not in self.starting_permits] or self.countries
        self.final_country: str = self.random.choice(goal_candidates)
        self.final_city: str = self.random.choice(self.cities[self.final_country])
        self.permits_needed: int = max(1, math.ceil(len(self.countries) * self.options.permits_for_goal.value / 100))

    def create_regions(self) -> None:
        menu = Region("Menu", self.player, self.multiworld)
        self.multiworld.regions.append(menu)
        per_country = self.options.deliveries_per_country.value

        regions: Dict[str, Region] = {}
        for country in self.countries:
            region = regions[country] = Region(country, self.player, self.multiworld)
            for k in range(1, per_country + 1):
                name = delivery_location_name(country, k)
                region.locations.append(ETS2Location(self.player, name, LOCATION_NAME_TO_ID[name], region))
            if self.options.city_checks:
                for city in self.cities[country]:
                    name = city_location_name(city)
                    region.locations.append(ETS2Location(self.player, name, LOCATION_NAME_TO_ID[name], region))
            if country == self.final_country:
                goal = ETS2Location(self.player, FINAL_DELIVERY, None, region)
                goal.access_rule = lambda state, n=self.permits_needed: state.has_group("Permits", self.player, n)
                goal.place_locked_item(ETS2Item(VICTORY, ItemClassification.progression, None, self.player))
                region.locations.append(goal)
            self.multiworld.regions.append(region)

        def link(origin: Region, country: str, name: str) -> None:
            origin.connect(regions[country], name,
                           lambda state, p=permit_name(country): state.has(p, self.player))

        if self.connected_logic:
            links = neighbours(self.countries, self.options.map_dlcs.value)
            # Start countries, and countries nothing leads to with the chosen DLCs, are open from the menu.
            linked = reachable(links, self.starting_permits)
            direct = [c for c in self.countries if c in self.starting_permits or c not in linked]
            for a in self.countries:
                for b in sorted(links[a]):
                    link(regions[a], b, f"Drive from {a} to {b}")
        else:
            direct = self.countries
        for country in direct:
            link(menu, country, f"Drive into {country}")

    def create_item(self, name: str) -> ETS2Item:
        if name.endswith(" Permit"):
            classification = ItemClassification.progression
        elif name == SKILL_POINT:
            classification = ItemClassification.useful
        elif name in TRAP_ITEMS:
            classification = ItemClassification.trap
        else:
            classification = ItemClassification.filler
        return ETS2Item(name, classification, ITEM_NAME_TO_ID[name], self.player)

    def create_items(self) -> None:
        for country in self.starting_permits:
            self.multiworld.push_precollected(self.create_item(permit_name(country)))

        pool = [self.create_item(permit_name(c)) for c in self.countries if c not in self.starting_permits]
        open_slots = len(self.multiworld.get_unfilled_locations(self.player)) - len(pool)

        skill_points = self.skill_points = min(self.options.skill_points.value, open_slots)
        pool += [self.create_item(SKILL_POINT) for _ in range(skill_points)]
        open_slots -= skill_points

        if not self.quick_jobs_only:   # Quick Jobs come with a company truck: fuel and repairs are free
            for name, amount in ((FUEL_VOUCHER, self.options.fuel_vouchers.value),
                                 (REPAIR_VOUCHER, self.options.repair_vouchers.value)):
                amount = min(amount, open_slots)
                pool += [self.create_item(name) for _ in range(amount)]
                open_slots -= amount

        traps = [t for t in TRAP_ITEMS if t in self.options.trap_types.value] if self.options.traps else []
        if self.quick_jobs_only:
            traps = [t for t in traps if t != NIGHT]
        trap_chance = self.options.trap_percentage.value if traps else 0
        for _ in range(open_slots):
            if self.random.randint(1, 100) <= trap_chance:
                pool.append(self.create_item(self.random.choice(traps)))
            else:
                pool.append(self.create_item(self.get_filler_item_name()))

        self.multiworld.itempool += pool

    def get_filler_item_name(self) -> str:
        return CASH_BONUS

    def set_rules(self) -> None:
        self.multiworld.completion_condition[self.player] = lambda state: state.has(VICTORY, self.player)

    def fill_slot_data(self) -> Dict[str, Any]:
        return {
            "countries": self.countries,
            "starting_permits": self.starting_permits,
            "deliveries_per_country": self.options.deliveries_per_country.value,
            "city_checks": bool(self.options.city_checks.value),
            "final_country": self.final_country,
            "final_city": self.final_city,
            "permits_needed": self.permits_needed,
            "skill_point_lock": bool(self.options.skill_point_lock.value) and self.skill_points > 0,
            "quick_jobs_only": self.quick_jobs_only,
            "trap_fine": self.options.trap_fine.value,
            "cash_bonus_amount": self.options.cash_bonus_amount.value,
            "mod_job_lock": self.options.country_lock == CountryLock.option_mod,
        }
