"""Archipelago client for Euro Truck Simulator 2.

Checks are sent in two ways:
  * automatically: the client reads the SCS Telemetry SDK through RenCloud's scs-sdk-plugin
    (shared memory) and reacts to the game's own "job delivered" event;
  * by hand, with the /deliver <city> command (works without the plugin).

A delivery only counts when the destination country's permit has been received (and, when the
plugin is used, the pickup country's permit too).
"""
from __future__ import annotations

import asyncio
import json
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

import Utils
from CommonClient import ClientCommandProcessor, CommonContext, get_base_parser, gui_enabled, logger, server_loop
from NetUtils import ClientStatus

from .data import (
    GAME, ITEM_ID_TO_NAME, LOCATION_NAME_TO_ID, TRAP_ITEMS, CASH_BONUS, SKILL_POINT,
    city_location_name, delivery_location_name, find_city, permit_name,
)
from . import game_link, map_tint, permit_mod
from .generated_cities import COUNTRY_TOKENS
from .traps import RULES, TrapKeeper
from .telemetry import EXPECTED_REVISION, SharedMemoryReader

POLL_SECONDS = 0.25
GAME_CHECK_SECONDS = 3
SAVE_SETTLE_SECONDS = 5      # after ETS2 closes, before its save is edited
DEFAULT_CASH_BONUS = 10_000  # for games generated before cash_bonus_amount existed

TRAP_TEXT = {
    "Speed Limit Trap": "SPEED LIMIT TRAP: do not go over 60 km/h until your next delivery is done.",
    "Night Shift Trap": "NIGHT SHIFT TRAP: your next job must be started between 20:00 and 06:00 in-game time.",
    "Weather Warning Trap": "WEATHER WARNING TRAP: drive your next delivery without cruise control.",
}
FILLER_TEXT = {
    CASH_BONUS: "Cash Bonus! Automatic money is off; /money on makes the client add it to your save.",
    "Fuel Voucher": "Fuel Voucher: your next refuel is on the house (honour rule, just enjoy it).",
    "Repair Voucher": "Repair Voucher: your next repair is on the house (honour rule).",
    SKILL_POINT: "Skill Point received: you may spend one more skill point in-game.",
}


class ETS2CommandProcessor(ClientCommandProcessor):
    ctx: "ETS2Context"

    def _cmd_deliver(self, *city: str) -> bool:
        """Record a finished delivery: /deliver <destination city>   e.g. /deliver Frankfurt am Main"""
        if not city:
            self.output("Usage: /deliver <destination city>")
            return False
        self.ctx.record_delivery(" ".join(city), source=None)
        return True

    def _cmd_permits(self) -> bool:
        """List the countries you may deliver in."""
        ctx = self.ctx
        if not ctx.slot_data:
            self.output("Not connected yet.")
            return False
        have = ctx.unlocked_countries()
        locked = [c for c in ctx.slot_data["countries"] if c not in have]
        self.output(f"Unlocked ({len(have)}): {', '.join(sorted(have))}")
        self.output(f"Locked ({len(locked)}): {', '.join(sorted(locked))}")
        return True

    def _cmd_goal(self) -> bool:
        """Show what you still need for the goal."""
        ctx = self.ctx
        if not ctx.slot_data:
            self.output("Not connected yet.")
            return False
        sd = ctx.slot_data
        self.output(f"Final Delivery: deliver to {sd['final_city']} ({sd['final_country']}) while holding "
                    f"at least {sd['permits_needed']} permits. You hold {len(ctx.unlocked_countries())}.")
        return True

    def _cmd_telemetry(self, mode: str = "") -> bool:
        """Show the game connection status. /telemetry off or /telemetry on to switch it."""
        if mode.lower() in ("on", "off"):
            self.ctx.telemetry_enabled = mode.lower() == "on"
        self.output(f"Telemetry: {'on' if self.ctx.telemetry_enabled else 'off'}; status: {self.ctx.telemetry_status}")
        return True

    def _cmd_mod(self, action: str = "") -> bool:
        """Show the permit mod status. /mod rebuild forces a rebuild, /mod off|on switches updates."""
        ctx = self.ctx
        if action.lower() in ("on", "off"):
            ctx.mod_enabled = action.lower() == "on"
        if action.lower() == "rebuild":
            ctx.mod_written = None
            ctx.request_mod_update()
        written = ", ".join(sorted(ctx.mod_written[0])) if ctx.mod_written else "not written yet"
        self.output(f"Permit mod: {'on' if ctx.mod_enabled else 'off'}; countries in mod: {written}")
        if ctx.mod_ready:
            self.output("An update is waiting until ETS2 closes. Tip: /restart")
        return True

    def _cmd_restart(self) -> bool:
        """Apply updates with one restart: save and quit ETS2 yourself, the client updates and starts it again."""
        ctx = self.ctx
        ctx.restart_armed = not ctx.restart_armed
        if not ctx.restart_armed:
            self.output("Restart cancelled.")
        elif ctx.game_running:
            self.output("OK. Save and quit ETS2 when it suits you; I will apply the updates and start it again. "
                        "Type /restart again to cancel.")
        else:
            self.output("ETS2 is not running; I will start it as soon as the updates are written.")
        return True

    def _cmd_money(self, mode: str = "") -> bool:
        """Cash Bonus status. The client adds it to your save when ETS2 closes; /money off stops that, /money on resumes."""
        ctx = self.ctx
        if mode.lower() == "on" and not ctx.slot_data:
            self.output("Connect to your game first.")
            return False
        if mode.lower() in ("on", "off"):
            ctx.set_auto_money(mode.lower() == "on")
        self.output(f"Automatic money: {'on' if ctx.auto_money else 'off (honour rule)'}; "
                    f"waiting to be added: {ctx.cash_due():,}, fines to be taken: {ctx.fines_due():,}")
        return True

    def _cmd_traps(self) -> bool:
        """Show the active trap, the traps still waiting and your fines."""
        ctx = self.ctx
        if not ctx.trap_keeper:
            self.output("Not connected, or this game has no trap checking (honour rule).")
            return False
        traps = ctx.received_traps()
        active = ctx.trap_keeper.active(traps)
        self.output(f"Active on this job: {f'{active}: {RULES[active]}' if active else 'none'}")
        waiting = [traps[i] for i in ctx.trap_keeper.waiting(traps)]
        if active:
            waiting.remove(active)
        self.output(f"Waiting for later jobs: {', '.join(waiting) or 'none'}")
        self.output(f"Fines so far: {ctx.trap_keeper.fines():,}")
        return True


# (unlocked countries, level cap or None): everything the permit mod depends on
ModState = Tuple[frozenset, Optional[int]]


class ETS2Context(CommonContext):
    game = GAME
    items_handling = 0b111  # receive own, remote and starting items
    command_processor = ETS2CommandProcessor

    def __init__(self, server_address: Optional[str], password: Optional[str], telemetry_enabled: bool = True):
        super().__init__(server_address, password)
        self.slot_data: Dict[str, Any] = {}
        self.room_seed = ""     # from RoomInfo; CommonContext does not fill seed_name itself
        self.telemetry_enabled = telemetry_enabled
        self.telemetry_status = "not started"
        self.announced_items = 0
        # deliveries seen while not connected to the server: (destination, source, market)
        self.pending_deliveries: List[Tuple[str, Optional[str], str]] = []
        # permit mod
        self.mod_enabled = True
        self.mod_written: Optional[ModState] = None        # what the mod on disk contains
        self.mod_ready: Optional[Tuple[ModState, bytes]] = None   # built, waiting for ETS2 to release the file
        self._mod_task: Optional[asyncio.Task] = None
        self._mod_dirty = False
        self._trailer_defs: Optional[Dict[str, str]] = None
        self._xp_table: Optional[str] = None
        self._game_version = "1.62.*"
        self._map_tinter: Optional[map_tint.MapTinter] = None
        self.map_tint_enabled = True
        # running game
        self.game_running = False
        self.restart_armed = False
        self.trap_keeper: Optional[TrapKeeper] = None   # only for games generated with trap_fine
        self.auto_money = bool(self._load_state().get("auto_money", True))

    # ---- connection ---------------------------------------------------------

    async def server_auth(self, password_requested: bool = False) -> None:
        if password_requested and not self.password:
            await super().server_auth(password_requested)
        await self.get_username()
        await self.send_connect()

    def on_package(self, cmd: str, args: dict) -> None:
        if cmd == "RoomInfo":
            self.room_seed = args.get("seed_name", "")
        elif cmd == "Connected":
            self.slot_data = args.get("slot_data", {})
            state = self._load_state()
            self.announced_items = state.get(self._state_key(), 0)
            if self._state_key("since") not in state:   # first time this client sees this seed
                self._save_state({self._state_key("since"): time.time()})
            sd = self.slot_data
            key = self._state_key("traps")
            self.trap_keeper = TrapKeeper(lambda: self._load_state().get(key, {}),
                                          lambda state: self._save_state({key: state}),
                                          logger.warning, sd["trap_fine"]) if "trap_fine" in sd else None
            logger.info(f"Connected! Start permits: {', '.join(sd['starting_permits'])}. "
                        f"Goal: deliver to {sd['final_city']} ({sd['final_country']}) with "
                        f"{sd['permits_needed']}+ permits.")
            pending, self.pending_deliveries = self.pending_deliveries, []
            for destination, source, market in pending:
                self.record_delivery(destination, source, market)
        elif cmd == "ReceivedItems":
            self._announce_new_items()
            self.request_mod_update()

    def make_gui(self):
        ui = super().make_gui()
        ui.base_title = "Archipelago Euro Truck Simulator 2 Client"
        return ui

    # ---- item helpers -------------------------------------------------------

    def unlocked_countries(self) -> Set[str]:
        names = {ITEM_ID_TO_NAME.get(item.item, "") for item in self.items_received}
        return {c for c in self.slot_data.get("countries", []) if permit_name(c) in names}

    def item_count(self, name: str) -> int:
        return sum(ITEM_ID_TO_NAME.get(item.item) == name for item in self.items_received)

    def _state_key(self, field: str = "") -> str:
        return f"{self.room_seed}:{self.slot}" + (f":{field}" if field else "")

    @staticmethod
    def _state_path() -> str:
        return Utils.user_path("ets2_client_state.json")

    def _load_state(self) -> Dict[str, Any]:
        try:
            with open(self._state_path(), encoding="utf-8") as f:
                return json.load(f)
        except (OSError, ValueError):
            return {}

    def _save_state(self, changes: Dict[str, Any]) -> bool:
        state = {**self._load_state(), **changes}
        try:
            with open(self._state_path(), "w", encoding="utf-8") as f:
                json.dump(state, f)
            return True
        except OSError as e:
            logger.warning(f"Could not save the client state: {e}")
            return False

    def _announce_new_items(self) -> None:
        if not self.slot_data:
            return
        new = self.items_received[self.announced_items:]
        for item in new:
            name = ITEM_ID_TO_NAME.get(item.item, "")
            if name.endswith(" Permit"):
                logger.info(f"NEW PERMIT: you may now load and deliver in {name[:-len(' Permit')]}!")
            elif name in TRAP_ITEMS:
                logger.warning(f"{name} received! It applies to an upcoming job: {RULES[name]}."
                               if self.trap_keeper else TRAP_TEXT[name])
            elif name == CASH_BONUS and self.auto_money:
                logger.info(f"Cash Bonus! {self.cash_amount():,} is added to your balance after you close ETS2.")
            elif name == SKILL_POINT and self.slot_data.get("skill_point_lock"):
                logger.info("Skill Point received: your level cap goes up by one the next time you start ETS2.")
            elif name in FILLER_TEXT:
                logger.info(FILLER_TEXT[name])
        if new:
            self.announced_items = len(self.items_received)
            self._save_state({self._state_key(): self.announced_items})

    def received_traps(self) -> List[str]:
        names = [ITEM_ID_TO_NAME.get(item.item, "") for item in self.items_received]
        return [name for name in names if name in TRAP_ITEMS]

    # ---- cash bonus and fines -----------------------------------------------

    def set_auto_money(self, on: bool) -> None:
        self.auto_money = on
        changes: Dict[str, Any] = {"auto_money": on}
        key = self._state_key("cash_paid")
        if on and self.slot_data and key not in self._load_state():
            # switched on halfway a seed: bonuses received so far were the honour rule's business
            changes[key] = self.item_count(CASH_BONUS)
        self._save_state(changes)

    def cash_amount(self) -> int:
        return self.slot_data.get("cash_bonus_amount", DEFAULT_CASH_BONUS)

    def cash_due(self) -> int:
        if not self.auto_money or not self.slot_data:
            return 0
        paid = self._load_state().get(self._state_key("cash_paid"), 0)
        return max(0, self.item_count(CASH_BONUS) - paid) * self.cash_amount()

    def fines_due(self) -> int:
        if not self.auto_money or not self.trap_keeper:
            return 0
        return max(0, self.trap_keeper.fines() - self._load_state().get(self._state_key("fines_paid"), 0))

    async def pay_cash(self) -> None:
        """Settle outstanding Cash Bonus money and fines in the newest save. Only call while ETS2 is closed."""
        if not self.cash_due() and not self.fines_due():
            return
        with game_link.single_owner(Path(Utils.user_path("ets2_money.lock"))) as mine:
            if mine:   # else a second client is doing it right now
                await self._pay_cash_locked()

    async def _pay_cash_locked(self) -> None:
        due, fines = self.cash_due(), self.fines_due()
        if not due and not fines:
            return
        documents = permit_mod.find_mod_dir().parents[1]
        since = self._load_state().get(self._state_key("since"), time.time())
        save = await asyncio.to_thread(game_link.find_save, documents, since)
        if save is None:
            return   # nothing played in this seed yet; try again after the next session
        state = self._load_state()
        cash_key, fines_key = self._state_key("cash_paid"), self._state_key("fines_paid")
        before = {cash_key: state.get(cash_key, 0), fines_key: state.get(fines_key, 0)}
        # Book it first: if anything goes wrong after this, money is missing rather than paid twice.
        if not self._save_state({cash_key: before[cash_key] + due // self.cash_amount(),
                                 fines_key: before[fines_key] + fines}):
            return
        try:
            old, new = await asyncio.to_thread(game_link.pay_into_save, save, due - fines,
                                               Path(Utils.user_path("ets2_save_backups")))
        except (OSError, ValueError) as e:
            self._save_state(before)
            self.auto_money = False
            logger.error(f"Could not change the money in your save, nothing was changed: {e}. "
                         "Automatic money is off for this session; /money on tries again.")
            return
        parts = ([f"Cash Bonus +{due:,}"] if due else []) + ([f"trap fines -{fines:,}"] if fines else [])
        logger.info(f"{', '.join(parts)} in save '{save.parent.name}' of {game_link.profile_name(save)} "
                    f"({old:,} -> {new:,}). Continue from that save.")

    # ---- permit mod ---------------------------------------------------------

    def wanted_mod_state(self) -> ModState:
        cap = self.item_count(SKILL_POINT) if self.slot_data.get("skill_point_lock") else None
        return frozenset(self.unlocked_countries()), cap

    def request_mod_update(self) -> None:
        if not self.mod_enabled or not self.slot_data:
            return
        wanted = self.wanted_mod_state()
        if not wanted[0] or wanted == self.mod_written or (self.mod_ready and self.mod_ready[0] == wanted):
            return
        if self._mod_task and not self._mod_task.done():
            self._mod_dirty = True
            return
        self._mod_task = asyncio.create_task(self._build_mod(wanted), name="permit mod")

    async def _build_mod(self, wanted: ModState) -> None:
        unlocked, level_cap = wanted
        try:
            if self._trailer_defs is None:
                game = await asyncio.to_thread(permit_mod.find_game_dir)
                if game is None:
                    logger.warning("ETS2 install not found through Steam, so the permit mod can't be built.")
                    self.mod_enabled = False
                    return
                self._game_version = await asyncio.to_thread(permit_mod.game_version_mask, game)
                self._xp_table = await asyncio.to_thread(permit_mod.read_xp_table, game)
                if self.map_tint_enabled:
                    try:
                        self._map_tinter = await asyncio.to_thread(map_tint.MapTinter, game)
                    except Exception as e:  # the job lock still works without the map colours
                        logger.warning(f"Could not read the world map, so it won't be coloured: {e}")
                self._trailer_defs = (await asyncio.to_thread(permit_mod.read_trailer_defs, game)
                                      if self.slot_data.get("mod_job_lock") else {})
            tokens = [COUNTRY_TOKENS[c] for c in unlocked if c in COUNTRY_TOKENS]
            extra: Dict[str, bytes] = {}
            if self._map_tinter is not None:
                locked = {COUNTRY_TOKENS[c]: c for c in self.slot_data.get("countries", [])
                          if c not in unlocked and c in COUNTRY_TOKENS}
                extra = await asyncio.to_thread(self._map_tinter.mod_files, tokens, locked)
            if level_cap is not None and self._xp_table:
                extra[permit_mod.XP_FILE] = permit_mod.cap_level(self._xp_table, level_cap).encode("utf-8")
            data = await asyncio.to_thread(permit_mod.build_mod, self._trailer_defs, tokens, sorted(unlocked),
                                           len(unlocked) + (level_cap or 0), self._game_version, extra)
            self.mod_ready = (wanted, data)
            if not await self.write_ready_mod():
                if self.slot_data.get("mod_job_lock"):
                    logger.warning("ETS2 is using the permit mod, so the update waits until you close the game. "
                                   "Type /restart to have the client update and start ETS2 again for you.")
                else:
                    logger.info("Permits work right away. The map colours follow the next time you start ETS2.")
        except Exception as e:  # never let the mod break the client
            logger.error(f"Could not build the permit mod: {e}")
        finally:
            self._mod_task = None
            if self._mod_dirty:
                self._mod_dirty = False
                self.request_mod_update()

    async def write_ready_mod(self) -> bool:
        """Write the waiting mod. False when ETS2 still has the file open."""
        if self.mod_ready is None:
            return True
        ready = self.mod_ready
        try:
            await asyncio.to_thread(permit_mod.write_mod, permit_mod.find_mod_dir(), ready[1])
        except PermissionError:
            return False
        first = self.mod_written is None
        self.mod_written = ready[0]
        if self.mod_ready is ready:
            self.mod_ready = None
        unlocked, level_cap = ready[0]
        what = "company jobs only in" if self.slot_data.get("mod_job_lock") else "map shows"
        logger.info(f"Permit mod updated: {what} {len(unlocked)} unlocked countries"
                    + (f", level cap {level_cap}." if level_cap is not None else "."))
        if first:
            logger.info("First time? Enable 'Archipelago Permits' in the ETS2 Mod Manager (top of the list).")
        if self.game_running:
            logger.info("ETS2 picks it up the next time you press Drive/Continue after starting the game.")
        return True

    # ---- deliveries ---------------------------------------------------------

    def job_problem(self, destination: str, source: Optional[str], market: str = "") -> Optional[str]:
        """Why a job would not count right now, or None when it does."""
        countries, unlocked = self.slot_data["countries"], self.unlocked_countries()
        if self.slot_data.get("quick_jobs_only") and market and market != "quick_job":
            return f"this seed only counts Quick Jobs, and this is a {market.replace('_', ' ')} job"
        found = find_city(destination)
        if not found:
            return f"'{destination}' is not in the city list"
        if found[1] not in countries:
            return f"{found[1]} is not part of this seed"
        if found[1] not in unlocked:
            return f"you have no {found[1]} Permit (destination {found[0]})"
        src = find_city(source) if source else None
        if src and src[1] not in unlocked:
            return f"you have no {src[1]} Permit (pickup in {src[0]})"
        return None

    def record_delivery(self, destination: str, source: Optional[str], market: str = "") -> None:
        """market is the plugin's job type ("quick_job", ...), empty for /deliver."""
        if not self.slot_data:
            self.pending_deliveries.append((destination, source, market))
            logger.warning(f"Not connected: delivery to {destination} saved and will be sent after connecting.")
            return
        problem = self.job_problem(destination, source, market)
        if problem:
            logger.warning(f"This delivery does not count: {problem}.")
            return
        city, country = find_city(destination)
        unlocked = self.unlocked_countries()

        to_send: List[int] = []
        for k in range(1, self.slot_data["deliveries_per_country"] + 1):
            loc = LOCATION_NAME_TO_ID[delivery_location_name(country, k)]
            if loc not in self.checked_locations and loc not in to_send:
                to_send.append(loc)
                break
        if self.slot_data["city_checks"]:
            loc = LOCATION_NAME_TO_ID[city_location_name(city)]
            if loc not in self.checked_locations:
                to_send.append(loc)

        if to_send:
            self.checked_locations.update(to_send)
            Utils.async_start(self.send_msgs([{"cmd": "LocationChecks", "locations": to_send}]))
            logger.info(f"Delivery to {city}, {country} recorded ({len(to_send)} check(s) sent).")
        else:
            logger.info(f"Delivery to {city} recorded, but every {country} check is already done.")

        sd = self.slot_data
        if city == sd["final_city"] and len(unlocked) >= sd["permits_needed"] and not self.finished_game:
            Utils.async_start(self.send_msgs([{"cmd": "StatusUpdate", "status": ClientStatus.CLIENT_GOAL}]))
            self.finished_game = True
            logger.info("FINAL DELIVERY COMPLETE! You have reached your goal.")


# ---- telemetry --------------------------------------------------------------

async def telemetry_loop(ctx: ETS2Context) -> None:
    """Watch the SDK shared memory and record a delivery on every 'job delivered' event.

    The plugin signals an event by FLIPPING its flag (jobDelivered ^= true), so an event is any change
    of the flag, not only false -> true. The first reading after (re)connecting is only the baseline.
    """
    reader = SharedMemoryReader()
    job: Optional[Tuple[str, str]] = None  # (destination id, source id) of the current job
    market = ""
    ended: Optional[Tuple[str, str]] = None  # job that just ended; its strings can linger a moment
    delivered_flag: Optional[bool] = None  # last seen flag values; None = no baseline yet
    cancelled_flag: Optional[bool] = None
    problem: Optional[str] = None  # why the current job doesn't count, as last told to the player
    trap_job = False               # the trap keeper knows about the current job
    job_minute: Optional[int] = None   # in-game time of day when the job started, if we saw it start
    idle_seen = False              # a moment without a job was seen, so the next job is a fresh one
    last_tick = time.monotonic()
    revision_warned = False
    try:
        while not ctx.exit_event.is_set():
            await asyncio.sleep(POLL_SECONDS)
            if not ctx.telemetry_enabled:
                ctx.telemetry_status = "off"
                continue
            snap = reader.read()
            if snap is None:
                if ctx.telemetry_status != "plugin not found":
                    logger.info("Waiting for ETS2 with the scs-sdk-plugin (shared memory not found). "
                                "You can still use /deliver <city>.")
                ctx.telemetry_status = "plugin not found"
                delivered_flag = cancelled_flag = None
                idle_seen = False   # a job in a freshly loaded save was started earlier
                continue
            if not snap.sdk_active:
                ctx.telemetry_status = "waiting for game"
                delivered_flag = cancelled_flag = None
                idle_seen = False   # a job in a freshly loaded save was started earlier
                continue
            if snap.plugin_revision != EXPECTED_REVISION and not revision_warned:
                logger.warning(f"scs-sdk-plugin revision {snap.plugin_revision}, expected {EXPECTED_REVISION}. "
                               f"Deliveries may be read wrongly; use the v1.12 plugin.")
                revision_warned = True
            if ctx.telemetry_status != "connected":
                logger.info("Connected to ETS2 telemetry.")
            ctx.telemetry_status = "connected"

            # Remember the job while it is active: the job strings can be cleared as it ends.
            if not snap.city_dst_id:
                ended = None
                idle_seen = idle_seen or not snap.paused
            else:
                current = (snap.city_dst_id, snap.city_src_id)
                if current == job:
                    market = snap.job_market or market
                elif current != ended:
                    job = current
                    market = snap.job_market
                    problem = None
                    trap_job = False
                    job_minute = snap.game_minutes % 1440 if idle_seen else None
                    dst = find_city(snap.city_dst_id)
                    src = find_city(snap.city_src_id)
                    logger.info(f"Job: {snap.cargo or 'cargo'} from {src[0] if src else snap.city_src} "
                                f"to {dst[0] if dst else snap.city_dst}")

            # Say it at the start, not after an hour of driving; a permit that arrives on the way fixes it.
            if job and ctx.unlocked_countries():
                now = ctx.job_problem(job[0], job[1] or None, market)
                if now and now != problem:
                    logger.warning(f"THIS JOB WILL NOT COUNT: {now}.")
                elif problem and not now:
                    logger.info("Good news: your current job counts now.")
                problem = now

            now_tick = time.monotonic()
            seconds, last_tick = min(now_tick - last_tick, 1.0), now_tick
            if job and ctx.trap_keeper and ctx.unlocked_countries():
                if not trap_job:
                    ctx.trap_keeper.job_started(ctx.received_traps(), "|".join(job), market, job_minute)
                    trap_job = True
                if not snap.paused:
                    ctx.trap_keeper.tick(ctx.received_traps(), seconds, snap.speed_kmh, snap.cruise_control)

            delivered = delivered_flag is not None and snap.job_delivered != delivered_flag
            cancelled = cancelled_flag is not None and snap.job_cancelled != cancelled_flag
            delivered_flag, cancelled_flag = snap.job_delivered, snap.job_cancelled
            if delivered:
                destination, source = (snap.city_dst_id, snap.city_src_id) if snap.city_dst_id else (job or ("", ""))
                if destination:
                    logger.info(f"Job delivered: revenue {snap.delivered_revenue}, "
                                f"{snap.delivered_distance_km:.0f} km, damage {snap.delivered_cargo_damage:.0%}.")
                    ctx.record_delivery(destination, source or None, market)
                else:
                    logger.warning("Job delivered, but the destination city was not known. Use /deliver <city>.")
                if ctx.trap_keeper and trap_job:
                    ctx.trap_keeper.job_ended(ctx.received_traps(), True)
                ended, job, idle_seen = job, None, True
            elif cancelled:
                logger.info("Job cancelled, nothing sent.")
                if ctx.trap_keeper and trap_job:
                    ctx.trap_keeper.job_ended(ctx.received_traps(), False)
                ended, job, idle_seen = job, None, True
    finally:
        reader.close()


async def game_watch_loop(ctx: ETS2Context) -> None:
    """Notice ETS2 starting and closing; while it is closed, write the mod, pay cash and restart it."""
    settle = 0.0
    while not ctx.exit_event.is_set():
        try:
            running = await asyncio.to_thread(game_link.is_running)
            if ctx.game_running and not running:
                settle = time.monotonic() + SAVE_SETTLE_SECONDS   # let the game and Steam finish writing
            ctx.game_running = running
            if running:
                await ctx.write_ready_mod()   # works while the game has not loaded a profile yet
            elif time.monotonic() >= settle and ctx.slot_data:
                await ctx.pay_cash()
                building = ctx._mod_task is not None and not ctx._mod_task.done()
                if await ctx.write_ready_mod() and not building and ctx.restart_armed:
                    ctx.restart_armed = False
                    logger.info("Starting ETS2 again...")
                    await asyncio.to_thread(game_link.start_game)
                    await asyncio.sleep(15)   # Steam needs a moment before the process shows up
        except asyncio.CancelledError:
            raise
        except Exception as e:  # keep watching
            logger.error(f"Game watcher: {e}")
            await asyncio.sleep(30)
        await asyncio.sleep(GAME_CHECK_SECONDS)


def launch(*args: str) -> None:
    async def main(parsed) -> None:
        ctx = ETS2Context(parsed.connect, parsed.password, telemetry_enabled=not parsed.no_telemetry)
        ctx.mod_enabled = not parsed.no_mod
        ctx.map_tint_enabled = not parsed.no_map
        if parsed.name:
            ctx.auth = parsed.name
        ctx.server_task = asyncio.create_task(server_loop(ctx), name="server loop")
        if gui_enabled:
            ctx.run_gui()
        ctx.run_cli()
        telemetry = asyncio.create_task(telemetry_loop(ctx), name="telemetry")
        watcher = asyncio.create_task(game_watch_loop(ctx), name="game watcher")
        await ctx.exit_event.wait()
        telemetry.cancel()
        watcher.cancel()
        await ctx.shutdown()

    parser = get_base_parser(description="Euro Truck Simulator 2 Archipelago client")
    parser.add_argument("--no-telemetry", action="store_true", help="Do not read the game; use /deliver only.")
    parser.add_argument("--no-mod", action="store_true", help="Do not write the Archipelago Permits mod.")
    parser.add_argument("--no-map", action="store_true", help="Do not colour unlocked countries on the world map.")
    parser.add_argument("--name", default=None, help="Slot name to connect as.")
    parsed, _ = parser.parse_known_args(args)

    import colorama
    colorama.just_fix_windows_console()
    asyncio.run(main(parsed))
    colorama.deinit()
