# Requirements & Rubric Traceability Map

## Rules & Disqualifier Checklist

| Rule / Clause | Requirement | Status | Check / Location |
|---|---|---|---|
| Eligibility & team rules | `<Team & submission eligibility verified>` | `<Checked / Open>` | `` `<README.md>` `` |
| Licence compliance | `<OSS / upstream dependencies match event license>` | `<Checked / Open>` | `` `<LICENSE>` `` |
| Demo data & fallback rule | `<Synthetic vs real data disclosed + offline fallback>` | `<Checked / Open>` | `` `<JUDGES.md>` `` |

## Brief & Judging Criteria Matrix

| Requirement / Criterion | Weight | Status | Proof Summary | One-Click Link / Code Path |
|---|---|---|---|---|
| `<Technical depth & determinism>` | `<Weight %>` | `<Implemented / Partial / Planned / Beyond the brief>` | `<Brief description>` | `` `<deterministic_engine/registry.py>` `` |
| `<Sponsor SDK integration>` | `<Weight %>` | `<Implemented / Partial / Planned>` | `<Brief description>` | `` `<verifier_telemetry/adapters/>` `` |

## Per-Stage Pipeline Audit

| Stage | What Judges See | Code Path | Test / Check | Weakest Point |
|---|---|---|---|---|
| `1. Compute` | `<Calculated metric card>` | `` `<deterministic_engine/domain_metrics.py>` `` | `` `pytest` `` | `<Known edge case>` |
| `2. Verify` | `<Telemetry pill pass/catch badge>` | `` `<verifier_telemetry/verifier.py>` `` | `` `pytest` `` | `<Known edge case>` |
