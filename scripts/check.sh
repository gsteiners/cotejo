#!/usr/bin/env bash
# Every check that a clean clone can run, in Ubuntu (CI, the cloud) and in Git Bash: the tests of the backend, the language of the
# interface and the build. It goes on after a failure, says at the end what failed, and exits with 1 if anything did.
#
# The tests are `python -m unittest`, dealt out among processes: each process makes a data folder of its own (`tests/__init__.py`), and
# most of the time they only wait, as Windows takes two seconds to refuse a connection. CHECK_JOBS says how many processes.
#
# Left out, because they need what a clone does not have: LEFT_OUT, below, and `app.measure`, which reads the user's data.
set -uo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.." || exit 1

LEFT_OUT="tests.test_maxqda.TestMaxqda tests.test_dissertation.TestExample tests.test_rescan.RealTest tests.test_text_quality.RealTest"

# Whatever a test forgets to isolate finds nobody, and not the user's programs, accounts or vault.
export COTEJO_ZOTERO_URL=http://127.0.0.1:9 COTEJO_KOOFR_URL=http://127.0.0.1:9 COTEJO_DEEPL_URL=http://127.0.0.1:9
export COTEJO_OPENALEX_URL=http://127.0.0.1:9
export COTEJO_OBSIDIAN_DIR="" COTEJO_TABLET_DIR=none COTEJO_TESSERACT=none PYTHONUTF8=1
unset COTEJO_DB_PATH

logs=$(mktemp -d)
trap 'rm -rf "$logs"' EXIT
export COTEJO_DATA_DIR="$logs/data"
command -v cygpath >/dev/null && COTEJO_DATA_DIR=$(cygpath -m "$COTEJO_DATA_DIR")
failed=()

backend() {
  cd backend || return 1
  uv sync --frozen --quiet || return 1
  local jobs=${CHECK_JOBS:-$(nproc 2>/dev/null || echo 4)}
  [ "$jobs" -gt 16 ] && jobs=16
  LEFT_OUT="$LEFT_OUT" JOBS="$jobs" uv run --frozen --no-sync python - <<'PY'
import os, re, subprocess, sys, time, unittest

def every(suite):
    for t in suite:
        yield from every(t) if isinstance(t, unittest.TestSuite) else [t.id()]

out = os.environ["LEFT_OUT"].split()
found = list(dict.fromkeys(every(unittest.defaultTestLoader.discover("."))))
# A module that does not even load is a test with a strange name: the module itself is run, to show why.
found = [t.split("_FailedTest.", 1)[-1] for t in found]
if gone := [o for o in out if not any(t.startswith(o + ".") for t in found)]:
    sys.exit(f"LEFT_OUT, in scripts/check.sh, has tests that do not exist any more: {', '.join(gone)}")
tests = [t for t in found if not any(t.startswith(o + ".") for o in out)]
if not tests:
    sys.exit("No tests were found")
jobs, begun = min(int(os.environ["JOBS"]), len(tests)), time.time()
running = [(tests[n::jobs], subprocess.Popen([sys.executable, "-m", "unittest", *tests[n::jobs]], stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT), log)
           for n in range(jobs) for log in [open(os.path.join(os.environ["LOGS"], f"tests-{n}.log"), "w+b")]]
ran = bad = 0
for mine, process, log in running:
    code = process.wait()
    log.seek(0)
    text = log.read().decode("utf-8", "replace")
    count = re.search(r"^Ran (\d+) tests?", text, re.M)
    ran += int(count[1]) if count else 0
    if code or not count or int(count[1]) != len(mine):
        bad += 1
        print(text)
print(f"Ran {ran} of {len(tests)} tests in {time.time() - begun:.0f}s, in {jobs} processes; {len(found) - len(tests)} left out")
sys.exit(1 if bad else 0)
PY
}

frontend() {
  cd frontend || return 1
  [ -d node_modules ] || bun install --frozen-lockfile
}

say() { # the name of a check, how it ended and its log
  if [ "$2" -eq 0 ]; then
    printf '\n== %s: ok\n' "$1"; tail -n 3 "$3"
  else
    printf '\n== %s: FAILED\n' "$1"; tail -n 200 "$3"; failed+=("$1")
  fi
}

LOGS="$logs"
command -v cygpath >/dev/null && LOGS=$(cygpath -m "$logs")
export LOGS

(backend) >"$logs/backend.log" 2>&1 &
backend_pid=$!
if (frontend) >"$logs/install.log" 2>&1; then
  (cd frontend && bun run lang) >"$logs/lang.log" 2>&1 &
  lang_pid=$!
  (cd frontend && bun run build) >"$logs/build.log" 2>&1
  build=$?
  wait "$lang_pid"
  say "bun run lang" $? "$logs/lang.log"
  say "bun run build" "$build" "$logs/build.log"
else
  say "bun install" 1 "$logs/install.log"
fi
wait "$backend_pid"
say "backend tests" $? "$logs/backend.log"

if [ ${#failed[@]} -gt 0 ]; then
  printf '\nFailed:\n'
  printf -- '- %s\n' "${failed[@]}"
  exit 1
fi
printf '\nAll the checks passed.\n'
