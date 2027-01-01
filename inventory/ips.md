# IP Inventory

## Main LAN

The owner reported these allocations on December 14, 2026 and added VM 170 on December 31.

| Role | LAN address | Observed allocation |
| --- | --- | --- |
| Verizon gateway | `192.168.1.1` | Router LAN gateway |
| Secondary Pi-hole (CT 200) | `192.168.1.53/24` | Static through Proxmox `vmbr0` |
| Raspberry Pi | `192.168.1.56/24` | Router reservation plus persistent static `dhcpcd.conf`; gateway `192.168.1.1`, localhost DNS |
| OptiPlex (`server`) | `192.168.1.100/24` | Static Netplan, DHCP disabled |
| P360 | `192.168.1.101/24` | Static on `vmbr0` |
| automation-mgmt-01 (VM 170) | `192.168.1.102/24` | Static cloud-init on `vmbr0`, gateway `192.168.1.1`, DNS `192.168.1.56` and `192.168.1.53` |
| Windows desktop | `192.168.1.154` | Static DHCP reservation |
| Gitea | `192.168.1.241` | Router reservation |
| codex-lab | `192.168.1.243/24` | Static DHCP reservation, DHCP default route retained |
| Minecraft | `192.168.1.251` | Router reservation |

The owner implemented DHCP pool `192.168.1.150–192.168.1.254` with a 24-hour lease. All existing reservations were retained. Implementation and validation details are recorded in [Phase 2.1 network discovery](../docs/homelab-v2/phase-2-network-planning.md#phase-21-network-discovery).

## Tailscale
- codex-lab → `100.84.204.79` (owner-confirmed December 14, 2026)
- automation-mgmt-01 (VM 170) → `100.69.182.119`, `fd7a:115c:a1e0::5c2b:b678` ([owner-confirmed January 1, 2027](../docs/homelab-v2/phase-3-automation.md#controller-network-security))
- P360 → `100.91.173.7` (owner-confirmed December 14, 2026)
- `server` → `100.77.136.106`
- `desktop-ianpc` → `100.117.228.49`
- `raspberrypi` → `100.111.36.105`
- `mint-admin` → `100.116.182.99`
- `iphone-ian` → `100.120.6.27`

The OptiPlex advertises no subnet routes. Its owner-confirmed preference is `--snat-subnet-routes=false` so Docker-forwarded Caddy traffic can retain its Tailnet source. P360 and Raspberry Pi advertise the LAN subnet and require subnet SNAT enabled. [Incident record](../docs/homelab-v2/net-02-ingress-matrix.md#optiplex-tailscale-snat-incident)

## Notes
- Server hostname resolves as `server`.
- Server exposes both LAN and Tailscale connectivity.
