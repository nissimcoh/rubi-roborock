<img src="web/icon-192.png" width="72" height="72" alt="Rubi app icon">

# Rubi

**A Hebrew, right-to-left web app for a household sharing a Roborock Saros 20.** Pick a room on the floor plan, start a saved routine, or check when someone last replaced the dock bag. A single Python service on the home computer keeps both phones in sync.

[מדריך בעברית](README.he.md) · [Development roadmap](ROADMAP.md)

## Try it without a robot

You need Python 3.12 or newer and [uv](https://docs.astral.sh/uv/). Run the following in a terminal on macOS or Linux.

```sh
git clone https://github.com/nissimcoh/rubi-saros20.git
cd rubi-saros20
ROBOROCK_MOCK=1 uv run --frozen uvicorn server.app:app --host 127.0.0.1 --port 8011
```

Open [the local demo](http://127.0.0.1:8011). The demo uses a synthetic four-room floor plan, writes to `data-demo/`, and disables outgoing notifications.

**A one-minute walkthrough.** Open **חדרים** (Rooms) and tap the kitchen. Its floor area changes color. Open **רוטינות** (Routines), choose **יצירת רוטינה** (Create), and save a kitchen-and-dining-room vacuum routine called **אחרי הארוחה** (“After dinner”). Saving and starting are separate actions. Open **תחזוקה** (Maintenance) to record a bag change and see the new entry in the shared journal.

## What it does

| Screen | What you can do |
| --- | --- |
| Home | Check robot status and battery, clean the whole home, pause, resume, locate the robot, or send it back to the dock. |
| Rooms | Select rooms on the map or from a list, zoom in, rename rooms in Hebrew, and choose suction, water level and cleaning mode. |
| Routines | Save named room selections and cleaning settings. Start them manually from either phone. Revision checks handle edits made on another phone. |
| Maintenance | Track consumable counters, see estimates based on recent usage, record replacements, and count dock emptyings after a recorded bag change. |

## Connect a Saros 20

Rubi is an independent project developed for the **Saros 20**. It uses the first compatible V1 vacuum on the Roborock account. Other models and multi-robot selection have not been validated.

1. Pair the vacuum in the official Roborock app and create a room map.
2. From the repository directory, run `uv run --frozen python login.py`. Enter your account email and the verification code sent by Roborock.
3. Start the service. On macOS, `./run.sh` runs it with `caffeinate`. For a foreground server on macOS or Linux, use the command below.

```sh
uv run --frozen uvicorn server.app:app --host 127.0.0.1 --port 8000
```

Open [Rubi on the host computer](http://127.0.0.1:8000). The computer must remain awake and connected for commands, status updates and two-phase jobs. The included [LaunchAgent template](com.rubi.server.plist.in) can start the service at macOS login once its project-path placeholders are replaced with the absolute checkout path.

### Use it on iPhone

The HTTP API relies on private network access and has no application-level login. Keep the server bound to loopback. For phones already on a private Tailscale network, one option is to proxy an available HTTPS port on the host:

```sh
tailscale serve status
tailscale serve --bg --https=8443 http://127.0.0.1:8000
```

Open the private HTTPS address printed by Tailscale in Safari. Use **Share → Add to Home Screen**. Each device with access to that service can control the robot and view the map. [Tailscale Serve documentation](https://tailscale.com/docs/reference/tailscale-cli/serve)

## How it works

The browser serves as a remote control. FastAPI polls the robot through `python-roborock` and serves the last known state to both phones. A shared map cache avoids fetching the floor plan twice when both phones open it. The map renderer associates identifiable floor pixels with room IDs so a tap on a wall cannot select a room. SQLite holds cleaning records, routines and the maintenance journal.

| Code | Responsibility |
| --- | --- |
| [server/app.py](server/app.py) | API, polling, cleaning commands and coordination between phases |
| [server/robot.py](server/robot.py) | Real and simulated device adapters and map processing |
| [server/db.py](server/db.py) · [server/maintenance.py](server/maintenance.py) | Persistence and maintenance estimates |
| [web/](web/) | Hebrew RTL interface and canvas map, with no frontend build step |

**Camera and driving (experimental).** Open Rooms → Camera over the private HTTPS address and enter the remote-view PIN configured in Roborock. Once live video appears, enable manual drive and hold a direction. Releasing it sends a stop command. Each movement has a short device-side duration. The browser receives video through WebRTC, and the server handles signaling over a same-origin WebSocket. Rubi does not record video or persist the PIN. One viewer can connect at a time. Firmware compatibility and physical motion still need verification with a real device.

**Data and notifications.** Live data stays under `data/` by default. This includes the Roborock session, room aliases, SQLite database and notification topic. The real adapter uses the Roborock account and services. Live notifications default to ntfy.sh and may include room names. To disable delivery, set `enabled` to `false` in `data/notify.json` and restart. Keep the data directory and topic private.

**Known limitation.** Room history is best effort. When the robot provides no room-level map result at the end of a run, Rubi can fall back to the requested rooms. An interrupted run can therefore make a room's last-cleaned time too recent.

## Run the tests

```sh
uv run --frozen python -m unittest discover -s tests -v
node --test tests/*.cjs
```

The Python suite uses a simulated robot and temporary databases. The JavaScript test exercises map selection at display scale, including walls, transparent pixels and ambiguous room colors. Node.js 20+ is sufficient for this test. The app itself runs without Node.js.
