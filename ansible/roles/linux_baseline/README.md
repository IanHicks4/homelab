# Ubuntu Linux baseline

The role supports Ubuntu 24.04 LTS on x86_64. Supply
`linux_baseline_expected_hostname` (exact kernel nodename) and
`linux_baseline_expected_user` (non-root login) in the calling play.
Play 12 fixes these to `automation-lab-01` and `ansible-runner`.
[Play 13](../../playbooks/13-manage-controller-baseline.yml) fixes them
to `automation-mgmt-01` and `ian` for local controller self-management.
Future inventories and callers require separate review.

[Defaults](defaults/main.yml) define the 18 administrative packages and UTC.
A reviewed caller can replace the entire list, for example with these values.

```yaml
linux_baseline_packages: [curl, jq, ca-certificates]
linux_baseline_timezone: Etc/UTC
```

Use a nonempty list of plain package names ending in a letter or digit.
Omitting a package leaves it installed. Only UTC and Etc/UTC are accepted
and either satisfies the policy. The role reads timezone, NTP activation
and clock synchronization before installation. A missing timezone stops
the run. A negative or unknown synchronization reading is informational,
especially on the isolated guest. The role leaves hostnames, accounts,
clock adjustment, time services, repositories and scheduling unmanaged.

## Package presence and installation marks

The role manages package presence. Patching requires a separate review.
Both callers request `bind9-dnsutils` directly because Ubuntu 24.04 lists
[dnsutils](https://packages.ubuntu.com/noble/all/dnsutils) as transitional.
Existing `dnsutils` installations are left in place. The owner reported
`bind9-dnsutils` already installed on VM 170 and an original-list simulation
predicting four installations and three BIND dependency upgrades. Requesting
the provider avoids requesting the transitional package. The owner verified
[three installations without upgrades or removals](../../../docs/homelab-v2/phase-3-automation.md#controller-baseline-adoption) on VM 170.

In both normal and check mode the unprivileged preflight reads the
existing indexes and dpkg status with system python3-apt. It returns
only a JSON list of missing names under `missing`. Fully installed
packages with version evidence are omitted regardless of automatic or
manual classification. They need no repository candidate. Only cleanly
absent packages with a downloadable candidate enter the list. Unknown
names, unavailable candidates for missing packages, residual configuration,
partial installs and inconsistent evidence stop the run for review.

An empty list skips privileged APT entirely. Otherwise the module receives
only missing names and uses native simulation in check mode. This avoids
asking core 2.21.7 to mark existing packages manual even when it reports
`changed=false`. Inspection and installation are separate operations
without a shared lock. Avoid concurrent package activity. A package
installed between tasks could still be submitted and marked manual.

## Before any future live exercise

Owner approval is required even for remote inspection and check mode.
Verify the account and controller settings. For play 12 also verify the
SSH alias and trusted host key.
Use the complete play without connection overrides, extra variables,
task skipping or global escalation. Only APT and an actual timezone
change use become. Arrange authorized sudo access including for the APT
preview. Supply a required password interactively with `--ask-become-pass`.

Record the original timezone, installed versions and automatic/manual
package marks. Require system Python with python3-apt, timedatectl,
healthy local indexes and accessible approved package sources or cached
archives. The unprivileged preflight opens the cache in memory. Keep
metadata stable throughout the run. Core 2.21 can attempt recovery updates
if lists disappear or become corrupt after preflight despite disabled
cache refresh. Stop if those prerequisites cannot be met.

VM 160 has no general outbound access. Missing archives can block
installation even when simulation succeeds. Preserve isolation and leave
the validation strategy to the owner. Review the proposed APT transaction
before application, including dependencies, related version changes and
service effects. APT can mark requested packages manually installed.
The role requests presence without upgrades to latest, refuses removals
and disables automatic module dependency installation.

## Future commands from ansible/ only after separate approval

For play 13 use the [VM 170 instructions](../../README.md#future-owner-runs-on-vm-170-only).
The following commands are for VM 160 only. Preview the transaction and
timezone prediction first.

```bash
ansible-playbook -i inventories/lab/remote.yml playbooks/12-manage-linux-baseline.yml \
  --limit automation-lab-01 --ask-become-pass --check --diff
```

Apply only after review and explicit authorization.

```bash
ansible-playbook -i inventories/lab/remote.yml playbooks/12-manage-linux-baseline.yml \
  --limit automation-lab-01 --ask-become-pass
```

Verify package presence and timezone independently. Expect an approved
second run to report `changed=0`. With separate drift approval, record
the starting state, introduce a reversible deviation, repeat the preview,
review and approve correction, then verify convergence. The owner demonstrated
[idempotency and timezone drift recovery on VM 160](../../../docs/homelab-v2/phase-3-automation.md#linux-baseline-validation-on-vm-160).
Package removal and package drift remediation remain untested.

## Rollback

Reverting Git affects future runs only. Check for partial changes even
after failure. Compare APT history with the original inventory and marks.
Review a simulated rollback for newly introduced packages and dependencies.
Preserve pre-existing packages and anything now required by other software.
Restore prior marks and versions only after reviewing availability and
impact. Avoid blanket removal and autoremove. With rollback approval,
use `sudo timedatectl set-timezone <previous-zone>` with the recorded
zone name and verify with `timedatectl show --property=Timezone --value`.
