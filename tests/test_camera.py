import asyncio
import json
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock

from fastapi import WebSocketDisconnect
from roborock.data.camera import CameraSdpDescription, CameraTurnServer
from server.camera import Command, PULSE_MS, serve


class Socket:
    def __init__(self, messages):
        self.headers = {"origin": "https://house.test:8443", "host": "house.test:8443"}
        self.messages = iter(messages)
        self.sent = []
        self.accept = AsyncMock()
        self.close = AsyncMock()

    async def receive_text(self):
        try:
            return json.dumps(next(self.messages))
        except StopIteration:
            raise WebSocketDisconnect()

    async def send_json(self, msg):
        self.sent.append(msg)


class CameraTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.camera = AsyncMock()
        self.camera.get_turn_server.return_value = CameraTurnServer(["turn:example.invalid"])
        self.camera.get_sdp_answer.return_value = CameraSdpDescription("test answer", "answer")
        self.camera.get_ice_candidates.return_value = []
        self.commands = AsyncMock()
        self.commands.send_command.return_value = {}
        self.camera.rpc_channel = self.commands
        props = SimpleNamespace(camera=self.camera)
        self.state = SimpleNamespace(robot=SimpleNamespace(p=props), connected=True, error=None,
                                     status={"state": "charging"}, job=None, refresh_status=AsyncMock(),
                                     camera_lock=asyncio.Lock(), camera_login_after=0)
        self.signaling = [{"type": "start", "pin": "1234"}, {"type": "offer", "sdp": "offer"},
                          {"type": "ice", "candidate": "candidate:1 1 udp 1234 192.0.2.1 5000 typ host"},
                          {"type": "poll"}]

    async def test_view_and_drive_cleanup_on_disconnect(self):
        socket = Socket(self.signaling + [{"type": "arm"}, {"type": "move", "direction": "left"}, {"type": "stop"}])
        await serve(socket, self.state)
        self.assertEqual([m["type"] for m in socket.sent], ["ready", "answer", "candidates", "armed", "moved"])
        self.camera.send_ice_candidate.assert_awaited_once()
        calls = self.commands.send_command.await_args_list
        self.assertEqual([c.args[0] for c in calls], [Command.APP_RC_START, Command.APP_RC_MOVE,
                                                     Command.APP_RC_MOVE, Command.APP_RC_END])
        pulse, stop = [c.kwargs["params"][0] for c in calls[1:3]]
        self.assertEqual(pulse["duration"], PULSE_MS)
        self.assertGreater(pulse["omega"], 0)
        self.assertEqual((stop["omega"], stop["velocity"]), (0, 0))
        self.assertGreater(stop["seqnum"], pulse["seqnum"])
        self.camera.stop_preview.assert_awaited_once()
        self.assertFalse(self.state.camera_lock.locked())

    async def test_view_only_and_invalid_motion(self):
        socket = Socket(self.signaling + [{"type": "move", "direction": "forward"}])
        await serve(socket, self.state)
        self.assertEqual(socket.sent[-1]["type"], "error")
        self.commands.send_command.assert_not_awaited()
        self.camera.stop_preview.assert_awaited_once()

    async def test_refused_pin_and_concurrent_viewer(self):
        async with self.state.camera_lock:
            socket = Socket(self.signaling)
            await serve(socket, self.state)
            self.camera.check_password.assert_not_awaited()
            self.assertEqual(socket.sent[-1]["type"], "error")
        self.camera.check_password.side_effect = ValueError("secret")
        for _ in range(2):
            socket = Socket(self.signaling)
            await serve(socket, self.state)
            self.assertNotIn("secret", str(socket.sent))
            self.assertEqual(socket.sent[-1]["type"], "error")
        self.camera.check_password.assert_awaited_once()
        self.camera.start_preview.assert_not_awaited()

    async def test_cross_origin_and_plain_http_rejected(self):
        for origin in ["https://other.test", "http://house.test:8443"]:
            socket = Socket(self.signaling)
            socket.headers["origin"] = origin
            await serve(socket, self.state)
            socket.accept.assert_not_awaited()
            socket.close.assert_awaited_once_with(code=1008)

    async def test_cannot_arm_during_cleaning(self):
        self.state.status = {"state": "cleaning", "in_cleaning": True}
        socket = Socket(self.signaling + [{"type": "arm"}])
        await serve(socket, self.state)
        self.commands.send_command.assert_not_awaited()
        self.camera.stop_preview.assert_awaited_once()
