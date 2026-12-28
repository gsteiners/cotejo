#!/usr/bin/env bash
# Stop hook: checks the work before Claude ends its turn. In the cloud, always, with the whole of scripts/check.sh. Here, only when the
# frontend has changes that were not committed, and only what is quick and writes nothing: the build would replace the dist/ in use.
# A failure sends Claude back to work (exit 2) three times in a row at most. After that it says so to the user and lets the turn end.
root=$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd) && cd "$root" || exit 1

# Each session counts its own tries.
session=$(sed -n 's/.*"session_id"[[:space:]]*:[[:space:]]*"\([A-Za-z0-9_-]*\)".*/\1/p' | head -n 1)
count="${TMPDIR:-/tmp}/cotejo-check-tries-${session:-none}"

quick() { # both run, so that Claude sees all the errors at once
  cd frontend || return 1
  local bad=0
  bun run lang || bad=1
  bun run tsc --noEmit -p tsconfig.json || bad=1
  return "$bad"
}

if [ "${CLAUDE_CODE_REMOTE:-}" = "true" ]; then
  what="scripts/check.sh"
  check=(bash scripts/check.sh)
else
  what="The quick check of the frontend"
  check=(quick)
  changed=$(git status --porcelain --untracked-files=all) || exit 1
  if ! grep -qE '^...?"?(.* -> "?)?frontend/.*\.(tsx?|m?js|css|html|json)"?$' <<<"$changed"; then
    rm -f "$count"
    exit 0
  fi
fi

log=$(mktemp)
trap 'rm -f "$log"' EXIT
if ("${check[@]}") >"$log" 2>&1; then
  rm -f "$count"
  exit 0
fi

tries=$(cat "$count" 2>/dev/null)
[[ $tries =~ ^[0-9]+$ ]] || tries=0
if [ "$tries" -ge 3 ]; then
  rm -f "$count"
  echo "{\"systemMessage\": \"$what is still failing after three tries\"}"
  exit 0
fi
echo $((tries + 1)) >"$count"
tail -n 60 "$log" >&2
echo "Checks failed"
exit 2
