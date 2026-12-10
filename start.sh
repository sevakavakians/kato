#!/bin/bash
# KATO Service Manager
# Manage KATO services individually or all together

set -e

# Colors for output
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
RED='\033[0;31m'
NC='\033[0m' # No Color

# Function to print colored messages
print_info() {
    echo -e "${GREEN}[INFO]${NC} $1"
}

print_warn() {
    echo -e "${YELLOW}[WARN]${NC} $1"
}

print_error() {
    echo -e "${RED}[ERROR]${NC} $1"
}

# Load credentials from .env if it exists
if [ -f ".env" ]; then
    set -a
    source ".env"
    set +a
fi

# Script directory
SCRIPT_DIR="$( cd "$( dirname "${BASH_SOURCE[0]}" )" && pwd )"

# Available services
ALL_SERVICES="redis qdrant clickhouse kato"

# Command to execute
COMMAND=${1:-help}
SERVICE=${2:-all}

# Build docker compose command with optional auth override
# Only include auth overlay when credentials are actually configured,
# because an empty QDRANT__SERVICE__API_KEY causes Qdrant to reject ALL requests (401).
compose_cmd() {
    local cmd="docker compose"
    if [ -f "$SCRIPT_DIR/docker-compose.auth.yml" ] && [ -n "${QDRANT_API_KEY:-}" -o -n "${REDIS_PASSWORD:-}" -o -n "${CLICKHOUSE_PASSWORD:-}" ]; then
        cmd="$cmd -f $SCRIPT_DIR/docker-compose.yml -f $SCRIPT_DIR/docker-compose.auth.yml"
    fi
    echo "$cmd"
}

# The root docker-compose.yml (compose project `kato`) uses the same container,
# network and volume names as the deployment stack in deployment/ (compose
# project `deployment`): kato-redis, kato-clickhouse, kato_*-data. Commands that
# change containers or data would act on the deployment's real data, so they
# refuse to run while any deployment container or volume exists on this host.
# Use tests/livestack/stack.sh for an isolated stack instead.
deployment_guard() {
    local containers volumes
    containers=$(docker ps -aq --filter label=com.docker.compose.project=deployment 2>/dev/null)
    volumes=$(docker volume ls -q --filter label=com.docker.compose.project=deployment 2>/dev/null)
    if [ -n "$containers" ] || [ -n "$volumes" ]; then
        print_error "Refusing '$COMMAND': the 'deployment' compose project owns containers or volumes on this host,"
        print_error "and this script's docker-compose.yml resolves to the same names (kato-redis, kato_*-data)."
        print_error "Manage the deployment with deployment/kato-manager.sh; use tests/livestack/stack.sh for tests."
        exit 1
    fi
}

# Validate service name
validate_service() {
    if [[ "$1" != "all" ]] && [[ ! " $ALL_SERVICES " =~ " $1 " ]]; then
        print_error "Invalid service: $1"
        print_info "Valid services: $ALL_SERVICES"
        exit 1
    fi
}

case "$COMMAND" in
    start)
        deployment_guard
        validate_service "$SERVICE"
        if [[ "$SERVICE" == "all" ]]; then
            print_info "Starting all KATO services..."
            $(compose_cmd) up -d
            print_info "Waiting for services to be ready..."
            sleep 5

            # Check health
            if curl -s http://localhost:8000/health > /dev/null; then
                print_info "✓ KATO service is healthy"
                print_info "Access KATO at: http://localhost:8000"
                print_info "API Documentation: http://localhost:8000/docs"
            else
                print_warn "Service may still be starting up..."
            fi
        else
            print_info "Starting $SERVICE..."
            $(compose_cmd) up -d "$SERVICE"
            print_info "$SERVICE started"
        fi
        ;;

    stop)
        deployment_guard
        validate_service "$SERVICE"
        if [[ "$SERVICE" == "all" ]]; then
            print_info "Stopping all KATO services..."
            $(compose_cmd) down
            print_info "All services stopped"
        else
            print_info "Stopping $SERVICE..."
            $(compose_cmd) stop "$SERVICE"
            print_info "$SERVICE stopped"
        fi
        ;;

    restart)
        deployment_guard
        validate_service "$SERVICE"
        if [[ "$SERVICE" == "all" ]]; then
            print_info "Restarting all KATO services..."
            $(compose_cmd) restart
            print_info "All services restarted"
        else
            print_info "Restarting $SERVICE..."
            $(compose_cmd) restart "$SERVICE"
            print_info "$SERVICE restarted"
        fi
        ;;

    build)
        if [[ "$SERVICE" == "all" ]]; then
            print_info "Building all Docker images..."
            $(compose_cmd) build
        else
            print_info "Building $SERVICE image..."
            $(compose_cmd) build "$SERVICE"
        fi
        print_info "Build complete"
        ;;

    logs)
        SERVICE=${2:-kato}
        LINES=${3:-50}
        print_info "Showing last $LINES lines of logs for $SERVICE..."
        $(compose_cmd) logs --tail="$LINES" "$SERVICE"
        ;;

    follow)
        SERVICE=${2:-kato}
        print_info "Following logs for $SERVICE (Ctrl+C to stop)..."
        $(compose_cmd) logs -f "$SERVICE"
        ;;

    status)
        print_info "Checking service status..."
        $(compose_cmd) ps

        # Check KATO health
        echo ""
        if curl -s http://localhost:8000/health > /dev/null 2>&1; then
            print_info "✓ KATO API is responding"
        else
            print_warn "✗ KATO API is not responding"
        fi

        # Check Qdrant
        if curl -s ${QDRANT_API_KEY:+-H "api-key: $QDRANT_API_KEY"} http://localhost:6333/health > /dev/null 2>&1; then
            print_info "✓ Qdrant is healthy"
        else
            print_warn "✗ Qdrant is not responding"
        fi

        # Check Redis
        if docker exec kato-redis redis-cli ${REDIS_PASSWORD:+-a "$REDIS_PASSWORD" --no-auth-warning} ping > /dev/null 2>&1; then
            print_info "✓ Redis is healthy"
        else
            print_warn "✗ Redis is not responding"
        fi

        # Check ClickHouse
        if curl -s http://localhost:8123/ping > /dev/null 2>&1; then
            print_info "✓ ClickHouse is healthy"
        else
            print_warn "✗ ClickHouse is not responding"
            print_warn "  ClickHouse is REQUIRED for pattern storage"
        fi
        ;;

    clean-data)
        deployment_guard
        print_warn "⚠️  This will DELETE ALL DATA in Qdrant, Redis, and ClickHouse!"
        print_warn "Services will remain running but all databases will be cleared."
        echo -e "${RED}Are you absolutely sure? (yes/N)${NC}"
        read -r response
        if [[ "$response" == "yes" ]]; then
            print_info "Clearing all database data..."

            # Clear Qdrant - delete all collections
            print_info "Clearing Qdrant collections..."
            COLLECTIONS=$(curl -s -m 10 ${QDRANT_API_KEY:+-H "api-key: $QDRANT_API_KEY"} http://localhost:6333/collections 2>/dev/null | grep -o '"name":"[^"]*"' | cut -d'"' -f4)
            if [ -n "$COLLECTIONS" ]; then
                for collection in $COLLECTIONS; do
                    print_info "Deleting collection: $collection"
                    curl -X DELETE ${QDRANT_API_KEY:+-H "api-key: $QDRANT_API_KEY"} "http://localhost:6333/collections/$collection" 2>/dev/null
                done
            else
                print_info "No Qdrant collections to delete"
            fi

            # Clear Redis - flush all data, then rewrite the AOF so the on-disk
            # append-only files actually shrink (FLUSHALL alone leaves them intact)
            print_info "Clearing Redis data..."
            docker exec kato-redis redis-cli ${REDIS_PASSWORD:+-a "$REDIS_PASSWORD" --no-auth-warning} FLUSHALL || print_error "Failed to clear Redis"
            docker exec kato-redis redis-cli ${REDIS_PASSWORD:+-a "$REDIS_PASSWORD" --no-auth-warning} BGREWRITEAOF || print_warn "Failed to rewrite Redis AOF (disk will not be reclaimed)"

            # Clear ClickHouse - truncate the pattern tables (they live in the
            # `kato` database, not `default`). TRUNCATE keeps the schema and
            # partitioning, so init.sql does not need to re-run.
            print_info "Clearing ClickHouse data..."
            for table in patterns_data patterns_metadata lsh_buckets pattern_stats; do
                docker exec kato-clickhouse clickhouse-client --user "${CLICKHOUSE_USER:-default}" --password "${CLICKHOUSE_PASSWORD:-}" --query "TRUNCATE TABLE IF EXISTS kato.$table" || print_warn "Failed to truncate kato.$table"
            done

            print_info "✓ All database data has been cleared!"
            print_warn "Services are still running. Use './start.sh restart' if needed."
        else
            print_info "Data cleanup cancelled"
        fi
        ;;

    clean)
        deployment_guard
        print_warn "This will remove all containers and volumes. Are you sure? (y/N)"
        read -r response
        if [[ "$response" == "y" || "$response" == "Y" ]]; then
            print_info "Cleaning up KATO services..."
            $(compose_cmd) down -v
            print_info "Cleanup complete"
        else
            print_info "Cleanup cancelled"
        fi
        ;;

    mode)
        print_info "KATO Architecture Mode: Hybrid (ClickHouse + Redis)"
        echo ""
        print_info "ℹ️  MongoDB has been removed from KATO."
        print_info "   Hybrid architecture (ClickHouse + Redis) is now the only mode."
        echo ""
        print_info "Requirements:"
        print_info "  • ClickHouse service running"
        print_info "  • Redis service running"
        print_info "  • Qdrant service running (for vector embeddings)"
        echo ""
        print_info "Check service status:"
        print_info "  ./start.sh status"
        ;;

    clean-all)
        deployment_guard
        print_error "⚠️  NUCLEAR OPTION: This will COMPLETELY RESET KATO!"
        print_warn "This will:"
        print_warn "  1. Stop all services"
        print_warn "  2. Remove all containers"
        print_warn "  3. Delete all volumes (qdrant-data, redis-data, clickhouse-data, clickhouse-logs)"
        print_warn "  4. Restart services from clean state"
        echo -e "${RED}Type 'DELETE EVERYTHING' to confirm:${NC}"
        read -r response
        if [[ "$response" == "DELETE EVERYTHING" ]]; then
            print_info "Stopping all services..."
            $(compose_cmd) down

            print_info "Removing all volumes..."
            OWN_VOLUMES=$(docker volume ls -q --filter label=com.docker.compose.project=kato)
            if [ -n "$OWN_VOLUMES" ]; then
                # shellcheck disable=SC2086
                docker volume rm $OWN_VOLUMES || print_warn "Some volumes could not be removed"
            else
                print_warn "No volumes belong to compose project 'kato'"
            fi

            print_info "Starting fresh services..."
            $(compose_cmd) up -d

            print_info "Waiting for services to be ready..."
            sleep 5

            # Check health
            if curl -s http://localhost:8000/health > /dev/null; then
                print_info "✓ KATO has been completely reset and is now running clean"
                print_info "Access KATO at: http://localhost:8000"
            else
                print_warn "Services may still be starting up..."
            fi
        else
            print_info "Complete reset cancelled"
        fi
        ;;

    help|*)
        echo "KATO Service Manager"
        echo ""
        echo "Usage: ./start.sh [COMMAND] [SERVICE] [OPTIONS]"
        echo ""
        echo "Commands:"
        echo "  start [SERVICE]    - Start service(s) (default: all)"
        echo "  stop [SERVICE]     - Stop service(s) (default: all)"
        echo "  restart [SERVICE]  - Restart service(s) (default: all)"
        echo "  build [SERVICE]    - Build Docker image(s) (default: all)"
        echo "  logs [SERVICE] [N] - Show last N lines of logs (default: kato, 50 lines)"
        echo "  follow [SERVICE]   - Follow logs in real-time (default: kato)"
        echo "  status             - Check all service status"
        echo "  mode               - Show architecture mode info"
        echo "  clean-data         - Delete all data in Qdrant, Redis, and ClickHouse"
        echo "  clean              - Remove all containers and volumes"
        echo "  clean-all          - NUCLEAR: Complete reset - stops services, removes volumes, restarts clean"
        echo "  help               - Show this help message"
        echo ""
        echo "Services: $ALL_SERVICES"
        echo ""
        echo "Examples:"
        echo "  ./start.sh start              # Start all services"
        echo "  ./start.sh start redis        # Start only Redis"
        echo "  ./start.sh stop kato          # Stop only KATO"
        echo "  ./start.sh restart clickhouse # Restart only ClickHouse"
        echo "  ./start.sh logs kato 100      # Show last 100 lines from KATO"
        echo "  ./start.sh follow kato        # Follow KATO logs in real-time"
        echo "  ./start.sh build kato         # Rebuild only KATO image"
        echo "  ./start.sh status             # Check all services"
        echo "  ./start.sh mode               # Show architecture mode info"
        echo "  ./start.sh clean-data         # Clear all database data (soft reset)"
        echo "  ./start.sh clean-all          # Complete reset with volume removal (hard reset)"
        echo ""
        echo "Architecture Notes:"
        echo "  • KATO uses ClickHouse + Redis hybrid architecture (MongoDB removed)"
        echo "  • Requires ClickHouse, Redis, and Qdrant services"
        echo "  • 100-300x performance vs legacy MongoDB mode"
        echo "  • See docs/HYBRID_ARCHITECTURE.md for setup guide"
        ;;
esac