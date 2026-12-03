# Homelab 2.0

**Status:** Phase 0 through Phase 1.2 complete. Phases 1.3a through 1.3e merged. Phase 1.3f deployment and scheduling candidates are available for repository review.
**Discovery baseline:** 2026-12-02
**Change class:** Repository engineering and isolated synthetic validation

Homelab 2.0 is a hybrid rebuild of the existing environment, not a replacement of all working infrastructure. The aim is to reuse equipment while improving reliability, security, reproducibility, organization, performance, automation and opportunities for network engineering.

The first implementation milestone is recovery readiness. No production configuration, service, network policy, backup or hardware change is authorized by this document.

## Project documents

| Document | Purpose |
|---|---|
| [Requirements](requirements.md) | Owner-confirmed scope and constraints |
| [Current state](current-state.md) | Sanitized discovery baseline and evidence |
| [Target architecture](target-architecture.md) | Proposed system roles and design |
| [Findings register](findings-register.md) | Prioritized remediation backlog |
| [Architecture decisions](architecture-decisions.md) | Confirmed requirements and proposed choices |
| [Recovery objectives](recovery-objectives.md) | Data classification, RPO/RTO and recovery design |
| [Backup engineering](backup-engineering.md) | Shared safeguards, tests and proposed retry design |
| [Vaultwarden backup engineering](vaultwarden-backup-engineering.md) | Quiesced capture, synthetic recovery results and cutover gates |
| [Immich backup engineering](immich-backup-engineering.md) | Versioned capture, exact snapshot verification and deployment blockers |
| [Paperless backup engineering](paperless-backup-engineering.md) | Quiesced capture, dependency-ordered recovery and synthetic validation |
| [Local Restic and retention engineering](restic-backup-engineering.md) | Supplemental snapshots, permissions migration, independent checks and retention evaluation |
| [Backup status reporting](backup-status-engineering.md) | Versioned local status, candidate textfile metrics and RPO-aligned alerts |
| [Backup deployment and scheduling](backup-deployment-engineering.md) | Versioned release, scheduler, monitoring integration and rollback |
| [Consolidated lab validation](backup-deployment-lab-validation.md) | Disposable validation and individually approved rollout gates |
| [Migration roadmap](migration-roadmap.md) | Sequenced implementation and gates |
| [Acceptance criteria](acceptance-criteria.md) | Testable completion criteria |

## Working agreement

- Existing operational documentation remains in force until changes are validated and reconciled.
- Use [change control](../change-control.md), [Codex workflow](../codex-workflow.md) and [PR review checklist](../pr-review-checklist.md). The owner retains production authority.
- Live observations establish observed state; repository files establish documented intent; owner requirements guide future state. Historical evidence is dated. Proposed decisions are not deployed facts.
- Record changes in small reviewed branches; keep rollback instructions and verification results with each implementation.
- This is a public repository. Do not publish raw host audits, device identifiers, credentials, private keys, backup contents, detailed reachability tests, or sensitive access policies. Keep operational security evidence in a private workspace; summarize only the necessary conclusions here.

## Progress

The architecture baseline merged in PR #49, the [Phase 1.1 reconciliation audit](../audits/backup-reconciliation-2026-12-02.md) in PR #50, the [Phase 1.2 recovery policy](recovery-objectives.md) in PR #51, the [Phase 1.3a safeguards](backup-engineering.md) in PR #52, [Vaultwarden backup engineering](vaultwarden-backup-engineering.md) in PR #53, and [Immich backup engineering](immich-backup-engineering.md) in PR #54. The [Paperless integration](paperless-backup-engineering.md) merged in PR #55 after synthetic capture and recovery-set extraction tests. [Phase 1.3d](restic-backup-engineering.md) merged in PR #56 with real Restic lab validation pending. [Phase 1.3e](backup-status-engineering.md) merged in PR #57. [Phase 1.3f](backup-deployment-engineering.md) implements the deployment and scheduling candidates, with integration and cutover pending. Application recovery, real CIFS validation, repository provisioning, monitoring compatibility, scheduling, production promotion and independent disaster destination selection remain pending.
