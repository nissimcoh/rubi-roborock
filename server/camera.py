"""One authenticated viewer owns the preview and bounded manual-drive commands."""
import asyncio
import json
import logging
import secrets
import time
from contextlib import suppress
from urllib.parse import urlsplit

from fastapi import WebSocket, WebSocketDisconnect
from roborock.protocols.camera_signaling import parse_ice_candidate
from roborock.roborock_typing import RoborockCommand as Command

log = logging.getLogger("rubi.camera")
# Linear velocity in m/s, angular velocity in radians/s. Each pulse expires on the robot.
MOTION = {"forward": (0.12, 0), "back": (-0.1, 0), "left": (0, 0.6), "right": (0, -0.6)}
PULSE_MS = 350


class CameraError(Exception):
    """An explanation that may be displayed to the viewer."""


def same_origin(socket):
    origin = urlsplit(socket.headers.get("origin", ""))
    return (origin.netloc == socket.headers.get("host") and
            (origin.scheme == "https" or origin.scheme == "http" and
             origin.hostname in {"localhost", "127.0.0.1", "::1"}))


async def receive(socket):
    raw = await asyncio.wait_for(socket.receive_text(), 20)
    if len(raw) > 100_000:
        raise CameraError("בקשת מצלמה גדולה מדי")
    message = json.loads(raw)
    if not isinstance(message, dict):
        raise CameraError("התקבלה בקשת מצלמה לא תקינה")
    return message


async def remote(channel, command, params=None):
    # Use the same single transport as preview so a motion pulse is never replayed by channel fallback.
    reply = await channel.send_command(command, params=params)
    if reply not in ({}, ["ok"], "ok"):
        raise CameraError("הרובוט לא אישר את פקודת הנהיגה")


async def session(socket, state, props):
    camera = props.camera
    start = await receive(socket)
    pin = start.get("pin", "")
    if (start.get("type") != "start" or not isinstance(pin, str) or not pin.isascii()
            or not pin.isdigit() or len(pin) > 32):
        raise CameraError("הזינו את קוד הצפייה של Roborock")
    if time.monotonic() < state.camera_login_after:
        raise CameraError("המתינו כמה שניות לפני ניסיון חיבור נוסף")
    try:
        await camera.check_password(pin)
    except Exception:
        state.camera_login_after = time.monotonic() + 10
        raise CameraError("האימות נכשל. בדקו את קוד הצפייה ואת החיבור לרובוט.") from None

    preview = driving = offered = answered = False
    seq = 0
    try:
        await camera.start_preview(secrets.token_hex(8), pin)
        preview = True
        del start, pin
        try:
            turn = await camera.get_turn_server()
            ice_servers = [turn.as_dict()]
        except Exception:
            ice_servers = []  # Direct device-to-browser ICE can still work on the LAN.
        await socket.send_json({"type": "ready", "iceServers": ice_servers})
        deadline = time.monotonic() + 50
        while True:
            msg = await receive(socket)
            kind = msg.get("type")
            if kind == "close":
                break
            if not answered and time.monotonic() > deadline:
                raise CameraError("פג הזמן לחיבור הווידאו")
            if kind == "ping":
                await socket.send_json({"type": "pong"})
            elif kind == "offer" and not offered:
                await camera.send_sdp_offer(msg["sdp"])
                offered = True
            elif kind == "ice" and offered:
                candidate = parse_ice_candidate(msg["candidate"], msg.get("sdpMid"), msg.get("sdpMLineIndex"))
                await camera.send_ice_candidate(candidate)
            elif kind == "poll" and offered:
                answer = None if answered else await camera.get_sdp_answer()
                if answer and answer.type == "answer":
                    await socket.send_json({"type": "answer", "sdp": answer.sdp})
                    answered = True
                candidates = await camera.get_ice_candidates() if answered else []
                await socket.send_json({"type": "candidates", "items": [c.to_signaling_dict() for c in candidates]})
            elif kind == "arm" and answered and not driving:
                await state.refresh_status(allow_cached=True)
                st = state.status
                if (state.job or st.get("in_cleaning") or st.get("in_returning") or st.get("problem")
                        or st.get("state") not in {"idle", "charging", "charging_complete", "standby"}):
                    raise CameraError("נהיגה זמינה כשרובי פנוי או בתחנה")
                driving = True
                await remote(camera.rpc_channel, Command.APP_RC_START)
                await socket.send_json({"type": "armed"})
            elif kind == "move" and driving and msg.get("direction") in MOTION:
                velocity, omega = MOTION[msg["direction"]]
                seq += 1
                await remote(camera.rpc_channel, Command.APP_RC_MOVE, [
                    {"velocity": velocity, "omega": omega, "seqnum": seq, "duration": PULSE_MS}
                ])
                await socket.send_json({"type": "moved"})
            elif kind == "stop" and driving:
                seq += 1
                await remote(camera.rpc_channel, Command.APP_RC_MOVE, [
                    {"velocity": 0, "omega": 0, "seqnum": seq, "duration": PULSE_MS}
                ])
            else:
                raise CameraError("בקשת המצלמה אינה זמינה במצב הנוכחי")
    finally:
        for active, stop in ((driving, lambda: remote(camera.rpc_channel, Command.APP_RC_END)),
                             (preview, camera.stop_preview)):
            if active:
                try:
                    await asyncio.wait_for(stop(), 5)
                except Exception as exc:
                    log.warning("Camera session cleanup failed (%s)", type(exc).__name__)


async def serve(socket: WebSocket, state):
    if not same_origin(socket):
        await socket.close(code=1008)
        return
    await socket.accept()
    try:
        props = getattr(state.robot, "p", None)
        if not state.connected or state.error or state.status.get("state") == "device_offline":
            raise CameraError("אין קשר עם הרובוט כרגע")
        if not getattr(props, "camera", None):
            raise CameraError("המצלמה אינה זמינה בחיבור הנוכחי")
        if state.camera_lock.locked():
            raise CameraError("המצלמה כבר פתוחה במכשיר אחר")
        async with state.camera_lock:
            await session(socket, state, props)
    except WebSocketDisconnect:
        return
    except Exception as exc:
        detail = str(exc) if isinstance(exc, CameraError) else "החיבור למצלמה הסתיים. בדקו שהצפייה מרחוק מופעלת ושהמצלמה פנויה."
        log.info("Camera session ended (%s)", type(exc).__name__)
        with suppress(RuntimeError, OSError):
            await socket.send_json({"type": "error", "message": detail})
    finally:
        with suppress(RuntimeError, OSError):
            await socket.close()
