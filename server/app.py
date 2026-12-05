"""Rubi - a family-friendly Roborock app.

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
from typing import ClassVar

from urllib.parse import urlsplit

from fastapi import Body, FastAPI, HTTPException, Query, Request, WebSocket
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import camera, i18n, maintenance
from .db import DB
from .notify import Notifier
from .robot import MockRobot, RealRobot
from .i18n import t
from .texts import problem_code, problem_text

ROOT = Path(__file__).resolve().parent.parent
MOCK = os.environ.get("ROBOROCK_MOCK") == "1"
DATA = Path(os.environ.get("RUBI_DATA", ROOT / ("data-demo" if MOCK else "data")))
WEB = ROOT / "web"
DATA.mkdir(mode=0o700, parents=True, exist_ok=True)
i18n.setup(DATA)
DAY = 86400
# Host names the server answers to. Anything else is refused, so a web page that points its own
# domain at 127.0.0.1 (DNS rebinding) can't drive the robot through a browser on this computer.
ALLOWED_HOSTS = ["localhost", "127.0.0.1", "*.ts.net",
                 *(h.strip() for h in os.environ.get("RUBI_HOSTS", "").split(",") if h.strip())]

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("rubi")


def is_transient(exc: BaseException) -> bool:
    """Robot timeouts and cloud hiccups: expected now and then, logged as one line."""
    return isinstance(exc, (TimeoutError, ConnectionError)) or type(exc).__module__.startswith("roborock")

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
        self.data_dir = DATA
        self.rooms_cfg_path = DATA / "rooms.json"
        self.notifier = Notifier(DATA, demo=MOCK)
        self.last_problem: str | None = None
        self.camera_lock = asyncio.Lock()
        self.camera_login_after = 0.0
        self.camera_failures = 0  # wrong camera codes in a row; each one doubles the wait
        self._rooms_cache: tuple[tuple[int, int], dict] | None = None
        self.fail_count = 0
        self.last_reconnect = 0.0
        self.away_since: float | None = None  # Rubi idle somewhere off the dock
        self.job: dict | None = None  # multi-phase job ("vacuum, then mop")
        # Live run control: rooms of the current run (in order), and rooms pushed to the end.
        self.job_rooms: list[int] = []
        self.current_room: int | None = None
        self.later_when_reached: set[int] = set()  # skip these when Rubi gets there, then clean them last
        self.deferred: list[int] = []               # cleaned in a follow-up run once this one ends
        self.deferred_ready = False
        self.last_settings: dict = {}

    # ----------------------------------------------------------- rooms config
    def _load_rooms(self) -> dict[str, dict]:
        """rooms.json, parsed again only when the file changes (it is read on every /api/state)."""
        try:
            st = self.rooms_cfg_path.stat()
        except FileNotFoundError:
            return {}
        stamp = (st.st_mtime_ns, st.st_size)
        if self._rooms_cache is None or self._rooms_cache[0] != stamp:
            self._rooms_cache = (stamp, json.loads(self.rooms_cfg_path.read_text()))
        return self._rooms_cache[1]

    def rooms_cfg(self) -> dict[str, dict]:
        """A copy of the room settings, with an entry for every room on the map."""
        cfg = {k: dict(v) for k, v in self._load_rooms().items()}
        missing = [str(r["id"]) for r in self.rooms_raw if str(r["id"]) not in cfg]
        if missing:
            for key in missing:
                cfg[key] = {}  # no name yet: shown with the default name in each phone's language
            self.save_rooms(cfg)
        return cfg

    def save_rooms(self, cfg: dict) -> None:
        tmp = self.rooms_cfg_path.with_suffix(".tmp")
        tmp.write_text(json.dumps(cfg, ensure_ascii=False, indent=2))
        tmp.replace(self.rooms_cfg_path)
        self._rooms_cache = None

    def room_names(self, ids: list[int]) -> list[str]:
        cfg = self.rooms_cfg()
        raw = {r["id"]: r["raw_name"] for r in self.rooms_raw}
        return [cfg.get(str(i), {}).get("name") or i18n.room_name(raw.get(i, str(i))) for i in ids]

    def rooms_view(self) -> list[dict]:
        cfg = self.rooms_cfg()
        last = self.db.last_clean_per_room()
        return [
            {"id": room["id"], "name": cfg.get(str(room["id"]), {}).get("name") or i18n.room_name(room["raw_name"]),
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
        with i18n.using(i18n.household()):
            for item in maintenance.plan(self.consumables, maintenance.usage_rates(records)):
                key = f"maint:{item['key']}"
                if item["level"] == "overdue":
                    await self.notifier.send(t("n.maint_title"), item["action"], key=key, cooldown=3 * DAY,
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
        if self.connected and (version is None or (self.map_png is None and self.saved_map is None)):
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
        if self.saved_map:
            return (*self.saved_map, True)
        raise HTTPException(503, t("e.map_unavailable"))

    async def refresh_status(self, *, allow_cached: bool = False) -> None:
        async with self.status_lock:
            if allow_cached and time.time() - self.status.get("ts", 0) < 5:
                return
            await self._refresh_status()

    async def _refresh_status(self) -> None:
        async with self.lock:
            self.status = await self.robot.status()
        self.status["problem"] = problem_code(self.status)  # translated per phone in public_status()
        if self.status.get("state") == "device_offline":
            return
        await self.check_problems()
        await self.send_home_if_stranded()
        cleaning = self.status.get("in_cleaning", False)
        if self.was_cleaning and not cleaning:
            await self.on_run_finished()
        self.was_cleaning = cleaning
        self.status["job_phase"] = self.job["phase"] if self.job else None
        if cleaning:
            await self.follow_run()
        await self.maybe_start_phase2()
        await self.maybe_start_deferred()

    async def follow_run(self) -> None:
        """Know which room Rubi is in; skip it if the family asked to leave it for the end."""
        try:
            await self.refresh_map()
        except Exception:
            return
        self.current_room = self.map_meta.get("current_room")
        room = self.current_room
        if room in self.later_when_reached and self.status.get("state") != "paused":
            self.later_when_reached.discard(room)
            await self.skip_current(later=True)

    async def skip_current(self, *, later: bool) -> int | None:
        room = self.current_room
        async with self.lock:
            await self.robot.skip_current_room()
        if later and room is not None and room not in self.deferred:
            self.deferred.append(room)
        log.info("Skipped room %s%s", room, " (cleaning it at the end)" if later else "")
        return room

    STRANDED_AFTER: ClassVar[dict[str, int]] = {"idle": 10 * 60, "paused": 30 * 60}

    async def send_home_if_stranded(self) -> None:
        """Rubi waiting off the dock (after driving, a pause, a cancelled job) goes home on its own."""
        st = self.status
        limit = self.STRANDED_AFTER.get(st.get("state"))
        if limit is None or st.get("charging") or st.get("problem") or self.camera_lock.locked() or self.job:
            self.away_since = None
            return
        now = time.time()
        if self.away_since is None:
            self.away_since = now
        elif now - self.away_since > limit:
            self.away_since = None
            log.info("Rubi was %s off the dock for %d min: sending it home", st.get("state"), limit // 60)
            try:
                async with self.lock:
                    await self.robot.command("home")
            except Exception:
                log.exception("could not send Rubi home")

    async def maybe_start_deferred(self) -> None:
        if not self.deferred_ready or self.job:
            return
        st = self.status
        if st.get("in_cleaning") or st.get("problem") or st.get("state") not in ("charging", "charging_complete"):
            return
        rooms, self.deferred, self.deferred_ready = self.deferred, [], False
        log.info("Cleaning rooms left for the end: %s", rooms)
        try:
            await begin_job(rooms, ordered=True, **self.last_settings)
        except Exception:
            log.exception("follow-up run failed")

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
            await start_job(job["rooms"], MOP_ONLY_FAN, job["water"], job["route"], 1, job.get("ordered", False))
            self.status["job_phase"] = 2
        except Exception:
            log.exception("phase 2 failed")
            self.job = None

    async def check_problems(self) -> None:
        with i18n.using(i18n.household()):
            await self._check_problems()

    async def _check_problems(self) -> None:
        problem = self.status.get("problem")
        if problem and problem != self.last_problem:
            await self.notifier.send(t("n.help_title"), problem_text(problem), key=f"problem:{problem}",
                                     cooldown=1800, priority=4, tags=["warning"])
        elif not problem and self.last_problem:
            await self.notifier.send(t("n.solved_title"), t("n.solved_body"), priority=2, tags=["white_check_mark"])
        self.last_problem = problem
        bag = self.status.get("dust_bag")
        if bag in {"full", "not_installed"}:
            await self.notifier.send(t("n.bag_title"), t("n.bag_full" if bag == "full" else "n.bag_missing"),
                                     key=f"dust_bag:{bag}", cooldown=DAY, priority=3, tags=["wastebasket"])
        else:
            self.notifier.forget("dust_bag:full")
            self.notifier.forget("dust_bag:not_installed")
        if self.status.get("water_shortage"):
            await self.notifier.send(t("n.water_title"), t("n.water_body"),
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
        self.current_room = None
        self.later_when_reached.clear()
        if self.deferred and not self.status.get("problem"):
            self.deferred_ready = True  # starts as soon as Rubi is back on the dock
            self.pending_rooms = []
            self.heavy_ts = 0
            return
        if not self.status.get("problem"):
            with i18n.using(i18n.household()):
                names = self.room_names(rooms) if rooms else []
                msg = t("n.done_rooms", rooms=", ".join(names)) if names else t("n.done_body")
                await self.notifier.send(t("n.done_title"), msg, priority=2, tags=["broom"])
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
            except Exception as e:  # keep the loop alive
                self.error = f"{type(e).__name__}: {e}"
                self.fail_count += 1
                # Robot timeouts happen several times a day; a full traceback is kept for real bugs only,
                # so the log (which launchd never rotates) doesn't fill up with them.
                if is_transient(e):
                    log.warning("poll failed (%d in a row): %s", self.fail_count, self.error)
                else:
                    log.exception("poll failed")
                # Reconnecting re-downloads the home data, which Roborock limits per day, so rebuild the
                # connection at most every 30 minutes; the library keeps retrying the robot by itself.
                if (self.connected and self.fail_count >= 3
                        and time.time() - self.last_reconnect > 30 * 60):
                    self.last_reconnect = time.time()
                    self.connected = False
                    await self.robot.close()
                await asyncio.sleep(3600 if "RateLimit" in type(e).__name__
                                    else min(90 * 2 ** (self.fail_count - 1), 15 * 60))
                continue
            if self.later_when_reached:
                await asyncio.sleep(8)
            else:
                await asyncio.sleep(20 if self.status.get("in_cleaning") else 90)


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


# No /docs, /redoc or /openapi.json: the API is for Rubi's own pages only.
app = FastAPI(title="Rubi", lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)

app.add_middleware(GZipMiddleware, minimum_size=1024)

CSP = ("default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
       "img-src 'self' data: blob:; media-src 'self' blob:; connect-src 'self'; "
       "frame-ancestors 'none'; base-uri 'none'; form-action 'none'; object-src 'none'")
UNSAFE_METHODS = {"POST", "PUT", "PATCH", "DELETE"}


@app.middleware("http")
async def guard(request: Request, call_next):
    """Same-origin writes, security headers and cache rules for every response."""
    i18n.use(i18n.pick(request.headers.get("x-rubi-lang")) or i18n.pick(request.headers.get("accept-language")))
    origin = request.headers.get("origin")
    if request.method in UNSAFE_METHODS and origin and urlsplit(origin).netloc != request.headers.get("host"):
        return JSONResponse({"detail": "cross-origin request blocked"}, status_code=403)
    response = await call_next(request)
    h = response.headers
    h.setdefault("X-Content-Type-Options", "nosniff")
    h.setdefault("Referrer-Policy", "no-referrer")
    h.setdefault("X-Frame-Options", "DENY")
    h.setdefault("Content-Security-Policy", CSP)
    if not request.url.path.startswith("/api/"):
        # Versioned assets (?v=N) never change; everything else revalidates on each load.
        h["Cache-Control"] = "public, max-age=31536000, immutable" if "v" in request.query_params else "no-cache"
    return response


# Added last, so it runs first: unknown Host headers never reach the app (camera socket included).
app.add_middleware(TrustedHostMiddleware, allowed_hosts=ALLOWED_HOSTS)


def _need_connection() -> None:
    if not S.connected:
        raise HTTPException(503, S.error or t("e.connecting"))


@app.websocket("/api/camera")
async def camera_socket(socket: WebSocket):
    await camera.serve(socket, S)


# ------------------------------------------------------------------ API
def public_status() -> dict:
    """The robot status, with the problem described in this phone's language."""
    return {**S.status, "problem": problem_text(S.status.get("problem"))}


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
        "lang": i18n.household(),
        "status": public_status(),
        "current_rooms": S.pending_rooms if S.status.get("in_cleaning") else [],
        "run": {
            "rooms": S.job_rooms,
            "cleaned": S.map_meta.get("cleaned_rooms") or [],
            "current": S.current_room,
            "later": sorted(S.later_when_reached),
            "deferred": S.deferred,
        } if S.status.get("in_cleaning") or S.deferred else None,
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
        raise HTTPException(409, t("e.map_changed"))
    cache = "private, max-age=86400, immutable" if v is not None else "no-store"
    return Response(png, media_type="image/png", headers={"Cache-Control": cache})


@app.post("/api/cmd/{action}")
async def command(action: str):
    _need_connection()
    if action not in {"start", "pause", "stop", "home", "locate", "cancel"}:
        raise HTTPException(404, "unknown action")
    async with S.lock:
        if action in {"cancel", "stop", "home"}:
            S.job = None
            S.pending_rooms = []
            forget_run_plan()
        if action == "cancel":  # drop the current job and go back to the dock
            await S.robot.command("stop")
            await asyncio.sleep(1)
            await S.robot.command("home")
        else:
            await S.robot.command(action)
    await asyncio.sleep(1.5)
    await S.refresh_status()
    return public_status()


FAN_CODES = {"quiet": 101, "balanced": 102, "turbo": 103, "max": 104, "max_plus": 108}
ROUTE_CODES = {"fast": 304, "standard": 300, "deep_plus": 303}
MOP_ONLY_FAN = 105
WATER_OFF = 200


def water_code(level: int) -> int:
    """Water slider position 1-30 -> device code (220 + position), as in the official app."""
    return 220 + max(1, min(30, int(level)))


async def start_job(rooms: list[int] | None, fan: int, water: int, route: int | None, repeat: int,
                    ordered: bool = False) -> None:
    async with S.lock:
        await S.robot.set_motor(fan, water, route)
        await asyncio.sleep(1)  # let the robot apply settings before starting
        if rooms:
            await S.robot.clean_rooms(rooms, repeat, ordered)
        elif repeat > 1:
            await S.robot.clean_rooms([r["id"] for r in S.rooms_raw], repeat)
        else:
            await S.robot.command("start")
    S.pending_rooms = rooms or []
    S.job_rooms = list(rooms) if rooms else [r["id"] for r in S.rooms_raw]
    S.current_room = None
    S.map_ts = 0  # the cached map belongs to the previous run; don't trust its "current room"


def validate_clean(rooms, mode, fan, water_level, route, repeat):
    if rooms is not None and (not rooms or not set(rooms) <= {r["id"] for r in S.rooms_raw}):
        raise HTTPException(422, t("e.pick_rooms"))
    if rooms is None and repeat > 1 and not S.rooms_raw:
        raise HTTPException(409, t("e.rooms_loading"))
    if mode not in {"vacuum", "mop", "vac_and_mop", "vac_then_mop"} or fan not in FAN_CODES or route not in ROUTE_CODES:
        raise HTTPException(422, t("e.bad_settings"))
    if repeat not in (1, 2) or not 1 <= water_level <= 30:
        raise HTTPException(422, t("e.bad_water"))


class Routine(BaseModel):
    name: str = Field(min_length=1, max_length=60)
    rooms: list[int] = Field(min_length=1)
    mode: str = "vac_and_mop"
    fan: str = "max"
    water_level: int = 15
    route: str = "standard"
    repeat: int = 1
    ordered: bool = False

    def settings(self) -> dict:
        values = self.model_dump()
        values["name"] = self.name.strip()
        if not values["name"]:
            raise HTTPException(422, t("e.routine_name"))
        values["rooms"] = list(dict.fromkeys(self.rooms))
        validate_clean(self.rooms, self.mode, self.fan, self.water_level, self.route, self.repeat)
        return values


@app.post("/api/routines", status_code=201)
async def create_routine(routine: Routine):
    return {"id": S.db.create_routine(routine.settings())}


def require_revision(success: bool) -> None:
    if not success:
        raise HTTPException(409, t("e.routine_changed"))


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
        raise HTTPException(409, t("e.routine_pending"))
    async with S.routine_start_lock:
        await S.refresh_status()
        if S.job or S.status.get("in_cleaning") or S.status.get("problem") or S.status.get("state") not in {
            "idle", "charging", "charging_complete", "sleeping", "standby"
        }:
            raise HTTPException(409, t("e.routine_busy"))
        saved = next((r for r in S.db.routines() if r["id"] == routine_id), None)
        require_revision(saved is not None and saved["revision"] == revision)
        return await clean_rooms(**{k: v for k, v in saved.items() if k not in {"id", "revision", "name"}})


async def begin_job(rooms: list[int] | None, mode: str, fan: str, water_level: int, route: str,
                    repeat: int = 1, ordered: bool = False) -> None:
    fan_code = FAN_CODES.get(fan, 104)
    route_code = ROUTE_CODES.get(route, 300)
    ordered = bool(ordered and rooms and len(rooms) > 1)
    S.job = None
    S.last_settings = {"mode": mode, "fan": fan, "water_level": water_level, "route": route}
    if mode == "vacuum":
        await start_job(rooms, fan_code, WATER_OFF, route_code, repeat, ordered)
    elif mode == "mop":
        await start_job(rooms, MOP_ONLY_FAN, water_code(water_level), route_code, repeat, ordered)
    elif mode == "vac_then_mop":
        # Phase 1 vacuums everything; when Rubi is back on the dock, phase 2 mops the same rooms.
        await start_job(rooms, fan_code, WATER_OFF, route_code, 1, ordered)
        S.job = {"phase": 1, "rooms": rooms, "water": water_code(water_level), "route": route_code,
                 "ordered": ordered}
    else:
        await start_job(rooms, fan_code, water_code(water_level), route_code, repeat, ordered)


def forget_run_plan() -> None:
    S.deferred, S.deferred_ready = [], False
    S.later_when_reached.clear()


@app.post("/api/clean")
async def clean_rooms(
    rooms: list[int] | None = Body(None),
    mode: str = Body("vac_and_mop"),          # vacuum | vac_and_mop | mop | vac_then_mop
    fan: str = Body("max"),
    water_level: int = Body(15),              # 1-30
    route: str = Body("standard"),
    repeat: int = Body(1),
    ordered: bool = Body(False),              # clean the rooms in the given order
):
    """Start a job on the given rooms (or the whole home), with the same options as the official app."""
    _need_connection()
    if rooms is not None:
        rooms = list(dict.fromkeys(rooms))  # a room listed twice would be sent to the robot twice
    validate_clean(rooms, mode, fan, water_level, route, repeat)
    forget_run_plan()
    await begin_job(rooms, mode, fan, water_level, route, repeat, ordered)
    await asyncio.sleep(1.5)
    await S.refresh_status()
    return {"started": rooms or "all", "status": public_status()}


async def _need_run() -> None:
    _need_connection()
    await S.refresh_status(allow_cached=True)
    if not S.status.get("in_cleaning"):
        raise HTTPException(409, t("e.not_cleaning"))


@app.post("/api/run/skip")
async def skip_room(later: bool = Body(False, embed=True)):
    """Skip the room Rubi is cleaning now; with later=true it is cleaned again at the end."""
    await _need_run()
    try:
        await S.refresh_map(force=True)
        S.current_room = S.map_meta.get("current_room")
    except Exception:
        pass
    room = await S.skip_current(later=later)
    return {"skipped": room, "deferred": S.deferred}


@app.post("/api/run/later")
async def later_room(room: int = Body(...), on: bool = Body(True)):
    """Move a room Rubi hasn't reached yet to the end of the run (or undo that)."""
    await _need_run()
    if room not in S.job_rooms or room in (S.map_meta.get("cleaned_rooms") or []):
        raise HTTPException(409, t("e.cant_defer"))
    if not on:
        S.later_when_reached.discard(room)
        if room in S.deferred and room != S.current_room:
            S.deferred.remove(room)
    elif room == S.current_room:
        await S.skip_current(later=True)
    else:
        S.later_when_reached.add(room)
    return {"later": sorted(S.later_when_reached), "deferred": S.deferred}


@app.post("/api/resolve")
async def resolve():
    _need_connection()
    async with S.lock:
        await S.robot.resolve_error()
    await S.refresh_status()
    return public_status()


@app.get("/api/notify")
async def notify_info():
    n = S.notifier
    return {"server": n.server, "topic": n.topic, "enabled": n.cfg.get("enabled", True)}


@app.post("/api/notify/test")
async def notify_test():
    with i18n.using(i18n.household()):
        ok = await S.notifier.send(t("n.test_title"), t("n.test_body"), priority=3, tags=["robot"])
    if not ok:
        raise HTTPException(502, "Could not reach ntfy")
    return {"ok": True}


@app.post("/api/maintenance/{key}/reset")
async def reset(key: str):
    _need_connection()
    if key not in {item[0] for item in maintenance.ITEMS if item[4]}:
        raise HTTPException(400, t("e.unknown_part"))
    async with S.lock:
        try:
            await S.robot.reset_consumable(key)
        except KeyError:
            raise HTTPException(400, t("e.unknown_part")) from None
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
        raise HTTPException(404, t("e.room_missing"))
    name = " ".join(name.split())  # trim and collapse inner whitespace / newlines
    if not name:
        raise HTTPException(422, t("e.room_empty"))
    if len(name) > 40:
        raise HTTPException(422, t("e.room_long"))
    cfg = S.rooms_cfg()
    c = cfg.setdefault(str(room_id), {})
    c["name"] = name
    S.save_rooms(cfg)
    return c


@app.put("/api/language")
async def set_language(lang: str = Body(embed=True)):
    """The household language: used for phone notifications and as the default for new phones."""
    if lang not in i18n.LANGS:
        raise HTTPException(422, t("e.bad_lang"))
    i18n.set_household(lang)
    return {"lang": lang}


# ------------------------------------------------------------------ website
@app.get("/")
async def index():
    return FileResponse(WEB / "index.html", headers={"Cache-Control": "no-cache"})


app.mount("/", StaticFiles(directory=WEB), name="web")
