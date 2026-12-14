#!/bin/bash
# KATO test runner. Tests run in local Python against running KATO services.
#
# By default this touches NO containers: it runs pytest against whatever the
# environment points at (the shared fixtures default to localhost:8000). It
# never flushes Redis.
#
# --stack up     build KATO from the working tree, start the isolated live-test
#                stack (compose project kato-livetest, ports 18000/18123/16379/
#                16333), run the tests against it, tear it down afterwards.
# --stack reuse  run against an already-running live-test stack.
#
# The deployment stack (compose project `deployment`, KATO on :8000) is never
# started, stopped, flushed or modified; a read-only fingerprint of it is taken
# before the run and compared afterwards, and any change fails the run (exit 97).

set -uo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$ROOT"
STACK_SH="$ROOT/tests/livestack/stack.sh"

RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
NC='\033[0m'

STACK=none
IMAGE=wt
KEEP=0
WORKERS=4
PYTEST_ARGS=()

usage() {
  cat <<'EOF'
Usage: ./run_tests.sh [OPTIONS] [PYTEST ARGS...]

Options:
  --stack MODE     none (default): touch no containers.
                   up: build the working tree and start the isolated live-test stack.
                   reuse: use an already-running live-test stack.
  --image SPEC     with --stack up: wt (default), base[=GIT_REF], or a local image.
  --workers N      with --stack up: uvicorn workers (default 4).
  --keep           with --stack up: leave the stack running afterwards.
  --no-start, --no-stop
                   accepted for compatibility; they are now the default.
  -h, --help       show this help.

Everything else is passed to pytest unchanged (paths, -k, -x, -v, node ids...).
With no test path, tests/tests/ is run.

Examples:
  ./run_tests.sh --no-start --no-stop                       # whole suite, current target
  ./run_tests.sh tests/tests/unit/ tests/tests/api/ -x      # several paths
  ./run_tests.sh --stack up tests/tests/live/               # live tests on the isolated stack
EOF
}

while [ $# -gt 0 ]; do
  case "$1" in
    --stack) STACK="${2:-}"; shift 2 ;;
    --image) IMAGE="${2:-}"; shift 2 ;;
    --workers) WORKERS="${2:-}"; shift 2 ;;
    --keep) KEEP=1; shift ;;
    --no-start|--no-stop) shift ;;
    -h|--help) usage; exit 0 ;;
    --) shift; while [ $# -gt 0 ]; do PYTEST_ARGS+=("$1"); shift; done ;;
    *) PYTEST_ARGS+=("$1"); shift ;;
  esac
done

case "$STACK" in
  none|up|reuse) ;;
  *) echo -e "${RED}--stack must be none, up or reuse${NC}" >&2; exit 2 ;;
esac

if [ ! -d venv ]; then
  # The venv is temporary (`make clean-venv` removes it), so this path must work
  # on every run after a cleanup. It must be Python 3.10: requirements.lock is
  # compiled for it, as are the image and CI, and newer interpreters cannot
  # install some of its pins.
  if ! command -v python3.10 >/dev/null 2>&1; then
    echo -e "${RED}python3.10 not found. The test venv must be Python 3.10 to match requirements.lock; install it and rerun.${NC}" >&2
    exit 2
  fi
  echo -e "${YELLOW}Virtual environment not found. Creating it with python3.10...${NC}"
  python3.10 -m venv venv || exit 2
  # shellcheck disable=SC1091
  source venv/bin/activate
  pip install -q --upgrade pip || exit 2
  pip install -q -r requirements.lock -r tests/requirements.txt || exit 2
else
  # shellcheck disable=SC1091
  source venv/bin/activate
  if ! python -c 'import sys; sys.exit(sys.version_info[:2] != (3, 10))'; then
    echo -e "${YELLOW}Warning: venv/ is $(python -V 2>/dev/null), not Python 3.10; run 'make clean-venv' to rebuild it.${NC}" >&2
  fi
fi

SNAP="$(mktemp -t kato-deploy-snap.XXXXXX)"
"$STACK_SH" snapshot-deployment > "$SNAP"
PYTEST_RC=""

on_exit() {
  local rc=${PYTEST_RC:-$?}
  if [ "$STACK" != none ]; then
    "$STACK_SH" heal >/dev/null 2>&1 || true
  fi
  if [ "$STACK" = up ] && [ "$KEEP" = 0 ]; then
    echo -e "${GREEN}Tearing down the live-test stack...${NC}"
    "$STACK_SH" down >/dev/null 2>&1 || echo -e "${YELLOW}Warning: live-test stack teardown failed${NC}"
  fi
  if ! "$STACK_SH" assert-deployment-untouched "$SNAP"; then
    echo -e "${RED}The deployment stack changed during this run.${NC}" >&2
    rc=97
  fi
  rm -f "$SNAP"
  exit "$rc"
}
trap on_exit EXIT
trap 'exit 130' INT TERM

case "$STACK" in
  up)
    echo -e "${GREEN}Starting the isolated live-test stack (image: $IMAGE, workers: $WORKERS)...${NC}"
    "$STACK_SH" up --image "$IMAGE" --workers "$WORKERS" --fresh || exit 1
    eval "$("$STACK_SH" env)"
    ;;
  reuse)
    "$STACK_SH" verify || exit 1
    eval "$("$STACK_SH" env)"
    ;;
  none)
    # Surface the target's worker count so single-worker-only tests can skip.
    # Read it from the live-test KATO if that is the target, otherwise from the
    # deployment's KATO container (read-only), otherwise default to 1.
    if [ -z "${KATO_WORKERS:-}" ]; then
      detected=$(docker inspect kato --format '{{range .Config.Env}}{{println .}}{{end}}' 2>/dev/null | grep '^KATO_WORKERS=' | cut -d= -f2)
      export KATO_WORKERS=${detected:-1}
    fi
    ;;
esac

if [ "$STACK" != none ]; then
  python3 tests/livestack/guard.py check-targets || exit 1
fi
echo -e "${GREEN}KATO_WORKERS=${KATO_WORKERS:-1}${NC}"

have_path=0
for a in ${PYTEST_ARGS[@]+"${PYTEST_ARGS[@]}"}; do
  [ -e "${a%%::*}" ] && have_path=1
done
[ "$have_path" = 1 ] || PYTEST_ARGS+=("tests/tests/")

export KATO_TEST_MODE=local
export KATO_CLUSTER_MODE=false
export PYTHONPATH="${ROOT}:${ROOT}/tests${PYTHONPATH:+:$PYTHONPATH}"

echo
echo -e "${GREEN}Running: pytest ${PYTEST_ARGS[*]}${NC}"
echo "========================================="
python -m pytest --tb=short --color=yes ${PYTEST_ARGS[@]+"${PYTEST_ARGS[@]}"}
PYTEST_RC=$?

echo
echo "========================================="
if [ "$PYTEST_RC" -eq 0 ]; then
  echo -e "${GREEN}✓ Tests passed!${NC}"
else
  echo -e "${RED}✗ Tests failed!${NC}"
fi
echo "========================================="
