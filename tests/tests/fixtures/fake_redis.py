"""A minimal in-memory stand-in for the sync Redis client, for unit tests.

Covers only what VectorStaging uses: get, set (with ex or nx), mget, delete,
expire and a non-transactional pipeline. Values are stored as str, as the real client
returns them with decode_responses=True.
"""


class FakeRedis:
    def __init__(self):
        self.data: dict[str, str] = {}
        self.ttl: dict[str, int] = {}

    def get(self, key):
        return self.data.get(key)

    def set(self, key, value, ex=None, nx=False):
        if nx and key in self.data:
            return None
        self.data[key] = value.decode() if isinstance(value, bytes) else str(value)
        if ex is not None:
            self.ttl[key] = ex
        return True

    def mget(self, keys):
        return [self.data.get(key) for key in keys]

    def delete(self, *keys):
        removed = 0
        for key in keys:
            if self.data.pop(key, None) is not None:
                removed += 1
            self.ttl.pop(key, None)
        return removed

    def expire(self, key, seconds):
        if key in self.data:
            self.ttl[key] = seconds
            return True
        return False

    def pipeline(self, transaction=False):
        return _Pipeline(self)


class _Pipeline:
    def __init__(self, client):
        self.client = client
        self.calls = []

    def __getattr__(self, name):
        method = getattr(self.client, name)

        def queue(*args, **kwargs):
            self.calls.append((method, args, kwargs))
            return self
        return queue

    def execute(self):
        results = [method(*args, **kwargs) for method, args, kwargs in self.calls]
        self.calls = []
        return results
