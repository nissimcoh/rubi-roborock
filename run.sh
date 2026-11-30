#!/bin/zsh
# Starts Rubi. Listens on localhost only: phones reach it through `tailscale serve`.
# caffeinate keeps the Mac awake while the server runs.
cd "${0:A:h}"
exec /usr/bin/caffeinate -ims "$HOME/.local/bin/uv" run --frozen \
  uvicorn server.app:app --host 127.0.0.1 --port "${RUBI_PORT:-8000}"
