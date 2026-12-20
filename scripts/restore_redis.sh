#!/usr/bin/env bash
#
# KATO Redis Restore Script
#
# Restores Redis from a backup made by scripts/backup_redis.sh: pattern
# frequencies, symbol statistics and global counters, retirement records,
# symbol affinity and sessions, as they were at the backup. Patterns, emotives
# and metadata are in ClickHouse and are not touched.
#
# It stops the Redis container, empties its data directory, copies the backup
# in under the names this Redis uses, starts the container and checks that it
# holds as many keys as the backup recorded.
#
# Usage:
#   ./scripts/restore_redis.sh <backup_timestamp> [backup_directory]
#   ./scripts/restore_redis.sh 20260115_120000
#
# Environment:
#   REDIS_CONTAINER: Redis container name (default: kato-redis)
#   REDIS_PASSWORD: Redis password, when Redis requires one (as set in deployment/.env)
#

set -euo pipefail

# Configuration
REDIS_CONTAINER="${REDIS_CONTAINER:-kato-redis}"
BACKUP_DIR="${2:-./backups/redis}"
START_TIMEOUT_SECONDS="${START_TIMEOUT_SECONDS:-60}"

# Colors
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
NC='\033[0m'

log_info() {
    echo -e "${GREEN}[INFO]${NC} $1"
}

log_warn() {
    echo -e "${YELLOW}[WARN]${NC} $1"
}

log_error() {
    echo -e "${RED}[ERROR]${NC} $1"
}

# redis-cli in the container. The password travels in REDISCLI_AUTH, which
# `docker exec -e REDISCLI_AUTH` takes from this script's environment, so it is
# on no command line.
rcli() {
    if [ -n "${REDIS_PASSWORD:-}" ]; then
        REDISCLI_AUTH="${REDIS_PASSWORD}" docker exec -e REDISCLI_AUTH "${REDIS_CONTAINER}" \
            redis-cli --no-auth-warning "$@"
    else
        docker exec "${REDIS_CONTAINER}" redis-cli "$@"
    fi
}

# One value of CONFIG GET (its reply is the name, then the value).
config_get() {
    rcli CONFIG GET "$1" | tail -n 1
}

# Check arguments
if [ $# -lt 1 ]; then
    log_error "Usage: $0 <backup_timestamp> [backup_directory]"
    echo ""
    echo "Available backups:"
    ls -1 "${BACKUP_DIR}" 2>/dev/null || echo "  No backups found in ${BACKUP_DIR}"
    exit 1
fi

BACKUP_TIMESTAMP="$1"
BACKUP_PATH="${BACKUP_DIR}/${BACKUP_TIMESTAMP}"

# Verify backup exists
if [ ! -d "${BACKUP_PATH}" ]; then
    log_error "Backup not found: ${BACKUP_PATH}"
    echo ""
    echo "Available backups:"
    ls -1 "${BACKUP_DIR}" 2>/dev/null || echo "  No backups found"
    exit 1
fi

# The backup's RDB snapshot and, if it has one, its AOF directory (the one
# holding a .manifest file)
BACKUP_RDB=$(find "${BACKUP_PATH}" -maxdepth 1 -type f -name '*.rdb' | head -n 1)
BACKUP_AOF_MANIFEST=$(find "${BACKUP_PATH}" -mindepth 2 -maxdepth 2 -type f -name '*.manifest' | head -n 1)
BACKUP_AOF_DIR=""
if [ -n "${BACKUP_AOF_MANIFEST}" ]; then
    BACKUP_AOF_DIR=$(dirname "${BACKUP_AOF_MANIFEST}")
fi
if [ -z "${BACKUP_RDB}" ] && [ -z "${BACKUP_AOF_DIR}" ]; then
    log_error "No RDB snapshot or AOF directory in ${BACKUP_PATH}"
    exit 1
fi
EXPECTED_KEYS=$(cat "${BACKUP_PATH}/dbsize.txt" 2>/dev/null || echo "")

log_info "Restore Redis from backup: ${BACKUP_TIMESTAMP}"

# Show manifest if exists
if [ -f "${BACKUP_PATH}/manifest.txt" ]; then
    echo ""
    cat "${BACKUP_PATH}/manifest.txt"
    echo ""
fi

# Confirm restore
read -p "This will REPLACE all current Redis data. Continue? (yes/no): " CONFIRM
if [ "${CONFIRM}" != "yes" ]; then
    log_info "Restore cancelled"
    exit 0
fi

# Check if container is running
if ! docker ps --format '{{.Names}}' | grep -q "^${REDIS_CONTAINER}$"; then
    log_error "Redis container '${REDIS_CONTAINER}' is not running"
    exit 1
fi

# Check that Redis answers, so a missing or wrong password stops here, before
# anything is changed.
PING_REPLY=$(rcli PING 2>&1 || true)
if [ "${PING_REPLY}" != "PONG" ]; then
    log_error "Redis in '${REDIS_CONTAINER}' did not answer PING: ${PING_REPLY}"
    log_error "If Redis requires a password, set REDIS_PASSWORD."
    exit 1
fi

# Where this Redis keeps its files, read while it is running
DATA_DIR=$(config_get dir)
RDB_FILE=$(config_get dbfilename)
AOF_ON=$(config_get appendonly)
AOF_DIR=$(config_get appenddirname)
AOF_FILE=$(config_get appendfilename)
IMAGE=$(docker inspect -f '{{.Config.Image}}' "${REDIS_CONTAINER}")

CURRENT_KEYS=$(rcli DBSIZE)
log_warn "Current Redis keys: ${CURRENT_KEYS}"

# Stop the container, so nothing writes to its data directory while it changes
log_info "Stopping ${REDIS_CONTAINER}..."
docker stop "${REDIS_CONTAINER}" > /dev/null

# Empty the data directory, from a throwaway container of the same image that
# mounts the same volumes
log_info "Clearing ${DATA_DIR}..."
docker run --rm --volumes-from "${REDIS_CONTAINER}" --entrypoint sh "${IMAGE}" \
    -c 'rm -rf "$1"/* "$1"/.[!.]*' sh "${DATA_DIR}"

# Copy the backup in, under the names this Redis loads
if [ -n "${BACKUP_RDB}" ]; then
    log_info "Restoring RDB snapshot as ${DATA_DIR}/${RDB_FILE}..."
    docker cp "${BACKUP_RDB}" "${REDIS_CONTAINER}:${DATA_DIR}/${RDB_FILE}"
fi
if [ "${AOF_ON}" = "yes" ] && [ -n "${BACKUP_AOF_DIR}" ]; then
    log_info "Restoring AOF directory as ${DATA_DIR}/${AOF_DIR}..."
    docker cp "${BACKUP_AOF_DIR}" "${REDIS_CONTAINER}:${DATA_DIR}/${AOF_DIR}"
elif [ "${AOF_ON}" = "yes" ]; then
    # A backup taken with the AOF off has only the snapshot, and a Redis with the
    # AOF on starts empty when it finds no AOF. Load the snapshot in a throwaway
    # Redis (same image and volumes, AOF off, no port published), turn the AOF on
    # so Redis writes its own from the data, and stop it; then the real Redis
    # starts from that AOF.
    log_info "The backup has no AOF; building ${DATA_DIR}/${AOF_DIR} from the snapshot..."
    BUILDER="${REDIS_CONTAINER}-restore-aof"
    docker rm -f "${BUILDER}" > /dev/null 2>&1 || true
    docker run -d --name "${BUILDER}" --volumes-from "${REDIS_CONTAINER}" --entrypoint redis-server \
        "${IMAGE}" --dir "${DATA_DIR}" --dbfilename "${RDB_FILE}" --save "" --appendonly no \
        --appenddirname "${AOF_DIR}" --appendfilename "${AOF_FILE}" > /dev/null
    WAITED=0
    until [ "$(docker exec "${BUILDER}" redis-cli PING 2>/dev/null || true)" = "PONG" ]; do
        if [ "${WAITED}" -ge "${START_TIMEOUT_SECONDS}" ]; then
            docker rm -f "${BUILDER}" > /dev/null
            log_error "The snapshot did not load within ${START_TIMEOUT_SECONDS} s"
            exit 1
        fi
        sleep 1
        WAITED=$((WAITED + 1))
    done
    docker exec "${BUILDER}" redis-cli CONFIG SET appendonly yes > /dev/null
    WAITED=0
    until docker exec "${BUILDER}" redis-cli INFO persistence | grep -q "aof_rewrite_in_progress:0" \
        && docker exec "${BUILDER}" redis-cli INFO persistence | grep -q "aof_rewrite_scheduled:0" \
        && docker exec "${BUILDER}" redis-cli INFO persistence | grep -q "aof_last_bgrewrite_status:ok"; do
        if [ "${WAITED}" -ge "${START_TIMEOUT_SECONDS}" ]; then
            docker rm -f "${BUILDER}" > /dev/null
            log_error "The AOF was not written within ${START_TIMEOUT_SECONDS} s"
            exit 1
        fi
        sleep 1
        WAITED=$((WAITED + 1))
    done
    docker exec "${BUILDER}" redis-cli SHUTDOWN > /dev/null 2>&1 || true
    docker rm -f "${BUILDER}" > /dev/null
fi

# Start Redis
log_info "Starting ${REDIS_CONTAINER}..."
docker start "${REDIS_CONTAINER}" > /dev/null

# Wait for Redis to be ready
log_info "Waiting for Redis to start..."
WAITED=0
until [ "$(rcli PING 2>/dev/null || true)" = "PONG" ]; do
    if [ "${WAITED}" -ge "${START_TIMEOUT_SECONDS}" ]; then
        log_error "Redis did not answer within ${START_TIMEOUT_SECONDS} s after the restore"
        exit 1
    fi
    sleep 1
    WAITED=$((WAITED + 1))
done

# Verify restoration
RESTORED_KEYS=$(rcli DBSIZE)
log_info "Restored Redis keys: ${RESTORED_KEYS}"

if [ "${RESTORED_KEYS}" = "0" ] && [ "${EXPECTED_KEYS:-0}" != "0" ]; then
    log_error "Redis holds no keys; the backup recorded ${EXPECTED_KEYS}"
    exit 1
fi
if [ -n "${EXPECTED_KEYS}" ] && [ "${RESTORED_KEYS}" != "${EXPECTED_KEYS}" ]; then
    # Keys with a TTL (sessions) that ran out since the backup are dropped on load.
    log_warn "Redis holds ${RESTORED_KEYS} keys; the backup recorded ${EXPECTED_KEYS} (keys whose TTL ran out since the backup are dropped on load)"
fi

log_info "========================================="
log_info "✅ Restore completed successfully"
log_info "  Backup: ${BACKUP_TIMESTAMP}"
log_info "  Keys before: ${CURRENT_KEYS}"
log_info "  Keys after: ${RESTORED_KEYS}"
log_info "========================================="

exit 0
