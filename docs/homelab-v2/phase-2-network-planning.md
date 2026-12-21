# Phase 2 network planning

The owner accepted [Phase 1](acceptance-criteria.md#phase-1-owner-acceptance) on December 14, 2026 and approved Phase 2 planning. The initial proposal retains the Verizon router, existing switch and infrastructure addresses. It requires no new hardware, VLAN deployment, renumbering or physical firewall. Existing lab isolation and household connectivity are constraints. Implementation and runtime validation require separate owner approval. [Roadmap](migration-roadmap.md) · [Architecture decisions](architecture-decisions.md)

## Acceptance evidence and follow-ups

The owner [accepted Phase 2](acceptance-criteria.md#phase-2-owner-acceptance) on December 20, 2026. The following owner observations update the earlier discovery record.

- **Routing.** P360, codex-lab and the OptiPlex shared the household LAN and gateway. Their inactive default Docker bridges reused the same prefix on separate hosts. The observed OptiPlex bridges, including Paperless, did not overlap the LAN or one another. No renumbering is indicated. Offline guests, isolated networks without host addresses and arbitrary remote LANs remain outside this sample. Continue observing representative DHCP renewals.
- **Resolvers.** Both Pi-holes used local Unbound on loopback port 5335 with no conditional forwarding entries. Both reported no active forwarding zones, a configured root trust anchor, a signed answer for the valid test and SERVFAIL for the deliberately invalid test. The Pi explicitly includes its Pi-hole configuration, excluding the generated Tailscale forwarding file. Recheck that exclusion if changing includes. The LXC system resolver used Cloudflare independently of Pi-hole upstream selection.
- **DNS recovery.** [Prior captures](backup-production-validation.md#dns-configuration-captures) establish separate encrypted archives and integrity checks. Confirm freshness after changes. Carry full list and client filtering parity, startup and alert verification, and [functional restoration](../../runbooks/dns-backup-recovery.md) into the Phase 4 DNS review. The owner deferred single-resolver outage and subnet-router failover exercises.
- **Ingress.** On cellular with Tailscale disconnected, the owner reached Jellyfin, Seerr and Immich login pages. Homepage, Books, Shelfmark and Tools returned NXDOMAIN. Those requests did not exercise Caddy’s external denial. Independent source-gate testing and an unauthorized-source host firewall check remain open. [Reload and reboot](optiplex-ufw-input.md#reload-and-reboot-validation) preserved tested access with different forwarding order. Recheck after service changes.
- **Direct access.** The owner uses all seven remaining [application ports](net-03-access-matrix.md) in a browser. Retain them for that purpose. Application authentication and the deferred Send-to-Kindle check remain separate follow-ups.

## Existing architecture and known addresses

The December 2 owner-supplied baseline describes a Verizon CR1000B providing the Fios edge, DHCP and Wi-Fi on a shared household LAN with an unmanaged switch. The OptiPlex runs production Compose workloads and Caddy. The P360 runs Proxmox and the secondary DNS LXC. The Raspberry Pi hosts primary Pi-hole and host-native Unbound. The secondary runs native Pi-hole and local Unbound. The Windows desktop provides SMB storage. The baseline observed matching local DNS answers and passing DNSSEC checks. Client failover remains unverified. Tailscale supplies private and administrative access paths. On December 15 the owner replaced the unrestricted Tailnet grant with the reviewed least-privilege policy and reconfirmed both approved subnet routes. [NET-03 production evidence](net-03-findings.md#production-implementation-and-acceptance) The December 14 owner evidence below identifies selected client DNS settings. [Current-state baseline](current-state.md) · [DNS recovery evidence](backup-production-validation.md#dns-configuration-captures)

## Phase 2.1 network discovery

The owner supplied the following observations on December 14, 2026. The [IP inventory](../../inventory/ips.md#main-lan) records the confirmed gateway, static addresses, reservations, dynamic leases and P360 Tailnet address. The later NET-03 evidence covers the deployed P360 widget endpoint and Mint's remote subnet route. The P360 management name still requires confirmation. Keep raw device identifiers and configuration exports in owner-controlled records.

| Area | Owner-reported state |
| --- | --- |
| DHCP | The owner moved the pool from `192.168.1.2–192.168.1.254` to `192.168.1.150–192.168.1.254` and retained the 24-hour lease. |
| Router security | IPv4 Normal Security and WAN firewall enabled. DMZ disabled. IPv6 disabled with no pinholes configured. |
| Automatic mappings | UPnP and automatic cleanup enabled. Five automatic UDP mappings targeted port 41641. Later [NET-04 observations](net-04-router-review.md#automatic-mappings-and-remote-connectivity) are consistent with possible Tailscale use. Ownership remains unverified. |
| Forwarding | TCP 80 and 443 to Caddy on the OptiPlex. The `Minecraft-Server` TCP 25565 rule for `192.168.1.251` remains listed and disabled after applying the change. External reachability remains untested. The purpose of router loopback TCP rules 4567 and 4577 remains unconfirmed. |
| DNS and legacy interface | Router upstream DNS uses both Pi-holes. Desktop Ethernet is manually configured for Pi-hole DNS. Desktop Wi-Fi has manually configured Google DNS and was disconnected. OptiPlex uses the primary Pi-hole and Cloudflare DNS. The Raspberry Pi retains legacy `tun0`. The role of `tun0` and failover behavior remain unverified. |

### NET-01 allocation implementation

The owner completed the allocation change on December 14. Infrastructure addresses were preserved. The range `192.168.1.1–192.168.1.149` is outside general DHCP allocation, and `192.168.1.150–192.168.1.254` is the DHCP pool. The desktop and codex-lab became reservations at `192.168.1.154` and `192.168.1.243`. All prior reservations survived the change. The Pi retains its router reservation and has persistent static settings in `dhcpcd.conf` with `192.168.1.56/24`, gateway `192.168.1.1` and localhost DNS.

- Both Pi-holes independently returned public DNS answers. Client failover and DNS modernization remain separate work.
- From the desktop, OptiPlex TCP 22 and P360 TCP 8006 worked. The owner verified both existing OptiPlex CIFS mounts and TCP 445 to the desktop.
- codex-lab retained `192.168.1.243/24`, its DHCP default route and Tailnet address `100.84.204.79`. Existing SSH access worked. Direct LAN TCP 22 and ICMP tests failed. The owner believes administration is intentionally Tailscale-only. The enforcement mechanism remains unverified.

Address allocation implementation is complete. Sustained lease observation and DNS modernization remain open. See the scoped route review above. The evidence covers the observed hosts and checks. [IP inventory](../../inventory/ips.md) · [Acceptance evidence](acceptance-criteria.md#network-and-dns)

### Minecraft disposition

The owner confirmed Minecraft is unused and disabled the public TCP 25565 forward on December 14. The rule remains listed and disabled. External reachability remains untested. Preserve the VM, world data, `192.168.1.251` reservation and public DNS configuration for on-demand use. [Minecraft reactivation runbook](../../runbooks/minecraft-reactivation.md)

## Access and dependencies

Use the [NET-02 ingress matrix](net-02-ingress-matrix.md) for configured routes, host bindings and the remaining access checks.

- **Public.** Jellyfin, Seerr and Immich are the retained public Caddy services. Caddy publishes TCP 80 and 443 in Compose. The owner retired the address form and its webhook route. The n8n editor and administrative interface remain private. [Service inventory](../service-inventory.md#confirmed-public-facing-services) · [Caddy configuration](../../compose/caddy/Caddyfile)
- **Private.** Preserve intended private HTTPS for Vaultwarden, Paperless, books, dashboards, automation and other internal routes. Keep selected direct Tailnet application ports until their consumers are known. Internal DNS and Caddy's internal certificates describe discovery and trust. Access enforcement needs positive and negative evidence, including for routes without the Authelia import. [Tailnet audit](../../homelab-audits/tailscale-access-requirements/tailscale-access-requirements.md) · [Caddy configuration](../../compose/caddy/Caddyfile)
- **Administrative.** Identify authorized devices and paths for OpenSSH or Tailscale SSH, Proxmox, router administration, both Pi-hole consoles and the Windows backup host. Confirm whether each management path needs remote access. Preserve an owner-verified local recovery path that works during DNS, proxy or Tailnet loss. Homepage links establish intended destinations. [Homepage configuration](../../configs/homepage/services.yaml) · [Network acceptance criteria](acceptance-criteria.md#network-and-dns)

| Machine-to-machine path | Dependency to preserve or confirm |
| --- | --- |
| Caddy to applications and Authelia | Shared Docker proxy endpoints and Jellyfin on the host gateway. Check authentication and routing together. |
| Homepage and monitoring | Homepage calls services through the OptiPlex's own Tailnet IP and both Pi-hole status endpoints. Prometheus scrapes the secondary LXC and local exporters. Preserve the server-originated paths independently of human access. |
| Clients to DNS and each Pi-hole to Unbound | LAN resolver delivery over TCP and UDP 53, private-name resolution for remote clients, and recursion through each resolver's local Unbound. Verify how clients select either resolver and where private names point. |
| OptiPlex and Proxmox to desktop SMB | Preserve approved backup and readback flows over the LAN. Production evidence distinguishes the V2 and Proxmox destinations from legacy SMB. Confirm active clients and remaining legacy dependencies before any restrictions. |
| Offsite replication and DDNS | Preserve outbound B2, public DNS updates and existing monitoring notification paths. Confirm these paths with the owner before tightening egress. |
| Lab and artifact transfer | VM 130 uses the restricted relay for the isolated validation and Samba VMs. Preserve its existing boundary. Approved OptiPlex–codex-lab artifact transfer goes through the owner workstation with checksum verification. Direct SCP between the hosts is unavailable. |

[Monitoring configuration](../../compose/monitoring/prometheus.yml) · [Production backup destinations](backup-production-validation.md) · [Isolated lab](../codex-workflow.md#isolated-backup-lab-execution) · [Artifact transfer](../codex-workflow.md#owner-mediated-workstation-artifact-transfer)

## Conflicting or dated evidence

- The domain inventory lists three public names. The service inventory also lists the address form, while DDNS Compose includes `mc`. The owner disabled Minecraft forwarding and retained the DDNS configuration. Verify live public name resolution and external reachability during an approved window.
- The port inventory lists Immich 2283 and Seerr 5055 as app ports. The current Compose files comment out the host mappings and Caddy targets container names. The August Tailnet audit and its books observations describe that review window. Confirm effective listeners and deployed overrides before classifying exposure.
- The hardware and storage inventories reference legacy `Backups`. Later production evidence also records `HomelabBackups` and `ProxmoxBackups`. Confirm current mount roles and dependencies. The December 2 baseline predates B2 publication and records that a cloud photo copy had yet to be reported. Use the later offsite production record for its validated scope.
- The target architecture proposes Pi subnet routing and a virtual lab firewall. It is a design proposal. Use the existing restricted lab procedure as the operational boundary and confirm any LAN routes or overlaps privately.

[DDNS](../../compose/ddns/compose.yaml) · [Immich](../../compose/immich/compose.yaml) · [Seerr](../../compose/arr/compose.yaml) · [Offsite production evidence](backup-production-validation.md#immich-and-vaultwarden-offsite-production-deployment) · [Target architecture](target-architecture.md)

## Implementation status and remaining owner information

Keep raw configurations, identity-specific policy material and runtime evidence in protected owner records.

| Finding | Owner evidence and remaining work |
| --- | --- |
| NET-01 | Sustained lease observations beyond the checked hosts, remaining client resolver assignments, local-record ownership, DNS failover and modernization, and any newly introduced or previously offline network ranges. |
| NET-02 | Implementation and trusted-client acceptance complete. Independent post-deployment WAN testing deferred with explicit owner risk acceptance. NET-02 was accepted with documented residual risks through PR #90. Track remaining direct listeners and network access controls in NET-03 and NET-04 as applicable. [NET-02 production evidence](net-02-ingress-matrix.md#owner-reported-production-implementation-and-acceptance) |
| NET-03 | Deployed and formally accepted with residual risks on December 15, 2026. All 54 owner-reported automated checks passed. Verify the next scheduled backup cycle, check the relay during the next approved exercise and observe remote Desktop access during normal use. [Access matrix](net-03-access-matrix.md) · [Accepted risks and follow-ups](net-03-findings.md#accepted-residual-risks-and-operational-follow-ups) |
| NET-04 | Owner accepted December 17, 2026 with residual risks. UPnP disabled with representative rollback tested. Books and Shelfmark use Tailnet DNS targets and rebind protection has zero exceptions. Provider rules and sampled hairpin behavior retained. [Router evidence and risks](net-04-router-review.md) |

PR #97 completed the scoped Node Exporter binding and Homepage direct-port retirement. The owner narrowed [OptiPlex LAN and Docker INPUT](optiplex-ufw-input.md) on December 19–20. The owner also [removed broad OUTPUT and FORWARD exceptions and set routed default deny](optiplex-ufw-input.md#output-and-forwarding). The [UDP discovery review](net-02-ingress-matrix.md#udp-discovery) is complete. The [reload and reboot checks](optiplex-ufw-input.md#reload-and-reboot-validation) passed for tested paths with a change in forwarding order. Negative testing, other firewall allowances, application authentication, backup freshness schedules and independent WAN checks remain open. [Owner validation](net-02-ingress-matrix.md#pr-97-direct-port-hardening)

## Proposed sequence and acceptance criteria

Phase 2 is accepted with the follow-ups above. The owner accepted NET-04 on December 17. Preserve the [existing prerequisites for disruptive changes](acceptance-criteria.md#recovery-readiness-gate-before-disruptive-changes), operational follow-ups and accepted recovery deferrals.

1. **Reconcile allocations and DNS responsibilities (NET-01).** The owner implemented the retained allocations and verified both resolvers independently. Observe representative leases over time, reconcile DNS responsibilities and review new address ranges as they come online.
2. **Review ingress and dependencies (NET-02).** Owner implemented the Caddy source gate, address retirement and monitoring changes. Trusted-client and monitoring acceptance passed. Independent WAN validation was deferred by the owner. NET-02 is accepted with documented residual risks upon owner approval and merge of PR #90. [NET-02 production evidence](net-02-ingress-matrix.md#owner-reported-production-implementation-and-acceptance)
3. **Review Tailnet policy and recovery (NET-03).** The owner accepted the deployed policy, including the documented codex-lab local login limitation and untested router failover. Retain the [owner runbook](../../runbooks/net-03-tailnet-policy.md) for future approved changes.
4. **Router review (NET-04).** The owner accepted the wireless, mapping, legacy rule and rebind decisions. For future router changes, review dependencies and obtain owner approval. Retain a recoverable pre-change configuration privately. Test one separately approved change at a time, including household connectivity, intended public access, and DNS with either resolver unavailable. Stop and restore the prior setting if household connectivity, administrative recovery, workload access or required dependencies regress.

Use the reviewed inventory, approved access matrix, positive and negative access evidence and rollback outcomes when reviewing the outstanding Phase 2 criteria. [Findings register](findings-register.md) · [Change control](../change-control.md)
