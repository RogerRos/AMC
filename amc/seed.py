"""Deterministic PRNG management with namespace isolation."""

from __future__ import annotations

import hashlib
import numpy as np


class SeedManager:
    """SHA256-based seed → isolated numpy PRNG per namespace."""

    def __init__(self, seed_string: str) -> None:
        self._base = hashlib.sha256(seed_string.encode("utf-8")).digest()
        self._generators: dict[str, np.random.Generator] = {}

    def rng(self, namespace: str) -> np.random.Generator:
        """Get or create a deterministic Generator for the given namespace."""
        if namespace not in self._generators:
            ns_hash = hashlib.sha256(self._base + namespace.encode("utf-8")).digest()
            int_seed = int.from_bytes(ns_hash[:16], "big")
            self._generators[namespace] = np.random.Generator(
                np.random.PCG64(int_seed)
            )
        return self._generators[namespace]
