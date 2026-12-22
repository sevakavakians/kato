#!/bin/bash
# Controller for the isolated live-test stack (compose project kato-livetest).
#
#   stack.sh up [--image SPEC] [--workers N] [--fresh]
#   stack.sh down
#   stack.sh verify
#   stack.sh env                     # print the env contract as export lines
#   stack.sh heal                    # undo every fault (grants, Redis config/ACL, paused/stopped)
#   stack.sh swap-image SPEC         # recreate only KATO on another image, keep the stores
#   stack.sh variant NAME KEY=VAL..  # extra KATO container with env overrides; prints its port
#                                    # (an argument --volume=SRC:DST bind-mounts a host file)
#   stack.sh variant-rm NAME
#   stack.sh build SPEC              # build an image; prints its tag
#   stack.sh snapshot-deployment     # read-only fingerprint of the deployment stack
#   stack.sh assert-deployment-untouched FILE
#   stack.sh logs [SERVICE]
#
# SPEC is one of:
#   wt              the working tree (tag kato-livetest:wt)
#   base[=REF]      a git ref via `git archive` (tag kato-livetest:ref-<sha12>; REF defaults to HEAD)
#   IMAGE           an existing local image, e.g. ghcr.io/sevakavakians/kato:8.1.0
#
# Safety: every compose call passes -p kato-livetest and this directory's env
# file; the rendered config is linted by guard.py before any change; every
# container this script touches must carry the kato-livetest compose label.
# Nothing here ever addresses the deployment's containers, volumes or ports.

set -uo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
HERE="$ROOT/tests/livestack"
LT=kato-livetest
LT_CONTAINERS="kato-livetest-kato kato-livetest-clickhouse kato-livetest-redis kato-livetest-qdrant"
LT_PORTS="18000 18123 19000 16379 16333 16334"
CH_ADMIN_PASSWORD=livetest-admin
REDIS_ADMIN_PASSWORD=livetest-admin

unset COMPOSE_PROJECT_NAME COMPOSE_FILE COMPOSE_PROFILES COMPOSE_ENV_FILES

die() { echo "stack.sh: $*" >&2; exit 1; }
note() { echo "stack.sh: $*" >&2; }

dc() {
  docker compose --project-name "$LT" --project-directory "$ROOT" \
    --env-file "$HERE/livetest.env" -f "$ROOT/docker-compose.test.yml" "$@"
}

project_of() {
  docker inspect -f '{{index .Config.Labels "com.docker.compose.project"}}' "$1" 2>/dev/null || true
}

is_livetest_container() {
  local labels
  labels=$(docker inspect -f '{{index .Config.Labels "com.kato.livetest"}} {{index .Config.Labels "com.docker.compose.project"}}' "$1" 2>/dev/null) || return 1
  case "$labels" in
    "true $LT"|"true ") return 0 ;;
    *) return 1 ;;
  esac
}

require_livetest_container() {
  case "$1" in
    kato|kato-redis|kato-clickhouse|kato-qdrant|kato-dashboard) die "refusing to touch deployment container $1" ;;
  esac
  is_livetest_container "$1" || die "container $1 is not labelled as a kato-livetest container"
}

preflight() {
  local c p
  for c in $LT_CONTAINERS; do
    p=$(project_of "$c")
    [ -z "$p" ] || [ "$p" = "$LT" ] || die "$c exists but belongs to compose project '$p'"
  done
  dc config --format json | python3 "$HERE/guard.py" lint-compose || die "compose lint failed"
}

check_ports_free() {
  local port owner
  for port in $LT_PORTS; do
    owner=$(docker ps --format '{{.Names}} {{.Ports}}' | grep -E "127\.0\.0\.1:${port}->" | awk '{print $1}' | head -1)
    if [ -n "$owner" ]; then
      case " $LT_CONTAINERS " in
        *" $owner "*) ;;
        *) die "host port $port is held by container $owner" ;;
      esac
    elif lsof -nP -iTCP:"$port" -sTCP:LISTEN >/dev/null 2>&1; then
      # A non-docker listener, or docker's own proxy for one of our containers.
      if ! docker ps --format '{{.Names}} {{.Ports}}' | grep -E "^kato-livetest-" | grep -q ":${port}->"; then
        die "host port $port is already in use"
      fi
    fi
  done
}

tree_fingerprint() {
  (cd "$ROOT" && { git rev-parse HEAD; git diff HEAD -- kato requirements.lock Dockerfile; \
    git ls-files --others --exclude-standard -- kato | xargs cat 2>/dev/null; } | shasum | cut -c1-12)
}

build_image() {
  local spec="$1" ref sha tag
  case "$spec" in
    wt)
      note "building kato-livetest:wt from the working tree"
      docker build -q -t kato-livetest:wt \
        --label com.kato.livetest=true \
        --label kato.livetest.source=wt \
        --label kato.livetest.tree="$(tree_fingerprint)" \
        --build-arg GIT_COMMIT="$(cd "$ROOT" && git rev-parse HEAD)" \
        "$ROOT" >&2 || die "build of the working tree failed"
      echo kato-livetest:wt
      ;;
    base|base=*)
      ref="${spec#base}"; ref="${ref#=}"; ref="${ref:-HEAD}"
      sha=$(cd "$ROOT" && git rev-parse --verify "$ref^{commit}") || die "unknown git ref $ref"
      tag="kato-livetest:ref-${sha:0:12}"
      if docker image inspect "$tag" >/dev/null 2>&1; then
        note "reusing $tag ($ref)"
      else
        note "building $tag from $ref ($sha)"
        (cd "$ROOT" && git archive --format=tar "$sha") | \
          docker build -q -t "$tag" \
            --label com.kato.livetest=true \
            --label kato.livetest.source="ref:$sha" \
            --build-arg GIT_COMMIT="$sha" - >&2 || die "build of $ref failed"
      fi
      echo "$tag"
      ;;
    *)
      docker image inspect "$spec" >/dev/null 2>&1 || die "image $spec is not present locally"
      echo "$spec"
      ;;
  esac
}

kato_env_value() {
  docker inspect kato-livetest-kato --format '{{range .Config.Env}}{{println .}}{{end}}' 2>/dev/null \
    | grep "^$1=" | head -1 | cut -d= -f2-
}

verify() {
  local problems=0 c img workers started
  for c in $LT_CONTAINERS; do
    if ! is_livetest_container "$c"; then
      note "verify: $c is missing or not a livetest container"; problems=1; continue
    fi
    [ "$(docker inspect -f '{{.State.Running}} {{.State.Paused}}' "$c")" = "true false" ] \
      || { note "verify: $c is not running (or is paused)"; problems=1; }
  done
  [ "$problems" = 0 ] || return 1
  docker network inspect kato-livetest-net -f '{{range .IPAM.Config}}{{.Subnet}}{{end}}' | grep -q '^172\.28\.' \
    && { note "verify: kato-livetest-net uses the deployment subnet"; return 1; }
  workers=$(kato_env_value KATO_WORKERS); workers=${workers:-4}
  started=$(docker logs kato-livetest-kato 2>&1 | grep -c "Application startup complete")
  if [ "$started" -lt "$workers" ]; then
    # The startup lines rotate out of the json-file log (5 x 20 MB) after a
    # long run. Then count the uvicorn worker processes, and require Docker's
    # healthcheck to pass, so a stack that never started still fails.
    local running health
    running=$(docker top kato-livetest-kato -o pid,args | grep -c "multiprocessing.spawn import spawn_main")
    health=$(docker inspect -f '{{.State.Health.Status}}' kato-livetest-kato)
    if [ "$running" -ne "$workers" ] || [ "$health" != "healthy" ]; then
      note "verify: $started of $workers workers report startup complete ($running worker processes, $health)"; return 1
    fi
  fi
  if docker logs kato-livetest-kato 2>&1 | grep -q "SYSTEM FLUSH ASYNC INSERT QUEUE was refused"; then
    note "verify: KATO latched the degraded flush mode; kato_app is missing SYSTEM FLUSH"; return 1
  fi
  img=$(docker inspect -f '{{.Config.Image}}' kato-livetest-kato)
  note "verify: ok (image $img, $workers workers)"
}

wait_healthy() {
  local c="$1" i
  for i in $(seq 1 120); do
    [ "$(docker inspect -f '{{if .State.Health}}{{.State.Health.Status}}{{end}}' "$c" 2>/dev/null)" = healthy ] && return 0
    sleep 1
  done
  return 1
}

up() {
  local spec=wt workers=4 fresh=0 img
  while [ $# -gt 0 ]; do
    case "$1" in
      --image) spec="$2"; shift 2 ;;
      --workers) workers="$2"; shift 2 ;;
      --fresh) fresh=1; shift ;;
      *) die "up: unknown option $1" ;;
    esac
  done
  preflight
  [ "$fresh" = 1 ] && dc down -v --timeout 10 >&2
  check_ports_free
  img=$(build_image "$spec") || exit 1
  KATO_LIVETEST_IMAGE="$img" KATO_LIVETEST_WORKERS="$workers" \
    dc up -d --wait --wait-timeout 300 >&2 || {
      dc logs --tail 100 >&2; die "stack failed to become healthy"; }
  wait_healthy kato-livetest-kato || die "KATO never became healthy"
  sleep 2
  verify
}

swap_image() {
  local img workers
  preflight
  workers=$(kato_env_value KATO_WORKERS); workers=${workers:-4}
  img=$(build_image "$1") || exit 1
  KATO_LIVETEST_IMAGE="$img" KATO_LIVETEST_WORKERS="$workers" \
    dc up -d --no-deps --force-recreate --wait --wait-timeout 180 kato >&2 || die "swap to $img failed"
  sleep 2
  verify
}

down() {
  local v
  preflight
  for v in $(docker ps -aq --filter label=com.kato.livetest.variant); do
    docker rm -f "$v" >/dev/null
  done
  dc down -v --timeout 10 >&2
}

variant() {
  local name="$1" port img net_env args c
  shift
  case "$name" in *[!a-z0-9-]*|"") die "variant name must be [a-z0-9-]" ;; esac
  c="kato-livetest-var-$name"
  require_livetest_container kato-livetest-kato
  docker rm -f "$c" >/dev/null 2>&1 || true
  port=18001
  while docker ps --format '{{.Ports}}' | grep -q "127.0.0.1:${port}->" || lsof -nP -iTCP:"$port" -sTCP:LISTEN >/dev/null 2>&1; do
    port=$((port + 1))
    [ "$port" -le 18099 ] || die "no free variant port in 18001-18099"
  done
  img=$(docker inspect -f '{{.Config.Image}}' kato-livetest-kato)
  # --unset=NAME: the variant runs without NAME, which it would otherwise copy.
  local unset=" "
  for kv in "$@"; do
    case "$kv" in --unset=*) unset="$unset${kv#--unset=} " ;; esac
  done
  args=()
  while IFS= read -r net_env; do
    case "$net_env" in PATH=*|HOME=*|HOSTNAME=*|LANG=*|GPG_KEY=*|PYTHON_*|"") continue ;; esac
    case "$unset" in *" ${net_env%%=*} "*) continue ;; esac
    args+=(-e "$net_env")
  done < <(docker inspect kato-livetest-kato --format '{{range .Config.Env}}{{println .}}{{end}}')
  for kv in "$@"; do
    case "$kv" in
      --volume=*) args+=(-v "${kv#--volume=}") ;;
      --unset=*) ;;
      *) args+=(-e "$kv") ;;
    esac
  done
  docker run -d --name "$c" --network kato-livetest-net \
    --label com.kato.livetest=true --label com.kato.livetest.variant="$name" \
    -p "127.0.0.1:${port}:8000" "${args[@]}" "$img" >/dev/null || die "variant $name failed to start"
  echo "$port"
}

variant_rm() {
  local c="kato-livetest-var-$1"
  [ "$(docker inspect -f '{{index .Config.Labels "com.kato.livetest.variant"}}' "$c" 2>/dev/null)" = "$1" ] \
    || die "$c is not a livetest variant"
  docker rm -f "$c" >/dev/null
}

heal() {
  local c grants
  for c in $LT_CONTAINERS; do
    is_livetest_container "$c" || continue
    [ "$(docker inspect -f '{{.State.Paused}}' "$c")" = true ] && docker unpause "$c" >/dev/null
    [ "$(docker inspect -f '{{.State.Running}}' "$c")" = false ] && docker start "$c" >/dev/null
  done
  for c in kato-livetest-clickhouse kato-livetest-redis; do
    wait_healthy "$c" || note "heal: $c is not healthy yet"
  done
  grants=$(grep '^GRANT' "$HERE/clickhouse/02-kato-app-user.sql" | tr '\n' ' ')
  docker exec kato-livetest-clickhouse clickhouse-client --password "$CH_ADMIN_PASSWORD" --multiquery \
    --query "REVOKE ALL ON *.* FROM kato_app; ALTER USER kato_app SETTINGS NONE; $grants" \
    || note "heal: could not restore ClickHouse grants"
  local r="docker exec kato-livetest-redis redis-cli -a $REDIS_ADMIN_PASSWORD --no-auth-warning"
  # The shipped policy first (config/redis.conf), so raising the limit evicts nothing.
  $r CONFIG SET maxmemory-policy noeviction >/dev/null && $r CONFIG SET maxmemory 536870912 >/dev/null \
    || note "heal: could not restore Redis memory settings"
  $r ACL SETUSER kato_app reset on '>livetest-kato' '~*' '&*' +@all >/dev/null \
    || note "heal: could not restore the kato_app ACL"
}

env_contract() {
  local workers
  workers=$(kato_env_value KATO_WORKERS); workers=${workers:-4}
  cat <<EOF
export KATO_TEST_TARGET=livetest
export KATO_BASE_URL=http://127.0.0.1:18000
export KATO_BENCH_URL=http://127.0.0.1:18000
export KATO_TEST_REDIS_URL=redis://default:${REDIS_ADMIN_PASSWORD}@127.0.0.1:16379/0
export KATO_TEST_CLICKHOUSE_URL=http://default:${CH_ADMIN_PASSWORD}@127.0.0.1:18123
export KATO_TEST_CLICKHOUSE_HOST=127.0.0.1
export KATO_TEST_CLICKHOUSE_PORT=18123
export KATO_TEST_CLICKHOUSE_USER=default
export KATO_TEST_CLICKHOUSE_PASSWORD=${CH_ADMIN_PASSWORD}
export QDRANT_URL=http://127.0.0.1:16333
export KATO_WORKERS=${workers}
export SERVICE_NAME=kato
export KATO_LIVETEST_KATO_CONTAINER=kato-livetest-kato
export KATO_TOPOLOGY_REFERENCE_CONTAINER=kato-livetest-kato
export KATO_TOPOLOGY_IMAGE=$(docker inspect -f '{{.Config.Image}}' kato-livetest-kato)
export REDIS_ENABLED=true
export REDIS_URL=redis://kato_app:livetest-kato@127.0.0.1:16379/0
export REDIS_HOST=127.0.0.1
export REDIS_PORT=16379
export CLICKHOUSE_HOST=127.0.0.1
export CLICKHOUSE_PORT=18123
export CLICKHOUSE_DB=kato
export CLICKHOUSE_USER=kato_app
export CLICKHOUSE_PASSWORD=livetest-kato
export QDRANT_HOST=127.0.0.1
export QDRANT_PORT=16333
export QDRANT_GRPC_PORT=16334
export NO_PROXY=127.0.0.1,localhost,::1
export no_proxy=127.0.0.1,localhost,::1
EOF
}

snapshot_deployment() {
  local ids
  ids=$(docker ps -aq --filter label=com.docker.compose.project=deployment)
  if [ -n "$ids" ]; then
    # shellcheck disable=SC2086
    docker inspect -f '{{.Name}} {{.State.StartedAt}} {{.RestartCount}} {{.State.Paused}} {{.State.Status}}' $ids | sort
  fi
  docker volume ls -q --filter label=com.docker.compose.project=deployment | sort
}

assert_untouched() {
  local now
  [ -f "$1" ] || die "no snapshot file $1"
  now=$(snapshot_deployment)
  if [ "$now" != "$(cat "$1")" ]; then
    note "THE DEPLOYMENT STACK CHANGED during this run:"
    diff <(cat "$1") <(echo "$now") >&2
    return 1
  fi
}

cmd="${1:-}"; [ $# -gt 0 ] && shift
case "$cmd" in
  up) up "$@" ;;
  down) down ;;
  verify) verify ;;
  env) env_contract ;;
  heal) heal ;;
  swap-image) [ $# -eq 1 ] || die "swap-image SPEC"; swap_image "$1" ;;
  variant) [ $# -ge 1 ] || die "variant NAME KEY=VAL..."; variant "$@" ;;
  variant-rm) [ $# -eq 1 ] || die "variant-rm NAME"; variant_rm "$1" ;;
  build) [ $# -eq 1 ] || die "build SPEC"; build_image "$1" ;;
  snapshot-deployment) snapshot_deployment ;;
  assert-deployment-untouched) [ $# -eq 1 ] || die "assert-deployment-untouched FILE"; assert_untouched "$1" ;;
  logs) dc logs --tail 300 "$@" ;;
  *) sed -n '2,25p' "$0"; exit 2 ;;
esac
