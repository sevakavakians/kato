# Vector event modes and search diagnostics

Node-scoped control over what a vector observation emits, and an opt-in,
per-session view of the scores the nearest-neighbour search already computes.

## Node configuration

What a vector observation emits is part of the learned pattern's name, so every
session of a node uses the node's values. Set them through any session of the
node with `POST /sessions/{session_id}/node-config` (only the fields sent change;
`null` resets a field to its default). A session config that sends either field
gets a 400 naming it.

| Field | Default | Meaning |
| --- | --- | --- |
| `vector_event_mode` | `neighbors_plus_self` | Nearest vector IDs plus the query vector's own ID. `self_only` emits only the own ID and skips the neighbour search entirely. Both modes queue the vector for learning. |
| `vector_search_limit` | `3` | Integer from 1 through 100. |

`vector_search_limit` defaults to 3 deliberately. The retrieved IDs become
symbols in the STM event, so they feed the learned pattern's SHA1: raising the
limit changes the identity of patterns learned from vector input afterwards, and
a corpus learned at one limit is not comparable with one learned at another.
Patterns already stored keep their names. Choose the limit when the node is new;
do not treat it as a tuning knob part-way through a corpus.

```bash
curl -X POST http://localhost:8000/sessions/$SESSION_ID/node-config \
  -H "Content-Type: application/json" \
  -d '{"vector_event_mode": "self_only", "vector_search_limit": 10}'
```

## Session configuration

| Field | Default | Meaning |
| --- | --- | --- |
| `return_vector_search_results` | `false` | Include vector search diagnostics in the response to an individual observation. |

Set it when creating a session or with `POST /sessions/{session_id}/config`.
With the example Python client (`examples/python-client.py`):

```python
client = KATOClient(node_id="vectors", return_vector_search_results=True)
client.update_node_config({"vector_event_mode": "self_only", "vector_search_limit": 10})
```

The client re-applies its constructor settings and any accepted
`update_session_config()` changes if it has to recreate an expired session. The
node's values are the node's own and need no re-applying.

`self_only` is useful when you want each vector observation to mint its own
symbol rather than collide with earlier vectors — it never returns a neighbour,
so successive observations of similar vectors stay distinct.

## When the vector store cannot answer

An observation with a vector asks Qdrant for the node's dimension and, in
`neighbors_plus_self` mode, for the nearest vectors. If Qdrant cannot answer,
the observe is a `503` (`STORAGE_ERROR`, `storage_type` `qdrant`) and changes
nothing: the STM is as it was and the vector is not staged, so send the same
request again. The event is never stored without its neighbors, because the same
input would then give another pattern during an outage than outside one.

A node that has learned no vector has no neighbors to name. That is an ordinary
answer: the event holds the vector's own name. Observations without vectors do
not need Qdrant.

## Diagnostics

With `return_vector_search_results` enabled, an observation response carries a
`vector_search` object: the query vector ID, the requested limit, whether a
search ran, the metric, the score direction, and the ranked matches.

Scores keep the vector store's native meaning — for a distance metric, lower is
closer. An appended self ID is reported with a null score and
`source=self_appended`, so it is not mistaken for a retrieved neighbour; a
retrieved neighbour whose score the store cannot express as a finite number also
reports null, but keeps `source=vector_index`.

Diagnostics are returned with the request and are not stored in session state or
in learned pattern events. They are absent from the response unless the session
opted in.

To search without observing, or to turn a `vctr_id` back into numbers, use the
[Vectors API](../reference/api/vectors.md).

## Process-level controls

`KATO_DISTRIBUTED_STM_ENABLED=false` turns off the distributed STM event log, a
bounded per-node record of STM operations (see the database schema reference).
It is not session STM and not learned pattern storage. The default is enabled;
`KATO_DISTRIBUTED_STM_MAXLEN` and `KATO_DISTRIBUTED_STM_GLOBAL_MAXLEN` cap its
streams (1000 entries each by default).

## Metric cache invalidation

Metric cache invalidation rotates a shared generation token rather than scanning
and deleting the Redis keyspace. Values from an older generation become
unreachable immediately and lapse on their existing TTL instead of being deleted.
