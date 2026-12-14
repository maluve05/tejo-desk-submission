"""Deterministic sub-stream RNG and offline demo fixture store."""
from __future__ import annotations

import hashlib
import json
import os
import random
from collections.abc import Callable
from pathlib import Path
from typing import Any


class FixtureNotFoundError(KeyError):
    """Raised when an offline fixture key has no registered payload or generator."""


class SeedStore:
    """Isolated deterministic seed and fixture provider supporting `DEMO_MODE=offline`."""

    def __init__(
        self,
        *,
        default_seed: int = 42,
        fixtures_dir: Path | None = None,
        offline: bool | None = None,
    ) -> None:
        self.default_seed = default_seed
        self.fixtures_dir = fixtures_dir
        self._offline_override = offline
        self._fixtures: dict[str, Any] = {}
        self._generators: dict[str, Callable[[random.Random, int], Any]] = {}

    def is_offline_demo(self) -> bool:
        """Return True when offline deterministic demo mode is active."""
        if self._offline_override is not None:
            return self._offline_override
        return os.getenv("DEMO_MODE", "").strip().lower() == "offline"

    @staticmethod
    def derive_seed(stream_name: str, seed: int) -> int:
        """Derive a cross-platform 64-bit integer sub-seed via SHA-256."""
        digest = hashlib.sha256(f"{seed}:{stream_name}".encode("utf-8")).digest()
        return int.from_bytes(digest[:8], "big")

    def rng(self, stream_name: str, seed: int | None = None) -> random.Random:
        """Return an independent `random.Random` instance without mutating global state."""
        effective_seed = self.default_seed if seed is None else seed
        return random.Random(self.derive_seed(stream_name, effective_seed))

    def register_fixture(self, key: str, payload: Any) -> None:
        """Register static offline fixture data under `key`."""
        self._fixtures[key] = payload

    def register_generator(
        self,
        key: str,
        fn: Callable[[random.Random, int], Any],
    ) -> None:
        """Register a seeded fixture generator `fn(rng, seed)` under `key`."""
        self._generators[key] = fn

    def load_fixture(self, key: str, *, seed: int | None = None) -> tuple[Any, int]:
        """Return `(payload, effective_seed)` from memory, JSON on disk, or a generator."""
        effective_seed = self.default_seed if seed is None else seed
        if key in self._fixtures:
            return self._fixtures[key], effective_seed
        if self.fixtures_dir is not None:
            candidate = self.fixtures_dir / f"{key}.json"
            if candidate.is_file():
                data = json.loads(candidate.read_text(encoding="utf-8"))
                return data, effective_seed
        if key in self._generators:
            payload = self._generators[key](self.rng(key, effective_seed), effective_seed)
            return payload, effective_seed
        raise FixtureNotFoundError(f"Unknown offline fixture: {key}")
