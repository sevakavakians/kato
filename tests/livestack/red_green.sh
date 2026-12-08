#!/bin/bash
# Prove a live test measures a bug: it must FAIL on the unfixed build (red) and
# PASS on the fix (green), on the same isolated stack.
#
#   tests/livestack/red_green.sh [--base SPEC] [--fix SPEC] [--bug ID] NODEID...
#
#   --base SPEC  the unfixed build: base=GIT_REF (default: base=<merge-base of
#                HEAD and main>), or a local image such as
#                ghcr.io/sevakavakians/kato:8.1.0
#   --fix SPEC   the fixed build: wt (default, the working tree) or
#                base=GIT_REF, to prove a committed fix on its own
#   --bug ID     label for the evidence directory (default: "run")
#   NODEID       pytest node ids or files under tests/tests/live/
#
# Red verdict: at least one test ran, no errors, no skips, at least one failure,
# and every failure message carries "[BUG-" (raised by expect_fixed), so the
# test failed because of the bug and not because of its own setup.
# Green verdict: at least one test ran, no failures, errors or skips.
#
# Each phase first runs the harness self-check. Evidence (junit XML, KATO logs,
# image ids) goes to logs/test-runs/livetest/<timestamp>-<bug>/.
# The deployment stack is fingerprinted before and checked after.

set -uo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$ROOT"
STACK_SH="$ROOT/tests/livestack/stack.sh"
SELFCHECK="tests/tests/live/test_00_harness_selfcheck.py"

BASE=""
FIX="wt"
BUG="run"
NODES=()
while [ $# -gt 0 ]; do
  case "$1" in
    --base) BASE="$2"; shift 2 ;;
    --fix) FIX="$2"; shift 2 ;;
    --bug) BUG="$2"; shift 2 ;;
    -h|--help) sed -n '2,20p' "$0"; exit 0 ;;
    *) NODES+=("$1"); shift ;;
  esac
done
[ ${#NODES[@]} -gt 0 ] || { echo "red_green.sh: give at least one test" >&2; exit 2; }
if [ -z "$BASE" ]; then
  BASE="base=$(git merge-base HEAD main)"
fi

# shellcheck disable=SC1091
source venv/bin/activate
export PYTHONPATH="${ROOT}:${ROOT}/tests${PYTHONPATH:+:$PYTHONPATH}"

TS=$(date -u +%Y%m%dT%H%M%SZ)
EVID="$ROOT/logs/test-runs/livetest/${TS}-${BUG}"
mkdir -p "$EVID"
SNAP="$EVID/deployment-before.txt"
"$STACK_SH" snapshot-deployment > "$SNAP"

finish() {
  local rc=$?
  "$STACK_SH" heal >/dev/null 2>&1 || true
  if ! "$STACK_SH" assert-deployment-untouched "$SNAP"; then
    echo "red_green.sh: THE DEPLOYMENT STACK CHANGED" >&2
    rc=97
  fi
  echo "red_green.sh: evidence in $EVID" >&2
  exit "$rc"
}
trap finish EXIT

stack_running() {
  "$STACK_SH" verify >/dev/null 2>&1
}

image_id() {
  docker inspect -f '{{.Image}}' kato-livetest-kato
}

run_phase() {
  local phase="$1" spec="$2"
  echo "=== $phase: $spec ===" >&2
  if stack_running; then
    "$STACK_SH" swap-image "$spec" || return 10
  else
    "$STACK_SH" up --image "$spec" --fresh || return 10
  fi
  eval "$("$STACK_SH" env)"
  python3 tests/livestack/guard.py check-targets || return 11
  docker inspect -f '{{.Config.Image}} {{index .Config.Labels "kato.livetest.source"}} {{.Image}}' \
    kato-livetest-kato > "$EVID/$phase-image.txt"
  python -m pytest -p no:cacheprovider -p no:xdist -q "$SELFCHECK" \
    --junitxml="$EVID/$phase-selfcheck.xml" > "$EVID/$phase-selfcheck.log" 2>&1 \
    || { echo "$phase: harness self-check failed; see $EVID/$phase-selfcheck.log" >&2; return 12; }
  local mark
  mark=$(date -u +%Y-%m-%dT%H:%M:%SZ)
  python -m pytest -p no:cacheprovider -p no:xdist -rA "${NODES[@]}" \
    --junitxml="$EVID/$phase.xml" > "$EVID/$phase.log" 2>&1
  docker logs --since "$mark" kato-livetest-kato > "$EVID/$phase-kato.log" 2>&1
  return 0
}

verdict() {
  python3 - "$1" "$2" <<'EOF'
import sys
import xml.etree.ElementTree as ET

phase, path = sys.argv[1], sys.argv[2]
root = ET.parse(path).getroot()
suites = [root] if root.tag == "testsuite" else list(root)
tests = sum(int(s.get("tests", 0)) for s in suites)
failures = sum(int(s.get("failures", 0)) for s in suites)
errors = sum(int(s.get("errors", 0)) for s in suites)
skipped = sum(int(s.get("skipped", 0)) for s in suites)
messages = [(f.get("message") or "") + (f.text or "") for f in root.iter("failure")]
print(f"{phase}: tests={tests} failures={failures} errors={errors} skipped={skipped}")
problems = []
if tests == 0:
    problems.append("no test ran")
if errors:
    problems.append(f"{errors} error(s): the test's own setup broke")
if skipped:
    problems.append(f"{skipped} skip(s)")
if phase == "red":
    if failures == 0:
        problems.append("nothing failed on the unfixed build: the test does not measure the bug")
    untagged = [m for m in messages if "[BUG-" not in m]
    if untagged:
        problems.append(f"{len(untagged)} failure(s) without a [BUG-] tag: they may not be the bug")
else:
    if failures:
        problems.append(f"{failures} failure(s) on the fix")
for p in problems:
    print(f"  {phase} verdict: {p}")
sys.exit(1 if problems else 0)
EOF
}

run_phase red "$BASE" || { echo "red phase could not run" >&2; exit 1; }
RED_ID=$(image_id)
verdict red "$EVID/red.xml"; RED_OK=$?

run_phase green "$FIX" || { echo "green phase could not run" >&2; exit 1; }
GREEN_ID=$(image_id)
if [ "$RED_ID" = "$GREEN_ID" ]; then
  echo "red_green.sh: base and fix built the same image; nothing was fixed" >&2
  exit 1
fi
verdict green "$EVID/green.xml"; GREEN_OK=$?

if [ "$RED_OK" = 0 ] && [ "$GREEN_OK" = 0 ]; then
  echo "RED->GREEN: proven ($BUG)"
  exit 0
fi
echo "RED->GREEN: NOT proven ($BUG)"
exit 1
