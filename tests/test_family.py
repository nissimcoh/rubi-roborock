import asyncio
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

from fastapi import HTTPException

# Import the app with an isolated database and synthetic device.
scratch = tempfile.TemporaryDirectory()
with patch.dict(os.environ, {"ROBOROCK_MOCK": "1", "RUBI_DATA": scratch.name}):
    from server import app
from server.db import DB


class FamilyFlows(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        data = patch.object(app, "DATA", Path(self.directory.name))
        data.start()
        self.addCleanup(data.stop)
        self.state = app.State()
        singleton = patch.object(app, "S", self.state)
        singleton.start()
        self.addCleanup(singleton.stop)
        self.addCleanup(self.state.db.conn.close)
        self.state.connected = True
        await self.state.refresh_status()
        await self.state.refresh_heavy()

    async def test_lost_connection_and_recovery_are_silent(self):
        online = await self.state.robot.status()
        offline = {**online, "state": "device_offline"}
        statuses = [offline, OSError("asleep"), online]
        async def next_tick(_):
            if not statuses:
                raise asyncio.CancelledError
        async def next_status():
            result = statuses.pop(0)
            if isinstance(result, Exception):
                raise result
            return result
        with patch.object(self.state.robot, "status", next_status), \
             patch.object(self.state.notifier, "send", AsyncMock()) as push, \
             patch.object(app.asyncio, "sleep", next_tick), self.assertLogs("rubi", level="ERROR"):
            with self.assertRaises(asyncio.CancelledError):
                await self.state.poll_forever()
            push.assert_not_awaited()
        self.assertTrue(self.state.connected)
        self.assertIsNone(self.state.error)

    async def test_empty_or_unknown_room_selection_never_starts_robot(self):
        for rooms in ([], [999]):
            with self.assertRaises(HTTPException):
                await app.clean_rooms(rooms, "vacuum", "max", 15, "standard", 1)
        self.assertEqual((await self.state.robot.status())["state"], "charging")

    async def test_concurrent_map_requests_share_one_load(self):
        original = self.state.robot.map
        async def slow_map():
            await asyncio.sleep(0)
            return await original()
        with patch.object(self.state.robot, "map", AsyncMock(side_effect=slow_map)) as fetch:
            await asyncio.gather(self.state.refresh_map(), self.state.refresh_map())
            fetch.assert_awaited_once()
        self.assertTrue(self.state.map_png.startswith(b"\x89PNG"))
        self.assertEqual(len(self.state.map_meta["rooms"]), 4)

    async def test_map_timeout_then_offline_restart(self):
        fresh = await app.map_meta()
        self.assertFalse(fresh["stale"])
        png = (await app.map_png(fresh["version"])).body
        with patch.object(app.time, "time", return_value=self.state.map_ts + 301), \
             patch.object(self.state.robot, "map", AsyncMock(side_effect=TimeoutError)) as fetch:
            stale = await app.map_meta()
            self.assertEqual(stale, {**fresh, "stale": True})
            self.assertEqual((await app.map_png(stale["version"])).body, png)
            fetch.assert_awaited_once()
        restart = app.State()
        self.addCleanup(restart.db.conn.close)
        with patch.object(app, "S", restart):
            self.assertEqual(await app.map_meta(), stale)
            self.assertEqual((await app.map_png(stale["version"])).body, png)
            self.assertIsNone(restart.map_png)
            with self.assertRaises(HTTPException) as mismatch:
                await app.map_png(stale["version"] - 1)
            self.assertEqual(mismatch.exception.status_code, 409)

    async def test_legacy_map_available_on_first_offline_start(self):
        self.state.connected = False
        with self.assertRaises(HTTPException) as missing:
            await app.map_meta()
        self.assertEqual(missing.exception.status_code, 503)
        root = Path(self.directory.name)
        png, _ = await self.state.robot.map()
        (root / "map.png").write_bytes(png)
        with patch.object(app, "MOCK", False), patch.object(app, "ROOT", root), \
             patch.object(app, "DATA", root / "data"):
            meta = await app.map_meta()
            self.assertTrue(meta["stale"])
            self.assertGreater(meta["width"], 0)
            self.assertTrue((await app.map_png(meta["version"])).body.startswith(b"\x89PNG"))

    async def test_bag_baseline_and_journal_survive_restart(self):
        await app.record_bag_change()
        reopened = DB(Path(self.directory.name) / "history.db")
        self.addCleanup(reopened.conn.close)
        self.assertEqual(reopened.maintenance_history()[0]["part"], "dust_bag")
        self.assertEqual(reopened.empties_since_bag_change(123), 4)
        self.assertIsNone(reopened.empties_since_bag_change(0))

    async def test_sensor_reset_records_only_a_successful_acknowledgement(self):
        await app.reset("sensor")
        self.assertEqual(self.state.db.maintenance_history()[0]["part"], "sensor")
        self.assertEqual(self.state.consumables["sensor_dirty_time"], 0)
        with patch.object(self.state.robot, "reset_consumable", AsyncMock(side_effect=OSError)):
            with self.assertRaises(OSError):
                await app.reset("sensor")
        self.assertEqual(len(self.state.db.maintenance_history()), 1)

    async def test_existing_room_names_survive_retirement_of_frequency_settings(self):
        self.state.rooms_cfg_path.write_text('{"1":{"name":"מטבח פתוח","every_days":0}}')
        rooms = self.state.rooms_view()
        self.assertEqual(next(r["name"] for r in rooms if r["id"] == 1), "מטבח פתוח")
        await app.update_room(1, "המטבח")
        self.assertEqual(self.state.room_names([1]), ["המטבח"])

    async def test_shared_routine_lifecycle(self):
        draft = app.Routine(name=" אחרי הארוחה ", rooms=[1, 2], mode="vacuum", fan="quiet")
        rid = (await app.create_routine(draft))["id"]
        self.assertEqual((await self.state.robot.status())["state"], "charging")
        second_client = DB(Path(self.directory.name) / "history.db")
        self.addCleanup(second_client.conn.close)
        self.assertEqual(second_client.routines()[0]["name"], "אחרי הארוחה")
        draft.rooms = [2]
        await app.update_routine(rid, draft, 1)
        with self.assertRaises(HTTPException):
            await app.delete_routine(rid, 1)
        with patch.object(self.state.robot, "clean_rooms", AsyncMock()) as clean:
            with self.assertRaises(HTTPException):
                await app.run_routine(rid, 1)
            clean.assert_not_awaited()
            await app.run_routine(rid, 2)
            clean.assert_awaited_once_with([2], 1)
            self.assertEqual(self.state.robot._fan, "quiet")
        await app.delete_routine(rid, 2)
        self.assertEqual(second_client.routines(), [])

    async def test_routine_with_missing_room_cannot_start(self):
        rid = (await app.create_routine(app.Routine(name="מטבח", rooms=[1])))["id"]
        self.state.rooms_raw = []
        with patch.object(self.state.robot, "set_motor", AsyncMock()) as motor:
            with self.assertRaises(HTTPException):
                await app.run_routine(rid, 1)
            motor.assert_not_awaited()

    async def test_demo_cannot_send_notifications(self):
        with patch("server.notify.aiohttp.ClientSession") as client:
            self.assertFalse(await self.state.notifier.send("test", "test"))
            client.assert_not_called()
