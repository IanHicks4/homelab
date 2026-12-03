# Homelab 2.0

**Status:** Phase 0 complete (PR #49). Phase 1.1 technical discovery complete, with documentation review pending until merge.
**Discovery baseline:** 2026-12-02
**Change class:** Docs-only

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
| [Migration roadmap](migration-roadmap.md) | Sequenced implementation and gates |
| [Acceptance criteria](acceptance-criteria.md) | Testable completion criteria |

## Working agreement

- Existing operational documentation remains in force until changes are validated and reconciled.
- Use [change control](../change-control.md), [Codex workflow](../codex-workflow.md) and [PR review checklist](../pr-review-checklist.md). The owner retains production authority.
- Live observations establish observed state; repository files establish documented intent; owner requirements guide future state. Historical evidence is dated. Proposed decisions are not deployed facts.
- Record changes in small reviewed branches; keep rollback instructions and verification results with each implementation.
- This is a public repository. Do not publish raw host audits, device identifiers, credentials, private keys, backup contents, detailed reachability tests, or sensitive access policies. Keep operational security evidence in a private workspace; summarize only the necessary conclusions here.

## Progress

The architecture baseline merged in PR #49. The operator completed read-only backup discovery on December 2, 2026. The [Phase 1.1 reconciliation audit](../audits/backup-reconciliation-2026-12-02.md) records the findings and follow-up work. Recovery validation and subsequent implementation tasks remain pending.
