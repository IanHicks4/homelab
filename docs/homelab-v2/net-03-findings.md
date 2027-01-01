# NET-03 production acceptance and findings

The owner deployed the least-privilege Tailnet policy and formally accepted NET-03 with residual risks on December 15, 2026. All production observations, validation results and private artifact checksums below come from the owner. Acceptance closes dedicated NET-03 testing. Scheduled operational follow-ups continue. [Access matrix](net-03-access-matrix.md) · [Owner runbook](../../runbooks/net-03-tailnet-policy.md)

On January 1, 2027 the owner reported promoting the [controller extension](net-03-access-matrix.md#controller-extension-to-grant-1). [VM 170 evidence](phase-3-automation.md#controller-network-security) distinguishes native Mint access from the routed path blocked by the guest firewall. December acceptance does not cover controller commissioning.

## Production implementation and acceptance

[PR #91](https://github.com/IanHicks4/homelab/pull/91) established the reviewed policy. [PR #92](https://github.com/IanHicks4/homelab/pull/92) reconciled the Homepage Proxmox API and router HTTPS dependencies. The reviewed candidate was commit `04024f29805c3feebf9e1f3d8c913679643d7cbf`, merged at `1a978624c507b0a104d85f86c84c477505257ce4`.

The owner retained the reviewed grants, SSH rule and assertions and appended the original identity-specific SSH assertion privately. The promotion copy parsed successfully. Tailscale accepted Save without errors, validating the policy and its assertions and replacing the unrestricted grant. The runtime checks below cover the paths the owner exercised.

| Artifact | Contents and custody | SHA-256 |
| --- | --- | --- |
| [December 15 reviewed repository candidate](https://github.com/IanHicks4/homelab/blob/04024f29805c3feebf9e1f3d8c913679643d7cbf/configs/tailscale/net-03-policy.json) | 14 grants, 23 network test objects with 275 assertion destinations, one SSH rule and two SSH test objects | `03cb5921eda6500a4a127c98a29acb676b0c04bac1b5bcc9351b7a23689451bc` |
| Owner's production promotion copy | 14 grants, 23 network test objects with 275 assertion destinations, one SSH rule and three SSH test objects. Held privately. | `493c438124237e02d52f6d2adfb72555153860ef5fdcfaabe7a5faf0eebe7bee` |
| Verified pre-NET-03 rollback policy | `tailnet-policy.verified.hujson` in protected owner-controlled workstation storage | `a6f62672963881d668284b8b52f2db13f7359e9141c69d2ab72f153e50f140de` |

The first rollback capture contained PowerShell commands. The owner superseded it, verified the corrected policy contents and recorded the checksum above. **Only the verified file is valid for rollback of the December 15 rollout.** Disregard the earlier file and checksum. Restoring the verified policy would temporarily restore unrestricted Tailnet access. Keep both private policies and raw evidence outside Git.

### Owner-reported runtime results

All **54 of 54 automated checks passed**. The owner also reported authentication, recovery, application and monitoring observations below.

| Automated group | Passed |
| --- | ---: |
| Desktop administrative connectivity | 6/6 |
| Mint administrative connectivity | 6/6 |
| codex-lab restrictions | 7/7 |
| Homepage machine-to-machine connectivity | 15/15 |
| Post-deployment DNS queries | 12/12 |
| Mint remote subnet connectivity | 8/8 |

- **Authentication and recovery.** LAN SSH authentication passed on OptiPlex, P360 and Raspberry Pi, as did local Proxmox management authentication. The owner reached Tailscale administration independently from iPhone over cellular with Tailscale disconnected. After deployment, Desktop opened a fresh SSH session to codex-lab and Mint authenticated using Tailscale SSH. The owner confirmed Tailscale SSH is enabled on codex-lab. Existing keys, credentials and authentication settings sufficed.
- **codex-lab restrictions.** Direct Tailnet TCP connections to OptiPlex SSH and HTTPS, P360 SSH and web management, Raspberry Pi SSH and OptiPlex IPv6 SSH were blocked. Primary Pi-hole TCP DNS remained accessible.
- **Homepage and monitoring.** Homepage reached P360 TCP 8006, both Pi-hole interfaces, Glances, Sonarr, Radarr, Bazarr, Prowlarr, qBittorrent, Speedtest Tracker, IT Tools, Jellyfin, Immich and Seerr over TCP. OptiPlex-to-P360 SSH was blocked. Prometheus reported cAdvisor, OptiPlex node exporter and secondary Pi-hole node exporter up. Authenticated widget functionality remains outside the TCP evidence.
- **DNS.** Both configured resolvers returned consistent private and public answers matching baseline with default transport and explicit TCP. Default transport leaves UDP-only connectivity unconfirmed. Desktop reached the secondary resolver over the physical LAN. Mint separately reached its TCP DNS port remotely.
- **iPhone applications.** Over cellular with Tailscale enabled, the owner reached Homepage and linked applications, private HTTPS services, Proxmox web management and both Pi-hole consoles. The router bookmark followed its HTTP-to-HTTPS redirect. Both direct and proxied Jellyfin worked. The owner explicitly deferred the pre-deployment application baseline.
- **Remote subnet.** Mint was physically remote. Its route for `192.168.1.0/24` used `tailscale0`. Representative lookups selected table 52 with Mint's Tailnet source address. The eight successes covered OptiPlex, P360 and Raspberry Pi LAN SSH, Proxmox web management, secondary Pi-hole web administration and TCP DNS, router HTTPS and desktop SMB. The owner reconfirmed both P360 and Raspberry Pi route approvals.

### Accepted residual risks and operational follow-ups

| Area | Owner-accepted limitation and disposition |
| --- | --- |
| Restricted clients | Authoritative assertions covered iPhone direct and routed SSH denials. The owner did not exercise those SSH denials at runtime. Apple TV and osint-lab were offline, so their restrictions have assertion coverage only. |
| Routing resilience | Controlled subnet-router failover remains untested. Observe Desktop remote subnet access during normal use. Mint supplied the remote routing evidence. |
| Backups and relay | A fresh backup baseline and post-deployment scheduled backup results remain unverified. Verify the next normal backup cycle. The [December 25 relay check](phase-3-network-validation.md#relay-dependency-check) found both aliases unavailable. Follow-up NET-03a remains open. [Lab procedure](../codex-workflow.md#isolated-backup-lab-execution) |
| codex-lab recovery | The Proxmox console is accessible, but independent local guest authentication is unavailable. The owner retains authenticated hypervisor access and control-plane rollback. Carry the guest login limitation forward in recovery planning. |
| Exposure | Tailnet restrictions leave physical LAN connectivity outside their scope. Direct application ports can bypass reverse-proxy and authentication controls. A shared HTTPS grant covers multiple virtual hosts. NET-03 did not include independent off-Tailnet public service acceptance. |
| Application exceptions | The Proxmox widget and IT Tools proxy issues were baseline exceptions. The owner later fixed IT Tools. The owner observed no new TCP connectivity regression. [NET-02 record](net-02-ingress-matrix.md#owner-reported-production-implementation-and-acceptance) |

## Owner-reported baseline

These observations describe the state before the December 15 policy change.

- The previous policy granted every source access to every destination and port. It had the default Tailscale SSH self-access rule in check mode and an associated assertion. There were no active tag owners, posture checks or general network assertions.
- The OptiPlex peer inventory supplied the candidate's paired Tailnet addresses. OptiPlex, P360 and Pi respectively use `tag:prod-server`, `tag:hypervisor` and `tag:infra-dns`. Desktop and iPhone names are normalized. Reconfirm each address, device owner and tag before future changes, including the two registered devices outside the grants.
- P360 and Raspberry Pi both advertise the approved IPv4 route `192.168.1.0/24` and use subnet SNAT. Both have IPv4 and IPv6 forwarding enabled, decline other advertised routes and lack exit-node authorization. P360 was observed as primary from the OptiPlex. The candidate grants access to specific destinations through existing routes. It adds no route approvals, router pinning or exit-node access. [Tailscale route injection](https://tailscale.com/docs/reference/route-injection)
- The OptiPlex reported MagicDNS, split DNS for `ts.net`, acceptance of Tailnet DNS and global resolvers `100.111.36.105` and `192.168.1.53`. Test each resolver independently on TCP and UDP. The order in the DNS configuration does not establish actual client selection or failover. [Tailscale DNS](https://tailscale.com/docs/reference/dns-in-tailscale)
- The Desktop's Ethernet path from `192.168.1.154` reached OptiPlex SSH at `192.168.1.100`, P360 SSH and 8006 at `192.168.1.101`, and Pi SSH at `192.168.1.56`. The owner subsequently confirmed LAN authentication as recorded above.
- The owner reported OptiPlex all-interface TCP 22, 80, 443, 8096 and 9100, the Tailnet IPv4 direct publications reviewed in the matrix, and loopback TCP 12345, 8081, 9090, 3002 and 3100. The candidate adds no permissions for discovery UDP, transport listeners, loopback applications or direct exporter access.
- The baseline included broad LAN and tailscale0 allowances. The owner later narrowed [LAN and Docker host INPUT](optiplex-ufw-input.md). Observed Tailscale input acceptance precedes UFW input, and matching Docker publications are accepted before UFW forwarding. No custom DOCKER-USER filtering was observed. The baseline IPv6 FORWARD policy was ACCEPT. The [December 20 change](optiplex-ufw-input.md#output-and-forwarding) left both families at DROP. These controls do not establish a least-privilege Tailnet boundary. A physical LAN path can still reach services that the candidate denies through Tailscale.

## Owner-reported dependency checks

The owner collected these observations on December 15, 2026 at 17:57 UTC under the previous unrestricted policy. They informed PR #92.

- The deployed Homepage Proxmox endpoint is `https://100.91.173.7:8006`. OptiPlex routes the destination through `tailscale0`, and Homepage established TCP connectivity. Authenticated widget behavior remains a separate check.
- Router HTTP at `192.168.1.1` returned HTTP 301 to `https://192.168.1.1/`. The owner confirmed the bookmark worked on iPhone over cellular with Tailscale enabled.
- OptiPlex used its physical LAN interface for the secondary Pi-hole and desktop SMB destinations. Both expected SMB mounts were present, and all three Prometheus targets reported up.
- OptiPlex's own Tailnet address used a local host route. Existing Homepage widget connectivity checks passed.

## Machine dependencies

| Flow | Deployed access and evidence limits |
| --- | --- |
| OptiPlex Homepage to primary Pi-hole | Grant 12 follows the configured Tailnet IPv4 TCP 80 target. The owner confirmed TCP connectivity from Homepage. Grant 7 covers configured primary DNS for OptiPlex and P360 where the Tailnet IP is used. Pi-hole recursion uses each instance's local Unbound. |
| Homepage and Prometheus to secondary Pi-hole | Configured targets are `192.168.1.53:80` and `192.168.1.53:9100`. The secondary DNS endpoint also serves infrastructure on the physical LAN. The owner observed that this destination uses OptiPlex's physical LAN. After deployment, Homepage retained TCP connectivity and the scrape target stayed up. [Overlapping LAN routes](https://tailscale.com/docs/reference/troubleshooting/network-configuration/lan-traffic-overlapping-subnets) |
| Homepage to Proxmox widget API | The browser link uses `https://p360:8006`. The deployed widget value comes from `HOMEPAGE_VAR_PROXMOX_URL`. Grant 14 follows the owner-confirmed widget path to `p360-v4` on TCP 8006. Homepage retained TCP connectivity. The existing widget issue remains a baseline exception. |
| OptiPlex self-addressed widgets and monitors | Homepage targets its own host's Tailnet IPv4 address for Glances, Sonarr, Radarr, qBittorrent, Speedtest Tracker, Bazarr and Prowlarr. The owner confirmed the local host route and passing widget connectivity checks. The policy has no OptiPlex-to-self grant. |
| Private upstreams, public-name monitors and local telemetry | The Caddy upstreams, Authelia, migrated Kuma and Homepage backend checks, node exporter via host gateway, cAdvisor, Prometheus, Grafana, Loki and Alloy use existing container, host or loopback paths. Jellyfin, Immich and Seerr widgets use HTTPS names that may resolve to different addresses inside the container. Check effective DNS and path for those names. Escalate any flow that actually needs additional Tailnet access. |
| Local SMB backup, Proxmox protection, monitoring and external traffic | Preserve OptiPlex/P360 access to desktop SMB on `192.168.1.154:445`, scheduled guest and DNS backups, local telemetry and outbound offsite, notification and DDNS paths. They have no new Tailnet grants. The two mounts observed before deployment establish mount presence only. Verify the next scheduled backup cycle. |
| codex-lab relay and owner artifact transfer | At Phase 2 acceptance the relay was believed independent of Tailscale. Its transport was uninspected. On December 25 the owner confirmed both aliases use P360’s Tailnet address. The original acceptance stands. [NET-03a](findings-register.md) tracks recovery separately from owner-mediated artifact transfer. [Isolated lab procedure](../codex-workflow.md#isolated-backup-lab-execution) · [Artifact transfer](../codex-workflow.md#owner-mediated-workstation-artifact-transfer) |

[Homepage config](../../configs/homepage/services.yaml) · [Homepage Compose](../../compose/homepage-stack/compose.yaml) · [Prometheus targets](../../compose/monitoring/prometheus.yml) · [Caddyfile](../../compose/caddy/Caddyfile) · [Backup production evidence](backup-production-validation.md) · [Historical access audit](../../homelab-audits/tailscale-access-requirements/tailscale-access-requirements.md)

## SSH and remaining exposure

- The candidate retains the documented default Tailscale SSH check rule for a member's own devices, with root and non-root eligibility. Tailscale SSH also requires a network grant to TCP 22 and a destination that has enabled Tailscale SSH. Tagged hosts fall outside the self rule. Desktop and Mint's network grants support conventional OpenSSH, subject to host authentication. If Tailscale SSH intercepts port 22 on a tagged host, the retained SSH rule will deny login there. Mint authenticated to codex-lab using Tailscale SSH under the deployed policy. [Tailscale SSH](https://tailscale.com/docs/features/tailscale-ssh) · [Grant and SSH interaction](https://tailscale.com/docs/features/access-control/grants/grants-explained#tailscale-ssh-rules)
- The repository SSH tests cover denial on tagged infrastructure. Network assertions cover TCP 22 reachability. The owner retained the original identity-specific self-access assertion in the private promotion copy.
- On December 17 the owner disabled subnet-route SNAT on the OptiPlex, which advertises no routes, to restore private HTTPS through Docker. NET-03 grants and the P360 and Raspberry Pi subnet routers' SNAT settings were preserved. [NET-02 incident and validation](net-02-ingress-matrix.md#optiplex-tailscale-snat-incident)

- Desktop and Mint retain intentionally broad access to the routed IPv4 LAN. Caddy HTTPS shares public and private virtual hosts, and Tailnet port grants cannot distinguish hostnames. Direct web publications can bypass Caddy or Authelia. Validate application authentication, the internal CA on clients, private names that resolve to LAN and the actual Caddy peer address on direct and SNAT paths. Docker or IPv6 proxying can present a different peer than expected.
- The initial rollout retained Caddy HTTP and HTTPS, both Pi-hole management ports, and direct books ports 8083/8084 for the three approved human clients. The owner subsequently retired the direct books publications. The iPhone router bookmark grant covers TCP 80 and 443 to `192.168.1.1` for the observed same-address redirect. The owner confirmed this flow over cellular after promotion.
- Broader client DNS selection, route overlap and IPv6 listener behavior remain outside the sampled production checks.

## MuniGolf connectivity

On December 18, 2026, the owner used FlightHook on Mint to relay Garmin golf launch monitor data to MuniGolf on the Windows desktop. FlightHook received Garmin shot data, Mint could ping the desktop over Tailscale, and MuniGolf listened on `0.0.0.0:9210`. TCP 9210 attempts across the Tailnet timed out.

The owner confirmed adding a grant from `mint-v4` (`100.116.182.99`) to `desktop-v4` (`100.117.228.49`) for `tcp:9210` and reported that it resolved the issue. The grant gives the relay one destination and one TCP port over Tailnet IPv4. Mint's full household LAN grant covers a separate destination path. The repository adds positive and negative policy assertions for review. Windows Firewall changes and separate post-change application test details were not supplied. [Access matrix](net-03-access-matrix.md)

### December 18 repository candidate

The repository artifact that reconciles the owner-confirmed MuniGolf grant is recorded at commit `7073c5445f843a38e6a763d92be5228f31b5e214`. Its SHA-256 is `2935cef32467fdce753d2890919367c21cfa334d3d3ee02b86784b676f0aea3a`. The file contains 15 grants, 27 network test objects with 281 assertion destinations, one SSH rule and two SSH test objects. These are local file measurements and counts. Authoritative evaluation of these exact candidate bytes was not documented. [December 18 policy artifact](https://github.com/IanHicks4/homelab/blob/7073c5445f843a38e6a763d92be5228f31b5e214/configs/tailscale/net-03-policy.json)

### PR 97 policy reconciliation

The merged policy removes Homepage TCP 3000 from the OptiPlex application grant and includes TCP 3000 denials and MuniGolf regression tests. The MuniGolf grant remains Mint IPv4 to Desktop IPv4 on TCP 9210. The owner reported a successful live policy save. The checked-in artifact at merge commit `760e50576b1bbf75f03a256bdc937821b09b1f47` has SHA-256 `f543a4a2c981494f8d2984b186f5c74f003d9b854a5f8cf64b17a5fb6a28bfb9`, 15 grants, 23 network test objects with 281 assertion destinations, one SSH rule and three SSH test objects. The checksum and counts describe the repository file. [PR #97 production checks](net-02-ingress-matrix.md#pr-97-direct-port-hardening)

## Private application policy

The [host publication changes](net-02-ingress-matrix.md#private-application-publications) are deployed. The separate repository candidate removes TCP 8083, 8084 and 8085 from the OptiPlex IPv4 application grant. Desktop, Mint and iPhone each move three TCP assertions from accept to deny. All other grants, SSH rules and SSH tests are unchanged. The candidate has 15 grants and 281 destinations in 23 network tests. Repository SHA-256 `52505f2ddb8aabd1e33d5722e5249a44285bfedd143810636afa2c3eb36e5d86`.

The owner reported successful policy validation before merging PR #102. A separate live save and post-save checks were not explicitly confirmed. Preserve the private SSH assertion and follow the [promotion and rollback procedure](../../runbooks/net-03-tailnet-policy.md). Refused connections before promotion do not establish policy enforcement.

## NET-03a relay candidate

[Grant 16](net-03-access-matrix.md#relay-exception-under-review) proposes
a dedicated first hop for the [restricted listener](../../runbooks/lab-relay.md).
The December 2026 acceptance record and grants 1–15 remain unchanged.
The existing backup aliases still select TCP 22 and cannot use this
candidate without a separately approved migration. NET-03a remains open
until both guest identities, management and cross-lab denials, and
recovery are verified. No live policy change or restored access is claimed.
