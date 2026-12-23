# Euro Truck Simulator 2 Setup Guide

## What you need
- Euro Truck Simulator 2 (plus the map DLCs you list in your YAML)
- Archipelago 0.6.2 or newer
- `ets2.apworld`
- For automatic checks: **RenCloud's scs-sdk-plugin v1.12.x**
  (https://github.com/RenCloud/scs-sdk-plugin/releases). Without it, record deliveries with `/deliver <city>`.

## Install the telemetry plugin
1. Download the release zip from the GitHub page above and extract it.
2. Copy the 64-bit plugin DLL from the release (`scs-telemetry.dll`; use the x64/Win64 build) to
   `<ETS2 folder>\bin\win_x64\plugins\` (create the `plugins` folder if it does not exist).
3. Start ETS2. It shows a one-time "advanced SDK features" message; click OK.

## The Archipelago Permits mod
The client writes `archipelago_permits.scs` into `Documents\Euro Truck Simulator 2\mod`.
1. First time: in ETS2 open **Mod Manager**, enable **Archipelago Permits**, confirm.
2. Unlocked countries are green on the world map and locked ones are named "<Country> (locked)". New permits show up
   there the next time you start ETS2 (`--no-map` turns this off).
3. With `country_lock: client` (default) a permit itself works immediately. The job board shows every country; the
   client warns you when a job involves a locked one.
4. With `country_lock: mod` the job board only offers unlocked countries, but a new permit needs a restart: type
   `/restart`, then save and quit. Cargo Market jobs for your own trailer are not filtered.
- `/mod` shows what is in the mod, `/mod rebuild` rewrites it, `/mod off` stops updates. `--no-mod` disables it.

## Play
1. Double-click `ets2.apworld` (or copy it into `Archipelago/custom_worlds`).
2. Put your YAML in `Archipelago/Players`, run **Generate**, host the output.
3. Launcher → **Euro Truck Simulator 2 Client** → connect. The client shows "Connected to ETS2 telemetry"
   once the game is running with the plugin.
4. Drive. When the game reports a job as delivered, the client sends the check by itself.

## Rules
- Load cargo in and deliver cargo to countries whose permit you hold. Driving through locked countries is fine.
  With the plugin, both the pickup and drop-off country are checked; a job from a locked country does not count.
- Each finished delivery into a country sends that country's next `Country: Delivery N` check
  (and `Deliver to <City>` when city checks are on).
- Skill Points: with `skill_point_lock` your level can't go above the number of Skill Points received. Start with a
  new ETS2 profile. XP is kept, so you level up when the next one arrives. With the lock off: honour rule.
- With `play_style: quick_jobs_only`, only Quick Jobs send checks.
- Cash Bonus (`cash_bonus_amount` in the YAML): the client adds it to your newest save after you close ETS2. `/money off` stops that.
  The original save is copied to `ets2_save_backups` in the Archipelago folder first.
- Goal: deliver to the Final Destination city (see `/goal`) while holding enough permits.

- Traps apply to one whole job each and the client checks them: over 65 km/h for more than 10 seconds, cruise control
  on for more than 5 seconds, or starting a job outside 20:00-06:00 (not for Quick Jobs) costs you `trap_fine`.

## Client commands
- `/traps`: active trap, waiting traps and fines
- `/deliver <city>`: record a finished delivery by hand (English name, local name or game id)
- `/permits`: unlocked and locked countries
- `/goal`: what the goal needs
- `/telemetry [on|off]`: game connection status, or switch automatic reading on/off
- `/mod [rebuild|on|off]`: permit mod status
- `/restart`: apply updates after you save and quit, then start ETS2 again (type it again to cancel)
- `/money [on|off]`: automatic Cash Bonus money (on by default)
