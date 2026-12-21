# OptiPlex host firewall

The owner narrowed two inbound allowances on December 19–20, 2026. This record describes the exceptions and checks needed to maintain them. Keep complete firewall files, backups and runtime output in protected owner storage. See [change control](../change-control.md) before modifying production.

## Physical LAN

On December 19 the owner removed the blanket inbound allowance from `192.168.1.0/24`. The replacement UFW rules apply on `eno2`.

| Source | Destination | Purpose |
| --- | --- | --- |
| Desktop `192.168.1.154` | `192.168.1.100` TCP 22 | LAN SSH recovery |
| Raspberry Pi `192.168.1.56` and P360 `192.168.1.101` | `192.168.1.100` TCP 22 | Preserve SSH via subnet routers using source NAT |
| `192.168.1.0/24` | `192.168.1.100` TCP 8096 | Direct Jellyfin playback |
| `192.168.1.0/24` | Any local destination, UDP 7359 | Preserve Jellyfin discovery broadcasts |

The two router addresses can initiate SSH connections themselves. A routed connection can share that source address, so the host rule cannot identify the original client. Preserve the [Tailnet policy](net-03-access-matrix.md) and SSH authentication. Mint's direct physical LAN SSH exception is deferred pending a stable LAN address.

The owner confirmed fresh Desktop LAN and Tailnet SSH, Apple TV playback, Jellyfin HTTPS, Homepage widgets, Uptime Kuma and both exporters. The LAN rollback timer was canceled. Later remote Mint checks confirmed direct Tailnet SSH and routed SSH through P360. The Raspberry Pi failover path and discovery usage remain unverified.

## Docker bridges

On December 20 the owner replaced the unconditional `172.16.0.0/12` source allowance at the head of `ufw-before-input` in both the live chain and `/etc/ufw/before.rules`. Both replacement rules require IPv4 source `172.16.0.0/12`, ingress interface pattern `br-+` and TCP.

| Local destination | Destination ports | Observed dependencies |
| --- | --- | --- |
| `172.17.0.1` | 8096, 9100 | Caddy to Jellyfin and Prometheus to Node Exporter |
| `100.77.136.106` | 7878, 8096, 8989, 9696, 61208 | ARR integrations, Seerr to Jellyfin, Homepage and Kuma to Glances |

Any matching bridge source can use these exceptions. Recheck source pools, interface names, the Docker host gateway and the host Tailnet address after network changes. The Paperless default subnet falls outside this range. Other interfaces on multi-network containers can still match. Existing ICMP handling covers Kuma echo requests.

These rules govern host INPUT. Other host allowances, Tailnet enforcement and Docker forwarding still apply. The initial INPUT change preserved OUTPUT and FORWARD. The subsequent changes are recorded below.

## Validation and recovery

The owner observed traffic, tested the restrictions temporarily and verified automatic restoration of the original INPUT allowance. For deployment the owner checked the candidate with `iptables-restore --test --noflush`, applied the two runtime rules, removed the blanket rule and installed the matching file without reloading UFW. Both rules counted traffic. The owner confirmed fresh SSH over both remote paths, Homepage widgets, Kuma, Jellyfin playback, Seerr and ARR integrations, and healthy OptiPlex and Pi-hole scrapes. The deployment timer was canceled and the file still matched the candidate. Only the temporary trial exercised automatic rollback.

Before future changes, preserve the current UFW files and rule order, confirm local recovery and arm an independent timed rollback. Both remote Mint paths depend on Tailscale. If a required path fails, restore the affected previous allowance before removing its replacements. For bridge INPUT also restore the matching pre-change `before.rules` from the protected backup. Verify the live chain, saved configuration and fresh connections after recovery. Keep the LAN restrictions intact when reverting only the bridge change.

## OUTPUT and forwarding

On December 20, 2026 the owner removed two IPv4 exceptions from the running chains and `/etc/ufw/before.rules`. These had accepted all host OUTPUT to `172.16.0.0/12` and all FORWARD traffic from that range. The scoped INPUT rules remained in place. Host outbound traffic still defaults to allow.

The owner then changed `DEFAULT_FORWARD_POLICY` in `/etc/default/ufw` from ACCEPT to DROP. The live IPv4 FORWARD policy was already DROP. IPv6 changed from ACCEPT to DROP. Both UFW tracking chains lost their fallback accepts for NEW TCP and UDP. UFW reported deny incoming, allow outgoing and deny routed. The existing bridge-to-Tailscale route allowance remains. Tailscale and Docker jumps still precede UFW, so earlier accepts can bypass the default drop.

The owner reported successful automatic rollback of a temporary IPv4 fallback trial. After permanent deployment, both tracking chains were empty and both default DROP counters read zero at sampling. IPv6 kernel forwarding was disabled at preflight. No IPv6 forwarding exercise was demonstrated.

The owner confirmed fresh direct and subnet-routed SSH from Mint, private HTTPS, Homepage widgets, Kuma, Jellyfin playback, ARR and Seerr integrations, indexer connectivity and both Prometheus exporter targets. The final rollback timer and service were inactive. The owner applied runtime rules separately from the saved files without a UFW reload.

For recovery, distinguish the two changes. Reverting only the routed default requires the protected pre-change UFW defaults file, the previous live IPv4 DROP and IPv6 ACCEPT policies and both families’ NEW TCP/UDP tracking rules. Reverting the earlier exception removal requires its own pre-change before.rules backup and corresponding runtime rules. Preserve the scoped INPUT rules. Verify live and saved state independently after recovery.

## Reload and reboot validation

On December 20, 2026 the owner tested a controlled UFW reload followed by a separate OptiPlex reboot. The reload preserved the observed forwarding order and UFW status. The owner canceled the rollback timer after functional checks. It was inactive with no recorded execution in the checked interval.

After reboot, UFW status and the sorted running container inventory (names, images and published ports) matched the baseline. All 38 containers returned, the media drive mounted and both exporters reported up. The owner confirmed fresh direct and routed SSH, Homepage widgets, Kuma, Jellyfin, Immich, Vaultwarden, private Books, Shelfmark and IT Tools HTTPS, and Seerr and ARR integrations.

- Both families retained INPUT and FORWARD DROP policies, Tailscale first on INPUT and empty UFW forwarding tracking chains. Both scoped IPv4 bridge INPUT rules persisted. IPv4 forwarding was on and IPv6 forwarding was off.
- In both FORWARD chains the order changed from `ts-forward` → `DOCKER-USER` → `DOCKER-FORWARD` to `DOCKER-USER` → `DOCKER-FORWARD` → `ts-forward`. UFW followed all three. The IPv4 filter diff also showed reordered Docker rules and reassigned container addresses.
- The tested paths passed. Earlier Docker verdicts can terminate processing before Tailscale sees a forwarded packet. Recheck order after service lifecycle changes. Successful application checks alone cannot establish equivalent filtering for all sources. No rule reordering was applied.

## Remaining checks

- With local recovery available, verify an unauthorized new connection fails against a known listening host service while a permitted control succeeds. Check rule counters to establish the enforcement point.
- Defer redundant UFW rule cleanup. The [UDP discovery review](net-02-ingress-matrix.md#udp-discovery) is complete. The owner confirmed browser use of the seven retained application ports and [accepted Phase 2 with limitations](acceptance-criteria.md#phase-2-owner-acceptance).
