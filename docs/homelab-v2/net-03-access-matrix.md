# NET-03 approved access matrix

The owner deployed and accepted grants 1–14 on December 15, 2026 and added grant 15 on December 18. The private promotion copy retained the grants, SSH rule and assertions from the [December 15 reviewed repository candidate](https://github.com/IanHicks4/homelab/blob/04024f29805c3feebf9e1f3d8c913679643d7cbf/configs/tailscale/net-03-policy.json). The owner appended the original identity-specific SSH assertion privately. Rows retain the historical grant numbers for reference, with unmatched traffic denied by default. The last column describes policy assertions. The production record identifies which paths the owner exercised. [Current repository policy](../../configs/tailscale/net-03-policy.json) · [Production acceptance and runtime evidence](net-03-findings.md#production-implementation-and-acceptance) · [Owner runbook](../../runbooks/net-03-tailnet-policy.md)

## Granted paths

| Grant | Source | Tailnet destination or routed LAN destination | Permission and purpose | Persistent network assertions |
| --- | --- | --- | --- | --- |
| 1 | Desktop, Mint | `tag:prod-server`, `tag:hypervisor`, `tag:infra-dns`, codex-lab, `tag:automation-controller` | TCP 22 for administration | Both source and destination families for each device. iPhone, codex-lab, Apple TV and osint-lab denial samples. |
| 2 | Desktop, Mint | Routed `192.168.1.0/24` | Owner-approved full subnet administration using `ip: ["*"]`. Includes LAN management, router bookmark and secondary Pi-hole DNS. | Both devices to infrastructure LAN SSH, Proxmox, Caddy, Jellyfin, secondary Pi-hole web and TCP/UDP DNS, router HTTP and desktop SMB. |
| 3 | Desktop, Mint, iPhone | `tag:prod-server` | TCP 80 and 443 for Caddy HTTP and HTTPS, and TCP 8096 for direct Jellyfin | Both address families for each client. codex-lab, Apple TV and osint-lab denied on all three ports. |
| 4 | Desktop, Mint, iPhone | OptiPlex Tailnet IPv4 | TCP 6767 Bazarr, 7878 Radarr, 8080 qBittorrent, 8082 Speedtest Tracker, 8989 Sonarr, 9696 Prowlarr and 61208 Glances | Seven ports remain in the [candidate](net-03-findings.md#private-application-policy). The owner reported successful policy validation for the TCP 8083–8085 denials. Post-save runtime enforcement remains unverified. TCP 3000 denials and other regression samples are recorded in the current policy. |
| 5 | Desktop, Mint, iPhone | `tag:hypervisor` | TCP 8006 for Proxmox web and API on the node | Both families for each client. codex-lab, Apple TV and osint-lab denied. |
| 6 | Desktop, Mint, iPhone | Pi Tailnet IPv4 `100.111.36.105` | TCP 80 and 443 for the primary Pi-hole UI | Both ports allowed for all three clients. The OptiPlex widget has its own TCP 80 grant. |
| 7 | Desktop, Mint, iPhone, codex-lab, `tag:prod-server`, `tag:hypervisor` | Pi Tailnet IPv4 `100.111.36.105` | TCP and UDP 53 to the configured primary resolver | Both protocols independently asserted for every listed source. Apple TV and osint-lab denied on both. |
| 8 | iPhone, codex-lab | Routed secondary resolver `192.168.1.53` | TCP and UDP 53 to the configured secondary resolver | Both protocols independently asserted. codex-lab denied secondary web and exporter access. |
| 9 | iPhone | Routed OptiPlex `192.168.1.100` | TCP 80 and 443 for Caddy on the LAN address, and TCP 8096 for direct Jellyfin | All three ports allowed. TCP 22 and 9100 denied. |
| 10 | iPhone | Routed P360 `192.168.1.101` | TCP 8006 when the Proxmox name resolves to LAN | TCP 8006 allowed and TCP 22 denied. |
| 11 | iPhone | Routed secondary Pi-hole `192.168.1.53` | TCP 80 and 443 for the secondary Pi-hole UI | Both ports allowed. TCP 22 and 9100 denied. |
| 12 | `tag:prod-server` | Pi Tailnet IPv4 `100.111.36.105` | TCP 80 for the OptiPlex Homepage widget | TCP 80 allowed and TCP 443 denied. |
| 13 | iPhone | Routed router `192.168.1.1` | TCP 80 for the Homepage router bookmark and TCP 443 for its same-address HTTPS redirect | Both TCP ports allowed. TCP 22 and UDP 443 denied. |
| 14 | `tag:prod-server` | P360 Tailnet IPv4 `100.91.173.7` (`p360-v4`) | TCP 8006 for the Homepage Proxmox widget API | TCP 8006 allowed on the observed IPv4 path. SSH, UDP 8006 and alternate P360 web addresses denied. |
| 15 | Mint Tailnet IPv4 | Desktop Tailnet IPv4 | TCP 9210 for FlightHook to relay Garmin data to MuniGolf | Mint TCP allowed. Adjacent port, IPv6 destination, UDP, iPhone and codex-lab denial samples. |

The IPv4-only publications and IPv4 subnet use IPv4 packet sources. Dual-stack direct grants use both observed source addresses and the infrastructure tags or both codex-lab destination addresses. codex-lab's IPv6 identity appears in the inbound SSH grant and denial assertions. Both configured resolver addresses are IPv4. The Pi reaches its own DNS locally and the infrastructure nodes use the physical LAN for the secondary resolver, as observed for the OptiPlex in the owner baseline. Apple TV and osint-lab have no grant in either direction. A host alias declaration alone confers no access. Tailscale permits ping to a destination covered by a network grant. The new OptiPlex-to-P360 grant adds this implicit ping reachability on the same IPv4 path. The iPhone router grant already permitted ping through its TCP 80 rule. [Grant and ping behavior](https://tailscale.com/docs/features/access-control/grants/grants-explained#network-access-from-multiple-grants) · [Grants syntax](https://tailscale.com/docs/reference/syntax/grants) · [Selectors](https://tailscale.com/docs/reference/targets-and-selectors) · [Policy syntax and tests](https://tailscale.com/docs/reference/syntax/policy-file)

## Controller extension to grant 1

The owner reported promotion of PR #142 and native enrollment of `automation-mgmt-01` on January 1, 2027. See [controller network evidence](phase-3-automation.md#controller-network-security) and [remaining checks](../../runbooks/net-03-tailnet-policy.md#controller-enrollment).

- Reserve `tag:automation-controller` for this guest alone, with `autogroup:owner` as declared owner. Only `desktop-v4`, `desktop-v6`, `mint-v4` and `mint-v6` gain native TCP 22 for conventional OpenSSH. Matching grants add together and implicitly allow ping. The self-access rule grants no Tailscale SSH login to this tagged guest. Keep Tailscale SSH disabled there.
- No grant uses the controller as a source. Assertions deny outbound Tailnet SSH to OptiPlex, P360 and codex-lab and relay access to P360. Inbound tests cover both workstation families, UDP 22, TCP 443 and 2222 denials and TCP 22 denials from other clients and infrastructure tags.
- Grant 2 still covers `192.168.1.102` on all ports for Desktop and Mint over the routed LAN. P360 and Raspberry Pi use subnet SNAT, so the guest can see the router's LAN address as the source. Physical LAN traffic bypasses Tailnet policy. VM 170 now permits direct LAN SSH only from Windows desktop. Mint routed SSH was blocked after UFW activation. Windows recovery remains untested.

## Homepage and management paths

| Application or link | Required client path |
| --- | --- |
| Homepage | `home.kai.coach` over Caddy HTTPS with Authelia. TCP 3000 is internal to the Docker network. [PR #97 evidence](net-02-ingress-matrix.md#pr-97-direct-port-hardening) |
| Books, Shelfmark, IT Tools, Paperless, Vaultwarden, Authelia, Uptime Kuma, Grafana, Vikunja | Private HTTPS via Caddy. Homepage checks Calibre and IT Tools over Docker. Host publications 8083–8085 retired. |
| Immich, Seerr, Jellyfin | HTTPS via the established Caddy routes, including public access where already configured. Jellyfin also uses direct TCP 8096. |
| Speedtest Tracker, Glances, Bazarr, Radarr, qBittorrent, Sonarr, Prowlarr | Direct IPv4 access in grant 4. |
| Proxmox and both Pi-hole UIs | `p360:8006` on the verified LAN or Tailnet address and the two explicit Pi-hole URLs. Proxmox browser shell access remains subject to Proxmox permissions. |
| Homepage Quick Links | The router admin bookmark is covered by Desktop and Mint's LAN grant. The owner confirmed that `http://192.168.1.1` redirects with HTTP 301 to `https://192.168.1.1/` and that the bookmark works on iPhone over cellular with Tailscale enabled. The owner verified the redirect again after deployment. Tailscale and GitHub administration bookmarks use their public services and existing sign-in. |

[Homepage services](../../configs/homepage/services.yaml) · [Homepage bookmarks](../../configs/homepage/bookmarks.yaml) · [NET-02 ingress and baseline exceptions](net-02-ingress-matrix.md)

## Denials and assertion boundaries

- iPhone has TCP 22 denials to each infrastructure node on both direct address families, to the three infrastructure LAN addresses, and to both codex-lab addresses. Routed router SSH, desktop SMB and exporter checks guard against accidental use of the administrative subnet grant.
- codex-lab has inbound SSH only from Desktop and Mint. Its deployed outbound Tailnet grants cover the two DNS endpoints. Management, application and routed LAN denial samples guard against standing production connectivity. The [relay dependency check](phase-3-network-validation.md#relay-dependency-check) supersedes the earlier assumption of an independent path.
- Apple TV and osint-lab have IPv4 and IPv6 production management and application denial samples and separate TCP/UDP DNS denial checks. Their ordinary LAN or public connectivity is outside this policy.
- Two of the three current repository `sshTests` check that the retained Tailscale SSH rule confers no login on tagged infrastructure from Desktop and Mint. The December 15 repository candidate had only those two tests. The owner added the self-access assertion privately for promotion. It is now the third repository test. See the findings for counts by revision. The network tests use concrete LAN destinations and evaluate the union of grants. They sample policy decisions. Router selection, actual bindings, authentication and the rest of the subnet require separate review and runtime checks. [Grant interactions](https://tailscale.com/docs/features/access-control/grants/grants-explained)

## Relay exception under review

Both backup aliases formerly required `codex-lab-v4` to reach `p360-v4` on TCP 22.
The current grants omit that flow and a negative TCP assertion expects
denial. The assertion tests policy intent and does not measure a live connection.
[ADR-025](phase-3-automation.md#restricted-relay-design) reserves the dedicated relay for codex-lab.
**Grant 16 approved.** [Owner acceptance with residual checks](phase-3-network-validation.md#net-03a-owner-acceptance) on December 30, 2026 covers the backup relay. The owner observed codex-lab reach TCP 2222 while TCP 22 and 8006 timed out. Desktop SSH succeeded and relay connections failed over Tailnet and Ethernet. The [policy](../../configs/tailscale/net-03-policy.json)
adds `codex-lab-v4` → `p360-v4` on TCP 2222. The owner verified the
[live connection](phase-3-network-validation.md#p360-cold-boot-and-backup-relay-recovery).
The exact saved policy and native assertion results were not independently captured. Tailscale
also permits ping to that destination under its [grant semantics](https://tailscale.com/docs/features/access-control/grants/grants-explained).
This change grants no SSH identity or downstream authorization.

| Assertion source | Expected result in the candidate |
|---|---|
| codex-lab IPv4 | Allow TCP 2222 to P360 Tailnet IPv4. Deny TCP 2221, 2223, 22 and 8006 and UDP 2222 there. Deny TCP 2222 to the P360 LAN address. |
| codex-lab IPv6 | Deny TCP 2222 to P360 Tailnet IPv6. |
| Desktop, Mint, iPhone, Apple TV and OSINT lab IPv4, plus the production server tag | Deny TCP 2222 to P360 Tailnet IPv4. |

Grant 2 still permits Desktop and Mint to reach the routed LAN on all ports.
A Tailnet destination assertion cannot establish LAN isolation. Verify
listener binding and ingress filtering independently before use.

## Selector maintenance

Re-enrollment, device replacement, address reassignment or ownership changes require a fresh owner inventory check. Check both IP families, remove stale aliases, update grants and assertions together, and review the full matrix before a separately approved promotion. A stale address can lock out a legitimate device or authorize a different one if reassigned. Keep each infrastructure tag attached only to its reviewed node. The candidate explicitly delegates tag ownership to `autogroup:owner`. Review Tailscale's built-in administrative tag-assignment powers and who holds those roles. [Tag owners](https://tailscale.com/docs/reference/syntax/policy-file#tag-owners)
