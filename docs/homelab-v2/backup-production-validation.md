# Production backup deployment and monitoring evidence

The owner supplied the production observations below. The isolated synthetic exercises are recorded separately. Phase 1.4, Phase 1 and production acceptance remain open. [Isolated validation](backup-runtime-validation.md)

## Shared runtime and first Vaultwarden backup

The owner reported deploying shared runtime release `6655f6a1b6ad6a78181d0a4e8095bbf522128249` and running the candidate collector in parallel with the legacy collector. Prometheus ingested the candidate metrics successfully. Legacy cron jobs and alerting were preserved.

For SEC-01, the owner remediated Vaultwarden's sensitive file permissions and provisioned a dedicated restricted SMB share with encryption in transit. The production-wide per-stack audit, backup archive confidentiality, and legacy-share hardening and retirement remain open. [SEC-01 finding](findings-register.md#sec-01-production-permissions-and-backup-confidentiality)

The first supervised production Vaultwarden candidate backup ran on December 8, 2026, at **23:34 UTC**. It completed in **6.801 seconds**, exited **0**, and registered recovery point `20261208T233428Z-9KhzPVkoVb`. The owner verified the archive and manifest, Vaultwarden health and HTTP readiness. Manual and scheduled candidate backup execution were disabled after the exercise. Candidate Vaultwarden monitoring remains enabled. The first exercise verified Prometheus ingestion. The monitoring integration was verified separately under D.4.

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
| Candidate schedule | Disabled |

MON-F01 retains its accepted residual risk. Deferred monitoring scenarios, functional production restoration, establishment of a production RTO, remaining SEC-01 work and individual scheduler cutover approval remain open. [Monitoring limits](backup-monitoring-runtime-validation.md#phase-14i2-focused-notification-validation) · [SEC-01](findings-register.md#sec-01-production-permissions-and-backup-confidentiality)

## Partial recovery on an independent Mint laptop

The owner independently retrieved the application image and transferred the exact registered recovery archive to a Mint laptop. The manifest and SQLite integrity checks passed. The restored database contained one user and 121 cipher records. The restored application started and reached namespace-local HTTPS readiness.

Temporary recovery-environment networking difficulties prevented functional authentication and decryption. The owner intentionally stopped further troubleshooting and verified cleanup. Functional production restore validation and representative recovery timing remain open. No RTO was established and durable restore assessments were left unchanged. [Remaining acceptance gates](acceptance-criteria.md)
