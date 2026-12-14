# Judge It in 3 Minutes

- **Live URL:** `<https://your-demo-url.example.com>`
- **Access:** No login required (`<or list judge credentials / one-click demo toggle>`)
- **Cold-start note:** `<First load after idle may take ~15s while container warms up>`

## Timed Click Path (Matches Demo Video 1:1)

| Time | Exact Click / Deep Link | What It Proves | Criterion |
|---|---|---|---|
| `0:00` | `<Landing URL or preloaded sample button>` | Immediate value in 10 seconds with zero empty dashboard | `ux` |
| `0:30` | `<Primary workflow trigger>` | Core mechanism runs live against real/seeded inputs | `technical` |
| `1:15` | `<Sponsor integration view / trace link>` | Load-bearing sponsor feature in active execution | `sponsor-tech` |
| `2:00` | `<Error-injection / telemetry pill expand>` | Safety gate catches fake stat and verifies receipts | `innovation` |
| `2:40` | `<Final visual output / summary panel>` | Clear domain impact ready for end users | `presentation` |

## One-Moment Demo Story

- **Scenario:** `<Describe the single concrete event traced end-to-end across every stage>`
- **Caught Failure Beat:** `<Explain where the deterministic gate rejects or repairs a bad claim live>`

## Feature-to-Location Map

| Feature | Where in UI | Where in Code | Verification Command |
|---|---|---|---|
| `<Core deterministic engine>` | `<Panel / Pill name>` | `` `<deterministic_engine/domain_metrics.py>` `` | `` `pytest` `` |

## Demo Troubleshooting

| Symptom | Fast Recovery |
|---|---|
| External API rate-limit or outage | Set `DEMO_MODE=offline` and reload the seeded fixture view |
| Audio muted on first click | Click the explicit unmute / start-session control in the header |
