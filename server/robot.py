"""Thin wrapper around python-roborock that returns plain dicts.

RealRobot talks to the actual vacuum. MockRobot returns fixed data so the
website can be developed without the robot (ROBOROCK_MOCK=1).
"""

from __future__ import annotations

import asyncio
import io
import json
import logging
import time
from pathlib import Path
from typing import Any

from PIL import Image, ImageChops, ImageDraw

log = logging.getLogger("rubi.robot")


def _name(v: Any) -> Any:
    """Enum -> its name, anything else unchanged."""
    return getattr(v, "name", v)


def _int(v: Any) -> int | None:
    if v is None:
        return None
    return int(getattr(v, "value", v))


# ---------------------------------------------------------------------------
# Map post-processing: crop the empty background, make it transparent and
# translate room centres / robot position into pixel coordinates.
# ---------------------------------------------------------------------------
def process_map(png: bytes, map_data: Any | None) -> tuple[bytes, dict]:
    img = Image.open(io.BytesIO(png)).convert("RGBA")
    mask = img.getchannel("A")
    if mask.getextrema()[0] == 255:
        # Older cached maps have the parser's opaque outside color.
        outside = (19, 87, 148)
        diff = ImageChops.difference(img.convert("RGB"), Image.new("RGB", img.size, outside))
        r, g, b = diff.split()
        mask = ImageChops.lighter(ImageChops.lighter(r, g), b).point(lambda p: 255 if p else 0)
    bbox = mask.getbbox() or (0, 0, img.width, img.height)
    pad = 12
    left, top = max(bbox[0] - pad, 0), max(bbox[1] - pad, 0)
    right, bottom = min(bbox[2] + pad, img.width), min(bbox[3] + pad, img.height)
    img.putalpha(mask)
    cropped = img.crop((left, top, right, bottom))

    meta: dict = {"width": cropped.width, "height": cropped.height, "rooms": [], "robot": None,
                  "charger": None, "cleaned_rooms": []}

    if map_data is not None and getattr(map_data, "image", None) is not None:
        try:
            from vacuum_map_parser_base.map_data import Point
            from vacuum_map_parser_base.config.color import ColorsPalette

            palette = ColorsPalette()

            dims = map_data.image.dimensions
            expected_w = dims.width * dims.scale
            k = (img.width / expected_w) if expected_w else 1.0

            def to_px(x: float, y: float) -> dict:
                p = dims.to_img(Point(x, y))
                return {"x": round(p.x * k - left, 1), "y": round(p.y * k - top, 1)}

            for num, room in (map_data.rooms or {}).items():
                if room.pos_x is not None and room.pos_y is not None:
                    c = to_px(room.pos_x, room.pos_y)
                else:
                    c = to_px((room.x0 + room.x1) / 2, (room.y0 + room.y1) / 2)
                meta["rooms"].append({"id": int(num), "color": list(palette.get_room_color(int(num))[:3]), **c})
            if map_data.vacuum_position is not None:
                meta["robot"] = to_px(map_data.vacuum_position.x, map_data.vacuum_position.y)
            if map_data.charger is not None:
                meta["charger"] = to_px(map_data.charger.x, map_data.charger.y)
            meta["cleaned_rooms"] = sorted(int(r) for r in (map_data.cleaned_rooms or []))
        except Exception:  # geometry is a nice-to-have; never break the map
            log.exception("Could not compute map geometry")

    out = io.BytesIO()
    cropped.save(out, "PNG", optimize=True)
    return out.getvalue(), meta


# ---------------------------------------------------------------------------
class RealRobot:
    def __init__(self, data_dir: Path) -> None:
        self.data_dir = data_dir
        self.name = "Robot"

    async def connect(self) -> None:
        from roborock.data import UserData
        from roborock.devices.device_manager import UserParams, create_device_manager

        session_file = self.data_dir / "session.json"
        if not session_file.exists():
            raise RuntimeError("No session. Run `uv run login.py` first.")
        s = json.loads(session_file.read_text())
        params = UserParams(
            username=s["username"],
            user_data=UserData.from_dict(s["user_data"]),
            base_url=s.get("base_url"),
        )
        # NOTE: no FileCache - the library's cache holds callbacks that can't be pickled.
        from roborock.map.map_parser import MapParserConfig

        self.dm = await create_device_manager(params, map_parser_config=MapParserConfig(
            drawables=[], show_background=False,
        ))
        devices = await self.dm.get_devices()
        vac = [d for d in devices if d.v1_properties]
        if not vac:
            raise RuntimeError("No supported (v1) vacuum found on this account")
        self.device = vac[0]
        self.p = self.device.v1_properties
        self.name = getattr(self.device, "name", "Robot")
        log.info("Connected to %s", self.name)

    async def close(self) -> None:
        dm = getattr(self, "dm", None)
        self.dm = None
        if dm is not None:
            try:
                await dm.close()
            except Exception:
                pass

    # --- reads -----------------------------------------------------------
    async def status(self) -> dict:
        await self.p.status.refresh()
        s = self.p.status
        return {
            "state": s.state_name,
            "battery": s.battery,
            "charging": bool(s.is_battery_charging) or s.state_name == "charging",
            "in_cleaning": (_int(s.in_cleaning) or 0) != 0,
            "in_returning": bool(s.in_returning),
            "fan": s.fan_speed_name,
            "mode": s.current_cleaning_mode_name,
            "water": s.water_mode_name,
            "clean_time": s.clean_time,
            "clean_area": s.square_meter_clean_area,
            "error": s.error_code_name,
            "dock_error": _name(s.dock_error_status),
            "water_shortage": bool(s.water_shortage_status),
            "dirty_water_box": _name(s.dirty_water_box_status),
            "clear_water_box": _name(s.clear_water_box_status),
            "dust_bag": _name(s.dust_bag_status),
            "fan_code": _int(s.fan_power),
            "water_code": _int(s.water_box_mode),
            "route": s.mop_route_name,
            "fan_options": [v for v in (s.fan_speed_mapping or {}).values() if v not in ("off", "custom", "smart_mode")],
            "water_options": [v for v in (s.water_mode_mapping or {}).values() if v not in ("off", "custom")],
            "mode_options": [getattr(m, "value", m) for m in (s.cleaning_mode_options or [])],
            "ts": int(time.time()),
        }

    async def consumables(self) -> dict:
        await self.p.consumables.refresh()
        c = self.p.consumables
        keys = [
            "main_brush_work_time", "main_brush_time_left",
            "side_brush_work_time", "side_brush_time_left",
            "filter_work_time", "filter_time_left",
            "sensor_dirty_time", "sensor_time_left",
            "strainer_work_times", "strainer_time_left",
            "dust_collection_work_times", "dust_collection_time_left",
        ]
        return {k: getattr(c, k, None) for k in keys}

    async def summary(self) -> dict:
        await self.p.clean_summary.refresh()
        cs = self.p.clean_summary
        return {
            "clean_count": cs.clean_count,
            "clean_time": cs.clean_time,
            "clean_area": cs.square_meter_clean_area,
            "records": list(cs.records or []),
        }

    async def record(self, record_id: int) -> dict:
        r = await self.p.clean_summary.get_clean_record(record_id)
        return {
            "begin": r.begin or record_id,
            "end": r.end,
            "duration": r.duration,
            "area": r.square_meter_area,
            "clean_type": _name(r.clean_type),
            "start_type": _name(r.start_type),
            "finish_reason": _name(r.finish_reason),
            "complete": r.complete,
            "wash_count": r.wash_count,
            "dust_collected": r.dust_collection_status,
        }

    async def rooms(self) -> list[dict]:
        await self.p.rooms.refresh()
        return [{"id": r.segment_id, "raw_name": r.raw_name} for r in self.p.rooms.rooms]

    async def map(self) -> tuple[bytes, dict]:
        await self.p.map_content.refresh()
        mc = self.p.map_content
        if not mc.image_content:
            raise RuntimeError("Robot returned no map")
        return await asyncio.to_thread(process_map, mc.image_content, mc.map_data)

    # --- commands --------------------------------------------------------
    async def command(self, action: str) -> None:
        from roborock.roborock_typing import RoborockCommand

        cmd = {
            "start": RoborockCommand.APP_START,
            "pause": RoborockCommand.APP_PAUSE,
            "stop": RoborockCommand.APP_STOP,
            "home": RoborockCommand.APP_CHARGE,
            "locate": RoborockCommand.FIND_ME,
        }[action]
        await self.p.command.send(cmd)

    async def clean_rooms(self, ids: list[int], repeat: int = 1) -> None:
        if repeat > 1:
            from roborock.roborock_typing import RoborockCommand

            await self.p.command.send(RoborockCommand.APP_SEGMENT_CLEAN,
                                      params=[{"segments": ids, "repeat": repeat}])
        else:
            await self.p.rooms.clean_segments(ids)

    async def set_mode(self, mode: str) -> None:
        await self.p.status.set_cleaning_mode(mode)

    async def set_motor(self, fan: int, water: int, route: int | None) -> None:
        """Set suction / water / route in one go, like the official app does."""
        from roborock.roborock_typing import RoborockCommand

        params = {"fan_power": fan, "water_box_mode": water}
        if route is not None:
            params["mop_mode"] = route
        await self.p.command.send(RoborockCommand.SET_CLEAN_MOTOR_MODE, params=[params])

    async def set_fan(self, name: str) -> None:
        from roborock.roborock_typing import RoborockCommand

        code = {v: k for k, v in self.p.status.fan_speed_mapping.items()}[name]
        await self.p.command.send(RoborockCommand.SET_CUSTOM_MODE, params=[code])

    async def set_water(self, name: str) -> None:
        from roborock.roborock_typing import RoborockCommand

        code = {v: k for k, v in self.p.status.water_mode_mapping.items()}[name]
        await self.p.command.send(RoborockCommand.SET_WATER_BOX_CUSTOM_MODE, params=[code])

    async def resolve_error(self) -> None:
        await self.p.status.resolve_error()

    async def reset_consumable(self, key: str) -> None:
        from roborock.devices.traits.v1.consumeable import ConsumableAttribute as CA

        attr = {
            "main_brush": CA.MAIN_BRUSH_WORK_TIME,
            "side_brush": CA.SIDE_BRUSH_WORK_TIME,
            "filter": CA.FILTER_WORK_TIME,
            "sensor": CA.SENSOR_DIRTY_TIME,
            "strainer": CA.STRAINER_WORK_TIME,
        }[key]
        await self.p.consumables.reset_consumable(attr)


# ---------------------------------------------------------------------------
class MockRobot:
    """Synthetic device and floor plan for offline development."""

    def __init__(self, data_dir: Path) -> None:
        self.data_dir = data_dir
        import os
        self.name = "Rubi"
        self._state = os.environ.get("MOCK_STATE", "charging")
        self._mode, self._fan, self._water = "vac_and_mop", "max", "extreme"
        self._water_code, self._route = 248, "standard"
        self._demo_day = int(time.time()) // 86400 * 86400
        self._reset_keys = set()

    async def connect(self) -> None: ...
    async def close(self) -> None: ...

    async def status(self) -> dict:
        cleaning = self._state in ("segment_cleaning", "cleaning", "paused", "returning_home")
        return {"state": self._state, "battery": 100 if self._state == "charging_complete" else (64 if self._state == "charging" else 83),
                "charging": self._state in ("charging", "charging_complete"),
                "in_cleaning": cleaning, "in_returning": self._state == "returning_home", "fan": "max", "mode": "vac_and_mop",
                "water": "extreme", "clean_time": 1652, "clean_area": 16.0, "error": "robot_trapped" if self._state == "error" else "none",
                "dock_error": "ok", "water_shortage": False, "dirty_water_box": "okay",
                "clear_water_box": "okay", "dust_bag": "okay",
                "fan_options": ["quiet", "balanced", "turbo", "max", "max_plus"],
                "water_options": ["slight", "low", "gentle", "medium", "moderate", "high", "extreme"],
                "mode_options": ["vacuum", "vac_and_mop", "mop"],
                "mode": self._mode, "fan": self._fan, "water": self._water, "water_code": self._water_code,
                "route": self._route, "ts": int(time.time())}

    async def consumables(self) -> dict:
        counters = {"main_brush_work_time": 254195, "main_brush_time_left": 825805,
                "side_brush_work_time": 466576, "side_brush_time_left": 253424,
                "filter_work_time": 254195, "filter_time_left": 285805,
                "sensor_dirty_time": 170858, "sensor_time_left": -62858,
                "strainer_work_times": 62, "strainer_time_left": 88,
                "dust_collection_work_times": 119, "dust_collection_time_left": -29}

        from .maintenance import ITEMS
        for key, _, used, left, *_ in ITEMS:
            if key in self._reset_keys:
                counters[left] += counters[used]
                counters[used] = 0
        return counters

    async def summary(self) -> dict:
        now = self._demo_day
        return {"clean_count": 125, "clean_time": 465792, "clean_area": 4622.1,
                "records": [now - i * 3 * 86400 - 7200 for i in range(20)]}

    async def record(self, record_id: int) -> dict:
        full = (record_id // 86400) % 2 == 0
        return {"begin": record_id, "end": record_id + 1652, "duration": 2400 if full else 1652,
                "area": 60.0 if full else 8.1, "clean_type": "all_zone" if full else "select_zone",
                "start_type": "app", "finish_reason": "finished_cleaning_4", "complete": 1,
                "wash_count": 2, "dust_collected": 1}

    async def rooms(self) -> list[dict]:
        names = ["Kitchen", "Dining room", "Living room", "Bedroom"]
        return [{"id": i, "raw_name": name} for i, name in enumerate(names, 1)]

    async def map(self) -> tuple[bytes, dict]:
        image = Image.new("RGBA", (600, 400), (0, 0, 0, 0))
        draw = ImageDraw.Draw(image)
        rooms = []
        for segment, color in enumerate(["#54766c", "#616f91", "#827384", "#627d92"], 1):
            x = ((segment - 1) % 2) * 294 + 8
            y = ((segment - 1) // 2) * 194 + 8
            draw.rounded_rectangle((x, y, x + 284, y + 184), 14, fill=color)
            rooms.append({"id": segment, "x": x + 142, "y": y + 92,
                          "color": list(bytes.fromhex(color[1:]))})
        out = io.BytesIO()
        image.save(out, "PNG")
        return out.getvalue(), {"width": 600, "height": 400, "rooms": rooms,
                                "robot": {"x": 215, "y": 134}, "cleaned_rooms": []}

    async def command(self, action: str) -> None:
        self._state = {"start": "cleaning", "pause": "paused", "stop": "idle", "home": "returning_home",
                       "locate": self._state}[action]

    async def clean_rooms(self, ids: list[int], repeat: int = 1) -> None:
        self._state = "segment_cleaning"

    async def set_mode(self, mode: str) -> None: self._mode = mode
    async def set_motor(self, fan: int, water: int, route: int | None) -> None:
        names = {101: "quiet", 102: "balanced", 103: "turbo", 104: "max", 108: "max_plus", 105: "off"}
        self._fan = names.get(fan, "max")
        self._mode = "mop" if fan == 105 else ("vacuum" if water == 200 else "vac_and_mop")
        self._water_code = water
        self._route = {300: "standard", 303: "deep_plus", 304: "fast"}.get(route, "standard")
    async def set_fan(self, name: str) -> None: self._fan = name
    async def set_water(self, name: str) -> None: self._water = name
    async def resolve_error(self) -> None: ...

    async def reset_consumable(self, key: str) -> None:
        self._reset_keys.add(key)
