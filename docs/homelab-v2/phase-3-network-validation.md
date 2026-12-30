# Phase 3.3 network validation

## VM 160 limited acceptance

On December 30, 2026 the owner accepted the restricted relay, remote management, tested IPv4 restrictions and guest stop/start behavior for trusted automation exercises. This decision supersedes earlier deployment status below. Phase 3.3 and AUT-01 remain open.

The owner reported deploying the bridge helper, VM firewall and restricted automation relay on P360 after updating sudo to `1.9.16p2-3+deb13u9`. The controller and guest use separate transport and guest credentials with independently verified host keys. VMs 150 and 151 stayed stopped during the lifecycle test.

| Check | Owner and codex-lab observations |
| --- | --- |
| Management | From codex-lab, SSH to `automation-lab-01` authenticated as `ansible-runner`. The guest saw the management namespace at `10.50.20.30` connecting to `10.50.20.10:22`. Python 3.12.3 was available. Neither IP family had a default route. |
| IPv4 filtering | Before shutdown, TCP 18080 timed out in both directions between the namespace and guest. Each corresponding terminal DROP counter increased by three packets. Established SSH remained usable. |
| Lifecycle | Graceful shutdown removed the guest ports and left only `al-host` on `vmbr2`. Manual startup restored the firewall bridge. The namespace ownership record, guest host identity and SSH policy checksum were unchanged. |
| After startup | SSH succeeded again and the SSH ACCEPT counter rose by one. The guest-initiated TCP 18080 check timed out and the outbound DROP counter rose by three. The inbound denial was tested before shutdown only. |

**Deferred evidence.** IPv6 drops were observed, but protocol-specific denial, other source addresses, off-lab paths and spoofed IP, MAC and ARP filtering remain unverified. Neighbor resolution worked. Guest Ethernet counters stayed at zero and some parent counters decreased between samples. The cause is unknown. No global firewall change was approved. Retain the [full acceptance checks](../../runbooks/automation-lab-network.md#future-acceptance-and-rollback) for separate review.

A stop/start preserves guest state. A clean guest reset remains outstanding. The owner paused further infrastructure testing. The [automation plan](phase-3-automation.md) remains the guide for separately scoped Ansible work.

## NET-03a owner acceptance

On December 30, 2026 the owner closed NET-03a with residual checks. This decision supersedes earlier open status below. AUT-01 and Phase 3.3 remain open. The owner chose to finish Phase 3.3 before router migration.

The owner confirmed saving the reviewed grant 16 candidate without subsequent changes and reported native validation passed based on save enforcement. Individual assertion results and private policy parity were not independently captured. Preserve the private SSH assertion.

Owner-supplied checks on December 30 showed codex-lab reached the relay while administrative SSH and web connections timed out. Desktop administrative SSH worked over Tailnet and Ethernet while relay connections failed. The guard drop counter increased during the loopback test and across the LAN test interval. Desktop Tailnet failure produced no counter change. These observations do not identify every upstream enforcement point.

The backup dispatcher rejected automation and empty selectors. SSH refused PTY allocation and direct TCP forwarding. Together with both guest identities and cold-boot recovery below, this met the owner's backup management objective.

**Residual checks.** Live coverage remains partial for other sources, routed LAN, IPv6, adjacent ports, UDP and forwarding modes beyond direct TCP. Verify guard survival across PVE and Tailscale rule refreshes during separately approved maintenance. No refresh was performed for acceptance. Automation identity, filtering and guest reset remain separate.

## P360 cold boot and backup relay recovery

The owner reported these results on December 29, 2026. This section supersedes earlier deployment status. The earlier entries describe the evidence available at each stage.

| Change | Owner observations |
|---|---|
| 1–2 | Installed the guard and dedicated listener from `4d72a96`. The guard verified its rules and the listener bound only to P360 Tailnet IPv4 TCP 2222. Administrative SSH stayed on TCP 22. |
| 3–4 | The owner authorized grant 16. The codex-lab connection matched the independently obtained host fingerprint and incremented the ingress counter. The daemon accepted the source-restricted backup key. An invalid selector returned 64 with empty stdout. Both real selectors reached the expected guests. |
| 5 | Migrated the permanent backup aliases through `p360-backup-relay` with strict host checking and separate transport and guest keys. Removed the temporary client configuration. |
| 6 | The administrative drop-in `90-lab-relay-separation.conf` denies both relay users. The SSH journal attributed the LAN refusal for `codex-relay` to DenyUsers. Fresh owner access and backup access succeeded. The automation identity has no live denial result. |
| 7–8 | Enabled the listener with its static guard dependency. Configured CT 200 first and VM 130 second. Disabled Home Assistant autostart. VMs 150 and 151 remain manual. |
| 9A–9B | Installed the backup helper and unit from `f0557c5` and enabled without starting. The existing namespace and links were unchanged and no ownership marker was created before shutdown. |
| 10 | All running guests shut down gracefully. After physical power cycling, all three storage targets were active and no units were failed. Pi-hole and codex-lab started automatically. Home Assistant and both backup guests stayed stopped. |

Both namespace services passed verification after boot. Each had its expected connected IPv4 route and forwarding disabled for IPv4 and IPv6. The backup service created a root-only ownership record and verified again with both guest tap interfaces attached after manual startup.

The relay could not bind the Tailnet address on its first two attempts. It bound on the third attempt after 11 seconds without intervention. The guard verified successfully. Both permanent aliases returned the expected guest hostname and `codex-runner` with exit zero. Secondary DNS answered both queries. The owner confirmed web and fresh Tailnet administrative access.

**Remaining evidence.** This establishes backup management connectivity. Application restores were outside scope. Confirm native policy results and outstanding [access matrix](net-03-access-matrix.md#relay-exception-under-review) denials, firewall refresh behavior and remaining relay restrictions before full acceptance. Automation guest access, filtering and reset remain separate. AUT-01 and NET-03a stay open.

## 3.3B.1 · P360 bridge

On December 24, 2026 the owner activated `vmbr2` with targeted `ifup` on
P360. The [reviewed fragment](../../configs/proxmox/p360/network/interfaces.d/automation-lab)
represents `/etc/network/interfaces.d/automation-lab`. Its SHA-256 matches
the owner-supplied digest.

```text
fa6df2d8401b0617075be43d52c48ae0643da2638dc18a81a8ec9bc11cf0777e
```

The owner accepted remote lockout risk for this bridge change only.
Both management paths depended on the host network. A transient 10-minute
timer was configured to invoke Bash explicitly because /run was mounted noexec. The no-op
test passed. After fresh SSH and web access checks the owner disarmed the
timer and confirmed both units inactive. Actual timed teardown was untested.

| Owner observation | Interpretation |
|---|---|
| Configuration parsed, bridge up, no members or IPv4 address | Empty internal bridge, ready for review before attachment |
| Existing network file hashes and IPv4 routes unchanged | No observed change to the existing management or backup configuration |
| Only new IPv6 route was link-local on vmbr2 | P360 had link-local IPv6 until Stage A below |
| VMs 130, 150, 151 and CT 200 remained running | Guest process state only |

The operator confirmed the fragment persisted on disk. Reboot behavior,
guest isolation and filtering remain unverified. The backup bridge has
its own persistent IPv6 disable setting. No matching setting was deployed
on vmbr2 during this change. No automation namespace, guest or relay was
added. Leave the backup environment and primary bridge untouched.

## 3.3B.2 · P360 lifecycle deployment

On December 25, 2026 the owner approved and executed Stages A–C on P360
(Proxmox VE 9.2.11, kernel 7.0.2-6-pve, systemd 257). This record summarizes
owner-supplied console output and confirmations. The [runbook](../../runbooks/automation-lab-network.md)
maps the installed files to [PR #109](https://github.com/IanHicks4/homelab/pull/109)
at merge commit `c5447a2`. All three files were root:root, mode 0644.

| Stage | Installed file | SHA-256 |
|---|---|---|
| A | `/etc/sysctl.d/90-automation-lab.conf` | `72f74564a2933e25f77e109e49d6480de1dd95f5b81d6c99e77f271bc858a3ec` |
| B | `/usr/local/sbin/automation-lab-network.py` | `c64f8428cd69748251432c906de7514b346bd8b2d8d37195ea69956b89562ebe` |
| C | `/etc/systemd/system/automation-lab-network.service` | `4870a2dd3c5a591b406b21d8022fa710f32252a25112e00b12bb639e057c8ca5` |

- **A — Host IPv6.** Applying only `net.ipv6.conf.vmbr2.disable_ipv6=1`
  removed the link-local address and the bridge's IPv6 routes. The bridge
  stayed up and unaddressed. IPv4 routes and the vmbr0/vmbr1 settings held.
- **B — Manual operation.** The owner confirmed start, verification, repeated
  start, two stops and recreation. Only `al-host` joined `vmbr2`. Its peer
  `al-ns` in `automation-lab-access` had `10.50.20.30/24`, the connected
  subnet route and no default gateway. The physical NIC stayed on vmbr0.
- **C — Service management.** Unit verification passed. Initial start and
  reload preserved the Stage B ownership record. Stop removed the pair and
  namespace while preserving the bridge and policy. Start and restart
  recreated the pair. The host veth index changed from 79 to 80 to 81 while
  the bridge stayed at 77. These are observations, not stable identifiers.
  The final reload and helper verification passed. The unit was enabled
  under `multi-user.target` and `active (exited)` with no drop-ins.

The owner confirmed fresh SSH access after each stage. Host routes remained
unchanged after Stage A. Backup namespace addressing, its connected route
and guest running states remained intact. No failed units were reported.
These checks did not exercise a backup restore or application health.

The owner disarmed the 10-, 15- and 20-minute rollback timers respectively
and confirmed the timer and service inactive in each case. Only the no-op
rollback preflights ran. Actual timed recovery on P360 remains untested.

### Open validation

Phase 3.3 remains open. With separate approval and local recovery access,
verify automatic IPv6 policy application when the bridge is created,
startup ordering and topology after a P360 cold boot. The disposable
Ubuntu reboot covered a synthetic bridge. No P360 reboot occurred here.

These stages granted no authority to attach guests, deploy a relay,
grant Codex access or change firewall rules. Review guest port handling, filtering and permitted
management separately. Verify denied paths and guest reset before acceptance.

## Relay dependency check

On December 25, 2026 the owner authorized read-only validation of the
two existing backup aliases. Both use an SSH `ProxyCommand` from codex-lab
to `codex-relay` on P360's Tailnet IPv4 address, TCP 22. The owner’s route
lookup selected `tailscale0`. The isolated guest subnet is behind the
relay. Reaching the relay itself depends on Tailscale.

| Evidence | Result |
|---|---|
| Codex sandbox | Local socket creation was denied before any remote connection. These attempts cannot establish network policy enforcement. |
| P360 before the owner tests | SSH was active, the backup namespace and connected route were present, and both guest VMs were running. The journal sample preceded the owner attempts. |
| Owner shell on codex-lab | Both `backup-validation-01` and `backup-target-01` timed out during SSH banner exchange with exit 255. Neither returned a guest identity. |

The [NET-03 matrix](net-03-access-matrix.md#relay-exception-under-review)
predicts denial of the shared first hop. This is the leading explanation.
The timeouts do not isolate the failing hop or prove the cause. The check
did not test scheduled production backups or establish a production outage.

[NET-03a](findings-register.md) remains open. The owner selected a
[dedicated listener](phase-3-automation.md#restricted-relay-design).
No relay, policy or guest changes were made during discovery.

## D4 relay policy review

The [candidate matrix](net-03-access-matrix.md#relay-exception-under-review)
adds one IPv4 TCP grant and twelve endpoint assertions across existing
test groups. Repository comparison against `268b515` preserved the prior
grants, assertions, hosts, tag owners and SSH sections. Static review
cannot establish Tailscale evaluation or connectivity.

Before separately approved promotion, follow the [relay checks](../../runbooks/net-03-tailnet-policy.md#grant-16-relay-candidate).
Record the evaluated revision, ingress and denial results, both backup
guest identities and rollback outcome or limitations separately. Keep
the listener, policy promotion and client migration as distinct changes.

## D5.2 relay authentication compatibility

The owner reported Proxmox VE 9.2.11 with OpenSSH 10.0p1, administrative
`UsePAM yes` and password authentication disabled. The existing codex-relay
account has a leading exclamation lock marker, no account expiry and
/bin/sh. The owner confirmed root ownership, trusted parent directories
and matching previously observed hashes for the dispatcher and connector.

The [revised candidate and offline results](../../runbooks/lab-relay.md)
address the D3.1 locked-account failure without changing account policy.
The owner observations do not establish the target PAM module chain,
relay session behavior or live backup recovery. AUT-01 and NET-03a remain open.

## D5.4 Debian relay compatibility

On December 29, 2026 the [offline Debian 13 scenario](../../runbooks/lab-relay.md#d54-debian-compatibility--2026-12-29-utc)
passed D1–D6 in one boot. OpenSSH 10.0p1 admitted the locked synthetic
account by key for both backup selectors. PAM enforced expiry and
sessions drained after disconnect. Both streams matched their direct
Debian references. No material difference emerged against the
owner-reviewed P360 PAM settings. The cloud guest used a synthetic
dispatcher on loopback. P360 integration, live policy, production readiness
and backup recovery remain unverified. AUT-01 and NET-03a remain open.

## D5.5 restricted relay firewall candidate

The owner reported PVE 9.2.11 with iptables ts-input ahead of PVEFW-INPUT,
accepting tailscale0 traffic. No nftables tables or TCP 2222 listener
were observed and IPv4 nonlocal binding was disabled. LAN SSH, Tailnet
administration and console recovery were available. Reconfirm before
any separately authorized deployment. No P360 access occurred here.

On December 29, 2026 the [guard scenario](../../runbooks/lab-relay.md#d55-ingress-guard-candidate)
passed F1–F5 on offline Ubuntu. The earlier inet input hook restricted
TCP 2222 to the designated IPv4 tuple on tailscale0, preserved later
denials and left unrelated traffic alone. The listener now requires the
guard. Its address readiness and retry settings are unchanged. Verify
live hook ordering, identity, firewall refresh, recovery and startup
before acceptance. The guard and grant 16 remain candidates. AUT-01
and NET-03a remain open.

## Change 9A backup namespace

**Candidate only.** The owner reports that both backup guests currently
work through the restricted TCP 2222 listener on P360 (PVE 9.2.11).
This updates the historical TCP 22 failure record. VM 150 is
`backup-validation-01` at 10.50.10.10 and VM 151 is `backup-target-01` at
10.50.10.20. The connector enters an existing namespace to reach guest
TCP 22. Owner discovery found persistence for vmbr1 but none for that
namespace. A cold boot could leave both paths unavailable.

The [helper](../../scripts/network/backup-lab-network.py) and
[unit](../../deploy/systemd/backup-lab-network.service) target the
owner-observed `vmbr1 → bl-host ↔ bl-ns` topology. Only bl-ns receives
10.50.10.30/24 inside backup-lab-access. Loopback is up. The connected
10.50.10.0/24 route has no gateway. IPv4 and IPv6 forwarding are off,
and IPv6 is disabled in the namespace. The helper additionally disables
IPv6 on its own host veth before link-up.
The owner observed no namespace nftables rules and ACCEPT iptables
policies. The helper leaves firewall defaults alone and adds no DNS,
NAT, host-wide sysctls or external path.

Follow the [staging, recovery and rollback procedure](../../runbooks/lab-relay.md#change-9a-backup-namespace-persistence).
Keep the current unmanaged namespace intact. Confirm actual bridge ports,
IPv6 policy timing and unit ordering before approving staging. First
activation, P360 persistence and both post-boot identities require
separate owner verification. AUT-01 and NET-03a remain open.

### Change 9A offline evidence · 2026-12-29 UTC

On codex-lab, `python3 -IB tests/network/qemu_lab.py backup` passed in
one disposable Ubuntu boot with TCG and no NIC. An initial run stopped
at an exact route text comparison after helper verification passed.
The fixture now compares JSON route fields independently of display
whitespace. Neither run rebooted. Both workspaces were removed and the
pinned base SHA-256 matched before and after each invocation.

| Check | Observation |
|---|---|
| B1 | Unit verification and startup passed on a synthetic vmbr1 with one guest-like veth. The namespace had the expected peers, address, loopback, connected route and forwarding and IPv6 settings. |
| B2 | Repeated helper start and service reload verified the same identities and unchanged 0600 ownership record. |
| B3 | A matching unmarked topology blocked start and stop. An added default route blocked start and stop. An unexpected device blocked teardown and survived. |
| B4 | Stop and repeated stop cleaned up. A colliding dummy bl-host survived refusal. Recreation produced a new pair and clean stop preserved the original port, synthetic automation namespace, host routes and global settings. |

Five [mock tests](../../tests/network/test_backup_lab.py) covered route
and port conflicts, invalid ownership, injected startup failure, an
unidentified partial pair and busy or replaced resources. The guest
supplied the bridge and its IPv6 setting before service start. This
exercise did not test ifupdown2, Proxmox boot, manual recovery, guest
connectivity or a backup workload.

## Original bridge recovery boundary

The deployed service now depends on vmbr2. Resolve those dependencies
under the [stage-specific recovery procedure](../../runbooks/automation-lab-network.md#authorized-recovery)
before considering bridge removal.

A Git revert only changes the repository. For separately authorized live
rollback, confirm recovery access, compare the installed file to the bridge digest
in 3.3B.1 and verify no ports, guest definitions, namespace or other dependents
rely on vmbr2. Stop on discrepancies. Bring down only vmbr2 with the reviewed
configuration still present. Verify removal before removing the matching
fragment. Recheck routes, both management paths and existing guest health.
Never use a global network reload for this rollback.

