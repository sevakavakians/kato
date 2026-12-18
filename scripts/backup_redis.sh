#!/usr/bin/env bash
#
# KATO Redis Backup Script
#
# Backs up Redis: an RDB snapshot, and the AOF directory when the AOF is on.
# Redis holds what KATO keeps nowhere else: pattern frequencies, symbol
# statistics and global counters, retirement records, symbol affinity and
# sessions. Patterns, their emotives, metadata and precomputed metrics are in
# ClickHouse. scripts/rehydrate_redis.py rebuilds the statistics from ClickHouse
# with every frequency set to 1; only a backup keeps the real counts, retirement
# and affinity.
#
# Usage:
#   ./scripts/backup_redis.sh [backup_directory]
#
# Environment:
#   REDIS_CONTAINER: Redis container name (default: kato-redis)
#   REDIS_PASSWORD: Redis password, when Redis requires one (as set in deployment/.env)
#   BACKUP_RETENTION_DAYS: How many days to keep backups (default: 30)
#   BGSAVE_TIMEOUT_SECONDS: How long to wait for the snapshot (default: 600)
#

set -euo pipefail

# Configuration
REDIS_CONTAINER="${REDIS_CONTAINER:-kato-redis}"
BACKUP_RETENTION_DAYS="${BACKUP_RETENTION_DAYS:-30}"
BGSAVE_TIMEOUT_SECONDS="${BGSAVE_TIMEOUT_SECONDS:-600}"
BACKUP_DIR="${1:-./backups/redis}"
TIMESTAMP=$(date +"%Y%m%d_%H%M%S")
BACKUP_PATH="${BACKUP_DIR}/${TIMESTAMP}"

# Colors for output
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
NC='\033[0m' # No Color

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

# Check if Redis container is running
if ! docker ps --format '{{.Names}}' | grep -q "^${REDIS_CONTAINER}$"; then
    log_error "Redis container '${REDIS_CONTAINER}' is not running"
    exit 1
fi

# Check that Redis answers first, so a missing or wrong password stops the
# backup here instead of leaving it waiting for a snapshot that never starts.
PING_REPLY=$(rcli PING 2>&1 || true)
if [ "${PING_REPLY}" != "PONG" ]; then
    log_error "Redis in '${REDIS_CONTAINER}' did not answer PING: ${PING_REPLY}"
    log_error "If Redis requires a password, set REDIS_PASSWORD."
    exit 1
fi

log_info "Starting Redis backup for container: ${REDIS_CONTAINER}"

# Create backup directory
mkdir -p "${BACKUP_PATH}"
log_info "Backup directory: ${BACKUP_PATH}"

# Where this Redis keeps its files
DATA_DIR=$(config_get dir)
RDB_FILE=$(config_get dbfilename)
AOF_ON=$(config_get appendonly)
AOF_DIR=$(config_get appenddirname)

# Take an RDB snapshot and wait until it is written
log_info "Triggering Redis BGSAVE..."
BEFORE=$(rcli LASTSAVE)
sleep 1  # LASTSAVE counts seconds: make sure the new snapshot's time differs
BGSAVE_REPLY=$(rcli BGSAVE SCHEDULE 2>&1 || true)
case "${BGSAVE_REPLY}" in
    *"saving started"*|*"scheduled"*) ;;
    *) log_error "BGSAVE refused: ${BGSAVE_REPLY}"; exit 1 ;;
esac

log_info "Waiting for BGSAVE to complete..."
WAITED=0
while [ "$(rcli LASTSAVE)" = "${BEFORE}" ]; do
    if [ "${WAITED}" -ge "${BGSAVE_TIMEOUT_SECONDS}" ]; then
        log_error "BGSAVE did not complete within ${BGSAVE_TIMEOUT_SECONDS} s"
        exit 1
    fi
    sleep 1
    WAITED=$((WAITED + 1))
done
if ! rcli INFO persistence | grep -q "rdb_last_bgsave_status:ok"; then
    log_error "BGSAVE failed; see INFO persistence in ${REDIS_CONTAINER}"
    exit 1
fi
log_info "BGSAVE completed"

# Copy the RDB snapshot
log_info "Copying RDB snapshot (${DATA_DIR}/${RDB_FILE})..."
docker cp "${REDIS_CONTAINER}:${DATA_DIR}/${RDB_FILE}" "${BACKUP_PATH}/${RDB_FILE}"

# Copy the AOF directory when the AOF is on (Redis 7 keeps it in appenddirname)
if [ "${AOF_ON}" = "yes" ]; then
    log_info "Copying AOF directory (${DATA_DIR}/${AOF_DIR})..."
    docker cp "${REDIS_CONTAINER}:${DATA_DIR}/${AOF_DIR}" "${BACKUP_PATH}/" \
        || log_warn "Could not copy ${AOF_DIR}; the RDB snapshot alone restores the data"
fi

# Get Redis info for backup metadata
rcli INFO > "${BACKUP_PATH}/redis_info.txt"
rcli DBSIZE > "${BACKUP_PATH}/dbsize.txt"

# Create manifest
cat > "${BACKUP_PATH}/manifest.txt" <<EOF
KATO Redis Backup Manifest
==========================
Timestamp: ${TIMESTAMP}
Container: ${REDIS_CONTAINER}
Redis Keys: $(cat "${BACKUP_PATH}/dbsize.txt" || echo "unknown")

Files included:
$(ls -lh "${BACKUP_PATH}" | tail -n +2)

This backup holds what KATO keeps only in Redis: pattern frequencies, symbol
statistics and global counters, retirement records, symbol affinity and
sessions. Patterns, emotives and metadata are in ClickHouse, not here.
EOF

# Calculate backup size
BACKUP_SIZE=$(du -sh "${BACKUP_PATH}" | cut -f1)
log_info "Backup completed: ${BACKUP_SIZE}"

# Clean up old backups (never BACKUP_DIR itself)
if [ -d "${BACKUP_DIR}" ]; then
    log_info "Cleaning up backups older than ${BACKUP_RETENTION_DAYS} days..."
    find "${BACKUP_DIR}" -mindepth 1 -maxdepth 1 -type d -mtime +${BACKUP_RETENTION_DAYS} -exec rm -rf {} \; 2>/dev/null || true
    REMAINING=$(find "${BACKUP_DIR}" -mindepth 1 -maxdepth 1 -type d | wc -l)
    log_info "Remaining backups: $((REMAINING))"
fi

log_info "========================================="
log_info "Backup Summary:"
log_info "  Location: ${BACKUP_PATH}"
log_info "  Size: ${BACKUP_SIZE}"
log_info "  Files: $(ls "${BACKUP_PATH}" | wc -l)"
log_info "========================================="
log_info "✅ Backup completed successfully"

# Print restoration instructions
cat <<EOF

To restore this backup:
  ./scripts/restore_redis.sh ${TIMESTAMP} ${BACKUP_DIR}
(set REDIS_PASSWORD too, if Redis requires one)
EOF

exit 0
