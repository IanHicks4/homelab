# Migration roadmap

Hybrid implementation, one reviewed change at a time. Phase 0 completed with PR #49, Phase 1.1 with PR #50, and Phase 1.2 with PR #51. The Phase 1.3a safeguards merged in PR #52, the Phase 1.3b Vaultwarden integration in PR #53, and the Phase 1.3c.1 Immich integration in PR #54. The Phase 1.3c.2 Paperless integration merged in PR #55. The Phase 1.3d local Restic integration merged in PR #56. Phase 1.3e merged in PR #57. Phase 1.3f provides deployment and scheduling candidates for repository review. Production work requires separate approval.

| Phase | Work | Exit gate |
|---|---|---|
| 0 | Complete. Reviewed requirements, architecture, findings and decisions | Planning baseline merged in PR #49 |
| 1 | Recovery readiness: reconcile backups, verify coverage, correct runbooks, isolated restore tests, DNS and guest backups | Critical recovery points and rollback tested; unresolved recovery risks explicitly accepted or blocked |
| 2 | Network foundation: address plan, DHCP, ingress, router hardening and Tailnet flows | Approved access matrix, local recovery path, successful positive/negative access tests |
| 3 | Infrastructure automation: Ansible baseline, inventory, safe secret references, drift checks and validation | Repeatable lab provisioning and human-controlled promotion |
| 4 | DNS rebuild: Pi on spare media, secondary modernization, shared config, recursion and failover | Independent resolvers, boot recovery, matched intended filtering, preserved remote access |
| 5 | Proxmox modernization: guest backups, package/daemon review, boot order, templates and archive decisions | Guest restore and provisioning tested; no unapproved removal |
| 6 | Observability: staged independent monitoring, logging and alerting | Alerts and management access survive controlled production-host outage |
| 7 | Production modernization: Compose, mounts, proxy and service isolation, image and update policy | Workload-by-workload security, health, integrity and rollback validated |
| 8 | Virtual networking lab: isolated bridge, firewall, policies | No unauthorized household/management access; intended egress works |
| 9 | Engineering platform: isolated Git/CI/Codex, optional GPU inference | Scoped runner/agent access, test pipeline, measured optimization |
| 10 | Operational acceptance: recovery drills, security and performance verification | Criteria in [acceptance criteria](acceptance-criteria.md) satisfied or exceptions approved |

## Phase 1 implementation sequence

| Task | Scope | Prerequisite / validation |
|---|---|---|
| 1.1 | Complete. Read-only backup reconciliation | [December 2 audit and milestone updates](../audits/backup-reconciliation-2026-12-02.md) merged in PR #50 |
| 1.2 | Complete. Owner-approved recovery policy | [Recovery policy](recovery-objectives.md) merged in PR #51 |
| 1.3 | Backup engineering in Git and the lab. In progress | Validate the scoped tasks below and review results before deployment |
| 1.4 | Prepare recovery and deployment procedures | Verify current paths, artifact structure, service identifiers, versions, networks, mounts and credential recovery. Prepare rollout, rollback and validation procedures |
| 1.5 | Controlled Vaultwarden and Paperless rollout and restore validation | Approve each cutover individually. Time isolated restores using approved data handling with production routes and identity reuse disabled |
| 1.6 | Address Immich rollout and recovery | Verify originals, configuration, database coverage, integrity and measured recovery timing. Obtain individual cutover approval |
| 1.7 | Protect infrastructure | Export both DNS configs, capture Unbound and necessary host settings, create verified off-host Proxmox backups; test a guest restore |
| 1.8 | Independent protection and alerts. Pending | Evaluate and approve a destination, establish an independent copy for irreplaceable data, and validate credential recovery and alert delivery before replacing existing alerts |
| 1.9 | Review Phase 1 gate | Document test evidence, gaps and owner decisions before disruptive network/DNS changes |

### Phase 1.3 backup engineering

Use small PRs and isolated lab validation, then seek separate approval for production promotion. Lab integration, alert delivery validation and per-workload cutover remain pending.

| Task | Scope | Validation |
|---|---|---|
| 1.3a | [Shared safeguards](backup-engineering.md) merged in PR #52. Scheduling and retries designed | Real filesystem tests, scheduler implementation and production promotion remain pending |
| 1.3b | [Vaultwarden quiesced backup](vaultwarden-backup-engineering.md) merged in PR #53 | Real CIFS and service validation, monitoring compatibility, isolated application restore and production promotion remain pending |
| 1.3c.1 | [Immich versioned backup](immich-backup-engineering.md) merged in PR #54 | Dedicated repository provisioning, persistence classification, runtime validation, application restore, monitoring, scheduling and production promotion remain pending |
| 1.3c.2 | [Paperless backup](paperless-backup-engineering.md) merged in PR #55 with synthetic recovery-set extraction and failure tests | Writer coordination, CIFS validation, isolated application recovery, monitoring compatibility, scheduling and production promotion remain pending |
| 1.3d | [Local Restic and retention engineering](restic-backup-engineering.md) merged in PR #56 | Validate with genuine Restic 0.16.4 in a disposable lab. Production credential recovery, permissions, capacity, integrity, restoration and separate retention approval remain gates |
| 1.3e | [Backup status reporting](backup-status-engineering.md) merged in PR #57 | Exercise PromQL with the deployed Prometheus tool version, validate exact selectors and alert delivery, and preserve legacy coverage until each workload passes cutover |
| 1.3f | [Versioned deployment and scheduling](backup-deployment-engineering.md) implemented for repository review | Complete [lab validation](backup-deployment-lab-validation.md) with real systemd, tools, CIFS and disposable stacks. Approve individual cutovers and retain existing cron jobs and alerts until replacements are verified |

The owner accepted the Phase 1.3f paths and scheduler candidates as architectural direction. They remain deployment design inputs. Each actual deployment requires individual change approval.

Phase 1.4 validation found a mount-enumeration incompatibility and gaps in the synthetic tests. Track LAB-001, LAB-002, LAB-003, LAB-008 and LAB-009 through the [corrective release validation checklist](backup-deployment-lab-validation.md#phase-14-corrective-release-validation). The subsequent isolated run produced a local Restic snapshot and completed record, but an event redirection defect prevented status registration. LAB-010 and LAB-011 address the event and regression coverage. Operator approval, isolated validation of exact registration and exact-ID restore evidence remain open. See the [event validation procedure](backup-deployment-lab-validation.md#lab-010-and-lab-011--local-restic-publication-event).

Phase 1.4d identified a stacked CIFS automount rejected during preflight. LAB-014 corrects mount identity selection and LAB-015 covers both the autofs/CIFS stack and an unexpected cover. Live cold and warm preflight, overmount and offline rejection, remote recovery-set publication, and preservation of earlier sets still require [operator validation in the isolated VM](backup-deployment-lab-validation.md#lab-014-and-lab-015--stacked-cifs-automounts).

## Change execution

For each task: inspect current state and Git; define blast radius and expected downtime; preserve data and prior configuration; validate in an isolated lab; obtain explicit approval for production/security-sensitive changes; execute one scoped change; validate both intended operation and denied paths; reconcile verified state into Git.

For Pi migration, verify secondary DNS alone and administrative recovery first; preserve original microSD and account for Tailnet identity/routing. For network access changes, maintain local console access and known rollback. For application moves, stage and test replacement before switching ingress and preserve original state. Stop and roll back if health, data integrity, access or downtime criteria fail.

See [change control](../change-control.md) and [PR review checklist](../pr-review-checklist.md). Schedule actual maintenance windows with the owner; no background work or automatic deployment is implied.
