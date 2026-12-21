# Port Inventory

## Public / Reverse Proxy
- `80/tcp` → Caddy HTTP
- `443/tcp` → Caddy HTTPS

## Owner-reported router forwarding (December 14, 2026)

- TCP 80 and 443 forwarded to Caddy on the OptiPlex.
- The owner disabled the listed `Minecraft-Server` TCP 25565 rule for `192.168.1.251` and confirmed it remained disabled after applying the change. External reachability remains untested. [Minecraft reactivation runbook](../runbooks/minecraft-reactivation.md)
- Five automatic UDP mappings to destination port 41641 likely serve Tailscale. Router loopback TCP rules 4567 and 4577 have unconfirmed purpose. [Router discovery](../docs/homelab-v2/phase-2-network-planning.md#phase-21-network-discovery)

## App Ports
- `2283/tcp` → Immich
- `3000/tcp` → Homepage on Docker networking behind Caddy. Host publication retired.
- `3001/tcp` → Uptime Kuma
- `5055/tcp` → Seerr
- `6767/tcp` → Bazarr
- `6881/tcp` → qBittorrent
- `6881/udp` → qBittorrent
- `7878/tcp` → Radarr
- `8080/tcp` → qBittorrent Web UI
- TCP 8083 (Calibre), 8084 (Shelfmark) and 8085 (IT Tools) host publications retired.
- Caddy uses internal TCP 8083, 8084 and 80 respectively.
- `8088/tcp` → Vaultwarden
- `8096/tcp` → Jellyfin
- `8191/tcp` → FlareSolverr
- `8989/tcp` → Sonarr
- `9210/tcp` → MuniGolf on the Windows desktop. The direct Tailnet grant permits Mint IPv4 only. [NET-03 evidence](../docs/homelab-v2/net-03-findings.md#munigolf-connectivity)
- `9696/tcp` → Prowlarr

## Admin / Infrastructure
- `9100/tcp` → OptiPlex Node Exporter on `172.17.0.1`. The separate Pi-hole exporter scrape uses `192.168.1.53:9100`.
- `22/tcp` → SSH
- `41641/udp` → Tailscale
- `53/tcp` / `53/udp` → systemd-resolved on localhost
- `5353/udp` → Glances Zeroconf disabled. No listener observed after the change.
- `7359/udp` → Jellyfin wildcard IPv4 listener retained for [LAN discovery](../docs/homelab-v2/net-02-ingress-matrix.md#udp-discovery).
