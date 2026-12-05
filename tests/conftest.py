"""Run the whole app against the built-in mock robot, with a throwaway data folder."""

import os
import sys
import tempfile
import time
from pathlib import Path

import pytest

os.environ["ROBOROCK_MOCK"] = "1"
os.environ["MOCK_STATE"] = "charging_complete"
os.environ["RUBI_DATA"] = tempfile.mkdtemp(prefix="rubi-test-")
os.environ["RUBI_HOSTS"] = "testserver"  # the host name TestClient sends
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fastapi.testclient import TestClient  # noqa: E402

from server import app as app_module  # noqa: E402

SAME_ORIGIN = {"Origin": "http://testserver"}


@pytest.fixture(scope="session")
def client():
    with TestClient(app_module.app) as c:
        deadline = time.time() + 15
        while time.time() < deadline:
            r = c.get("/api/state")
            if r.status_code == 200 and r.json()["rooms"]:
                break
            time.sleep(0.2)
        else:
            pytest.fail("mock robot never came online")
        yield c


@pytest.fixture
def S():
    return app_module.S


@pytest.fixture
def idle(client, S):
    """Put the mock robot back on the dock with no job in progress."""
    S.robot._state, S.robot._run = "charging_complete", []
    S.job, S.pending_rooms, S.job_rooms = None, [], []
    S.deferred, S.deferred_ready, S.current_room = [], False, None
    S.later_when_reached.clear()
    S.status["ts"] = 0  # force a real status read
    client.get("/api/state?fresh=1")
    return client
