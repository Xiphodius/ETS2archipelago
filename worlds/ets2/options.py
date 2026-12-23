from dataclasses import dataclass

from Options import Choice, DefaultOnToggle, OptionGroup, OptionSet, PerGameCommonOptions, Range, Toggle

from .data import BASE_COUNTRIES, MAP_DLCS, TRAP_ITEMS


class MapDLCs(OptionSet):
    """Which map DLCs you own. Countries from DLCs you don't list are left out of the seed.
    Valid values: Going East!, Scandinavia, Vive la France!, Italia, Beyond the Baltic Sea,
    Road to the Black Sea, Iberia, West Balkans, Greece, Nordic Horizons, Iceland,
    Krone Trailer Pack, Feldbinder Trailer Pack (each adds one German city)"""
    display_name = "Map DLCs Owned"
    valid_keys = MAP_DLCS
    default = []


class StartingCountry(Choice):
    """The country whose permit you start with. Only base-game countries can be picked."""
    display_name = "Starting Country"
    option_random = 0
    option_austria = 1
    option_belgium = 2
    option_czech_republic = 3
    option_france = 4
    option_germany = 5
    option_italy = 6
    option_luxembourg = 7
    option_netherlands = 8
    option_poland = 9
    option_switzerland = 10
    option_united_kingdom = 11
    option_slovakia = 12
    default = 5


class ExtraStartingCountries(OptionSet):
    """Base-game countries whose permits you also start with, e.g. [Germany].
    Valid values: Austria, Belgium, Czech Republic, France, Germany, Italy, Luxembourg, Netherlands,
    Poland, Slovakia, Switzerland, United Kingdom"""
    display_name = "Extra Starting Countries"
    valid_keys = BASE_COUNTRIES
    default = []


class ExtraStartingPermits(Range):
    """How many extra RANDOM base-game permits you start with, on top of the countries above. More permits = a less cramped start."""
    display_name = "Extra Starting Permits"
    range_start = 0
    range_end = 5
    default = 1


class DeliveriesPerCountry(Range):
    """How many 'Country: Delivery N' checks each country has. Delivery N is sent on your
    N-th finished job that ends in that country."""
    display_name = "Deliveries per Country"
    range_start = 1
    range_end = 20
    default = 4


class CityChecks(Toggle):
    """Add a 'Deliver to <City>' check for every city in the seed (about 150 to 200 extra checks
    with all DLCs). Long seed!"""
    display_name = "City Checks"


class PermitsForGoal(Range):
    """Percentage of all country permits you must hold before the Final Delivery counts."""
    display_name = "Permits Needed for Goal (%)"
    range_start = 25
    range_end = 100
    default = 75


class SkillPoints(Range):
    """How many Skill Point items are shuffled in. See skill_point_lock for how they are enforced."""
    display_name = "Skill Point Items"
    range_start = 0
    range_end = 30
    default = 6


class FuelVouchers(Range):
    """How many Fuel Vouchers (a free refuel, honour rule) are shuffled in, if there is room.
    Always 0 with quick_jobs_only, where you never pay for fuel."""
    display_name = "Fuel Vouchers"
    range_start = 0
    range_end = 50
    default = 10


class RepairVouchers(Range):
    """How many Repair Vouchers (a free repair, honour rule) are shuffled in, if there is room.
    Always 0 with quick_jobs_only, where you never pay for repairs."""
    display_name = "Repair Vouchers"
    range_start = 0
    range_end = 50
    default = 10


class CashBonusAmount(Range):
    """How much money one Cash Bonus is worth. Every check without another item holds a Cash Bonus."""
    display_name = "Cash Bonus Amount"
    range_start = 1000
    range_end = 100000
    default = 10000


class TrapFine(Range):
    """Money you lose when you break a trap's rule. The client checks the rules through telemetry and takes the
    fine from your save after you close ETS2 (never below 0). 0 = warnings only."""
    display_name = "Trap Fine"
    range_start = 0
    range_end = 100000
    default = 20000


class CountryLock(Choice):
    """How locked countries are enforced.
    client: a new permit works immediately. The job board shows every country; the client warns you when a
    job involves a locked one, and such a delivery does not count.
    mod: the job board only offers jobs between unlocked countries, but a new permit needs an ETS2 restart."""
    display_name = "Country Lock"
    option_client = 0
    option_mod = 1
    default = 0


class SkillPointLock(DefaultOnToggle):
    """On: the permit mod caps your in-game level at the number of Skill Point items you received, so
    driving XP alone gives no skill points. Hired drivers use the same level table and are capped too.
    Use a new ETS2 profile. Has no effect when skill_points is 0.
    Off: honour rule, only spend as many skill points as you received from Archipelago."""
    display_name = "Skill Point Lock"


class PlayStyle(Choice):
    """any_job: every company job counts, with your own truck or a Quick Job.
    quick_jobs_only: only Quick Jobs count (checked by the client through telemetry). This always uses
    the connected travel logic."""
    display_name = "Play Style"
    option_any_job = 0
    option_quick_jobs_only = 1
    default = 0


class TravelLogic(Choice):
    """When does Archipelago expect you to deliver in a country?
    connected: you hold its permit AND can reach it by road or ferry through countries you hold permits for.
    permits_only: you hold its permit, however far away it is (you may have to drive there empty)."""
    display_name = "Travel Logic"
    option_connected = 0
    option_permits_only = 1
    default = 0


class Traps(DefaultOnToggle):
    """Allow trap items at all."""
    display_name = "Traps"


class TrapTypes(OptionSet):
    """Which traps can appear.
    Speed Limit Trap: stay under 60 km/h for one whole job.
    Night Shift Trap: start a job between 20:00 and 06:00. Never applies to Quick Jobs, and is left out with
    quick_jobs_only, because you can't choose when those start.
    Weather Warning Trap: no cruise control for one whole job."""
    display_name = "Trap Types"
    valid_keys = TRAP_ITEMS
    default = TRAP_ITEMS


class TrapPercentage(Range):
    """Percentage of the checks left after permits, Skill Points and vouchers that hold a trap instead of a
    Cash Bonus. Ignored when traps are off."""
    display_name = "Trap Percentage"
    range_start = 0
    range_end = 100
    default = 15


@dataclass
class ETS2Options(PerGameCommonOptions):
    map_dlcs: MapDLCs
    starting_country: StartingCountry
    extra_starting_countries: ExtraStartingCountries
    extra_starting_permits: ExtraStartingPermits
    deliveries_per_country: DeliveriesPerCountry
    city_checks: CityChecks
    permits_for_goal: PermitsForGoal
    skill_points: SkillPoints
    skill_point_lock: SkillPointLock
    fuel_vouchers: FuelVouchers
    repair_vouchers: RepairVouchers
    cash_bonus_amount: CashBonusAmount
    country_lock: CountryLock
    play_style: PlayStyle
    travel_logic: TravelLogic
    traps: Traps
    trap_types: TrapTypes
    trap_percentage: TrapPercentage
    trap_fine: TrapFine


option_groups = [
    OptionGroup("Map", [MapDLCs, StartingCountry, ExtraStartingCountries, ExtraStartingPermits]),
    OptionGroup("Checks", [DeliveriesPerCountry, CityChecks, PermitsForGoal]),
    OptionGroup("Rules", [CountryLock, PlayStyle, TravelLogic]),
    OptionGroup("Items", [SkillPoints, SkillPointLock, FuelVouchers, RepairVouchers, CashBonusAmount,
                          Traps, TrapTypes, TrapPercentage, TrapFine]),
]
