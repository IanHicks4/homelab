# Target architecture v1.0 (proposal)

This is a design candidate using existing hardware. See [decisions](architecture-decisions.md) for approval status and [roadmap](migration-roadmap.md) for prerequisites.

## Logical architecture

```mermaid
flowchart TD
  WAN[Internet] --> GW[Residential gateway / DHCP / Wi-Fi]
  GW --> LAN[Existing household LAN and switching]
  LAN --> PI[Pi: primary DNS, Unbound, Tailscale]
  LAN --> OPT[OptiPlex: production Compose and data]
  LAN --> PVE[P360: Proxmox]
  LAN --> PC[Desktop: local backup destination]
  PVE --> DNS[Secondary DNS LXC]
  PVE --> INF[Infrastructure guests: monitoring, Git / CI]
  PVE --> HA[Home Assistant and on-demand Minecraft]
  PVE --> FW[Virtual lab firewall]
  FW --> LAB[Isolated engineering network]
  PI -. backups .-> PC
  OPT -. backups .-> PC
  PVE -. backups .-> PC
  PC -. future encrypted copy .-> OFF[Independent offline / offsite storage]
```

Logical relationships only; the diagram is not a verified cable map or firewall rule set.

## Host roles

| Host | Proposed retained responsibilities | Candidate improvements |
|---|---|---|
| Raspberry Pi | Primary DNS, Unbound, Tailscale subnet routing | Clean supported 64-bit Lite OS on spare media; native services; minimal packages, monitoring and recovery |
| OptiPlex | Media/acquisition, Jellyfin, Immich main service/database, Paperless, books, Vaultwarden, Caddy and Authelia initially | Stable mounts, restricted data access, controlled images, application backups |
| P360 | Proxmox, secondary DNS, Home Assistant, Minecraft on demand | Independent observability, isolated Git/CI/Codex environment, recovery capacity; GPU inference experiment if justified |
| Desktop | Existing local backup target | Validated mount, capacity/retention and access controls |
| Offline/offsite | Critical data protection | Evaluate an encrypted, independently recoverable copy |

Keep storage-dependent workloads together unless tests demonstrate a benefit. Avoid placing both the application and its only independent backup in the same failure domain. Preserve the ability to reach monitoring directly from an authorized management path if the OptiPlex proxy/authentication is unavailable.

## Network and access design

Retain the household gateway and existing LAN initially. Prefer preserving infrastructure addresses while defining DHCP reservations/exclusions and an IP allocation register. Reserve distinct, non-overlapping lab and container address pools after checking LAN, Tailnet and existing routes.

Create an isolated Proxmox bridge with no physical uplink or host management address, routed through a dedicated virtual firewall (OPNsense or Linux candidate). Explicitly deny lab-to-household/production and management access by default, allow only reviewed flows, and test IPv4/IPv6 behavior, egress and emergency local access. Do not route household traffic through the lab. A virtual bridge alone is not a complete security boundary.

Classify services as public, trusted private or administrative. Enforce these classes via ingress and firewall policies plus app authentication; DNS and TLS alone are not access controls. Reconcile required direct ports, Homepage integrations, subnet routing and Tailnet policies against the existing access audit. Verify from approved external and internal vantage points. Preserve local recovery access and roll back one change at a time.

## Automation and platform design

- Git holds sanitized desired state and decisions; Ansible is a candidate for host configuration and shared DNS settings. Use role-specific variables and supported configuration interfaces, not blind replacement of live databases.
- Cloud-init and maintained golden images provision Linux guests where appropriate. Allocate resources by measured demand and keep recovery headroom.
- Docker Compose remains the production application platform. Review network membership, socket access, mounts, secrets, restart behavior and image compatibility; preserve media hardlinks/atomic moves.
- Prometheus, Grafana, Loki and Uptime Kuma are candidates for staged relocation to a P360 guest; agents stay near workloads. Retain alerting and test independent reachability.
- Native guest and application backups remain separate from configuration version control. Evaluate versioned encrypted repositories (e.g. Restic) after inspecting existing backup behavior.

## Non-goals and tradeoffs

No new router, managed switch, compute server, Kubernetes, Ceph or HA cluster is required for the initial design. Physical segmentation and full automatic failover may require additional hardware or architecture changes later. Two physical DNS servers improve availability but do not provide power/network redundancy. A one-hour recovery target cannot be guaranteed for bulk-disk loss without tested recovery capacity or replication.

GPU inference, observability resource sizing, final firewall product, naming and IP plan remain proposals. Avoid running arbitrary experimental/CI jobs with access to production secrets or host administration.
