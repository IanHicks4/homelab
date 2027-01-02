# Current-state baseline

**As observed during owner-supplied read-only discovery through 2026-12-02.** This is a sanitized summary, not a full runtime inventory. Exact identifiers, raw output and security-sensitive test details are intentionally omitted. Existing [inventory](../../inventory/) and [service inventory](../service-inventory.md) contain repository evidence; runtime can differ.

## Physical and compute inventory

| System | Role | Observations |
|---|---|---|
| Verizon CR1000B | Household gateway, DHCP, Wi-Fi | Gigabit Fios Ethernet WAN; existing unmanaged switch; observed wired server links negotiate gigabit. Coax inactive in router status. |
| Raspberry Pi 4 (4 GB) | DNS and remote network connectivity | Bullseye-era installation, ARM64 kernel with ARM32 userspace; Pi-hole in Docker, host Unbound, Tailscale. Legacy packages are retirement candidates. Spare boot media available. |
| Dell OptiPlex 7060 | Production Docker and bulk storage | Ubuntu 24.04 LTS; i5-8500T, 16 GB RAM, 256 GB NVMe, external 8 TB HDD. Short sample shows adequate but lower memory headroom than P360. |
| Lenovo P360 Tiny | Proxmox and secondary DNS | i5-12600T, 32 GB DDR5, 512 GB NVMe, NVIDIA T400, integrated Intel graphics. LVM-thin storage, ample current compute headroom. [January 1 network recovery and kernel maintenance](p360-network-incident-2027-01-01.md). |
| Desktop | Existing SMB backup target | Shared filesystem with other desktop data; independent host but same household. |

PDU present, no UPS reported. Link speed is not measured end-to-end throughput. Switch model, precise port topology and long-term utilization remain unverified.

## Network and DNS

Household and most virtualization workloads share the physical LAN. Tailscale is used for private access and remote administration. The existing router provides DHCP; address allocation requires reconciliation. Preserve current public service requirements and existing client access while reviewing policy. Later owner-reported addressing, forwarding and resolver evidence is recorded in [Phase 2.1 network discovery](phase-2-network-planning.md#phase-21-network-discovery).

Two Pi-hole instances operate on separate physical hosts, each configured to use a local Unbound. Primary is containerized; secondary is a native unprivileged LXC. Direct tests matched all 12 discovered local records; both subscribe to the same two enabled lists and passed the supplied DNSSEC checks. This does not prove full filtering parity or failover. Primary has a generated resolver configuration requiring runtime reconciliation. DNS records are maintained manually. Owner confirmed legacy OpenVPN is no longer needed. Router, power and switching remain shared failure domains.

The owner deployed the NET-02 Caddy source gate, wedding-address retirement and monitoring changes on December 14–15. Trusted-client and monitoring checks passed. The owner accepted the risk of deferring independent post-deployment WAN validation. Direct-port and broader access-control review remain in Phase 2. [NET-02 production evidence](net-02-ingress-matrix.md#owner-reported-production-implementation-and-acceptance)

## Production applications

The OptiPlex runs Compose-managed media, photos, password management, document management, books, authentication, ingress, workflow automation, dashboards and observability. Major stateful workloads use persistent data paths, and many application stacks have repository backup scripts. Public and private access intent is documented; actual enforcement requires authorized tests. Immich is the largest memory workload in the supplied point-in-time sample.

The P360 inventory showed one running secondary DNS LXC and stopped guest workloads, including Home Assistant, Minecraft, Codex and older lab guests/templates. Keep useful state before retirement. The hypervisor is not intended to become a general container application host.

## Storage and recovery

| Observation | Interpretation |
|---|---|
| Both NVMe devices and external HDD report SMART overall pass | No immediate replacement indicated; not a failure prediction. Review HDD report warning and run scheduled self-tests after protection is established. |
| System SSDs have different operating histories | Trend endurance and health; prioritize data protection over speculative replacements. |
| Bulk drive mostly contains rebuildable entertainment content | Critical photo data still needs independent protection. |
| Local application backup directory accounts for much of root filesystem usage | Inventory retention and staging before cleanup. |
| Desktop SMB backups exist for many applications | Freshness, completeness, consistency, destination validation and restoration need evidence. |
| Both Pi-hole configurations, the Proxmox host configuration and guests 130 and 200 have independently stored backup archives | The scoped weekly guest job is enabled. The owner reported two failed runs due to offline storage. Successful unattended backup, notification delivery and functional recovery remain unverified. [Phase 1.7 production evidence](backup-production-validation.md#phase-17-infrastructure-protection) |

Owner reports critical/noncritical stale-backup alert thresholds of three/seven days and infrequent alerts. This is not proof of successful restores. No independent cloud photo copy was reported. Exact private capacity and security evidence belongs in operator-controlled records.

## Evidence references

- [Repository health review](../homelab-repo-health-review.md) and [backup drift audit](../audits/backup-script-drift-2026-08-21.md): historical findings, not proof of current live behavior.
- [Books audit](../audits/books-stack-review-2026-08-21.md) and [storage inventory](../../inventory/storage.md): documented mount and storage intent.
- [Tailnet access requirements](../../homelab-audits/tailscale-access-requirements/tailscale-access-requirements.md): historical configured flows, not an approved policy.
- [Alerting](../alerting.md), [backup scripts](../../scripts/backups/) and [runbooks](../../runbooks/): existing recovery design.
- Owner-supplied December 2026 runtime outputs and requirements: summarized here, not committed as raw evidence.

The existing repository was reviewed at baseline commit `140e751e4d8c8f990e92c824df039ebd6cdac7eb`. This document does not reconcile existing operational files or assert every runtime dependency has been discovered.
