# NET-04 router security review and wireless implementation

**Partially implemented.** The owner validated the wireless changes on the Verizon CR1000B during December 15–17, 2026. Formal NET-04 acceptance and Phase 2 remain open. The only NET-04 residual risks explicitly accepted are the two deferred device compatibility checks below.

All observations and results come from the owner's router assessment, activation notice, desktop checks, household observations and Tailscale diagnostics. This reconciliation used no independent runtime checks or private exports. [Network plan](phase-2-network-planning.md) · [Acceptance criteria](acceptance-criteria.md#network-and-dns)

## Router security inventory

| Area | Owner-reported baseline |
| --- | --- |
| Firmware | `3.6.0.5_BD`. Currency needs verification. |
| Firewall | IPv4 firewall enabled at Normal Security. DMZ and router IPv6 disabled. |
| WAN controls | Remote administration disabled for IPv4 and IPv6. ICMP echo enabled. UDP traceroute disabled. |
| Forwarding | TCP 80 and 443 retained to the OptiPlex. Minecraft TCP 25565 remains disabled. Router loopback rules for TCP 4567 and 4577 remain present. |
| Automatic mappings | UPnP and automatic cleanup enabled. The owner retained these settings. Persistence of individual dynamic mappings remains unverified. |
| DNS | Rebind protection enabled. Exception inventory and client dependencies need verification. |

The owner reported no changes to DNS, DHCP, firewall policy, port forwarding, automatic mapping settings or Tailscale policy. Router settings alone do not establish external reachability.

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

Tailscale use is plausible. These observations establish neither individual mapping ownership nor a requirement for UPnP. They do not isolate the reason for relay use. Retain the automatic port-mapping settings pending review. Remote connectivity gives no evidence of Mint compatibility with the household wireless changes.

## Open NET-04 decisions

- Identify automatic UDP mapping owners and dependencies. Review the purpose and external accessibility of TCP 4567 and 4577, DNS rebind exceptions and dependent clients, and remaining hairpin behavior. Record owner decisions for each unresolved setting. Firmware currency remains unknown.
- Record rollback test evidence against the [router acceptance criterion](acceptance-criteria.md#network-and-dns) and obtain the owner's formal decision. Temporary IoT retention and the two accepted compatibility deferrals do not close these items.

### Separate work

- **Broader network validation.** Single-resolver outage behavior remains open under the network and DNS criteria. Preserve the [NET-02 independent WAN deferral](net-02-ingress-matrix.md#owner-reported-production-implementation-and-acceptance) and [NET-03 acceptance and follow-ups](net-03-findings.md#accepted-residual-risks-and-operational-follow-ups). Hairpin paths have not been comprehensively verified.
- **Optional improvements.** Channel-width optimization and performance measurement can be considered separately. UniFi Express 7 remains a future consideration. No replacement architecture, equipment migration, VLAN design or implementation is approved.

## Configuration recovery and rollback

The owner exported the pre-change configuration and retained it in secure, recoverable private storage. The owner also confirmed completion of the final post-change configuration export. Configuration restoration and rollback testing remain unverified. Keep exports, network names, credentials and private screenshots outside Git.

For owner use only under separate [change approval](../change-control.md). If household connectivity, administrative recovery or required service access regresses, stop further changes.

1. Establish local wired management access and preserve the current state privately. Check for intervening changes before any restoration.
2. Revert the affected setting first. For full wireless reversal, disable primary 6 GHz, verify primary 2.4 and 5 GHz return to WPA2 and disable the automatically enabled IoT network after accounting for fallback clients. Restore 2.4 GHz Legacy mode. Confirm guest remains disabled and SON enabled.
3. WPS was enabled before the change. Keep it disabled unless the owner explicitly approves restoring that enrollment path. Record any difference from the original baseline.
4. If manual recovery fails, review the private pre-change export with the owner before any approved full restore. Account for unrelated settings that could be overwritten and the original WPS state. Stop if recovery access or the correct backup is uncertain.
5. Recheck local administration, wireless settings, household associations and the desktop paths above. Verify actual DNS resolution and affected services separately. Record the outcome and remaining exceptions privately.
