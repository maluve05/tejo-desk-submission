"""Pure-stdlib pre-submission auditor for Judge Pack docs (`JUDGES` / `JUDGE_SCRIPT`, `TRACEABILITY`, `CLAIMS`, `HONEST_LIMITS`, `README`)."""
from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import asdict, dataclass, field
from pathlib import Path

WALKTHROUGH_CANDIDATES = ("JUDGES.md", "JUDGE_SCRIPT.md")
REQUIRED_DOCS = ("TRACEABILITY.md", "CLAIMS.md", "HONEST_LIMITS.md")
_PLACEHOLDER_RE = re.compile(r"<[^>\n]{2,80}>|\b(?:TBD|TODO)\b")
_BACKTICK_RE = re.compile(r"`([^`\n]+)`")
_LINE_SUFFIX_RE = re.compile(r"(?:#L\d+(?:-L?\d+)?|:L?\d+(?:-L?\d+)?)$")
_CODE_PREFIXES = (
    "backend/",
    "deterministic_engine/",
    "verifier_telemetry/",
    "frontend/",
    "src/",
    "app/",
    "scripts/",
    "tests/",
    "docs/",
    "kits/",
    "tools/",
)
_FILE_EXTS = (".py", ".ts", ".tsx", ".js", ".jsx", ".md", ".json", ".yaml", ".yml", ".toml", ".sql", ".sh")


@dataclass
class AuditReport:
    passed: bool
    checked_files: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


def _locate_doc(repo_root: Path, filename: str) -> Path | None:
    for candidate in (repo_root / filename, repo_root / "docs" / filename):
        if candidate.is_file():
            return candidate
    return None


def _looks_like_repo_path(token: str) -> str | None:
    cleaned = token.strip()
    if not cleaned or "://" in cleaned or "*" in cleaned or " " in cleaned:
        return None
    cleaned = _LINE_SUFFIX_RE.sub("", cleaned).lstrip("./")
    if not cleaned or cleaned.startswith("<"):
        return None
    if cleaned.startswith(_CODE_PREFIXES) or ("/" in cleaned and cleaned.endswith(_FILE_EXTS)):
        return cleaned
    return None


def _clean_cell(cell: str) -> str:
    return cell.strip().strip("`").strip()


def audit_judge_pack(repo_root: Path) -> AuditReport:
    """Validate that required judge docs and README are populated, evidence-backed, and path-clean."""
    root = repo_root.resolve()
    errors: list[str] = []
    warnings: list[str] = []
    checked: list[str] = []
    docs: dict[str, str] = {}

    walkthrough_found = False
    for candidate_name in WALKTHROUGH_CANDIDATES:
        found = _locate_doc(root, candidate_name)
        if found is not None:
            walkthrough_found = True
            rel = found.relative_to(root).as_posix()
            checked.append(rel)
            text = found.read_text(encoding="utf-8")
            docs[candidate_name] = text
            placeholders = _PLACEHOLDER_RE.findall(text)
            if placeholders:
                errors.append(f"{rel}: unreplaced template placeholders found (e.g. {placeholders[0]!r})")
    if not walkthrough_found:
        errors.append("Missing required judge walkthrough doc: JUDGES.md or JUDGE_SCRIPT.md (checked root and docs/)")

    readme_path = root / "README.md"
    if not readme_path.is_file():
        errors.append("Missing required repo root README.md")
    else:
        checked.append("README.md")
        r_text = readme_path.read_text(encoding="utf-8")
        docs["README.md"] = r_text
        placeholders = _PLACEHOLDER_RE.findall(r_text)
        if placeholders:
            errors.append(f"README.md: unreplaced template placeholders found (e.g. {placeholders[0]!r})")

    for name in REQUIRED_DOCS:
        found = _locate_doc(root, name)
        if found is None:
            errors.append(f"Missing required judge doc: {name} (checked root and docs/)")
            continue
        rel = found.relative_to(root).as_posix()
        checked.append(rel)
        text = found.read_text(encoding="utf-8")
        docs[name] = text
        placeholders = _PLACEHOLDER_RE.findall(text)
        if placeholders:
            errors.append(f"{rel}: unreplaced template placeholders found (e.g. {placeholders[0]!r})")

    video_doc = _locate_doc(root, "VIDEO_SCRIPT.md")
    if video_doc is not None:
        rel_v = video_doc.relative_to(root).as_posix()
        checked.append(rel_v)
        v_text = video_doc.read_text(encoding="utf-8")
        docs["VIDEO_SCRIPT.md"] = v_text
        placeholders = _PLACEHOLDER_RE.findall(v_text)
        if placeholders:
            errors.append(f"{rel_v}: unreplaced template placeholders found (e.g. {placeholders[0]!r})")

    for path_doc_name, doc_text in docs.items():
        for token in _BACKTICK_RE.findall(doc_text):
            rel_target = _looks_like_repo_path(token)
            if rel_target is None:
                continue
            target = (root / rel_target).resolve()
            try:
                target.relative_to(root)
            except ValueError:
                errors.append(f"{path_doc_name}: cited path escapes repo root: {rel_target}")
                continue
            if not target.exists():
                errors.append(f"{path_doc_name}: cited path does not exist on disk: {rel_target}")

    if "TRACEABILITY.md" in docs:
        for idx, line in enumerate(docs["TRACEABILITY.md"].splitlines(), start=1):
            if not line.strip().startswith("|"):
                continue
            cells = [c.strip() for c in line.strip().strip("|").split("|")]
            if len(cells) >= 4 and _clean_cell(cells[2]).lower() == "implemented":
                proof_cell = _clean_cell(cells[3])
                link_cell = _clean_cell(cells[4]) if len(cells) >= 5 else ""
                if proof_cell.lower() in ("", "-", "n/a") and link_cell.lower() in ("", "-", "n/a"):
                    errors.append(f"TRACEABILITY.md:{idx}: 'Implemented' row lacks proof/location")

    if "CLAIMS.md" in docs and "NOT CLAIMED" not in docs["CLAIMS.md"]:
        errors.append("CLAIMS.md: must include at least one explicit 'NOT CLAIMED' row")

    if "HONEST_LIMITS.md" in docs and not re.search(r"\d", docs["HONEST_LIMITS.md"]):
        errors.append("HONEST_LIMITS.md: must contain at least one quantified limit (with digits)")

    return AuditReport(
        passed=(len(errors) == 0),
        checked_files=checked,
        errors=errors,
        warnings=warnings,
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Validate Judge Pack docs before hackathon submission.")
    parser.add_argument("--repo", default=".", help="Path to the hackathon repository root (default: .)")
    parser.add_argument("--json", action="store_true", help="Emit JSON audit report")
    args = parser.parse_args(argv)

    report = audit_judge_pack(Path(args.repo))
    if args.json:
        print(json.dumps(asdict(report), indent=2))
    else:
        status = "PASS" if report.passed else "FAIL"
        print(f"judge-pack audit: {status} ({len(report.checked_files)} file(s) checked)")
        for err in report.errors:
            print(f"ERROR: {err}")
        for warn in report.warnings:
            print(f"WARN:  {warn}")
    return 0 if report.passed else 1


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
