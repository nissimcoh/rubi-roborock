"""Phone notifications through ntfy.sh (free app for iPhone/Android).

Both phones install the "ntfy" app and subscribe to the same secret topic.
The topic is generated on first run and stored in data/notify.json.
"""

from __future__ import annotations

import json
import logging
import os
import secrets
import time
from pathlib import Path

import aiohttp

log = logging.getLogger("rubi.notify")


class Notifier:
    def __init__(self, data_dir: Path, *, demo: bool = False) -> None:
        self.path = data_dir / "notify.json"
        cfg = json.loads(self.path.read_text()) if self.path.exists() else {}
        self.demo = demo
        self.cfg = cfg
        if "topic" not in cfg:
            # The topic is the only thing protecting the notifications: anyone who knows it can read them.
            self.cfg = {"server": "https://ntfy.sh", "topic": f"rubi-{secrets.token_urlsafe(12)}", "enabled": True}
            self.save()
        self._last_sent: dict[str, float] = dict(cfg.get("last_sent", {}))

    @property
    def topic(self) -> str:
        return self.cfg["topic"]

    @property
    def server(self) -> str:
        return self.cfg.get("server", "https://ntfy.sh")

    async def send(self, title: str, message: str, *, key: str | None = None, cooldown: float = 0,
                   priority: int = 3, tags: list[str] | None = None) -> bool:
        """Send a push. `key` + `cooldown` (seconds) prevent repeating the same alert."""
        if self.demo or not self.cfg.get("enabled", True):
            return False
        now = time.time()
        if key and cooldown and now - self._last_sent.get(key, 0) < cooldown:
            return False
        body = {"topic": self.topic, "title": title, "message": message, "priority": priority,
                "tags": tags or []}
        try:
            async with (aiohttp.ClientSession() as s,
                        s.post(self.server, json=body, timeout=aiohttp.ClientTimeout(total=10)) as r):
                ok = r.status < 300
        except Exception:
            log.exception("notification failed")
            return False
        if ok and key:
            self._last_sent[key] = now
            self.cfg["last_sent"] = self._last_sent
            self.save()
        log.info("notify %s: %s (%s)", "sent" if ok else "FAILED", title, message)
        return ok

    def save(self) -> None:
        """Write atomically and readable only by this user (the file holds the private topic)."""
        tmp = self.path.with_suffix(".tmp")
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w") as f:
            json.dump(self.cfg, f, indent=2)
        tmp.replace(self.path)

    def forget(self, key: str) -> None:
        if self._last_sent.pop(key, None) is not None:
            self.cfg["last_sent"] = self._last_sent
            self.save()
