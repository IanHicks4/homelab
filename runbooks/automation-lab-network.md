# P360 automation network · 3.3B.2a

**Draft candidate.** [Bridge reconciliation #108](https://github.com/IanHicks4/homelab/pull/108) has merged.
The last observed live vmbr2 had a link-local IPv6 address and no ports.
The candidate has no P360 validation or deployment authorization.
Do not attach a guest, install a relay or grant Codex access in this stage.

## Ownership and intended layout

| Source | Future P360 destination | Owner and mode |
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
Before guest use require separate firewall design and deny tests for
P360, namespace input, LAN, backup peers, IPv6 and internet paths.
This version deliberately requires an empty bridge before creation and
only al-host during verification. Review explicit guest port handling
before any tap attachment. Do not relax the check to arbitrary members.

## Review without privileges

From the repository root use these checks. The tests replace process and
network operations with in-memory doubles and private temporary files.

```sh
python3 -IB tests/network/test_automation_lab.py -v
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
on bridge creation unverified.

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

## Further validation gate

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
5. Record exact revision, platform, allowed and denied tests, observed
   cleanup and remaining exceptions. Obtain independent approval for any
   P360 rollout with recovery access and bounded rollback.

## Operating and recovery model

The unit orders startup after networking and system sysctls. Ordering
does not guarantee dependencies succeeded. Never add a guest autostart
dependency without a separate review. The oneshot unit stays active after
startup. Starting an active unit can be a no-op. Reload calls verify only.
The helper's repeated start verifies observed state and refuses drift.
An active unit alone is not proof of healthy networking.

After that baseline, the helper validates persisted identities before
start, verify or stop. Invalid JSON or incomplete or mistyped identities
must produce an "Invalid ownership marker" refusal without a traceback
or changes to resources. Partial in-memory startup cleanup is separate.
The revised guest scenarios require a fresh run before acceptance.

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

For authorized rollback, drain users, verify ownership, stop the namespace
service and verify the pair and namespace are gone. Remove only matching
candidate artifacts, restore prior unit enablement and reload unit metadata.
Restore the prior vmbr2 IPv6 policy and value only if separately approved
and the bridge is still empty. Recheck management, routes, existing guest
health and backup connectivity. Preserve vmbr2 and its original fragment.
A Git revert cannot undo live changes.
