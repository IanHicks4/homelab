# Recovery objectives and backup policy

Owner requirements: critical data must be protected; important production downtime should be less than one hour. The exact scenarios and permitted data loss are not yet approved. RPO is maximum acceptable data loss; RTO is time to restore an agreed service capability. Neither is demonstrated by scheduling a backup.

## Classification and proposed objectives

| Data/service | Owner classification | Candidate RPO | Candidate RTO |
|---|---|---|---|
| DNS and management dependencies | Supporting infrastructure | On approved change | Minimal interruption during single resolver failure |
| Vaultwarden | Critical | 6 hours | Under 1 hour |
| Immich photos/videos and database | Critical | 24 hours | Under 1 hour for supported recovery scenarios; full disk loss not established |
| Paperless documents and database | Critical | 24 hours | Under 1 hour |
| Application configurations | Important | On change / 24 hours | Under 1 hour for core app recovery dependencies |
| Git repositories | Important | On push / 24 hours | 4 hours |
| Minecraft worlds | Important | 24 hours when active | 24 hours |
| Home Assistant | Important (proposed, not confirmed) | 24 hours | 4 hours |
| Movies/TV and book library | Rebuildable | No bulk-data backup required by current scope | Best effort |
| Historical monitoring/logs, experimental VM data | Optional | No historical data objective | Best effort |

Retain important application configuration even where bulk content is rebuildable. Owner must explicitly approve RPO and failure-scenario-specific RTO; no implied guarantee for hardware failure.

## Proposed recovery model

1. Preserve application-consistent recovery points: logical database exports paired with required files, configuration and compatible versions. Verify Immich coverage against actual upload/storage layout; a synchronized subset alone does not prove all originals recoverable.
2. Validate actual remote filesystem identity and accessibility before writing; automount presence alone is insufficient. Check source mount/data availability too. Avoid overwriting the only good backup or propagating accidental deletions without versioned recovery.
3. Use staged artifacts, completion manifests, integrity checks, retention after successful completion, concurrency control and restart/error handling. Test interrupted or unavailable-target scenarios in a lab.
4. Retain existing desktop destination initially and add independent, encrypted, versioned critical-data protection. Aim for three copies including source, separate storage and offline/offsite protection where feasible; keep keys and recovery instructions independently recoverable.
5. Back up both DNS configurations and necessary Proxmox guest/host settings off-host. Snapshots support short-term rollback, not disaster recovery. Preserve original Pi boot media.
6. Use an isolated restore environment. Avoid sending notifications, publishing DDNS, reusing active identities or exposing restored private apps. Verify representative data, authentication and dependencies; securely remove test copies when authorized.

Candidate retention: daily configuration/application recovery points for 14–30 days, weekly guest backups for four weeks, change-triggered config backups, quarterly restore exercises. Adjust after measuring size, growth, available capacity and actual RPO. Use incremental/deduplicated versioning where warranted; never prune the only verified recovery point.

## Existing and target alerting

The owner reports existing backup age thresholds of 72 hours (critical) and 168 hours (noncritical). See [alerting](../alerting.md). Keep current alarms initially and align future alert thresholds and retries with agreed RPO. Include missing metrics, failed backup attempts, failed service restart, mount failures and integrity failures. Measure last completed successful recovery point, not merely file modification or script invocation. Preserve alert delivery when the monitored host fails.

## One-hour feasibility

A transfer of approximately 267 GiB at an illustrative effective rate of 90 MiB/s takes about 51 minutes before provisioning, verification, database import and app startup. This is an estimate, not a throughput measurement. A full photo-library or physical-disk failure may exceed the target on current equipment. Measure recovery for container/update failure, intact-data host recovery and complete storage loss separately. Keep spare compute capacity and evaluate prepared recovery environments or independent replicas before promising a one-hour disaster RTO.

## Required records

Maintain a private backup catalog: scope, source and destination, last verified success, retention, restore procedure, encryption/key ownership, test date, measured RPO/RTO and unresolved risks. Public runbooks may use placeholders; do not commit backup files, credentials, private identities or document/photo contents.
