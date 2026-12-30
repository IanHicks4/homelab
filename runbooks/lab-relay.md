# Restricted P360 SSH relay

The owner verified [backup relay recovery after a cold boot](../docs/homelab-v2/phase-3-network-validation.md#p360-cold-boot-and-backup-relay-recovery) on December 29, 2026. The guard, listener and backup path are deployed. The automation connector is pending. See [grant 16](../docs/homelab-v2/net-03-access-matrix.md#relay-exception-under-review) for the intended access boundary.

The owner [closed NET-03a with residual checks](../docs/homelab-v2/phase-3-network-validation.md#net-03a-owner-acceptance) on December 30, 2026. AUT-01 remains open. The procedures below require separate owner approval, console recovery and a preserved working owner session. Do not repeat installation against active resources.

## Trust boundaries

The [standalone configuration](../configs/proxmox/p360/ssh/sshd_config.relay)
belongs at `/etc/ssh/sshd_config.relay`. The [unit](../deploy/systemd/lab-relay.service)
belongs at `/etc/systemd/system/lab-relay.service`. Both are root:root 0644.
Use a separate foreground daemon without includes, a shared PID file or
socket activation. Never load these rules into administrative SSH.
Verify all parent directories, system SSH rc files and unit overrides
are trusted, root-controlled and free of unexpected links or ACLs.

| Login | Required root-owned executable | Destination contract |
|---|---|---|
| codex-relay | /usr/local/sbin/codex-relay-dispatch | Existing dispatcher and connector in backup-lab-access, only backup-validation-01 and backup-target-01 on TCP 22 |
| automation-relay | /usr/local/libexec/lab-relay/automation | Separate dispatcher in automation-lab-access, one owner-approved fixed guest on TCP 22 |

The backup command reuses the owner-reported dispatcher. Preserve its
connector and sudo policy. The automation account and command remain
proposals. Review the automation connector separately.
Do not install the guest substitutes. Missing executables prevent usable
sessions but do not fail sshd syntax checks. Keep authorization absent
until each path is verified. Require exact whole-string selectors from
SSH_ORIGINAL_COMMAND, reject empty and unknown input, never evaluate it
as shell code and never accept client-supplied hosts or ports. Review any
privileged connector for fixed arguments and namespace selection. No
general sudo or writable code, shell startup files or home directories.

Use distinct unprivileged local accounts with a trusted noninteractive
command-capable shell such as /bin/sh. ForceCommand runs through that
shell. Preserve the existing password lock. The relay requires
`AuthenticationMethods publickey` with password and keyboard-interactive
authentication explicitly disabled. `UsePAM yes` adds PAM account and
session processing. The independent daemon still depends on the host
sshd PAM stack. Review its includes, environment sources, session hooks
and expiry policy. Keep user-controlled startup files out of the execution
path. Do not unlock the account or relax PAM on failure.

## Change 9A backup namespace persistence

**Deployed and cold-boot verified in Changes 9B and 10.** Both backup paths work
through TCP 2222. The existing connector enters `backup-lab-access` and
runs `socat STDIO TCP4:<approved-guest>:22,connect-timeout=10`. It cannot
create the namespace. The persistent ifupdown2 bridge fragment
`/etc/network/interfaces.d/backup-lab` brings up vmbr1 without physical
ports, with STP off and a two-second forward delay. Leave it untouched.
See the [owner baseline and validation limits](../docs/homelab-v2/phase-3-network-validation.md#change-9a-backup-namespace).

### Stage without activation

With separate owner approval, use a protected P360 root console. Record
the working topology, routes (all tables), guest
ports, current relay access and management access. Check for competing
startup mechanisms, existing units, overrides, paths and symlinks. Stop on
conflict. Verify the two reviewed files from the repository root against
the approved revision and preserve prior state. Require trusted parents,
isolated system Python 3, iproute2, sysctl and writable /run. Check the
unit graph and drop-ins. Stop before installation if another unit could
start this service on the current boot.

The helper expects an independent, up, addressless Linux bridge with
STP off and its existing IPv6 disable setting active. Confirm that policy
will apply at bridge creation. Confirm only VM 150/151 ports belong there.
The candidate recognizes tap devices named tap150iN or tap151iN and
firewall veth ports named fwpr150pN or fwpr151pN, where N is a decimal
interface index. These are assumed naming patterns. Verify actual types,
names and peer destinations with the owner before staging. Names cannot
prove isolation. Reject host routes overlapping 10.50.10.0/24 except
the default route. Require no per-namespace /etc/netns overrides.

```sh
install -o root -g root -m 0644 scripts/network/backup-lab-network.py /usr/local/sbin/backup-lab-network.py
install -o root -g root -m 0644 deploy/systemd/backup-lab-network.service /etc/systemd/system/backup-lab-network.service
systemd-analyze verify /etc/systemd/system/backup-lab-network.service
systemctl daemon-reload
systemctl enable backup-lab-network.service
systemctl is-enabled backup-lab-network.service
systemctl show backup-lab-network.service -p ActiveState -p After -p Before -p DropInPaths
```

Stop on any failure. Require enabled and inactive with unchanged live
namespace and veth identities. [Enablement](https://www.freedesktop.org/software/systemd/man/latest/systemctl.html)
without `--now` stages the next multi-user boot. Do not start, restart,
reload or invoke the helper against the current unmanaged namespace.
No marker should exist for it.

### Cold boot and ownership

During a separately authorized cold boot, volatile links, namespace
handles and /run state should start clean. The oneshot orders after
networking.service and systemd-sysctl.service and before pve-guests.service.
[Ordering](https://www.freedesktop.org/software/systemd/man/latest/systemd.unit.html)
applies when those jobs are queued. It cannot guarantee bridge readiness
or prevent guest startup on failure. There is no dependency on automation,
the listener or the guard. A healthy listener can still have a broken
backup path. Hold backup use until both connectors pass owner checks.

```sh
systemctl status backup-lab-network.service --no-pager
journalctl -b -u backup-lab-network.service --no-pager
systemctl reload backup-lab-network.service
ip -br link show master vmbr1
ip -n backup-lab-access -br address
ip -n backup-lab-access -4 route show table all
ip -n backup-lab-access -6 route show table all
```

Require active (exited) and successful verification. Recheck both guest
identities through the approved relay, namespace forwarding and IPv6,
unchanged guest ports, firewall defaults, host routes, administration and
automation access. Preserve sanitized evidence outside Git.

Helper start on owned state and service reload verify without rebuilding.
A nonblocking lock serializes this helper. The private 0600
`/run/backup-lab-network.json` records bridge index, namespace device and
inode and reciprocal veth indices. Stop checks topology and ownership,
refuses namespace processes and removes only the pair, namespace and
marker. Drain clients first. Open file descriptors and concurrent external
changes are outside this protection. Failed creation attempts scoped
cleanup using identified resources. Interruptions and unidentified or
changed objects can require manual reconciliation. Never fabricate a marker.

### Recovery after failed initialization

Use only with maintenance approval after the cold boot. Inspect the
journal, unit state, /run marker and namespace handle, both link names,
bridge membership and routes. Disable future starts with
`systemctl disable backup-lab-network.service`. Ensure the service is
inactive or failed and no job or other manager can race recovery. If the
topology is already correct, preserve it. For partial resources stop and
establish ownership before owner-directed cleanup. Preserve any unrelated ports and
verify both peer indices and namespace identity. Never delete by name
or overwrite an existing namespace. Do not change vmbr1 to force recovery.

For a clean absence of resources, after confirming the bridge and route
prerequisites above, run this manual fallback as root in Bash. It leaves
the result unmanaged. Stop on failure and inspect any partial state.

```bash
(
    set -eu
    ns=backup-lab-access
    for path in /run/netns/"$ns" /run/backup-lab-network.json /etc/netns/"$ns" /sys/class/net/bl-{host,ns}; do
        [[ ! -e $path && ! -L $path ]] || exit 1
    done
    ip netns add "$ns"
    ip link add bl-host type veth peer name bl-ns netns "$ns"
    sysctl -w net.ipv6.conf.bl-host.disable_ipv6=1
    ip netns exec "$ns" sysctl -w net.ipv4.ip_forward=0 net.ipv6.conf.all.forwarding=0 \
        net.ipv6.conf.default.disable_ipv6=1 net.ipv6.conf.all.disable_ipv6=1
    ip link set bl-host master vmbr1
    ip -n "$ns" addr add 10.50.10.30/24 dev bl-ns
    ip -n "$ns" link set lo up
    ip -n "$ns" link set bl-ns up
    ip link set bl-host up
    ip -n "$ns" -br address
    ip -n "$ns" -4 route show
    ip -n "$ns" -6 route show table all
    ip netns exec "$ns" sysctl net.ipv4.ip_forward net.ipv6.conf.all.forwarding net.ipv6.conf.all.disable_ipv6
)
```

Require loopback and both peers up, only the connected 10.50.10.0/24
route via bl-ns, no IPv6 routes, forwarding zero and IPv6 disabled.
Repeat the owner connectivity and isolation checks. Manual recovery lasts
only until teardown or reboot. Keep the service disabled pending review.

### Backup namespace rollback

Before activation, disable without stopping and remove only the matching
staged files, then run `systemctl daemon-reload`. Preserve the unmanaged
topology. After activation, plan an interruption and drain connector
clients. Disable the service, stop it and verify owned resources are gone
before removing the files. On refusal preserve the evidence and remaining
resources for owner review. Restore the previous files if applicable,
reload systemd and use the clean manual fallback if access is needed.
Recheck both paths. Never tear down vmbr1 or other bridge members.

## D5.5 ingress guard candidate

The owner observed that P360's iptables INPUT visits ts-input before
PVEFW-INPUT and that ts-input accepts tailscale0 traffic. A later PVE
rule alone cannot enforce this restriction. The independent inet input
chain runs at −10 before conventional filter priority 0. Only incoming
TCP 2222 on `tailscale0` from `100.84.204.79` to `100.91.173.7` passes
the first counter. All other incoming TCP 2222 hits the drop counter,
including LAN, loopback and IPv6. This reserves that port across the host.
Unrelated traffic follows policy accept. Later filters can deny an accept
and cannot reverse a drop. Interface name matching works before the link
exists. This relies on Tailscale's address attribution and does not
authenticate a user. [Netfilter manual](https://netfilter.org/projects/nftables/manpage.html)

### Ownership and lifecycle

Use these root-owned 0644 files with trusted parents only after separate
live approval. Never install a file from tests on P360.

| Repository source | Destination |
|---|---|
| [Rules](../configs/proxmox/p360/nftables/lab-relay.nft) | `/etc/lab-relay.nft` outside distribution autoload directories |
| [Lifecycle helper](../scripts/network/lab-relay-guard.py) | `/usr/local/sbin/lab-relay-guard.py` |
| [Static guard unit](../deploy/systemd/lab-relay-guard.service) | `/etc/systemd/system/lab-relay-guard.service` |

The listener's [BindsTo and After](https://www.freedesktop.org/software/systemd/man/latest/systemd.unit.html)
pull in the guard, wait for success and reverse shutdown order.
[Type=oneshot and RemainAfterExit](https://www.freedesktop.org/software/systemd/man/latest/systemd.service.html)
make repeated starts a no-op. The helper checks a reviewed SHA-256 pin
and runs `nft -c` on the same bytes it submits in one exclusive-create
batch. Review and update the pin with every intentional rules change.
Even an empty existing table blocks startup. No reload or live delete/add
sequence is supported. For replacement, stop the listener and guard,
verify removal, stage the matched files and repeat startup. Expect a
relay interruption and counter reset.

The helper records the stateless listing including handles under
`/run/lab-relay-guard/` (0700). Each listener start checks that record.
Guard shutdown checks it again and deletes only the matching table by
handle. Missing state, changed rules, an unsupported listing format or
a partial setup can require manual recovery. Leave unknown tables intact,
keep the listener stopped and obtain owner review before reconciliation.
Serialize changes with other firewall managers. These checks cannot
prevent concurrent privileged edits. A oneshot cannot detect unexpected
rule removal while SSH is running. Stop the listener immediately on drift,
including after a firewall reload, and revalidate before restart.

### Separately approved startup

1. Under console protection with a working owner session, repeat the
   port, address, route and firewall inventory. Require an unused table,
   Python 3, nft with check, handle and stateless listing support, and
   kernel inet filtering. Preserve prior files and firewall evidence.
   Never enable nftables.service, flush the ruleset or edit managed chains.
2. After the provisioning gates below, verify both units, run
   `nft -c -f /etc/lab-relay.nft` and `systemctl daemon-reload`. Start
   `lab-relay-guard.service` and inspect `nft -a list table inet lab_relay`.
   Check hook, priority, tuple, counters and fallback before an approved
   `systemctl start lab-relay.service`. Starting the listener alone also
   pulls in the guard. Enable only the listener after separate acceptance.
3. Verify the exact socket, owner recovery, later firewall behavior,
   allowed and denied paths and counter deltas. Recheck after PVE and
   Tailscale rule refresh and a separately approved cold boot. Require
   separate grant and alias approvals. Keep administrative access isolated.

## Provisioning gates for an approved change

1. Confirm the [inventory](../inventory/ips.md), interface, address ownership,
   free provisional TCP 2222, local bind policy and package versions. Save
   prior files, modes, aliases, policy and administrative access tests
   privately until owner acceptance. Reject collisions. An address bind
   alone cannot filter ingress interfaces. Require reviewed firewall and
   Tailnet restrictions to codex-lab only. Keep TCP 22 and 8006 denied.
2. With separate administrative approval, plan explicit
   `DenyUsers codex-relay automation-relay` on every administrative SSH
   path. Reconcile existing rules, keys, Includes and Match blocks.
   Verify syntax, effective policy, fresh owner access and both actual
   denials under console protection. Coordinate with backup migration
   if restoring the legacy TCP 22 aliases.
3. Generate a dedicated host key locally as root only after verifying
   the new path is unused. Never copy the administrative host identity.

   ```sh
   (
       set -eu
       umask 077
       mkdir -m 0755 /etc/ssh/lab-relay
       cd /etc/ssh/lab-relay
       mkdir -m 0755 authorized_keys
       ssh-keygen -q -t ed25519 -N '' -f host_ed25519
       chmod 0600 host_ed25519
       ssh-keygen -lf host_ed25519.pub
   )
   ```

4. Compare the fingerprint through an independent trusted owner channel.
   Pin the verified public key under `[100.91.173.7]:2222` in a dedicated
   client known-hosts file. Pin each downstream guest separately. Require
   StrictHostKeyChecking yes, IdentitiesOnly yes, BatchMode yes and
   IdentityAgent none for each hop. Use a fixed ProxyCommand invoking
   the transport alias and approved literal selector. Only the outer
   guest client uses the downstream private identity. Keep private keys
   off the relay except its own host key.
5. Stage only approved distinct transport public keys in root:root 0644
   files named exactly for the logins under the new authorized_keys
   directory. Require `restrict` and a verified source `from=` constraint.
   Verify the source observed by sshd independently. The offline tests
   exercise both plain keys and these two options together.

## Validation and fault handling

After separately approved staging, verify the unit and configuration.
Confirm Debian's root-owned 0755 privilege separation directory /run/sshd
exists for standalone checks. The unit creates it if missing and leaves
it in place for other SSH services.

```sh
systemd-analyze verify /etc/systemd/system/lab-relay.service /etc/systemd/system/lab-relay-guard.service
/usr/sbin/sshd -t -f /etc/ssh/sshd_config.relay
for user in codex-relay automation-relay root; do
    /usr/sbin/sshd -T -f /etc/ssh/sshd_config.relay -C "user=$user,host=codex-lab,addr=100.84.204.79"
done
systemctl status lab-relay.service --no-pager
journalctl -b -u lab-relay.service -n 40 --no-pager
ss -lntp 'sport = :2222'
```

Verify UsePAM yes, only the two allowed users, correct forced paths, publickey only,
no PTY, user rc, environment, forwarding or tunnels and exactly one
100.91.173.7:2222 endpoint. Check an actual admin account too. Effective
configuration does not establish authentication outcomes. Review
daemon-reload and initial manual start before enablement. Test both
backup identities first, with fresh owner sessions and denied admin,
cross-lab and forwarding checks. Independently validate other sources,
LAN, IPv6, adjacent ports and a cold boot before acceptance.

Ordering after tailscaled does not guarantee address readiness.
Type=exec confirms execution only. Check the socket and a pinned client.
A failed bind exits and systemd retries at five-second intervals with
six starts allowed per 120 seconds. Persistent failure exhausts the
burst. Check the address, port conflict, journal, key permissions and
syntax before an approved `systemctl reset-failed lab-relay.service`
and `systemctl start lab-relay.service`. Never substitute a wildcard.
For failed authentication check account expiry, key ownership, source
address and PAM account denials in the SSH journal. Check PAM session
open and close records for both users. A successful public-key check
alone cannot establish session health. Keep diagnostic stderr separate
from the transport. Stop on any unsolicited stdout or broken stream.
For an authenticated refusal check selector and connector logs. For a
host-key mismatch stop and verify independently. Check namespace health
and both SSH hops separately if downstream banner exchange times out.

## Rollback

Stop on unexpected exposure, identity mismatch, owner access loss,
wrong dispatch, failed isolation or restart exhaustion. From recovery
access withdraw the approved new grant and stop and disable only
lab-relay.service. Verify no listener remains on TCP 2222. Then run
`systemctl stop lab-relay-guard.service`, confirm only inet lab_relay
disappeared and compare unrelated firewall state with the baseline.
If cleanup fails, preserve the remaining table for owner review. Restore
saved aliases, policy and any separately changed administrative files
under their own recovery plan. Validate syntax before any approved
reload. Quarantine new authorization files and host key privately,
restore prior files and run daemon-reload. Check fresh owner SSH and
web access, existing namespace health, management denials and both
backup paths. Preserve evidence and report discrepancies. The prior
[backup timeouts](../docs/homelab-v2/phase-3-network-validation.md#relay-dependency-check)
may return. Rollback cannot establish recovery.

## Offline reproduction

Run only the driver as an ordinary user under the [isolated QEMU
procedure](automation-lab-network.md#disposable-ubuntu-validation).
Review local changes first. Never run guest scripts directly on the host.

```sh
bash -n tests/network/relay.sh
python3 -IB tests/network/qemu_lab.py relay
```

The relay scenario gets 20 minutes including a second kernel boot.
The guest disables its stock SSH socket and service. Inside loopback,
192.0.2.10 substitutes for the inventory address after an original
configuration check. Separate sshd processes model administration on
.20 and guests on .11, .12 and .13. The [fixture](../tests/network/relay_fixture.py)
copies raw bytes for exact synthetic selectors only. Each downstream
server authenticates a separate guest key and returns its fixed name.
No Tailscale, namespace entry, real connector, sudo policy, firewall,
guest workloads or production keys participate. Ubuntu cloud-init and
synthetic address ordering cannot establish Debian Proxmox service
dependencies, package defaults, account eligibility or boot behavior.

### Guard validation · 2026-12-29 UTC

Run `python3 -IB tests/network/qemu_lab.py guard` as an ordinary user.
This explicit scenario uses the pinned Ubuntu 24.04.5 image with nftables
1.0.9. The existing Debian base lacks nft. The guest used a veth named
tailscale0 and one client namespace with synthetic addressing, no external
NIC, and wildcard sockets for the packet tests. The original `relay` and
`debian` scenarios use a [loopback-only helper](../tests/network/loopback_guard.py)
in the guard unit because their required TCP 2222 connections use loopback.
They retain their original checkpoints and exercise no real guard rules.
The `all` selection is unchanged.

| Check | Observed in one offline boot |
|---|---|
| F1 | nft check and both unit verifications passed. Starting twice preserved the listing and handles. Restart succeeded before the interface existed. |
| F2 | Approved tuple connected. Guard and later accept counters each increased by three packets. |
| F3 | Wrong source, destination, IPv6, loopback and renamed interface each timed out and added one guard drop. Later counters stayed unchanged. |
| F4 | TCP 2223 connected without changing guard counters. A source-port-specific later drop blocked an otherwise permitted connection. Both guard accept and later drop counted it. The separate priority-zero table retained its structure and handles. |
| F5 | The candidate SSH service bound with a synthetic key. Its stop hook still saw the table when stopping the guard. Both socket and table then disappeared. Invalid configuration and an empty foreign table each prevented startup. The foreign table and neighbor survived unchanged until fixture teardown. |

The driver removed the overlay and seed and verified the Ubuntu SHA-256
before and after. Packet counts describe this run only. The fixture
does not model Tailscale identity, PVE rules or a production firewall reload.

## D5.4 Debian compatibility · 2026-12-29 UTC

Run `python3 -IB tests/network/qemu_lab.py debian` as an ordinary user
on codex-lab. Both `debian` and `automation-relay` explicitly select Debian. `all` still runs
the Ubuntu scenarios. The guest has loopback only, a private temporary
overlay and a 15-minute limit. It uses the same relay configuration, unit
and synthetic dispatcher as the Ubuntu fixture. Keep serial logs outside Git.

### Image verification

The owner accepted [Debian's current cloud image verification method](https://cloud.debian.org/images/cloud/)
only for this disposable validation of Debian 13 generic amd64 release
`20261217-2695`. Independent artifact signatures were unavailable.
This acceptance does not extend to other artifacts or production.

- Downloaded [SHA512SUMS](https://cloud.debian.org/images/cloud/trixie/20261217-2695/SHA512SUMS) directly from Debian over HTTPS.
- The [versioned image](https://cloud.debian.org/images/cloud/trixie/20261217-2695/debian-13-generic-amd64-20261217-2695.qcow2) returned HTTP 302.
  After explicit owner approval, fetched the [exact mirror file](https://chuangtzu.ftp.acc.umu.se/images/cloud/trixie/20261217-2695/debian-13-generic-amd64-20261217-2695.qcow2)
  directly. TLS certificate checks remained enabled and automatic redirects
  were disabled throughout.
- Required one exact filename match in the manifest and verified it with
  `sha512sum --strict -c`. Stored the base at
  `~/labs/aut01-validation/images/20261217-2695/debian-13-generic-amd64-20261217-2695.qcow2`
  with mode 0444. The driver checks this pinned SHA-512 before and after execution.

```text
9f1a8c1fbca490070086a4c815400a9e6da6815aabe14cc855f295177feb51b4d24eb88beeafcd8979231f7b0571b03cea264aa4a1c4eb8e18fcbcf8fb953c96
```

### Guest and evidence boundaries

The Debian scenario masks the guest serial login for this boot to keep
the test's serial output available during cloud-final. With no NIC or
virtual socket device, the image reported a network-online timeout and
an AF_VSOCK lookup failure in systemd-ssh-generator. The dedicated
listener uses TCP on guest loopback. Leave the guest offline.

The first attempt stopped at an overly specific version display check.
The guest now checks the Debian server package version. The next guest
script stopped when the serial login appeared after D1. The agent
terminated that disposable QEMU process by matching its workspace and
serial log. A third attempt passed D1–D4 and drained the relay processes, but
the session counter expected a space after the login. Debian appended
`(uid=…)` directly. The counter now matches the whole login at a word
boundary. Each incomplete run failed result validation, removed its
temporary workspace and verified the unchanged base digest.

### Compatibility evidence

The final run passed D1–D6 in order in one boot on December 29 UTC.

| Check | Observation |
|---|---|
| D1 · Platform | Debian 13 trixie, openssh-client and openssh-server `1:10.0p1-7+deb13u4`, libpam0g and libpam-modules `1.7.0-5`, systemd and libpam-systemd `257.13-1~deb13u1`, cloud-init `25.1.4-1+deb13u1`. |
| D2 · Policy | The unit and original configuration validated. Effective settings retained the allowlist, separate forced commands, PAM, public-key-only authentication and restrictions on forwarding, PTY, startup and environment. Only the listener address changed in the guest copy for loopback execution. |
| D3 · Lock | The synthetic account used /bin/sh, an empty root-owned 0755 home, no lingering and a locked password. The restricted key reached both backup selectors. Password and keyboard-interactive clients received publickey-only refusals. |
| D4 · Account | Expiry produced exit 255, empty stdout and explicit pam_unix and PAM account denials. Clearing only expiry restored both paths with the lock intact. |
| D5 · Sessions | Four pam_unix opens and four closes through D4. The user manager started and stopped. The runtime directory and relay processes disappeared and the manager was inactive after 11 one-second waits, then 12 after the stream checks, within the 60-retry limit. |
| D6 · Streams | Both `validation` and `target` matched their direct 41-byte SSH greetings through EOF. Nested SSH returned each exact selector plus newline. Both stages had empty stderr. The lock remained and the listener stopped. |

Stock Debian used pam_unix account and session processing, optional
pam_systemd, pam_motd and pam_env including /etc/default/locale without
explicit user_readenv enablement. These settings agree with the owner's
P360 observations. Neither MOTD nor environment handling added visible
stream output. The test did not compare individual environment values.
The driver verified the read-only base again and removed the overlay and
seed. Live P360 PAM side effects and the real connector remain untested.

## D5.2 PAM and dispatcher validation · 2026-12-26 UTC

The candidate now uses `UsePAM yes` and forces the owner-reported backup
dispatcher directly. The automation command and systemd retry policy
are unchanged. The [owner's discovery](../docs/homelab-v2/phase-3-network-validation.md#d52-relay-authentication-compatibility)
covers P360 OpenSSH 10.0p1. The disposable Ubuntu 24.04.5 image supplied
OpenSSH 9.6p1 and libpam-modules 1.5.3-5ubuntu5.7. The guest used its
stock SSH PAM rules throughout.

The guest verified public-key-only authentication and a leading lock
marker without printing shadow data. Both backup selectors succeeded
after locking the account. Password-only and keyboard-interactive-only
requests were denied. Setting a past account expiry produced an explicit
pam_unix account expiration and PAM access denial. Automation remained
available. Clearing only the expiry restored backup access. The lock
remained in place through the restricted-key and recovery exercises.

Ubuntu's SSH PAM file included common-account and common-session,
pam_nologin, pam_motd and pam_env. The guest also started per-user
systemd managers. Review PAM environment handling and user service
startup paths on the target, including any user-writable overrides.
The owner observations do not establish which modules or session
side effects P360 has. Require separate Debian testing of account
eligibility, session cleanup, stream integrity and both actual selectors.

The relay journal recorded pam_unix session opens and closes for both
identities. For each of `validation`, `target` and `test`, the guest compared
the direct SSH greeting through EOF with the forced command's stdout.
Each matched all 43 bytes with zero stderr bytes. A separate nested SSH
request returned exactly the expected destination name and newline.
Negative requests required empty stdout and the expected stderr diagnostic.
Pin removal and wrong downstream keys still failed independently. The
byte pump models selector dispatch only. Neither host credentials nor
the installed backup connector participated.

D5.2 passed 32 ordered checkpoints including a second kernel boot.
The two temporary dispatcher path checks from D3.1 were removed.
The new stream and PAM session checks cover all three selectors and
both identities respectively. The lock check now requires success,
the public-key-only check covers both disabled methods and the expiry
test requires a PAM journal denial. Runtime address restoration worked
without restart. Six failed binds exhausted the unchanged start limit
and required manual recovery after address restoration.

## Original D3 disposable results · 2026-12-25 UTC

Ubuntu 24.04.5 supplied OpenSSH client and server 9.6p1-3ubuntu13.20
and systemd 255.4. The initial run stopped at a harness error because
journalctl interpreted a combined flag as a boot descriptor. The rerun
used separate flags and made shutdown independent of journal diagnostics.

| Check | Observed result on the fresh overlay |
|---|---|
| Configuration | Unit verification and sshd syntax passed. The two logins selected different forced paths. Root, operatorlab and an absent user resolved to /bin/false outside the allowlist. |
| Startup | Bind failed without the address. After address addition systemd recovered automatically. Only .10 on TCP 2222 listened there. Repeated operations passed. Missing host key and bad configuration each blocked startup. |
| Permitted paths | Both backup selectors and the automation selector returned their own downstream identities. Admin and both relay roles passed before and after denial tests. |
| Trust and authentication | Removing either tested pin triggered host verification failure. Downstream rejected a transport key and a different guest key. Relay rejected operatorlab, root, absent, invalid and swapped keys. Admin rejected both relay accounts with valid keys. |
| Authorization | Empty, arbitrary, address and cross-lab requests returned dispatcher status 64. Forced PTY, direct TCP and remote TCP forwarding received explicit OpenSSH refusals. |
| Reboot | A second kernel boot ID, enabled service, exact listener, clean stop and ordered completion markers passed. The base SHA-256 matched before and after. |
| Coverage limits | Agent, Unix socket, X11, tunnel and user startup restrictions checked in effective policy only. See D3.1 below for offline retry exhaustion and address withdrawal. Live recovery remains untested. |

## Historical D3.1 dispatcher comparison

The owner reports that P360 uses `/usr/local/sbin/codex-relay-dispatch`
to read `SSH_ORIGINAL_COMMAND` and invoke the fixed sudo-approved
`/usr/local/sbin/codex-relay-connect` for exactly `validation` and
`target`. D3.1 temporarily substituted that dispatcher path for
`/usr/local/libexec/lab-relay/backup` inside the guest. Both backup
selectors passed with the fixture. Empty, cross-lab, arbitrary and
extra-argument requests were denied. D5.2 selects the existing path
directly. The fixture never invokes sudo or the installed connector.

Before promotion verify root ownership and modes, the actual command
and argument allowlist, sudoers, namespace entry, fixed destination
mapping and byte-stream integrity with both approved guest identities.

## Historical D3.1 offline observations · 2026-12-25 UTC

The relay scenario passed all 32 ordered checkpoints on the same pinned
Ubuntu image, including the original 20, a second kernel boot and clean
stop. Neither the candidate unit nor its repository configuration changed.

### Account eligibility

With UsePAM no, the Ubuntu guest accepted the synthetic account with
the original `*` password field for public-key login. A password-only
client received only publickey as an available method and sent no
password. Locking that disposable account with usermod -L blocked
the same key. Separately, setting an expiration date in the past
blocked it too. Automation still worked during each refusal. Restoring
the original synthetic state after each test restored backup access.

These are account eligibility checks with constant key material. Do not
infer Debian Proxmox eligibility from Ubuntu or a password-status label.
Have the owner verify the effective policy, account lock and expiry
semantics, trusted shell and actual public-key login on the target
distribution. Never publish shadow contents. The owner subsequently approved
the D5.2 PAM revision while retaining the lock.

### Source and command restrictions

With plain keys both roles reached their own dispatcher from both
192.0.2.30 and 192.0.2.31. The guest then installed
`restrict,from="192.0.2.30"` in the separate account files.
Both roles succeeded from .30, including both backup destinations.
The same keys from .31 and swapped keys from .30 failed public-key
authentication. Empty, unknown and cross-lab commands still reached
the appropriate refusal, and PTY, direct and remote TCP forwarding
remained denied. The key options supplement the independent daemon
checks. This exercise does not establish Tailnet source attribution.

### Address withdrawal during operation

Removing the guest's 192.0.2.10 address left the same active process
and only its original TCP 2222 socket. A fresh proxied backup request
failed at the first hop with `Network is unreachable`. Administrative SSH
still succeeded. Re-adding the same address restored backup and automation
access with the original PID and socket. No manual restart was needed.
Check the address and a fresh pinned end-to-end request alongside unit
and socket state. Existing session survival and Tailscale interface
replacement remain untested.

### Missing address at startup

The unmodified unit ran with a five-second restart delay, burst of six
and 120-second interval. With the address absent for about 122 seconds,
the guest checked for TCP 2222 listeners roughly once per second and found
none. Monotonic journal offsets below are measured from the first failed
bind. These timings include startup overhead on TCG.

| Elapsed seconds | Guest observation |
|---|---|
| 0.00, 5.71, 11.47, 17.22, 23.02, 28.94 | Six sshd bind failures on the designated address |
| 34.21 | systemd rejected the next start with `Start request repeated too quickly` |
| After the interval | ActiveState=failed, Result=exit-code, NRestarts=6 |
| 12 seconds after address restoration | Same failed state, no listener, connection refused |
| After reset-failed and start | Exact listener restored, both relay roles and administrative control passed |

The interval limits the rate of starts. Its expiry did not schedule
another start. Check the journal as well as Result when diagnosing
exhaustion. Keep the manual recovery procedure above pending owner
review of acceptable startup delay and recovery expectations.

## AUT-01 Phase 3.3G.1 automation relay candidate (undeployed)

Repository review only. Account, transport credential, policy and connector
installation require separate owner approval, as do integration and acceptance.
The December 30 owner report describes VM 160 and its firewall as installed.
Guest authentication through this path and packet enforcement remain unverified.
Neither AUT-01 nor Phase 3.3 is complete.

| Candidate | P360 destination | Owner and mode |
| --- | --- | --- |
| [Dispatcher](../scripts/network/automation-relay.py) | `/usr/local/libexec/lab-relay/automation` | root:root 0755 |
| [Connector](../scripts/network/automation-connect.py) | `/usr/local/libexec/lab-relay/automation-connect` | root:root 0755 |
| [Policy](../configs/proxmox/p360/sudoers/automation-relay) | `/etc/sudoers.d/automation-relay` | root:root 0440 |

### Transport and privilege boundary

The existing forced command runs as automation-relay. Only the literal
`automation` selects the connector. Rejection returns 64. The dispatcher
replaces itself with `/usr/bin/sudo -n -- /usr/local/libexec/lab-relay/automation-connect`
with an empty environment. No client text enters argv. Sudo relays the
command status or fails noninteractively. Keep diagnostics on stderr.

[Debian 13 sudoers(5)](https://manpages.debian.org/trixie/sudo/sudoers.5.en.html)
allows arbitrary arguments when only a command path is listed. The trailing
`""` restricts this grant to zero arguments. The connector separately rejects
any extra argv element with 64, including an empty one. The host field ALL
applies only where installed. Install solely on P360. The sole run-as pair
is root:root. NOPASSWD covers only this command. NOSETENV, environment
reset, cleared keep/check lists and fixed PATH limit environment inheritance.
Review effective defaults, PAM environment, command logging and all other
grants before enabling access. Stop if callers can influence privileged
execution, capture stream contents via I/O logging or obtain broader rights.

Require trusted Debian Linux `/usr/bin/python3` 3.12+ with
[os.setns](https://docs.python.org/3/library/os.html#os.setns), procfs,
normal Linux UID capability clearing and local account lookup. Both
shebangs use isolated mode and disable site initialization. Direct setns
avoids a privileged child, shell, ip wrapper or additional forwarding tool.
This retains Python and its standard library in the trusted computing base.
The connector checks the opened namespace against the network helper's
device/inode record and refuses the current network. It joins only
`automation-lab-access`, closes the handle, clears supplementary groups
and sets real, effective and saved GID and UID to the relay account before
creating any socket. It binds 10.50.20.30 and connects once to VM 160 at
10.50.20.10 TCP 22 with a ten-second establishment timeout. No DNS,
retry, namespace creation or host fallback. The stream carries arbitrary
bytes to that one endpoint. Guest SSH enforces the guest identity.

Bounded buffers allow simultaneous traffic and partial writes. Client EOF
half-closes TCP and allows a final reply. Peer EOF ends the session after
pending writes. No idle timer interrupts long jobs. A silent peer can
hold a session open. Check disconnect cleanup and resource limits before
acceptance. Normal EOF returns zero. Setup and I/O errors fail nonzero.
Termination uses ordinary process signals and kernel descriptor cleanup.

### Owner-gated staging and checks

Before enabling automation, require a separately approved and verified
P360 sudo update that includes the empty-environment fix for
[Debian #1154725](https://bugs.debian.org/1154725). Debian identifies
`1.9.16p2-3+deb13u5` as affected and `1.9.16p2-3+deb13u6` as the first
fixed trixie revision. Keep the dispatcher's empty environment. Verify
the installed version and full sudoers policy on the target under separate
authorization. An available update alone does not satisfy this gate.

1. Retain console recovery and record existing paths, grants and checksums.
   Stop on collisions. Verify the unchanged listener, guard, Tailnet source,
   both administrative DenyUsers entries and backup separation. Confirm
   [network verification](automation-lab-network.md), including the protected
   `/run/automation-lab-network.json` and `/run/netns/automation-lab-access`,
   al-ns address, no gateway or forwarding and the VM 160 firewall.
2. Provision only a dedicated local automation-relay with unique nonzero
   UID and private nonzero GID, no extra groups, protected home and trusted
   `/bin/sh`. Preserve password lock and review PAM account, environment,
   expiry and session handling as above. Leave authorization absent.
3. Stage connector then dispatcher. Require root-owned parents throughout
   (0755 or stricter with required traversal), trusted interpreter, libraries,
   sudo binary and configuration, no untrusted writes via modes or ACLs,
   no file capabilities on candidates. Check installed hashes and modes.
   Validate the staged policy with `/usr/sbin/visudo -cf /path/to/staged-policy`.
   Confirm the includedir, install atomically and check the complete policy
   with `/usr/sbin/visudo -c`. Inspect effective privileges for both identities.
4. In a separately approved disposable replica, prove the exact invocation,
   denied arguments, environment overrides, shells, namespace tools and
   cross-role requests. Verify post-drop IDs and capabilities, namespace
   identity, missing or stale handle refusal, timeout, EOF, signal cleanup
   and absence of host traffic. Recheck effective sshd policy for both users.
5. Only after those gates and explicit owner release, authorize a distinct
   automation transport public key last in
   `/etc/ssh/lab-relay/authorized_keys/automation-relay` (root:root 0644)
   with `restrict` and `from="100.84.204.79"`. Keep the private identity
   on codex-lab, separate from backup and ansible-runner keys. Independently
   verify and pin both [100.91.173.7]:2222 and VM 160 as described above.
   Validate the literal ProxyCommand selector and downstream ansible-runner
   authentication, swapped keys, wrong pins, source restrictions, forwarding
   denials and firewall counters in isolation before owner acceptance.
   Keep VMs 150 and 151 stopped. Use substitutes for backup regression tests.

On failure stop promotion. Remove only the new key authorization first,
drain or terminate identified automation sessions, withdraw the candidate
grant and recheck full syntax and effective rights. Restore only recorded
candidate paths and disable any newly provisioned account under owner
control. Verify administrative access and unchanged backup configuration.
Leave the shared listener, guard, network services and existing keys intact.
Retain sanitized evidence outside Git.

### G.3 isolated automation relay procedure

With separate owner approval, use a private directory outside Git. Authenticate
the [Debian Security release](https://deb.debian.org/debian-security/dists/trixie-security/InRelease)
against an independently trusted Debian Security archive keyring. Require
Debian-Security, stable-security, trixie-security, version 13 and current
Date and Valid-Until. Verify the size and SHA-256 of
`main/binary-amd64/Packages.xz` against the signed release, then the
[sudo package](https://deb.debian.org/debian-security/pool/updates/main/s/sudo/sudo_1.9.16p2-3+deb13u9_amd64.deb)
against the index. Check its control fields for sudo, amd64 and
`1.9.16p2-3+deb13u9`. Require SHA-256
`890f4df01c8d753988a4a11a950a34f7e8537e5406605b5451f6293efa4f94af`.
Stop for review if unavailable. The driver's pin supplements repository
authentication. Set `SUDO_DEB` to the verified file and run unprivileged.

```bash
python3 -IB tests/network/qemu_lab.py automation-relay --sudo-deb "$SUDO_DEB"
```

Never execute the guest script directly. The [driver](../tests/network/qemu_lab.py)
uses the exact Debian 13 release and SHA-512 pin recorded under D5.4,
checks it before and after execution, and creates a fresh overlay and
NoCloud seed in a private temporary directory. The guest checks the package
on the read-only seed CD, upgrades only sudo using dpkg and checks installed
status and complete sudoers syntax before G1. The 15-minute TCG run has
no external NIC, forwarding or monitor. Require a successful driver exit,
ordered G1–G6 checkpoints and completion. Inspect the private serial log
under the reported `/tmp/aut01-evidence-*` directory. Keep sanitized
observations outside Git and check that the workspace and QEMU process
are gone even on failure.

The [guest scenario](../tests/network/automation_relay.sh) installs the
repository dispatcher, connector and sudoers file unchanged. Only the
listener address changes in the standalone SSH configuration. All keys,
accounts, endpoints, bridge ports and backup substitutes are disposable.
The listener runs directly under sshd. This exercise excludes the service
guard, Tailnet, P360, production PAM customizations, real backups and VM 160.
It cannot establish Proxmox firewall enforcement or live acceptance.

### G.3 initial results · 2026-12-30 UTC · deb13u5 blocked at G3

The disposable run exercised candidate `4f0934797ceea6d502d4a88ad79b9d6eeb9d8133`
on Debian 13 with sudo 1.9.16p2-3+deb13u5, OpenSSH 1:10.0p1-7+deb13u4,
libpam-modules 1.7.0-5 and Python 3.13.5. The first attempt stopped at a
fixture assumption about the exit status of a successful sudo privilege
listing for a user without grants. The second checked the explicit denial
and exercised a denied invocation.

| Gate | Observation |
| --- | --- |
| G1 passed | Full sudoers parse, locked accounts, path modes, role separation and negative command probes passed. Direct noninteractive sudo under the automation account returned the downstream SSH greeting. |
| G2 passed | Missing, symlinked, exposed, non-root-owned, malformed and stale records failed closed with a listening fallback probe in the initial namespace. A separate Python audit hook observed the managed namespace, real/effective/saved UID and GID all 1000, no supplementary groups and zero effective and permitted capabilities at the IPv4 socket creation event. |
| G3 failed | The automation SSH session opened. The kernel reported a sudo segmentation fault in sudoers.so on the first ProxyCommand attempt. The downstream connection closed before authentication could be established. |
| G4–G5 pending | Stream, disconnect, live process inspection and remaining isolation probes were not reached. |
| G6 partial | The guest powered down, the driver rejected incomplete results, both temporary workspaces disappeared and both post-run base hashes matched. The in-guest teardown checkpoint was not reached. |

The audit hook ran the installed connector directly under isolated Python.
It does not establish ordering in a successful SSH-launched process.
Direct sudo and the dispatcher's empty-environment exec path differ.
The initial run did not isolate the cause. The failure trap
now writes directly to the serial console even when a probe redirects stdout.

### G.3 corrected dependency · 2026-12-30 UTC

The controller's existing Ubuntu archive keyring authenticated the Ubuntu
26.04 resolute release. Its signed universe index authenticated
`debian-archive-keyring_2025.1ubuntu1_all.deb`, extracted without installation.
Both Bookworm and Trixie Debian Security signatures verified on the release
dated December 30 at 16:42:52 UTC, valid until January 6, 2027 at 16:42:52 UTC.
The verified amd64 index and independent pin agreed on the package above.

The fresh overlay upgraded only sudo from `1.9.16p2-3+deb13u5` to
`1.9.16p2-3+deb13u9` before testing. The driver exited successfully with
G1–G6 in order. The previous G3 crash was resolved in this replica with
the dispatcher, empty environment, connector and sudoers policy unchanged
from `4f0934797ceea6d502d4a88ad79b9d6eeb9d8133`. This result is consistent
with the Debian fix. The affected build was not retested.

| Gate | Observations on deb13u9 |
| --- | --- |
| G1 | Full policy parsing passed before and after candidate installation. The locked automation account reached the SSH banner through the argument-free sudo grant. Alternate arguments, other commands and backup use of the grant failed. |
| G2 | Invalid marker cases and the initial-namespace fallback probe passed. The separate socket audit observed UID and GID 1000 for real, effective and saved IDs, empty groups and zero effective and permitted capabilities before socket creation. |
| G3 | PAM opened the automation session. The synthetic runner authenticated through ProxyCommand from 10.50.20.30 to 10.50.20.10 TCP 22. Wrong identities, missing pins, empty and malformed selectors, backup selectors, PTY and forwarding requests were denied. |
| G4 | A 1 MiB SSH round trip compared byte-for-byte. A separate direct sudo probe used 4 KiB pipes and a 256 KiB reversed reply after EOF. Refusal, unanswered SYN (11 seconds including invocation), client interruption and downstream disconnect checks passed. |
| G5 | Backup substitute permitted its own selector and rejected automation. The unrelated namespace snapshot matched and the helper verified the management network. |
| G6 | The connector drained, test namespaces and marker disappeared, QEMU powered off, the temporary seed and overlay were removed and the base SHA-512 matched before and after. |

During the interruption probe, independent inspection of the SSH-launched
connector in `automation-lab-access` found real, effective, saved and filesystem
UIDs and GIDs all 1000, no supplementary groups and zero CapEff and CapPrm.
This live process sample complements the separate pre-socket audit.
Backpressure checks compared stream contents without counting individual
short writes. Live P360 dependency verification, account and key staging,
VM 160 authentication and packet enforcement remain owner-gated.
