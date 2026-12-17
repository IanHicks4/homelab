# NET-04 router security review and wireless implementation

**Accepted December 17, 2026.** The owner formally accepted NET-04 with the residual risks below after validating the CR1000B wireless changes and completing the router review. Phase 2 remains open.

All observations and results come from the owner's router assessment, activation notice, desktop checks, household observations and Tailscale diagnostics. This reconciliation used no independent runtime checks or private exports. [Network plan](phase-2-network-planning.md) · [Acceptance criteria](acceptance-criteria.md#network-and-dns)

## Router security inventory before the final review

| Area | Owner-reported baseline |
| --- | --- |
| Firmware | `3.6.0.5_BD`. Currency needs verification. |
| Firewall | IPv4 firewall enabled at Normal Security. DMZ and router IPv6 disabled. |
| WAN controls | Remote administration disabled for IPv4 and IPv6. ICMP echo enabled. UDP traceroute disabled. |
| Forwarding | TCP 80 and 443 retained to the OptiPlex. Minecraft TCP 25565 remains disabled. Router loopback rules for TCP 4567 and 4577 remain present. |
| Automatic mappings | UPnP and automatic cleanup enabled. The owner retained these settings. Persistence of individual dynamic mappings remains unverified. |
| DNS | Rebind protection enabled. Exception inventory and client dependencies need verification. |

During the initial wireless change, the owner reported no changes to DNS, DHCP, firewall policy, port forwarding, automatic mapping settings or Tailscale policy. Router settings alone do not establish external reachability.

## Wireless changes and decisions

| Setting | Before | Outcome and rationale |
| --- | --- | --- |
| WPS | Enabled | Disabled to remove the WPS enrollment path. The owner confirmed it remained off. |
| 2.4 GHz 802.11 mode | Legacy | Compatibility applied and validated for household use. |
| Primary wireless | WPA2 on 2.4 and 5 GHz, 6 GHz disabled | Enabled 6 GHz for supported clients. The activation notice indicated WPA2/WPA3 transition mode on 2.4 and 5 GHz and WPA3 on 6 GHz. Individual negotiated security modes were not independently verified. |
| IoT network | Disabled | Enabling 6 GHz automatically enabled a separate 2.4 GHz WPA2 network. The owner approved temporary retention for compatibility, customized the network name and password and stored the credentials in Vaultwarden. No segmentation or security boundary has been established. |
| Guest network and SON | Guest disabled, SON enabled | No change reported. |
| Channel settings | Automatic selection, 2.4 GHz width 20/40 MHz | The interface did not allow selection of 20 MHz. Cause unknown. The owner deferred the change and reported no changes to automatic selection or 5 and 6 GHz widths. |

## Owner-reported validation

The iPhone associated on 6 GHz. Household wireless devices operated normally and the owner reported no regression. Wireless performance gains were not measured.

The desktop passed **10/10 TCP reachability checks**.

| Paths | Successful TCP destinations | Passed |
| --- | --- | ---: |
| Administration | Router HTTPS, OptiPlex SSH over LAN and over Tailscale, Proxmox HTTPS | 4/4 |
| Resolvers | Primary and secondary Pi-hole on TCP 53 | 2/2 |
| Services | Homepage, Jellyfin, Immich and Seerr HTTPS | 4/4 |

These connections do not establish authenticated access, full application behavior, DNS answers, resolver failover or independent WAN reachability.

**Accepted compatibility risks.** Mint laptop and Nintendo Switch wireless compatibility remain untested. The owner accepted checking each during normal use. Neither device counts as a pass or requires immediate retesting.

## Automatic mappings and remote connectivity

The owner observed changing automatic UDP mappings targeting port 41641 on LAN devices. Remote Mint supported UDP and showed destination-dependent NAT mapping. OptiPlex reported NAT-PMP availability and consistent mapping. Remote connections to four homelab Tailscale nodes succeeded via DERP. None established a direct path during the sample.

During the final review the owner observed four UPnP IGD UDP mappings targeting port 41641 for OptiPlex, Desktop, codex-lab and iPhone. The observations strongly support an association with Tailscale. Individual application ownership remains unconfirmed.

| Owner action | Observed result |
| --- | --- |
| Disable UPnP in the approved test | All four automatic rules disappeared. Manual Caddy forwards stayed enabled and Minecraft stayed disabled. OptiPlex netcheck initially detected UPnP, then reported no automatic mapping protocol. UDP remained available and `MappingVariesByDestIP` stayed false. |
| Reconnect iPhone over cellular | The iPhone maintained a direct Tailscale connection to OptiPlex and Homepage loaded. |
| Re-enable UPnP to exercise rollback | An iPhone mapping reappeared. After a brief delay OptiPlex detected UPnP again. |
| Apply the permanent owner-approved setting | The owner disabled UPnP again and confirmed the automatic mappings disappeared. |

## DNS rebind protection

Initially the router allowed a rebind exception for `192.168.0.0/16`. Both Pi-holes returned `192.168.1.100` for Books and Shelfmark. Other private service records resolved to `100.77.136.106`. When the owner removed the exception, router DNS stopped returning address records for Books and Shelfmark. Homepage and public DNS still resolved.

The owner confirmed exclusive use through trusted Tailnet devices and the Send-to-Kindle workflow. On both Pi-holes the owner set the local records for `books.kai.coach` and `shelf.kai.coach` to `100.77.136.106`. These changes restored working resolution. The router, primary Pi-hole and secondary Pi-hole each passed 2/2 queries. Both applications worked in the owner's browser. Rebind protection is enabled with zero exceptions.

## Provider rules and hairpin NAT

The owner retained the TCP 4567 and 4577 rules targeting router loopback at `127.0.0.1`. The CR1000B guide depicts both rules, and an older Verizon manual labels equivalent rules Verizon Fios Service. Provider management and remote support are likely purposes. The exact functions, permitted sources and external accessibility remain unverified. [Verizon CR1000B user guide](https://www.verizon.com/content/dam/verizon/support/consumer/documents/internet/verizon-cr1000b-router-guide.pdf)

From the wired Desktop, requests bound to its LAN address reached the router WAN address through the public hostnames. Jellyfin returned HTTP 302, Immich 200 and Seerr 307, matching the earlier responses. During the Jellyfin browser test a capture inside Caddy's network namespace saw connections from the router WAN address, strong evidence of WAN-address source NAT on that sampled hairpin path. The origin of a Docker bridge-gateway source seen in the capture remains unknown. The owner retained the hairpin behavior and public/private DNS design. Independent external WAN validation retains its existing NET-02 deferral.

## Owner acceptance and residual risks

On December 17, 2026 the owner accepted the following risks.

- Observe Mint and Nintendo Switch wireless compatibility during normal use. Gaming applications and Tailscale connections from other remote NAT environments may behave differently with UPnP disabled.
- The retained Verizon rules have unresolved functions, source restrictions and external reachability. The owner confirmed firmware `3.6.0.5_BD`. The latest applicable provider version remains unknown and the review used the installed version throughout.
- The temporary IoT network provides compatibility. Its segmentation properties remain unverified.
- The UPnP exercise demonstrated rollback of a representative setting. Full router configuration restoration remains untested.

### Separate work

- **Broader network validation.** Single-resolver outage behavior remains open under the network and DNS criteria. Preserve the [NET-02 independent WAN deferral](net-02-ingress-matrix.md#owner-reported-production-implementation-and-acceptance) and [NET-03 acceptance and follow-ups](net-03-findings.md#accepted-residual-risks-and-operational-follow-ups). Hairpin paths have not been comprehensively verified.
- **Optional improvements.** Channel-width optimization and performance measurement can be considered separately. UniFi Express 7 remains a future consideration. No replacement architecture, equipment migration, VLAN design or implementation is approved.

## Configuration recovery and rollback

The owner exported the pre-change configuration and retained it in secure, recoverable private storage. After the final changes the owner saved a new configuration export privately. For an automatic-mapping regression, the tested recovery path is to re-enable UPnP under owner approval, allow time for discovery and check mapping creation and the affected client path. Full restoration from an export remains untested. Keep exports, network names, credentials and private screenshots outside Git.

For owner use only under separate [change approval](../change-control.md). If household connectivity, administrative recovery or required service access regresses, stop further changes.

1. Establish local wired management access and preserve the current state privately. Check for intervening changes before any restoration.
2. Revert the affected setting first. For full wireless reversal, disable primary 6 GHz, verify primary 2.4 and 5 GHz return to WPA2 and disable the automatically enabled IoT network after accounting for fallback clients. Restore 2.4 GHz Legacy mode. Confirm guest remains disabled and SON enabled.
3. WPS was enabled before the change. Keep it disabled unless the owner explicitly approves restoring that enrollment path. Record any difference from the original baseline.
4. If manual recovery fails, review the private pre-change export with the owner before any approved full restore. Account for unrelated settings that could be overwritten and the original WPS state. Stop if recovery access or the correct backup is uncertain.
5. Recheck local administration, wireless settings, household associations and the desktop paths above. Verify actual DNS resolution and affected services separately. Record the outcome and remaining exceptions privately.
