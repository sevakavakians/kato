"""
Vector Database Configuration Module for KATO

This module provides configuration management for vector database backends,
supporting multiple implementations with various optimization options.
"""

import json
import logging
import os
from dataclasses import asdict, dataclass, field, fields
from typing import Any, Literal

logger = logging.getLogger('kato.config.vectordb')

# Type definitions for configuration options
# Qdrant is the only vector store KATO implements.
VectorDBBackend = Literal["qdrant"]
SUPPORTED_BACKENDS = ("qdrant",)
QuantizationType = Literal["none", "scalar", "product", "binary"]
SimilarityMetric = Literal["euclidean", "cosine", "dot", "manhattan"]

# Keys a vector config file may not set, each with why: KATO never read them.
# A file that sets one stops KATO at startup, so no deployment runs on a value
# it believes is in force and is not.
REMOVED_VECTOR_SETTINGS = {
    'index': ("not a setting: each node's Qdrant collection is created with HNSW "
              "m=16, ef_construct=128, full_scan_threshold=10000"),
    'vector_dim': ("not a setting: the first vector a node receives sets its "
                   "dimension, 1 to 65,536"),
}


class VectorConfigError(ValueError):
    """The vector configuration cannot be used, so KATO does not start on it.

    Raised for a KATO_VECTOR_CONFIG_FILE that is missing, cannot be parsed or
    sets a key KATO does not know, and for a configuration (from the file or
    the environment) that fails validation. KATO never replaces a
    configuration it was given with defaults.
    """


class RemovedVectorSettingError(VectorConfigError):
    """A vector config file sets a key in REMOVED_VECTOR_SETTINGS."""


@dataclass
class QuantizationConfig:
    """Configuration for vector quantization"""
    enabled: bool = False
    type: QuantizationType = "scalar"
    parameters: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self):
        # Set default parameters based on quantization type
        if self.type == "scalar" and not self.parameters:
            self.parameters = {
                "type": "int8",
                "quantile": 0.99,
                "always_ram": False
            }
        elif self.type == "product" and not self.parameters:
            self.parameters = {
                "compression": "x16",
                "always_ram": False
            }
        elif self.type == "binary" and not self.parameters:
            self.parameters = {
                "always_ram": True
            }



@dataclass
class CacheConfig:
    """A config file's `cache` section.

    Nothing reads it: vector searches are not cached (see VectorSearchEngine).
    It is still accepted so that existing config files keep loading.
    """
    enabled: bool = True
    backend: Literal["redis", "memory"] = "redis"
    size: int = 10000  # Number of vectors to cache
    ttl: int = 3600  # Time to live in seconds
    host: str = "localhost"
    port: int = 6379

    def get_redis_url(self) -> str:
        """Get Redis connection URL"""
        return f"redis://{self.host}:{self.port}/0"


@dataclass
class GPUConfig:
    """Configuration for GPU acceleration"""
    enabled: bool = False
    device_ids: list = field(default_factory=lambda: [0])  # GPU device IDs
    force_half_precision: bool = False  # Use FP16 for memory efficiency
    indexing: bool = True  # Use GPU for index building
    search: bool = True  # Use GPU for search operations


@dataclass
class QdrantConfig:
    """Qdrant-specific configuration"""
    host: str = "localhost"
    port: int = 6333
    grpc_port: int = 6334
    collection_name: str = "kato_vectors"
    vector_size: int = 512
    distance: SimilarityMetric = "euclidean"
    on_disk_payload: bool = True
    api_key: str | None = None
    https: bool = False
    optimizers: dict[str, Any] = field(default_factory=lambda: {
        "deleted_threshold": 0.2,
        "vacuum_min_vector_number": 1000,
        "default_segment_number": 4,
        "max_segment_size": 500000,
        "memmap_threshold": 20000,
        "indexing_threshold": 10000,
        "flush_interval_sec": 5,
        "max_optimization_threads": 1
    })

    def get_url(self) -> str:
        """Get Qdrant connection URL"""
        scheme = "https" if self.https else "http"
        return f"{scheme}://{self.host}:{self.port}"

    def get_grpc_url(self) -> str:
        """Get Qdrant gRPC connection URL"""
        return f"{self.host}:{self.grpc_port}"


@dataclass
class VectorDBConfig:
    """Main vector database configuration"""
    backend: VectorDBBackend = "qdrant"
    similarity_metric: SimilarityMetric = "euclidean"

    # Backend-specific configurations
    qdrant: QdrantConfig = field(default_factory=QdrantConfig)

    # Optimization configurations
    gpu: GPUConfig = field(default_factory=GPUConfig)
    quantization: QuantizationConfig = field(default_factory=QuantizationConfig)
    cache: CacheConfig = field(default_factory=CacheConfig)

    # Performance tuning
    search_timeout: float = 10.0  # Search timeout in seconds
    connection_pool_size: int = 10  # Connection pool size

    # Feature flags
    enable_filtering: bool = True  # Enable metadata filtering
    enable_payload: bool = True  # Store additional payload with vectors
    enable_async: bool = True  # Use async operations where possible
    auto_create_collection: bool = True  # Auto-create collections if missing

    def to_dict(self) -> dict[str, Any]:
        """Convert configuration to dictionary"""
        return asdict(self)

    @classmethod
    def from_dict(cls, config_dict: dict[str, Any]) -> 'VectorDBConfig':
        """Create configuration from dictionary.

        Raises:
            RemovedVectorSettingError: If it sets a key in REMOVED_VECTOR_SETTINGS.
        """
        if not isinstance(config_dict, dict):
            raise VectorConfigError(
                f"A vector config file holds one mapping of settings, not "
                f"{type(config_dict).__name__}.")
        config_dict = dict(config_dict)
        removed = sorted(k for k in config_dict if k in REMOVED_VECTOR_SETTINGS)
        if removed:
            listed = "; ".join(f"{k} ({REMOVED_VECTOR_SETTINGS[k]})" for k in removed)
            raise RemovedVectorSettingError(
                f"The vector config file sets keys KATO does not read. "
                f"Remove them to start KATO: {listed}.")
        unknown = _unknown_keys(config_dict)
        if unknown:
            raise VectorConfigError(
                f"The vector config file sets keys KATO does not know: "
                f"{', '.join(unknown)}. Remove or correct them to start KATO.")
        # Handle nested dataclass fields
        if 'qdrant' in config_dict and isinstance(config_dict['qdrant'], dict):
            config_dict['qdrant'] = QdrantConfig(**config_dict['qdrant'])
        if 'gpu' in config_dict and isinstance(config_dict['gpu'], dict):
            config_dict['gpu'] = GPUConfig(**config_dict['gpu'])
        if 'quantization' in config_dict and isinstance(config_dict['quantization'], dict):
            config_dict['quantization'] = QuantizationConfig(**config_dict['quantization'])
        if 'cache' in config_dict and isinstance(config_dict['cache'], dict):
            config_dict['cache'] = CacheConfig(**config_dict['cache'])

        return cls(**config_dict)

    @classmethod
    def from_env(cls) -> 'VectorDBConfig':
        """Create configuration from environment variables"""
        config = cls()

        # Backend selection
        if backend := os.getenv('KATO_VECTOR_DB_BACKEND'):
            config.backend = backend

        # Similarity metric
        if metric := os.getenv('KATO_SIMILARITY_METRIC'):
            config.similarity_metric = metric

        # Qdrant configuration
        if config.backend == "qdrant":
            if host := os.getenv('QDRANT_HOST'):
                config.qdrant.host = host
            if port := os.getenv('QDRANT_PORT'):
                config.qdrant.port = int(port)
            if api_key := os.getenv('QDRANT_API_KEY'):
                config.qdrant.api_key = api_key
            if qdrant_https := os.getenv('QDRANT_HTTPS'):
                config.qdrant.https = qdrant_https.lower() in ('true', '1', 'yes')

        # GPU configuration
        if gpu_enabled := os.getenv('KATO_GPU_ENABLED'):
            config.gpu.enabled = gpu_enabled.lower() in ('true', '1', 'yes')
        if gpu_devices := os.getenv('KATO_GPU_DEVICES'):
            config.gpu.device_ids = [int(d) for d in gpu_devices.split(',')]

        # Quantization configuration
        if quant_enabled := os.getenv('KATO_QUANTIZATION_ENABLED'):
            config.quantization.enabled = quant_enabled.lower() in ('true', '1', 'yes')
        if quant_type := os.getenv('KATO_QUANTIZATION_TYPE'):
            config.quantization.type = quant_type

        return config

    @classmethod
    def from_file(cls, filepath: str) -> 'VectorDBConfig':
        """Load configuration from JSON or YAML file"""
        with open(filepath) as f:
            if filepath.endswith('.json'):
                config_dict = json.load(f)
            elif filepath.endswith(('.yml', '.yaml')):
                import yaml
                config_dict = yaml.safe_load(f)
            else:
                raise ValueError(f"Unsupported file format: {filepath}")

        return cls.from_dict(config_dict)

    def save(self, filepath: str) -> None:
        """Save configuration to file.

        Args:
            filepath: Path to save configuration file (JSON or YAML).

        Raises:
            ValueError: If file format is not supported.
        """
        config_dict = self.to_dict()

        with open(filepath, 'w') as f:
            if filepath.endswith('.json'):
                json.dump(config_dict, f, indent=2)
            elif filepath.endswith(('.yml', '.yaml')):
                import yaml
                yaml.safe_dump(config_dict, f, default_flow_style=False)
            else:
                raise ValueError(f"Unsupported file format: {filepath}")

        logger.info(f"Configuration saved to {filepath}")

    def validate(self) -> bool:
        """Whether the configuration is valid; each error is logged."""
        errors = self.validation_errors()
        for error in errors:
            logger.error(error)
        return not errors

    def validation_errors(self) -> list[str]:
        """What is wrong with this configuration: empty when it is valid."""
        errors = []

        # Validate backend
        if self.backend not in SUPPORTED_BACKENDS:
            errors.append(f"Invalid backend: {self.backend}")

        # Backend-specific validation
        if self.backend == "qdrant":
            if self.qdrant.port <= 0 or self.qdrant.port > 65535:
                errors.append(f"Invalid Qdrant port: {self.qdrant.port}")
            if self.qdrant.vector_size <= 0:
                errors.append(f"Invalid vector size: {self.qdrant.vector_size}")

        return errors


# The sections of a vector config file, each read into its dataclass.
_SECTIONS = {
    'qdrant': QdrantConfig,
    'gpu': GPUConfig,
    'quantization': QuantizationConfig,
    'cache': CacheConfig,
}


def _unknown_keys(config_dict: dict[str, Any]) -> list[str]:
    """Keys of a config file that name no setting, nested ones as section.key."""
    known = {f.name for f in fields(VectorDBConfig)}
    unknown = [key for key in config_dict if key not in known]
    for section, section_class in _SECTIONS.items():
        value = config_dict.get(section)
        if isinstance(value, dict):
            names = {f.name for f in fields(section_class)}
            unknown += [f"{section}.{key}" for key in value if key not in names]
    return sorted(unknown)


# Global configuration instance
_global_config: VectorDBConfig | None = None


def get_vector_db_config() -> VectorDBConfig:
    """Get global vector database configuration"""
    global _global_config

    if _global_config is None:
        # Nothing is kept unless the whole configuration is usable.
        config = _load_vector_db_config()
        _global_config = config
        logger.info(f"Using vector database backend: {config.backend}")

    return _global_config


def _load_vector_db_config() -> VectorDBConfig:
    """The vector configuration from the environment, or from
    KATO_VECTOR_CONFIG_FILE when it is set.

    Raises:
        VectorConfigError: The file named is missing, cannot be parsed or sets
            an unknown or removed key, or the configuration fails validation.
        ValueError: The backend is not one KATO implements.
    """
    config = VectorDBConfig.from_env()

    config_file = os.getenv('KATO_VECTOR_CONFIG_FILE')
    if config_file:
        if not os.path.isfile(config_file):
            raise VectorConfigError(
                f"KATO_VECTOR_CONFIG_FILE names {config_file!r}, which is not a file. "
                f"Correct the path or unset the variable to start KATO.")
        try:
            config = VectorDBConfig.from_file(config_file)
        except VectorConfigError as refused:
            raise type(refused)(f"{config_file}: {refused}") from refused
        except Exception as unreadable:
            raise VectorConfigError(
                f"KATO_VECTOR_CONFIG_FILE {config_file!r} could not be loaded: {unreadable}. "
                f"Correct the file or unset the variable to start KATO.") from unreadable
        logger.info(f"Loaded vector DB config from {config_file}")

    # An unsupported backend is a configuration error, not something to
    # repair silently: refuse it before anything else is validated.
    if config.backend not in SUPPORTED_BACKENDS:
        raise ValueError(
            f"KATO_VECTOR_DB_BACKEND (or the vector config file) names {config.backend!r}; "
            f"supported: {', '.join(SUPPORTED_BACKENDS)}")

    errors = config.validation_errors()
    if errors:
        source = f"the vector config file {config_file!r}" if config_file else "the environment"
        raise VectorConfigError(
            f"The vector configuration from {source} is invalid: {'; '.join(errors)}. "
            f"Correct it to start KATO.")
    return config


def set_vector_db_config(config: VectorDBConfig) -> None:
    """Set global vector database configuration.

    Args:
        config: Vector database configuration to set globally.

    Raises:
        ValueError: If configuration validation fails.
    """
    global _global_config

    if not config.validate():
        raise ValueError("Invalid configuration")

    _global_config = config
    logger.info(f"Vector DB configuration updated: backend={config.backend}")

