# Production backup deployment and monitoring evidence

The owner supplied the production observations below. The isolated synthetic exercises are recorded separately. Phase 1.4, Phase 1 and production acceptance remain open. [Isolated validation](backup-runtime-validation.md)

## Shared runtime and first Vaultwarden backup

The owner reported deploying shared runtime release `6655f6a1b6ad6a78181d0a4e8095bbf522128249` and running the candidate collector in parallel with the legacy collector. Prometheus ingested the candidate metrics successfully. Legacy cron jobs and alerting were preserved.

For SEC-01, the owner remediated Vaultwarden's sensitive file permissions and provisioned a dedicated restricted SMB share with encryption in transit. The production-wide per-stack audit, backup archive confidentiality, and legacy-share hardening and retirement remain open. [SEC-01 finding](findings-register.md#sec-01-production-permissions-and-backup-confidentiality)

The first supervised production Vaultwarden candidate backup ran on December 8, 2026, at **23:34 UTC**. It completed in **6.801 seconds**, exited **0**, and registered recovery point `20261208T233428Z-9KhzPVkoVb`. The owner verified the archive and manifest, Vaultwarden health and HTTP readiness. Manual and scheduled candidate backup execution were disabled after the exercise. Vaultwarden V2 monitoring stayed enabled. The first exercise verified Prometheus ingestion. The monitoring integration was verified separately under D.4.

## D.4 production monitoring integration

**Passed on December 10, 2026, per the owner.** Prometheus 3.14.0 was recreated using the original image. All three existing scrape targets and all 38 recording rules were healthy. All 15 observed legacy backup metric series were retained. The deployed rules file SHA256 was `00ffc085c2ba1793bcdc10edcb37f37b35461bc793e374484d34333f8c8e1a69`. The repository copy matched that digest and the reviewed PR #68 file. [Authoritative rules and deployment](../alerting.md#production-recording-rules)

The owner deployed Grafana 13.2.2 alerts using the merged PR #73 utility and verified all 23 candidate rules and five scoped notification routes. The five legacy rules, legacy contact point and legacy template matched their pre-deployment inventory. Discord received a genuine Vaultwarden critical freshness notification. After the second supervised backup published and the collector refreshed, the predicate changed from `1` to `0` and Discord received the genuine resolved notification under the revised template. [Deployment runbook](../../runbooks/deploy-grafana-backup-v2.md) · [PR #73](https://github.com/IanHicks4/homelab/pull/73)

### Second supervised Vaultwarden backup

| Item | Owner-reported result |
| --- | --- |
| Start | 2026-12-10 01:36:30 UTC |
| Completion | 2026-12-10 01:36:37 UTC |
| Runtime and exit | 6.913 seconds, exit code 0 |
| Recovery ID | `20261210T013637Z-mx1HjAOEZO` |
| Destination and registration | Destination verified and durable recovery registered |
| Service | Vaultwarden returned HTTP 200 and subsequently reported healthy in Docker |
| Protected workload configuration | Restored byte for byte |
| Candidate schedule during this exercise | Disabled |

MON-F01 retains its accepted residual risk. Deferred monitoring scenarios, functional production restoration, establishment of a production RTO, remaining SEC-01 work and individual scheduler cutover approval remain open. [Monitoring limits](backup-monitoring-runtime-validation.md#phase-14i2-focused-notification-validation) · [SEC-01](findings-register.md#sec-01-production-permissions-and-backup-confidentiality)

## D.6 Vaultwarden production migration

**Accepted by the owner.** The owner performed the scheduler cutover on December 10, 2026, at approximately 02:10 UTC and explicitly accepted the incomplete functional production restoration risk for this migration. These are owner-reported observations.

- The active release remained `6655f6a1b6ad6a78181d0a4e8095bbf522128249`. The original root crontab SHA256 was `78b0a3866d4cc74c76b043e4f51d0ff27a5fc5e35288d2c0e08b3d00bce73ee6`. Only the legacy Vaultwarden entry was commented out. All other entries were preserved.
- Vaultwarden's `scheduled.backup` changed from `false` to `true`, and `manual.backup` remained `false`. The `homelab-backup@vaultwarden.timer` was enabled and active. The shared status collector stayed active, and the other candidate workload timers remained inactive.
- Vaultwarden now uses the V2 three-hour fixed-UTC schedule, with bounded retries for qualifying destination preflight outages and a six-hour recovery point objective. The legacy script, historical archives and legacy collector are retained. [Schedule and rollback](backup-deployment-engineering.md#vaultwarden-production-rollback)

### First scheduled production backup

| Item | Owner-reported result |
| --- | --- |
| Regular dispatch | 2026-12-10 02:15:01 UTC |
| Completion and exit | 2026-12-10 02:15:08 UTC, exit code 0 |
| Attempt ID | `430d843f-5767-4d06-9484-2241b8ceaaba` |
| Recovery ID | `20261210T021507Z-CEDlMbXFZ0` |
| Manifest SHA256 | `e7f451889b6ef70a5a3f54fbec57f0411e835d0bfcad397c4d2f035a533a3d2f` |
| Capture and registration | Quiesced SQLite. Destination verified and durable recovery registered |
| Scheduler state | No pending retry, finalization or abandoned attempt |
| Application | Docker health healthy and HTTP readiness 200 |
| Next eligibility tick | 02:20:03 UTC. No additional backup. Recovery ID, attempt ID and scheduler window stayed the same |
| Prometheus | New recovery capture age approximately 343 seconds |

### Monitoring transition

The owner had already accepted genuine Discord firing and resolution in D.4. The owner removed the temporary Grafana deployment service account and token, and removed only Vaultwarden from the legacy **Critical Backups Stale** PromQL allowlist. Vaultwarden now uses V2 alert coverage, with all other legacy monitoring retained. The selector change is owner-reported. Independent Grafana readback and evaluation of the remaining workloads were outside this verification. [Selectors and alert rollback](../alerting.md#vaultwarden-legacy-alert-rollback)

Functional production restoration, production RTO, SEC-01, independent encrypted backup protection, MON-F01 residual risk, deferred monitoring scenarios and independent monitoring during primary-host loss remain open. Phase 1 and the overall backup migration remain open. [Acceptance criteria](acceptance-criteria.md)

## Partial recovery on an independent Mint laptop

The owner independently retrieved the application image and transferred the exact registered recovery archive to a Mint laptop. The manifest and SQLite integrity checks passed. The restored database contained one user and 121 cipher records. The restored application started and reached namespace-local HTTPS readiness.

Temporary recovery-environment networking difficulties prevented functional authentication and decryption. The owner intentionally stopped further troubleshooting and verified cleanup. Functional production restore validation and representative recovery timing remain open. No RTO was established and durable restore assessments were left unchanged. [Remaining acceptance gates](acceptance-criteria.md)
