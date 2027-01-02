# Findings register and implementation backlog

Sanitized public-facing backlog. Keep exact live configuration differences, security test results and recovery artifacts in private operator records. Earlier discovery identifiers are grouped below to avoid duplicate work. Priority is remediation order, not an exploitability or severity score.

- P0: recovery prerequisite before disruptive changes.
- P1: significant reliability/security or architecture improvement.
- P2: optimization, learning or lower-risk cleanup.
- All entries are open unless explicitly noted; evidence is observational or historical, not proof of exploitability or failure.

| ID | Work item | Priority | Phase | Closure evidence |
|---|---|---|---|---|
| REC-01 | Reconcile critical backup scripts with Git; verify remote target, consistent recovery points, integrity, retention and restart/error handling | P0 | 1 | Reviewed diff and failure-path tests |
| REC-02 | Verify freshness and restore critical applications; correct runbooks | P0 | 1 | Timed isolated restores with validation |
| REC-03 | Establish independent versioned and offline/offsite protection for critical data and recovery credentials | P0 | 1 | Open. The owner reported verified Immich and Vaultwarden B2 copies in the first two unattended runs and confirmed independent access to offsite recovery credentials was addressed. Credential retrieval in an independent disaster-recovery exercise and broader protection remain open. [Evidence](backup-production-validation.md#immich-and-vaultwarden-offsite-production-deployment) |
| REC-04 | Export both DNS configurations and implement recurring external guest backups | P0 | 1 | Initial independent copies verified for both DNS configurations, the hypervisor configuration and guests 130 and 200. Validation remains open. [Phase 1.7 evidence](backup-production-validation.md#phase-17-infrastructure-protection) |
| REC-05 | Inventory local staging/archive usage, share capacity and backup monitoring coverage | P0 | 1 | Approved retention/capacity plan, freshness alert test |
| REC-06 | Establish recovery targets and measure outage/recovery times | P0 | 1 | Agreed objectives and documented gaps |
| SEC-01 | Audit production permissions and harden sensitive files and backup access | P1 | 1/7 | [Verified service access, backup confidentiality and legacy share disposition](#sec-01-production-permissions-and-backup-confidentiality) |
| NET-01 | Reconcile address allocations, reservations and DNS responsibilities | P1 | 2 | Address allocation implementation complete with owner-verified spot checks. [Observed routes and upstream DNS reviewed](phase-2-network-planning.md#acceptance-evidence-and-follow-ups). Continue lease observation and Phase 4 DNS work. [NET-01 evidence](phase-2-network-planning.md#net-01-allocation-implementation) |
| NET-02 | Validate explicit private/public/admin ingress boundaries and existing direct-port dependencies | P1 | 2 | Production implementation complete. Owner accepted trusted-client and monitoring results and explicitly deferred independent post-deployment WAN checks. NET-02 is accepted with documented residual risks upon owner approval and merge of PR #90. [NET-02 production evidence](net-02-ingress-matrix.md#owner-reported-production-implementation-and-acceptance) |
| NET-03 | Design least-privilege Tailnet access, preserve subnet routes and local recovery | P1 | 2 | Implemented and formally accepted by the owner on December 15, 2026 with residual risks. [Production record](net-03-findings.md#production-implementation-and-acceptance) · [Operational follow-ups](net-03-findings.md#accepted-residual-risks-and-operational-follow-ups) |
| NET-03a | Restore restricted backup validation access from codex-lab. Both aliases depend on a Tailnet path excluded by NET-03. [Observed impact](phase-3-network-validation.md#relay-dependency-check) | P1 | 3 | Closed by owner December 30, 2026. [Acceptance and residual checks](phase-3-network-validation.md#net-03a-owner-acceptance) cover partial alternate-path testing and deferred firewall refresh verification. |
| NET-04 | Review router Wi-Fi security, automatic port mappings, legacy rules and DNS rebind exceptions | P1 | 2 | Formally accepted December 17, 2026 with documented residual risks. Representative UPnP rollback passed. [Evidence and decisions](net-04-router-review.md) |
| AUT-01 | Define Git/Ansible source-of-truth and provisioning, safe drift reporting and validation | P1 | 3 | Repeatable dry run and scoped deployment |
| DNS-01 | Rebuild primary DNS on supported OS, omit unneeded legacy packages and verify independent recursion | P1 | 4 | Both resolvers independently pass DNS/DNSSEC tests |
| DNS-02 | Automate shared records/filter policies and validate resolver failure, recovery and startup | P1 | 4 | Parity and client failover results |
| CMP-01 | Review hypervisor package lifecycle, unused services, snapshots and boot order | P1 | 5 | Verified supported baseline and recoverable guest startup |
| CMP-02 | Standardize guest provisioning, firewall assignment and lifecycle | P1 | 5 | Golden image/cloud-init test and documented templates |
| OBS-01 | Separate monitoring/alerts from primary app failure domain | P1 | 6 | Controlled outage detection and independent access |
| APP-01 | Review container socket permissions, network membership and filesystem scope | P1 | 7 | Least-privilege tests preserving app function |
| APP-02 | Standardize image policy, health checks, resource limits and mount prerequisites | P1 | 7 | Reviewed deployment and rollback tests |
| APP-03 | Reconcile app/DNS/ingress inventory and retire obsolete services only with owner approval | P2 | 7 | No stale entries; required data preserved |
| LAB-01 | Establish isolated virtual network and firewall | P1 | 8 | Demonstrated isolation and intended egress |
| ENG-01 | Build isolated Git/CI and Codex workflow | P2 | 9 | Reviewed pipeline using non-production credentials/data |
| ENG-02 | Evaluate GPU offload and historical resource consumption | P2 | 9 | Measured benefit and rollback, or explicit defer |
| STO-01 | Trend SMART, schedule safe self-tests, investigate report warning and unsafe shutdown history | P1 | 1/5 | Baseline and documented test results |
| STO-02 | Evaluate UPS and independent backup hardware before compute/network purchases | P1 | 1 | Owner-approved budget and sizing |
| STO-03 | Track bulk-storage growth and media quality/capacity tradeoffs | P2 | 7 | Capacity alert and growth forecast |
| DOC-01 | Reconcile operational inventories, backup scheduler and runbooks as changes are deployed | P1 | All | Updated reviewed docs reflect verified state |

## Phase 1.1 backup reconciliation

PR #97 closed the scoped OptiPlex Node Exporter and Homepage host-port work. The owner subsequently narrowed [OptiPlex LAN and Docker INPUT](optiplex-ufw-input.md). The [forwarding change](optiplex-ufw-input.md#output-and-forwarding) is deployed. [Reload and reboot validation](optiplex-ufw-input.md#reload-and-reboot-validation) confirmed the scoped rules persisted with changed forwarding order. Track negative testing, deferred rule cleanup, and direct publications separately. The owner completed the [UDP discovery review](net-02-ingress-matrix.md#udp-discovery). The Homepage allowed-host rationale remains unknown and the Glances health check measures the Caddy path. [Evidence](net-02-ingress-matrix.md#pr-97-direct-port-hardening)

These findings extend the existing items. The table records follow-up from the [December 2 backup reconciliation](../audits/backup-reconciliation-2026-12-02.md) and subsequent scoped validation.

| ID | Finding and follow-up |
|---|---|
| REC-01a | The December 2 audit recorded legacy script drift for Immich and Vaultwarden. The owner accepted V2 scheduler and monitoring migration for Vaultwarden, Immich and Paperless after successful production backups. The owner also migrated Local Restic backup and maintenance schedules and retired the legacy script. The owner reported deleting the legacy Immich `thumbnails` and `library` backups. Availability of other Immich legacy artifacts awaits confirmation. [Cleanup evidence](backup-production-validation.md#legacy-immich-media-cleanup) First unattended production Restic maintenance and deferred failure/restart coverage remain open. [Local Restic production evidence](backup-production-validation.md#local-restic-production-migration) · [Production evidence](backup-production-validation.md) |
| REC-02a | Vaultwarden, Paperless and Immich passed isolated recovery with synthetic data. The owner reviewed Immich persistence for the identified production capture scope and accepted its residual online consistency risk. Production exercise deferral leaves representative recovery timing and Immich full-library recovery unverified. Additional external-library coverage remains open. [Owner decision](backup-production-validation.md#production-recovery-exercise-deferral) · [Isolated evidence](backup-runtime-validation.md) · [Immich production evidence](backup-production-validation.md#immich-production-migration) |
| REC-03a | Independent encrypted B2 copies established for Immich and Vaultwarden. Both met the 24-hour site-loss RPO in the first two unattended runs reported by the owner. The owner confirmed independent access to offsite recovery credentials was addressed. Local Restic still shares the production SSD failure domain. Preserve existing points. Broader coverage, credential retrieval in an independent disaster-recovery exercise and sustained offsite RPO remain open. [Offsite production evidence](backup-production-validation.md#immich-and-vaultwarden-offsite-production-deployment) |
| REC-04a | Independent DNS exports and an encrypted hypervisor configuration capture are in place. Initial archives verified for guests 130 and 200, and the scoped weekly job is enabled. [Two scheduled runs failed](backup-production-validation.md#phase-17-infrastructure-protection). Successful unattended backup, native notifications, sustained reliability, independent credential retrieval and guest archive at-rest confidentiality remain open. Desktop availability limits backups. Guest recovery testing is [deferred with owner acceptance](backup-production-validation.md#owner-accepted-guest-recovery-deferral). DNS and full hypervisor recovery remain unverified. Preserve historical artifacts. |
| REC-05a | Fresh artifacts coexist with unexplained historical off-host gaps. Review staging, capacity and retention. The owner verified supervised Restic integrity checks and retention simulations. The operational SSD capacity concern is resolved. Historical attribution of the 7.5 GiB decrease remains uncertain. Verify sustained backup freshness and Restic-specific Discord delivery. [SSD remediation](backup-production-validation.md#ssd-capacity-remediation) Finish validating collector freshness, complete recovery-set coverage and failed-attempt alerting. Preserve current alerts until validated. Destructive retention remains unapproved. [Capacity evidence](backup-production-validation.md#capacity-and-recovery-limits) · [Deferred monitoring validation](backup-monitoring-runtime-validation.md#phase-14i2-focused-notification-validation) |
| REC-06a | The one-hour recovery objective remains unproven. Approve scenario-specific objectives and measure timed recovery with intact data and after storage loss. |
| DOC-01a | Owner-reported Local Restic ownership, schedules and validation results are recorded. Reconcile critical runbooks with verified artifacts and restore-test outcomes as evidence becomes available. [Production record](backup-production-validation.md#local-restic-production-migration) |

The owner deferred additional B2, legacy SMB and administrative recovery investigations at this stage. REC-03, SEC-01 and the corresponding infrastructure recovery findings remain open for the unexamined scope. [Phase 1 acceptance record](acceptance-criteria.md#phase-1-owner-acceptance)

## Phase 1.4 runtime and monitoring findings

| ID | Finding and follow-up |
|---|---|
| LAB-020 | **Closed for the test synchronization defect after PR #71 merged.** A controlled run reproduced the missing diagnostic with contention protection intact. The corrected test waits for the diagnostic before probing contention. It passed 20/20 and the full deployment suite passed 14/14. The original lab failure's exact ordering remains unverified. [Controlled reproduction and validation](backup-runtime-validation.md#lab-020-test-synchronization) |
| MON-F01 | **Mitigated with accepted residual risk.** Phase 1.4i.2 verified separate monitoring delivery and wording that identified workload recovery as unconfirmed during exporter and feed loss. Both incidents met their notification targets. The owner accepted that workload alerts can still stop firing during sustained telemetry loss. The owner verified D.4 production integration and genuine Vaultwarden resolution. Deferred monitoring checks remain open. [D.4 production evidence](backup-production-validation.md#d4-production-monitoring-integration) · [Original finding](backup-monitoring-runtime-validation.md#mon-f01--resolution-during-telemetry-loss) · [Focused validation](backup-monitoring-runtime-validation.md#phase-14i2-focused-notification-validation) |

## SEC-01 production permissions and backup confidentiality

**Open.** The owner supplied these production observations from December 8, 2026.

- Vaultwarden's `.env` and RSA private key had mode `0644`, and their parent directories were traversable.
- The legacy Windows SMB share granted `Everyone` read access. NTFS permissions included `Authenticated Users` Modify and `Users` ReadAndExecute.
- The Linux CIFS mount presented files and directories with mode `0775`. The OptiPlex authenticated to the share with a Windows administrator account. The share did not require SMB encryption.

The observations cover the inspected Vaultwarden files and legacy SMB path. Audit each production Docker stack using its own evidence. Record permissions on sensitive configuration, credentials, private keys and application data, along with backup confidentiality and the access each service needs for normal operation, backup and recovery.

The owner approved provisioning a dedicated restricted SMB share for Homelab V2 and remediating the sensitive Vaultwarden file permissions. The owner reported completing those two actions and verifying encrypted SMB transport. The owner also reported hardening the Immich Compose `.env` mode to 0600 and observing SMB 3.1.1 encryption for the dedicated encrypted Immich Restic repository. The owner inspected the Paperless publication-directory NTFS ACL, including the dedicated backup identity’s Modify/Synchronize access. This evidence is scoped to Paperless. The owner confirmed independent recovery credential access and declined further legacy SMB investigation at this stage. Effective access on unexamined paths and credential retrieval during disaster recovery remain unverified. SEC-01 remains open for the per-stack audit, archive confidentiality and legacy-share hardening and retirement. Track legacy SMB hardening while dependencies remain and retire the share only after every dependency has migrated and historical recovery requirements have been satisfied. [Paperless production evidence](backup-production-validation.md#paperless-production-migration) · [Owner-reported production evidence](backup-production-validation.md) · [Migration follow-up](migration-roadmap.md#production-security-hardening)

The owner hardened the Local Restic repository and moved its existing password into a protected credential file, then retired the plaintext-bearing script from its operational location. The owner reports no known unauthorized disclosure. The historical permissions risk remains because the old script exposed the password to users who could read it. The repository encryption identity and password were retained. Independent credential access is owner-confirmed. Retrieval during disaster recovery and an independently encrypted copy remain open. [Local Restic hardening evidence](backup-production-validation.md#repository-hardening-and-supervised-backup) · [Credential and key risk](restic-backup-engineering.md#separately-approved-credential-and-permissions-migration)

## P360 operational follow-up

Open items from the owner’s [January 1, 2027 incident report](p360-network-incident-2027-01-01.md) and related observations.

- Monitor for recurring e1000e hangs and evaluate independent headless host recovery if the integrated NIC fails again.
- Compare Grafana evaluation, routing and delivery times with the first recorded hang and Uptime Kuma alert. The receipt time alone does not locate the delay.
- Review CT 200 IPv6 requirements before correcting `ip6=dhcp`. Repeated DHCPv6 solicitations preceded a five-minute networking service timeout. IPv4 DNS ultimately recovered. Separately assess the relevance of failed `nvmf-autoconnect` and `openipmi` services inside the LXC.
- Under REC-04a, investigate desktop storage availability during both failed backup windows and verify a successful scheduled run and notification. Separately determine VM 170 backup coverage and a protected destination.
- Review LVM-thin warnings, capacity monitoring and safeguards. Historical utilization was 53.42% data and 2.26% metadata.
- Review `br_netfilter` deprecation and future compatibility against [Phase 3 network validation](phase-3-network-validation.md). Recovery checks establish no renewed isolation acceptance.

## Evidence and traceability

- REC items consolidate DNS recovery/startup, compute backup and storage findings from discovery. [Backup drift audit](../audits/backup-script-drift-2026-08-21.md), [alerting](../alerting.md), [backup scripts](../../scripts/backups/) and [runbooks](../../runbooks/) establish historical context.
- NET/DNS items consolidate router, DNS, Tailnet and ingress findings. Start from [Tailnet access audit](../../homelab-audits/tailscale-access-requirements/tailscale-access-requirements.md) and [service inventory](../service-inventory.md).
- APP/CMP/OBS items consolidate application and virtualization discovery. See [repo health review](../homelab-repo-health-review.md) and [books audit](../audits/books-stack-review-2026-08-21.md).
- Owner's December runtime diagnostics are summarized in [current state](current-state.md); no raw diagnostics are tracked.

Before closing a finding, record evidence date, owner approval where required, test result, residual risk and related PR. Preserve historical notes; do not treat a repository change alone as remediation of deployed state.
