"""Guard-compliant stdlib test runner for inbox/nova-ai-night-prep.

Usage:
    uv run --project tools/kb python -I inbox/nova-ai-night-prep/run_tests.py
"""

from __future__ import annotations

import importlib.util
import inspect
import sys
import tempfile
from pathlib import Path
from types import ModuleType

ROOT = Path(__file__).resolve().parent


def _load_module(name: str, path: Path) -> ModuleType:
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Could not load module from {path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def main() -> int:
    # Add prep pack root for intra-pack imports even under `python -I`.
    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))

    test_files = [
        ("test_security_gate", ROOT / "defense_starter" / "test_security_gate.py"),
        ("test_elevenlabs_voice", ROOT / "defense_starter" / "test_elevenlabs_voice.py"),
        ("test_probe_target", ROOT / "red_team" / "test_probe_target.py"),
    ]

    passed = 0
    failed = 0
    for mod_name, path in test_files:
        module = _load_module(mod_name, path)
        for fn_name, fn in inspect.getmembers(module, inspect.isfunction):
            if not fn_name.startswith("test_"):
                continue
            sig = inspect.signature(fn)
            try:
                if "tmp_path" in sig.parameters:
                    with tempfile.TemporaryDirectory() as tmpdir:
                        fn(Path(tmpdir))
                else:
                    fn()
                print(f"PASS {mod_name}::{fn_name}")
                passed += 1
            except Exception as exc:  # noqa: BLE001
                print(f"FAIL {mod_name}::{fn_name}: {type(exc).__name__}: {exc}")
                failed += 1

    print(f"\nSummary: {passed} passed, {failed} failed")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
