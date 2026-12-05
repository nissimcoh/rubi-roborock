# Rubi

**A self-hosted companion app for the Roborock Saros 20, built for the whole household.**

Rubi runs on a computer at home and serves a fast, installable web app to every phone in the house. It covers what the official Roborock app does day to day, and adds the things a family actually asks for: clean the rooms *in the order I choose*, skip the room the kids are playing in, tell me when the bag is full, and show everyone the same maintenance log.

<p align="center">
  <img src="docs/screenshots/order.webp" width="200" alt="Choosing the order in which rooms are cleaned">
  &nbsp;
  <img src="docs/screenshots/run.webp" width="200" alt="Live run with skip and clean-it-last controls">
  &nbsp;
  <img src="docs/screenshots/rooms.webp" width="200" alt="Room map with selected rooms">
  &nbsp;
  <img src="docs/screenshots/care.webp" width="200" alt="Maintenance forecast for each part">
</p>

## Highlights

### Clean rooms in your order
Tap rooms in the sequence you want, for example bedroom first while everyone is at breakfast, then the kitchen once it is empty. Rooms without a number are cleaned last. The order goes to the robot with the cleaning command, and routines remember it. The official app has no way to do this.

### Change the plan while Rubi is cleaning
The home screen lists every room in the current run and highlights the one in progress.

- **Skip this room:** move on right away.
- **Clean it last:** leave now and come back after everything else.
- **Do last** on any upcoming room: when Rubi reaches it, it passes it by and returns at the end.

If the run finishes with rooms still left for the end, Rubi heads back out for them as soon as it is on the dock.

### Every cleaning option, one sheet
Vacuum, mop, both together, or **vacuum everything first and then mop**: Rubi runs two separate passes and starts the mopping pass by itself once it is back on the dock. Suction (Quiet to Max+), water level (1–30), route (Fast, Standard, Deep) and passes are all available, with plain-language descriptions.

### Shared routines
Save rooms, order and settings as a named routine ("After dinner") and run it from either phone. If the same routine is edited on two phones at once, the later save is refused instead of silently overwriting.

### Maintenance that predicts, not just counts
Each part shows how much life is left, and when it will run out based on how much you actually clean. Marking a part as done resets the robot's counter and writes an entry to a care log both phones see. The dock's dust bag is tracked separately, by emptying count since the last recorded change.

### Live camera, voice and driving
- Unlock with the same pattern or code you set in the Roborock app.
- Listen to the room, or hold to talk through the robot's speaker.
- Turn the phone sideways for full screen and drive with an on-screen joystick.
- When you close the camera after driving, Rubi goes back to the dock on its own.

### Notifications that matter
Get a push notification through the free [ntfy](https://ntfy.sh) app when Rubi is stuck, the bag is full, the water tank is empty, a part is overdue, or a run is done. Lost-connection noise, like the computer going to sleep, is deliberately never sent.

### Small things done properly
- English and Hebrew, chosen per phone, with full right-to-left layout.
- Rename rooms once and both phones see the new name.
- The last map is kept, so the app stays usable while the robot is offline.
- Rubi left waiting off the dock (after a pause or manual driving) is sent home automatically.

## How it works

```
iPhone / Android (installed web app)
        │  HTTPS over your private network (e.g. Tailscale)
        ▼
Rubi server: FastAPI + SQLite, on an always-on computer at home
        │  python-roborock (Roborock cloud + MQTT, WebRTC for the camera)
        ▼
Roborock Saros 20
```

- **Server** (`server/`): a Python FastAPI app. It polls the robot, follows each run room by room, keeps history in SQLite, and sends notifications.
- **Web app** (`web/`): plain HTML, CSS and JavaScript with no build step. It installs to the home screen like a native app.
- **Robot access**: through [python-roborock](https://github.com/Python-roborock/python-roborock). Rubi signs in with your Roborock account once and keeps the session locally.

## Try it without a robot

The demo uses a simulated robot and a synthetic floor plan, with no Roborock account. You need Python 3.12+ and [uv](https://docs.astral.sh/uv/).

```sh
git clone https://github.com/nissimcoh/rubi-roborock.git
cd rubi-roborock
ROBOROCK_MOCK=1 uv run --frozen uvicorn server.app:app --port 8011
```

Open <http://127.0.0.1:8011>, pick a few rooms, turn on **Clean in my order**, and start a run. The demo walks through the rooms about every 40 seconds, so you can try skipping and reordering. Demo data lives in `data-demo/`.

## Set it up at home

These steps assume a Mac that stays on. The server itself runs anywhere Python does.

**1. Sign in to Roborock (once)**

```sh
uv run --frozen python login.py
```

Enter your Roborock email and the code Roborock sends you. The session is saved to `data/session.json`, readable only by your user.

**2. Run the server**

```sh
./scripts/install-service.sh      # start at login and restart if it stops (macOS)
# or, to run it in the foreground:
./run.sh
```

The server listens on `127.0.0.1:8000` only, and keeps the Mac awake while it runs. Logs go to `data/server.log`.

**3. Reach it from your phones**

The camera and microphone need HTTPS, so expose the server privately over HTTPS. With [Tailscale](https://tailscale.com):

```sh
tailscale serve --bg --https=8443 http://127.0.0.1:8000
```

Then, on each phone, open `https://<your-mac>.<your-tailnet>.ts.net:8443` in Safari and choose **Share → Add to Home Screen**.

**4. Turn on notifications**

In Rubi, open **Care → Phone notifications**. Install ntfy on each phone, subscribe to the topic shown there, and tap **Send a test notification**.

## Configuration

| Variable | Default | Purpose |
| --- | --- | --- |
| `RUBI_PORT` | `8000` | Port used by `run.sh` |
| `RUBI_DATA` | `data/` | Folder for the session, history and settings |
| `RUBI_LANG` | `en` | Household language until one is chosen in the app |
| `RUBI_HOSTS` | | Extra host names to accept, comma-separated (`localhost`, `127.0.0.1` and `*.ts.net` are always accepted) |
| `ROBOROCK_MOCK` | off | `1` runs the simulated robot |

Everything personal stays in `data/`, which is excluded from git:

| File | Contents |
| --- | --- |
| `session.json` | Roborock session |
| `history.db` | Runs, routines, care log and last map |
| `rooms.json` | Room names |
| `notify.json` | ntfy topic |
| `settings.json` | Household language |
| `camera.json` | Pattern-pad numbering only. The camera code itself is never stored. |

## Security

- The server binds to localhost and is reached only through your private network.
- Requests for any other host name are refused, so a malicious page can't reach the server through DNS rebinding. If you reach Rubi under a name other than `localhost` or a Tailscale `*.ts.net` name, add it to `RUBI_HOSTS`.
- Changes sent from other websites are rejected (same-origin check on every write).
- The API documentation pages (`/docs`, `/openapi.json`) are turned off.
- Responses carry a strict Content Security Policy and anti-framing headers.
- The camera session requires the robot's own viewing code on every connection, and only one phone can hold it at a time. Each wrong code doubles the wait before the next try (up to 15 minutes).
- Manual-drive commands are capped in speed and expire on the robot within 350 ms, so a dropped connection stops it.

## Development

```sh
uv run --group dev pytest          # API, cleaning flow, run control, camera, i18n
node --test tests/*.test.cjs       # floor-plan hit testing
```

The Python tests drive the real FastAPI app against the simulated robot, so they need no network or account.

```
server/
  app.py          API, polling loop, run tracking, notifications
  robot.py        Roborock access, plus the simulated robot
  camera.py       WebRTC signalling, pattern unlock, voice, joystick
  maintenance.py  Part life and usage-based forecast
  i18n.py         Server-side English and Hebrew text
  texts.py        Robot and dock error descriptions
  db.py           SQLite history
web/              The installable web app (no build step)
tests/            pytest and node tests
scripts/          macOS service installer
```

## Notes and limitations

- Rubi is an independent project and isn't affiliated with or endorsed by Roborock.
- It was built and tested on a Saros 20. Other Roborock models with room cleaning may work, but haven't been tried.
- It talks to the robot through Roborock's cloud, so the robot and the server both need internet access. Roborock limits how often an account can sign in, so Rubi reconnects sparingly.
- Camera features depend on the robot's firmware and the remote-viewing setting in the Roborock app.

See [ROADMAP.md](ROADMAP.md) for what's planned next.

## Acknowledgements

Built on [python-roborock](https://github.com/Python-roborock/python-roborock), which does the hard work of speaking the robot's protocol.

## License

[MIT](LICENSE)
