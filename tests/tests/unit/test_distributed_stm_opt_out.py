"""Opt-out does not initialize Redis or change the default event mirror."""
import asyncio
import importlib.util
import sys
from pathlib import Path


def load_module():
    path = Path(__file__).resolve().parents[3] / "kato/storage/redis_streams.py"
    spec = importlib.util.spec_from_file_location("stm_opt_out_test_module", path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def test_disabled_does_not_connect_or_allocate_manager(monkeypatch):
    module = load_module()
    monkeypatch.setenv("KATO_DISTRIBUTED_STM_ENABLED", "false")
    async def forbidden(*_args):
        raise AssertionError("disabled mirror tried to connect")
    monkeypatch.setattr(module.DistributedSTMManager, "initialize", forbidden)
    monkeypatch.setattr(module, "_get_shared_client", forbidden)
    assert asyncio.run(module.get_distributed_stm_manager("test")) is None
    assert module._managers == {}


def _connected(monkeypatch, module, calls):
    async def shared_client():
        return object()

    async def initialize(manager):
        calls.append(manager.processor_id)
        return True

    monkeypatch.setattr(module, "_get_shared_client", shared_client)
    monkeypatch.setattr(module.DistributedSTMManager, "initialize", initialize)


def test_existing_default_still_initializes_and_reuses_manager(monkeypatch):
    module = load_module()
    monkeypatch.delenv("KATO_DISTRIBUTED_STM_ENABLED", raising=False)
    calls = []
    _connected(monkeypatch, module, calls)
    first = asyncio.run(module.get_distributed_stm_manager("test"))
    assert asyncio.run(module.get_distributed_stm_manager("test")) is first
    assert calls == ["test"]


def test_each_node_gets_its_own_manager_and_stream(monkeypatch):
    # One process serves many nodes; each must log to its own stream.
    module = load_module()
    monkeypatch.delenv("KATO_DISTRIBUTED_STM_ENABLED", raising=False)
    calls = []
    _connected(monkeypatch, module, calls)
    a = asyncio.run(module.get_distributed_stm_manager("node_a_kato"))
    b = asyncio.run(module.get_distributed_stm_manager("node_b_kato"))
    assert a is not b
    assert (a.stm_stream_key, b.stm_stream_key) == ("stm:events:node_a_kato", "stm:events:node_b_kato")
    module.release_distributed_stm_manager("node_a_kato")
    assert set(module._managers) == {"node_b_kato"}
