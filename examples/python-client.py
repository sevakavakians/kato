"""
KATO Python Client - Simple API Wrapper with Transparent Session Management

This is a complete Python client for the KATO API that can be copied into any project.
Sessions are handled automatically - one client instance equals one isolated KATO session.

Features:
- Automatic session creation and cleanup
- Session configuration per client; node configuration shared by a node's sessions
- Automatic session recreation when KATO answers that the session is gone,
  with configuration re-applied. The STM is not recovered: see Resilience below.
- Waits for KATO to come back when it cannot be reached, then retries
- Exponential backoff retry for transient failures
- Every KATO error raised as KATOError, with KATO's code, message and context

USAGE:
    from sample_kato_client import KATOClient, KATOError

    # Create client with auto-session creation
    client = KATOClient(
        base_url="http://localhost:8000",
        node_id="user123",
        max_pattern_length=10,
        stm_mode="ROLLING"
    )

    # Observe, learn, and predict (no session_id needed)
    client.observe(strings=["hello", "world"])
    client.learn()
    predictions = client.get_predictions()

    # Update this session's configuration
    client.update_session_config({
        'recall_threshold': 0.1,
        'max_predictions': 100
    })

    # A refused request names its problem
    try:
        client.update_session_config({'recal_threshold': 0.2})
    except KATOError as error:
        print(error.code, error.context['validation_errors'])
        # INVALID_CONFIGURATION {'recal_threshold': 'Not a session setting; did you mean recall_threshold?'}

    # Cleanup
    client.close()

    # Or use as context manager for auto-cleanup
    with KATOClient(base_url="http://localhost:8000", node_id="user123") as client:
        client.observe(strings=["hello", "world"])
        predictions = client.get_predictions()

Author: KATO Team
Version: 5.1.0 - get_vector(), list_vectors(), get_vector_count() and
    search_vectors() read a node's vectors
5.0.1 - a request KATO may already have applied is raised, not sent again:
    a POST whose answer is lost or times out, and a learn whose session expired
    after the pattern was stored
"""

import logging
import time
from typing import Any, Dict, List
from urllib.parse import quote, urljoin

import requests
from requests.adapters import HTTPAdapter
from urllib3.exceptions import MaxRetryError, NewConnectionError
from urllib3.util.retry import Retry

logger = logging.getLogger(__name__)


class KATOError(requests.HTTPError):
    """An error answer from KATO.

    KATO answers every error with one body:
    {"error": {"code": ..., "message": ..., "context": {...}}}. This exception
    carries those three, and the HTTP status:

        status_code: the HTTP status (404, 400, 503...)
        code: KATO's stable error code to branch on, such as
              SESSION_NOT_FOUND, INVALID_CONFIGURATION, VALIDATION_ERROR,
              VECTOR_DIMENSION_ERROR, STORAGE_ERROR or NOT_FOUND; None when the
              body is not KATO's (a proxy's error page, for example)
        message: the text for a person
        context: what the error is about, such as validation_errors,
                 session_id or expected_dimension ({} when empty)

    It is a requests.HTTPError, so `except requests.HTTPError` and
    `error.response` keep working.
    """

    def __init__(self, response: requests.Response):
        self.status_code = response.status_code
        self.code = None
        self.message = (response.text or '')[:500]
        self.context: Dict[str, Any] = {}
        try:
            body = response.json()
        except ValueError:
            body = None
        error = body.get('error') if isinstance(body, dict) else None
        if isinstance(error, dict):
            self.code = error.get('code')
            self.message = str(error.get('message') or self.message)
            context = error.get('context')
            self.context = context if isinstance(context, dict) else {}
        text = f"{self.status_code} {self.code or 'error'}: {self.message}"
        problems = self.context.get('validation_errors')
        if problems:
            text += f" {problems}"
        super().__init__(text, response=response)


class _NoResendRetry(Retry):
    """urllib3's Retry, except that a POST is not sent again after a read error.

    A read error (the answer timed out, or the connection dropped after the
    request went out) means KATO may already have applied the request. Every
    POST changes something (an observe adds to the STM, a learn counts a
    pattern), so sending it again could apply it twice: it is raised instead.
    GET, PUT and DELETE are retried after a read error as before. Every method
    is still retried when it could not connect, and on a 502, 503 or 504
    answer: a connection that failed sent nothing, and KATO's 503 means
    nothing was stored, so its retry is safe.
    """

    def increment(self, method=None, url=None, response=None, error=None,
                  _pool=None, _stacktrace=None):
        if (error is not None and method is not None and method.upper() == 'POST'
                and self._is_read_error(error)):
            raise error
        return super().increment(method=method, url=url, response=response, error=error,
                                 _pool=_pool, _stacktrace=_stacktrace)


class KATOClient:
    """
    Python client for KATO API with transparent session management and automatic recovery.

    This client provides a simple interface to KATO where sessions are handled
    automatically. One client instance = one isolated KATO session.

    Features:
        - Automatic session creation and cleanup
        - Session configuration per client; node configuration shared by a node's sessions
        - Automatic session recreation when KATO answers that the session is
          gone, with configuration re-applied (the STM is not recovered)
        - Waits for KATO to come back when it cannot be reached, then retries
        - Exponential backoff retry for transient failures
        - Errors raised as KATOError, with KATO's code, message and context

    Configuration Parameters:
        max_pattern_length: int (0+, default=0)
            - 0 = manual learning only
            - N > 0 = auto-learn after N observations

        persistence: int (1-100, default=the node maximum)
            - How many of each pattern's newest emotive entries predictions
              average, capped at the node maximum (update_node_config)

        recall_threshold: float (0.0-1.0, default=0.1)
            - Pattern matching threshold (0.1=permissive, 0.9=strict)

        stm_mode: str ('CLEAR' or 'ROLLING', default='CLEAR')
            - 'CLEAR': STM cleared after auto-learn
            - 'ROLLING': STM maintained as sliding window

        return_vector_search_results: bool (default=False)
            - Include request-local vector search diagnostics in responses

        max_predictions: int (1-10000, default=100)
            - Maximum number of predictions to return

        process_predictions: bool (default=True)
            - Whether to process predictions

        rank_sort_algo: str (default=None, KATO's default 'potential')
            - The prediction metric predictions are ranked by, such as
              'potential', 'similarity', 'tfidf_score' or 'evidence'

        Every other session setting (use_token_matching, filter_pipeline,
        potential_weights, ...) is set with update_session_config(). A key
        that is not a session setting is refused with a KATOError naming it.

        Node values (sort_symbols, vector_event_mode, vector_search_limit,
        max_persistence) are shared by every session of the node: set them
        with update_node_config(). A session config refuses them.

        auto_recreate_session: bool (default=True)
            - Recreate the session when KATO answers that it is gone
            - The recreated session gets the same configuration but starts
              with an empty STM

        max_session_recreate_attempts: int (default=3)
            - Maximum attempts to recreate session before failing
            - Uses exponential backoff: 0.5s, 1s, 2s

        reconnect_wait: float (default=60)
            - Seconds to wait for KATO to come back when a request cannot
              reach it, before retrying the request; 0 raises at once

    One Node Per Client:
        One client instance = one node, always. Methods take no node_id. To
        access several nodes, create one client per node:

            node0 = KATOClient(node_id="node0")
            node1 = KATOClient(node_id="node1")
            node0.get_pattern_count()  # Always uses node0
            node1.get_pattern_count()  # Always uses node1

    Configuration Updates:
        Use update_session_config() to change this session's configuration:

            client.update_session_config({'recall_threshold': 0.1})

        Updates are remembered by the client and re-applied if the session
        is recreated, so a recovered session keeps the same configuration.

    Errors:
        Every error answer from KATO is raised as KATOError (a
        requests.HTTPError) with KATO's `code`, `message` and `context`:

            try:
                client.observe(vectors=[[0.1, 0.2]])
            except KATOError as error:
                if error.code == 'VECTOR_DIMENSION_ERROR':
                    print(error.context['expected_dimension'])

    Not Covered By This Client:
        The WebSocket event stream (ws://<host>/ws/events) is not wrapped here.
        This client is built on `requests`, which cannot speak WebSocket; use
        `websockets` or `websocket-client` directly if you need event streaming.

    Resilience:
        The client is designed for long-running tasks and handles:
        - Session expiration: Auto-recreates the session and re-applies its
          configuration, then retries the request. Only a 404 that says the
          session is gone does this; a 404 for anything else (an unknown
          pattern or metric) is raised and the session is kept. A session
          that expired while a learn ran, after the pattern was stored
          (error.context.persisted), is raised too: sending the request again
          would learn it twice
        - KATO unreachable (restarting, or the network down): a request
          that could not connect never reached KATO, so the client waits up
          to reconnect_wait seconds for /health to answer and sends it again.
          The session lives in Redis and survives a KATO restart, so the
          retry uses the same session; if KATO lost it, the session recovery
          above takes over. Only a failure to connect waits: other
          connection errors are raised
        - Network failures: Retries with exponential backoff. A POST whose
          answer is lost or times out is raised, not sent again: KATO may have
          applied it, and an observe or learn sent twice applies twice
        - Transient errors: HTTP 502/503/504 automatic retry

        Session expiration loses the STM. The server discards an expired
        session's STM, so by the time the client sees the 404 there is
        nothing left to restore, and the recreated session starts empty.
        Anything observed but not yet learned is gone. For long runs, learn
        at natural boundaries or keep SESSION_AUTO_EXTEND on (the default)
        so an active session does not expire.

    Timeout Configuration:
        The timeout parameter controls how long to wait for server responses.

        Recommended values:
        - 30-60s: Standard workloads with small batches (<100 observations)
        - 120s: Training workloads with large batches (100-1000 observations)
        - 300s: Very large batches or slow database conditions

        Note: The server has SESSION_AUTO_EXTEND enabled, which means sessions
        automatically extend their TTL on every request. Long timeouts are safe
        and won't cause session expiration issues.

    Example:
        >>> # Long-running training with appropriate timeout
        >>> client = KATOClient(
        ...     base_url="http://localhost:8000",
        ...     node_id="level0_token_node",
        ...     timeout=120,  # 2 minutes for training workloads
        ...     max_pattern_length=10,
        ...     stm_mode="ROLLING",
        ...     auto_recreate_session=True  # Enabled by default
        ... )
        >>> # Even if session expires mid-training, client auto-recovers
        >>> for i in range(10000):
        ...     client.observe(strings=[f"token_{i}"])
        >>> client.learn()
        >>> predictions = client.get_predictions()
        >>> client.close()
    """

    def __init__(
        self,
        base_url: str = "http://localhost:8000",
        node_id: str = None,
        timeout: int = 120,
        metadata: Dict[str, Any] | None = None,
        ttl_seconds: int | None = None,
        # Configuration parameters with defaults from KATO settings
        max_pattern_length: int = 0,
        persistence: int | None = None,
        recall_threshold: float = 0.1,
        stm_mode: str = 'CLEAR',
        return_vector_search_results: bool = False,
        max_predictions: int = 100,
        process_predictions: bool = True,
        rank_sort_algo: str | None = None,
        # Retry configuration
        auto_recreate_session: bool = True,
        max_session_recreate_attempts: int = 3,
        reconnect_wait: float = 60
    ):
        """
        Initialize KATO client with automatic session creation.

        Args:
            base_url: Base URL of KATO service
            node_id: Node identifier (required for processor isolation)
            timeout: Request timeout in seconds (default: 120)
                    Recommended: 30-60s for standard workloads, 120s for training,
                    300s for very large batches or slow DB conditions
            metadata: Optional session metadata
            ttl_seconds: Session TTL in seconds (default: 3600)
            max_pattern_length: Auto-learn after N observations (0=manual, default: 0)
            persistence: Emotive entries predictions average (1-100, default: the node maximum)
            recall_threshold: Pattern matching threshold (0.0-1.0, default: 0.1)
            stm_mode: STM mode 'CLEAR' or 'ROLLING' (default: 'CLEAR')
            return_vector_search_results: Include vector search diagnostics
                    in responses (default: False)
            max_predictions: Max predictions to return (1-10000, default: 100)
            process_predictions: Enable prediction processing (default: True)
            rank_sort_algo: Metric predictions are ranked by, e.g. 'potential',
                    'similarity' or 'tfidf_score' (default: None, KATO's default)
            auto_recreate_session: Auto-recreate the session when KATO answers that
                    it is not found or expired (default: True). Other 404s are
                    raised without touching the session
            max_session_recreate_attempts: Max attempts to recreate session (default: 3)
            reconnect_wait: Seconds to wait for KATO to come back when a request
                    cannot connect, before sending it again (default: 60; 0 raises
                    at once)

        The configuration is sent with the session create request, so a
        configuration KATO refuses creates no session.

        Raises:
            ValueError: If node_id is not provided
            KATOError: If KATO refuses the session or its configuration
        """
        if node_id is None:
            raise ValueError("node_id is required for KATO client initialization")

        self.base_url = base_url.rstrip('/')
        self.timeout = timeout
        self.node_id = node_id
        self._http_session = requests.Session()

        # Retry configuration
        self.auto_recreate_session = auto_recreate_session
        self.max_session_recreate_attempts = max_session_recreate_attempts
        self.reconnect_wait = reconnect_wait

        # Store session creation parameters for recreation
        self._session_metadata = metadata or {}
        self._session_ttl_seconds = ttl_seconds
        self._session_config = {}

        # Configure retry strategy for resilience against transient failures.
        # A POST is not sent again after a read error: see _NoResendRetry.
        retry_strategy = _NoResendRetry(
            total=3,  # Total number of retries
            backoff_factor=0.5,  # Exponential backoff: 0.5s, 1s, 2s
            status_forcelist=[502, 503, 504],  # Retry on server errors
            allowed_methods=["GET", "POST", "DELETE", "PUT"]  # Retry safe methods
        )
        adapter = HTTPAdapter(max_retries=retry_strategy)
        self._http_session.mount("http://", adapter)
        self._http_session.mount("https://", adapter)

        # Build configuration
        config = {}
        if max_pattern_length != 0:
            config['max_pattern_length'] = max_pattern_length
        if persistence is not None:
            config['persistence'] = persistence
        if recall_threshold != 0.1:
            config['recall_threshold'] = recall_threshold
        if stm_mode != 'CLEAR':
            config['stm_mode'] = stm_mode
        if return_vector_search_results is not False:
            config['return_vector_search_results'] = return_vector_search_results
        if max_predictions != 100:
            config['max_predictions'] = max_predictions
        if process_predictions is not True:
            config['process_predictions'] = process_predictions
        if rank_sort_algo is not None:
            config['rank_sort_algo'] = rank_sort_algo

        # Store config for session recreation
        self._session_config = config

        # Guards against re-entering session recovery from the replay
        # observes inside _recreate_session_with_state_recovery()
        self._recovering = False

        # Auto-create session (bypass retry logic for initial creation)
        self._session_id = None
        self._create_session()

    def _create_session(self) -> None:
        """Create a new session with stored parameters."""
        session_data = {
            'node_id': self.node_id,
            'metadata': self._session_metadata,
        }
        if self._session_ttl_seconds is not None:
            session_data['ttl_seconds'] = self._session_ttl_seconds
        # The configuration goes with the create request: KATO checks it
        # before it makes the session, so a refused configuration leaves no
        # session behind.
        if self._session_config:
            session_data['config'] = self._session_config

        # Direct request without the session-recovery wrapper
        url = urljoin(self.base_url, '/sessions')
        response = self._send('POST', url, json=session_data, timeout=self.timeout)
        self._session_id = response.json()['session_id']

    def _send(self, method: str, url: str, **kwargs) -> requests.Response:
        """
        Send one request and raise KATOError for an error answer.

        A request that could not connect never reached KATO, so it is safe to
        send again: wait up to reconnect_wait seconds for KATO's /health to
        answer, then send it once more. Any other connection error is raised.
        """
        waited = False
        while True:
            try:
                response = self._http_session.request(method, url, **kwargs)
            except requests.ConnectionError as error:
                if (waited or not self.reconnect_wait
                        or not self._could_not_connect(error)
                        or not self._wait_for_kato(self.reconnect_wait)):
                    raise
                waited = True
                continue
            if response.status_code >= 400:
                raise KATOError(response)
            return response

    @staticmethod
    def _could_not_connect(error: requests.ConnectionError) -> bool:
        """Whether a connection error happened before the request was sent."""
        if isinstance(error, requests.exceptions.ConnectTimeout):
            return True
        reason = error.args[0] if error.args else None
        if isinstance(reason, MaxRetryError):
            reason = reason.reason
        return isinstance(reason, NewConnectionError)

    def _wait_for_kato(self, max_wait: float, check_interval: float = 2.0) -> bool:
        """Wait until KATO's /health answers 200, for at most max_wait seconds."""
        logger.warning("KATO at %s cannot be reached; waiting up to %ss for it to come back",
                       self.base_url, max_wait)
        url = urljoin(self.base_url, '/health')
        deadline = time.monotonic() + max_wait
        while time.monotonic() < deadline:
            try:
                if requests.get(url, timeout=5).status_code == 200:
                    logger.warning("KATO at %s is back; sending the request again", self.base_url)
                    return True
            except requests.RequestException:
                pass
            time.sleep(check_interval)
        logger.warning("KATO at %s did not come back within %ss", self.base_url, max_wait)
        return False

    def _recreate_session_with_state_recovery(self) -> None:
        """
        Recreate the session with the stored configuration.

        This is called automatically when KATO answers that the session is
        not found (it expired or was deleted). It also tries to copy the old
        session's STM across, but the old session already answered 404, so
        in practice there is no STM to read and the new session starts empty.
        """
        # Try to get current STM state before recreation. After a real expiry
        # this read also returns 404, so cached_stm stays None.
        cached_stm = None
        try:
            # Attempt direct GET without retry wrapper
            url = urljoin(self.base_url, f'/sessions/{self._session_id}/stm')
            response = self._http_session.get(url, timeout=self.timeout)
            if response.status_code == 200:
                stm_data = response.json()
                cached_stm = stm_data.get('stm', [])
        except Exception:
            # STM retrieval failed, will create fresh session
            pass

        # Create new session
        self._create_session()

        # Restore STM if we retrieved it.
        # self.observe() routes through _request, which can itself trigger
        # recovery on a 404 - set the re-entrancy flag so a failing replay
        # cannot recurse back into this method.
        if cached_stm:
            self._recovering = True
            try:
                # Replay observations to restore STM state
                for event in cached_stm:
                    self.observe(strings=event)
            except Exception:
                # STM restoration failed, continue with empty STM
                pass
            finally:
                self._recovering = False

    def _request(
        self,
        method: str,
        endpoint: str,
        data: Dict | None = None,
        params: Dict | None = None,
        **kwargs
    ) -> Dict[str, Any]:
        """
        Internal method to make HTTP requests with automatic session recreation.

        This method implements retry logic with session recreation on a session
        404 (see _is_session_not_found). If a session expires or is lost, it will:
        1. Recreate the session with the stored configuration
        2. Retry the original request against the new session
        The new session starts with an empty STM; see Resilience in the
        class docstring.

        Args:
            method: HTTP method (GET, POST, DELETE, etc.)
            endpoint: API endpoint path
            data: Request body data
            params: Query parameters
            **kwargs: Additional arguments for requests

        Returns:
            Response JSON as dictionary

        Raises:
            KATOError: On an error answer after all retry attempts (a
                requests.HTTPError carrying KATO's code, message and context)
            requests.ConnectionError: When KATO cannot be reached within
                reconnect_wait, or a connection is lost after sending
        """
        kwargs.setdefault('timeout', self.timeout)
        if data is not None:
            kwargs['json'] = data
        if params is not None:
            kwargs['params'] = params

        # Retry loop with session recreation
        for attempt in range(self.max_session_recreate_attempts):
            # Callers build `endpoint` by interpolating self._session_id, so the
            # id baked into it goes stale the moment a session is recreated.
            # Capture the current id each attempt so the retry below can rewrite it.
            session_id_at_request = self._session_id
            url = urljoin(self.base_url, endpoint.lstrip('/'))

            try:
                return self._send(method, url, **kwargs).json()

            except requests.HTTPError as e:
                # Recover only when KATO says the session is gone. Any other
                # 404 (a pattern or metric that does not exist, a path the
                # server does not serve) is the answer to the request: raise
                # it, and leave the session and its STM alone.
                if (e.response.status_code == 404 and self.auto_recreate_session
                        and not self._recovering
                        and self._is_session_not_found(e.response, session_id_at_request)
                        and not self._took_effect(e.response)):
                    # Don't retry session lifecycle operations - recreating a
                    # session to retry its own creation or deletion is nonsense.
                    # Match only those two shapes: POST /sessions and
                    # DELETE /sessions/{id}. A broader check would also swallow
                    # every session-scoped POST (observe, learn, clear-stm, ...),
                    # which is exactly what recovery exists for.
                    path_parts = endpoint.split('?')[0].strip('/').split('/')
                    is_session_create = (method == 'POST' and path_parts == ['sessions'])
                    is_session_delete = (
                        method == 'DELETE'
                        and len(path_parts) == 2
                        and path_parts[0] == 'sessions'
                    )
                    if is_session_create or is_session_delete:
                        raise

                    # Don't retry on last attempt
                    if attempt >= self.max_session_recreate_attempts - 1:
                        raise

                    # Recreate session and retry
                    try:
                        self._recreate_session_with_state_recovery()
                    except Exception:
                        # Session recreation failed, re-raise original error
                        raise e

                    # Point the endpoint at the new session. Session ids are
                    # UUIDs, so this substring swap cannot collide with any
                    # other part of the path.
                    if (session_id_at_request and self._session_id
                            and session_id_at_request in endpoint):
                        endpoint = endpoint.replace(
                            session_id_at_request, self._session_id
                        )

                    # Exponential backoff before retry
                    time.sleep(0.5 * (2 ** attempt))
                    continue  # Retry the request
                else:
                    # Not a session 404, or auto-recreate disabled: re-raise
                    raise

    @staticmethod
    def _took_effect(response: requests.Response) -> bool:
        """
        Whether a session 404 says the request already took effect.

        When the session expires or is deleted while a learn runs, KATO
        learns the pattern and then cannot save the session: it answers 404
        SESSION_NOT_FOUND naming what it stored in error.context.persisted.
        Sending the request again on a new session would learn it twice, so
        the 404 is raised to the caller instead.
        """
        try:
            error = response.json().get('error')
        except (ValueError, AttributeError):
            return False
        context = error.get('context') if isinstance(error, dict) else None
        return isinstance(context, dict) and bool(context.get('persisted'))

    @staticmethod
    def _is_session_not_found(response: requests.Response, session_id: str | None) -> bool:
        """
        Whether a 404 says the session itself is gone.

        KATO answers a missing or expired session with
        {"error": {"code": "SESSION_NOT_FOUND", "message", "context": {"session_id"}}}
        on every session path. Servers before 9.0 used two more bodies,
        still recognised here:
        - {"detail": {"code": "SESSION_NOT_FOUND", ...}} when the session
          expired while the request ran
        - {"detail": "Session <id> not found..."} from GET /sessions/{id}

        Every other 404 - an unknown pattern or metric, an unknown path, a
        body that is not JSON - is not about the session.

        Args:
            response: The 404 response
            session_id: The session id the request used

        Returns:
            True only for a session 404
        """
        try:
            body = response.json()
        except ValueError:
            return False
        if not isinstance(body, dict):
            return False

        error = body.get('error')
        if isinstance(error, dict) and error.get('code') == 'SESSION_NOT_FOUND':
            return True

        detail = body.get('detail')
        if isinstance(detail, dict):
            return detail.get('code') == 'SESSION_NOT_FOUND'
        return (isinstance(detail, str) and session_id is not None
                and detail.startswith(f"Session {session_id} not found"))

    # ========================================================================
    # Root Endpoint
    # ========================================================================

    def get_root_info(self) -> Dict[str, Any]:
        """
        Get root service information.

        Returns:
            Service information including version, uptime, architecture

        Example:
            >>> client = KATOClient()
            >>> info = client.get_root_info()
            >>> print(info['version'])
            '1.0.0'
        """
        return self._request('GET', '/')

    # ========================================================================
    # Session Management (Internal)
    # ========================================================================

    def get_session_info(self) -> Dict[str, Any]:
        """
        Get complete session information including configuration.

        This returns the ACTUAL session configuration that's being used,
        not the processor's default genes.

        Returns:
            Dictionary with:
            - session_id: Session identifier
            - node_id: Node this session is connected to
            - created_at: Session creation timestamp
            - expires_at: Session expiration timestamp
            - ttl_seconds: Remaining time to live
            - metadata: Session metadata
            - session_config: Current session configuration (THIS is what matters!)

        Example:
            >>> info = client.get_session_info()
            >>> print(info['session_config']['recall_threshold'])
            0.6  # This is the ACTUAL value being used
        """
        return self._request('GET', f'/sessions/{self._session_id}')

    def get_session_config(self) -> Dict[str, Any]:
        """
        Get the effective configuration for this client's session.

        This is the ACTUAL configuration being used for this session's
        operations: session overrides merged over the system defaults.

        Returns:
            Dictionary of session configuration parameters

        Example:
            >>> config = client.get_session_config()
            >>> print(config['recall_threshold'])
            0.6  # The value you set when creating the client
        """
        result = self._request('GET', f'/sessions/{self._session_id}/config')
        return result.get('config', {})

    def extend_session(self, ttl_seconds: int = 3600) -> Dict[str, Any]:
        """
        Extend session expiration time.

        Args:
            ttl_seconds: New TTL in seconds (default: 3600)

        Returns:
            Status response

        Example:
            >>> result = client.extend_session(ttl_seconds=7200)
        """
        return self._request('POST', f'/sessions/{self._session_id}/extend', params={'ttl_seconds': ttl_seconds})

    def check_session_exists(self) -> Dict[str, Any]:
        """
        Check if session exists without extending its TTL.

        This is useful for checking session status without triggering auto-extension.
        When SESSION_AUTO_EXTEND is enabled on the server, normal operations like
        get_stm() will extend the session TTL. Use this method to check expiration
        status without side effects.

        Returns:
            Dictionary with:
            - exists: Whether session exists in Redis
            - expired: Whether session has expired
            - session_id: The session identifier

        Example:
            >>> status = client.check_session_exists()
            >>> if status['expired']:
            ...     print("Session has expired!")
            >>> elif status['exists']:
            ...     print("Session is still active")
        """
        return self._request('GET', f'/sessions/{self._session_id}/exists')

    def get_active_session_count(self) -> Dict[str, Any]:
        """
        Get the number of active sessions on the server.

        Server-wide, not scoped to this client's node_id. The server caches
        this value briefly, so it may lag session creation/deletion by a
        few seconds.

        Returns:
            Result with active_session_count

        Example:
            >>> client.get_active_session_count()['active_session_count']
            3
        """
        return self._request('GET', '/sessions/count')

    def close(self) -> None:
        """
        Close the client and delete the session.

        This is called automatically when using the client as a context manager.

        Example:
            >>> client = KATOClient(node_id="user123")
            >>> # ... use client ...
            >>> client.close()
        """
        try:
            self._request('DELETE', f'/sessions/{self._session_id}')
        except Exception:
            pass  # Ignore errors during cleanup
        finally:
            self._http_session.close()

    # ========================================================================
    # Core KATO Operations
    # ========================================================================

    def observe(
        self,
        strings: List[str] | None = None,
        vectors: List[List[float]] | None = None,
        emotives: Dict[str, float] | None = None,
        metadata: Dict[str, Any] | None = None
    ) -> Dict[str, Any]:
        """
        Process an observation.

        Args:
            strings: List of string symbols to observe
            vectors: List of vector embeddings (1 to 65,536 dimensions; the first vector sent to a node sets its dimension)
            emotives: Emotional values as {emotion_name: value} (values -1.0 to 1.0)
            metadata: Pattern metadata as {key: value} (stored as unique string lists)

        Returns:
            Observation result with status, stm_length, time, etc.

        Example:
            >>> result = client.observe(
            ...     strings=["hello", "world"],
            ...     emotives={"happiness": 0.8, "arousal": 0.5},
            ...     metadata={"book": "title1", "chapter": "1"}
            ... )
            >>> print(result['stm_length'])
            1
        """
        data = {
            'strings': strings or [],
            'vectors': vectors or [],
            'emotives': emotives or {},
            'metadata': metadata or {}
        }
        return self._request('POST', f'/sessions/{self._session_id}/observe', data=data)

    def get_stm(self) -> Dict[str, Any]:
        """
        Get short-term memory.

        Returns:
            STM response with stm list and length

        Example:
            >>> stm_data = client.get_stm()
            >>> print(stm_data['stm'])
            [['hello', 'world'], ['foo', 'bar']]
        """
        return self._request('GET', f'/sessions/{self._session_id}/stm')

    def learn(self) -> Dict[str, Any]:
        """
        Learn a pattern from the current STM.

        Returns:
            Learn result with pattern_name and status

        Example:
            >>> result = client.learn()
            >>> print(result['pattern_name'])
            'PTRN|a1b2c3...'
        """
        return self._request('POST', f'/sessions/{self._session_id}/learn')

    def clear_stm(self) -> Dict[str, Any]:
        """
        Clear the short-term memory.

        Returns:
            Status response

        Example:
            >>> result = client.clear_stm()
            >>> print(result['status'])
            'cleared'
        """
        return self._request('POST', f'/sessions/{self._session_id}/clear-stm')

    def clear_all(self) -> Dict[str, Any]:
        """
        Clear ALL memory: this session's STM *and* the node's learned patterns.

        .. warning::
            This is destructive and node-scoped, not session-scoped. Long-term
            memory is shared by every session using the same node_id, so this
            wipes learned patterns for all of them - not just this client.
            Use clear_stm() if you only want to reset the current sequence.

        Returns:
            Status response with 'scope': 'all'

        Example:
            >>> client.clear_all()
            {'status': 'cleared', 'session_id': '...', 'scope': 'all'}
        """
        return self._request('POST', f'/sessions/{self._session_id}/clear-all')

    def finalize_training(self) -> Dict[str, Any]:
        """
        Pre-compute pattern metrics after training completes.

        Computes Shannon entropy and TF (term frequency) vectors for all
        patterns in this node's knowledge base. Call once after training
        is complete, before running predictions.

        Returns:
            Result with status, patterns_processed, time_ms, node_id, message

        Example:
            >>> result = client.finalize_training()
            >>> print(result['patterns_processed'])
            42
        """
        return self._request('POST', f'/sessions/{self._session_id}/finalize-training')

    def observe_sequence(
        self,
        observations: List[Dict[str, Any]],
        learn_after_each: bool = False,
        learn_at_end: bool = False,
        clear_stm_between: bool = False
    ) -> Dict[str, Any]:
        """
        Process multiple observations in sequence.

        Args:
            observations: List of observation dicts with strings/vectors/emotives/metadata
            learn_after_each: Whether to learn after each observation
            learn_at_end: Whether to learn from final STM state
            clear_stm_between: Whether to clear STM between observations (isolation)

        Returns:
            Sequence result with status, observations_processed, results, etc.

        Example:
            >>> result = client.observe_sequence(
            ...     observations=[
            ...         {'strings': ['A', 'B'], 'metadata': {'book': 'title1'}},
            ...         {'strings': ['C', 'D'], 'metadata': {'book': 'title2'}},
            ...         {'strings': ['E', 'F'], 'metadata': {'chapter': '1'}}
            ...     ],
            ...     learn_at_end=True
            ... )
            >>> print(result['observations_processed'])
            3
        """
        data = {
            'observations': observations,
            'learn_after_each': learn_after_each,
            'learn_at_end': learn_at_end,
            'clear_stm_between': clear_stm_between
        }
        return self._request('POST', f'/sessions/{self._session_id}/observe-sequence', data=data)

    def get_predictions(self, unique_id: str | None = None) -> Dict[str, Any]:
        """
        Get predictions based on the current STM, or those of one observation.

        Args:
            unique_id: The unique_id an observe answered with. Given, KATO
                returns the predictions that observation made, as stored for
                the session's TTL; an unknown or expired id raises KATOError
                (404). Omitted, KATO predicts from the current STM.

        Returns:
            Predictions response: the ranked `predictions` list (each with its
            pattern's `metadata`); `future_potentials`, the probability of each
            next event; `ends_here`, the probability that no event follows;
            `chance_posterior`, the probability that no learned pattern explains
            the STM better than chance; and `count`

        Example:
            >>> result = client.get_predictions()
            >>> for pred in result['predictions']:
            ...     print(pred['future'])
            >>> observed = client.observe(strings=['hello'])
            >>> then = client.get_predictions(unique_id=observed['unique_id'])
        """
        params = {'unique_id': unique_id} if unique_id is not None else None
        return self._request('GET', f'/sessions/{self._session_id}/predictions', params=params)

    # ========================================================================
    # Configuration Management
    # ========================================================================
    # NOTE: All methods operate on this client's node (self.node_id).
    # To access multiple nodes, create multiple KATOClient instances.

    def update_session_config(
        self,
        config: Dict[str, Any]
    ) -> Dict[str, Any]:
        """
        Update this session's configuration.

        Configuration changes affect this session immediately and persist
        across requests.

        Session settings:
            - max_pattern_length: int (0+) - Auto-learn after N observations
            - persistence: int (1-100) - Emotive entries predictions average (capped at the node maximum)
            - recall_threshold: float (0.0-1.0) - Pattern matching threshold
            - stm_mode: str - STM mode 'CLEAR' or 'ROLLING'
            - return_vector_search_results: bool - Include vector search diagnostics
            - max_predictions: int (1-10000) - Max predictions to return
            - process_predictions: bool - Enable prediction processing
            - use_token_matching: bool - Token-level vs character-level matching
            - fuzzy_token_threshold: float (0.0-1.0) - Fuzzy token matching threshold
            - rank_sort_algo: str - Metric predictions are ranked by
            - potential_weights: list of 11 numbers - Weights of potential's terms
            - affinity_emotive: str - Emotive the affinity metrics weight by
            - filter_pipeline and its parameters (jaccard_threshold,
              jaccard_min_overlap, minhash_*, bloom_false_positive_rate,
              max_candidates_per_stage)

        KATO refuses the whole update, applying nothing of it, when a key is
        not a session setting (a typo gets "did you mean ...?") or is a node
        or server value (sort_symbols, vector_event_mode, vector_search_limit:
        use update_node_config()). The KATOError has code
        INVALID_CONFIGURATION and names each key in
        error.context['validation_errors'].

        Accepted updates are merged into the configuration the client
        re-applies when it recreates an expired session, so the recovered
        session keeps them. A rejected update is not remembered.

        Args:
            config: Configuration parameters to update

        Returns:
            Status response

        Raises:
            KATOError: INVALID_CONFIGURATION when KATO refuses the update

        Example:
            >>> # Update recall threshold for this session
            >>> result = client.update_session_config({
            ...     'recall_threshold': 0.1,
            ...     'max_predictions': 100,
            ...     'process_predictions': True
            ... })
            >>> print(result['status'])
            'okay'

            >>> # Changes take effect immediately on next operation
            >>> predictions = client.get_predictions()  # Uses recall_threshold=0.1
        """
        data = {'config': config}
        result = self._request('POST', f'/sessions/{self._session_id}/config', data=data)
        # Remember the update only once the server has accepted it, so session
        # recreation re-applies it instead of reverting to constructor values.
        self._session_config = {**self._session_config, **config}
        return result

    def get_node_config(self) -> Dict[str, Any]:
        """The configuration of this session's node, shared by all its sessions.

        Returns max_persistence, sort_symbols, vector_event_mode and
        vector_search_limit as in effect, and `sources`: per field, 'node'
        when the node set it and 'default' when it uses the default.
        """
        return self._request('GET', f'/sessions/{self._session_id}/node-config')

    def update_node_config(self, config: Dict[str, Any]) -> Dict[str, Any]:
        """Set fields of the node's configuration; the fields not sent keep their value.

        These values shape what the node stores, so they apply to every session
        of the node and outlive this one. None resets a field to its default.

            - max_persistence: int (1-100, default 5) - Emotive entries each pattern keeps
            - sort_symbols: bool (default True) - Sort the symbols within each event.
              Event order is part of a pattern's name; character-level matching
              needs the observed order (False)
            - vector_event_mode: 'neighbors_plus_self' (default) or 'self_only'
            - vector_search_limit: int (1-100, default 3) - Nearest vectors per vector event

        Example:
            >>> client.update_node_config({'sort_symbols': False})
        """
        return self._request('POST', f'/sessions/{self._session_id}/node-config', data=config)

    def get_pattern(
        self,
        pattern_id: str
    ) -> Dict[str, Any]:
        """
        Get a specific pattern by ID from this client's node.

        Args:
            pattern_id: Pattern identifier, with or without the "PTRN|" prefix
                (e.g., "PTRN|a1b2c3..." or "a1b2c3...")

        Returns:
            {'pattern': {'status': 'okay', 'pattern': {...}}, 'node_id': kb_id}.
            The inner pattern holds name, pattern_data, length, frequency,
            emotives (a list, one dict per observation that carried emotives),
            metadata and retired.

        Example:
            >>> result = client.get_pattern("PTRN|abc123...")
            >>> result['pattern']['pattern']['frequency']
            1
        """
        params = {'node_id': self.node_id}
        return self._request('GET', f'/pattern/{pattern_id}', params=params)

    def get_pattern_count(self, flush: bool = True) -> Dict[str, Any]:
        """
        Get the number of patterns learned in this client's node.

        Pattern counts are node-scoped: long-term memory is shared by every
        session using the same node_id, so this is not limited to this
        client's session.

        Args:
            flush: Flush pending database writes before counting (default True).
                Set False for frequent polling where a count ~200ms stale is fine.

        Returns:
            Result with pattern_count and node_id

        Example:
            >>> client.observe(strings=['A'])
            >>> client.learn()
            >>> client.get_pattern_count()['pattern_count']
            1
        """
        params = {'node_id': self.node_id, 'flush': flush}
        return self._request('GET', '/patterns/count', params=params)

    def get_vector(self, name: str) -> Dict[str, Any]:
        """
        Get a vector's values by its name from this client's node.

        Args:
            name: Vector name as it appears in events, matches and patterns,
                with or without the "VCTR|" prefix

        Returns:
            {'vector': {'name', 'values', 'dimension', 'precision', 'normalized'},
            'state', 'node_id'}. precision is 'float64' when the values are
            exactly those observed; state is 'learned' or 'observed'.
            An unknown name raises KATOError (404).

        Example:
            >>> client.observe(vectors=[[0.1, 0.2]])
            >>> name = client.get_stm()['stm'][0][0]
            >>> client.get_vector(name)['vector']['values']
            [0.1, 0.2]
        """
        return self._request('GET', f"/vectors/{quote(name, safe='')}", params={'node_id': self.node_id})

    def get_vector_count(self) -> Dict[str, Any]:
        """
        Get the number of vectors learned in this client's node.

        Returns:
            Result with vector_count and node_id
        """
        return self._request('GET', '/vectors/count', params={'node_id': self.node_id})

    def list_vectors(self, limit: int = 100, cursor: str | None = None,
                     include_values: bool = False) -> Dict[str, Any]:
        """
        List the vectors learned in this client's node, one page at a time.

        Args:
            limit: Vectors per page (1-1000)
            cursor: next_cursor of the page before; None for the first page
            include_values: Return each vector's values

        Returns:
            Result with vectors, next_cursor (None on the last page) and node_id
        """
        params = {'node_id': self.node_id, 'limit': limit, 'include_values': include_values}
        if cursor is not None:
            params['cursor'] = cursor
        return self._request('GET', '/vectors', params=params)

    def search_vectors(self, vector: List[float], limit: int | None = None, max_distance: float | None = None,
                       exact: bool = False, include_values: bool = False) -> Dict[str, Any]:
        """
        Find the learned vectors nearest to `vector`, without observing it.

        Args:
            vector: The vector to compare with. Not stored, and not in the STM
            limit: How many nearest vectors to return at most (1-1000)
            max_distance: Return only vectors at this distance or nearer
            exact: Compare with every vector, not through an approximate index.
                Always so without limit
            include_values: Return each vector's values

        At least one of limit and max_distance is required.

        Returns:
            Result with matches (nearest first; each with name, rank, score and
            distance), metric, exact, truncated and node_id

        Example:
            >>> found = client.search_vectors([0.1, 0.2], limit=5, max_distance=0.3)
            >>> [(match['name'], match['distance']) for match in found['matches']]
        """
        if limit is None and max_distance is None:
            raise ValueError('give limit, max_distance or both')
        body: Dict[str, Any] = {'vector': vector, 'exact': exact, 'include_values': include_values}
        if limit is not None:
            body['limit'] = limit
        if max_distance is not None:
            body['max_distance'] = max_distance
        return self._request('POST', '/vectors/search', data=body, params={'node_id': self.node_id})

    def retire_patterns(self, pattern_ids: List[str]) -> Dict[str, Any]:
        """
        Hide patterns from this node's predictions without deleting them.

        Node-scoped and durable: every session of the node stops seeing them,
        and a learn of the same sequence does not bring them back. get_pattern()
        still returns them, marked retired. Undo with un_retire_patterns();
        erase for good with purge_patterns().

        Args:
            pattern_ids: 1 to 1000 pattern names, with or without "PTRN|"

        Returns:
            Result with requested, retired and already_retired

        Example:
            >>> client.retire_patterns([learned['pattern_name']])['retired']
            ['a1b2c3...']
        """
        return self._request('POST', f'/sessions/{self._session_id}/patterns/retire',
                             data={'pattern_ids': list(pattern_ids)})

    def un_retire_patterns(self, pattern_ids: List[str]) -> Dict[str, Any]:
        """
        Make retired patterns visible and learnable again.

        Args:
            pattern_ids: 1 to 1000 pattern names, with or without "PTRN|"

        Returns:
            Result with requested, un_retired and not_retired
        """
        return self._request('POST', f'/sessions/{self._session_id}/patterns/un-retire',
                             data={'pattern_ids': list(pattern_ids)})

    def purge_patterns(self, pattern_ids: List[str] | None = None) -> Dict[str, Any]:
        """
        Permanently erase retired patterns from this node. There is no undo.

        Only retired patterns can be purged. Each one's rows are deleted and its
        share of the node's counters subtracted; its tombstone stays, so the
        sequence is not re-learned unless it is un-retired first. A purge
        interrupted part way answers status 'partial' with a reason per failed
        id, and calling it again continues it.

        Args:
            pattern_ids: Retired pattern names to purge (up to 1000); None
                purges every retired pattern of the node

        Returns:
            Result with status, purged, failed and remaining
        """
        data = {'pattern_ids': list(pattern_ids)} if pattern_ids is not None else {}
        return self._request('POST', f'/sessions/{self._session_id}/patterns/purge', data=data)

    def get_percept_data(self) -> Dict[str, Any]:
        """
        Get current percept data for this client's session.

        Returns:
            Percept data

        Example:
            >>> result = client.get_percept_data()
            >>> print(result['percept_data'])
        """
        return self._request('GET', f'/sessions/{self._session_id}/percept-data')

    def get_cognition_data(self) -> Dict[str, Any]:
        """
        Get current cognition data for this client's session.

        Returns:
            Cognition data

        Example:
            >>> result = client.get_cognition_data()
            >>> print(result['cognition_data'])
        """
        return self._request('GET', f'/sessions/{self._session_id}/cognition-data')

    # ========================================================================
    # Symbols
    # ========================================================================

    def get_symbol_affinities(self) -> Dict[str, Any]:
        """
        Get cumulative emotive affinity for every symbol in this node's KB.

        Affinity is a running sum of averaged emotive values, accumulated each
        time a pattern containing the symbol is learned with emotives.

        Returns:
            Result with affinities (symbol -> affinity) and node_id

        Example:
            >>> client.get_symbol_affinities()['affinities']
            {'A': {'joy': 0.8}, 'B': {'joy': 0.4}}
        """
        params = {'node_id': self.node_id}
        return self._request('GET', '/symbols/affinity', params=params)

    def get_symbol_stats(self) -> Dict[str, Any]:
        """
        Get frequency and pattern member frequency (PMF) for every symbol
        in this node's knowledge base.

        Returns:
            Result with symbols (symbol -> stats) and node_id

        Example:
            >>> client.get_symbol_stats()['symbols']['A']
            {'frequency': 3, 'pattern_member_frequency': 2}
        """
        params = {'node_id': self.node_id}
        return self._request('GET', '/symbols/stats', params=params)

    def get_symbol_affinity(self, symbol: str) -> Dict[str, Any]:
        """
        Get cumulative emotive affinity for a single symbol.

        Args:
            symbol: Symbol name. Any symbol is safe, including ones
                containing '|' or '/' (e.g. 'VCTR|abc123', 'a/b') - the
                value is URL-encoded for you.

        Returns:
            Result with symbol, affinity and node_id

        Example:
            >>> client.get_symbol_affinity('A')['affinity']
            {'joy': 0.8}
        """
        params = {'node_id': self.node_id}
        return self._request(
            'GET', f'/symbols/{quote(symbol, safe="")}/affinity', params=params
        )

    # ========================================================================
    # Monitoring and Metrics
    # ========================================================================

    def get_concurrency_stats(self) -> Dict[str, Any]:
        """
        Get request concurrency metrics for the service.

        Server-wide, not scoped to this client's node or session.

        Returns:
            Concurrency metrics

        Example:
            >>> stats = client.get_concurrency_stats()
        """
        return self._request('GET', '/concurrency')

    def get_cache_stats(self) -> Dict[str, Any]:
        """
        Get the statistics of KATO's in-process caches and the monitor's health.

        Returns:
            cache_performance (each cache's counters, per worker and in
            total) and cache_health (the monitor's status)

        Example:
            >>> stats = client.get_cache_stats()
            >>> print(stats['cache_performance'])
        """
        return self._request('GET', '/cache/stats')

    def invalidate_cache(self) -> Dict[str, Any]:
        """
        Clear every worker's caches (symbol tables and session searchers).

        With Redis, every worker drops its caches at its next flush, within
        applies_within_seconds (status 'scheduled', scope 'cluster'). Without
        Redis, the worker that answers drops its own at once (status
        'applied', scope 'worker').

        Returns:
            Result with status, scope, generation and applies_within_seconds

        Example:
            >>> result = client.invalidate_cache()
            >>> print(result['generation'])
        """
        return self._request('POST', '/cache/invalidate')

    def get_distributed_stm_stats(self) -> Dict[str, Any]:
        """
        Get distributed STM performance statistics and health.

        Returns:
            Distributed STM stats

        Example:
            >>> stats = client.get_distributed_stm_stats()
            >>> print(stats['status'])
        """
        return self._request('GET', '/distributed-stm/stats')

    def get_metrics(self) -> Dict[str, Any]:
        """
        Get comprehensive metrics including system resources and performance.

        Returns:
            Comprehensive metrics including sessions, performance, resources, databases

        Example:
            >>> metrics = client.get_metrics()
            >>> print(metrics['performance']['total_requests'])
        """
        return self._request('GET', '/metrics')

    def get_stats(self, minutes: int = 10) -> Dict[str, Any]:
        """
        Get time-series statistics for the last N minutes.

        Args:
            minutes: Number of minutes of history, 1 to 1440 (default: 10)

        Returns:
            Time-series statistics

        Example:
            >>> stats = client.get_stats(minutes=30)
            >>> print(stats['time_series'])
        """
        return self._request('GET', '/stats', params={'minutes': minutes})

    def get_metric_history(self, metric_name: str, minutes: int = 10) -> Dict[str, Any]:
        """
        Get time series data for a specific metric.

        Args:
            metric_name: Name of metric (e.g., 'cpu_percent', 'memory_percent')
            minutes: Number of minutes of history, 1 to 1440 (default: 10)

        Returns:
            Metric history with statistics and data points

        Raises:
            KATOError: NOT_FOUND (404) for a metric KATO does not know; its
                message lists the known ones

        Example:
            >>> history = client.get_metric_history('cpu_percent', minutes=30)
            >>> print(history['statistics']['avg'])
        """
        return self._request('GET', f'/metrics/{metric_name}', params={'minutes': minutes})

    def get_connection_pools_status(self) -> Dict[str, Any]:
        """
        Get connection pool health and statistics.

        Returns:
            Connection pool status for database services

        Example:
            >>> status = client.get_connection_pools_status()
            >>> print(status['health'])
        """
        return self._request('GET', '/connection-pools')

    def get_prometheus_metrics(self) -> str:
        """
        Get metrics in Prometheus text exposition format.

        Unlike every other method here this returns a raw string, not a dict,
        because the endpoint serves text/plain rather than JSON. The route is
        registered with include_in_schema=False, so it does not appear in
        /docs or openapi.json.

        Returns:
            Prometheus exposition text

        Example:
            >>> print(client.get_prometheus_metrics()[:80])
            # HELP kato_requests_total ...
        """
        url = urljoin(self.base_url, 'metrics-prom')
        return self._send('GET', url, timeout=self.timeout).text

    # ========================================================================
    # Health and Status
    # ========================================================================

    def health_check(self) -> Dict[str, Any]:
        """
        Check service health.

        Returns:
            Health status with processor status, uptime, active sessions

        Example:
            >>> health = client.health_check()
            >>> print(health['status'])
            'healthy'
        """
        return self._request('GET', '/health')

    def get_status(self) -> Dict[str, Any]:
        """
        Get overall system status including session statistics.

        Returns:
            System status with sessions, processors, uptime

        Example:
            >>> status = client.get_status()
            >>> print(status['sessions'])
        """
        return self._request('GET', '/status')

    def __enter__(self):
        """Context manager entry."""
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        """Context manager exit - close session and cleanup."""
        self.close()


# ============================================================================
# Example Usage
# ============================================================================

if __name__ == "__main__":
    # Example 1: Basic workflow with context manager
    print("=== Example 1: Basic Workflow (Context Manager) ===")
    with KATOClient(
        base_url="http://localhost:8000",
        node_id="user123",
        max_pattern_length=5,
        recall_threshold=0.5,
        stm_mode="ROLLING",
        metadata={"user": "Alice", "app": "demo"}
    ) as client:
        print(f"Created session: {client._session_id}")

        # Observe with metadata
        obs1 = client.observe(
            strings=["hello", "world"],
            metadata={"book": "Alice in Wonderland", "chapter": "1"}
        )
        print(f"Observed: {obs1['stm_length']} events in STM")

        obs2 = client.observe(
            strings=["foo", "bar"],
            metadata={"book": "Alice in Wonderland", "chapter": "2"}
        )
        print(f"Observed: {obs2['stm_length']} events in STM")

        # Learn pattern
        learn_result = client.learn()
        print(f"Learned pattern: {learn_result['pattern_name']}")

        # Finalize training (pre-computes entropy/TF metrics for faster predictions)
        finalize_result = client.finalize_training()
        print(f"Finalized: {finalize_result['patterns_processed']} patterns in {finalize_result['time_ms']}ms")

        # Clear and observe again
        client.clear_stm()
        obs3 = client.observe(strings=["hello", "world"])

        # Get predictions
        predictions = client.get_predictions()
        print(f"Got {predictions['count']} predictions")

    print("Session auto-deleted on exit\n")

    # Example 2: Manual cleanup
    print("=== Example 2: Manual Cleanup ===")
    client = KATOClient(
        base_url="http://localhost:8000",
        node_id="user456"
    )

    client.observe(strings=["A", "B"])
    client.observe(strings=["C", "D"])
    client.learn()

    # Manual cleanup
    client.close()
    print("Session manually deleted\n")

    # Example 3: Bulk sequence processing
    print("=== Example 3: Bulk Sequence Processing ===")
    client = KATOClient(
        base_url="http://localhost:8000",
        node_id="user789"
    )

    result = client.observe_sequence(
        observations=[
            {'strings': ['A', 'B'], 'metadata': {'source': 'dataset1'}},
            {'strings': ['C', 'D'], 'metadata': {'source': 'dataset2'}},
            {'strings': ['E', 'F'], 'metadata': {'source': 'dataset1', 'tag': 'important'}}
        ],
        learn_at_end=True
    )
    print(f"Processed {result['observations_processed']} observations")
    print(f"Final STM length: {result['final_stm_length']}")

    client.close()

    # Example 4: Monitoring
    print("\n=== Example 4: Monitoring ===")
    client = KATOClient(
        base_url="http://localhost:8000",
        node_id="monitor_node"
    )

    health = client.health_check()
    print(f"Health: {health['status']}")

    metrics = client.get_metrics()
    print(f"Total requests: {metrics.get('performance', {}).get('total_requests', 0)}")

    client.close()

    # Example 5: Configuration updates
    print("\n=== Example 5: Dynamic Configuration Updates ===")
    client = KATOClient(
        base_url="http://localhost:8000",
        node_id="config_demo",
        recall_threshold=0.5,  # Initial config
        max_predictions=50
    )

    # Observe and learn some patterns
    client.observe(strings=["hello", "world"])
    client.observe(strings=["foo", "bar"])
    client.learn()

    # Update configuration dynamically
    print("Updating session configuration...")
    config_result = client.update_session_config({
        'recall_threshold': 0.1,  # More permissive matching
        'max_predictions': 100,   # More predictions
        'process_predictions': True
    })
    print(f"Config updated: {config_result['status']}")

    # New config takes effect immediately
    client.clear_stm()
    client.observe(strings=["hello", "world"])
    predictions = client.get_predictions()  # Uses new recall_threshold=0.1
    print(f"Got {predictions['count']} predictions with new config")

    client.close()

    print("\nAll examples completed!")
