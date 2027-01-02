# Migration roadmap

Hybrid implementation, one reviewed change at a time. Phase 0 completed with PR #49, Phase 1.1 with PR #50, and Phase 1.2 with PR #51. The Phase 1.3a safeguards merged in PR #52, the Phase 1.3b Vaultwarden integration in PR #53, and the Phase 1.3c.1 Immich integration in PR #54. The Phase 1.3c.2 Paperless integration merged in PR #55. The Phase 1.3d local Restic integration merged in PR #56. Phase 1.3e merged in PR #57 and Phase 1.3f in PR #58. The owner accepted Phase 1 on December 14, 2026 with residual risks and operational follow-ups. The owner [accepted Phase 2](acceptance-criteria.md#phase-2-owner-acceptance) on December 20, 2026 and approved Phase 3 planning. Production work requires separate approval.

| Phase | Work | Exit gate |
|---|---|---|
| 0 | Complete. Reviewed requirements, architecture, findings and decisions | Planning baseline merged in PR #49 |
| 1 | Accepted December 14, 2026 with documented residual risks. Recovery readiness: reconcile backups, verify coverage, correct runbooks, isolated restore tests, DNS and guest backups | Critical recovery points and rollback tested; unresolved recovery risks explicitly accepted or blocked |
| 2 | [Network foundation](phase-2-network-planning.md). Owner accepted NET-01 through NET-04 with [residual risks and follow-ups](phase-2-network-planning.md#acceptance-evidence-and-follow-ups) on December 20, 2026. | Approved access matrix, local recovery path, successful positive/negative access tests |
| 3 | [Infrastructure automation](phase-3-automation.md): Reusable Ansible host baselines, inventory, safe secret references, drift checks, validation and foundations for assessment, safe deployment and controlled maintenance | Repeatable lab provisioning and human-controlled promotion |
| 4 | DNS rebuild: Pi on spare media, secondary modernization, shared config, recursion and failover. Reuse automation where appropriate | Independent resolvers, boot recovery, matched intended filtering, preserved remote access |
| 5 | Proxmox modernization: guest backups, package/daemon review, boot order, templates, end-to-end VM provisioning from code, guest lifecycle and archive decisions | Guest restore and provisioning tested; no unapproved removal |
| 6 | Observability: staged independent monitoring, logging and alerting with visibility into update readiness, maintenance outcomes and configuration drift | Alerts and management access survive controlled production-host outage |
| 7 | Production modernization: Compose, mounts, proxy and service isolation, image and update policy. Adopt Git-managed Compose and selected application settings with controlled container updates per workload | Workload-by-workload security, health, integrity and rollback validated |
| 8 | Virtual networking lab: isolated bridge, firewall, policies | No unauthorized household/management access; intended egress works |
| 9 | Engineering platform: isolated Git/CI/Codex, optional GPU inference | Scoped runner/agent access, test pipeline, measured optimization |
| 10 | Operational acceptance: reconstruction and recovery drills, maintainability, operational readiness, security and performance verification | Criteria in [acceptance criteria](acceptance-criteria.md) satisfied or exceptions approved |

## Working priorities

The owner approved the original priorities on December 30, 2026. The list reflects progress through January 1, 2027. Dependencies, phase gates and subsequent owner decisions govern the order. Phase 3 builds reusable capabilities. Later phases can proceed through their gates without automating every production service first.

1. Reconcile modernization objectives and documentation.
2. The owner completed the Immich v4 readiness assessment and [v4.0.1 application upgrade](backup-production-validation.md#immich-v401-upgrade) on December 30, 2026.
3. Lab work through PR #134 covers local and remote Linux package assessment, local Docker inventory, selected registry digest comparisons and Immich release discovery against a recorded baseline. Production assessment remains pending.
4. The owner completed [VM 170 toolchain bootstrap](phase-3-automation.md#vm-170-toolchain-bootstrap). From codex-lab the owner demonstrated [isolated Ubuntu deployment, idempotency and timezone drift remediation](phase-3-automation.md#linux-baseline-validation-on-vm-160).
5. The owner approved this progression for operational automation. Playbook 12 remains limited to VM 160.
   - **A. Controller security and commissioning.** The owner completed [baseline adoption](phase-3-automation.md#controller-baseline-adoption), local assessment, privilege correction, Tailnet enrollment and guest firewall activation. The owner [accepted scoped operation](phase-3-automation.md#vm-170-scoped-acceptance) on January 1, 2027 with [remaining work](phase-3-automation.md#remaining-controller-commissioning).
   - **B. Controlled patch management.** Validate conservative planning separately before considering execution engineering.
   - **C. Centralized infrastructure and container assessment.** Expand only to approved targets.
6. Develop Docker host provisioning and controlled service deployment.
7. Extend automation to application configuration.

**Lessons from Immich.** Match deployed versions to immutable image IDs or digests and compare configuration checksums with the reviewed revision. Check application migration requirements against client versions, database extensions and the mounts covered by backups. Verify the recovery point’s source, integrity and capture age before deciding how much change could be lost. Update only the selected services, then check mounts, health and user workflows. Track subsequent backup and restore evidence separately.

Development and lab validation remain on codex-lab. Under [ADR-026](architecture-decisions.md), VM 170 is accepted for owner-controlled local operation. Production target assessment and management require distinct approvals. Validate an owner-initiated assessment before considering separately approved scheduling. Maintenance requires explicit owner approval and manual initiation.

**Hybrid maintenance model.** The owner approved the architecture on January 1, 2027. This approval grants no authorization for installation, scheduling, deployment or execution.

- Retain Ubuntu automatic security maintenance where appropriate. Make separate maintenance decisions for Proxmox, production Ubuntu hosts and containers. Review each third-party repository individually, including the Tailscale repository.
- Use Ansible for assessment and reporting. Support both conservative bulk upgrades and individual package selection. Implement conservative transactions first.
- Tailor recovery preparation to the risk of each change. Ansible manages reboots only after explicit owner approval and then verifies host and service recovery.
- Start with native Ansible playbooks. Defer any additional interface until operational experience informs that decision.

Track [assessment progress and deferred role work](phase-3-automation.md#deferred-engineering-improvements) alongside commissioning.

## Deferred AI operating governance review

Review alignment across ChatGPT, Codex and repository instructions. Distinguish advisory, repository and infrastructure execution authority. Examine explicit authorization for host access, including read-only access and delegated execution, alongside instruction precedence and technical enforcement boundaries. Validate proposed changes in representative scenarios before adopting trusted instructions. This future review changes no current permissions or policy.

## Long-term automation objectives

These objectives guide future reviews. They grant no execution or deployment authority. The owner selected a dedicated controller on December 31, 2026. Start with CLI access, scheduled read-only assessments and manually initiated, owner-approved maintenance. Scheduling details, VM provisioning tools, application API permissions and any future approval workflow remain open.

### Provisioning and reconstruction

Reproduce infrastructure from version-controlled definitions. Provision Proxmox VM resources from code, bootstrap guests with cloud-init and use Ansible for ongoing Linux configuration, Docker host setup and monitoring and logging enrollment. Extract roles where reuse justifies them.

Demonstrate reconstruction progressively with a standard Ubuntu guest, a Docker host, a stateless Compose application, a stateful application and a multi-container stack such as the arr stack. Combine reviewed definitions with authorized secret sources and verified backups. Preserve Phase 1 backup ownership, release mechanisms, restore runbooks and [recovery requirements](recovery-objectives.md). Duplicating or replacing working backup systems requires separate review.

### Services and applications

Apply [configuration ownership](phase-3-automation.md#configuration-ownership) per resource. For explicitly adopted resources, use reviewed Git definitions for Compose lifecycle, environment-specific variables, protected secret references and application settings through managed files or supported APIs. Control deployment and recreation, detect drift and obtain approval before remediation.

The owner prioritizes future arr stack reconstruction. Candidates include Sonarr, Radarr, Prowlarr, Bazarr, Seerr, qBittorrent, Gluetun and Recyclarr. Integrate existing tools and retain application ownership where appropriate. Assign one authority per setting. Recyclarr keeps control of its adopted resources unless a separate decision changes that boundary.

### Centralized update assessment and maintenance

Start with the OptiPlex production host, P360 Proxmox host, selected VMs beginning with codex-lab, and Docker workloads. Raspberry Pi, Pi-hole and other approved devices may follow. Use platform-specific methods and distinguish verified findings, unknowns and incomplete evidence at each step.

- **Availability.** Identify available BIOS and firmware, OS releases and packages, kernels, Proxmox components, Docker Engine and Compose releases, container image versions and digests, and relevant application and development dependencies.
- **Applicability.** Compare candidates with managed hardware, installed versions, deployed images and configuration. Identify affected workloads, breaking changes and migration requirements.
- **Readiness.** Evaluate prerequisites, compatibility, health, backup and recovery implications, expected downtime and maintenance conditions.

Keep assessment, recommendation, owner approval and execution separate. Discovery grants no installation authority. Develop reusable procedures to recheck health and recovery readiness, sequence selected package and application updates by dependency, account for reboots, validate services afterward, recover on failure and report sanitized outcomes. Exclude automatic production patching, unattended container recreation, firmware installation and automatic drift remediation.

## Phase 1 implementation sequence

| Task | Scope | Prerequisite / validation |
|---|---|---|
| 1.1 | Complete. Read-only backup reconciliation | [December 2 audit and milestone updates](../audits/backup-reconciliation-2026-12-02.md) merged in PR #50 |
| 1.2 | Complete. Owner-approved recovery policy | [Recovery policy](recovery-objectives.md) merged in PR #51 |
| 1.3 | Backup engineering in Git and the lab. In progress | Validate the scoped tasks below and review results before deployment |
| 1.4 | Core isolated validation completed for all four backup workloads, including the scheduled retry, retention dry-run and Vaultwarden forced-recovery exercises | Phase stays open for remaining scheduler and failure coverage, representative recovery and deferred monitoring cases. [Runtime evidence](backup-runtime-validation.md) |
| 1.5 | Controlled Vaultwarden and Paperless rollout and restore validation | Vaultwarden scheduler and monitoring migration accepted in D.6. The owner accepted Paperless V2 execution, scheduling and monitoring on December 11. Functional production restores and representative RTO remain open for both workloads. [Paperless production evidence](backup-production-validation.md#paperless-production-migration) |
| 1.5a | Harden sensitive production files and SMB backup access | Verify effective access and backup confidentiality before closing SEC-01. [Production security hardening](#production-security-hardening) |
| 1.6 | Address Immich rollout and recovery | The owner accepted production scheduler and monitoring cutover and the online database-first consistency risk. Full independent production restoration, representative RTO and sustained RPO verification remain open. [Production evidence](backup-production-validation.md#immich-production-migration) |
| 1.7 | Protect infrastructure | Both DNS exports, the hypervisor configuration archive and initial guest backups verified. Successful unattended guest backups and native notification delivery remain open. Guest testing is [deferred with owner acceptance](backup-production-validation.md#owner-accepted-guest-recovery-deferral). [Production evidence](backup-production-validation.md#phase-17-infrastructure-protection) |
| 1.8 | Independent protection and alerts. Owner reported two successful unattended Immich and Vaultwarden offsite runs and confirmed independent recovery credential access | Sustained RPO, credential retrieval during an independent disaster-recovery exercise, offsite-specific Discord delivery and broader protection remain open. [Production evidence](backup-production-validation.md#immich-and-vaultwarden-offsite-production-deployment) |
| 1.9 | Phase 1 accepted December 14, 2026 | Carry outstanding validation, operational and backlog items forward. [Phase 1 acceptance record](acceptance-criteria.md#phase-1-owner-acceptance) |

### Phase 1.3 backup engineering

Use small PRs and isolated lab validation, then seek separate approval for production promotion. Remaining lab integration, monitoring scenarios and per-workload cutover gates are tracked below.

| Task | Scope | Validation |
|---|---|---|
| 1.3a | [Shared safeguards](backup-engineering.md) merged in PR #52 | Real ext4, CIFS identity and publication checks, and active Vaultwarden transfer interruption passed in isolation. Other active-transfer cases and the production rollout remain open |
| 1.3b | [Vaultwarden quiesced backup](vaultwarden-backup-engineering.md) merged in PR #53 | Core isolated functional validation, active CIFS interruption and scheduled outage retry passed. Genuine isolated forced termination and independently assessed service recovery passed. D.6 production scheduler and monitoring migration accepted. Functional production restore and production RTO remain open |
| 1.3c.1 | [Immich versioned backup](immich-backup-engineering.md) merged in PR #54. Core manual backup, historical restore, outage and cooperative cancellation passed in Phase 1.4g | Scheduled outage retry passed in isolation. Production repository provisioning and the scoped persistence review were completed. The owner accepted scheduler and monitoring cutover after a successful scheduled backup. Recovery limits are tracked in Phase 1.6 |
| 1.3c.2 | [Paperless backup](paperless-backup-engineering.md) merged in PR #55. Core manual backup, historical restore, outage and cooperative cancellation passed in Phase 1.4f | PR #77 added staged coordination and a managed checker. Production execution, scheduling and monitoring are accepted. The owner verified the compatibility fix and resolution of both incident alerts in Grafana and Discord. Production restore and sustained RPO remain open. [Paperless production evidence](backup-production-validation.md#paperless-production-migration) |
| 1.3d | [Local Restic and retention engineering](restic-backup-engineering.md) merged in PR #56 | Core checks, dry runs, restores, regular backup dispatch and genuine cancellation passed in the lab. Scheduled retention dry-run passed in isolation. The owner completed production backup migration, maintenance scheduler adoption and legacy script retirement. First unattended production maintenance runs remain open. [Local Restic production evidence](backup-production-validation.md#local-restic-production-migration) |
| 1.3e | [Backup status reporting](backup-status-engineering.md) merged in PR #57. PR #68 added candidate monitoring routes and resolution wording | Focused isolated notification validation complete. MON-F01 is mitigated with accepted residual risk. D.4 operational monitoring integration passed in production. Deferred monitoring cases remain open |
| 1.3f | [Versioned deployment and scheduling](backup-deployment-engineering.md) merged in PR #58 | Real supervised invocation and fixture-based containment exercised. Complete remaining [lab and rollout gates](backup-deployment-lab-validation.md) and preserve legacy schedules and alerts until each replacement is verified |

The owner accepted the Phase 1.3f paths and scheduler candidates as architectural direction. They remain deployment design inputs. Each actual deployment requires individual change approval.

Phase 1.4 validation found a mount-enumeration incompatibility and gaps in the synthetic tests. LAB-001, LAB-002, LAB-003, LAB-008 and LAB-009 are documented in the [corrective release checklist](backup-deployment-lab-validation.md#phase-14-corrective-release-validation). After PR #60, LAB-010 and LAB-011 passed isolated runtime validation for exact Local Restic registration and restoration. [Local Restic results](backup-runtime-validation.md#local-restic)

PR #61 corrected the stacked CIFS automount defect. LAB-014 and LAB-015 are closed for the tested behavior, including destination replacement after staging. Active-transfer stalls and disconnects remain open. [CIFS results](backup-runtime-validation.md#cifs-and-automount)

PR #63 corrected LAB-016. Phase 1.4f verified the genuine root-source path and two manifest-verified Paperless recovery points, historical application restoration, a cold Samba outage and cooperative cancellation during application shutdown. PR #71 closed LAB-020 for the test synchronization defect. The owner subsequently confirmed the deployed topology and managed checker and reported the writer scope during production adoption. [Paperless production evidence](backup-production-validation.md#paperless-production-migration) · [Paperless results and issue register](backup-runtime-validation.md#paperless)

Phase 1.4g resolved the LAB-022 provisioning procedure and verified the LAB-023 correction from PR #65. Two exact Immich snapshots, a historical application restore, a cold CIFS outage and cooperative cancellation during SQL export passed. LAB-020 did not recur in that run. [Immich runtime results](backup-runtime-validation.md#immich)

Phase 1.4h accepted regular Local Restic timer dispatch with durable registration and no duplicate backup in the observed window. MON-01 through MON-08 passed in isolation. The operator confirmed Vaultwarden's explicit successful recovery assessment. After focused Phase 1.4i.2 validation of PR #68, the owner accepted that workload alerts can still stop firing during telemetry loss. [Monitoring and scheduler results](backup-monitoring-runtime-validation.md) · [Focused validation and deferred cases](backup-monitoring-runtime-validation.md#phase-14i2-focused-notification-validation)

D.4 production monitoring integration passed, including genuine Vaultwarden firing and resolution under the revised template. [D.4 production evidence](backup-production-validation.md#d4-production-monitoring-integration)

The owner confirmed that all four V2 backup schedulers are operational in production. The owner formally accepted Phase 1 with documented residual risks and authorized Phase 2 planning. The remaining Phase 1.4 scheduled and failure-path exercises, first unattended production Restic maintenance and deferred monitoring checks carry forward as operational follow-ups. Sustained RPO, SEC-01, broader independent encrypted protection and monitoring, DNS and Proxmox recovery, and replacement-hardware recovery remain open in their respective backlogs. Functional production application recovery and representative recovery timing remain unverified under the [owner-approved exercise deferral](backup-production-validation.md#production-recovery-exercise-deferral). The owner retains approval of production schedules, migrations, rollbacks and final acceptance. [Remaining acceptance gates](backup-runtime-validation.md#remaining-acceptance-gates) · [Acceptance criteria](acceptance-criteria.md)

### Production security hardening

- **Owner-reported partial remediation.** The owner provisioned the restricted SMB share and remediated Vaultwarden's sensitive file permissions and the Immich Compose `.env` mode. Verify effective file access for both migrated workloads. On the new share, verify the approved client identity, share and backing filesystem permissions, CIFS presentation, SMB encryption policy, and intended backup and recovery access. Test that unauthorized identities are denied.
- **Production-wide audit.** Inventory sensitive Docker configuration, credentials, private keys, application bind mounts and volumes, and backup artifacts. Record effective permissions and confidentiality by stack and document the access required by each service and its backup and recovery workflows. Carry remaining stack reviews into Phase 7.
- **Legacy SMB hardening and retirement.** Inventory current dependencies and historical backup retention and recovery requirements. Review and harden client credentials, share and NTFS permissions, client mount settings, and SMB encryption for the remaining legacy access. Verify that approved changes preserve required backups and restores. Retire the legacy share after all dependencies have migrated and the historical retention and recovery requirements have been verified.

Record production verification before marking remediation complete. [SEC-01 finding and owner approval](findings-register.md#sec-01-production-permissions-and-backup-confidentiality)

## Change execution

For each task: inspect current state and Git; define blast radius and expected downtime; preserve data and prior configuration; validate in an isolated lab; obtain explicit approval for production/security-sensitive changes; execute one scoped change; validate both intended operation and denied paths; reconcile verified state into Git.

For Pi migration, verify secondary DNS alone and administrative recovery first; preserve original microSD and account for Tailnet identity/routing. For network access changes, maintain local console access and known rollback. For application moves, stage and test replacement before switching ingress and preserve original state. Stop and roll back if health, data integrity, access or downtime criteria fail.

See [change control](../change-control.md) and [PR review checklist](../pr-review-checklist.md). Schedule actual maintenance windows with the owner; no background work or automatic deployment is implied.
