# Recovery objectives and backup policy

Phase 1.2 records the owner's approved recovery objectives and backup policy. Recovery point objective (RPO) is the maximum acceptable data loss measured in time. Recovery time objective (RTO) is the time allowed to restore the agreed service capability. The targets below require evidence from backup history and timed recovery exercises.

## Owner-approved recovery objectives

| Critical application | Approved RPO |
|---|---|
| Vaultwarden | 6 hours |
| Immich | 24 hours |
| Paperless | 24 hours |

| Failure scenario | Approved RTO |
|---|---|
| Failed container update | 30 minutes |
| Application database corruption | 1 hour |
| Single DNS resolver failure | Minimal interruption |
| OptiPlex OS corruption with intact data | 1 hour |
| Complete system SSD failure | 4 hours |
| External media HDD failure | 24 hours for critical data |
| Complete physical server failure | 24 hours for critical services |
| Loss of entire homelab | 72 hours, subject to replacement hardware availability |

The owner approved recovery times by failure scenario. Other workload-specific RPOs remain open. DNS and management are supporting dependencies. Application configurations, Git repositories and active Minecraft worlds are important, and Home Assistant classification remains proposed. Retain important configuration for rebuildable media services. Bulk movies, TV and books are rebuildable. Historical metrics, logs and experimental VM data are optional.

## Owner-approved backup direction

- Retain existing desktop power habits and introduce controlled backup retries. Retries can recover from temporary unavailability. They cannot guarantee an off-host RPO while the desktop remains unavailable. This is an unresolved architectural constraint.
- Retain and improve the existing local Restic repository initially. Its production SSD placement limits recovery to scenarios where that SSD remains usable. Validate integrity, scope, access and recovery during engineering.
- Use Backblaze B2 for independent encrypted Immich and Vaultwarden protection under the offsite production policy below.

## Proposed implementation defaults

Validate these schedules and retry settings before deployment.

| Scope | Proposed schedule |
|---|---|
| Vaultwarden | Every 3 hours |
| Immich and Paperless | Every 12 hours |
| Important application configuration | Daily and before major changes |
| DNS configuration | Daily and after approved changes |
| Minecraft worlds | Daily while active |
| Local Restic | Daily |

Start with a 30-minute controlled retry interval. Validate behavior when the desktop is unavailable and when retries coincide with the next scheduled run. Evaluate an online Vaultwarden database backup to minimize interruption, including whether it can be paired consistently with required files and configuration.

### Candidate retention

| Scope | Candidate retention |
|---|---|
| Critical application state and versioned Immich originals | 14 daily, 4 weekly, 6 monthly |
| Important application and DNS configurations | 7 daily, 4 weekly, 3 monthly |
| Minecraft worlds | 7 daily while active, 4 weekly |
| Local Restic | Simulate the 7 daily, 4 weekly, 6 monthly baseline and the 14 daily, 4 weekly, 6 monthly comparison policy |

Preserve all existing recovery points until replacement retention policies are validated. Measure capacity and growth, verify coverage against recovery requirements, and obtain explicit approval before pruning.

### Local Restic production policy

The owner adopted daily backups and scheduled structural verification, retention simulation and full-data verification. Snapshot deletion and pruning require separate owner approval. The validated capture age warning is 36 hours and the critical age is 48 hours for supplemental Local Restic coverage. The approved application RPOs still depend on application-aware recovery points. Sustained Local Restic performance remains to be demonstrated. [Production evidence and schedules](backup-production-validation.md#local-restic-production-migration) · [Monitoring thresholds](backup-status-engineering.md#alert-candidates-and-missing-data)

Local Restic shares the production SSD and captures a live filesystem. Exact-snapshot file restores establish representative file recovery, and full-data verification establishes stored data integrity. Representative application recovery and RTO, including recovery after losing the SSD, require functional restores and independent encrypted copies with tested credential retrieval. [Acceptance criteria](acceptance-criteria.md)

## Backup safety, monitoring and verification

- Verify source and destination filesystem identity, availability and accessibility before writing. Prevent overlapping runs, including retries. Preserve previous successful recovery points.
- Stage artifacts and publish success only after validating the complete recovery set. Use application-aware database backups paired with required files, configuration and compatible versions. Verify Immich originals against the actual storage layout and protect them with versioning.
- Report backup and service restart failures accurately. Validate unavailable storage, partial writes, overlapping attempts and restart failures in an isolated lab before promotion.
- Protect recovery credentials and verify that encryption keys and recovery instructions can be recovered independently of the systems they protect.
- Monitor the last successful complete recovery point, failed attempts, restart failures and stale or missing collector output. Include Restic in the coverage. Align future alert thresholds with applicable RPOs and test delivery. Keep existing alerts until replacements are validated. The December audit records current 72-hour critical and 168-hour noncritical thresholds. [Backup reconciliation](../audits/backup-reconciliation-2026-12-02.md)
- Perform quarterly isolated critical application restore exercises within the approved test scope. The owner [deferred further exercises using production backup artifacts](backup-production-validation.md#production-recovery-exercise-deferral) on December 14, 2026. Verify representative data, authentication and dependencies with production routes, identity reuse and notifications disabled. Time recovery from scenario onset to verified service capability and record the age of the newest usable recovery point. Maintain the independent DNS and Proxmox copies under the infrastructure backup policy. Single-resolver failover remains unverified. Functional guest recovery testing is [deferred by the owner](backup-production-validation.md#owner-accepted-guest-recovery-deferral). Preserve original Pi boot media and existing infrastructure artifacts. [Acceptance criteria](acceptance-criteria.md)

Maintain a private backup catalog with scope, source, destination, last verified success, retention, restore procedure, encryption key ownership, test timing and unresolved risks. Keep backup contents and credentials outside Git.

## Offsite production policy

The owner selected encrypted Restic repositories in Backblaze B2 for Immich and Vaultwarden only. The offsite RPO for site-wide loss is 24 hours for both workloads. Existing application-specific objectives and local backup schedules remain in effect. The approved storage budget is $5–10 per month. Preserve all recovery points. Destructive retention and pruning require separate approval. [Production evidence](backup-production-validation.md#immich-and-vaultwarden-offsite-production-deployment)

The owner reported both workloads met the 24-hour site-loss RPO during the first two unattended runs and confirmed independent access to offsite recovery credentials was addressed. Sustained RPO performance, credential retrieval during an independent disaster-recovery exercise, restore throughput and actual storage growth remain unverified. Broader independent protection remains open. [First unattended runs](backup-production-validation.md#scheduling-and-monitoring)

The December audit demonstrated no critical application restore. For scale, transferring approximately 267 GiB at an illustrative 90 MiB/s takes about 51 minutes before provisioning, verification, database import and application startup. Actual restore throughput, replacement hardware availability and dependency recovery can affect disaster recovery times. Validate intact-data recovery and full storage loss separately. [Backup reconciliation](../audits/backup-reconciliation-2026-12-02.md)

## Infrastructure backup policy

- The owner approved `homelab-weekly` for Proxmox guests 130 and 200 only. The job runs Sunday at 12:00 in `America/New_York`, uses snapshot mode and Zstandard, and keeps the last four successful backups per guest through native retention. Use native Proxmox notifications. At initial archive sizes the retained guest footprint is about 27 GiB. Preserve other guests and historical recovery artifacts. Additional jobs and ad hoc deletion or pruning require separate approval.
- Capture Proxmox host configuration manually before and after significant infrastructure changes. Encrypt the capture before publishing it to independent desktop storage and preserve historical configuration archives. [Proxmox runbook](../../runbooks/proxmox-backup-recovery.md)
- Preserve a separate portable configuration archive for each DNS resolver. The weekly guest 200 image supplements the secondary DNS configuration export. A recurring cadence for portable DNS exports remains proposed. [DNS runbook](../../runbooks/dns-backup-recovery.md)

A successful unattended Proxmox backup, delivery of native notifications, sustained backup reliability and independent credential retrieval remain unverified. Desktop availability is a dependency, and SMB transport encryption leaves guest archive at-rest confidentiality dependent on storage access controls. The owner deferred functional guest testing within the documented scope. [Phase 1.7 evidence](backup-production-validation.md#phase-17-infrastructure-protection)
