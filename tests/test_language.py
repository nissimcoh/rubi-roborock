"""English / Hebrew: each phone picks its language; notifications use the household language."""

import asyncio
import json
from unittest.mock import AsyncMock, patch

from conftest import SAME_ORIGIN

from server import i18n
from server.texts import problem_code


def test_errors_come_back_in_the_phone_language(idle):
    body = {"rooms": [999]}
    en = idle.post("/api/clean", json=body, headers={**SAME_ORIGIN, "X-Rubi-Lang": "en"})
    he = idle.post("/api/clean", json=body, headers={**SAME_ORIGIN, "X-Rubi-Lang": "he"})
    assert en.status_code == he.status_code == 422
    assert en.json()["detail"] == "Choose rooms from the current map"
    assert he.json()["detail"] == "בחרו חדרים מהמפה הנוכחית"


def test_accept_language_is_a_fallback(idle):
    r = idle.post("/api/clean", json={"rooms": [999]}, headers={**SAME_ORIGIN, "Accept-Language": "he-IL,he;q=0.9"})
    assert r.json()["detail"] == "בחרו חדרים מהמפה הנוכחית"


def test_problem_is_described_per_phone(idle, S):
    S.status["error"] = "main_brush_jammed"
    S.status["problem"] = problem_code(S.status)
    try:
        en = idle.get("/api/state", headers={"X-Rubi-Lang": "en"}).json()["status"]["problem"]
        he = idle.get("/api/state", headers={"X-Rubi-Lang": "he"}).json()["status"]["problem"]
        assert en == "The main brush is jammed, probably hair or string"
        assert he == "המברשת הראשית נתקעה. כנראה שיער או חוט"
    finally:
        S.status["error"], S.status["problem"] = "none", None


def test_maintenance_labels_are_translated(idle):
    en = {m["key"]: m["label"] for m in idle.get("/api/state", headers={"X-Rubi-Lang": "en"}).json()["maintenance"]}
    he = {m["key"]: m["label"] for m in idle.get("/api/state", headers={"X-Rubi-Lang": "he"}).json()["maintenance"]}
    assert en["filter"] == "Filter" and he["filter"] == "מסנן"


def test_household_language_is_saved_and_validated(client, S):
    before = i18n.household()
    try:
        assert client.put("/api/language", json={"lang": "fr"}, headers=SAME_ORIGIN).status_code == 422
        assert client.put("/api/language", json={"lang": "he"}, headers=SAME_ORIGIN).status_code == 200
        assert client.get("/api/state").json()["lang"] == "he"
        assert json.loads((S.data_dir / "settings.json").read_text())["lang"] == "he"
    finally:
        i18n.set_household(before)


def test_notifications_use_the_household_language_not_the_request(S):
    before = i18n.household()
    i18n.set_household("he")
    S.last_problem = None
    S.status.update(error="wheels_jammed", dock_error="ok", dust_bag="okay", water_shortage=False)
    S.status["problem"] = problem_code(S.status)
    try:
        with patch.object(S.notifier, "send", AsyncMock(return_value=True)) as send, i18n.using("en"):
            asyncio.run(S.check_problems())
        title, body = send.await_args.args
        assert (title, body) == ("Rubi צריך עזרה", "גלגל נתקע")
    finally:
        i18n.set_household(before)
        S.status.update(error="none", problem=None)
        S.last_problem = None


def test_camera_errors_follow_the_socket_language(client):
    for lang, text in (("he", "המצלמה אינה זמינה בחיבור הנוכחי"), ("en", "The camera isn't available on this connection")):
        with client.websocket_connect(f"/api/camera?lang={lang}", headers={"Origin": "https://testserver"}) as ws:
            assert ws.receive_json() == {"type": "error", "message": text}
