"""One-time login to Roborock. Saves the session to data/session.json.

Run:  uv run login.py
"""

import asyncio
import json
from pathlib import Path

from roborock.web_api import RoborockApiClient

DATA = Path(__file__).resolve().parent / "data"


async def main() -> None:
    DATA.mkdir(exist_ok=True)
    email = input("Roborock email: ").strip()
    api = RoborockApiClient(username=email)
    await api.request_code()
    code = input("Code from email: ").strip()
    user_data = await api.code_login(code)

    base_url = None
    try:
        base_url = await api.base_url
    except Exception:
        pass

    session = {"username": email, "base_url": base_url, "user_data": user_data.as_dict()}
    path = DATA / "session.json"
    path.write_text(json.dumps(session, indent=2))
    path.chmod(0o600)
    print(f"Saved session to {path}. You can now run the server.")


if __name__ == "__main__":
    asyncio.run(main())
