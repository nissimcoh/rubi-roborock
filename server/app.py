"""Rubi – a family-friendly Roborock app.

Run:  uv run --frozen uvicorn server.app:app --host 127.0.0.1 --port 8000
Mock: ROBOROCK_MOCK=1 uv run --frozen uvicorn server.app:app --port 8011
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import sqlite3
import time
from contextlib import asynccontextmanager, suppress
from pathlib import Path

from pydantic import BaseModel, Field

from fastapi import Body, FastAPI, HTTPException, Query
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles

from . import maintenance
from .db import DB
from .notify import Notifier
from .robot import MockRobot, RealRobot, process_map
from .texts import error_text

ROOT = Path(__file__).resolve().parent.parent
MOCK = os.environ.get("ROBOROCK_MOCK") == "1"
DATA = Path(os.environ.get("RUBI_DATA", ROOT / ("data-demo" if MOCK else "data")))
WEB = ROOT / "web"
DATA.mkdir(mode=0o700, parents=True, exist_ok=True)
DAY = 86400

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("rubi")

# Hebrew defaults by the room name the robot reports; edit later in data/rooms.json
DEFAULT_ROOMS = {
    "Kitchen": "מטבח",
    "Dining room": "פינת אוכל",
    "Living room": "סלון",
    "Corridor": "מסדרון",
    "Bathroom": "אמבטיה",
    "Guest bedroom": "חדר אורחים",
    "Master bedroom": "חדר שינה",
    "Bedroom": "חדר שינה",
}


class State:
    def __init__(self) -> None:
        self.robot = MockRobot(DATA) if MOCK else RealRobot(DATA)
        self.db = DB(DATA / "history.db")
        self.lock = asyncio.Lock()
        self.routine_start_lock = asyncio.Lock()
        self.status_lock = asyncio.Lock()
        self.connected = False
        self.error: str | None = None
        self.status: dict = {}
        self.consumables: dict = {}
        self.summary: dict = {}
        self.rooms_raw: list[dict] = []
        self.map_png: bytes | None = None
        self.map_meta: dict = {}
        self.map_ts = 0.0
        self.map_retry_after = 0.0
        self.saved_map: tuple[bytes, dict, float] | None = None
        self.heavy_ts = 0.0
        self.was_cleaning = False
        self.pending_rooms: list[int] = []
        self.rooms_cfg_path = DATA / "rooms.json"
        self.notifier = Notifier(DATA, demo=MOCK)
        self.last_problem: str | None = None
        self.offline_since: float | None = None
        self.offline_notified = False
        self.fail_count = 0
        self.job: dict | None = None  # multi-phase job ("vacuum, then mop")

    # ----------------------------------------------------------- rooms config
    def rooms_cfg(self) -> dict[str, dict]:
        cfg = json.loads(self.rooms_cfg_path.read_text()) if self.rooms_cfg_path.exists() else {}
        changed = False
        for r in self.rooms_raw:
            key = str(r["id"])
            if key not in cfg:
                raw = r["raw_name"].replace("’", "'")
                name = DEFAULT_ROOMS.get(raw, raw)
                if raw.endswith("'s room"):
                    name = f"החדר של {raw[:-7]}"
                cfg[key] = {"name": name}
                changed = True
        if changed:
            self.save_rooms(cfg)
        return cfg

    def save_rooms(self, cfg: dict) -> None:
        tmp = self.rooms_cfg_path.with_suffix(".tmp")
        tmp.write_text(json.dumps(cfg, ensure_ascii=False, indent=2))
        tmp.replace(self.rooms_cfg_path)

    def room_names(self, ids: list[int]) -> list[str]:
        cfg = self.rooms_cfg()
        return [cfg.get(str(i), {}).get("name", str(i)) for i in ids]

    def rooms_view(self) -> list[dict]:
        cfg = self.rooms_cfg()
        last = self.db.last_clean_per_room()
        return [
            {"id": room["id"], "name": cfg[str(room["id"])].get("name", room["raw_name"]),
             "last_cleaned": last.get(room["id"])}
            for room in self.rooms_raw
        ]

    # ----------------------------------------------------------- refreshing
    async def refresh_heavy(self) -> None:
        async with self.lock:
            self.consumables = await self.robot.consumables()
            self.summary = await self.robot.summary()
            if not self.rooms_raw:
                self.rooms_raw = await self.robot.rooms()
            known = self.db.known_record_ids()
            new_ids = [i for i in self.summary.get("records", []) if i not in known]
            for rid in new_ids:
                try:
                    rec = await self.robot.record(rid)
                except Exception:
                    log.exception("record %s failed", rid)
                    continue
                self.db.add_record(rec)
                if rec["clean_type"] == "all_zone" and rec.get("complete"):
                    self.db.add_room_cleans(rec["end"] or rec["begin"], [r["id"] for r in self.rooms_raw], "full")
        self.heavy_ts = time.time()
        await self.check_maintenance()

    async def check_maintenance(self) -> None:
        records = [dict(r) for r in self.db.records_since(int(time.time() - 30 * DAY))]
        for item in maintenance.plan(self.consumables, maintenance.usage_rates(records)):
            key = f"maint:{item['key']}"
            if item["level"] == "overdue":
                await self.notifier.send("תחזוקה ל-Rubi", item["action"], key=key, cooldown=3 * DAY,
                                         priority=3, tags=["wrench"])
            else:
                self.notifier.forget(key)

    async def refresh_map(self, force: bool = False) -> None:
        max_age = 15 if self.status.get("in_cleaning") else 300
        if not force and self.map_png and time.time() - self.map_ts < max_age:
            return
        async with self.lock:
            if not force and self.map_png and time.time() - self.map_ts < max_age:
                return
            if not force and time.monotonic() < self.map_retry_after:
                raise TimeoutError("Waiting to retry map request")
            try:
                self.map_png, self.map_meta = await self.robot.map()
            except Exception as exc:
                self.map_retry_after = time.monotonic() + 10
                log.warning("Could not refresh robot map: %s", exc)
                raise
            self.map_retry_after = 0.0
            self.map_ts = time.time()
            try:
                self.db.save_map(self.map_png, self.map_meta, self.map_ts)
            except sqlite3.Error:
                log.exception("Could not save map for offline display")

    async def display_map(self, version: int | None = None) -> tuple[bytes, dict, float, bool]:
        if self.connected and (version is None or self.map_png is None and self.saved_map is None):
            try:
                await self.refresh_map()
            except Exception:
                pass  # The display can fall back to a snapshot. Cleaning history cannot.
            else:
                return self.map_png, self.map_meta, self.map_ts, False
        if self.map_png is not None:
            return self.map_png, self.map_meta, self.map_ts, True
        if self.saved_map is None:
            self.saved_map = self.db.load_map()
            legacy = ROOT / "map.png"
            if self.saved_map is None and not MOCK and DATA == ROOT / "data" and legacy.is_file():
                try:
                    png, meta = await asyncio.to_thread(process_map, legacy.read_bytes(), None)
                    self.saved_map = png, meta, legacy.stat().st_mtime
                except OSError:
                    log.warning("Could not read saved map")
        if self.saved_map:
            return (*self.saved_map, True)
        raise HTTPException(503, "המפה אינה זמינה כרגע")

    async def refresh_status(self, *, allow_cached: bool = False) -> None:
        async with self.status_lock:
            if allow_cached and time.time() - self.status.get("ts", 0) < 5:
                return
            await self._refresh_status()

    async def _refresh_status(self) -> None:
        async with self.lock:
            self.status = await self.robot.status()
        self.status["problem"] = error_text(self.status)
        await self.check_problems()
        cleaning = self.status.get("in_cleaning", False)
        if self.was_cleaning and not cleaning:
            await self.on_run_finished()
        self.was_cleaning = cleaning
        self.status["job_phase"] = self.job["phase"] if self.job else None
        await self.maybe_start_phase2()

    async def maybe_start_phase2(self) -> None:
        job = self.job
        if not job or job["phase"] != 1 or job.get("ready") is not True:
            return
        st = self.status
        on_dock = st.get("state") in ("charging", "charging_complete")
        if not on_dock or st.get("in_cleaning") or st.get("problem"):
            return
        job["phase"] = 2
        log.info("Starting phase 2 (mop) for rooms %s", job["rooms"])
        try:
            await start_job(job["rooms"], MOP_ONLY_FAN, job["water"], job["route"], 1)
            self.status["job_phase"] = 2
        except Exception:
            log.exception("phase 2 failed")
            self.job = None

    async def check_problems(self) -> None:
        problem = self.status.get("problem")
        if problem and problem != self.last_problem:
            await self.notifier.send("Rubi צריך עזרה", problem, key=f"problem:{problem}", cooldown=1800,
                                     priority=4, tags=["warning"])
        elif not problem and self.last_problem:
            await self.notifier.send("הבעיה נפתרה", "Rubi חזר לעצמו", priority=2, tags=["white_check_mark"])
        self.last_problem = problem
        bag = self.status.get("dust_bag")
        if bag in {"full", "not_installed"}:
            await self.notifier.send("שקית האבק בתחנה", "השקית מלאה" if bag == "full" else "בדקו שהשקית מותקנת בתחנה",
                                     key=f"dust_bag:{bag}", cooldown=DAY, priority=3, tags=["wastebasket"])
        else:
            self.notifier.forget("dust_bag:full")
            self.notifier.forget("dust_bag:not_installed")
        if self.status.get("water_shortage"):
            await self.notifier.send("צריך למלא מים", "המיכל של המים הנקיים בתחנה ריק",
                                     key="water", cooldown=6 * 3600, priority=3, tags=["droplet"])

    async def on_run_finished(self) -> None:
        """A run just ended: record which rooms were actually cleaned."""
        try:
            await self.refresh_map(force=True)
            rooms = self.map_meta.get("cleaned_rooms") or self.pending_rooms
        except Exception:
            log.exception("map after run failed")
            rooms = self.pending_rooms
        if rooms:
            self.db.add_room_cleans(int(time.time()), rooms, "map")
            log.info("Run finished, cleaned rooms: %s", rooms)
        if self.job and self.job["phase"] == 1 and not self.status.get("problem"):
            self.job["ready"] = True  # vacuuming done; mopping starts once back on the dock
            self.heavy_ts = 0
            return
        self.job = None
        if not self.status.get("problem"):
            names = self.room_names(rooms) if rooms else []
            msg = f"ניקה: {', '.join(names)}" if names else "סיים את הניקוי"
            await self.notifier.send("Rubi סיים 🧹", msg, priority=2, tags=["broom"])
        self.pending_rooms = []
        self.heavy_ts = 0  # pull new record + consumables soon

    async def poll_forever(self) -> None:
        while True:
            try:
                if not self.connected:
                    try:
                        await self.robot.connect()
                    except Exception:
                        await self.robot.close()  # don't leak half-open sessions
                        raise
                    self.connected = True
                await self.refresh_status()
                if time.time() - self.heavy_ts > 15 * 60:
                    await self.refresh_heavy()
                self.error = None
                self.fail_count = 0
                if self.status.get("state") == "device_offline":
                    await self.mark_offline()
                else:
                    await self.mark_online()
            except Exception as e:  # keep the loop alive
                log.exception("poll failed")
                self.error = f"{type(e).__name__}: {e}"
                self.fail_count += 1
                await self.mark_offline()
                if self.connected and self.fail_count >= 3:  # start over with a fresh connection
                    self.connected = False
                    await self.robot.close()
            await asyncio.sleep(20 if self.status.get("in_cleaning") else 90)


    async def mark_offline(self) -> None:
        now = time.time()
        if self.offline_since is None:
            self.offline_since = now
        if not self.offline_notified and now - self.offline_since > 5 * 60:
            self.offline_notified = await self.notifier.send(
                "Rubi לא מחובר", "אין קשר עם הרובוט כבר 5 דקות. לבדוק שהוא דלוק ושה-Wi-Fi עובד",
                priority=4, tags=["electric_plug"])

    async def mark_online(self) -> None:
        if self.offline_notified:
            await self.notifier.send("Rubi מחובר שוב", "הקשר עם הרובוט חזר", priority=2, tags=["white_check_mark"])
        self.offline_since = None
        self.offline_notified = False


S = State()


@asynccontextmanager
async def lifespan(_app: FastAPI):
    task = asyncio.create_task(S.poll_forever())
    try:
        yield
    finally:
        task.cancel()
        with suppress(asyncio.CancelledError):
            await task
        await S.robot.close()


app = FastAPI(title="Rubi", lifespan=lifespan)


@app.middleware("http")
async def no_stale_assets(request, call_next):
    """Always revalidate the website files so a new design shows up on refresh."""
    response = await call_next(request)
    if not request.url.path.startswith("/api/"):
        response.headers["Cache-Control"] = "no-cache"
    return response


def _need_connection() -> None:
    if not S.connected:
        raise HTTPException(503, S.error or "Connecting to robot…")


# ------------------------------------------------------------------ API
@app.get("/api/state")
async def get_state(fresh: bool = False):
    _need_connection()
    if fresh:
        await S.refresh_status(allow_cached=True)
    records = [dict(r) for r in S.db.records_since(int(time.time() - 30 * DAY))]
    rates = maintenance.usage_rates(records)
    last = S.db.recent_records(1)
    return {
        "name": S.robot.name,
        "demo": MOCK,
        "routines": S.db.routines(),
        "maintenance_history": S.db.maintenance_history(),
        "status": S.status,
        "current_rooms": S.pending_rooms if S.status.get("in_cleaning") else [],
        "last_clean": dict(last[0]) if last else None,
        "rooms": S.rooms_view(),
        "maintenance": maintenance.plan(S.consumables, rates),
        "dock": {"dust_bag": S.status.get("dust_bag"),
                 "empties_since_change": S.db.empties_since_bag_change(S.consumables.get("dust_collection_work_times")),
                 "empties": S.consumables.get("dust_collection_work_times")},
        "usage": {**rates, "total_cleans": S.summary.get("clean_count"),
                  "total_hours": round((S.summary.get("clean_time") or 0) / 3600, 1),
                  "total_area": S.summary.get("clean_area")},
        "error": S.error,
    }


@app.get("/api/map.json")
async def map_meta():
    _, meta, captured, stale = await S.display_map()
    return {**meta, "version": int(captured * 1000), "stale": stale}


@app.get("/api/map.png")
async def map_png(v: int | None = None):
    png, _, captured, _ = await S.display_map(v)
    if v is not None and v != int(captured * 1000):
        raise HTTPException(409, "המפה התעדכנה")
    return Response(png, media_type="image/png", headers={"Cache-Control": "no-store"})


@app.post("/api/cmd/{action}")
async def command(action: str):
    _need_connection()
    if action not in {"start", "pause", "stop", "home", "locate", "cancel"}:
        raise HTTPException(404, "unknown action")
    async with S.lock:
        if action in {"cancel", "stop", "home"}:
            S.job = None
            S.pending_rooms = []
        if action == "cancel":  # drop the current job and go back to the dock
            await S.robot.command("stop")
            await asyncio.sleep(1)
            await S.robot.command("home")
        else:
            await S.robot.command(action)
    await asyncio.sleep(1.5)
    await S.refresh_status()
    return S.status


FAN_CODES = {"quiet": 101, "balanced": 102, "turbo": 103, "max": 104, "max_plus": 108}
ROUTE_CODES = {"fast": 304, "standard": 300, "deep_plus": 303}
MOP_ONLY_FAN = 105
WATER_OFF = 200


def water_code(level: int) -> int:
    """Water slider position 1-30 -> device code (220 + position), as in the official app."""
    return 220 + max(1, min(30, int(level)))


async def start_job(rooms: list[int] | None, fan: int, water: int, route: int | None, repeat: int) -> None:
    async with S.lock:
        await S.robot.set_motor(fan, water, route)
        await asyncio.sleep(1)  # let the robot apply settings before starting
        if rooms:
            await S.robot.clean_rooms(rooms, repeat)
        elif repeat > 1:
            await S.robot.clean_rooms([r["id"] for r in S.rooms_raw], repeat)
        else:
            await S.robot.command("start")
    S.pending_rooms = rooms or []


def validate_clean(rooms, mode, fan, water_level, route, repeat):
    if rooms is not None and (not rooms or not set(rooms) <= {r["id"] for r in S.rooms_raw}):
        raise HTTPException(422, "בחרו חדרים מהמפה הנוכחית")
    if rooms is None and repeat > 1 and not S.rooms_raw:
        raise HTTPException(409, "רשימת החדרים עדיין נטענת")
    if mode not in {"vacuum", "mop", "vac_and_mop", "vac_then_mop"} or fan not in FAN_CODES or route not in ROUTE_CODES:
        raise HTTPException(422, "הגדרות הניקוי אינן זמינות")
    if repeat not in (1, 2) or not 1 <= water_level <= 30:
        raise HTTPException(422, "בדקו את כמות המים ומספר המעברים")


class Routine(BaseModel):
    name: str = Field(min_length=1, max_length=60)
    rooms: list[int] = Field(min_length=1)
    mode: str = "vac_and_mop"
    fan: str = "max"
    water_level: int = 15
    route: str = "standard"
    repeat: int = 1

    def settings(self) -> dict:
        values = self.model_dump()
        values["name"] = self.name.strip()
        if not values["name"]:
            raise HTTPException(422, "תנו לרוטינה שם")
        values["rooms"] = list(dict.fromkeys(self.rooms))
        validate_clean(self.rooms, self.mode, self.fan, self.water_level, self.route, self.repeat)
        return values


@app.post("/api/routines", status_code=201)
async def create_routine(routine: Routine):
    return {"id": S.db.create_routine(routine.settings())}


def require_revision(success: bool) -> None:
    if not success:
        raise HTTPException(409, "הרוטינה השתנתה במכשיר אחר. פתחו אותה מחדש")


@app.put("/api/routines/{routine_id}")
async def update_routine(routine_id: int, routine: Routine, revision: int = Query(ge=1)):
    require_revision(S.db.update_routine(routine_id, revision, routine.settings()))
    return {"ok": True}


@app.delete("/api/routines/{routine_id}")
async def delete_routine(routine_id: int, revision: int = Query(ge=1)):
    require_revision(S.db.delete_routine(routine_id, revision))
    return {"ok": True}


@app.post("/api/routines/{routine_id}/run")
async def run_routine(routine_id: int, revision: int = Query(ge=1)):
    _need_connection()
    if S.routine_start_lock.locked():
        raise HTTPException(409, "כבר נשלחה בקשת הפעלה")
    async with S.routine_start_lock:
        await S.refresh_status()
        if S.job or S.status.get("in_cleaning") or S.status.get("problem") or S.status.get("state") not in {
            "idle", "charging", "charging_complete", "sleeping", "standby"
        }:
            raise HTTPException(409, "אפשר להפעיל רוטינה כשהרובוט פנוי")
        saved = next((r for r in S.db.routines() if r["id"] == routine_id), None)
        require_revision(saved is not None and saved["revision"] == revision)
        return await clean_rooms(**{k: v for k, v in saved.items() if k not in {"id", "revision", "name"}})


@app.post("/api/clean")
async def clean_rooms(
    rooms: list[int] | None = Body(None),
    mode: str = Body("vac_and_mop"),          # vacuum | vac_and_mop | mop | vac_then_mop
    fan: str = Body("max"),
    water_level: int = Body(15),              # 1-30
    route: str = Body("standard"),
    repeat: int = Body(1),
):
    """Start a job on the given rooms (or the whole home), with the same options as the official app."""
    _need_connection()
    validate_clean(rooms, mode, fan, water_level, route, repeat)
    fan_code = FAN_CODES.get(fan, 104)
    route_code = ROUTE_CODES.get(route, 300)
    S.job = None
    if mode == "vacuum":
        await start_job(rooms, fan_code, WATER_OFF, route_code, repeat)
    elif mode == "mop":
        await start_job(rooms, MOP_ONLY_FAN, water_code(water_level), route_code, repeat)
    elif mode == "vac_then_mop":
        # Phase 1 vacuums everything; when Rubi is back on the dock, phase 2 mops the same rooms.
        await start_job(rooms, fan_code, WATER_OFF, route_code, 1)
        S.job = {"phase": 1, "rooms": rooms, "water": water_code(water_level), "route": route_code}
    else:
        await start_job(rooms, fan_code, water_code(water_level), route_code, repeat)
    await asyncio.sleep(1.5)
    await S.refresh_status()
    return {"started": rooms or "all", "status": S.status}


@app.post("/api/settings")
async def settings(mode: str | None = Body(None), fan: str | None = Body(None), water: str | None = Body(None)):
    """Cleaning preferences: mode (vacuum / vac_and_mop / mop), suction and water level."""
    _need_connection()
    async with S.lock:
        if mode:
            await S.robot.set_mode(mode)
        if fan:
            await S.robot.set_fan(fan)
        if water:
            await S.robot.set_water(water)
    await asyncio.sleep(1)
    await S.refresh_status()
    return S.status


@app.post("/api/resolve")
async def resolve():
    _need_connection()
    async with S.lock:
        await S.robot.resolve_error()
    await S.refresh_status()
    return S.status


@app.get("/api/notify")
async def notify_info():
    n = S.notifier
    return {"server": n.server, "topic": n.topic, "enabled": n.cfg.get("enabled", True)}


@app.post("/api/notify/test")
async def notify_test():
    ok = await S.notifier.send("שלום מ-Rubi 👋", "ההתראות עובדות. מעכשיו תקבלו הודעה אם הוא נתקע או צריך משהו.",
                               priority=3, tags=["robot"])
    if not ok:
        raise HTTPException(502, "Could not reach ntfy")
    return {"ok": True}


@app.post("/api/maintenance/{key}/reset")
async def reset(key: str):
    _need_connection()
    if key not in {item[0] for item in maintenance.ITEMS if item[5]}:
        raise HTTPException(400, "חלק לא מוכר")
    async with S.lock:
        try:
            await S.robot.reset_consumable(key)
        except KeyError:
            raise HTTPException(400, "not resettable")
    S.db.log_maintenance(key)
    S.heavy_ts = 0
    try:
        await S.refresh_heavy()
    except Exception:
        log.exception("Counters will refresh on the next poll")
    return {"ok": True}


@app.post("/api/maintenance/dust-bag/replacement")
async def record_bag_change():
    _need_connection()
    async with S.lock:
        counters = await S.robot.consumables()
        S.consumables = counters
        S.db.log_maintenance("dust_bag", counters.get("dust_collection_work_times"))
    return {"ok": True}


@app.put("/api/rooms/{room_id}")
async def update_room(room_id: int, name: str = Body(embed=True)):
    if room_id not in {r["id"] for r in S.rooms_raw}:
        raise HTTPException(404, "חדר לא נמצא במפה")
    cfg = S.rooms_cfg()
    c = cfg.setdefault(str(room_id), {})
    if not name.strip():
        raise HTTPException(422, "הזינו שם לחדר")
    c["name"] = name.strip()
    S.save_rooms(cfg)
    return c


@app.get("/api/history")
async def history(limit: int = Query(30, ge=1, le=100)):
    return [dict(r) for r in S.db.recent_records(limit)]


# ------------------------------------------------------------------ website
@app.get("/")
async def index():
    return FileResponse(WEB / "index.html", headers={"Cache-Control": "no-cache"})


app.mount("/", StaticFiles(directory=WEB), name="web")
