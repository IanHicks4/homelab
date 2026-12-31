# Homelab 2.0

**Status:** Phase 1 accepted December 14, 2026 with residual risks and operational follow-ups. [Phase 2 accepted](acceptance-criteria.md#phase-2-owner-acceptance) December 20, 2026 with documented limitations. Phase 3 is underway. [AUT-01 remote exercises 1–4](phase-3-automation.md#remote-exercises) are complete. AUT-01 remains open. See [working priorities](migration-roadmap.md#working-priorities).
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
| [Vaultwarden backup engineering](vaultwarden-backup-engineering.md) | Quiesced capture, isolated application recovery and cutover gates |
| [Immich backup engineering](immich-backup-engineering.md) | Versioned capture, exact snapshot verification and deployment blockers |
| [Paperless backup engineering](paperless-backup-engineering.md) | Quiesced capture, dependency-ordered recovery and isolated application restoration |
| [Local Restic and retention engineering](restic-backup-engineering.md) | Supplemental snapshots, permissions migration, independent checks and retention evaluation |
| [Backup status reporting](backup-status-engineering.md) | Versioned local status, candidate textfile metrics and RPO-aligned alerts |
| [Backup deployment and scheduling](backup-deployment-engineering.md) | Versioned release, scheduler, monitoring integration and rollback |
| [Consolidated lab validation](backup-deployment-lab-validation.md) | Disposable validation and individually approved rollout gates |
| [Phase 1.4 runtime validation](backup-runtime-validation.md) | Isolated Local Restic, CIFS, Vaultwarden, Paperless and Immich results |
| [Phase 1.4 monitoring and scheduler validation](backup-monitoring-runtime-validation.md) | Regular Local Restic dispatch, isolated alert delivery and focused MON-F01 mitigation |
| [Phase 2 network planning](phase-2-network-planning.md) | Network evidence, acceptance and outstanding checks |
| [Phase 3 automation](phase-3-automation.md) | AUT-01 decisions, drift reporting and validation gates |
| [Migration roadmap](migration-roadmap.md) | Sequenced implementation and gates |
| [Acceptance criteria](acceptance-criteria.md) | Testable completion criteria |

## Working agreement

- Existing operational documentation remains in force until changes are validated and reconciled.
- Use [change control](../change-control.md), [Codex workflow](../codex-workflow.md) and [PR review checklist](../pr-review-checklist.md). The owner retains production authority.
- Live observations establish observed state; repository files establish documented intent; owner requirements guide future state. Historical evidence is dated. Proposed decisions are not deployed facts.
- Record changes in small reviewed branches; keep rollback instructions and verification results with each implementation.
- This is a public repository. Do not publish raw host audits, device identifiers, credentials, private keys, backup contents, detailed reachability tests, or sensitive access policies. Keep operational security evidence in a private workspace; summarize only the necessary conclusions here.

## Progress

The architecture baseline merged in PR #49, followed by the reconciliation audit, recovery policy and Phase 1.3 backup engineering in PRs #50–#58. Phase 1.4 verified core isolated backup and recovery across all four workloads, regular Local Restic scheduling and retention dry-run, scheduled Vaultwarden and Immich outage retries, and genuine Vaultwarden forced recovery. The owner accepted Vaultwarden production scheduler and monitoring migration in D.6 following a verified regular backup. Functional production Vaultwarden recovery remains open. Phase 1.4h verified isolated alert delivery to a local webhook. Phase 1.4i.2 completed focused notification validation and recorded MON-F01 as mitigated with accepted residual risk. The owner accepted Phase 1 on December 14, 2026. Remaining Phase 1.4 validation and overall production acceptance remain open. [Production evidence](backup-production-validation.md) · [Runtime evidence](backup-runtime-validation.md) · [Migration roadmap](migration-roadmap.md)
