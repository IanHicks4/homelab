# Phase 2 network planning

The owner accepted [Phase 1](acceptance-criteria.md#phase-1-owner-acceptance) on December 14, 2026 and approved Phase 2 planning. The initial proposal retains the Verizon router, existing switch and infrastructure addresses. It requires no new hardware, VLAN deployment, renumbering or physical firewall. Existing lab isolation and household connectivity are constraints. Implementation and runtime validation require separate owner approval. [Roadmap](migration-roadmap.md) · [Architecture decisions](architecture-decisions.md)

## Existing architecture and known addresses

The December 2 owner-supplied baseline describes a Verizon CR1000B providing the Fios edge, DHCP and Wi-Fi on a shared household LAN with an unmanaged switch. The OptiPlex runs production Compose workloads and Caddy. The P360 runs Proxmox and the secondary DNS LXC. The Raspberry Pi hosts primary Pi-hole and host-native Unbound. The secondary runs native Pi-hole and local Unbound. The Windows desktop provides SMB storage. The baseline observed matching local DNS answers and passing DNSSEC checks. Client failover remains unverified. Tailscale supplies private and administrative access paths. Current subnet routing and access enforcement remain unknown. The December 14 owner evidence below identifies selected client DNS settings. [Current-state baseline](current-state.md) · [DNS recovery evidence](backup-production-validation.md#dns-configuration-captures)

## Phase 2.1 network discovery

The owner supplied the following observations on December 14, 2026. The [IP inventory](../../inventory/ips.md#main-lan) records the confirmed gateway, static addresses, reservations, dynamic leases and P360 Tailnet address. The P360 management name and effective Tailnet routes still require confirmation. Keep raw device identifiers and configuration exports in owner-controlled records.

| Area | Owner-reported state |
| --- | --- |
| DHCP | Pool `192.168.1.2–192.168.1.254` with a 1,440-minute lease. The pool range overlaps documented static addresses. Existing exclusions or collision protection still need confirmation. |
| Router security | IPv4 Normal Security and WAN firewall enabled. DMZ disabled. IPv6 disabled with no pinholes configured. |
| Automatic mappings | UPnP and automatic cleanup enabled. Five observed automatic UDP mappings to destination port 41641 are likely Tailscale. Ownership remains unverified. |
| Forwarding | TCP 80 and 443 to Caddy on the OptiPlex. TCP 25565 to Minecraft at `192.168.1.251`. The purpose of router loopback TCP rules 4567 and 4577 remains unconfirmed. |
| DNS and legacy interface | Router upstream DNS uses both Pi-holes. Desktop Ethernet is manually configured for Pi-hole DNS. Desktop Wi-Fi has manually configured Google DNS and was disconnected. OptiPlex uses the primary Pi-hole and Cloudflare DNS. The Raspberry Pi retains legacy `tun0`. The role of `tun0` and failover behavior remain unverified. |

### Proposed allocation policy

Preserve existing infrastructure addresses. Protect `192.168.1.1–192.168.1.149` and propose `192.168.1.150–192.168.1.254` for DHCP. Reserve the existing desktop and codex-lab addresses `192.168.1.154` and `192.168.1.243`. Keep the Raspberry Pi, Gitea and Minecraft reservations. These are proposed changes.

Before changing the pool, confirm the router can retain the Raspberry Pi reservation at `192.168.1.56` outside the proposed pool and exclude in-pool reservations from dynamic assignment. Review active leases and existing exclusions. If the router cannot preserve those reservations or a conflict is found, keep the existing scope until the owner approves a compatible plan. [IP inventory](../../inventory/ips.md) · [Ports](../../inventory/ports.md) · [Domains](../../inventory/domains.md)

### Minecraft disposition

The owner confirmed Minecraft is unused and authorized disabling its public TCP 25565 forward. The December 14 observation still showed the forward. Owner execution and external verification remain pending. Preserve the VM, world data, `192.168.1.251` reservation and public DNS configuration for on-demand use. [Minecraft reactivation runbook](../../runbooks/minecraft-reactivation.md)

## Access and dependencies

- **Public.** The service inventory documents Jellyfin, Seerr, Immich and the address form as intended public services. Caddy publishes TCP 80 and 443 in Compose. The address form uses the single configured webhook route to n8n. Keep the n8n editor and administrative interface private. Confirm the current public allowlist and required client behavior with the owner. [Service inventory](../service-inventory.md#confirmed-public-facing-services) · [Caddy configuration](../../compose/caddy/Caddyfile)
- **Private.** Preserve intended private HTTPS for Vaultwarden, Paperless, books, dashboards, automation and other internal routes. Keep selected direct Tailnet application ports until their consumers are known. Internal DNS and Caddy's internal certificates describe discovery and trust. Access enforcement needs positive and negative evidence, including for routes without the Authelia import. [Tailnet audit](../../homelab-audits/tailscale-access-requirements/tailscale-access-requirements.md) · [Caddy configuration](../../compose/caddy/Caddyfile)
- **Administrative.** Identify authorized devices and paths for OpenSSH or Tailscale SSH, Proxmox, router administration, both Pi-hole consoles and the Windows backup host. Confirm whether each management path needs remote access. Preserve an owner-verified local recovery path that works during DNS, proxy or Tailnet loss. Homepage links establish intended destinations. [Homepage configuration](../../configs/homepage/services.yaml) · [Network acceptance criteria](acceptance-criteria.md#network-and-dns)

| Machine-to-machine path | Dependency to preserve or confirm |
| --- | --- |
| Caddy to applications and Authelia | Shared Docker proxy endpoints, Jellyfin on the host gateway, and the address-form webhook on n8n. Check authentication and routing together. |
| Homepage and monitoring | Homepage calls services through the OptiPlex's own Tailnet IP and both Pi-hole status endpoints. Prometheus scrapes the secondary LXC and local exporters. Preserve the server-originated paths independently of human access. |
| Clients to DNS and each Pi-hole to Unbound | LAN resolver delivery over TCP and UDP 53, private-name resolution for remote clients, and recursion through each resolver's local Unbound. Verify how clients select either resolver and where private names point. |
| OptiPlex and Proxmox to desktop SMB | Preserve approved backup and readback flows over the LAN. Production evidence distinguishes the V2 and Proxmox destinations from legacy SMB. Confirm active clients and remaining legacy dependencies before any restrictions. |
| Offsite replication and DDNS | Preserve outbound B2, public DNS updates and existing monitoring notification paths. Confirm these paths with the owner before tightening egress. |
| Lab and artifact transfer | VM 130 uses the restricted relay for the isolated validation and Samba VMs. Preserve its existing boundary. Approved OptiPlex–codex-lab artifact transfer goes through the owner workstation with checksum verification. Direct SCP between the hosts is unavailable. |

[Monitoring configuration](../../compose/monitoring/prometheus.yml) · [Production backup destinations](backup-production-validation.md) · [Isolated lab](../codex-workflow.md#isolated-backup-lab-execution) · [Artifact transfer](../codex-workflow.md#owner-mediated-workstation-artifact-transfer)

## Conflicting or dated evidence

- The domain inventory lists three public names. The service inventory also lists the address form, while DDNS Compose includes `mc`. The owner confirmed Minecraft is idle and authorized disabling its forward while retaining DNS. Verify live public name resolution and reachability during an approved window.
- The port inventory lists Immich 2283 and Seerr 5055 as app ports. The current Compose files comment out the host mappings and Caddy targets container names. The August Tailnet audit and its books observations describe that review window. Confirm effective listeners and deployed overrides before classifying exposure.
- The hardware and storage inventories reference legacy `Backups`. Later production evidence also records `HomelabBackups` and `ProxmoxBackups`. Confirm current mount roles and dependencies. The December 2 baseline predates B2 publication and records that a cloud photo copy had yet to be reported. Use the later offsite production record for its validated scope.
- The target architecture proposes Pi subnet routing and a virtual lab firewall. It is a design proposal. Use the existing restricted lab procedure as the operational boundary and confirm any LAN routes or overlaps privately.

[DDNS](../../compose/ddns/compose.yaml) · [Immich](../../compose/immich/compose.yaml) · [Seerr](../../compose/arr/compose.yaml) · [Offsite production evidence](backup-production-validation.md#immich-and-vaultwarden-offsite-production-deployment) · [Target architecture](target-architecture.md)

## Owner information needed before implementation

Request a dated, sanitized summary. Keep actual access grants, raw configurations and device identifiers private.

| Finding | Information needed |
| --- | --- |
| NET-01 | Router reservation behavior outside and inside the proposed pool, current exclusions and leases, remaining client resolver assignments, local-record ownership, DNS failover, and any LAN/container/lab route overlap. |
| NET-02 | Approved public names and paths, external verification of the reported forwarding and the Minecraft disablement when performed, and deployed Caddy/Compose/host listeners by bind address. Identify clients that use each private HTTPS route or direct port, internal CA trust needs, and the current source, destination and requirement for each monitoring and SMB flow. |
| NET-03 | Required human and service access by role, SSH mode, live Tailnet grants and tags at a summarized level, subnet advertisers and consumers, exit-node use, MagicDNS or split DNS behavior, and a local or console recovery path for each managed host. Confirm whether self-addressed service calls traverse policy. |
| NET-04 | Current Wi-Fi security and guest/IoT dependencies, ownership of the observed UDP mappings and purpose of loopback TCP 4567 and 4577, remote router administration, hairpin behavior and DNS-rebind exceptions with their dependent clients. Identify where the owner can export or recover router settings privately. |

## Proposed sequence and acceptance criteria

All criteria below are pending. Preserve the [existing prerequisites for disruptive changes](acceptance-criteria.md#recovery-readiness-gate-before-disruptive-changes), operational follow-ups and accepted recovery deferrals.

1. **Reconcile allocations and DNS responsibilities (NET-01).** Review the owner evidence and approve the retained addresses, reservation or exclusion for each infrastructure host, DNS record ownership and non-overlapping ranges. Account for both resolvers and IPv6 before proposing any DHCP or DNS change.
2. **Review ingress and dependencies (NET-02).** Approve a source-role, destination, protocol and purpose matrix covering public, private, administrative and machine flows. During separately approved validation, verify intended public routes from outside, private and administrative paths from allowed sources, and denial from unauthorized sources. Confirm Caddy, application auth, the scoped n8n webhook, monitoring and backup/readback paths.
3. **Review Tailnet policy and recovery (NET-03).** Review a least-privilege candidate off-host with a rollback to the existing policy and a usable local console. Before promotion, verify authorized users, machine flows and required DNS and routes, and verify unrelated clients cannot reach management or private targets. Preserve lab isolation and the owner-mediated transfer path.
4. **Review the router and stage any approved changes (NET-04).** Inventory and approve each Wi-Fi, automatic mapping, legacy rule or rebind disposition. Retain a recoverable pre-change configuration privately. Test one separately approved change at a time, including household connectivity, intended public access, and DNS with either resolver unavailable. Stop and restore the prior setting if household connectivity, administrative recovery, workload access or required dependencies regress.

Record the reviewed inventory, approved access matrix, evidence for positive and negative cases, and rollback outcome before proposing closure of NET-01 through NET-04. [Findings register](findings-register.md) · [Change control](../change-control.md)
