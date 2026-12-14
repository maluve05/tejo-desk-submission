# Claims-to-Evidence Ledger

Truth pass date: `<YYYY-MM-DD>`

Every factual number, speed claim, or capability statement in the README, Devpost pitch, and demo video must appear below with its backing proof. Add `NOT CLAIMED` rows for assumptions judges might otherwise infer.

| Claim | Evidence Type | Proving Test or Command | File Path |
|---|---|---|---|
| `<Deterministic metric calculation>` | `Reproducible` | `` `pytest tests/test_engine.py` `` | `` `<deterministic_engine/domain_metrics.py>` `` |
| `<Planted-error verifier catch rate of X%>` | `Measured` | `` `pytest tests/test_verifier.py` `` | `` `<verifier_telemetry/verifier.py>` `` |
| `<Offline deterministic fallback preserves live stage demo>` | `Verified live` | `<Set DEMO_MODE=offline and run demo step 1>` | `` `<deterministic_engine/seed_store.py>` `` |
| `<Multi-tenant production RBAC / billing>` | `NOT CLAIMED` | `Out of scope for hackathon prototype` | `N/A` |
