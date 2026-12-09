# Initial production backup deployment evidence

The owner supplied the production observations below. The isolated synthetic exercises are recorded separately. Phase 1.4, Phase 1 and production acceptance remain open. [Isolated validation](backup-runtime-validation.md)

## Shared runtime and first Vaultwarden backup

The owner reported deploying shared runtime release `6655f6a1b6ad6a78181d0a4e8095bbf522128249` and running the candidate collector in parallel with the legacy collector. Prometheus ingested the candidate metrics successfully. Legacy cron jobs and alerting were preserved.

For SEC-01, the owner remediated Vaultwarden's sensitive file permissions and provisioned a dedicated restricted SMB share with encryption in transit. The production-wide per-stack audit, backup archive confidentiality, and legacy-share hardening and retirement remain open. [SEC-01 finding](findings-register.md#sec-01-production-permissions-and-backup-confidentiality)

The first supervised production Vaultwarden candidate backup ran on December 8, 2026, at **23:34 UTC**. It completed in **6.801 seconds**, exited **0**, and registered recovery point `20261208T233428Z-9KhzPVkoVb`. The owner verified the archive and manifest, Vaultwarden health and HTTP readiness. Manual and scheduled candidate backup execution were disabled after the exercise. Candidate Vaultwarden monitoring remains enabled. Continued scheduling, alert cutover and rollback require owner review. Prometheus ingestion is the verified production monitoring scope. Production rule and routing verification and external alert delivery remain separate gates. [Monitoring evidence and residual risks](backup-monitoring-runtime-validation.md#phase-14i2-focused-notification-validation)

## Partial recovery on an independent Mint laptop

The owner independently retrieved the application image and transferred the exact registered recovery archive to a Mint laptop. The manifest and SQLite integrity checks passed. The restored database contained one user and 121 cipher records. The restored application started and reached namespace-local HTTPS readiness.

Temporary recovery-environment networking difficulties prevented functional authentication and decryption. The owner intentionally stopped further troubleshooting and verified cleanup. Functional production restore validation and representative recovery timing remain open. No RTO was established and durable restore assessments were left unchanged. [Remaining acceptance gates](acceptance-criteria.md)
