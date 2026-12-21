# NET-02 ingress matrix and production acceptance

This is a repository configuration review against the owner's December 14, 2026 router and addressing evidence. Access classes describe intended use. A configured route, bind address, DNS record or certificate does not establish current reachability or authorization. Effective listeners, access policies and client behavior require separately approved validation. [Network plan](phase-2-network-planning.md) · [Service inventory](../service-inventory.md#configured-routes-with-exposure-notes) · [Historical Tailnet audit](../../homelab-audits/tailscale-access-requirements/tailscale-access-requirements.md)

## Caddy routes

Compose publishes Caddy on host TCP 80 and 443 without specifying a host IP. The owner reported WAN forwards for both. Public and private virtual hosts share those listeners. Private DNS and Caddy internal TLS establish naming and certificate trust. The owner confirmed WAN requests reached every configured virtual host before remediation. The owner deployed the private source gate, wedding-address retirement and monitoring changes from PRs #88 and #89. Trusted-client and monitoring acceptance passed. NET-02 is accepted with documented residual risks upon owner approval and merge of PR #90. [Caddyfile](../../compose/caddy/Caddyfile) · [Caddy Compose](../../compose/caddy/compose.yaml) · [DDNS Compose](../../compose/ddns/compose.yaml) · [Owner promotion and rollback](../../runbooks/net-02-caddy-ingress.md)

In both tables, host ports are TCP unless stated otherwise. **Tailnet bind** means the configured OptiPlex address `100.77.136.106`. **None published** means the reviewed service's Compose definition has no active host port mapping. It can still have a container listener or a deployed override. Backend addresses in the proxy column describe container endpoints unless specified.

| Service and domain | Intended access | Configured proxy route | Direct host binding | Authentication or boundary | Machine dependencies | Alternative path and runtime check |
| --- | --- | --- | --- | --- | --- | --- |
| Jellyfin · `jellyfin.kai.coach` | Public HTTPS | `host.docker.internal:8096` | Host network, TCP 8096 target; bind address unstated | Jellyfin accounts; no Caddy forward auth | Caddy host gateway, Homepage widget | Retain UDP 7359 for LAN discovery. Verify direct LAN/Tailnet access and public proxy behavior. |
| Seerr · `seerr.kai.coach` | Public HTTPS | `seerr:5055` | None published; loopback 5055 example commented | App login; no Caddy forward auth | Homepage widget and media/ARR integrations | Confirm deployed overrides, app authentication and effective access for media integrations. |
| Immich · `immich.kai.coach` | Public HTTPS | `immich-server:2283` | None published; Tailnet 2283 example commented | App login; no Caddy forward auth | Homepage widget, Immich database/cache/ML | Confirm no direct 2283 publication and public clients authenticate through Caddy. |
| Vaultwarden · `vault.kai.coach` | Private | `vaultwarden:80`, internal TLS | None published | App authentication and separate admin settings; no Caddy forward auth | Homepage status check and vault clients | Confirm direct host port 8088 from the inventory is absent or restricted, and verify the WAN boundary for vault and admin paths. |
| Homepage · `home.kai.coach` | Private | `homepage:3000`, internal TLS | No host publication | Caddy Authelia; app allowed-host setting | Six private [backend monitors](#homepage-backend-monitoring). Widgets use their existing targets. | Host publication retired in PR #97. Owner verified HTTPS, Authelia, widgets and internal monitoring. |
| Uptime Kuma · `status.kai.coach` | Private | `uptime-kuma:3001`, internal TLS | None published | Caddy Authelia; app accounts | Homepage status check; monitor targets require runtime review | Confirm host 3001 is absent or intentional and review direct access and status-page behavior. |
| Grafana · `grafana.kai.coach` | Private monitoring and administration | `grafana:3000`, internal TLS | OptiPlex loopback 3002 → 3000 | Caddy Authelia and Grafana login | Homepage, Prometheus/Loki datasources and Discord alert delivery | Local 3002 bypasses Authelia. Check loopback-only scope, any forwarding, and intended operator and alerting access. |
| n8n UI · `n8n.kai.coach` | Private administration | `n8n:5678`, internal TLS | None published; Tailnet 5678 example commented | Private source gate and n8n app authentication | Workflow state retained | Confirm editor, sign-in and administrative APIs stay private on the shared listener and there is no active 5678 publication. |
| Authelia · `auth.kai.coach` | Private authentication portal | `authelia:9091`, internal TLS | None published | Authelia authentication; portal does not forward-authenticate itself | Forward auth for Homepage, Kuma and Grafana; Redis | Confirm intended portal reachability, redirects, deployed domain policies and effective container network membership. |
| IT Tools · `tools.kai.coach` | Private | `it-tools:80`, internal TLS | Shared proxy network, no host publication | No Caddy forward auth; app authentication unverified | Homepage monitors `http://it-tools:80` | [Retired direct port](#private-application-publications). Verify app permissions independently. |
| Vikunja · `vikunja.kai.coach` | Private | `vikunja:3456`, internal TLS | None published | App authentication; no Caddy forward auth | Homepage status check and app database | Confirm internal DNS, application authentication and no live direct publication. |
| Calibre Web Automated · `books.kai.coach` | Private | `calibre-web-automated:8083`, internal TLS | Shared proxy network, no host publication | App authentication; no Caddy forward auth | Homepage widget connects on the proxy network | [Retired direct port](#private-application-publications). Verify app permissions independently. |
| Shelfmark · `shelf.kai.coach` | Private | `shelfmark:8084`, internal TLS | Shared proxy network, no host publication | App access controls unverified; no Caddy forward auth | Shared books workflow and storage | [Retired direct port](#private-application-publications). Verify app permissions independently. |
| Paperless · `paperless.kai.coach` | Private | `paperless-ngx:8000`, internal TLS | None published | App authentication; no Caddy forward auth | PostgreSQL and Valkey on the app network | Confirm internal DNS, app login and WAN exclusion, including effective host listeners. |

## Owner-reported production implementation and acceptance

The owner implemented NET-02 on December 14–15, 2026 and confirmed trusted-client functional acceptance. The production evidence below is owner-supplied. The independent post-deployment WAN tests were explicitly deferred with the owner's acceptance of the residual risk. Production WAN denial and spoofed forwarding-header resistance remain empirically unverified after deployment. The WAN exposure baseline, pre-deployment peer observations and isolated security tests are recorded separately below.

| Caddy stage | Revision and Caddyfile SHA-256 | Owner-observed outcome |
| --- | --- | --- |
| Original | PR #87 baseline · `4d8c7d3a5507e21a02658028167bd457666c7f1aff675b8aaa821e0b129bf217` | Deployed file matched the baseline. |
| Private source gate | `6d3d5f86bd73f2bcc41b4f7b17f015bf7f4294c6` · `21bd5f0075c7728688db095c9aa0ac68bc6c856d34bbce5ce05891ffbfb8c5d5` | On December 14, Caddy 2.11.9 validated the candidate. The mounted bytes matched, reload succeeded and trusted-client functional checks passed. |
| Wedding-address retirement | `0d3f963111a5b30bd76faf76c36f2d6996cb4acc` · `c00ed27266d755a4e5455a557984c69c920ca0ad77b921782e735f902ac8fba8` | Validation and reload passed. The active configuration contained neither the former hostname nor its wedding-address routes. |

The owner tested HTTPS GET against the former hostname with explicit LAN targeting at `/`, `/api/wedding-address`, `/signin` and `/rest/settings`. All four failed during TLS negotiation with HTTP `000` and zero response bytes. No live POST was issued. The owner retained the wedding frontend files, application container, n8n workflow state and collected submissions.

The owner recreated DDNS using the same local image. Its effective `SUBDOMAINS` was `jellyfin,seerr,immich,mc`, and it reported all four retained A records current at approximately 00:41 UTC on December 15. The owner confirmed deletion of the obsolete Porkbun record. Independent authoritative DNS verification remains open.

The source-gate rollback copy is in `/home/server/net-02-caddy.s92OaklB`. Restoring it reverts the private gate and would restore the original WAN exposure. The independent retirement rollback copy is in `/home/server/net-02-retirement.qPyHNuLe`. It restores the gated, pre-retirement Caddyfile. Reopening the retired route or resuming DDNS management for it requires separate owner approval. [Rollback procedures](../../runbooks/net-02-caddy-ingress.md)

## Owner-reported production exposure

Before remediation, the owner sent HTTPS requests to the WAN address from an external connection with Tailscale stopped, overriding DNS while preserving the hostname for TLS and HTTP. The owner confirmed the deployed Caddyfile checksum matched their local repository copy. These are HTTP responses, including upstream failures, and establish reachability of the named virtual hosts. No unauthorized data access or compromise has been established.

| Intended access | HTTP | Owner-observed virtual hosts |
| --- | --- | --- |
| Public | 200 | Immich |
| Public | 302 | Jellyfin |
| Public | 307 | Seerr |
| Public | 502 | Wedding address form |
| Private | 200 | Vaultwarden, n8n, Authelia, Vikunja, Shelfmark |
| Private | 302 | Paperless, Homepage, Uptime Kuma, Grafana, Books |
| Private | 502 | IT Tools |

### Owner-observed production connection peers

These observations are from the owner's pre-deployment production tests. The last column applies the merged policy to each observed peer independently of the observed HTTP response.

| Probe origin | TCP peer seen by Caddy | Merged source-gate decision |
| --- | --- | --- |
| External cellular client | Original public IPv4 | Deny |
| Desktop over Tailnet | `100.117.228.49` | Admit to the existing private route |
| Desktop on household LAN | `192.168.1.154` | Admit to the existing private route |
| OptiPlex request bound to its LAN address | `192.168.1.100` | Admit to the existing private route |
| Homepage private HTTPS probes | Docker gateway `172.19.0.1` from Homepage origin `172.24.0.2` | Deny before forward auth or upstream access |

## Private HTTPS source policy

The shared `private_ingress` snippet evaluates Caddy's TCP peer with `remote_ip`. Each private host imports it first inside a `route` block. A peer outside the allowlist gets HTTP 403 with body `Private ingress denied` before Authelia or an application can receive the request. Requests admitted by the source gate continue through the existing application authentication. Homepage, Uptime Kuma and Grafana still run Caddy forward auth. Private certificates still use the internal CA, and automatic HTTP-to-HTTPS redirects can precede the HTTPS check. [Caddy IP matchers](https://caddyserver.com/docs/caddyfile/matchers#remote-ip) · [Caddy route ordering](https://caddyserver.com/docs/caddyfile/directives/route)

| Candidate source | Decision |
| --- | --- |
| Household IPv4 `192.168.1.0/24` | Allow when Caddy sees that source. The LAN DHCP allocation uses this subnet. |
| Household IPv6 | Deny by default. The owner reported router IPv6 disabled and supplied no trusted household IPv6 prefix. |
| Tailscale IPv4 `100.64.0.0/10` and IPv6 `fd7a:115c:a1e0::/48` | Allow when Caddy sees that source. These ranges identify address classes. Require independently verified ingress provenance and the existing Tailnet access policy. ISP shared address space can overlap the IPv4 range. |
| Loopback, Docker bridge gateways and peers, other LANs or arbitrary private address blocks | Deny by default. A host request using an allowed LAN or Tailnet source is admitted under the same rule as any other connection. |
| Forwarded HTTP headers | Have no effect on source admission. The configuration uses no trusted forwarding proxy or PROXY protocol listener. |

The gate classifies the final peer after routing. Source-preserving destination NAT keeps a LAN, Tailnet or WAN address visible to Caddy. Source NAT, hairpin routing and a TCP proxy can change it. A bridge address stays denied even for a legitimate client. A non-Tailnet path delivering a peer in an allowed prefix would be admitted, so the owner must verify the WAN and other untrusted ingress paths before accepting the rollout. An IPv6 host listener can proxy to an IPv4-only container and present a bridge IPv4 source. [Household network evidence](phase-2-network-planning.md#net-01-allocation-implementation) · [Tailscale address ranges](https://tailscale.com/docs/concepts/ip-and-dns-addresses) · [Docker port publishing](https://docs.docker.com/engine/network/port-publishing/)

Jellyfin, Immich and Seerr keep their public routes. The n8n editor and any paths on its private host use the source gate. The owner's 502 observations are the pre-change baseline for IT Tools and the former address form.

## Isolated validation results

On December 14, 2026 UTC, the local isolated lab used Caddy `2.11.9`, a private Docker Engine `29.10.2`, a Docker-created dual-stack bridge, disposable network namespaces, synthetic clients and counted synthetic HTTP backends. The candidate Caddyfile passed `caddy adapt --adapter caddyfile` and `caddy validate --adapter caddyfile` with the existing formatting warning. The adapted JSON confirmed the source gate comes first on all 11 private hosts and that the three remaining public routes and private TLS and handlers preserve their behavior. Runtime fixtures mapped upstream names to synthetic listeners, enabled access logs and used synthetic certificates for offline public hostname tests.

| Check | Observed result |
| --- | --- |
| Baseline and private source denial | The previous config reached a synthetic application on all 11 private hosts from the untrusted IPv4 client. The candidate denied all 11 on each of 10 paths. Paths covered IPv4 and IPv6 untrusted DNAT, another RFC1918 network, another IPv6 ULA, IPv4 and IPv6 bridge peers, the host bridge gateway, host loopback through Docker's proxy, IPv6-to-IPv4 through Docker's proxy, and WAN source NAT to the Docker gateway. |
| Header spoofing and handler order | All 110 untrusted requests without spoofed headers and all 110 with spoofed `X-Forwarded-For`, `Forwarded` and `X-Real-IP` returned the same Caddy 403. Backend counters recorded zero auth or application requests during these checks. All 11 private HTTP requests redirected to HTTPS with zero backend hits. |
| Allowed peers and Authelia | All 11 private hosts reached their expected synthetic backend from each of four paths with a trusted peer. Paths were LAN IPv4, Tailscale-range IPv4 and IPv6 via source-preserving DNAT, and a host connection bound to its LAN source. Homepage, Kuma and Grafana passed the synthetic identity header after forward auth. The corresponding 12 signed-out requests stopped at the synthetic auth redirect. |
| Docker peer rewriting | Docker's actual userspace proxy hid the loopback and Tailscale-range IPv6 sources behind the Docker gateway. Caddy denied both. The synthetic WAN SNAT case also showed the gateway peer and denied access. An unchanged Tailscale-range IPv6 peer passed. |
| Public routing and retired endpoint | All three retained public hosts reached their expected backends. The former hostname received 32 GET and synthetic POST probes covering the root, exact submit path, query-string variant, alternate paths and editor or API paths. Port 80 returned automatic 308 redirects. Port 443 closed during TLS, before an HTTP response. There were zero upstream hits. Public requests to the private n8n host still received the source-gate 403. A trusted request reached the synthetic webhook path through private n8n. |
| DDNS candidate | Docker Compose `config --quiet` passed with synthetic environment values. Rendered pre-change and candidate configurations differed only by removal of `address` from `SUBDOMAINS`. No updater process or provider API was used. |
| Rollback | Restored the gated pre-retirement fixture bytes through the same bind mount and verified the former form and fixed webhook handler returned while all 11 private WAN denials remained in force. Reapplying retirement removed the webhook again. Restoring the PR #87 baseline separately reproduced all 15 pre-remediation synthetic responses. |

The managed lab denied the OCI runtime's cgroup creation. Caddy and the bridge client ran in standalone network namespaces attached to the Docker bridge. The lab used explicit DNAT and SNAT rules and the installed `docker-proxy`, so automatic Compose port publication was outside that test. Lab Tailnet-range clients used synthetic IPs. The owner's observations above establish peer behavior for the sampled production IPv4 paths. Other address families, source paths and indirect dependencies remain outside the sampled checks. The [owner runbook](../../runbooks/net-02-caddy-ingress.md) defines the rollout checks.

## Homepage backend monitoring

The owner observed the HTTPS statuses below through Caddy before source-gate promotion. The `302` and `401` responses describe the old request path. The seven deployed `siteMonitor` URLs point to the existing Caddy upstream names and container ports. Checked-in Compose attaches Homepage and all seven services to the external Docker `proxy` network. Homepage and Kuma also share their stack's default network. The listed responses are expected from the upstream endpoint contracts. The owner confirmed functional monitoring acceptance and reported Homepage healthy after restart.

| Homepage tile | Owner-observed old HTTPS status | Candidate direct URL | Expected unauthenticated GET |
| --- | --- | --- | --- |
| Calibre (Books) | 302 | `http://calibre-web-automated:8083/health` | 200 when the web app's library DB probe passes, 503 when degraded. [Calibre Web Automated health handler](https://github.com/crocodilestick/Calibre-Web-Automated/blob/main/cps/web.py) |
| Vaultwarden | 200 | `http://vaultwarden:80/alive` | 200 from the endpoint used by the image healthcheck. [Vaultwarden image healthcheck](https://github.com/dani-garcia/vaultwarden/blob/main/docker/healthcheck.sh) |
| Authelia | 200 | `http://authelia:9091/api/health` | 200 when the HTTP server is accepting requests. [Authelia health configuration](https://www.authelia.com/configuration/miscellaneous/server/#health) |
| Uptime Kuma | 401 | `http://uptime-kuma:3001/api/entry-page` | 200 with entry-page JSON. This checks an application route. Status history and alert delivery require separate checks. [Uptime Kuma internal API](https://github.com/louislam/uptime-kuma/wiki/Internal-API#entry-page-endpoint) |
| Grafana | 401 | `http://grafana:3000/api/health` | 200 with database status `ok` when healthy. [Grafana health API](https://grafana.com/docs/grafana/latest/developer-resources/api-reference/http-api/examples/curl-examples/#check-instance-health) |
| Vikunja | 200 | `http://vikunja:3456/health` | 200 when the health check passes and optional health Basic Auth is unset, as in the recorded Compose settings. [Vikunja health configuration](https://vikunja.io/docs/config-options/#health) |
| Paperless | Added during production reconciliation | `http://paperless-ngx:8000/accounts/login/` | 200 from the login route after the Docker service hostname was allowed. |

### Paperless monitor compatibility

The owner reported HTTP 400 for internal requests using the Docker service hostname and HTTP 200 using the canonical hostname before the change. After adding `PAPERLESS_ALLOWED_HOSTS: "paperless-ngx"` and recreating only the application container, all four HEAD/GET probes returned 200 and the application reported healthy. PostgreSQL and Valkey were not recreated. The backup timer was restored and confirmed active. The scheduled backup immediately before the change exited 0, verified the destination and took 69 seconds. The first scheduled backup after the allowed-host change remains unverified. [Paperless Compose](../../compose/paperless/compose.yaml)

The owner also confirmed the Library rename, Glances v5 and Jellyfin v2 widgets, and the Proxmox tile configuration. The Proxmox widget has a pre-existing functional issue.

Homepage tries HEAD first and can fall back to GET. The seven indicators now measure backend availability over an existing Docker network. Browser-facing links were preserved. Existing widget destinations were retained except for Paperless, whose widget uses the direct backend URL `http://paperless-ngx:8000`. Verify DNS, TLS, the Caddy source gate, Authelia and application sign-in separately from approved LAN and Tailnet clients. [Homepage site monitor documentation](https://gethomepage.dev/configs/services/#site-monitor)

### Isolated monitoring validation

The lab used the official Homepage 2.10.0 standalone application extracted from its public image, synthetic services on a Docker-created bridge, and the merged Caddy source gate. The offline fixtures mapped service names to local listeners, used local certificates for public test names and used a Docker TCP proxy to reproduce the gateway source. The original Homepage config produced six 403 monitor results before any backend request. The candidate returned 200 on all six exact backend paths. Synthetic Authelia and Vikunja rejected HEAD with 405, and Homepage retried each with GET. A Calibre fixture returned 503 through Homepage and recovered to 200. Restoring the previous Homepage file reproduced the six 403s while Caddy remained active.

All 11 private WAN probes through Caddy returned the gate's 403 even with a forwarded LAN address. A trusted request to the Kuma browser route still reached synthetic forward auth and received its 401. All three retained public media routes reached their synthetic backends. The application processes used disposable network namespaces. The owner's exact backend preflight command also passed against the synthetic services. Production image behavior, Docker service-name resolution and UI-managed monitor configuration require owner verification. [Owner monitoring preflight and acceptance](../../runbooks/net-02-caddy-ingress.md#7-preflight-homepage-and-monitoring-dependencies)

### Other monitoring dependencies

The owner used a read-only production SQLite query and found five active Kuma monitors on private Caddy domains. Authelia, Grafana, Vaultwarden (Private), Vikunja (Tasks) and n8n (Automation) target `auth.kai.coach`, `grafana.kai.coach`, `vault.kai.coach`, `vikunja.kai.coach` and `n8n.kai.coach` respectively. Homepage and Kuma already have direct container-based self-checks. The query establishes configured targets. Kuma's effective connection peer and any per-monitor proxy, auth or response assertions still require owner verification. [Proposed Kuma URLs and in-place rollback](../../runbooks/net-02-caddy-ingress.md#10-review-and-migrate-the-five-uptime-kuma-monitors)

Compose attaches Kuma and all five backends to the existing `proxy` network. The first four health paths match those used by Homepage. For n8n, `/healthz/readiness` adds a database and startup check. It returns 200 when ready and 503 when unready on the documented main server, with no application session required. The owner accepted the monitoring function after migration. [n8n Compose](../../compose/n8n/compose.yaml) · [n8n health documentation](https://docs.n8n.io/deploy/host-n8n/keep-n8n-running/monitor-n8n/)

The runbook's exact GET probe script returned 200 for all five synthetic endpoints from the isolated bridge client. The n8n fixture returned 503 when unready and 200 after recovery. This exercised the probe commands and synthetic endpoints. The synthetic results are distinct from the owner's production acceptance.

The owner migrated these five existing monitors in place and confirmed functional monitoring acceptance. The deployed URLs are the five listed in the [runbook table](../../runbooks/net-02-caddy-ingress.md#10-review-and-migrate-the-five-uptime-kuma-monitors). Those monitors now report backend availability. Keep separate end-to-end tests from an approved LAN or Tailnet client using the private DNS names, the trusted Caddy CA and the expected sign-in behavior. The owner's LAN-bound OptiPlex test also provides an existing source for periodic ingress checks if the owner separately approves using an existing runner there. Periodic unauthenticated probes can cover DNS, TLS, Caddy and the expected challenge or response. A trusted browser session still verifies authenticated application behavior. [Owner end-to-end coverage options](../../runbooks/net-02-caddy-ingress.md#11-retain-end-to-end-private-https-coverage)

The checked-in Prometheus scrapes target node exporter, cAdvisor and Pi-hole LXC directly. The reviewed targets contain no private Caddy HTTPS names. An owner-run read-only query of Grafana alert definitions found zero direct references to the eleven private HTTPS hostnames. Indirect data-source dependencies, deployed overrides and external or host-run monitors remain outside that query. [Prometheus configuration](../../compose/monitoring/prometheus.yml) · [Homepage configuration](../../configs/homepage/services.yaml)

## Direct and administrative paths

| Service and domain | Intended access | Configured proxy route | Direct host binding or destination | Authentication or boundary | Machine dependencies | Alternative path and runtime check |
| --- | --- | --- | --- | --- | --- | --- |
| Sonarr, Radarr, Prowlarr, Bazarr · no Caddy names | Private tools | None | Tailnet bind 8989, 7878, 9696, 6767 respectively | App login/API and Tailnet policy require verification | Homepage calls each port; media, indexer, download and subtitle integrations | These paths have no Caddy auth. Verify required machine and user clients and effective restrictions on each port. |
| qBittorrent via Gluetun · no Caddy name | Private administration | None | Tailnet bind 8080 through Gluetun | qBittorrent Web UI auth; VPN network namespace | Homepage and download integrations share the Gluetun path | Confirm Web UI authentication and effective listening scope. Inventory lists 6881 TCP/UDP, which the checked-in Compose does not publish. Keep VPN-side peer access distinct from host publication. |
| Speedtest Tracker · no Caddy name | Private tool, confirm | None | Tailnet bind 8082 → 80 | App access settings unverified | Homepage widget | Confirm intended clients, effective auth and absence of other listeners. |
| Glances · no Caddy name | Private monitoring | None | Host network with Tailnet bind flag; Homepage targets 61208 | App auth unverified | Homepage metrics widgets | Autodiscovery disabled. Owner verified TCP 61208 and widgets. Verify source restrictions. |
| Prometheus, cAdvisor, Loki, Alloy · no Caddy names | Administrative or machine-only | None | Loopback 9090, 8081 → 8080, 3100, 12345 respectively | Loopback publication; app auth unverified | Prometheus scrapes cAdvisor over Docker networking, Grafana queries Prometheus/Loki, Alloy feeds Loki | Confirm effective loopback scope, container network access and any tunnels or alternate forwarding. |
| Node exporter · no Caddy name | Machine-only metrics | None | OptiPlex Docker host gateway `172.17.0.1:9100`. Separate Pi-hole scrape at `192.168.1.53:9100`. | OptiPlex listen-address restriction | Prometheus and backup status textfiles | Owner reported healthy scrapes and Desktop TCP 9100 blocked on OptiPlex LAN and Tailnet addresses. |
| Minecraft · `mc.kai.coach` | On-demand public, currently idle | None | Reserved guest `192.168.1.251:25565`; router rule disabled per owner | Router forwarding state; game access settings unverified | DDNS and reserved guest address retained | External reachability remains untested. Verify disabled state externally and use the [reactivation runbook](../../runbooks/minecraft-reactivation.md) for future hosting. |
| SSH, P360 Proxmox, router and Pi-hole consoles | Administrative | None shown | SSH TCP 22; P360 TCP 8006; router and Pi-hole web endpoints from the [network plan](phase-2-network-planning.md) and Homepage | Host auth, console access and Tailnet enforcement need owner review | Owner management and recovery, Pi-hole Homepage widgets | Desktop access to OptiPlex SSH and P360 8006 passed. Existing codex-lab SSH worked and LAN TCP 22/ICMP failed. Confirm enforcement before treating the latter as a policy guarantee. |
| Desktop SMB and Pi-hole DNS · LAN infrastructure | Machine and trusted clients | None | Desktop TCP 445; resolver TCP/UDP 53 | SMB access and resolver reachability are separate from Caddy | OptiPlex/Proxmox backups and LAN/Tailnet DNS clients | Owner verified both OptiPlex CIFS mounts and TCP 445 to desktop, and each Pi-hole independently answered public DNS. Verify effective SMB access by source and DNS client behavior separately. |

[Homepage dependencies](../../configs/homepage/services.yaml) · [Prometheus scrape targets](../../compose/monitoring/prometheus.yml) · [Port inventory](../../inventory/ports.md) · [Domain inventory](../../inventory/domains.md)

## Residual risks and closure

- The owner accepted the deferral of independent WAN denial and forwarding-header tests. Preserve the isolated security results and the earlier production IPv4 peer observations as distinct evidence. NET-04 subsequently verified wired Desktop hairpin responses for three public media names and observed the router WAN address as a source during the Jellyfin capture. Effective production IPv6 and other unsampled paths remain unverified. [NET-04 observations](net-04-router-review.md#provider-rules-and-hairpin-nat)
- Independent authoritative verification of the retired DNS name and the first scheduled Paperless backup after the allowed-host change remain open.
- Further direct host-port review covers the remaining publications and any Caddy or Authelia bypass they permit. Tailnet policy and consumer access are tracked under NET-03. Router forwarding, Wi-Fi and mapping review belong to NET-04. Indirect monitoring dependencies remain unverified.
- Production implementation and owner-reported trusted-client and monitoring acceptance are complete. NET-02 is accepted with documented residual risks upon owner approval and merge of PR #90. [Findings](findings-register.md) · [Change control](../change-control.md)

## OptiPlex Tailscale SNAT incident

On December 17, 2026 the owner observed private HTTPS failures from the Windows desktop. Homepage returned HTTP 403 with `Private ingress denied` over Tailscale and the expected HTTP 302 Authelia redirect over LAN. Public Jellyfin, Immich and Seerr continued working.

**Owner-reported cause.** On Tailscale 1.106.6, simultaneous captures at `tailscale0` and inside Caddy's network namespace matched the TCP source port and sequence number of the same connection. At ingress the desktop source was `100.117.228.49` and the destination was `100.77.136.106:443`. Inside the namespace the source was the Docker gateway `172.19.0.1` and the destination was `172.19.0.3:443`. Docker DNAT forwarded HTTPS to the container. The Tailscale `ts-forward` chain marked traffic entering on `tailscale0` with `0x40000/0xff0000`, and `ts-postrouting` masqueraded packets matching that mark. LAN traffic retained its source. The checked-in Caddy policy tests the immediate peer with `remote_ip`. Rejecting the gateway was the intended result. [Caddyfile](../../compose/caddy/Caddyfile)

**Owner remediation and verification.** On the OptiPlex alone the owner ran `sudo tailscale set --snat-subnet-routes=false`. Effective preferences showed `AdvertiseRoutes: null`, `NoSNAT: true` and `NetfilterMode: 2`. Inspection with `sudo iptables -t nat -S ts-postrouting` showed an empty chain. The host preference resolved the regression with the existing Caddy allowlist and Tailnet policy.

All six owner-reported checks passed: (1) Homepage and Authelia, (2) Vaultwarden and Grafana, (3) Jellyfin, Immich and Seerr, (4) OptiPlex SSH over Tailscale, (5) OptiPlex LAN SSH and (6) Proxmox and Pi-hole access.

Post-change packet capture, comprehensive negative-access testing, independent off-Tailnet WAN denial testing and persistence across reboot or Tailscale upgrade remain unverified. Rollback is documented and unexercised. [Owner troubleshooting and rollback](../../runbooks/net-02-caddy-ingress.md#troubleshooting-a-tailnet-only-private-ingress-denial)

## PR 97 direct port hardening

[PR #97](https://github.com/IanHicks4/homelab/pull/97) merged December 19, 2026. The merged Compose binds OptiPlex Node Exporter to the Docker host gateway at `172.17.0.1:9100` and removes Homepage's host port publication. Caddy and internal monitoring can still use `homepage:3000` over Docker networking. The Tailnet policy removes the direct Homepage grant, adds TCP 3000 denials and restores MuniGolf TCP and UDP regression coverage.

The owner reported a healthy Prometheus scrape, zero textfile collector errors, collection of all four backup metric files and a healthy Pi-hole exporter. Desktop TCP 9100 connections to the OptiPlex LAN and Tailnet addresses failed as intended. The owner also reported successful Homepage HTTPS, Authelia, widget and internal Uptime Kuma checks, and a successful live Tailnet policy save.

PR #97 recorded preexisting Homepage allowed-host entries `home.kai.coach`, `homepage:3000` and `jellyfin:8096`. The reason for the expanded list remains unknown. The recorded Glances health check is an operational workaround that probes Caddy and cannot establish Glances endpoint health.

Outstanding work includes backup freshness schedule verification, independent off-Tailnet WAN reachability, remaining firewall allowances and other direct publications. See the subsequent [OptiPlex INPUT changes and deferred checks](optiplex-ufw-input.md). The owner checks above cover the tested paths.

## UDP discovery

On 2026-12-20 the owner matched socket PIDs to the Glances and Jellyfin containers. Avahi was inactive. A three-minute filtered LAN capture recorded no matching packets. Client dependence on discovery remains unknown.

- Glances 5.0.0 owned all observed UDP 5353 sockets. After the owner added `--disable-autodiscover` and recreated Glances, no UDP 5353 listener remained. TCP 61208 stayed bound to the Tailnet IPv4 address. The owner verified `/status` returned OK, `/api/5/cpu` and `/api/5/processlist` returned HTTP 200, Homepage displayed live metrics and Kuma monitors were green. The container health check still probes Caddy.
- Jellyfin retained its wildcard IPv4 UDP 7359 listener and existing [LAN allowance](optiplex-ufw-input.md). Apple TV playback confirms TCP use only. No firewall or Tailnet policy change was required.

To roll back, remove only the discovery flag from the Glances options, validate Compose and recreate only Glances with the same image. Repeat the listener, API, widget and monitor checks. UDP 5353 may return.

## Private application publications

On December 20, 2026 the owner removed host mappings for Calibre (8083), Shelfmark (8084) and IT Tools (8085). Before the change, Caddy could not resolve IT Tools and Mint received HTTP 502. Joining IT Tools to the external proxy network restored backend resolution and HTTP 200. Homepage opens the HTTPS hostname and checks the backend over Docker. Its backend monitor does not test TLS or Caddy.

After recreation the owner observed no matching Docker publications, host TCP listeners or IPv4 Docker DNAT rules. Mint received connection refused on all three ports and HTTPS 302 for Books, 200 for Shelfmark and 200 for Tools. The owner confirmed interactive use and Homepage checks. Send-to-Kindle testing was deferred. No new WAN or app authentication claim follows from these checks.

These results precede [Tailnet policy promotion](net-03-findings.md#private-application-policy). For rollback with owner approval, restore only the affected mappings from the pre-retirement backups, retain the IT Tools proxy network and recreate only affected services using the same images. Recheck HTTPS, direct access and Homepage. Restore the prior policy separately if needed.
