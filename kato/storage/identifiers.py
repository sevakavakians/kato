"""Validation for identifiers that end up inside ClickHouse statement text.

Most KATO queries can and should bind their values with
``client.query(sql, parameters={...})``. A few statements cannot: ClickHouse
does not accept bound parameters in ``ALTER TABLE ... DROP PARTITION`` or in
the predicate of ``ALTER TABLE ... DELETE``. For those, the only safe option is
to prove the identifier cannot contain anything but the characters an
identifier is allowed to contain.

That is what this module is for. It is an allowlist, deliberately: the previous
approach replaced a fixed list of 14 "unsafe" characters and did not include
the single quote, so a quote in a ``node_id`` survived into statement text.
"""

import re

# kb_id is built by ProcessorManager._get_processor_id and is capped at 60
# characters there; pattern names are SHA1 hex digests (stored without the
# 'PTRN|' prefix).
KB_ID_RE = re.compile(r'^[A-Za-z0-9_]{1,60}$')
PATTERN_NAME_RE = re.compile(r'^[0-9a-f]{40}$')


# Pattern names per ClickHouse statement. Every statement that names patterns
# expands them into its text as an IN list (~42 bytes each, quoted), and
# ClickHouse rejects a statement over max_query_size (262144 bytes by default),
# so each such read or delete is chunked at this size whatever a caller asks for.
# 500 names is ~21 KB, far under the limit with room for the rest of the query.
PATTERN_NAMES_PER_STATEMENT = 500


class UnsafeIdentifierError(ValueError):
    """Raised when an identifier would be unsafe to inline into SQL text."""


def validate_kb_id(kb_id: str) -> str:
    """Return ``kb_id`` unchanged, or raise if it is not allowlist-clean.

    Raises:
        UnsafeIdentifierError: if ``kb_id`` is not ``^[A-Za-z0-9_]{1,60}$``.
    """
    if not isinstance(kb_id, str) or not KB_ID_RE.match(kb_id):
        raise UnsafeIdentifierError(
            f"kb_id must match {KB_ID_RE.pattern!r}, got {kb_id!r}"
        )
    return kb_id


def validate_pattern_name(name: str) -> str:
    """Return ``name`` unchanged, or raise if it is not a SHA1 hex digest.

    Raises:
        UnsafeIdentifierError: if ``name`` is not 40 lowercase hex characters.
    """
    if not isinstance(name, str) or not PATTERN_NAME_RE.match(name):
        raise UnsafeIdentifierError(
            f"pattern name must be a 40-character SHA1 hex digest, got {name!r}"
        )
    return name


# Pattern names are stored as the bare SHA1. 'PTRN|' + name is the display form
# (Pattern.__repr__, learn responses); API callers may send either.
PATTERN_PREFIX = 'PTRN|'


def strip_pattern_prefix(name: str) -> str:
    """Return ``name`` without a leading 'PTRN|'; any other string unchanged."""
    return name[len(PATTERN_PREFIX):] if name.startswith(PATTERN_PREFIX) else name


def normalize_pattern_name(pattern_name: str) -> str:
    """Return the storage hash for a pattern ID given in either form.

    Unlike :func:`strip_pattern_prefix`, refuses what cannot name a pattern.

    Raises:
        TypeError: if ``pattern_name`` is not a string.
        ValueError: if nothing is left once the prefix is removed.
    """
    if not isinstance(pattern_name, str):
        raise TypeError("pattern ID must be a string")
    clean_name = strip_pattern_prefix(pattern_name)
    if not clean_name:
        raise ValueError("pattern ID cannot be empty")
    return clean_name


def is_valid_kb_id(kb_id: str) -> bool:
    """Non-raising form of :func:`validate_kb_id`."""
    return isinstance(kb_id, str) and bool(KB_ID_RE.match(kb_id))


def is_valid_pattern_name(name: str) -> bool:
    """Non-raising form of :func:`validate_pattern_name`."""
    return isinstance(name, str) and bool(PATTERN_NAME_RE.match(name))


# ---------------------------------------------------------------------------
# node_id -> kb_id
#
# A node's kb_id names its ClickHouse partitions, its Redis keys and its Qdrant
# collection, so two node_ids must never share one: node_id is the tenant
# boundary. The encoding below is injective and its output is allowlist-clean
# (KB_ID_RE). Ids made of letters, digits and single underscores -- node0,
# test_abc_123 -- encode to themselves.

KB_ID_MAX_LENGTH = 60
_ESCAPE = "__"
_HASH_MARKER = "__h"   # never produced by encode_id_component (h is not hex)


def _is_plain(ch: str) -> bool:
    return ("a" <= ch <= "z") or ("A" <= ch <= "Z") or ("0" <= ch <= "9")


def encode_id_component(value: str) -> str:
    """Encode an id component onto [A-Za-z0-9_], injectively.

    - ASCII letters and digits are kept.
    - '_' is kept when the next character is kept as a letter or digit, or
      when it is the last character.
    - Every other character, including a '_' that is followed by '_' or by a
      character that gets escaped, becomes an escape: '__' + 2 lowercase hex
      digits (code point < 0x100), '__u' + 4 (< 0x10000), '__U' + 6 otherwise.

    So '__' appears in the output only as the start of an escape, and
    decode_id_component(encode_id_component(x)) == x.
    """
    out = []
    n = len(value)
    for i, ch in enumerate(value):
        if _is_plain(ch) or (ch == "_" and (i == n - 1 or _is_plain(value[i + 1]))):
            out.append(ch)
        else:
            cp = ord(ch)
            if cp < 0x100:
                out.append(f"{_ESCAPE}{cp:02x}")
            elif cp < 0x10000:
                out.append(f"{_ESCAPE}u{cp:04x}")
            else:
                out.append(f"{_ESCAPE}U{cp:06x}")
    return "".join(out)


def decode_id_component(encoded: str) -> str:
    """Invert encode_id_component."""
    out = []
    i = 0
    while i < len(encoded):
        if encoded.startswith(_ESCAPE, i):
            kind = encoded[i + 2:i + 3]
            if kind == "u":
                out.append(chr(int(encoded[i + 3:i + 7], 16)))
                i += 7
            elif kind == "U":
                out.append(chr(int(encoded[i + 3:i + 9], 16)))
                i += 9
            else:
                out.append(chr(int(encoded[i + 2:i + 4], 16)))
                i += 4
        else:
            out.append(encoded[i])
            i += 1
    return "".join(out)


def build_kb_id(node_id: str, base_id: str) -> str:
    """The kb_id for `node_id` under service base `base_id` (SERVICE_NAME).

    `<E(node_id)>_<E(base_id)>` when that fits in 60 characters; otherwise
    `<E(node_id)[:k]>__h<sha256 of the full id, 16 hex>_<E(base_id)>`, exactly
    60 characters. The '__h' marker never occurs in an untruncated id, so a
    short id and a truncated one can never be equal; the hash (64 bits) covers
    the full encoded id.

    Raises:
        ValueError: base_id is too long to leave room for a node id.
    """
    import hashlib

    base = encode_id_component(base_id)
    full = f"{encode_id_component(node_id)}_{base}"
    if len(full) <= KB_ID_MAX_LENGTH:
        return validate_kb_id(full)
    keep = KB_ID_MAX_LENGTH - len(base) - len(_HASH_MARKER) - 16 - 1
    if keep < 8:
        raise ValueError(f"service name {base_id!r} is too long for kb_ids of {KB_ID_MAX_LENGTH} characters")
    digest = hashlib.sha256(full.encode("utf-8")).hexdigest()[:16]
    return validate_kb_id(f"{encode_id_component(node_id)[:keep]}{_HASH_MARKER}{digest}_{base}")


def legacy_kb_id(node_id: str, base_id: str) -> str:
    """The kb_id KATO 8.x derived (lossy: every character outside [A-Za-z0-9_]
    became '_'). Kept only so the migration script can find old data."""
    import hashlib

    unsafe = re.compile(r'[^A-Za-z0-9_]')
    safe_node = unsafe.sub('_', node_id)
    safe_base = unsafe.sub('_', base_id)
    full = f"{safe_node}_{safe_base}"
    if len(full) > KB_ID_MAX_LENGTH:
        node_hash = hashlib.md5(safe_node.encode(), usedforsecurity=False).hexdigest()[:8]
        max_node_length = KB_ID_MAX_LENGTH - len(safe_base) - 1 - 8 - 1
        full = f"{safe_node[:max_node_length]}_{node_hash}_{safe_base}"
    return full
