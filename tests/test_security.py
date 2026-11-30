"""Requests from other websites, headers and caching."""

from conftest import SAME_ORIGIN


def test_cross_origin_writes_are_blocked(client):
    evil = {"Origin": "https://evil.example"}
    assert client.post("/api/cmd/locate", headers=evil).status_code == 403
    assert client.put("/api/rooms/1", json={"name": "x"}, headers=evil).status_code == 403
    assert client.post("/api/clean", json={}, headers=evil).status_code == 403


def test_same_origin_and_no_origin_writes_pass(client):
    assert client.post("/api/cmd/locate", headers=SAME_ORIGIN).status_code == 200
    assert client.post("/api/cmd/locate").status_code == 200  # curl / scripts on the Mac


def test_reads_are_not_blocked(client):
    assert client.get("/api/state", headers={"Origin": "https://evil.example"}).status_code == 200


def test_security_headers(client):
    h = client.get("/").headers
    assert h["x-frame-options"] == "DENY"
    assert h["x-content-type-options"] == "nosniff"
    assert "frame-ancestors 'none'" in h["content-security-policy"]
    assert h["cache-control"] == "no-cache"


def test_versioned_assets_are_cached(client):
    assert "immutable" in client.get("/app.js?v=1").headers["cache-control"]


def test_gzip(client):
    r = client.get("/app.js", headers={"Accept-Encoding": "gzip"})
    assert r.headers.get("content-encoding") == "gzip"


def test_unknown_command(client):
    assert client.post("/api/cmd/selfdestruct", headers=SAME_ORIGIN).status_code == 404


def test_camera_socket_rejects_other_sites(client):
    import pytest
    from starlette.websockets import WebSocketDisconnect
    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect("/api/camera", headers={"origin": "https://evil.example"}) as ws:
            ws.receive_text()
