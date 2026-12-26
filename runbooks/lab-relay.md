# Restricted P360 SSH relay candidate

Phase 3.3D2–D3.1 covers the listener portion of [ADR-025](../docs/homelab-v2/phase-3-automation.md#restricted-relay-design).
Repository and isolated Ubuntu testing only. AUT-01 and NET-03a remain open.
No downtime is expected from this work. Any live action below needs
separate owner approval, console recovery and a preserved working owner
session. The [current matrix](../docs/homelab-v2/net-03-access-matrix.md#relay-exception-under-review)
still excludes the required first hop.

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
| codex-relay | /usr/local/libexec/lab-relay/backup | Existing dispatcher and connector in backup-lab-access, only backup-validation-01 and backup-target-01 on TCP 22 |
| automation-relay | /usr/local/libexec/lab-relay/automation | Separate dispatcher in automation-lab-access, one owner-approved fixed guest on TCP 22 |

These paths and the automation account are proposals. Resolve the backup
path before promotion. Review the automation connector separately.
Do not install the guest substitutes. Missing executables prevent usable
sessions but do not fail sshd syntax checks. Keep authorization absent
until each path is verified. Require exact whole-string selectors from
SSH_ORIGINAL_COMMAND, reject empty and unknown input, never evaluate it
as shell code and never accept client-supplied hosts or ports. Review any
privileged connector for fixed arguments and namespace selection. No
general sudo or writable code, shell startup files or home directories.

Use distinct unprivileged local accounts with a trusted noninteractive
command-capable shell such as /bin/sh. ForceCommand runs through that
shell. UsePAM no avoids administrative PAM session hooks and also bypasses
PAM account checks. Review expiry, password disablement, local access and
account eligibility on Debian. A locked account may reject even public
keys. Do not unlock an existing identity to make a check pass.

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
   because the current aliases still depend on TCP 22.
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
systemd-analyze verify /etc/systemd/system/lab-relay.service
/usr/sbin/sshd -t -f /etc/ssh/sshd_config.relay
for user in codex-relay automation-relay root; do
    /usr/sbin/sshd -T -f /etc/ssh/sshd_config.relay -C "user=$user,host=codex-lab,addr=100.84.204.79"
done
systemctl status lab-relay.service --no-pager
journalctl -b -u lab-relay.service -n 40 --no-pager
ss -lntp 'sport = :2222'
```

Verify only the two allowed users, correct forced paths, publickey only,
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
For failed authentication check account status and public key ownership.
For an authenticated refusal check selector and connector logs. For a
host-key mismatch stop and verify independently. Check namespace health
and both SSH hops separately if downstream banner exchange times out.

## Rollback

Stop on unexpected exposure, identity mismatch, owner access loss,
wrong dispatch, failed isolation or restart exhaustion. From recovery
access withdraw the approved new grant and stop and disable only
lab-relay.service. Verify no listener remains on TCP 2222. Restore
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

## D3.1 dispatcher compatibility

The owner reports that P360 uses `/usr/local/sbin/codex-relay-dispatch`
to read `SSH_ORIGINAL_COMMAND` and invoke the fixed sudo-approved
`/usr/local/sbin/codex-relay-connect` for exactly `validation` and
`target`. The candidate currently names a different backup executable.
Prefer retaining the existing dispatcher path in a separately reviewed
migration if the owner confirms the installed contract. This avoids a
second entry point and changes to existing selector strings. The current
candidate alone cannot supply that integration.

The guest installs its own byte pump at the owner-reported dispatcher
path, changes only the guest backup ForceCommand, and restores the
candidate before reboot. It exercises OpenSSH command delivery and
exact selector matching. Both backup selectors returned the expected
identities. Empty, cross-lab, arbitrary and extra-argument requests were
denied. Automation remained separate. The guest never invokes sudo or
the installed connector.
Before promotion verify root ownership and modes, the actual command
and argument allowlist, sudoers, namespace entry, fixed destination
mapping and byte-stream integrity with both approved guest identities.

## D3.1 offline observations · 2026-12-25 UTC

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
distribution. Never publish shadow contents. Keep UsePAM unchanged and
treat any account policy change as a separate decision.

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
