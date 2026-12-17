# Domain Inventory

## Public Domains
- `jellyfin.kai.coach` → Jellyfin
- `seerr.kai.coach` → Seerr
- `immich.kai.coach` → Immich

## On-demand

- `mc.kai.coach` is configured in DDNS for Minecraft. The owner confirmed the service is idle and disabled its public forward. External reachability remains untested. Preserve the DNS configuration for future use. [Minecraft reactivation runbook](../runbooks/minecraft-reactivation.md)

## Restricted / Internal
- `vault.kai.coach` → Vaultwarden
- `home.kai.coach` → Homepage
- `status.kai.coach` → Uptime Kuma
  - Uses internal TLS in Caddy
- `books.kai.coach` → Calibre Web Automated
  - Uses internal TLS in Caddy
- `shelf.kai.coach` → Shelfmark
  - Uses internal TLS in Caddy
- `paperless.kai.coach` → Paperless-ngx
  - Uses internal TLS in Caddy

## Notes
- The owner retired the `address.kai.coach` Caddy route and DDNS target and confirmed deletion of the Porkbun record. Independent authoritative verification remains open. [NET-02 production evidence](../docs/homelab-v2/net-02-ingress-matrix.md#owner-reported-production-implementation-and-acceptance)
- Domain management includes Porkbun DDNS.
- Caddy is the reverse proxy in front of the public services.
- Books routes are documented as internal/private; route presence is not evidence of public exposure.
- Both Pi-holes resolve `books.kai.coach` and `shelf.kai.coach` to the OptiPlex Tailnet address `100.77.136.106`. [NET-04 DNS validation](../docs/homelab-v2/net-04-router-review.md#dns-rebind-protection)
- The Paperless route is documented as internal/private; route presence is not evidence of public exposure.
