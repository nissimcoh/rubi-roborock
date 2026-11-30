"""One authenticated viewer owns the preview and bounded manual-drive commands."""
import asyncio
import json
import logging
import math
import secrets
import time
from contextlib import suppress
from pathlib import Path
from urllib.parse import urlsplit

from fastapi import WebSocket, WebSocketDisconnect
from roborock.protocols.camera_signaling import parse_ice_candidate
from roborock.roborock_typing import RoborockCommand as Command

log = logging.getLogger("rubi.camera")
# Linear velocity in m/s, angular velocity in radians/s. Each pulse expires on the robot.
# Joystick limits. Each pulse expires on the robot, so a lost connection stops it within PULSE_MS.
MAX_FORWARD, MAX_BACK, MAX_TURN = 0.25, 0.12, 1.0
PULSE_MS = 350


def joystick(msg) -> tuple[float, float]:
    """Map joystick axes (v forward/back, w left/right, each -1..1) to (m/s, rad/s)."""
    try:
        v, w = float(msg.get("v", 0)), float(msg.get("w", 0))
    except (TypeError, ValueError):
        raise CameraError("פקודת נהיגה לא תקינה") from None
    if not (math.isfinite(v) and math.isfinite(w)):
        raise CameraError("פקודת נהיגה לא תקינה")
    v, w = max(-1.0, min(1.0, v)), max(-1.0, min(1.0, w))
    return round(v * (MAX_FORWARD if v > 0 else MAX_BACK), 3), round(w * MAX_TURN, 3)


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


def _pattern_file(data_dir: Path) -> Path:
    return data_dir / "camera.json"


def remember_pattern_base(data_dir: Path, base: int) -> None:
    with suppress(OSError):
        _pattern_file(data_dir).write_text(json.dumps({"pattern_base": base}))


def password_candidates(start: dict, data_dir: Path) -> list[tuple[str, int | None]]:
    """PIN digits as typed, or a drawn 3x3 pattern (dot indexes 0-8, row by row from the top-left).

    Roborock turns a pattern into digits. We number the dots 1-9 first and fall back to 0-8 once;
    whichever the robot accepts is remembered so later logins need a single attempt.
    """
    pattern = start.get("pattern")
    if pattern is not None:
        if (not isinstance(pattern, list) or not 4 <= len(pattern) <= 9 or len(set(pattern)) != len(pattern)
                or not all(isinstance(i, int) and 0 <= i <= 8 for i in pattern)):
            raise CameraError("ציירו תבנית של לפחות 4 נקודות")
        stored = None
        with suppress(OSError, ValueError, AttributeError):
            stored = json.loads(_pattern_file(data_dir).read_text()).get("pattern_base")
        bases = [stored] if stored in (0, 1) else [1, 0]
        return [("".join(str(i + base) for i in pattern), base) for base in bases]
    pin = start.get("pin", "")
    if not isinstance(pin, str) or not pin.isascii() or not pin.isdigit() or len(pin) > 32:
        raise CameraError("הזינו את קוד הצפייה של Roborock")
    return [(pin, None)]


async def remote(channel, command, params=None):
    # Use the same single transport as preview so a motion pulse is never replayed by channel fallback.
    reply = await channel.send_command(command, params=params)
    if reply not in ({}, ["ok"], "ok"):
        raise CameraError("הרובוט לא אישר את פקודת הנהיגה")


async def session(socket, state, props):
    camera = props.camera
    start = await receive(socket)
    if start.get("type") != "start":
        raise CameraError("הזינו את קוד הצפייה של Roborock")
    candidates = password_candidates(start, state.data_dir)
    if time.monotonic() < state.camera_login_after:
        raise CameraError("המתינו כמה שניות לפני ניסיון חיבור נוסף")
    pin = None
    for code, base in candidates:
        try:
            await camera.check_password(code)
        except Exception as exc:  # never log the code itself
            log.warning("Camera code rejected (%s: %s, encoding=%s, digits=%d)",
                        type(exc).__name__, exc, "pin" if base is None else f"pattern-{base}", len(code))
            continue
        pin = code
        if base is not None:
            remember_pattern_base(state.data_dir, base)
        break
    if pin is None:
        state.camera_login_after = time.monotonic() + 10
        raise CameraError("הקוד לא התקבל. נסו שוב, ובדקו שהצפייה מרחוק מופעלת באפליקציית Roborock.")

    preview = driving = offered = answered = voice = moved = False
    seq = 0
    try:
        await camera.start_preview(secrets.token_hex(8), pin)
        preview = True
        del start, pin, candidates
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
            elif kind == "voice" and answered:
                on = bool(msg.get("on"))
                if on != voice:
                    await (camera.start_voice_chat() if on else camera.stop_voice_chat())
                    voice = on
                await socket.send_json({"type": "voice", "on": voice})
            elif kind == "move" and driving:
                velocity, omega = joystick(msg)
                moved = moved or bool(velocity or omega)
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
        for active, stop in ((voice, camera.stop_voice_chat),
                             (driving, lambda: remote(camera.rpc_channel, Command.APP_RC_END)),
                             (preview, camera.stop_preview)):
            if active:
                try:
                    await asyncio.wait_for(stop(), 5)
                except Exception as exc:
                    log.warning("Camera session cleanup failed (%s)", type(exc).__name__)
        if moved:  # driven off the dock: take Rubi home so it doesn't sit there until the battery dies
            try:
                async with state.lock:
                    await asyncio.wait_for(state.robot.command("home"), 10)
                log.info("Camera closed after driving: sending Rubi back to the dock")
            except Exception as exc:
                log.warning("Could not send Rubi home after driving (%s)", type(exc).__name__)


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
        if isinstance(exc, CameraError):
            log.info("Camera session ended: %s", exc)
        else:
            log.warning("Camera session failed", exc_info=exc)
        with suppress(RuntimeError, OSError):
            await socket.send_json({"type": "error", "message": detail})
    finally:
        with suppress(Exception):  # the phone may already be gone
            await socket.close()
