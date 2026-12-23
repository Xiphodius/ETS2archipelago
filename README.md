# Euro Truck Simulator 2 for Archipelago

Play Euro Truck Simulator 2 as part of an [Archipelago](https://archipelago.gg) multiworld randomizer. Almost all of
Europe is locked, and you drive to get it back.

- **Countries are locked** behind Country Permits, which are shuffled through the games of all players.
- **Deliveries are your checks.** The client sees them automatically, so there's nothing to type.
- **The world map shows your progress:** unlocked countries turn green.
- **Win** by collecting enough permits and making one final delivery to a random city.
- Cash Bonuses, Skill Points, and traps such as a speed limit or a ban on cruise control.
- All map DLCs up to Nordic Horizons, Greece and Iceland are supported, and none are required.

> **AI disclaimer:** this project was made entirely with AI. The code, installer, documentation and explainer video were
> created with Claude (Anthropic), and the video uses an AI voice (Kokoro). Xiphodius came up with the project, directed
> it and tested it in the game. The telemetry plugin is not part of this: it was made by RenCloud. The client edits your
> ETS2 save, so keep your own backup of anything important, and please report mistakes under Issues.

## Install

1. Install [Archipelago](https://github.com/ArchipelagoMW/Archipelago/releases) 0.6.2 or newer.
2. Download `ETS2-Archipelago-VERSION.zip` from the **Releases** page of this repository and extract it.
3. Double-click **Install.bat**.
4. Follow the [installation manual](INSTALL.md) to create a game and turn on the mod.

Windows only. Made for ETS2 1.62 and tested with Archipelago 0.6.7.

## Good to know

- **Your save:** the client adds Cash Bonuses and takes trap fines by editing your newest ETS2 save after you close the
  game. It copies the original to `ets2_save_backups` in the Archipelago folder first. `/money off` stops this.
- **Restarts:** a permit works immediately, but the green map and the level cap only update when ETS2 starts.
- **Vouchers** for fuel and repairs are honour rule.
- **Level cap** (`skill_point_lock`): use a new ETS2 profile. It also holds back hired drivers.
- The level cap, `/restart` and trap fines have only been tested in simulations so far. Reports are welcome.

## Options

All options are explained in [Euro Truck Simulator 2.yaml](Euro%20Truck%20Simulator%202.yaml). The main ones:

| Option | What it does |
|---|---|
| `map_dlcs` | The map DLCs you own |
| `starting_country`, `extra_starting_countries` | Where you begin |
| `deliveries_per_country`, `city_checks` | How long the game is |
| `permits_for_goal` | Share of the permits you need to win |
| `country_lock` | `client`: permits work at once. `mod`: the job board only shows unlocked countries, but each permit needs a restart |
| `play_style` | Any job, or Quick Jobs only |
| `travel_logic` | Whether a country must be reachable through unlocked countries before the game expects it of you |
| `skill_points`, `skill_point_lock` | Skill Point items and the level cap |
| `traps`, `trap_types`, `trap_percentage`, `trap_fine` | Which traps, how many, and what breaking the rule costs |

## For developers

| Path | What it is |
|---|---|
| `worlds/ets2/` | The world: `options.py`, `__init__.py` (logic), `travel.py` (road and ferry links), `client.py`, `telemetry.py`, `traps.py`, `game_link.py` (saves, Steam), `permit_mod.py` and `map_tint.py` (the mod), `scs_archive.py` and `gdeflate.py` (game file readers) |
| `build_apworld.py` | Builds `ets2.apworld`; `--install` also copies it into Archipelago |
| `build_release.py` | Builds the release zip |
| `installer/` | The installer for players |
| `tools/extract_cities.py` | Rebuilds the city list from an ETS2 install. Run it after a new map DLC and add its archive to `ARCHIVES` |
| `tools/id_registry.json` | Keeps location IDs stable; only ever append to it |

The client reads the shared memory of scs-sdk-plugin revision 12 (v1.12.x). The repository contains no game files: the
mod is built on the player's PC from their own ETS2 install.

## Credits and licence

The code is available under the [MIT License](LICENSE). The telemetry plugin is
[scs-sdk-plugin](https://github.com/RenCloud/scs-sdk-plugin) by RenCloud. See
[THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).

This is an unofficial fan project, not affiliated with SCS Software or the Archipelago team. Euro Truck Simulator 2 is a
trademark of SCS Software.
