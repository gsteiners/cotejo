#!/usr/bin/env bash
# Starts Cotejo on Linux, as start.ps1 does on Windows. The library is data/meu_acervo.db, or another file of data/: ./start.sh other.db
set -euo pipefail
root="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
export COTEJO_DB_PATH="$root/data/${1:-meu_acervo.db}"
PATH="$PATH:$HOME/.local/bin:$HOME/.bun/bin" # where their installers put them, which a terminal already open does not know

need() { # a program and its page
  command -v "$1" >/dev/null && return
  echo "Cotejo needs $1, which is not installed: $2 / O Cotejo precisa do $1, que não está instalado." >&2
  exit 1
}

need uv https://docs.astral.sh/uv/getting-started/installation/
if [ ! -f "$root/frontend/dist/index.html" ]; then
  need bun https://bun.sh/
  echo "Building the interface for the first time... / Montando a interface pela primeira vez..."
  (cd "$root/frontend" && bun install && bun run build)
fi

echo "Library / Acervo: $COTEJO_DB_PATH"
echo "Open http://127.0.0.1:8000/ in the browser. Ctrl+C stops it. / Abra no navegador; Ctrl+C encerra."
cd "$root/backend"
exec uv run python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
