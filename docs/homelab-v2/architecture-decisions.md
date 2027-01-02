# Architecture decision register

Date: 2026-12-02. This register distinguishes owner-confirmed requirements from design proposals. Approval of the documentation PR does not authorize production implementation.

| ID | Decision / rationale | Status |
|---|---|---|
| ADR-001 | Reuse existing hardware; minimal budget. | Confirmed requirement |
| ADR-002 | Hybrid migration rather than wipe-and-rebuild all hosts. | Confirmed requirement |
| ADR-003 | Keep residential gateway and existing switching initially; physical upgrades only with demonstrated need. | Proposed |
| ADR-004 | Keep household internet independent of experimental firewall/Proxmox availability. | Proposed |
| ADR-005 | Preserve production versus experimental network separation with a dedicated virtual lab network. | Proposed |
| ADR-006 | Retain existing infrastructure addresses initially; protect static allocations and document ranges rather than renumbering for aesthetics. | Proposed |
| ADR-007 | Explicit public/private/admin ingress and Tailnet access rules; DNS/TLS are not authorization. | Proposed |
| ADR-008 | Retain Pi-hole and Unbound on two physical failure domains. | Proposed |
| ADR-009 | Rebuild primary DNS with supported 64-bit Raspberry Pi OS Lite on spare microSD; preserve original media. | Proposed |
| ADR-010 | Omit unused OpenVPN from replacement (owner confirmed unused); retire legacy installation only after migration review. | Confirmed requirement / proposed implementation |
| ADR-011 | Prefer native DNS deployments and Git/Ansible shared desired state; compare replication tool alternative if management becomes fragile. | Proposed |
| ADR-012 | Recover independent DNS and guest backups before changes; set core infrastructure boot order. | Proposed |
| ADR-013 | Retain Proxmox host, selectively modernize guests; no cluster. | Proposed |
| ADR-014 | Keep storage-intensive production on OptiPlex; move selected independent observability/engineering workloads to P360. | Proposed |
| ADR-015 | Continue Docker Compose; no Kubernetes or distributed storage in initial architecture. | Proposed |
| ADR-016 | Use existing application-aware scripts and SMB target initially. See ADR-022 for desktop and local Restic policy and ADR-023 for independent protection. | Proposed implementation |
| ADR-017 | Recovery-first sequencing; require evidence before disruptive changes. | Proposed |
| ADR-018 | [Adopt Git, Ansible and cloud-init incrementally](phase-3-automation.md). Isolate lab execution and retain owner-controlled production promotion. | Design approved December 20, 2026. Lab implementation underway, AUT-01 open. |
| ADR-019 | Retain/explore selected workloads; archive unnecessary lab workloads rather than automatically delete. | Confirmed scope / proposed lifecycle |
| ADR-020 | Prioritize backup storage and power resilience over performance hardware if funding is allocated. | Proposed |
| ADR-021 | Adopt scenario-specific RTOs and critical application RPOs of 6 hours for Vaultwarden and 24 hours each for Immich and Paperless. Validate against usable recovery points and timed restores. | Owner-approved policy in Phase 1.2 |
| ADR-022 | Retain existing desktop power habits, add controlled retries and retain and improve local Restic initially. Desktop availability still limits off-host recovery-point currency. | Owner-approved policy in Phase 1.2 |
| ADR-023 | Evaluate encrypted Restic backups to Backblaze B2 and to an offline/offsite external HDD. B2 leads on automation and low upfront cost. Offline drives offer isolation and require manual rotation. | Owner selected B2 for Immich and Vaultwarden at $5–10 per month. Broader selection remains open. [Offsite recovery policy](recovery-objectives.md#offsite-production-policy) |
| ADR-024 | Evaluate backup cadences, an initial 30-minute retry interval, candidate retention and an online Vaultwarden database backup. Validate safety, capacity and recovery before deployment or pruning. | Proposed implementation |
| ADR-025 | Centralize Ansible lab runs on codex-lab and use a [dedicated relay-only OpenSSH service](phase-3-automation.md#restricted-relay-design) on P360. Keep backup and automation identities separate. | Owner approved the design on December 25, 2026. Owner reported relay deployment with [limited VM 160 acceptance](phase-3-network-validation.md#vm-160-limited-acceptance). |
| ADR-026 | Plan a [dedicated operational Ansible controller](phase-3-automation.md#operational-controller) on P360 so assessments can run with owner workstations offline. Supersede only the controller deferral under ADR-018. ADR-025 still governs lab execution. | Owner approved the direction on December 31, 2026. The owner provisioned VM 170 and reported [baseline adoption](phase-3-automation.md#controller-baseline-adoption), self-assessment and security changes through January 1, 2027. The owner [accepted scoped local operation](phase-3-automation.md#vm-170-scoped-acceptance) on January 1, 2027. Scheduling and production use remain pending. |

These consolidated IDs supersede informal conversation numbering; no old operational ADR files are changed.

The [recovery policy](recovery-objectives.md) records the full objectives, safety requirements and evaluation criteria.

## Alternatives and tradeoffs

- **Compute:** retaining all workloads on OptiPlex is simpler; moving everything to Proxmox increases inter-host/storage dependencies. Selective redistribution offers independent observation and preserves local storage performance.
- **DNS:** native services minimize runtime layers; Compose is portable and familiar. Decide after testing configuration export/import and provisioning across ARM64 and AMD64.
- **Backup:** existing scripts provide application-consistent captures for some workloads; versioned backup tools add retention/deduplication but do not replace application-specific consistency. Proxmox-native backups first; dedicated backup server deferred.
- **Network:** physical VLAN equipment offers broader segmentation but incurs cost; isolated virtual networks are a low-cost first step, not household-wide isolation.
- **Availability:** fast rollback/recovery is simpler than HA. Physical-disk failure may require independent ready-to-use data or revised RTO/budget.

For each accepted ADR, record decision date, owner, rejected alternatives, dependencies, validation and rollback. Supersede rather than silently rewriting a deployed decision.
