# Acceptance criteria

Record test date, scope, result, measured timing when available, evidence location, residual risk and owner approval. Mark a check passed only with evidence for its stated scope. Keep private evidence outside this public repository.

## Phase 1 owner acceptance

On December 14, 2026, the owner formally accepted Phase 1 with the documented residual risks and outstanding operational follow-ups and approved proceeding to [Phase 2 planning](phase-2-network-planning.md). The acceptance preserves the risks below, existing validation requirements, previously accepted deferrals, prerequisites for disruptive changes and overall V2 acceptance criteria.

| Disposition | Scope |
|---|---|
| Owner-confirmed | Independent access to recovery credentials has been addressed. Credential retrieval and use during independent disaster recovery remain unexercised. |
| Historical permissions risk | The owner reports no known unauthorized disclosure of the historical Local Restic credential. Preserve the permissions evidence and the risk to repository confidentiality. |
| Investigations deferred by owner | The owner declined further B2, legacy SMB and administrative recovery investigations at this stage. Effective controls and recoverability in the unexamined scope remain unverified. |
| Previously accepted exercise deferrals | Functional restoration using production application artifacts and functional Proxmox guest recovery for guests 130 and 200 retain their original scope and limits. [Application deferral](backup-production-validation.md#production-recovery-exercise-deferral) · [Guest deferral](backup-production-validation.md#owner-accepted-guest-recovery-deferral) |
| Operational follow-ups | First unattended Local Restic maintenance and Proxmox guest backup validation, sustained workload RPO, remaining notification checks and deferred monitoring and failure cases remain open in the checklist below. |
| Findings backlog | Retain unresolved security and confidentiality work under SEC-01, broader independent protection under REC-03, infrastructure and administrative recovery under REC-04 and the recovery objectives, and remaining monitoring work under the monitoring findings. [Findings register](findings-register.md) · [Recovery objectives](recovery-objectives.md) |

## Recovery readiness (gate before disruptive changes)

- [ ] Critical backup scope includes required data, configuration, database and independent recovery credentials.
- [ ] Current backup scripts match reviewed desired state or have documented exceptions.
- [ ] Actual remote filesystem and required source mounts verified; failed mount, partial artifact, concurrency and restart failure tests pass.
- [ ] Versioned critical backups resist accidental deletion propagation; independent offline/offsite copy and key recovery demonstrated or owner-approved blocking exception documented.
- [x] Owner verified independently encrypted B2 publication and representative readback for Immich and Vaultwarden. [Offsite production evidence](backup-production-validation.md#immich-and-vaultwarden-offsite-production-deployment)
- [x] Owner reported two successful initial unattended offsite runs. Both workloads returned verified outcomes and met the 24-hour site-loss RPO in those runs. [Offsite production evidence](backup-production-validation.md#scheduling-and-monitoring)
- [ ] Verify sustained site-loss RPO performance, credential retrieval in an independent disaster-recovery exercise and offsite-specific Discord firing and resolution. The owner confirmed independent access to offsite recovery credentials was addressed. [Offsite production evidence](backup-production-validation.md#immich-and-vaultwarden-offsite-production-deployment)
- [x] Owner verified independent DNS configuration exports, the encrypted Proxmox host configuration archive and initial guest archives for 130 and 200. [Phase 1.7 evidence](backup-production-validation.md#phase-17-infrastructure-protection)
- [ ] Verify a successful unattended Proxmox backup and native notification delivery, sustained reliability and independent credential retrieval. [Phase 1.7 evidence](backup-production-validation.md#phase-17-infrastructure-protection)
- [ ] Functional guest restoration, boot and service checks remain unverified under the [owner-approved guest recovery deferral](backup-production-validation.md#owner-accepted-guest-recovery-deferral). Full hypervisor recovery and functional DNS recovery remain unverified.
- [x] Vaultwarden and Paperless restored on isolated synthetic stacks with representative data and login verified. [Operator runtime evidence](backup-runtime-validation.md)
- [x] Immich historical database, original and derived media, and application access verified on an isolated synthetic stack. [Phase 1.4g evidence](backup-runtime-validation.md#immich)
- [x] Immich production persistence reviewed for the identified capture scope. The owner accepted the cache and Redis persistence exclusions and the online database-first consistency risk. [Immich production evidence](backup-production-validation.md#immich-production-migration)
- [ ] Functional Immich production restore and full-library recovery remain unverified under the [owner-approved exercise deferral](backup-production-validation.md#production-recovery-exercise-deferral). Representative RTO, independent retrieval of credentials and images and external-library coverage remain open. [Immich production evidence](backup-production-validation.md#legacy-monitoring-and-outstanding-work)
- [x] Regular systemd dispatch of a Local Restic backup, exact recovery registration and no duplicate dispatch verified in the observed isolated window. [Scheduler evidence](backup-monitoring-runtime-validation.md#scheduled-local-restic-backup)
- [x] Genuine Local Restic cancellation and interruption during an active Vaultwarden CIFS transfer verified in isolation. Both preserved the prior recovery record. [Restic cancellation](backup-runtime-validation.md#genuine-restic-cancellation) · [Transfer interruption](backup-runtime-validation.md#active-cifs-transfer-interruption)
- [x] Scheduled Local Restic retention dry run verified in isolation with durable results and preservation of all seven snapshots. [Retention evidence](backup-runtime-validation.md#scheduled-restic-retention-dry-run)
- [x] Owner completed Local Restic production backup cutover and legacy script retirement. The owner verified historical and new exact-snapshot file restores, two unattended backups with durable registration, and preservation of all earlier snapshots. [Local Restic production evidence](backup-production-validation.md#local-restic-production-migration)
- [x] Owner verified supervised production structural verification, retention dry-run and full-data verification with durable registration and snapshot preservation, then adopted the three production maintenance schedules. [Maintenance evidence](backup-production-validation.md#supervised-production-maintenance) · [Scheduler adoption](backup-production-validation.md#maintenance-scheduler-adoption)
- [ ] Verify first unattended production structural verification, retention dry-run and full-data verification, including durable results and preserved recovery points. [Expected dispatch windows](backup-production-validation.md#maintenance-scheduler-adoption)
- [ ] Demonstrate sustained Local Restic production backup RPO performance and verify Restic-specific Discord firing and resolution. [Local Restic production evidence](backup-production-validation.md#local-restic-production-migration)
- [x] Owner restored SSD headroom above the existing Restic floor with an age-limited dangling-image cleanup. Historical attribution remains uncertain. [Capacity evidence](backup-production-validation.md#ssd-capacity-remediation)
- [ ] Track the historical Local Restic permissions risk and verify credential retrieval during an independent recovery exercise. The owner reported no known unauthorized disclosure and confirmed independent credential access. [Open findings](findings-register.md#phase-11-backup-reconciliation) · [SEC-01](findings-register.md#sec-01-production-permissions-and-backup-confidentiality)
- [x] Vaultwarden regular timer dispatch failed during an isolated Samba outage and automatically retried, published and registered an integrity-verified recovery point. [Scheduled retry evidence](backup-runtime-validation.md#scheduled-vaultwarden-destination-outage-retry)
- [x] Automatic destination-outage retry verified for scheduled Immich in isolation. [Retry evidence](backup-runtime-validation.md#scheduled-immich-backup-and-destination-outage-retry)
- [x] Genuine Vaultwarden forced termination, unresolved status and independent service recovery verified in isolation. [Recovery evidence](backup-runtime-validation.md#genuine-vaultwarden-forced-termination-and-recovery)
- [x] Owner-reported initial supervised production Vaultwarden backup registered and verified, with candidate Prometheus ingestion and legacy scheduling and alerting preserved. [Production evidence](backup-production-validation.md)
- [x] D.6 Vaultwarden scheduler migration and operational adoption accepted by the owner. The first regular backup registered durable recovery and the next tick did not dispatch a second backup. [D.6 production evidence](backup-production-validation.md#d6-vaultwarden-production-migration)
- [x] Immich production scheduler and monitoring migration accepted by the owner. The first regular backup registered recovery with no duplicate dispatch in the observed window. Genuine Discord firing and resolution were observed during the initial backup lifecycle. [Immich production evidence](backup-production-validation.md#immich-production-migration)
- [x] Paperless V2 production backup execution, scheduling and monitoring accepted by the owner. The first unattended point registered automatically and subsequent eligibility checks through 18:40 UTC found no duplicate dispatch. [Paperless production evidence](backup-production-validation.md#paperless-production-migration)
- [ ] Functional Paperless production recovery remains unverified under the [owner-approved exercise deferral](backup-production-validation.md#production-recovery-exercise-deferral). Representative RTO and sustained 24-hour RPO remain open. [Paperless production evidence](backup-production-validation.md#paperless-production-migration)
- [x] Owner verified the Paperless compatibility release, managed checker, successful supervised capture and service recovery, and resolution of both incident alerts in Grafana and Discord. [Paperless incident evidence](backup-production-validation.md#december-14-paperless-compatibility-incident-resolution)
- [ ] Demonstrate sustained Immich production RPO performance beyond the first observed capture interval. [Scheduled backup evidence](backup-production-validation.md#first-scheduled-immich-backup)
- [ ] Functional Vaultwarden production restore, including authentication and decryption, and representative recovery timing remain unverified under the [owner-approved exercise deferral](backup-production-validation.md#production-recovery-exercise-deferral). [Partial Mint recovery](backup-production-validation.md#partial-recovery-on-an-independent-mint-laptop)
- [x] Live isolated exporter scraping, recording-rule evaluation, Grafana backup alert evaluation and local webhook firing and resolved delivery verified for MON-01 through MON-08. [Monitoring evidence](backup-monitoring-runtime-validation.md#notification-exercises)
- [x] Focused isolated validation of PR #68 wording, routing and critical telemetry delivery completed. The owner accepted the remaining MON-F01 risk that workload alerts can stop firing during sustained telemetry loss. [Phase 1.4i.2 evidence](backup-monitoring-runtime-validation.md#phase-14i2-focused-notification-validation)
- [x] D.4 operational monitoring integration passed. The owner verified production Prometheus rules, Grafana policy and legacy inventory, and genuine Vaultwarden freshness firing and resolution in Discord under the revised template. [D.4 production evidence](backup-production-validation.md#d4-production-monitoring-integration)
- [ ] Backup alerts and restore runbooks cover stale, missing and failed points. Deferred cases include independent No Data, controlled partial-series disappearance, invalid recovery artifacts and explicit `DatasourceError` resolved delivery. Demonstrate independent monitoring during primary-host loss.
- [ ] RPO and RTO agreed per failure scenario; one-hour target tested where applicable; unmet objective documented rather than claimed.

## Phase 2 owner acceptance

On December 20, 2026 the owner accepted Phase 2 with the [documented limitations](phase-2-network-planning.md#acceptance-evidence-and-follow-ups) and approved moving to Phase 3 planning. Unchecked criteria below still require evidence for their full scope. Recovery prerequisites and separate production approvals remain in force.

## Network and DNS

- [x] Review observed IPv4 routes on P360, codex-lab and OptiPlex and the OptiPlex Docker subnets. No actionable conflict found in scope.
- [x] Confirm both Pi-holes use local Unbound and check each resolver with signed and deliberately invalid DNSSEC queries.
- [x] Verify [firewall persistence](optiplex-ufw-input.md#reload-and-reboot-validation) on tested paths after UFW reload and reboot. Forwarding order changed.

- [x] Owner implemented the revised DHCP pool and verified retained reservations, sampled administrative and SMB connectivity, both resolvers independently and existing codex-lab access on December 14, 2026. [NET-01 evidence](phase-2-network-planning.md#net-01-allocation-implementation)
- [x] NET-02 production implementation completed with owner-confirmed trusted-client and monitoring acceptance. The owner accepted the deferral of independent post-deployment WAN checks. NET-02 was accepted with residual risks through PR #90. [NET-02 production evidence](net-02-ingress-matrix.md#owner-reported-production-implementation-and-acceptance)
- [x] Restrict OptiPlex Node Exporter and retire Homepage direct host and Tailnet access. The owner verified scrape health, sampled Desktop denial on TCP 9100 and the retained Homepage paths. [PR #97 validation](net-02-ingress-matrix.md#pr-97-direct-port-hardening)
- [ ] Review LAN, VPN, container and lab route overlaps and observe representative client lease renewals over time.
- [ ] Required LAN, remote and public flows pass; unauthorized public/private/admin paths fail.
- [x] NET-04 wireless changes validated by the owner December 15–17, 2026. Household operation remained normal and 10/10 desktop TCP checks passed. The owner accepted checking Mint and Nintendo Switch wireless compatibility during normal use. [Validation limits](net-04-router-review.md#owner-reported-validation)
- [x] The owner confirmed customization of the IoT network name and password, credential storage in Vaultwarden and the final post-change router configuration export.
- [x] NET-04 router review and representative UPnP rollback completed. The owner formally accepted the residual risks on December 17, 2026, including untested full configuration restoration. [Acceptance record](net-04-router-review.md#owner-acceptance-and-residual-risks)
- [x] NET-03 deployed and formally accepted by the owner with residual risks on December 15, 2026. Tailscale accepted the reviewed policy with the original SSH assertion appended privately. The owner reported 54/54 automated checks passed, including remote Mint subnet connectivity, DNS and sampled Tailnet restrictions. [Production record](net-03-findings.md#production-implementation-and-acceptance) · [Access matrix](net-03-access-matrix.md) · [Owner runbook](../../runbooks/net-03-tailnet-policy.md)
  - The owner accepted assertion-only coverage for iPhone SSH denials and offline Apple TV and osint-lab restrictions. The pre-deployment iPhone application baseline, controlled router failover and independent off-Tailnet public service checks were outside the completed checks. Independent local codex-lab authentication remains unavailable.
  - Operational follow-ups continue with the next normal backup cycle, relay verification during the next approved exercise and remote Desktop subnet observation during normal use. [Accepted limitations and follow-ups](net-03-findings.md#accepted-residual-risks-and-operational-follow-ups)
- [ ] Both DNS hosts run supported minimal systems, validate DNSSEC and resolve independently; intended records, lists and client filtering consistent.
- [ ] Client resolution survives each single-resolver outage and both services recover on boot; monitor detects failed resolver.
- [ ] DNS configuration changes are repeatable and independently recoverable.

## Phase 3 infrastructure automation

[Approved AUT-01 design and sequence](phase-3-automation.md). Record lab and production evidence separately.

- [ ] Recreate the pinned toolchain and verify lab targets and credential separation.
- [ ] Exercise all six audit outcomes, including two missing Compose files. Verify no writes to inspected resources, secret disclosure or changes to unmanaged files.
- [ ] Verify guest reset, isolation from production and backup peers, approved management connectivity and persistence, including IPv6 where enabled.
- [ ] Demonstrate repeatable dry runs, scoped application on a fresh guest, a second run with zero changes and recovery from deliberate drift.
- [ ] Demonstrate failed validation blocks promotion and a tested rollback restores the prior state.
- [ ] Record separate owner decisions for production inspection and adoption, with revision, validation and rollback evidence for any approved work. Document deferrals and residual risks for owner acceptance.

## Compute, applications and observation

- [ ] Hypervisor backups, startup order, package status and provisioning validated; no unused service retired without dependency check.
- [ ] Resource budget accounts for simultaneous guest operation and recovery headroom.
- [ ] Core workloads recover from failed deployment using version-compatible rollback.
- [ ] Media acquisition hardlinks and application data access preserved; no unnecessary cross-application write access.
- [ ] Docker API access restricted to reviewed needs; secrets and backup contents absent from Git.
- [ ] Mount prerequisites prevent silent writes to underlying system filesystem; health checks and controlled updates tested.
- [ ] Independent monitoring remains reachable and alerts during controlled primary-host outage.
- [ ] SMART health trends, capacity alerts and power-recovery plan documented.

## Experimentation and operational acceptance

- [ ] Virtual lab isolated by explicit firewall policy, including IPv6 where enabled; only intended egress/management flows pass.
- [ ] Codex/CI uses isolated credentials and scoped permissions; no uncontrolled production changes.
- [ ] Each retained workload has an owner-approved placement, service access class and recovery policy.
- [ ] Performance and energy measurements support changes where claimed; optional optimizations deferred when benefit is unproven.
- [ ] For adopted resources in Phase 10, demonstrate reconstruction from reviewed definitions and authorized secret sources, restore state from verified backups where applicable and show that an operator can maintain the rebuilt service and validate readiness using its runbook.
- [ ] Final current-state inventories, ADRs, runbooks, alerts and rollback records reflect deployed evidence.
- [ ] Owner reviews residual risks and accepts final state.

Exceptions must specify scope, rationale, compensating control, review date and approval. A failed prerequisite is a stop condition for dependent changes unless the owner explicitly accepts a safe alternative.
