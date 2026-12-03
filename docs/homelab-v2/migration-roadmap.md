# Migration roadmap

Hybrid implementation, one reviewed change at a time. Phase 0 completed with the architecture baseline merge in PR #49. Phase 1.1 technical discovery is complete, with documentation review pending until merge. Phase 1.2 onward remains pending. Production work requires separate approval.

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
| 1.1 | Read-only backup reconciliation. Technical discovery complete | Review and merge the [December 2 audit and milestone updates](../audits/backup-reconciliation-2026-12-02.md) |
| 1.2 | Define recovery objectives and backup coverage | Approve RPO, failure scenarios, retention, capacity, offsite/offline and recovery credentials |
| 1.3 | Harden critical backup scripts in Git | Test unavailable storage, partial write, restart failure, retention and concurrent execution; review before deployment |
| 1.4 | Correct critical restore runbooks | Verify current paths, artifact structure, service identifiers, versions, required networks/mounts and recovery credentials |
| 1.5 | Restore small critical workloads in isolated lab | Timed Vaultwarden/Paperless restore using owner-approved secure data handling; no live routes or identity reuse |
| 1.6 | Validate Immich recovery | Confirm all required originals/config/database coverage, integrity and measured recovery timing; avoid accidental delete propagation |
| 1.7 | Protect infrastructure | Export both DNS configs, capture Unbound and necessary host settings, create verified off-host Proxmox backups; test a guest restore |
| 1.8 | Independent protection and alerts | Establish approved third copy for irreplaceable data; test recovery credentials, freshness and failure alerts |
| 1.9 | Review Phase 1 gate | Document test evidence, gaps and owner decisions before disruptive network/DNS changes |

Tasks 1.3–1.7 can be split into small PRs and approved production windows; order may be adjusted to protect critical data sooner. No hardware purchase required for initial reconciliation; independent copy capacity may require owner-approved expenditure.

## Change execution

For each task: inspect current state and Git; define blast radius and expected downtime; preserve data and prior configuration; validate in an isolated lab; obtain explicit approval for production/security-sensitive changes; execute one scoped change; validate both intended operation and denied paths; reconcile verified state into Git.

For Pi migration, verify secondary DNS alone and administrative recovery first; preserve original microSD and account for Tailnet identity/routing. For network access changes, maintain local console access and known rollback. For application moves, stage and test replacement before switching ingress and preserve original state. Stop and roll back if health, data integrity, access or downtime criteria fail.

See [change control](../change-control.md) and [PR review checklist](../pr-review-checklist.md). Schedule actual maintenance windows with the owner; no background work or automatic deployment is implied.
