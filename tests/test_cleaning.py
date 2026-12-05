"""Starting jobs, validation, room order, skip / later, routines, maintenance, map."""

from conftest import SAME_ORIGIN


def post(client, path, body=None):
    return client.post(path, json=body, headers=SAME_ORIGIN)


def run_state(client):
    return client.get("/api/state").json()["run"]


def test_clean_validation(idle):
    bad = [
        {"rooms": [99]},
        {"rooms": []},
        {"mode": "dance"},
        {"fan": "jet"},
        {"route": "zigzag"},
        {"water_level": 0},
        {"water_level": 31},
        {"repeat": 3},
    ]
    for body in bad:
        assert post(idle, "/api/clean", body).status_code == 422, body


def test_clean_rooms_in_order(idle, S):
    r = post(idle, "/api/clean", {"rooms": [3, 1, 4], "mode": "vacuum", "ordered": True})
    assert r.status_code == 200, r.text
    run = run_state(idle)
    assert run["rooms"] == [3, 1, 4]
    assert run["current"] == 3
    assert S.robot._mode == "vacuum"


def test_move_room_to_the_end_and_skip(idle):
    post(idle, "/api/clean", {"rooms": [1, 2, 3], "ordered": True})
    r = post(idle, "/api/run/later", {"room": 3, "on": True})
    assert r.status_code == 200 and r.json()["later"] == [3]
    r = post(idle, "/api/run/later", {"room": 3, "on": False})
    assert r.json()["later"] == []
    r = post(idle, "/api/run/skip", {"later": True})
    assert r.status_code == 200
    assert r.json()["skipped"] == 1 and r.json()["deferred"] == [1]


def test_later_only_for_rooms_in_this_run(idle):
    post(idle, "/api/clean", {"rooms": [1, 2]})
    assert post(idle, "/api/run/later", {"room": 4, "on": True}).status_code == 409


def test_skip_needs_a_running_job(idle):
    assert post(idle, "/api/run/skip", {"later": False}).status_code == 409


def test_cancel_forgets_the_plan(idle, S):
    post(idle, "/api/clean", {"rooms": [1, 2, 3]})
    post(idle, "/api/run/later", {"room": 3, "on": True})
    assert post(idle, "/api/cmd/cancel").status_code == 200
    assert not S.later_when_reached and not S.deferred and S.job is None


def test_vacuum_then_mop_is_two_phases(idle, S):
    post(idle, "/api/clean", {"rooms": [2], "mode": "vac_then_mop", "water_level": 12})
    assert S.job and S.job["phase"] == 1
    assert S.robot._mode == "vacuum"


def test_routines_crud_and_revision(idle):
    body = {"name": "אחרי ארוחת ערב", "rooms": [2, 1], "mode": "vac_and_mop", "ordered": True}
    r = post(idle, "/api/routines", body)
    assert r.status_code == 201
    rid = r.json()["id"]
    routine = next(x for x in idle.get("/api/state").json()["routines"] if x["id"] == rid)
    assert routine["rooms"] == [2, 1] and routine["ordered"] is True
    ok = idle.put(f"/api/routines/{rid}?revision=1", json={**body, "name": "ערב"}, headers=SAME_ORIGIN)
    assert ok.status_code == 200
    stale = idle.put(f"/api/routines/{rid}?revision=1", json=body, headers=SAME_ORIGIN)
    assert stale.status_code == 409  # edited on the other phone
    assert post(idle, "/api/routines", {**body, "rooms": [77]}).status_code == 422
    assert post(idle, f"/api/routines/{rid}/run?revision=2").status_code == 200
    post(idle, "/api/cmd/cancel")
    idle.get("/api/state?fresh=1")
    assert idle.delete(f"/api/routines/{rid}?revision=2", headers=SAME_ORIGIN).status_code == 200


def test_maintenance_reset(idle):
    before = {m["key"]: m for m in idle.get("/api/state").json()["maintenance"]}
    assert before["sensor"]["level"] == "overdue"
    assert post(idle, "/api/maintenance/sensor/reset").status_code == 200
    after = {m["key"]: m for m in idle.get("/api/state").json()["maintenance"]}
    assert after["sensor"]["percent"] == 100 and after["sensor"]["level"] == "ok"
    assert post(idle, "/api/maintenance/rocket/reset").status_code == 400
    assert idle.get("/api/state").json()["maintenance_history"][0]["part"] == "sensor"


def test_map(idle):
    meta = idle.get("/api/map.json").json()
    assert meta["width"] > 0 and len(meta["rooms"]) == 4
    png = idle.get(f"/api/map.png?v={meta['version']}")
    assert png.status_code == 200 and png.content[:4] == b"\x89PNG"
    assert idle.get("/api/map.png?v=1").status_code == 409


def test_notify_is_off_in_demo(idle, S):
    import asyncio
    assert asyncio.run(S.notifier.send("t", "m")) is False


def test_rubi_left_off_the_dock_goes_home(idle, S):
    """After driving, a pause or a cancelled job, Rubi must not sit there until the battery dies."""
    S.robot._state = "idle"
    S.status["ts"] = 0
    idle.get("/api/state?fresh=1")
    assert S.away_since is not None
    S.away_since -= 11 * 60
    S.status["ts"] = 0
    idle.get("/api/state?fresh=1")
    assert S.robot._state == "returning_home"
    S.status["ts"] = 0
    idle.get("/api/state?fresh=1")  # heading home: the timer is cleared
    assert S.away_since is None


def test_idle_on_the_dock_is_left_alone(idle, S):
    assert S.status["charging"] and S.away_since is None


def test_a_room_listed_twice_is_sent_once(idle, S):
    r = post(idle, "/api/clean", {"rooms": [2, 1, 2], "mode": "vacuum", "ordered": True})
    assert r.status_code == 200, r.text
    assert run_state(idle)["rooms"] == [2, 1]
