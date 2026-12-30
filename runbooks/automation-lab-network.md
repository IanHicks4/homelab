# P360 automation network lifecycle

**Original lifecycle deployed on December 25, 2026.** The owner verified the running topology
and enabled the service. [Deployment evidence and outstanding checks](../docs/homelab-v2/phase-3-network-validation.md)
cover Stages A–C. The owner verified [cold-boot recovery](../docs/homelab-v2/phase-3-network-validation.md#p360-cold-boot-and-backup-relay-recovery) on December 29, 2026.
The owner deployed the VM 160 membership update and firewall on P360.
See the December 30 [limited acceptance](../docs/homelab-v2/phase-3-network-validation.md#vm-160-limited-acceptance) for scope and deferred checks.

## Ownership and layout

| Source | Installed P360 destination | Owner and mode |
|---|---|---|
| [Bridge policy](../configs/proxmox/p360/sysctl.d/90-automation-lab.conf) | /etc/sysctl.d/90-automation-lab.conf | root:root 0644 |
| [Lifecycle helper](../scripts/network/automation-lab-network.py) | /usr/local/sbin/automation-lab-network.py | root:root 0644, invoked with isolated system Python |
| [Unit](../deploy/systemd/automation-lab-network.service) | /etc/systemd/system/automation-lab-network.service | root:root 0644 |

The bridge remains owned by ifupdown2. Its policy disables IPv6 only on
the host's vmbr2 interface. The helper requires this setting before start.
It never changes host forwarding, firewall rules, vmbr0, vmbr1, Tailscale,
backup identities or the existing relay.

The pair joins al-host on vmbr2 to al-ns in automation-lab-access. Only
al-ns receives 10.50.20.30/24. The namespace has loopback, no gateway,
no configured DNS service and no forwarding. Both veth endpoints disable
IPv6 before link-up. The namespace may retain IPv6 loopback. No NAT,
new listener, DHCP server or credentials are supplied.

**Isolation is incomplete.** Disabling bridge IPv6 does not filter Ethernet
frames. A missing default route does not enforce host access policy.
Before guest use require firewall review and deny tests for
P360, namespace input, LAN, backup peers, IPv6 and internet paths.

## VM 160 bridge membership candidate

The planned offline guest is `automation-lab-01` (VM 160), with only
`net0` on `vmbr2`, address `10.50.20.10/24` and no default gateway.
Keep startup manual. The helper manages only the namespace and management
pair. It never creates, adopts, detaches or deletes a guest port.

| Operation | Required membership on vmbr2 |
|---|---|
| Fresh start | Empty before creation, then only `al-host` before writing the ownership marker |
| Verify, service reload or repeated helper start with a valid marker | `al-host` alone, or with exactly one of the two ports below |
| Stop or failed-start cleanup | No guest or foreign ports. An owned management pair may already be detached. All existing cleanup identity and idle checks still apply. |

The helper cross-checks the bridge's sysfs member list against the
`master` fields in detailed iproute2 link data. Disagreement blocks the
operation. The [backup helper](../scripts/network/backup-lab-network.py)
provides the port conventions. Only these exact names qualify here.

- `tap160i0` is the direct TAP representation. Require link kind `tun`
  and, when reported, `info_data.type` equal to `tap`. Without that
  subtype the name and kind alone cannot distinguish a renamed TUN.
- `fwpr160p0` is the firewall bridge's vmbr2-facing `veth`. A TAP
  behind a separate firewall bridge is outside vmbr2 membership.

Neither representation proves guest identity, correct peer wiring or
firewall enforcement. Confirm actual names, kinds, TAP subtype, peer
destinations and filtering independently under separate authorization.
Never infer that the firewall is active from a port name.

For a future approved exercise, verify the management namespace before
manual guest startup. Verify again after attachment. Before stop, restart
or rollback, drain clients, stop the guest under its own authorization
and confirm that Proxmox has removed its port from vmbr2. Verify again
with only `al-host` present. Do not manually remove a guest port to
clear a refusal. The helper lock cannot serialize Proxmox operations.
A port appearing during creation can block both startup and cleanup,
leaving unmarked resources for owner review.

## VM 160 firewall candidate

[160.fw](../configs/proxmox/p360/firewall/160.fw) targets
`/etc/pve/firewall/160.fw` on P360 and is limited to the traditional backend.
**For a new deployment, keep VM 160 stopped until the following prerequisites are verified.**

1. Confirm the effective backend from node firewall options (including
   `nftables`), active hooks and generated rules. On December 30, 2026
   the owner observed both daemons active, datacenter enablement, both
   bridge netfilter sysctls enabled and an ACCEPT forwarding policy with
   `ts-forward`, `DOCKER-USER` and `DOCKER-FORWARD` before `PVEFW-FORWARD`.
   Recheck both IP families, ebtables, host-local paths and earlier verdicts.
   Stop for architectural review on any bypass or uncertainty.
2. Separately deploy and verify the PR #121 lifecycle helper on P360.
   Start the namespace with an empty bridge and verify only `al-host`
   remains on vmbr2 before guest attachment.
3. Preserve the stopped clone's VM configuration and any prior guest
   firewall state. Review the Ubuntu 24.04 full clone of template 999
   (2 vCPU, 2 GiB RAM, 32 GiB disk, `onboot=0`). Replace inherited vmbr0
   and DHCP **before first boot**. Check exactly one VirtIO `net0` with
   its assigned MAC, `bridge=vmbr2,firewall=1`, plus VM `enable: 1` and
   datacenter firewall enabled. Inspect generated cloud-init data for
   static 10.50.20.10/24, no gateway, DNS dependency, IPv6 configuration
   or extra routes. Require native parsing and generated rule review
   without warnings, ignored options or missing rules before use.

### Expected policy and limits

Under the [Proxmox VM firewall model](https://raw.githubusercontent.com/proxmox/pve-docs/master/pve-firewall.adoc),
IN enters the guest and OUT leaves it. Only automation-lab-access
(10.50.20.30/32) may initiate TCP to 10.50.20.10 port 22 via net0.
The address alone cannot authenticate the peer. Both policies drop.
The guest rules permit no new outbound connections to the namespace,
P360, household LAN, backup network, Tailnet or internet. This includes
SSH, DNS, web and NTP.

- [pve-firewall 6.0.5](https://git.proxmox.com/?p=pve-firewall.git;a=blob;f=src/PVE/Firewall.pm;hb=8a1b22c9c40da0112b40c4723edeba1181fb239e)
  accepts ESTABLISHED and RELATED traffic before VM chains. This permits
  SSH replies without an OUT allow. Check stale flows and related traffic
  because these verdicts also precede guest source checks. Explicit IN
  and OUT drops cover both families before the default DROP path can
  accept selected ICMP errors such as time exceeded and IPv6 packet too big.
- `ipfilter` and the guest-local `ipfilter-net0` restrict outgoing IPv4
  sources to 10.50.20.10. No cluster set is needed. Proxmox adds the
  MAC-derived IPv6 link-local source implicitly. Membership grants no
  connection permission. Disable DHCPv4/v6 and NDP exceptions and router
  advertisements. No IPv6 allow precedes the terminal guest drops.
- `macfilter` checks the outgoing source MAC. Traditional ebtables hands
  IPv4/IPv6 filtering to the IP chains. Its separate guest egress path
  limits remaining EtherTypes to ARP via `layer2_protocols` and checks
  ARP sender IPv4 against the set. Confirm native recognition of `ARP`
  and the generated rules. Probes from 0.0.0.0 may fail. Ordinary ARP
  remains possible and does not authenticate peers or restrict targets.
- [proxmox-firewall 1.2.7](https://git.proxmox.com/?p=proxmox-firewall.git;a=blob;f=proxmox-firewall/resources/proxmox-firewall.nft;hb=06203bb9c57512822d076fa75da2cbe4f8e0a4bf)
  jumps to `allow-icmp` before either VM map. Selected unsolicited ICMP
  and ICMPv6 errors can bypass guest rules. **Block use on this backend**
  and refer the gap to the owner. Do not switch backends or alter global policy.

### Future acceptance and rollback

Under separate authorization use a controlled manual boot with console
access. Verify helper membership, actual TAP and firewall bridge wiring,
both IP chain paths, MAC and ARP filters, source sets and drop counters
before trusting the guest. Verify ordinary ARP and authenticated SSH
with replies from the guest. Use isolated controlled peers and counters
to confirm denial of other sources, other ports, new guest connections
(including to the namespace), spoofed IP/MAC/ARP, DHCP, IPv6 link-local,
NDP, RA and unsolicited ICMP errors. Trace host and off-lab paths without
probing real infrastructure. A missing route or closed service cannot
prove filtering. Recheck after a manual stop and start.

On failure obtain owner approval to stop VM 160 immediately. Confirm
Proxmox detached its port and verify the namespace with only `al-host`.
Restore saved VM-specific state offline if needed. Keep the guest stopped
and disconnected pending review. Never disable filtering on a connected
guest. Preserve management access, namespace, relay guard and global rules.

## Review without privileges

From the repository root use these checks. The tests replace process and
network operations with in-memory doubles and private temporary files.
The VM 160 check compares static policy invariants only. Native syntax
and enforcement still require Proxmox validation.

```sh
python3 -IB tests/network/test_automation_lab.py -v
python3 -IB tests/network/test_vm160_firewall.py -v
systemd-analyze verify deploy/systemd/automation-lab-network.service
git diff --check
```

## Disposable Ubuntu validation

Under isolated lab authorization, run the [QEMU driver](../tests/network/qemu_lab.py)
as an ordinary user on codex-lab. Review the working tree first. The driver
packages local files, including uncommitted edits. Never run the
[guest script](../tests/network/guest.sh) or lifecycle helper on codex-lab.

```sh
bash -n tests/network/guest.sh
python3 -IB tests/network/qemu_lab.py all
```

Use `normal`, `failure` or `service` in place of `all` for a targeted rerun.
The driver checks the pinned SHA-256 of
`~/labs/aut01-validation/images/ubuntu-24.04-server-cloudimg-amd64.img`
before and after execution. It uses Python 3.11+, genisoimage, qemu-img
and qemu-system-x86_64 with q35, TCG, CPU max, two vCPUs, 1536 MiB,
default SeaBIOS and `-nic none`. Each scenario gets a separate 6 GiB
QCOW2 overlay and read-only NoCloud CD. No shares or control channel
are required. Allow 15 minutes per scenario and 20 for the reboot test.
Ubuntu's wait-online service can time out with no NIC.

The driver removes temporary media on exit and prints private serial log
paths under `/tmp/aut01-evidence-*`. Keep them outside Git. Require the
ordered guest PASS records, completion line and successful QEMU exit.
Inspect the first failure before retrying on fresh media.

The guest creates an empty Linux bridge with STP off and a two-second
forward delay, then applies just the candidate sysctl file. A dummy
interface, loopback, routing and forwarding settings provide comparison
points. For the second boot a guest-only oneshot runs after systemd-sysctl
and before the enabled candidate. Another runs after the candidate and
cloud-final to check the changed kernel boot ID, service, topology and
cleanup without manually starting the candidate. This substitutes for
ifupdown2 and leaves Proxmox ordering and automatic policy application
on bridge creation unverified at that stage.

### Isolated results · 2026-12-24 UTC

At baseline commit `167eff7`, all three scenarios passed on Ubuntu 24.04.5, kernel 6.8.0-155-generic,
systemd 255 and QEMU 8.2.2. The helper, policy and unit match `3b1b455`
after merging main at `039d066`. The base digest matched before and after.

| Scenario | Observed result |
|---|---|
| normal | Eight mock tests passed. The real kernel accepted the topology, route and policy. The root-owned 0600 marker stayed identical across repeated start and verify. Repeated stop and recreation passed. |
| failure | Missing bridge, absent policy, unexpected address or member, overlapping route and occupied names blocked creation. Missing, permissive and incomplete markers blocked deletion. An incomplete JSON object raised KeyError. Foreign objects survived. |
| recovery | An owned detached pair was removable. An unmarked partial pair required fixture cleanup. An extra route blocked verification and repeat start. An extra link and a live client blocked stop. Recovery and baseline comparisons passed. |
| service | Unit verification, start, reload, failed reload on drift, stop, failed start without the bridge, restart and enabled startup on a second kernel boot passed. The candidate rebuilt the topology and stopped cleanly. |

The first reboot harness created a cloud-final ordering cycle. Reject that
run. The corrected checker is wanted by cloud-init.target and requires
active cloud-final. The repeat had two distinct kernel boot IDs on one
overlay and no ordering cycle. Partial states were constructed explicitly.
Real interruption timing, competing administrators and namespace file
descriptor holders remain untested.

### Marker regression at `12fb377`

The December 24 rerun passed all three offline scenarios, including a
second guest boot and nine unit tests. Invalid records were rejected in
45 mocked and nine guest cases across start, verify and stop. Malformed
contents produced controlled refusals. Restoring the original marker
allowed verification without rebuilding resources.

## Disposable validation for future changes

Use only a separately approved disposable Linux environment with console
recovery. Reconfirm the subnet against IP allocations, all routing tables,
policy routing and guest networks. A route check cannot detect every
offline allocation. Check installed iproute2 JSON, sysctl paths, namespace
mount permissions, service ordering and existing names. Reject unexpected
overrides, competing network managers or untrusted writable ancestors.
Test with the exact reviewed artifacts and the empty, addressless bridge.
No automatic promotion follows a passing test.

1. Record baseline routes, addresses, bridge members and per-interface IPv6
   values. Apply only the candidate interface setting under approval.
   Verify no vmbr2 address or link-local route remains. Check that vmbr0
   and vmbr1 stay unchanged. Do not reload all host sysctls.
2. Exercise start with the policy absent, conflicting routes, occupied
   names and unexpected bridge members. Require rejection before mutation.
3. Start with approved prerequisites. Verify the pair, connected route,
   lack of other paths, addresses and forwarding. Inspect effective settings
   before trusting the unit. Verify repeat helper start keeps the same IDs.
4. Exercise reload, clean stop, second stop, restart, interrupted startup
   and refusal on active clients, unexpected links and replacement.
   Verify all unrelated state before and after. Recreate the bridge and
   verify sysctl application before startup. Verify boot separately.
5. In a separately approved guest test, exercise the supported direct
   and firewall port layouts, conflict refusal, stop refusal while
   attached, detachment and subsequent cleanup. Compare guest interfaces
   and ownership records before and after each refusal. Verify actual
   isolation separately. The original empty-bridge tests do not cover this.
6. Record exact revision, platform, allowed and denied tests, observed
   cleanup and remaining exceptions. Obtain independent approval for any
   P360 rollout with recovery access and bounded rollback.

## Normal operation on P360

Use systemd for routine administration. On an authorized P360 console,
inspect the unit and run the verification-only reload while active.

```sh
systemctl status automation-lab-network.service --no-pager
systemctl is-enabled automation-lab-network.service
systemctl reload automation-lab-network.service
journalctl -u automation-lab-network.service -n 30 --no-pager
```

Confirm `verify successful` for this invocation. If the unit is inactive
or verification fails, investigate before starting or restarting it.
A restart tears down the network and recreates it. Drain clients and
confirm that no guest ports remain first.
Do not run manual lifecycle mutations alongside systemd.


The unit orders startup after networking and system sysctls. Ordering
does not guarantee dependencies succeeded. Never add a guest autostart
dependency without a separate review. The oneshot unit stays active after
startup. Starting an active unit can be a no-op. Reload calls verify only.
The helper's repeated start verifies observed state and refuses drift.
An active unit alone is not proof of healthy networking.

The helper validates persisted identities before
start, verify or stop. Invalid JSON or incomplete or mistyped identities
must produce an "Invalid ownership marker" refusal without a traceback
or changes to resources. Partial in-memory startup cleanup is separate.

A root-private marker in /run records namespace device and inode, bridge
index and veth indices. A nonblocking lock serializes this helper only.
It cannot exclude external administrators. Use a quiet maintenance window.
Drain clients before stopping. Process enumeration does not exclude
open namespace file descriptors. No client is killed automatically.

On failure, stop dependent work. Review the unit journal, ownership marker,
namespace handle, processes, routes, port membership and both peer indices.
Failed startup attempts scoped cleanup only while identity is known.
An interrupted operation, partial creation before identification, stale
marker or conflicting resource may require manual recovery. Never adopt
or delete by name alone. A failed stop may leave resources even if the
unit is inactive. Resolve conflicts under owner review before retrying.

## Authorized recovery

Stop on lost management access, unexpected routing or membership, changed
artifact identity or failed verification. Use a recovery console as needed.
Confirm the approved rollback target and compare installed files against
the [deployment hashes](../docs/homelab-v2/phase-3-network-validation.md).
The original timers and scripts under `/run` are transient.

- **C to B.** Drain clients. Check the unit, drop-ins and enablement link.
  Remove only the matching enablement link, stop the service and verify
  teardown. Remove only the matching unit and run `systemctl daemon-reload`.
  With systemd management removed, use the verified manual helper below
  to restore Stage B. Confirm the namespace, pair and route.
- **B to A.** Only after removing service management, drain clients and
  invoke the same helper with `stop`. Verify the marker, namespace and
  pair are gone before removing the matching helper. Preserve the bridge
  and IPv6 policy.
- **A to the original bridge.** Only with separate authorization and an
  empty bridge, remove the matching policy and restore the previous
  per-interface value of zero. Preserve the ifupdown2 fragment.

Manual Stage B restoration only, after the C to B checks above:

```sh
/usr/bin/python3 -I /usr/local/sbin/automation-lab-network.py start &&
    /usr/bin/python3 -I /usr/local/sbin/automation-lab-network.py verify
```

Stop on any refusal. Recheck fresh management access, routes, backup
connectivity and existing guests after recovery. A Git revert cannot
undo live changes.

