"""
MinHash/LSH-based pattern filter for approximate similarity at billion scale.

Uses Locality-Sensitive Hashing to find patterns with high Jaccard similarity
without computing exact pairwise comparisons.
"""

import logging
from typing import Any, Dict, Set

from datasketch import MinHash

from kato.filters.base import PatternFilter
from kato.storage.clickhouse_writer import _MINHASH_HASHFUNC

logger = logging.getLogger(__name__)


# The layout every pattern's MinHash data is stored in (ClickHouseWriter).
STORED_NUM_HASHES = 100
STORED_BANDS = 20
STORED_ROWS = 5


def estimate_jaccard(sig_a, sig_b) -> float:
    """MinHash Jaccard estimate over the two signatures' common prefix."""
    n = min(len(sig_a), len(sig_b))
    if n == 0:
        return 0.0
    return sum(1 for a, b in zip(sig_a[:n], sig_b[:n], strict=False) if int(a) == int(b)) / n


class MinHashFilter(PatternFilter):
    """
    Filter patterns using MinHash/LSH for approximate Jaccard similarity.

    This is a HYBRID filter that uses both database-side and Python-side stages:

    Stage 1 (Database): Query patterns with matching LSH bands
    - Compute STM's MinHash signature and LSH bands
    - Query ClickHouse for patterns where ANY LSH band matches
    - Reduces billions → millions with 99% candidate reduction

    Stage 2 (Python): Verify estimated Jaccard similarity
    - Load MinHash signatures for candidate patterns
    - Estimate Jaccard similarity using MinHash
    - Keep patterns where estimated_jaccard >= threshold

    Configuration:
        - minhash_threshold (default: 0.7): Estimated Jaccard threshold
        - minhash_bands (default: 20): Number of LSH bands
        - minhash_rows (default: 5): Rows per LSH band
        - minhash_num_hashes (default: 100): Total MinHash signature size

    Mathematics:
        - bands × rows = num_hashes (e.g., 20 × 5 = 100)
        - Probability of collision: P(collision) ≈ 1 - (1 - J^r)^b
          where J = Jaccard similarity, r = rows, b = bands
        - With b=20, r=5: Patterns with J≥0.7 have ~95% collision probability
    """

    def __init__(self, config: Any, state: list[str]):
        """
        Initialize MinHash/LSH filter.

        Args:
            config: SessionConfiguration with minhash parameters
            state: Current STM state (flattened token list)
        """
        super().__init__(config, state)

        # Get configuration with defaults
        self.threshold = getattr(config, 'minhash_threshold', None) or 0.7
        self.bands = getattr(config, 'minhash_bands', None) or 20
        self.rows = getattr(config, 'minhash_rows', None) or 5
        self.num_hashes = getattr(config, 'minhash_num_hashes', None) or 100

        # Every pattern's stored signature has STORED_NUM_HASHES hashes, so a
        # layout can use at most that many. datasketch's permutations are
        # prefix-stable (the first k hashes of a longer signature equal a
        # k-hash signature), so any num_hashes compares on the common prefix.
        self.effective_hashes = min(self.num_hashes, STORED_NUM_HASHES)
        self.rows = min(self.rows, self.effective_hashes)
        if self.bands * self.rows > self.effective_hashes:
            fitted = max(1, self.effective_hashes // self.rows)
            logger.warning(
                f"MinHash bands({self.bands}) x rows({self.rows}) exceeds the "
                f"{self.effective_hashes} hashes available; using {fitted} bands."
            )
            self.bands = fitted
        # The stored lsh_bands column was built for exactly one layout; any
        # other layout is matched band by band on the stored signature instead.
        self.uses_stored_bands = (
            (self.bands, self.rows, self.effective_hashes)
            == (STORED_BANDS, STORED_ROWS, STORED_NUM_HASHES)
        )

        # Compute STM MinHash signature and LSH bands
        if _MINHASH_HASHFUNC:
            self.stm_minhash = MinHash(num_perm=self.num_hashes, hashfunc=_MINHASH_HASHFUNC)
        else:
            self.stm_minhash = MinHash(num_perm=self.num_hashes)
        encoded_tokens = [token.encode('utf-8') for token in self.stm_tokens]
        for encoded_token in encoded_tokens:
            self.stm_minhash.update(encoded_token)

        # Compute LSH bands for database query
        self.stm_lsh_bands = self._compute_lsh_bands(self.stm_minhash)
        self.stm_signature = [int(v) for v in self.stm_minhash.hashvalues]

        logger.debug(
            f"MinHashFilter initialized: STM tokens={len(self.stm_tokens)}, "
            f"threshold={self.threshold}, bands={self.bands}, rows={self.rows}, "
            f"num_hashes={self.num_hashes}, lsh_bands={len(self.stm_lsh_bands)}"
        )

    def _compute_lsh_bands(self, minhash: MinHash) -> list[int]:
        """
        Compute LSH band hashes from MinHash signature.

        Splits MinHash signature into bands and hashes each band.

        Args:
            minhash: MinHash object with signature

        Returns:
            List of band hashes (one per band)
        """
        signature = minhash.hashvalues
        bands = []

        for i in range(self.bands):
            # Extract rows for this band
            start_idx = i * self.rows
            end_idx = start_idx + self.rows
            band_values = tuple(signature[start_idx:end_idx])

            # Hash the band (Python's built-in hash is sufficient)
            band_hash = hash(band_values)
            bands.append(band_hash)

        return bands

    def get_db_query(self) -> str | None:
        """
        Generate ClickHouse SQL query for LSH band matching.

        For the stored layout (20 bands x 5 rows), patterns whose precomputed
        lsh_bands share ANY band hash with the STM's. For any other layout, the
        bands are compared directly on the stored signature: a pattern matches
        when, for some band i, its rows i*r+1 .. i*r+r equal the STM's. Before
        this, any other layout matched nothing (zero predictions), because the
        STM's band hashes were computed for a layout the stored ones were not.

        Returns:
            SQL query string for LSH band matching
        """
        if self.uses_stored_bands:
            return """
        SELECT name, pattern_data, length, minhash_sig
        FROM patterns_data
        WHERE hasAny(lsh_bands, %(lsh_bands)s)
        """
        return """
        SELECT name, pattern_data, length, minhash_sig
        FROM patterns_data
        WHERE arrayExists(
            i -> arraySlice(minhash_sig, i * %(rows)s + 1, %(rows)s)
                 = arraySlice(CAST(%(stm_signature)s AS Array(UInt32)), i * %(rows)s + 1, %(rows)s),
            range(%(bands)s))
        """

    def get_query_parameters(self) -> Dict[str, Any]:
        """Bind values for :meth:`get_db_query`.

        ClickHouse uses UInt64 for band hashes, hence abs() on Python's signed
        hash values.
        """
        if self.uses_stored_bands:
            return {'lsh_bands': [abs(int(band)) for band in self.stm_lsh_bands]}
        return {
            'rows': self.rows,
            'bands': self.bands,
            'stm_signature': self.stm_signature[:self.effective_hashes],
        }

    def filter_python(self, candidates: Set[str], patterns_cache: Dict[str, Any]) -> Set[str]:
        """
        Python-side filtering: Verify estimated Jaccard similarity.

        This is the SECOND stage of MinHashFilter, called after database stage.

        Args:
            candidates: Set of pattern names (from database query)
            patterns_cache: Dict mapping pattern names to pattern data
                Expected keys per pattern: 'minhash_sig' (list of hash values)

        Returns:
            Filtered set of patterns with estimated Jaccard >= threshold
        """
        logger.debug(
            f"MinHash Python-side filtering: {len(candidates)} candidates, "
            f"threshold={self.threshold}"
        )

        if not candidates:
            return set()

        filtered = set()

        for pattern_name in candidates:
            pattern_data = patterns_cache.get(pattern_name)
            if not pattern_data:
                logger.warning(f"Pattern '{pattern_name}' not in cache, skipping")
                continue

            # Extract MinHash signature from cached data
            # Note: Database query should include 'minhash_sig' field
            minhash_sig = pattern_data.get('minhash_sig')
            if not minhash_sig:
                logger.warning(f"Pattern '{pattern_name}' missing minhash_sig, skipping")
                continue

            # Estimate Jaccard similarity on the signatures' common prefix (see
            # __init__). datasketch's own jaccard() refuses signatures of
            # different lengths, so with num_hashes != 100 this check used to
            # raise, the executor swallowed it, and it was silently skipped.
            estimated_jaccard = estimate_jaccard(self.stm_signature, minhash_sig)

            # Keep pattern if estimated Jaccard >= threshold
            if estimated_jaccard >= self.threshold:
                filtered.add(pattern_name)
                logger.debug(
                    f"Pattern {pattern_name[:20]}... PASSED MinHash: "
                    f"jaccard={estimated_jaccard:.3f} >= {self.threshold}"
                )
            else:
                logger.debug(
                    f"Pattern {pattern_name[:20]}... REJECTED MinHash: "
                    f"jaccard={estimated_jaccard:.3f} < {self.threshold}"
                )

        logger.debug(
            f"MinHash Python-side filtering complete: {len(candidates)} candidates → "
            f"{len(filtered)} patterns (threshold={self.threshold})"
        )

        return filtered
