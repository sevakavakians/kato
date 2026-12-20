# Development Setup Guide

Complete guide to setting up a KATO development environment.

## Prerequisites

### Required Software

- **Python 3.10**: For the test venv (the version of the image and of `requirements.lock`)
- **Docker Desktop**: KATO and its stores run only in Docker
- **Git**: Version control
- **Make**: Build automation (optional)

### Recommended Tools

- **IDE**: PyCharm, VS Code, or similar
- **DBeaver**: Database GUI for ClickHouse/Redis (optional)
- **Postman/Insomnia**: API testing (optional)

## Initial Setup

### 1. Clone Repository

```bash
git clone https://github.com/your-org/kato.git
cd kato
```

### 2. Python Environment

KATO itself always runs in Docker. The host needs Python only to run the tests,
from a virtual environment that connects to the Docker services. Make it with
Python 3.10, the version `requirements.lock` is compiled for, and remove it when
the work is done (`make clean-venv`). `./run_tests.sh` creates it when it is
missing.

#### Using venv (Recommended)

```bash
# Create virtual environment
python3.10 -m venv venv

# Activate
source venv/bin/activate  # macOS/Linux
.\venv\Scripts\activate   # Windows

# Upgrade pip
pip install --upgrade pip
```

#### Using conda (Alternative)

```bash
conda create -n kato python=3.10
conda activate kato
```

### 3. Install Dependencies

#### Development Dependencies

```bash
# The pinned runtime set, the test tools and the code-quality tools
pip install -r requirements-dev.txt    # or: make install-dev
```

The tests import `kato` from the checkout; `./run_tests.sh` puts the repository
root and `tests/` on `PYTHONPATH`. Nothing is installed in editable mode.

#### Lock File

KATO uses `requirements.lock` for reproducible builds. After changing
`requirements.txt`, regenerate it **in place** with Python 3.10, so that only
what must move moves:

```bash
docker run --rm -v "$PWD":/w -w /w python:3.10-slim sh -c \
  "pip install -q pip-tools; pip-compile --no-strip-extras --output-file=requirements.lock requirements.txt"
```

### 4. Environment Configuration

Create `.env` file in project root:

```bash
# Copy template
cp .env.example .env

# Or create from scratch
cat > .env << EOF
# Service Configuration
LOG_LEVEL=DEBUG
LOG_FORMAT=human
ENVIRONMENT=development

# Database Configuration
CLICKHOUSE_HOST=localhost
CLICKHOUSE_PORT=8123
CLICKHOUSE_DB=kato
QDRANT_HOST=localhost
QDRANT_PORT=6333
REDIS_URL=redis://localhost:6379/0

# Learning settings (max_pattern_length, recall_threshold, stm_mode) are
# set per session through the API, not here: KATO refuses to start when
# MAX_PATTERN_LENGTH, RECALL_THRESHOLD or STM_MODE is set.

# Session Configuration
SESSION_TTL=3600
SESSION_AUTO_EXTEND=true

# Development Settings
DEBUG=true
EOF
```

### 5. Start Services

```bash
# Start all services (ClickHouse, Qdrant, Redis, KATO)
./start.sh start

# Or manually with docker compose
docker compose up -d

# Verify services are running
docker compose ps
```

### 6. Verify Installation

```bash
# Check KATO health
curl http://localhost:8000/health

# Check API docs
open http://localhost:8000/docs  # macOS
xdg-open http://localhost:8000/docs  # Linux

# Run the unit tests on the isolated live-test stack
./run_tests.sh --stack up tests/tests/unit/
```

## Project Structure

```
kato/
├── kato/                   # Main package
│   ├── api/               # FastAPI endpoints
│   ├── config/            # Configuration
│   ├── workers/           # Core processors
│   ├── storage/           # Database adapters
│   ├── searches/          # Pattern matching
│   ├── sessions/          # Session management
│   └── informatics/       # Information theory
├── tests/                 # Test suite
│   ├── fixtures/          # Test fixtures
│   ├── unit/              # Unit tests
│   ├── integration/       # Integration tests
│   └── api/               # API tests
├── docs/                  # Documentation
├── scripts/               # Utility scripts
├── docker compose.yml     # Docker services
├── Dockerfile             # KATO container
├── requirements.txt       # Python dependencies
├── requirements.lock      # Locked dependencies
└── start.sh              # Service startup script
```

## Development Workflow

### Running KATO

KATO runs only in Docker, never as a process on the host. This keeps the
development machine clean and every KATO instance portable.

```bash
# Start all services
./start.sh start

# View logs
docker compose logs -f kato

# The image holds the code: rebuild after code or dependency changes
docker compose build --no-cache kato
docker compose up -d
```

Configuration comes from the environment the compose file passes to the kato
service; see [Configuration](../operations/configuration.md).

### Making Code Changes

1. **Create feature branch**
   ```bash
   git checkout -b feature/my-feature
   ```

2. **Make changes**
   - Edit code in `kato/` directory
   - Follow [Code Style Guide](code-style.md)

3. **Test changes**
   ```bash
   # Build the working tree into the live-test stack and run the affected tests
   ./run_tests.sh --stack up tests/tests/unit/test_my_module.py
   ```

4. **Commit changes**
   ```bash
   git add .
   git commit -m "feat: add new feature"
   ```

See [Git Workflow](git-workflow.md) for branching strategy.

## Testing

### Running Tests

Every suite needs a running KATO, `tests/tests/unit/` included. Run them against
the isolated live-test stack (compose project `kato-livetest`, KATO on
127.0.0.1:18000). A run without the stack's addresses goes to `localhost:8000`,
whatever KATO is running there.

```bash
# All tests: build the working tree, start the stack, run, tear it down
./run_tests.sh --stack up tests/tests/

# Keep one stack up across runs
tests/livestack/stack.sh up
./run_tests.sh --stack reuse tests/tests/unit/
./run_tests.sh --stack reuse tests/tests/integration/

# Direct pytest: load the stack's addresses first
eval "$(tests/livestack/stack.sh env)"
python -m pytest tests/tests/unit/test_observations.py -v
python -m pytest tests/tests/unit/test_observations.py::test_observe_single_string -v

# With coverage of the code the tests run in-process
python -m pytest tests/tests/ --cov=kato --cov-report=html
open htmlcov/index.html

tests/livestack/stack.sh down
```

### Test Configuration

Tests run in the venv and connect to KATO and its stores in Docker. The fixtures
read the addresses from the environment (`KATO_BASE_URL` and the store variables
that `tests/livestack/stack.sh env` prints) and fall back to the standard local
ports:

```python
# tests/fixtures/kato_fixtures.py
@pytest.fixture
def kato_client():
    """Create KATO client for testing."""
    return KATOClient("http://localhost:8000")
```

**Key Points**:
- Each test gets unique `processor_id` for isolation
- Tests expect services running on standard ports
- No container rebuild needed for test changes

See [Testing Guide](testing.md) for comprehensive coverage.

## IDE Setup

### Visual Studio Code

#### Recommended Extensions

```json
{
  "recommendations": [
    "ms-python.python",
    "ms-python.vscode-pylance",
    "ms-python.black-formatter",
    "charliermarsh.ruff",
    "tamasfe.even-better-toml",
    "redhat.vscode-yaml"
  ]
}
```

#### Settings

Create `.vscode/settings.json`:

```json
{
  "python.defaultInterpreterPath": "${workspaceFolder}/venv/bin/python",
  "python.testing.pytestEnabled": true,
  "python.testing.pytestArgs": ["tests"],
  "python.formatting.provider": "black",
  "python.linting.enabled": true,
  "python.linting.ruffEnabled": true,
  "editor.formatOnSave": true,
  "editor.codeActionsOnSave": {
    "source.organizeImports": true
  }
}
```

#### Launch Configuration

KATO runs in Docker, so the IDE launches tests only. Give them the live-test
stack's addresses through an env file (`.vscode/` is git-ignored):

```bash
tests/livestack/stack.sh up
tests/livestack/stack.sh env | sed 's/^export //' > .vscode/livetest.env
```

Create `.vscode/launch.json`:

```json
{
  "version": "0.2.0",
  "configurations": [
    {
      "name": "Pytest Current File",
      "type": "python",
      "request": "launch",
      "module": "pytest",
      "args": [
        "${file}",
        "-v"
      ],
      "envFile": "${workspaceFolder}/.vscode/livetest.env",
      "env": {
        "PYTHONPATH": "${workspaceFolder}:${workspaceFolder}/tests"
      }
    }
  ]
}
```

### PyCharm

#### Project Setup

1. **File > Open** → Select kato directory
2. **Preferences > Project > Python Interpreter** → Select venv
3. **Enable pytest**: Preferences > Tools > Python Integrated Tools > Testing → pytest

#### Run Configurations

KATO runs in Docker (`./start.sh start`, or `tests/livestack/stack.sh up` for
tests); PyCharm runs the tests only.

**Pytest**:
- Target: tests/tests/
- Options: `-v`
- Environment variables: load `.vscode/livetest.env` as described above, and set
  `PYTHONPATH` to the repository root and `tests/`

## Code Quality Tools

### Linting

```bash
# Ruff (fast linter)
ruff check kato/
ruff check --fix kato/  # Auto-fix

# Check specific file
ruff check kato/api/endpoints/sessions.py
```

### Formatting

```bash
# Black (code formatter)
black kato/
black tests/

# Check without modifying
black --check kato/
```

### Type Checking

```bash
# MyPy (static type checker)
mypy kato/ --ignore-missing-imports

# Specific module
mypy kato/workers/kato_processor.py
```

### Pre-commit Hooks (Optional)

```bash
# Install pre-commit
pip install pre-commit

# Setup hooks
pre-commit install

# Run manually
pre-commit run --all-files
```

## Debugging

### Docker Logs

```bash
# Follow KATO logs
docker compose logs -f kato

# All logs
docker compose logs

# Last 100 lines
docker compose logs --tail 100 kato
```

### Python Debugger

#### VS Code

1. Set breakpoints in code
2. Press F5 or Run > Start Debugging
3. Use Debug Console for inspection

#### PyCharm

1. Set breakpoints in code
2. Right-click > Debug 'pytest' or Debug 'KATO API'
3. Use Debugger tab for inspection

#### Command Line (pdb)

The server runs in Docker, so debug from the test side: the tests, and any
`kato` code they import, run in the venv.

```python
# Add breakpoint in test or in-process code
import pdb; pdb.set_trace()

# Run the test against the live-test stack
eval "$(tests/livestack/stack.sh env)"
python -m pytest tests/tests/unit/test_my_module.py -s

# When breakpoint hits:
# (Pdb) print(variable_name)
# (Pdb) next  # Next line
# (Pdb) continue  # Continue execution
```

See [Debugging Guide](debugging.md) for advanced techniques.

## Database Access

### ClickHouse

```bash
# Connect with CLI
docker exec -it kato-clickhouse clickhouse-client

# Use specific database
USE kato

# List tables
SHOW TABLES

# Query patterns
SELECT * FROM patterns LIMIT 10
SELECT count() FROM patterns
```

### DBeaver (GUI)

```
Host: localhost
Port: 8123
Database: kato
```

Browse tables in the `kato` database

### Qdrant

```bash
# Web UI
open http://localhost:6333/dashboard

# API
curl http://localhost:6333/collections
```

### Redis

```bash
# Connect with CLI
docker exec -it redis-kb-$USER-1 redis-cli

# List all keys
KEYS *

# Get session data
GET session:session-abc123

# Get all session keys
KEYS session:*
```

## Updating Dependencies

### Adding New Dependency

```bash
# 1. Add to requirements.txt
echo "new-package==1.0.0" >> requirements.txt

# 2. Regenerate the lock file in place (see Lock File above)
docker run --rm -v "$PWD":/w -w /w python:3.10-slim sh -c \
  "pip install -q pip-tools; pip-compile --no-strip-extras --output-file=requirements.lock requirements.txt"

# 3. Rebuild Docker image
docker compose build --no-cache kato

# 4. Restart services
docker compose up -d
```

### Upgrading Dependencies

```bash
# Upgrade specific package
pip install --upgrade package-name
pip freeze | grep package-name  # Get new version

# Update requirements.txt with new version

# Regenerate the lock file in place (see Lock File above)

# Test changes on the live-test stack
./run_tests.sh --stack up tests/tests/
```

## Troubleshooting

### Services Won't Start

```bash
# Check Docker is running
docker version

# Check port conflicts
lsof -i :8000
lsof -i :8123
lsof -i :6333

# Clean and rebuild
docker compose down
docker system prune -f
./start.sh start
```

### Tests Failing

```bash
# Ensure services are running
docker compose ps  # All should be "Up"

# Check service health
curl http://localhost:8000/health
docker exec kato-clickhouse clickhouse-client --query "SELECT version()"

# Clear test data
docker exec kato-clickhouse clickhouse-client --query "SHOW DATABASES" | grep test
# Drop test databases if needed

# Rerun with verbose output, against the live-test stack
eval "$(tests/livestack/stack.sh env)"
python -m pytest tests/tests/unit/test_observations.py -vv
```

### Import Errors

```bash
# The tests import kato from the checkout: put the root and tests/ on the path
export PYTHONPATH="$PWD:$PWD/tests"

# Check Python path
python -c "import sys; print(sys.path)"

# Verify KATO is importable
python -c "import kato; print(kato.__file__)"
```

## Next Steps

1. Review [Code Organization](code-organization.md)
2. Read [Architecture Overview](architecture.md)
3. Understand [Data Flow](data-flow.md)
4. Learn [Design Patterns](design-patterns.md)
5. See [Contributing Guide](contributing.md)
