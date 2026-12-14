# IP Inventory

## Main LAN

The owner reported the following allocations on December 14, 2026.

| Role | LAN address | Observed allocation |
| --- | --- | --- |
| Verizon gateway | `192.168.1.1` | Router LAN gateway |
| Secondary Pi-hole (CT 200) | `192.168.1.53/24` | Static through Proxmox `vmbr0` |
| Raspberry Pi | `192.168.1.56/24` | Router reservation |
| OptiPlex (`server`) | `192.168.1.100/24` | Static Netplan, DHCP disabled |
| P360 | `192.168.1.101/24` | Static on `vmbr0` |
| Windows desktop | `192.168.1.154` | Dynamic DHCP |
| Gitea | `192.168.1.241` | Router reservation |
| codex-lab | `192.168.1.243` | Dynamic DHCP |
| Minecraft | `192.168.1.251` | Router reservation |

The current DHCP pool and separate allocation proposal are recorded in [Phase 2.1 network discovery](../docs/homelab-v2/phase-2-network-planning.md#phase-21-network-discovery).

## Tailscale
- P360 → `100.91.173.7` (owner-confirmed December 14, 2026)
- `server` → `100.77.136.106`
- `desktop-ianpc` → `100.117.228.49`
- `raspberrypi` → `100.111.36.105`
- `mint-admin` → `100.116.182.99`
- `iphone-ian` → `100.120.6.27`

## Notes
- Server hostname resolves as `server`.
- Server exposes both LAN and Tailscale connectivity.
