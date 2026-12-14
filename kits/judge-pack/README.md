# Kit 3: Judge Pack & Claims Auditor

Clean-room, copy-and-own judge-facing documentation templates (`JUDGES.md`, `TRACEABILITY.md`, `CLAIMS.md`, `HONEST_LIMITS.md`, `VIDEO_SCRIPT.md`) plus a pure-stdlib pre-submission auditor (`claims_check.py`) that catches unpopulated placeholders, missing `README.md`, dead evidence file paths, and unbacked `Implemented` rows (including backticked statuses).

## Design Provenance & Licence

- **Code & template licence:** Original clean-room templates and Python script written for `hackathon-kb` (safe for MIT hackathon templates; zero code or prose copied from extracted submissions).
- **Inspired by vault winning moves & projects:**
  - [`judge-walkthrough-script`](../../../vault/winning-moves/judge-walkthrough-script.md), [`requirements-traceability-map`](../../../vault/winning-moves/requirements-traceability-map.md), [`claims-evidence-ledger`](../../../vault/winning-moves/claims-evidence-ledger.md), [`honest-limits-section`](../../../vault/winning-moves/honest-limits-section.md), [`timed-demo-video-script`](../../../vault/winning-moves/timed-demo-video-script.md).
  - MIT vault sources: `footballytics`, `matchcast`, `talkback`, `pitch-ledger`, `absolute-scenes`. Ideas also informed by `matchcut` (unlicensed project note — ideas only, written from scratch).

## 60-Second Drop-In Checklist

1. Copy `templates/*.md` into your repo root (or `docs/`) and `scripts/claims_check.py` into `scripts/` (`JUDGES.md` or `JUDGE_SCRIPT.md` is accepted alongside root `README.md`, `TRACEABILITY.md`, `CLAIMS.md`, and `HONEST_LIMITS.md`).
2. Replace every `<placeholder>` cleanly during planning (`/hackathon-start`) and update status rows mid-build.
3. Run the auditor locally or in CI before filming your demo (pure Python stdlib, Python 3.12+):
   ```bash
   python scripts/claims_check.py --repo .
   ```
4. Run `pytest tests/test_judge_pack.py` (requires `pytest`) to verify the auditor checks cleanly.
