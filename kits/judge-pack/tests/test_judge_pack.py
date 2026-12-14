"""Standalone verification suite for Kit 3 (`judge-pack` templates & `claims_check`)."""
from __future__ import annotations

import shutil
import sys
from pathlib import Path

KIT_ROOT = Path(__file__).resolve().parents[1]
if str(KIT_ROOT) not in sys.path:
    sys.path.insert(0, str(KIT_ROOT))

from scripts.claims_check import audit_judge_pack, main as claims_main  # noqa: E402


def test_raw_templates_fail_audit_due_to_placeholders(tmp_path: Path) -> None:
    templates_dir = KIT_ROOT / "templates"
    if templates_dir.is_dir():
        shutil.copytree(templates_dir, tmp_path / "docs")
    else:
        docs_dir = tmp_path / "docs"
        docs_dir.mkdir(parents=True, exist_ok=True)
        for name in ("JUDGE_SCRIPT.md", "TRACEABILITY.md", "CLAIMS.md", "HONEST_LIMITS.md"):
            (docs_dir / name).write_text(f"# {name}\nReplace <project_name> before submit.\n", encoding="utf-8")
    (tmp_path / "README.md").write_text("# Demo\n", encoding="utf-8")
    report = audit_judge_pack(tmp_path)
    assert report.passed is False
    assert any("unreplaced template placeholders" in err for err in report.errors)


def test_populated_judge_pack_passes_and_catches_dead_paths(tmp_path: Path) -> None:
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "engine.py").write_text("x = 1\n", encoding="utf-8")
    (tmp_path / "README.md").write_text("# Demo App\nDeterministic engine with `src/engine.py`.\n", encoding="utf-8")
    (tmp_path / "JUDGE_SCRIPT.md").write_text("# Judge Guide\nNo login at http://localhost:3000.\n", encoding="utf-8")
    (tmp_path / "TRACEABILITY.md").write_text(
        "| Item | Weight | Status | Proof | Link |\n"
        "|---|---|---|---|---|\n"
        "| Core | 50% | `Implemented` | Computed deterministically | `src/engine.py` |\n",
        encoding="utf-8",
    )
    (tmp_path / "CLAIMS.md").write_text(
        "| Claim | Evidence | Command | Path |\n"
        "|---|---|---|---|\n"
        "| Deterministic engine | Reproducible | `pytest` | `src/engine.py` |\n"
        "| Multi-region failover | NOT CLAIMED | Out of scope | N/A |\n",
        encoding="utf-8",
    )
    (tmp_path / "HONEST_LIMITS.md").write_text("- Latency: 120 ms median overhead.\n", encoding="utf-8")

    ok_report = audit_judge_pack(tmp_path)
    assert ok_report.passed is True, ok_report.errors
    assert claims_main(["--repo", str(tmp_path)]) == 0

    # Backticked `Implemented` row with empty proof and dead cited path must both fail.
    (tmp_path / "TRACEABILITY.md").write_text(
        "| Item | Weight | Status | Proof | Link |\n"
        "|---|---|---|---|---|\n"
        "| Unbacked | 50% | `Implemented` | - | N/A |\n",
        encoding="utf-8",
    )
    (tmp_path / "CLAIMS.md").write_text(
        "| Claim | Evidence | Command | Path |\n"
        "|---|---|---|---|\n"
        "| Broken link | Measured | `pytest` | `src/does_not_exist.py` |\n"
        "| Failover | NOT CLAIMED | Out of scope | N/A |\n",
        encoding="utf-8",
    )
    (tmp_path / "HONEST_LIMITS.md").write_text(
        "- 120 ms median latency; missing `verifier_telemetry/frontend/MissingPill.tsx`.\n",
        encoding="utf-8",
    )
    bad_report = audit_judge_pack(tmp_path)
    assert bad_report.passed is False
    assert any("lacks proof" in err for err in bad_report.errors)
    assert any("does_not_exist.py" in err for err in bad_report.errors)
    assert any("MissingPill.tsx" in err for err in bad_report.errors)
