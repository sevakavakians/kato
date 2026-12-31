# Vectors API

Read-only views of the vectors a node has learned. A pattern or a prediction
names a vector as `VCTR|<hash>`; these endpoints turn that name back into
numbers, list and count a node's vectors, and find the ones nearest to a vector.

They need no session and change nothing: no STM, no stored vector, no node
setting. All sessions of a node share its vectors, so every endpoint takes the
node as the `node_id` query parameter; without it the `X-Node-ID` header names
the node, else `default_node`.

A node's vectors are its **learned** ones: an observed vector is stored when a
pattern that names it is learned. A vector used only by retired patterns stays
until they are purged, and is listed, counted and found until then.

## Get a vector by name

```http
GET /vectors/{name}?node_id={node_id}
```

`name` is `VCTR|` and the hash (send the `|` as `%7C`), or the bare hash.

```bash
curl "http://localhost:8000/vectors/VCTR%7Cbd70692c76337b7061ca6577078d1442b21e424a?node_id=docs_vectors"
```

```json
{
  "vector": {
    "name": "VCTR|bd70692c76337b7061ca6577078d1442b21e424a",
    "values": [7.0, 3.2, 4.7, 1.4],
    "dimension": 4,
    "precision": "float64",
    "normalized": false
  },
  "state": "learned",
  "node_id": "docs_vectors_kato"
}
```

| Field | Description |
|-------|-------------|
| `values` | The vector's numbers |
| `precision` | `float64`: exactly the values that were observed. KATO has checked that they hash to `name`. `float32`: as the vector store keeps them, see below |
| `normalized` | `true` when the values were scaled to unit length, which happens only with `float32` precision under the `cosine` metric |
| `state` | `learned`: stored, and compared with observations. `observed`: named in some session's STM and still waiting for its learn. It expires if it is never learned |

An unknown name is a 404.

**Checking a vector against its name.** The hash is the SHA-1 of the shape and
the values, so anyone holding the values can prove they are the ones KATO
learned:

```python
from hashlib import sha1
import numpy as np

def vector_name(values):
    values = np.asarray(values, dtype="<f8")
    return "VCTR|" + sha1(repr(tuple(values.shape)).encode("ascii") + values.tobytes()).hexdigest()

assert vector_name([7.0, 3.2, 4.7, 1.4]) == "VCTR|bd70692c76337b7061ca6577078d1442b21e424a"
```

**When `precision` is `float32`.** Qdrant stores vectors as 32-bit numbers, so
KATO keeps the exact values beside them. A vector learned before KATO did that
has only Qdrant's numbers, which do not hash to its name. Learning the same
vector again stores its exact values.

## Count vectors

```http
GET /vectors/count?node_id={node_id}
```

```json
{"vector_count": 3, "node_id": "docs_vectors_kato"}
```

The count is exact. A node that has learned no vector answers 0.

## List vectors

```http
GET /vectors?node_id={node_id}
```

| Query parameter | Default | Description |
|-----------------|---------|-------------|
| `limit` | `100` | Vectors per page, 1 to 1000 |
| `cursor` | | `next_cursor` of the page before |
| `include_values` | `false` | Return each vector's values |

```json
{
  "vectors": [
    {"name": "VCTR|bd70692c76337b7061ca6577078d1442b21e424a", "values": null, "dimension": null, "precision": null, "normalized": null},
    {"name": "VCTR|15efd07cc3cddb2cb574bd04dc1f11013f6cfdc1", "values": null, "dimension": null, "precision": null, "normalized": null}
  ],
  "next_cursor": "e86997ba-a3b0-5235-8148-00f20fc27556",
  "node_id": "docs_vectors_kato"
}
```

`next_cursor` is `null` on the last page. The order follows from the vectors'
names, so it does not depend on the order of learning or on the page size. A
vector learned while you are paging appears if it sorts after your cursor.

## Search for the nearest vectors

```http
POST /vectors/search?node_id={node_id}
```

The search an observation makes, without the observation.

| Body field | Default | Description |
|------------|---------|-------------|
| `vector` | required | The vector to compare with, of the node's dimension |
| `limit` | | How many nearest vectors to return at most, 1 to 1000 |
| `max_distance` | | Return only vectors at this distance or nearer |
| `exact` | `false` | Compare with every vector of the node |
| `include_values` | `false` | Return each vector's values |

**At least one of `limit` and `max_distance` is required**; a request with
neither is a 422. With both, the answer holds at most `limit` vectors, all
within `max_distance`.

```bash
curl -X POST "http://localhost:8000/vectors/search?node_id=docs_vectors" \
  -H "Content-Type: application/json" \
  -d '{"vector": [6.0, 3.0, 5.0, 1.8], "max_distance": 1.5, "include_values": true}'
```

```json
{
  "matches": [
    {
      "name": "VCTR|bd70692c76337b7061ca6577078d1442b21e424a",
      "values": [7.0, 3.2, 4.7, 1.4],
      "dimension": 4,
      "precision": "float64",
      "normalized": false,
      "rank": 1,
      "score": 1.1357816,
      "distance": 1.1357816
    },
    {
      "name": "VCTR|95ea60d83b6ed06ffdf1d459d1da0ed017ad714d",
      "values": [6.3, 3.3, 6.0, 2.5],
      "dimension": 4,
      "precision": "float64",
      "normalized": false,
      "rank": 2,
      "score": 1.2922848,
      "distance": 1.2922848
    }
  ],
  "metric": "euclidean",
  "exact": true,
  "truncated": false,
  "node_id": "docs_vectors_kato"
}
```

| Field | Description |
|-------|-------------|
| `matches` | Nearest first; equal scores in name order |
| `score` | The vector store's own score, the `raw_score` of an observation's [search diagnostics](../../users/vector-modes.md#diagnostics) |
| `distance` | What `max_distance` is compared with; `null` for `dot` |
| `exact` | Whether every vector was compared |
| `truncated` | `true` when more vectors lie within `max_distance` than were returned |

### What a distance is

The deployment's metric (`KATO_SIMILARITY_METRIC`, `euclidean` by default)
decides:

| Metric | `distance` | `max_distance` |
|--------|------------|----------------|
| `euclidean`, `manhattan` | the score itself | in the vectors' own units |
| `cosine` | 1 - cosine similarity | 0 (same direction) to 2 (opposite) |
| `dot` | `null`: a dot product is not a distance | refused with a 422; use `limit` |

A vector at exactly `max_distance` is included. Distances are compared at the
vector store's 32-bit precision.

### Exact or approximate

By default a search with `limit` asks the vector store what an observation asks
it, so it shows which neighbors an observation of the same vector would name.
On a large node (Qdrant's `full_scan_threshold` is 10,000) the store may answer
from its approximate index and miss a true neighbor. Send `exact: true` to
compare with every vector.

A search without `limit` is always exact, because "everything within this
distance" has to be everything. It returns at most the 1000 nearest and says
`truncated: true` when there were more.

When the answer is cut between vectors at the same distance, an exact search
takes them in name order (up to 10,000 of them at one distance). Without
`exact`, the vector store decides which of them are returned.

## Errors

| Status | Code | When |
|--------|------|------|
| 400 | `VECTOR_DIMENSION_ERROR` | The searched vector is not of the node's dimension. A search never sets a node's dimension |
| 404 | `NOT_FOUND` | No vector of that name in the node |
| 422 | `VALIDATION_ERROR` | Neither `limit` nor `max_distance`, a value out of range, an unknown field, or `max_distance` with the `dot` metric |
| 503 | `STORAGE_ERROR` | The vector store could not answer. It is never reported as an empty answer |

## See also

- [Vector event modes and search diagnostics](../../users/vector-modes.md)
- [Get Pattern by ID](utility.md#get-pattern-by-id), whose `pattern_data` holds the names
- [Database schema: Qdrant](../database-schema.md#qdrant)
