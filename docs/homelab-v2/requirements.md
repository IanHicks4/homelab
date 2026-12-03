# Requirements and constraints

Owner-confirmed during discovery through 2026-12-02. Requirements describe intent; proposed numerical objectives in [recovery objectives](recovery-objectives.md) require separate approval.

## Scope

| ID | Requirement |
|---|---|
| REQ-01 | Minimal budget; reuse existing equipment wherever feasible. |
| REQ-02 | Hybrid migration: selectively rebuild, preserve working production, avoid destructive greenfield cutover. |
| REQ-03 | Prioritize learning, security, reliability, automation, performance, organization and experimentation. |
| REQ-04 | Retain media streaming/acquisition, photo management, password management, document management and book management. |
| REQ-05 | Retain or explore Home Assistant, Minecraft hosting, AI/Codex experimentation, self-hosted Git and CI/CD, network engineering and virtual firewalls. |
| REQ-06 | Personal finance hosting, dedicated security/detection engineering labs, OSINT lab and general Linux experimentation are not currently needed. Archive candidates require review; this is not authorization to delete. |
| REQ-07 | Owner expects less than one hour of downtime for important production applications; actual coverage and recovery scenarios must be agreed and tested. |
| REQ-08 | Protect critical photos/videos, password vault data and documents; application configurations, Git repositories and Minecraft worlds are important. Movies/TV and book library are rebuildable; historical metrics/logs and experimental VM data are optional. |
| REQ-09 | Prefer quiet, energy-efficient, stable and maintainable infrastructure. |

## Constraints and proposed operating principles

Existing residential gigabit network, unmanaged switching and rack-mounted hardware constrain physical segmentation. There is no UPS currently; a PDU is not battery protection. The existing desktop backup destination is capacity-limited and intermittently available; no iCloud copy of the photo library is reported. A spare microSD card is available for a reversible Pi rebuild.

Preserve household internet and DNS during experiments; avoid making a virtual lab firewall the household gateway. Favor host-level controls and isolated virtual networks before buying managed hardware. Keep data and databases close to their application unless a measured operational benefit justifies relocation.

Use repeatable provisioning, reviewed configuration, secrets outside Git, independent recovery credentials, and measured backup/restore and rollback tests. Do not add clustering or orchestration merely for learning when a smaller isolated experiment suffices.

## Open requirements

- Confirm acceptable data-loss windows (RPO) and whether the one-hour target applies to physical disk/host failure, planned maintenance, or both.
- Confirm Home Assistant state classification and acceptable downtime; confirm which household/external users need each public service.
- Confirm backup destination availability, permitted offsite/offline destination, encryption/key recovery and budget.
- Verify switch model, port assignments, physical power dependencies and remaining wireless authentication details before physical network changes.
