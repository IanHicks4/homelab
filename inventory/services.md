# Services Inventory

| Service | Host | Purpose | Access |
|---|---|---|---|
| Caddy | server | Reverse proxy / TLS termination | 80, 443 |
| Porkbun DDNS | server | Dynamic DNS updates | Internal/background |
| Homepage | server | Dashboard | Private Caddy HTTPS, Docker upstream `homepage:3000` |
| Uptime Kuma | server | Service monitoring | Port 3001 |
| Glances | server | System metrics | Internal/container |
| qBittorrent | server | Torrent client | Port 8080 |
| Gluetun | server | VPN container for qBittorrent stack | Port 6881/8080 pathing in stack |
| Jellyfin | server | Media server | Port 8096 / `jellyfin.kai.coach` |
| Immich Server | server | Photo management | Port 2283 / `immich.kai.coach` |
| Immich Postgres | server | Immich database | Internal only |
| Immich Redis | server | Immich cache/queue | Internal only |
| Immich Machine Learning | server | Immich ML service | Internal only |
| Prowlarr | server | Indexer manager | Port 9696 |
| Sonarr | server | TV automation | Port 8989 |
| Radarr | server | Movie automation | Port 7878 |
| Bazarr | server | Subtitle automation | Port 6767 |
| Seerr | server | Media requests | Port 5055 / `seerr.kai.coach` |
| FlareSolverr | server | Cloudflare challenge helper | Port 8191 |
| Recyclarr | server | arr profile sync | Internal/background |
| Vaultwarden | server | Password manager | Port 8088 / `vault.kai.coach` |
| Calibre Web Automated | server | Book library management and web access | Active internal/private; Tailscale `100.77.136.106:8083` / `books.kai.coach` |
| Shelfmark | server | Book search and viewing | Active internal/private; Tailscale `100.77.136.106:8084` / `shelf.kai.coach` |
| Paperless-ngx | server (OptiPlex) | Active document management for scanned paper records, OCR/search, metadata/tagging, and personal/project records | Internal/private via `paperless.kai.coach`; no direct host port |
