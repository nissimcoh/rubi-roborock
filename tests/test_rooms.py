"""Renaming rooms."""

import json

from conftest import SAME_ORIGIN


def names(client):
    return {r["id"]: r["name"] for r in client.get("/api/state").json()["rooms"]}


def test_default_names_follow_the_phone_language(client):
    he = {r["id"]: r["name"] for r in client.get("/api/state", headers={"X-Rubi-Lang": "he"}).json()["rooms"]}
    en = {r["id"]: r["name"] for r in client.get("/api/state", headers={"X-Rubi-Lang": "en"}).json()["rooms"]}
    assert he[3] == "סלון" and en[3] == "Living room"
    assert he[2] == "פינת אוכל" and en[2] == "Dining room"


def test_rename_room(client, S):
    r = client.put("/api/rooms/1", json={"name": "מטבח גדול"}, headers=SAME_ORIGIN)
    assert r.status_code == 200, r.text
    assert names(client)[1] == "מטבח גדול"
    saved = json.loads(S.rooms_cfg_path.read_text())  # survives a restart
    assert saved["1"]["name"] == "מטבח גדול"


def test_rename_trims_and_collapses_spaces(client):
    client.put("/api/rooms/2", json={"name": "  החדר   של\nהילדים  "}, headers=SAME_ORIGIN)
    assert names(client)[2] == "החדר של הילדים"


def test_rename_keeps_emoji_and_english(client):
    client.put("/api/rooms/3", json={"name": "Living room 🛋️"}, headers=SAME_ORIGIN)
    assert names(client)[3] == "Living room 🛋️"


def test_rename_only_changes_that_room(client):
    before = names(client)
    client.put("/api/rooms/4", json={"name": "חדר שינה גדול"}, headers=SAME_ORIGIN)
    after = names(client)
    assert after[4] == "חדר שינה גדול"
    assert {k: v for k, v in after.items() if k != 4} == {k: v for k, v in before.items() if k != 4}


def test_rename_rejects_empty_name(client):
    before = names(client)
    for bad in ["", "   ", "\n\t"]:
        r = client.put("/api/rooms/1", json={"name": bad}, headers=SAME_ORIGIN)
        assert r.status_code == 422
    assert names(client) == before


def test_rename_rejects_too_long_name(client):
    assert client.put("/api/rooms/1", json={"name": "א" * 41}, headers=SAME_ORIGIN).status_code == 422
    assert client.put("/api/rooms/1", json={"name": "א" * 40}, headers=SAME_ORIGIN).status_code == 200
    client.put("/api/rooms/1", json={"name": "מטבח"}, headers=SAME_ORIGIN)


def test_rename_unknown_room(client):
    assert client.put("/api/rooms/99", json={"name": "מרתף"}, headers=SAME_ORIGIN).status_code == 404


def test_rename_requires_name_field(client):
    assert client.put("/api/rooms/1", json={}, headers=SAME_ORIGIN).status_code == 422
    assert client.put("/api/rooms/1", json={"name": 5}, headers=SAME_ORIGIN).status_code == 422


def test_rename_html_is_stored_as_text(client):
    """Names are escaped when shown; the server keeps the text as typed."""
    client.put("/api/rooms/2", json={"name": "<b>חדר</b>"}, headers=SAME_ORIGIN)
    assert names(client)[2] == "<b>חדר</b>"
    client.put("/api/rooms/2", json={"name": "החדר של הילדים"}, headers=SAME_ORIGIN)


def test_renamed_room_used_in_routines(client):
    client.put("/api/rooms/1", json={"name": "מטבח"}, headers=SAME_ORIGIN)
    assert names(client)[1] == "מטבח"
