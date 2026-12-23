# Installation manual

Euro Truck Simulator 2 for Archipelago, on Windows. Installing takes about 10 minutes.

## What you need

- **Euro Truck Simulator 2** on Steam. Made for version 1.62; the map DLCs are optional.
- **Archipelago 0.6.2 or newer**: download `Setup.Archipelago.x.x.x.exe` from the [Archipelago releases page](https://github.com/ArchipelagoMW/Archipelago/releases) and install it.
- **This package**: `ETS2-Archipelago-VERSION.zip` from the Releases page.

## Step 1: Run the installer

1. Close ETS2 and Archipelago.
2. Right-click the zip and choose **Extract All**. Don't run anything from inside the zip.
3. Open the extracted folder and double-click **Install.bat**.
4. If Windows says "Windows protected your PC", click **More info**, then **Run anyway**. Windows shows this for downloaded scripts that are not signed. You can read the script first: `files\install.ps1`.

The installer finds Archipelago and ETS2 by itself and does three things:

- It adds the ETS2 world to Archipelago.
- It puts the telemetry plugin in the ETS2 folder, so your deliveries are seen automatically.
- It creates your settings file and fills in the map DLCs you have installed. An existing settings file is never changed.

Prefer to do it by hand? See [Manual installation](#manual-installation).

## Step 2: Choose your settings

1. Open `C:\ProgramData\Archipelago\Players\Euro Truck Simulator 2.yaml` in Notepad.
2. Change `Player{number}` behind `name:` to your own name (at most 16 characters).
3. Check that `map_dlcs` lists only maps you own.
4. Change anything else you like. Every option is explained in the file.

Two settings to think about:

- `skill_point_lock: true` limits your level to the Skill Points you receive. Use a **new ETS2 profile**, or set it to `false`.
- `play_style: quick_jobs_only` is for playing without your own truck.

## Step 3: Generate and host the game

One person does this for the whole group. That person needs the settings files of all players in the `Players` folder, and the Archipelago worlds of all their games.

1. Open the **Archipelago Launcher** and click **Generate**.
2. The result is a zip file in `C:\ProgramData\Archipelago\output`.
3. Upload that zip at [archipelago.gg/uploads](https://archipelago.gg/uploads) and click **Create New Room**.
4. The room page shows the address, for example `archipelago.gg:12345`. Share it with the other players.

Games with this world can't be generated on the website itself, only hosted there.

## Step 4: Connect

1. Open the **Archipelago Launcher** and start **Euro Truck Simulator 2 Client**.
2. Type the room address at the top, click **Connect** and enter your player name.
3. The client shows your starting countries and your goal, and builds the map mod. The first time this takes a little longer.

## Step 5: Turn on the mod in ETS2

You only do this once per ETS2 profile, and only after Step 4, because the client makes the mod.

1. Start ETS2. If it shows a message about **advanced SDK features**, click **OK**. That is the telemetry plugin.
2. Select your profile (or create a new one) and open the **Mod Manager**.
3. Turn on **Archipelago Permits** and confirm.
4. Load the profile. Your unlocked countries are green on the world map.

The client shows "Connected to ETS2 telemetry" when it can see the game.

## Playing

Each time you play: start the client, connect, then start ETS2. Keep the client open while you drive.

- Only jobs that **start and end** in unlocked countries count. Driving through locked countries is fine.
- A finished delivery sends the next check of the destination country.
- The job board shows every country. The client warns you when a job won't count.
- A new permit works right away. The map turns green the next time you start ETS2.
- Cash Bonuses and trap fines are applied to your save **after you close ETS2**. The original save is backed up first.
- You win by delivering to your goal city with enough permits. Type `/goal` to see it.

| Command in the client | What it does |
|---|---|
| `/goal` | Shows your goal city and permits |
| `/permits` | Lists unlocked and locked countries |
| `/traps` | Shows active traps, waiting traps and fines |
| `/deliver Rotterdam` | Records a delivery by hand if it was missed |
| `/telemetry` | Shows whether the game is connected |
| `/mod` | Shows the state of the mod; `/mod rebuild` makes it again |
| `/money off` | Stops the client from changing your balance |

## Problems

| Problem | Solution |
|---|---|
| The installer can't find Archipelago or ETS2 | Paste the folder when it asks. In Steam: right-click ETS2, **Manage**, **Browse local files**. |
| The ETS2 client is not in the Launcher | Close the Launcher completely and open it again. Check that `ets2.apworld` is in `Archipelago\custom_worlds`. |
| The client doesn't connect to ETS2 | Load a profile in ETS2 first. Then check that `scs-telemetry.dll` is in `bin\win_x64\plugins` inside the ETS2 folder. |
| "Archipelago Permits" is not in the Mod Manager | Connect the client to a room once, then restart ETS2. |
| The mod is marked as incompatible | Type `/mod rebuild` in the client while ETS2 is closed. This is needed after an ETS2 update. |
| A new country isn't green | Restart ETS2 while the client is open or after it has updated. The permit itself already works. |
| A delivery wasn't counted | Read the message in the client. If the client was closed, use `/deliver` with the city name. |
| Cash Bonus not in the balance | Close ETS2 with the client still open. It only works in profiles with the mod turned on. |

## Updating

Close ETS2 and Archipelago, download the new zip and run its **Install.bat**. Your settings file stays as it is. It's best to finish a running game before you update.

## Manual installation

All files are in the `files` folder of the package.

1. Copy `ets2.apworld` to `C:\ProgramData\Archipelago\custom_worlds`.
2. In Steam, right-click ETS2, **Manage**, **Browse local files**. Open `bin\win_x64` and create a folder named `plugins` if there is none.
3. Copy `scs-telemetry.dll` into that `plugins` folder.
4. Copy `Euro Truck Simulator 2.yaml` to `C:\ProgramData\Archipelago\Players` and remove the map DLCs you don't own.
5. Continue with Step 2 above.

## Uninstalling

1. Turn off **Archipelago Permits** in the Mod Manager and close ETS2.
2. Delete `Documents\Euro Truck Simulator 2\mod\archipelago_permits.scs`.
3. Delete `bin\win_x64\plugins\scs-telemetry.dll` in the ETS2 folder, unless another program uses it.
4. Delete `ets2.apworld` from `Archipelago\custom_worlds`.
