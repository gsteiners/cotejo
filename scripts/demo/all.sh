#!/usr/bin/env bash
# Makes the demonstration and opens it in a browser, to see that it works: `bash scripts/demo/all.sh <folder that is not there yet>`. It is what GitHub runs.
set -euo pipefail
cd "$(dirname "$0")/../.."
to="$PWD/$1"
(cd frontend && bun install --frozen-lockfile && bun run build && bun run demo)
(cd backend && uv run --frozen python ../scripts/demo/publish.py "$to")
(cd frontend && bun prove/demo.ts "$to")
