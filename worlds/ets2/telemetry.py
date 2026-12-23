"""Read ETS2 telemetry from the shared memory of RenCloud's scs-sdk-plugin (revision 12, v1.12.x).

The plugin is a DLL you put in <ETS2>/bin/win_x64/plugins/. It copies the official SCS Telemetry SDK
data into the shared memory block "Local\\SCSTelemetry". We only read it (Windows only).

Offsets come from scs-telemetry-common.hpp of the plugin (PLUGIN_REVID 12).
"""
from __future__ import annotations

import ctypes
import struct
import sys
from dataclasses import dataclass
from typing import Optional

MMF_NAME = "Local\\SCSTelemetry"
READ_SIZE = 4400            # everything up to the end of the special-events zone
EXPECTED_REVISION = 12

# zone 1
OFF_SDK_ACTIVE = 0
OFF_PAUSED = 4
OFF_TIME = 8
# zone 2 (unsigned int)
OFF_PLUGIN_REVISION = 40
OFF_GAME_MINUTES = 64       # common_ui.time_abs: in-game minutes since the start, 0 = midnight
OFF_GAME = 52               # 1 = ETS2, 2 = ATS
OFF_DELIVERY_TIME = 440     # gameplay_ui.jobDeliveredDeliveryTime (minutes)
# zone 4 (float)
OFF_SPEED = 948             # truck_f.speed, m/s
OFF_DELIVERED_CARGO_DAMAGE = 1456
OFF_DELIVERED_DISTANCE_KM = 1460
# zone 5 (bool)
OFF_CRUISE_CONTROL = 1589
# zone 9 (char[64] strings)
STRING_SIZE = 64
OFF_CARGO = 2620
OFF_CITY_DST_ID = 2684
OFF_CITY_DST = 2748
OFF_CITY_SRC_ID = 2940
OFF_CITY_SRC = 3004
OFF_JOB_MARKET = 3404       # char[32]: quick_job, freight_market, cargo_market, external_...
# zone 11 (long long)
OFF_DELIVERED_REVENUE = 4208
# zone 12 (special events, bool)
OFF_ON_JOB = 4300
OFF_JOB_FINISHED = 4301
OFF_JOB_CANCELLED = 4302
OFF_JOB_DELIVERED = 4303


@dataclass
class Snapshot:
    sdk_active: bool
    paused: bool
    timestamp: int
    game_minutes: int
    plugin_revision: int
    game: int
    speed_kmh: float
    cruise_control: bool
    cargo: str
    city_dst_id: str
    city_dst: str
    city_src_id: str
    city_src: str
    job_market: str
    on_job: bool
    job_finished: bool
    job_cancelled: bool
    job_delivered: bool
    delivered_revenue: int
    delivered_distance_km: float
    delivered_cargo_damage: float


def parse(raw: bytes) -> Snapshot:
    def u8(o: int) -> bool:
        return raw[o] != 0

    def u32(o: int) -> int:
        return struct.unpack_from("<I", raw, o)[0]

    def f32(o: int) -> float:
        return struct.unpack_from("<f", raw, o)[0]

    def s(o: int) -> str:
        return raw[o:o + STRING_SIZE].split(b"\0", 1)[0].decode("utf-8", "replace")

    return Snapshot(
        sdk_active=u8(OFF_SDK_ACTIVE),
        paused=u8(OFF_PAUSED),
        timestamp=struct.unpack_from("<Q", raw, OFF_TIME)[0],
        game_minutes=u32(OFF_GAME_MINUTES),
        plugin_revision=u32(OFF_PLUGIN_REVISION),
        game=u32(OFF_GAME),
        speed_kmh=f32(OFF_SPEED) * 3.6,
        cruise_control=u8(OFF_CRUISE_CONTROL),
        cargo=s(OFF_CARGO),
        city_dst_id=s(OFF_CITY_DST_ID),
        city_dst=s(OFF_CITY_DST),
        city_src_id=s(OFF_CITY_SRC_ID),
        city_src=s(OFF_CITY_SRC),
        job_market=s(OFF_JOB_MARKET)[:32],
        on_job=u8(OFF_ON_JOB),
        job_finished=u8(OFF_JOB_FINISHED),
        job_cancelled=u8(OFF_JOB_CANCELLED),
        job_delivered=u8(OFF_JOB_DELIVERED),
        delivered_revenue=struct.unpack_from("<q", raw, OFF_DELIVERED_REVENUE)[0],
        delivered_distance_km=f32(OFF_DELIVERED_DISTANCE_KM),
        delivered_cargo_damage=f32(OFF_DELIVERED_CARGO_DAMAGE),
    )


class SharedMemoryReader:
    """Opens the plugin's shared memory on demand; read() returns None while it is not there."""

    FILE_MAP_READ = 0x0004

    def __init__(self, name: str = MMF_NAME):
        self.name = name
        self._handle = None
        self._view = None
        if sys.platform == "win32":
            k32 = ctypes.WinDLL("kernel32", use_last_error=True)
            self._open = k32.OpenFileMappingW
            self._open.restype = ctypes.c_void_p
            self._open.argtypes = [ctypes.c_uint32, ctypes.c_int, ctypes.c_wchar_p]
            self._map = k32.MapViewOfFile
            self._map.restype = ctypes.c_void_p
            self._map.argtypes = [ctypes.c_void_p, ctypes.c_uint32, ctypes.c_uint32, ctypes.c_uint32, ctypes.c_size_t]
            self._unmap = k32.UnmapViewOfFile
            self._unmap.argtypes = [ctypes.c_void_p]
            self._close = k32.CloseHandle
            self._close.argtypes = [ctypes.c_void_p]

    def _connect(self) -> bool:
        if sys.platform != "win32":
            return False
        handle = self._open(self.FILE_MAP_READ, False, self.name)
        if not handle:
            return False
        view = self._map(handle, self.FILE_MAP_READ, 0, 0, READ_SIZE)
        if not view:
            self._close(handle)
            return False
        self._handle, self._view = handle, view
        return True

    def read(self) -> Optional[Snapshot]:
        if self._view is None and not self._connect():
            return None
        return parse(ctypes.string_at(self._view, READ_SIZE))

    def close(self) -> None:
        if self._view:
            self._unmap(self._view)
        if self._handle:
            self._close(self._handle)
        self._view = self._handle = None
