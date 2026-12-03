# Homelab 2.0 Phase 1.1 Backup Reconciliation

**Audit date:** December 2, 2026
**Change class:** Docs-only
**Status:** Technical discovery complete. Documentation review and merge pending.

## Executive summary

The operator compared 15 scheduled application backup scripts with `origin/main`. Thirteen matched, and Immich and Vaultwarden still show the substantive drift recorded in August. The desktop backup share was accessible and all 15 monitored series reported artifacts less than 24 hours old. The historical inventory showed multi-day gaps in off-host recovery points with no confirmed cause.

Local Restic provides recent filesystem recovery points and shares the production SSD's failure domain. No critical application restore was demonstrated, recurring independent DNS and Proxmox coverage remains incomplete, and the one-hour recovery objective remains unproven. Preserve existing repositories, recovery points, infrastructure artifacts, snapshots and alerts while policy and remediation are reviewed.

## Scope and evidence methodology

- **Repository evidence** describes intended script behavior, documented restore procedures and monitoring configuration. The [service inventory](../service-inventory.md), [backup scripts](../../scripts/backups/), [August drift audit](backup-script-drift-2026-08-21.md) and [alerting documentation](../alerting.md) provide context.
- **Operator observations** come from read-only production discovery on December 2. The operator compared deployed scripts with Git, checked local and remote inventories, confirmed the expected destination independently, and reviewed freshness and alert thresholds. Scheduling and runtime observations are attributed to the operator.
- **Inference** identifies implications of the observations, such as the shared SSD failure domain. **Proposals** are follow-up work subject to review and operator approval. This reconciliation used the supplied summary and repository files. It involved no production access or restore execution.

## Backup coverage matrix

| Scope | Operator-observed protection | Remaining recovery evidence |
|---|---|---|
| General application filesystem state | Daily Restic backup of `/srv/docker` to the production SSD | Repository integrity, application consistency and independent recovery |
| Immich | Desktop media mirror and PostgreSQL dumps | Versioned originals and a verified database, configuration and media recovery point |
| Vaultwarden | Recent versioned archive and synchronized data on desktop share | Validated archive, recovery configuration and credentials, and successful restore |
| Paperless | Recent date-matched application archive, PostgreSQL dump and Valkey archive on desktop share | Complete, usable recovery set demonstrated by restoration |
| Other 12 scheduled application backups | Recent artifacts reported for the remaining monitored series | Per-service scope, consistency, retention and recovery validation |
| DNS and Proxmox | Historical artifacts and snapshots exist | Recurring independent DNS exports and Proxmox backups with tested recovery |
| Independent offline/offsite critical-data protection | Coverage unverified in this discovery | Verified versioned copy and independent recovery credentials |

The monitored cohort is limited to 15 application series. The inventory lists additional recovery scopes, including the Books stack, whose backup design is pending.

## Production-to-repository reconciliation

The operator reports all 15 compared scripts passed shell syntax validation. Immich destination handling and Vaultwarden service recovery on failure still differ in the same substantive ways documented in the [August drift audit](backup-script-drift-2026-08-21.md). The checked-in versions express intended safeguards and need further safety improvements before promotion. Script parity and syntax checks establish comparison and parse results. Failure-path behavior and usable output require separate validation.

Paperless matches Git. General Restic orchestration and the backup freshness metrics producer are operationally managed outside Git. Record ownership and sanitized scheduling, scope and success criteria during remediation.

## Restic assessment

The operator reports Restic 0.16.4, roughly 78 GiB of local repository usage on the production system SSD, and a daily backup of `/srv/docker`. The repository opened successfully. Integrity checks and application-consistent restoration remain unverified. Loss of the production SSD can also remove this recovery copy.

Preserve the repository and all retained recovery points pending policy review. Review credential recovery, permissions, error handling, pruning, monitoring, capacity and consistency before changing its role or retention.

## Critical application recovery assessment

### Immich

The operator reports approximately 267 GiB in production media storage and in the corresponding desktop mirror. The production breakdown includes roughly 193 GiB of original uploads, 57 GiB of encoded videos and 14 GiB of thumbnails. The mirror corresponds to the configured upload mount, and the operator reports 91 remote PostgreSQL dumps. Matching sizes establish approximate totals. File integrity, database-to-media consistency and recovery coverage require verification.

Protect originals with versioning and validate that the database, originals and required configuration can be restored together. Consider excluding derived media from future offsite scope after recovery requirements and regeneration expectations are approved. Classify anonymous volume usage before considering any migration or deletion. Review the [backup script](../../scripts/backups/backup-immich.sh) and [restore runbook](../../runbooks/restore-immich.md) against the approved recovery set.

### Vaultwarden

A recent versioned archive and synchronized data were present. Script drift remains open. Improve failure handling and artifact validation, and verify that configuration and recovery credentials are available independently. Use an isolated restore to validate authentication and representative data. See the [backup script](../../scripts/backups/backup-vault.sh) and [restore runbook](../../runbooks/restore-vaultwarden.md).

### Paperless

The operator observed a recent date-matched application archive, PostgreSQL dump and Valkey archive. The repository design stages and validates artifacts before publishing them. Keep Paperless as a candidate reference for application-aware backups. Verify the complete recovery set through an isolated restore with representative document and metadata checks. See the [backup script](../../scripts/backups/backup-paperless.sh) and [restore runbook](../../runbooks/restore-paperless.md).

## Backup frequency and retention observations

- Local Restic is configured for seven daily, four weekly and six monthly recovery points. The operator observed 13 retained snapshots spanning July 31 through December 2, 2026, including seven consecutive recent daily recovery points. Policy settings and observed inventory are separate evidence.
- The operator confirmed the expected desktop CIFS destination was accessible and held approximately 316 GiB of homelab backup data. The historical off-host inventory contains multi-day gaps. Their cause, actual successful cadence and achievable recovery point objective (RPO) remain unverified.
- Repository retention rules vary by artifact. Vaultwarden and Paperless have approximately 30-day age-based archive cleanup. Immich has 14-day local dump cleanup, while the reported remote dump count is an inventory observation. Review retention, staging, capacity and preservation together before any cleanup.

## Monitoring assessment

The freshness collector had recent output at observation time and reported artifacts less than 24 hours old for all 15 application series. The operator confirmed Grafana thresholds of 72 hours for critical backups and 168 hours for noncritical backups. The [alerting documentation](../alerting.md) describes the repository collection configuration and the operationally managed producer and rules.

Modification time is a freshness signal. Backup completion, integrity and restorability remain unverified from that signal. Preserve current alerts until a reviewed replacement has been validated for Restic, stale or missing collector output, incomplete multi-artifact recovery points and failed backup attempts. Test delivery and align alert timing with the approved RPO.

## Prioritized remediation recommendations

1. **Preserve recovery options and approve policy.** Keep existing recovery points and infrastructure artifacts. Approve failure scenarios, RPO, scenario-specific recovery time objective (RTO), retention, capacity and independently recoverable credentials. Plan encrypted, versioned offline/offsite protection, including Immich originals.
2. **Reconcile and harden the critical backup jobs.** Review the Immich and Vaultwarden differences and use Paperless as a candidate reference. Validate source and destination identity, staged writes, a complete recovery-set success signal, integrity checks, concurrency, service restart and failure reporting in an isolated lab before approved promotion.
3. **Time and validate critical restores.** Start with Vaultwarden and Paperless, then validate Immich database, configuration and originals together. Update runbooks after testing. Measure service recovery with intact data separately from full storage loss.
4. **Close infrastructure coverage and monitoring gaps.** Establish independent recurring backups for both DNS configurations and Proxmox, validate sample recovery, and test backup and collector failure alerts before replacing existing rules.

Track follow-up under the [findings register](../homelab-v2/findings-register.md) and use the [migration roadmap](../homelab-v2/migration-roadmap.md) for review gates.

## Evidence limitations

This is a point-in-time operator inventory and repository review. Repository scripts and runbooks describe intent. Syntax checks, inventories, file ages, aggregate sizes and repository access each provide limited evidence. Restic integrity, application consistency, per-series success history, the cause of off-host gaps, anonymous volume contents, independent recovery credential access and end-to-end restoration require further evidence. No timed critical restore was performed. The one-hour objective remains unproven.

## Phase 1.1 completion criteria

- [x] Record the read-only comparison baseline, observed backup sources and destination, freshness, retention and unresolved coverage.
- [x] Document drift, evidence limitations and prioritized follow-up in the audit and findings register. Record the milestone in the roadmap and project overview.
- [ ] Complete documentation review and merge the four scoped files into `main`.

Phase 1.1 closes discovery and documentation after merge. Recovery readiness remains subject to the later [acceptance criteria](../homelab-v2/acceptance-criteria.md) and [recovery objectives](../homelab-v2/recovery-objectives.md).
