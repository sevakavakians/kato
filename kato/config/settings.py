"""
Centralized Configuration Management for KATO

This module provides a unified configuration system using Pydantic for validation
and type safety. All environment variables and configuration options are consolidated
here for easier management and documentation.
"""

import os
from pathlib import Path
from typing import Literal

from pydantic import AliasChoices, ConfigDict, Field, field_validator, model_validator
from pydantic_settings import BaseSettings

from kato.config.session_config import VALID_INDEXERS

# Why a start with PERSISTENCE set (or `learning.persistence` in a config file)
# fails: what to do instead.
PERSISTENCE_SETTING_REFUSED = (
    "PERSISTENCE is set. The emotives window is set per node: each node keeps "
    "its own maximum (1-100, default 5), set with POST "
    "/sessions/{session_id}/node-config. Unset PERSISTENCE to start KATO."
)


class ServiceConfig(BaseSettings):
    """Service-level configuration."""

    service_name: str = Field(
        'kato',
        json_schema_extra={'env': 'SERVICE_NAME'},
        description="Service name identifier"
    )

    model_config = ConfigDict(env_prefix='')


class LoggingConfig(BaseSettings):
    """Logging configuration."""

    log_level: Literal['DEBUG', 'INFO', 'WARNING', 'ERROR', 'CRITICAL'] = Field(
        'INFO',
        json_schema_extra={'env': 'LOG_LEVEL'},
        description="Logging level"
    )
    log_format: Literal['json', 'human'] = Field(
        'human',
        json_schema_extra={'env': 'LOG_FORMAT'},
        description="Log output format"
    )
    log_output: str = Field(
        'stdout',
        json_schema_extra={'env': 'LOG_OUTPUT'},
        description="Log output destination (stdout, stderr, or file path)"
    )

    @field_validator('log_level', mode='before')
    @classmethod
    def _log_level_any_case(cls, value):
        """Accept level names in any case (info, Info, INFO)."""
        return value.strip().upper() if isinstance(value, str) else value

    model_config = ConfigDict(env_prefix='')


class DatabaseConfig(BaseSettings):
    """Database configuration for ClickHouse, Redis and Qdrant."""

    # Qdrant settings - field names must match env vars
    QDRANT_HOST: str = Field(
        'localhost',
        description="Qdrant host address"
    )
    QDRANT_PORT: int = Field(
        6333,
        ge=1,
        le=65535,
        description="Qdrant port number"
    )
    QDRANT_GRPC_PORT: int = Field(
        6334,
        ge=1,
        le=65535,
        description="Qdrant gRPC port number"
    )

    @property
    def qdrant_host(self) -> str:
        return self.QDRANT_HOST

    @property
    def qdrant_port(self) -> int:
        return self.QDRANT_PORT

    @property
    def qdrant_grpc_port(self) -> int:
        return self.QDRANT_GRPC_PORT


    # Redis settings (optional, for caching and sessions)
    REDIS_URL: str | None = Field(
        None,
        description="Redis connection URL"
    )
    redis_host: str | None = Field(
        None,
        json_schema_extra={'env': 'REDIS_HOST'},
        description="Redis host (deprecated, use REDIS_URL)"
    )
    redis_port: int = Field(
        6379,
        json_schema_extra={'env': 'REDIS_PORT'},
        ge=1,
        le=65535,
        description="Redis port (deprecated, use REDIS_URL)"
    )
    redis_enabled: bool = Field(
        False,
        json_schema_extra={'env': 'REDIS_ENABLED'},
        description="Enable Redis caching"
    )

    @property
    def qdrant_url(self) -> str:
        """Get Qdrant connection URL."""
        scheme = "https" if self.QDRANT_HTTPS else "http"
        return f"{scheme}://{self.qdrant_host}:{self.qdrant_port}"

    @property
    def qdrant_grpc_url(self) -> str:
        """Get Qdrant gRPC connection URL."""
        return f"{self.qdrant_host}:{self.qdrant_grpc_port}"

    @property
    def redis_url(self) -> str | None:
        """Get Redis connection URL if enabled."""
        # Prefer REDIS_URL env var if set
        if self.REDIS_URL:
            url = self.REDIS_URL
            # Upgrade to TLS scheme if REDIS_TLS is enabled
            if self.REDIS_TLS and url.startswith("redis://"):
                url = "rediss://" + url[len("redis://"):]
            return url
        # Fallback to constructing from host/port for backwards compatibility
        if self.redis_enabled and self.redis_host:
            scheme = "rediss" if self.REDIS_TLS else "redis"
            return f"{scheme}://{self.redis_host}:{self.redis_port}/0"
        return None

    # ClickHouse settings (for hybrid architecture)
    CLICKHOUSE_HOST: str = Field(
        'localhost',
        description="ClickHouse host address"
    )
    CLICKHOUSE_PORT: int = Field(
        8123,
        ge=1,
        le=65535,
        description="ClickHouse HTTP port number"
    )
    CLICKHOUSE_DB: str = Field(
        'kato',
        description="ClickHouse database name"
    )
    CLICKHOUSE_USER: str = Field(
        'default',
        description="ClickHouse username"
    )
    CLICKHOUSE_PASSWORD: str | None = Field(
        None,
        description="ClickHouse password"
    )
    CLICKHOUSE_SECURE: bool = Field(
        False,
        description="Use HTTPS for ClickHouse connection"
    )

    # Redis TLS
    REDIS_TLS: bool = Field(
        False,
        description="Use TLS for Redis connection (upgrades redis:// to rediss:// scheme)"
    )

    # Redis socket timeouts. Without them a Redis that stops answering (paused,
    # partitioned, swapping) holds every request that touches it forever.
    REDIS_SOCKET_TIMEOUT: float = Field(
        30.0,
        gt=0,
        le=3600,
        description="Seconds to wait for a Redis reply before failing the command"
    )
    REDIS_SOCKET_CONNECT_TIMEOUT: float = Field(
        10.0,
        gt=0,
        le=3600,
        description="Seconds to wait for a new Redis connection before failing"
    )

    # Qdrant authentication
    QDRANT_API_KEY: str | None = Field(
        None,
        description="Qdrant API key for authentication"
    )
    QDRANT_HTTPS: bool = Field(
        False,
        description="Use HTTPS for Qdrant connection (auto-set by qdrant-client when api_key is provided; explicitly set False for local Docker)"
    )

    @property
    def clickhouse_host(self) -> str:
        return self.CLICKHOUSE_HOST

    @property
    def clickhouse_port(self) -> int:
        return self.CLICKHOUSE_PORT

    @property
    def clickhouse_db(self) -> str:
        return self.CLICKHOUSE_DB

    model_config = ConfigDict(env_prefix='')


class LearningConfig(BaseSettings):
    """Learning and pattern processing configuration."""

    max_pattern_length: int = Field(
        0,
        json_schema_extra={'env': 'MAX_PATTERN_LENGTH'},
        ge=0,
        description="Maximum pattern length (0 = unlimited)"
    )
    recall_threshold: float = Field(
        0.1,
        json_schema_extra={'env': 'RECALL_THRESHOLD'},
        gt=0.0,
        le=1.0,
        description=(
            "Minimum similarity threshold for pattern matching. Must be > 0: a "
            "threshold of 0 accepts every pattern regardless of similarity, which "
            "is never a useful setting and defeats candidate bounding."
        )
    )
    stm_mode: Literal['CLEAR', 'ROLLING'] = Field(
        'CLEAR',
        json_schema_extra={'env': 'STM_MODE'},
        description="Short-term memory mode: CLEAR (reset after auto-learn) or ROLLING (sliding window)"
    )

    @model_validator(mode='before')
    @classmethod
    def _no_server_persistence(cls, data):
        """Refuse a server-wide PERSISTENCE.

        The emotives window is a property of each node, not of the server: a
        node keeps its own maximum (default 5). A PERSISTENCE setting would
        otherwise be ignored without a word, and a deployment that set it would
        keep a different window from the one it asked for.
        """
        named = [k for k in os.environ if k.upper() == 'PERSISTENCE']
        if named or (isinstance(data, dict) and 'persistence' in data):
            raise ValueError(PERSISTENCE_SETTING_REFUSED)
        return data

    @field_validator('max_pattern_length')
    @classmethod
    def validate_pattern_length(cls, v):
        """Validate pattern length configuration."""
        if v < 0:
            raise ValueError("max_pattern_length must be non-negative")
        return v

    model_config = ConfigDict(env_prefix='')


class ProcessingConfig(BaseSettings):
    """Processing and prediction configuration."""

    indexer_type: str = Field(
        'VI',
        json_schema_extra={'env': 'INDEXER_TYPE'},
        description=(
            "Vector indexer. 'VI' (the only one) stores a node's vectors in its "
            "Qdrant collection and matches them by nearest-neighbour search."
        )
    )

    @field_validator('indexer_type')
    @classmethod
    def _indexer_exists(cls, value):
        """Refuse an indexer KATO does not have.

        Any other name used to be accepted and switched vector handling off:
        vectors were no longer indexed and every observe with a vector failed.
        """
        if value not in VALID_INDEXERS:
            raise ValueError(
                f"INDEXER_TYPE names {value!r}; supported: {', '.join(VALID_INDEXERS)}")
        return value

    max_predictions: int = Field(
        100,
        json_schema_extra={'env': 'MAX_PREDICTIONS'},
        ge=1,
        le=10000,
        description="Maximum number of predictions to return"
    )
    sort_symbols: bool = Field(
        True,
        description="Sort symbols alphabetically within events"
    )
    process_predictions: bool = Field(
        True,
        json_schema_extra={'env': 'PROCESS_PREDICTIONS'},
        description="Enable prediction processing"
    )
    use_token_matching: bool = Field(
        True,
        validation_alias=AliasChoices('use_token_matching', 'KATO_USE_TOKEN_MATCHING'),
        description="Use token-level matching (True) vs character-level matching (False)"
    )
    fuzzy_token_threshold: float = Field(
        0.0,
        validation_alias=AliasChoices('fuzzy_token_threshold', 'KATO_FUZZY_TOKEN_THRESHOLD'),
        description="Fuzzy token matching threshold (0.0-1.0, 0.0=disabled). Tokens above threshold are fuzzy matched."
    )
    rank_sort_algo: str = Field(
        'potential',
        json_schema_extra={'env': 'RANK_SORT_ALGO'},
        description="Metric to use for ranking predictions (potential, similarity, evidence, confidence, snr, etc.)"
    )

    model_config = ConfigDict(env_prefix='')


class PerformanceConfig(BaseSettings):
    """Performance optimization configuration."""

    use_fast_matching: bool = Field(
        True,
        validation_alias=AliasChoices('use_fast_matching', 'KATO_USE_FAST_MATCHING'),
        description="Use optimized fast matching algorithms"
    )
    connection_pool_size: int = Field(
        200,
        ge=1,
        le=1000,
        description=(
            "Max Redis connections per worker. Default 200 matches the value "
            "previously hardcoded in connection_manager.py."
        )
    )
    request_timeout: float = Field(
        30.0,
        ge=1.0,
        le=300.0,
        description=(
            "ClickHouse send/receive timeout in seconds. Default 30.0 matches "
            "the value previously hardcoded in connection_manager.py. Does not "
            "affect the Qdrant or Redis clients, which have their own timeouts."
        )
    )
    max_processors: int = Field(
        100,
        ge=1,
        le=100000,
        validation_alias=AliasChoices('max_processors', 'KATO_MAX_PROCESSORS'),
        description=(
            "Most nodes whose processor a worker keeps in memory; the least "
            "recently used is evicted beyond it (memory only, never stored data)."
        )
    )
    session_searcher_cache_size: int = Field(
        1024,
        ge=1,
        le=1000000,
        validation_alias=AliasChoices('session_searcher_cache_size', 'KATO_SESSION_SEARCHER_CACHE_SIZE'),
        description=(
            "Most sessions a processor keeps a configured pattern searcher for; "
            "the least recently used is dropped beyond it."
        )
    )

    model_config = ConfigDict(env_prefix='')


# Longest session TTL a client may ask for (create, extend) or configure.
SESSION_TTL_MAX = 86400


class SessionConfig(BaseSettings):
    """Session management configuration."""

    session_ttl: int = Field(
        3600,
        json_schema_extra={'env': 'SESSION_TTL'},
        ge=60,
        le=SESSION_TTL_MAX,
        description="Session time-to-live in seconds"
    )

    session_auto_extend: bool = Field(
        True,
        json_schema_extra={'env': 'SESSION_AUTO_EXTEND'},
        description="Automatically extend session TTL on each access (sliding window)"
    )

    model_config = ConfigDict(env_prefix='')


class Settings(BaseSettings):
    """Main settings class combining all configuration sections."""

    # Configuration sections
    service: ServiceConfig = Field(default_factory=ServiceConfig)
    logging: LoggingConfig = Field(default_factory=LoggingConfig)
    database: DatabaseConfig = Field(default_factory=DatabaseConfig)
    learning: LearningConfig = Field(default_factory=LearningConfig)
    processing: ProcessingConfig = Field(default_factory=ProcessingConfig)
    performance: PerformanceConfig = Field(default_factory=PerformanceConfig)
    session: SessionConfig = Field(default_factory=SessionConfig)

    # Environment and deployment
    environment: Literal['development', 'testing', 'production'] = Field(
        'development',
        json_schema_extra={'env': 'ENVIRONMENT'},
        description="Deployment environment"
    )
    debug: bool = Field(
        False,
        json_schema_extra={'env': 'DEBUG'},
        description="Enable debug mode"
    )
    config_file: Path | None = Field(
        None,
        validation_alias=AliasChoices('config_file', 'KATO_CONFIG_FILE'),
        description="Path to configuration file (YAML or JSON)"
    )

    @model_validator(mode='before')
    @classmethod
    def load_from_file(cls, values):
        """Load configuration from file if specified."""
        if isinstance(values, dict):
            config_file = values.get('config_file') or os.getenv('KATO_CONFIG_FILE')

            if config_file and os.path.exists(config_file):
                import json

                import yaml

                with open(config_file) as f:
                    if config_file.endswith('.json'):
                        file_config = json.load(f)
                    elif config_file.endswith(('.yml', '.yaml')):
                        file_config = yaml.safe_load(f)
                    else:
                        raise ValueError(f"Unsupported config file format: {config_file}")

                # Merge file config with environment variables (env vars take precedence)
                for key, value in file_config.items():
                    if key not in values or values[key] is None:
                        values[key] = value

        return values

    @field_validator('debug')
    @classmethod
    def set_debug_from_environment(cls, v, info):
        """Set debug mode based on environment."""
        if info.data.get('environment') == 'development':
            return True
        return v

    def validate_configuration(self) -> list[str]:
        """Validate configuration and return any warnings."""
        warnings = []

        if self.environment == 'production' and self.debug:
            warnings.append("Debug mode enabled in production environment")

        return warnings

    # NOTE: do NOT add env_file= here. pydantic-settings' DotEnvSettingsSource
    # enumerates every key in the file and forwards the ones it cannot match onto
    # this model; with extra='forbid' (the BaseSettings default) any key that is
    # not one of the fields above raises extra_forbidden. That crashed every
    # non-Docker start on REDIS_PERSISTENCE, a docker-compose-only variable.
    #
    # .env is loaded into os.environ by kato/env_loader.py instead. That is also
    # the only way the nested configs above (each built via default_factory and
    # reading os.environ independently) and the raw os.environ readers elsewhere
    # in kato/ can see it.
    #
    # extra stays 'forbid': it is what makes an unknown key in a KATO_CONFIG_FILE
    # YAML/JSON fail loudly in load_from_file() above.
    model_config = ConfigDict(
        env_prefix='',
        case_sensitive=False
    )


# Global settings instance
_settings: Settings | None = None


def redact_url(url: str | None) -> str | None:
    """A connection URL safe to log or return: any password becomes ***.

    redis://user:secret@host:6379/0 -> redis://user:***@host:6379/0. The
    scheme, user, host, port and path are kept, so the value still says
    which server and identity are configured.
    """
    if not url:
        return url
    from urllib.parse import urlsplit, urlunsplit

    try:
        parts = urlsplit(url)
    except ValueError:
        return "<unparseable URL>"
    if parts.password is None:
        return url
    host = parts.hostname or ""
    if ":" in host:  # IPv6 literal
        host = f"[{host}]"
    if parts.port is not None:
        host = f"{host}:{parts.port}"
    userinfo = f"{parts.username}:***" if parts.username else ":***"
    return urlunsplit((parts.scheme, f"{userinfo}@{host}", parts.path, parts.query, parts.fragment))


def redis_socket_options() -> dict[str, float]:
    """Socket timeouts for every Redis client KATO opens (REDIS_SOCKET_TIMEOUT,
    REDIS_SOCKET_CONNECT_TIMEOUT)."""
    database = get_settings().database
    return {
        "socket_timeout": database.REDIS_SOCKET_TIMEOUT,
        "socket_connect_timeout": database.REDIS_SOCKET_CONNECT_TIMEOUT,
    }


def get_settings() -> Settings:
    """Get global settings instance (singleton pattern)."""
    global _settings

    if _settings is None:
        _settings = Settings()

        # Log configuration warnings
        warnings = _settings.validate_configuration()
        if warnings:
            import logging
            logger = logging.getLogger(__name__)
            for warning in warnings:
                logger.warning(f"Configuration warning: {warning}")

    return _settings
