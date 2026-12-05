"""One-time login to Roborock. Saves the session to data/session.json.

Run:  uv run login.py
"""

import asyncio
import json
import os
from contextlib import suppress
from pathlib import Path

from roborock.web_api import RoborockApiClient

DATA = Path(__file__).resolve().parent / "data"


async def main() -> None:
    DATA.mkdir(mode=0o700, exist_ok=True)
    email = input("Roborock email: ").strip()
    api = RoborockApiClient(username=email)
    await api.request_code()
    code = input("Code from email: ").strip()
    user_data = await api.code_login(code)

    base_url = None
    with suppress(Exception):
        base_url = await api.base_url

    session = {"username": email, "base_url": base_url, "user_data": user_data.as_dict()}
    path = DATA / "session.json"
    # Created readable only by this user from the start: the session gives full access to the robot.
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        json.dump(session, f, indent=2)
    path.chmod(0o600)  # an older session file may have been created with wider permissions
    print(f"Saved session to {path}. You can now run the server.")


if __name__ == "__main__":
    asyncio.run(main())
