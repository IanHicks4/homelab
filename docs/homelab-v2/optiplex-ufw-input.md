# OptiPlex IPv4 host INPUT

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

These rules govern host INPUT. Other host allowances, Tailnet enforcement and Docker forwarding still apply. The change left the broad Docker OUTPUT and FORWARD exceptions, IPv6 and Tailscale rules untouched.

## Validation and recovery

The owner observed traffic, tested the restrictions temporarily and verified automatic restoration of the original INPUT allowance. For deployment the owner checked the candidate with `iptables-restore --test --noflush`, applied the two runtime rules, removed the blanket rule and installed the matching file without reloading UFW. Both rules counted traffic. The owner confirmed fresh SSH over both remote paths, Homepage widgets, Kuma, Jellyfin playback, Seerr and ARR integrations, and healthy OptiPlex and Pi-hole scrapes. The deployment timer was canceled and the file still matched the candidate. Only the temporary trial exercised automatic rollback.

Before future changes, preserve the current UFW files and rule order, confirm local recovery and arm an independent timed rollback. Both remote Mint paths depend on Tailscale. If a required path fails, restore the affected previous allowance before removing its replacements. For bridge INPUT also restore the matching pre-change `before.rules` from the protected backup. Verify the live chain, saved configuration and fresh connections after recovery. Keep the LAN restrictions intact when reverting only the bridge change.

## Remaining checks

- With local recovery available, verify an unauthorized new connection fails against a known listening host service while a permitted control succeeds. Check rule counters to establish the enforcement point.
- Verify rule persistence after a controlled UFW reload and again after reboot. Recheck SSH, application paths, both exporters and Docker and Tailscale chain ordering.
- Review broad OUTPUT and FORWARD exceptions, Tailscale overlap, UDP discovery and remaining direct publications separately. Phase 2 remains open.
