#!/bin/zsh
set -eu
cd "${0:A:h}"
export PATH="$HOME/.local/bin:/opt/homebrew/bin:/usr/local/bin:$PATH"
exec /usr/bin/caffeinate -ims uv run --frozen uvicorn server.app:app --host "${RUBI_HOST:-127.0.0.1}" --port "${RUBI_PORT:-8000}"
