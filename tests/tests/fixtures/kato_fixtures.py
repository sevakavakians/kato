"""
FastAPI-based fixtures for KATO tests.
Supports the new FastAPI architecture with direct container access.
"""

import json
import os
import subprocess
import sys
import time
import uuid
from pathlib import Path
from typing import Any, Optional
from urllib.parse import urlparse

import pytest
import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

try:
    from fixtures.endpoints import clickhouse_http
    from fixtures.endpoints import redis_client as endpoints_redis_client
except ImportError:  # imported as tests.fixtures.kato_fixtures
    from tests.fixtures.endpoints import clickhouse_http
    from tests.fixtures.endpoints import redis_client as endpoints_redis_client

# Try to import docker, but don't fail if it's not available
try:
    import docker
    HAS_DOCKER_PACKAGE = True
except ImportError:
    HAS_DOCKER_PACKAGE = False

# Add parent directories to path for imports
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '../../..')))
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '../..')))


class KATOFastAPIFixture:
    """Test fixture for FastAPI-based KATO architecture."""

    def __init__(self, processor_name: str = "test", use_docker: bool = True):
        """Initialize KATO FastAPI test fixture.

        Args:
            processor_name: Name for the processor
            use_docker: If True, create a Docker container. If False, expect existing service.
        """
        self.processor_name = processor_name
        self.use_docker = use_docker
        self.docker_client = None
        self.container = None
        self.container_name = None
        self.port = None
        self.base_url = None
        self.processor_id = self._generate_processor_id()  # Now used as node_id
        self.services_available = False
        self.session_id = None  # Will be created per test
        self.session_config = {}  # Session-specific configuration

        # Configure requests session with retry logic for resilience
        self.requests_session = requests.Session()
        retry_strategy = Retry(
            total=3,  # Total number of retries
            backoff_factor=0.5,  # Exponential backoff: 0.5s, 1s, 2s
            status_forcelist=[502, 503, 504],  # Retry on server errors
            allowed_methods=["GET", "POST", "DELETE", "PUT"]  # Retry safe methods
        )
        adapter = HTTPAdapter(max_retries=retry_strategy)
        self.requests_session.mount("http://", adapter)
        self.requests_session.mount("https://", adapter)

        if use_docker and HAS_DOCKER_PACKAGE:
            try:
                self.docker_client = docker.from_env()
            except Exception:
                print("Warning: Docker not available, will use existing service")
                self.use_docker = False
        elif use_docker and not HAS_DOCKER_PACKAGE:
            print("Warning: docker Python package not installed, will use existing service")
            self.use_docker = False

    def _generate_processor_id(self) -> str:
        """Generate a unique processor ID for complete test isolation."""
        timestamp = int(time.time() * 1000)
        unique = str(uuid.uuid4())[:8]
        clean_name = self.processor_name.replace(' ', '_').replace('-', '_').lower()

        # If the processor_name already starts with "test_", don't add another prefix
        if clean_name.startswith("test_"):
            return f"{clean_name}_{timestamp}_{unique}"
        else:
            return f"test_{clean_name}_{timestamp}_{unique}"

    def _find_available_port(self) -> int:
        """Find an available port for the container."""
        import socket
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            s.bind(('', 0))
            s.listen(1)
            port = s.getsockname()[1]
        return port

    def _discover_dynamic_port(self) -> Optional[int]:
        """Discover dynamically assigned port from saved port mappings or Docker."""
        # First try to read from saved ports file
        ports_file = Path(os.path.dirname(__file__)).parent.parent.parent / '.kato-ports.json'
        if ports_file.exists():
            try:
                with open(ports_file) as f:
                    port_data = json.load(f)
                # Try to use testing service first, then primary
                for service_name in ['testing', 'primary']:
                    if service_name in port_data.get('services', {}):
                        port = port_data['services'][service_name].get('port')
                        if port:
                            # Verify the service is actually running
                            try:
                                response = self.requests_session.get(f"http://localhost:{port}/health", timeout=1)
                                if response.status_code == 200:
                                    return port
                            except Exception:
                                continue
            except (json.JSONDecodeError, KeyError):
                pass

        # Try to discover using docker port command
        if HAS_DOCKER_PACKAGE:
            for container_name in ['kato-testing', 'kato-primary']:
                try:
                    result = subprocess.run(
                        ['docker', 'port', container_name, '8000'],
                        capture_output=True,
                        text=True,
                        timeout=2
                    )
                    if result.returncode == 0 and result.stdout:
                        # Parse output like "0.0.0.0:32768"
                        port_str = result.stdout.strip().split(':')[-1]
                        port = int(port_str)
                        # Verify the service is running
                        response = self.requests_session.get(f"http://localhost:{port}/health", timeout=1)
                        if response.status_code == 200:
                            return port
                except (subprocess.TimeoutExpired, ValueError, requests.exceptions.RequestException):
                    continue

        return None



    def _wait_for_ready(self, timeout: int = 30) -> bool:
        """Wait for the KATO service to be ready."""
        start_time = time.time()

        while time.time() - start_time < timeout:
            try:
                response = self.requests_session.get(f"{self.base_url}/health", timeout=2)
                if response.status_code == 200:
                    # Verify processor is responding
                    response = self.requests_session.get(f"{self.base_url}/status", timeout=2)
                    if response.status_code == 200:
                        return True
            except requests.exceptions.RequestException:
                pass
            time.sleep(1)

        return False

    def setup(self):
        """Set up KATO service for testing."""
        if self.use_docker and self.docker_client:
            # Create a new Docker container for this test
            self.port = self._find_available_port()
            self.container_name = f"kato-test-{self.processor_id}"
            self.base_url = f"http://localhost:{self.port}"

            try:
                # Check if kato:fastapi image exists
                try:
                    self.docker_client.images.get('kato:fastapi')
                except docker.errors.ImageNotFound:
                    print("Building kato:fastapi image...")
                    # Build the image
                    kato_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), '../../..'))
                    self.docker_client.images.build(
                        path=kato_dir,
                        dockerfile='Dockerfile.fastapi',
                        tag='kato:fastapi',
                        rm=True
                    )

                # Create and start container
                self.container = self.docker_client.containers.run(
                    'kato:fastapi',
                    name=self.container_name,
                    environment={
                        'SERVICE_NAME': 'kato-test',
                        'MONGO_BASE_URL': os.environ.get('MONGO_BASE_URL', 'mongodb://host.docker.internal:27017'),
                        'QDRANT_HOST': os.environ.get('QDRANT_HOST', 'host.docker.internal'),
                        'QDRANT_PORT': os.environ.get('QDRANT_PORT', '6333'),
                        'LOG_LEVEL': 'INFO',
                        'SESSION_TTL': '3600'
                    },
                    ports={'8000/tcp': self.port},
                    detach=True,
                    auto_remove=False,
                    network_mode='bridge'  # Use bridge network for host.docker.internal support
                )

                # Wait for service to be ready
                if self._wait_for_ready():
                    self.services_available = True
                    print(f"KATO container {self.container_name} ready at {self.base_url}")
                else:
                    raise TimeoutError("KATO container did not start within timeout")

            except Exception as e:
                print(f"Failed to create Docker container: {e}")
                # Fall back to using existing service
                self.use_docker = False

        if not self.use_docker and os.environ.get("KATO_BASE_URL"):
            # An explicit target (e.g. the isolated live-test stack) wins over
            # every discovery mechanism below.
            self.base_url = os.environ["KATO_BASE_URL"].rstrip("/")
            self.port = urlparse(self.base_url).port or 80
            try:
                response = self.requests_session.get(f"{self.base_url}/health", timeout=5)
                self.services_available = response.status_code == 200
            except requests.exceptions.RequestException:
                self.services_available = False
            if self.services_available:
                print(f"Using KATO service at {self.base_url} (KATO_BASE_URL)")
                self._ensure_session()
            else:
                print(f"KATO_BASE_URL={self.base_url} is not answering /health")
        elif not self.use_docker:
            # Use existing KATO service (for local development)
            # First try to discover dynamic ports
            discovered_port = self._discover_dynamic_port()
            if discovered_port:
                self.port = discovered_port
                self.base_url = f"http://localhost:{self.port}"
                self.services_available = True
                print(f"Using dynamically discovered KATO service at {self.base_url}")
                self._ensure_session()
            else:
                # Fall back to trying fixed ports - check 8000 first (single instance default)
                for port in [8000, 8001, 8002, 8003]:
                    self.base_url = f"http://localhost:{port}"
                    try:
                        # Check if service is running
                        response = self.requests_session.get(f"{self.base_url}/health", timeout=2)
                        if response.status_code == 200:
                            response.json()
                            self.services_available = True
                            self.port = port
                            print(f"Using existing KATO service at {self.base_url}")
                            # Create a persistent session for this test
                            self._ensure_session()
                            break
                    except requests.exceptions.RequestException:
                        continue

            if not self.services_available:
                print("\n" + "="*60)
                print("WARNING: No KATO services found!")
                print("Start a KATO FastAPI service with:")
                print("  docker compose -f docker compose.fastapi.yml up kato-testing")
                print("Or run locally with:")
                print("  PROCESSOR_ID=testing uvicorn kato.services.kato_fastapi:app")
                print("="*60 + "\n")

        # Primary endpoints use automatic session management
        # No need to explicitly create sessions

    def _ensure_session(self):
        """Create a session for testing with session-based configuration."""
        if self.session_id:
            return  # Session already created

        # Create a session with test-specific configuration
        # IMPORTANT: Direct endpoints use x-test-id header for isolation
        # The processor_id already has the correct "test_" prefix, so we use it directly
        session_data = {
            'node_id': self.processor_id,  # processor_id already has correct "test_" prefix
            'config': self.session_config  # Session-specific configuration
        }

        response = self.requests_session.post(f"{self.base_url}/sessions", json=session_data)
        response.raise_for_status()
        result = response.json()
        self.session_id = result['session_id']
        self.session_created = True


    def teardown(self):
        """Clean up KATO service after testing."""
        # Delete current session if it exists to prevent accumulation
        if self.session_id:
            try:
                # Clear all memory in the session
                response = self.requests_session.post(
                    f"{self.base_url}/sessions/{self.session_id}/clear-all"
                )
                response.raise_for_status()

                # Then delete the session
                response = self.requests_session.delete(f"{self.base_url}/sessions/{self.session_id}")
                response.raise_for_status()
            except Exception:
                pass  # Ignore errors during cleanup

        if self.use_docker and self.container:
            try:
                self.container.stop()
                self.container.remove()
                print(f"Removed container {self.container_name}")
            except Exception as e:
                print(f"Error removing container: {e}")

    def observe(self, data: dict[str, Any]) -> dict[str, Any]:
        """Send an observation to KATO using session endpoint for consistency."""
        if not self.services_available:
            pytest.skip("KATO services not available")

        # Ensure session exists
        self._ensure_session()

        # Use session-based endpoint to match learn method
        response = self.requests_session.post(f"{self.base_url}/sessions/{self.session_id}/observe", json=data)

        response.raise_for_status()
        result = response.json()

        # Transform response to match expected format for tests
        # V2 returns 'ok' but tests expect 'observed'
        status = result.get('status', 'observed')
        if status == 'ok' or status == 'okay':
            status = 'observed'

        return {
            'status': status,
            'auto_learned_pattern': result.get('auto_learned_pattern'),
            'processor_id': result.get('processor_id', self.processor_id),
            'time': result.get('time'),
            'unique_id': result.get('unique_id')
        }

    def get_stm(self) -> list[list[str]]:
        """Get the current short-term memory using session endpoint for consistency."""
        if not self.services_available:
            pytest.skip("KATO services not available")

        # Ensure session exists
        self._ensure_session()

        # Use session-based endpoint to match learn method
        response = self.requests_session.get(f"{self.base_url}/sessions/{self.session_id}/stm")

        response.raise_for_status()
        result = response.json()
        return result.get('stm', [])

    def get_short_term_memory(self) -> list[list[str]]:
        """Alias for get_stm for backward compatibility."""
        return self.get_stm()

    def get_predictions(self, unique_id: Optional[str] = None) -> list[dict]:
        """Get predictions using session endpoint for consistency."""
        if not self.services_available:
            pytest.skip("KATO services not available")

        # Ensure session exists
        self._ensure_session()

        # Use session-based endpoint to match other methods
        params = {}
        if unique_id:
            params['unique_id'] = unique_id

        response = self.requests_session.get(f"{self.base_url}/sessions/{self.session_id}/predictions", params=params)

        response.raise_for_status()
        result = response.json()
        return result.get('predictions', [])

    def get_predictions_response(self) -> dict[str, Any]:
        """The whole predictions response: the predictions, and the figures
        computed over their ensemble (future_potentials, chance_posterior,
        ends_here)."""
        if not self.services_available:
            pytest.skip("KATO services not available")

        self._ensure_session()
        response = self.requests_session.get(f"{self.base_url}/sessions/{self.session_id}/predictions")
        response.raise_for_status()
        return response.json()

    def learn(self) -> str:
        """Force learning of current short-term memory."""
        if not self.services_available:
            pytest.skip("KATO services not available")

        # Ensure session exists
        self._ensure_session()

        # Use session-based endpoint
        response = self.requests_session.post(f"{self.base_url}/sessions/{self.session_id}/learn", json={})

        # Handle insufficient data case (API returns 400 for empty STM)
        if response.status_code == 400:
            # Check if it's due to insufficient data
            try:
                error_data = response.json()
                detail = error_data.get('detail', '').lower()
                if 'insufficient' in detail or \
                   'at least' in detail or \
                   'empty stm' in detail or \
                   'cannot learn' in detail:
                    return ''  # Return empty string for insufficient STM
            except Exception:
                pass
            # Re-raise if it's a different error
            response.raise_for_status()

        # Normal case - expect 200 OK
        response.raise_for_status()
        result = response.json()

        # Check if learning was successful or had insufficient data
        if result.get('status') == 'insufficient_data':
            return ''  # Return empty string for insufficient STM

        return result.get('pattern_name', '')

    def clear_stm(self) -> str:
        """Clear short-term memory using session endpoint for consistency."""
        if not self.services_available:
            pytest.skip("KATO services not available")

        # Ensure session exists
        self._ensure_session()

        # Use session-based endpoint to match other methods
        response = self.requests_session.post(f"{self.base_url}/sessions/{self.session_id}/clear-stm", json={})

        response.raise_for_status()
        result = response.json()
        # Modern API returns {"status": "cleared"}
        if result.get('status') == 'cleared':
            return 'stm-cleared'
        return result.get('message', '')

    def clear_short_term_memory(self) -> str:
        """Alias for clear_stm for backward compatibility."""
        return self.clear_stm()

    def clear_all_memory(self, reset_genes: bool = True) -> str:
        """Clear all memory and optionally reset genes.

        Note: For complete isolation, we delete the session and create a new one
        with a new processor_id to ensure no pattern contamination.
        """
        if not self.services_available:
            pytest.skip("KATO services not available")

        # Delete current session if it exists
        if self.session_id:
            try:
                # First call clear-all to delete patterns
                response = self.requests_session.post(
                    f"{self.base_url}/sessions/{self.session_id}/clear-all"
                )
                response.raise_for_status()

                # Then delete the session
                response = self.requests_session.delete(f"{self.base_url}/sessions/{self.session_id}")
            except Exception:
                pass  # Ignore errors during cleanup

            # Reset session tracking
            self.session_id = None
            self.session_created = False

        # Generate a new processor_id for complete isolation
        self.processor_id = self._generate_processor_id()

        # Create a new session with the new processor_id
        self._ensure_session()

        if reset_genes:
            self.reset_genes_to_defaults()

        return 'all-cleared'

    def update_config(self, config: dict[str, Any]) -> str:
        """Update session configuration values.

        Uses the session configuration endpoint to update processor settings.

        Args:
            config: Configuration dictionary to update

        Returns:
            Status response
        """
        if not self.services_available:
            pytest.skip("KATO services not available")

        # Ensure session exists
        self._ensure_session()

        # Use session config endpoint
        response = self.requests_session.post(
            f"{self.base_url}/sessions/{self.session_id}/config",
            json={'config': config},
            timeout=5
        )

        if response.status_code == 200:
            result = response.json()
            # Update local session config for get_config compatibility
            self.session_config.update(config)
            return {'status': 'okay', 'message': result.get('message', 'config-updated')}

        # Log the error but don't fail - some tests may expect this
        print(f"Warning: Failed to update config: {response.status_code} - {response.text if hasattr(response, 'text') else ''}")
        return {'status': 'error', 'message': 'config-update-failed'}

    def update_genes(self, genes: dict[str, Any]) -> str:
        """DEPRECATED: Alias for update_config for backward compatibility."""
        return self.update_config(genes)

    def reset_config_to_defaults(self) -> str:
        """Reset configuration to default values."""
        default_config = {
            'max_pattern_length': 0,  # Disable auto-learning by default
            'recall_threshold': 0.1,
            'persistence': 5,
        }
        self.session_config = {}  # Clear session config to use defaults
        return self.update_config(default_config)

    def reset_genes_to_defaults(self) -> str:
        """DEPRECATED: Alias for reset_config_to_defaults for backward compatibility."""
        return self.reset_config_to_defaults()

    def set_recall_threshold(self, threshold: float) -> str:
        """Set the recall_threshold parameter.

        Updates session configuration with the new threshold.
        """
        if not 0.0 < threshold <= 1.0:
            raise ValueError(
                f"recall_threshold must be > 0.0 and <= 1.0, got {threshold}"
            )

        # Update session configuration with new threshold
        self._attempted_threshold = threshold
        return self.update_config({"recall_threshold": threshold})

    def supports_dynamic_threshold(self) -> bool:
        """Check if the service supports dynamic recall threshold changes."""
        # V2 now supports dynamic threshold changes
        return True

    def get_config(self) -> dict[str, Any]:
        """Get current session configuration values.

        Returns the current session configuration.
        """
        if not self.services_available:
            pytest.skip("KATO services not available")

        # Ensure session exists
        self._ensure_session()

        # For session-based configuration, return current session config
        # with defaults for missing values
        config = {
            'max_pattern_length': self.session_config.get('max_pattern_length', 0),
            'stm_mode': self.session_config.get('stm_mode', 'CLEAR'),
            'recall_threshold': self.session_config.get('recall_threshold', 0.1),
            'persistence': self.session_config.get('persistence', 5),
            'max_predictions': self.session_config.get('max_predictions', 100),
            'sort': self.session_config.get('sort_symbols', True),
        }

        return config

    def get_genes(self) -> dict[str, Any]:
        """DEPRECATED: Alias for get_config for backward compatibility."""
        return self.get_config()

    def observe_sequence(self, observations: list[dict[str, Any]],
                        learn_after_each: bool = False,
                        learn_at_end: bool = False,
                        clear_stm_between: bool = False) -> dict[str, Any]:
        """Observe a sequence of observations in bulk using session endpoint.

        Args:
            observations: List of observation dictionaries
            learn_after_each: Whether to learn after each observation
            learn_at_end: Whether to learn from final STM state
            clear_stm_between: Whether to clear STM between observations

        Returns:
            Dictionary with results of the bulk observation
        """
        if not self.services_available:
            pytest.skip("KATO services not available")

        # Ensure session exists
        self._ensure_session()

        # Use session-based bulk observation endpoint
        data = {
            'observations': observations,
            'learn_after_each': learn_after_each,
            'learn_at_end': learn_at_end,
            'clear_stm_between': clear_stm_between
        }

        response = self.requests_session.post(
            f"{self.base_url}/sessions/{self.session_id}/observe-sequence",
            json=data,
            timeout=10
        )
        response.raise_for_status()
        return response.json()

    def get_status(self) -> dict[str, Any]:
        """Get processor status."""
        if not self.services_available:
            pytest.skip("KATO services not available")

        # Use x-test-id header for isolation
        headers = {'x-test-id': self.processor_id}
        response = self.requests_session.get(f"{self.base_url}/status", headers=headers)
        response.raise_for_status()
        return response.json()

    def get_cognition_data(self) -> dict[str, Any]:
        """Get cognition data."""
        if not self.services_available:
            pytest.skip("KATO services not available")

        # Use x-test-id header for isolation
        headers = {'x-test-id': self.processor_id}
        response = self.requests_session.get(f"{self.base_url}/cognition-data", headers=headers)
        response.raise_for_status()
        result = response.json()
        return result.get('cognition_data', {})

    def get_percept_data(self) -> dict[str, Any]:
        """Get percept data."""
        if not self.services_available:
            pytest.skip("KATO services not available")

        # Use x-test-id header for isolation
        headers = {'x-test-id': self.processor_id}
        response = self.requests_session.get(f"{self.base_url}/percept-data", headers=headers)
        response.raise_for_status()
        result = response.json()
        return result.get('percept_data', {})

    def get_pattern(self, pattern_id: str) -> Optional[dict]:
        """Get pattern by ID."""
        if not self.services_available:
            pytest.skip("KATO services not available")

        # Use x-test-id header for isolation
        headers = {'x-test-id': self.processor_id}
        response = self.requests_session.get(f"{self.base_url}/pattern/{pattern_id}", headers=headers)
        if response.status_code == 404:
            return None
        response.raise_for_status()
        result = response.json()
        return result.get('pattern')

    def get_metrics(self) -> dict[str, Any]:
        """Get processor metrics."""
        if not self.services_available:
            pytest.skip("KATO services not available")

        # Use x-test-id header for isolation
        headers = {'x-test-id': self.processor_id}
        response = self.requests_session.get(f"{self.base_url}/metrics", headers=headers)
        response.raise_for_status()
        return response.json()

    def _get_actual_kb_id(self, node_id: str, base_id: Optional[str] = None) -> str:
        """The kb_id KATO stores this node's data under.

        Calls the production derivation (ProcessorManager._get_processor_id), so
        the fixtures can never drift from what KATO writes. base_id defaults to
        SERVICE_NAME, as in kato_fastapi.
        """
        from types import SimpleNamespace

        from kato.processors.processor_manager import ProcessorManager

        base = base_id if base_id is not None else os.environ.get("SERVICE_NAME", "kato")
        return ProcessorManager._get_processor_id(SimpleNamespace(base_processor_id=base), node_id)

    def _get_clickhouse_metadata_field(self, pattern_name: str, field: str) -> Optional[str]:
        """Read a single metadata field from the ClickHouse patterns_metadata sidecar.

        Per-pattern metadata (emotives, metadata, entropy, tf_vector) lives in
        ClickHouse as of the Redis → ClickHouse migration; frequency stays in
        Redis. Uses argMax(field, version) to get the latest value without
        depending on ReplacingMergeTree merge timing.

        Returns the raw stored string, or None if no row exists for the pattern.
        """
        clean_name = pattern_name[5:] if pattern_name.startswith('PTRN|') else pattern_name
        kb_id = self._get_actual_kb_id(self.processor_id)

        if field not in ("emotives", "metadata", "entropy", "normalized_entropy",
                         "global_normalized_entropy", "tf_vector"):
            raise ValueError(f"unknown patterns_metadata field {field!r}")
        query = (
            f"SELECT argMax({field}, version) FROM kato.patterns_metadata "
            "WHERE kb_id = {kb:String} AND name = {name:String} "
            "GROUP BY name FORMAT TabSeparatedRaw"
        )
        value = clickhouse_http(query, {"kb": kb_id, "name": clean_name}).rstrip("\n")
        if value == "":
            return None
        return value

    def get_redis_emotives(self, pattern_name: str) -> Optional[list[dict]]:
        """
        Get a pattern's emotives directly from storage (ClickHouse) for validation.

        Bypasses the API and knowledge_base layers to validate actual storage.
        (Named get_redis_* for historical reasons; emotives moved from Redis to
        the ClickHouse patterns_metadata sidecar.)

        Args:
            pattern_name: Pattern name (with or without PTRN| prefix)

        Returns:
            List of emotive dicts if the pattern has a metadata row, None otherwise
        """
        value = self._get_clickhouse_metadata_field(pattern_name, "emotives")
        if value is None:
            return None
        return json.loads(value)

    def get_redis_metadata(self, pattern_name: str) -> Optional[dict]:
        """
        Get a pattern's metadata directly from storage (ClickHouse) for validation.

        Bypasses the API and knowledge_base layers to validate actual storage.
        (Named get_redis_* for historical reasons; metadata moved from Redis to
        the ClickHouse patterns_metadata sidecar.)

        Args:
            pattern_name: Pattern name (with or without PTRN| prefix)

        Returns:
            Metadata dict if the pattern has a metadata row, None otherwise
        """
        value = self._get_clickhouse_metadata_field(pattern_name, "metadata")
        if value is None:
            return None
        return json.loads(value)

    def redis_has_metadata_keys(self, pattern_name: str) -> bool:
        """True if any legacy Redis emotives/metadata key exists for the pattern.

        After the ClickHouse migration these should always be absent — used to
        assert the migration left no per-pattern metadata in Redis. Frequency
        keys are intentionally NOT checked here (frequency stays in Redis).
        """
        clean_name = pattern_name[5:] if pattern_name.startswith('PTRN|') else pattern_name
        kb_id = self._get_actual_kb_id(self.processor_id)
        redis_client = endpoints_redis_client()
        return any(
            redis_client.exists(f"{kb_id}:{key_type}:{clean_name}")
            for key_type in ('emotives', 'metadata')
        )

    def get_redis_frequency(self, pattern_name: str) -> int:
        """
        Get frequency directly from Redis for validation.

        This bypasses the API and knowledge_base layers to validate actual storage.

        Args:
            pattern_name: Pattern name (with or without PTRN| prefix)

        Returns:
            Frequency count (0 if key doesn't exist)
        """
        # Strip PTRN| prefix if present
        clean_name = pattern_name[5:] if pattern_name.startswith('PTRN|') else pattern_name

        # Use the actual kb_id (with truncation if needed)
        kb_id = self._get_actual_kb_id(self.processor_id)

        # Connect to Redis
        redis_client = endpoints_redis_client()

        # Query frequency key
        freq_key = f"{kb_id}:frequency:{clean_name}"
        freq_value = redis_client.get(freq_key)

        if freq_value is None:
            return 0

        return int(freq_value)


# Pytest fixtures
@pytest.fixture(scope="function")
def kato_fastapi_fixture(request):
    """Pytest fixture for KATO FastAPI tests with complete isolation.

    Each test gets its own KATO container with isolated databases.
    """
    test_name = request.node.name if hasattr(request, 'node') else 'unknown'
    fixture = KATOFastAPIFixture(processor_name=test_name, use_docker=True)
    fixture.setup()
    yield fixture
    fixture.teardown()


@pytest.fixture(scope="function")
def kato_fastapi_existing(request):
    """Pytest fixture using existing KATO FastAPI service.

    For development/debugging with a pre-running service.
    """
    test_name = request.node.name if hasattr(request, 'node') else 'unknown'
    fixture = KATOFastAPIFixture(processor_name=test_name, use_docker=False)
    fixture.setup()

    # Clear memory before test
    if fixture.services_available:
        fixture.clear_all_memory()

    yield fixture
    # No teardown needed for existing service


# Main test fixture - uses existing FastAPI service
@pytest.fixture(scope="function")
def kato_fixture(request):
    """Main KATO test fixture - uses existing FastAPI service.

    This fixture expects a running KATO service at http://localhost:8000.
    Each test gets its own unique processor_id for isolation.
    """
    test_name = request.node.name if hasattr(request, 'node') else 'unknown'
    fixture = KATOFastAPIFixture(processor_name=test_name, use_docker=False)
    fixture.setup()

    # Clear memory before test
    if fixture.services_available:
        fixture.clear_all_memory()

    yield fixture

    # Teardown - critical for test isolation
    fixture.teardown()
