# Phase 3 infrastructure automation

The owner approved the AUT-01 design on December 20, 2026. Discovery and design are complete. Implementation, lab access, production inspection and deployment each remain subject to their own scope and approval. [ADR-018](architecture-decisions.md) records the decision.

## Configuration ownership

Git holds the reviewed desired state for explicitly adopted resources. A merge makes a revision available for promotion. It says nothing about what is currently deployed.

| Decision | Operating rule |
|---|---|
| Execution | Keep development and lab validation on codex-lab. Until the owner accepts the operational controller, production runs require a separately approved owner workstation. Verify each workstation independently against the reviewed revision and pinned dependencies. |
| Dependencies | Use a project virtual environment with reviewed, pinned versions of ansible-core, ansible-lint and yamllint. Verify the active configuration and plugin paths. Add collections only for demonstrated needs. |
| Repository | Introduce configuration, dependencies, inventories, playbooks and roles under `ansible/` as needed. Put fixtures and regression tests under `tests/ansible/`. Reference existing Compose, configuration and deployment sources in place. |
| Inventory | Start with static YAML in `ansible/inventories/lab/`. Keep future production inventory separate. YAML owns execution targets, groups and variables. Markdown explains responsibilities and dependencies. Reconcile discrepancies before targeting a host. |
| Secrets | Use synthetic values first. Separate identities by environment and workstation, verify SSH host identity and grant only required access. Keep credentials in protected storage and only safe references in Git. Suppress sensitive output and diffs. Defer new secret tooling. |
| Drift | Existing resources start unmanaged and untouched. Audit-only resources permit inspection and reporting within approved scope. Managed resources additionally permit explicitly approved reconciliation. No automatic repair. |
| Provisioning | Proxmox provides virtual hardware, cloud-init bootstraps guest identity, networking and access, Ansible maintains adopted resources and Compose defines application stacks. Preserve existing backup release ownership. |

## Operational controller

On December 31, 2026 the owner approved the direction in [ADR-026](architecture-decisions.md). The owner provisioned `automation-mgmt-01` on P360 to support future assessments while workstations are offline. The owner [accepted the controller within scope](#vm-170-scoped-acceptance) on January 1, 2027. AUT-01 remains open.

- **Administration.** The owner uses SSH and the CLI. Keep an independent way to administer and recover P360 when the guest is unavailable. Do not depend on the guest to complete or verify a reboot of its own host.
- **Access.** Keep production inventory and credentials separate from codex-lab, automation-lab-01 and the lab relay. Grant only the access required for each approved target and task. The controller must be able to run an approved revision without codex-lab online.
- **Operations.** Start with an owner-initiated read-only OptiPlex assessment. Validate the results before scheduling recurring assessments and protected reporting. The owner approves and starts maintenance manually. A finding, timer or Git merge cannot initiate remediation.
- **Expansion.** Add Docker workloads, P360, selected guests and other devices individually. Future approval workflows and end-to-end VM provisioning require separate decisions. Retain Proxmox, cloud-init and Ansible responsibilities defined above.

### VM 170 commissioning

The following evidence was reported by the owner on December 31, 2026.

- **Provisioning.** After reviewing P360 capacity and confirming independent recovery access, the owner created a full clone of template 999 with two vCPUs, 2 GiB RAM and a 32 GiB local-lvm disk. Automatic startup remained disabled. The owner verified serial console login and sudo on Ubuntu 24.04.4 with Python 3.12.3 and an active guest agent.
- **First boot.** With the NIC disconnected, both the administrator and root authorization files contained two inherited keys alongside the intended desktop key. The Proxmox cloud-init setting showed only the desktop key. Presence in root’s file alone does not establish successful root login. Review template hygiene separately before relying on clones to start with clean authorization.
- **SSH bootstrap.** The owner retained a protected rollback backup, replaced the administrator’s list with the dedicated Mint and Windows keys, and emptied root’s authorization file. OpenSSH validation confirmed the administrator-only allowlist, public key authentication and disabled root, password and keyboard-interactive login. Restoring the original authorization files would restore inherited keys. Isolate the guest before rollback.
- **LAN.** The owner connected the NIC and verified the [static address](../../inventory/ips.md#main-lan), gateway, both DNS resolvers, outbound HTTPS, clock synchronization and Mint administrative access. Windows SSH validation was deferred at bootstrap. UFW was inactive. The offline boot timed out waiting for networking. Firmware metadata refresh also failed before reconnection. See [subsequent recovery](#automatic-maintenance-and-reboot).

### VM 170 toolchain bootstrap

On December 31, 2026 the owner reported completing the bootstrap as `ian` on the existing Ubuntu 24.04.4 LTS controller. The Homelab checkout was clean on `main` tracking `origin/main`. The owner did not supply the exact deployed revision.

- With `python3.12-venv` version `3.12.3-1ubuntu0.19` installed, the project virtual environment ran Python 3.12.3, ansible-core 2.21.7, ansible-lint 26.11.1 and yamllint 1.38.0. All 30 [dependency pins](../../ansible/requirements.txt) matched and the consistency check passed.
- The owner observed no inherited `ANSIBLE_*` overrides. The [repository configuration](../../ansible/ansible.cfg) was active with host-key checking enabled and project-local collection and module paths. The default inventory selected only localhost. The owner verified the local connection and project interpreter.

### Controller baseline adoption

The owner performed and reported the following commissioning work on January 1, 2027. All times are UTC. PR #139 records the earlier bootstrap and VM 160 exercise. For [playbook 13](../../ansible/playbooks/13-manage-controller-baseline.yml) the owner synchronized to merged PR #140 (`f7028c101b19b66002375ff2b6c248165991b221`), confirmed a clean `main` and checked dependency health.

The original VM 160 defaults requested transitional `dnsutils`. On VM 170 that simulation predicted four installations, three BIND dependency upgrades and no removals. The shared role now requests `bind9-dnsutils` directly. VM 170 already had it, so the revised simulation predicted three installations without upgrades or removals.

| Playbook 13 run | OK | Changed | Unreachable | Failed | Skipped |
|---|---:|---:|---:|---:|---:|
| Check mode | 10 | 1 | 0 | 0 | 2 |
| Deployment | 10 | 1 | 0 | 0 | 2 |
| Second normal run | 9 | 0 | 0 | 0 | 3 |

The 06:08:11 APT transaction installed only `tree` (`2.1.1-2ubuntu3.24.04.2`), `traceroute` (`1:2.1.5-1`) and `python3-venv` (`3.12.3-0ubuntu2.1`). Nothing was upgraded or removed. Independent checks confirmed all 18 packages, exactly three new manual marks, no lost manual marks, unchanged automatic marks and zero broken dependencies. The original `Etc/UTC` remained with NTP enabled and synchronized. The repeat skipped privileged installation and timezone tasks, demonstrating idempotency.

The interactive become prompt could not establish password enforcement because the owner later found unrestricted passwordless sudo. [Privilege correction](#administrative-privileges) demonstrated password-authenticated sudo. The owner later verified authenticated Ansible elevation with a local identity check during [acceptance](#vm-170-scoped-acceptance).

### Controller maintenance assessment

Merged PR #141 added local [playbook 14](../../ansible/playbooks/14-assess-controller-linux.yml) using the existing `linux_assessment` role, collector, schema, Markdown template and secure publisher. Collection succeeded but publication initially failed because `/home/ian/.local` was group-writable (0775). The owner removed group write only there (0755), preserving umask 0002 and unrelated permissions.

The successful run returned `ok=11 changed=1 unreachable=0 failed=0 skipped=0`. Publication accounted for the change. The owner verified that `ian` owned the report directory (0700) and both `latest.json` and `latest.md` (0600). Host, timestamp and status matched across formats.

| Evidence | During automatic upgrades | After maintenance and reboot |
|---|---|---|
| Collected | 2027-01-01T06:38:05Z | 2027-01-01T06:54:09Z |
| Status | PARTIAL | PARTIAL |
| Running kernel | 6.8.0-117-generic | 6.8.0-163-generic |
| Installed packages | 681 | 681 |
| Newer APT candidates | 185 | 71 |
| Ubuntu security findings | 121 | 0 |
| ESM Apps findings | 1 | 1 |
| ESM Infra | UNKNOWN | UNKNOWN |
| Reboot indicator | Present | Absent |

The first sample overlapped package changes and may be inconsistent. Do not use it as a pre-maintenance baseline or infer transactions from differences between samples. The later sample showed an APT success stamp about 0.2 hours old, root filesystem usage around 7.6% and no kernel-related findings. These historical counts reflect loaded indexes. Zero Ubuntu security findings cannot establish absence of vulnerabilities or ESM entitlement. Remaining candidates carry no installation approval.

#### Automatic maintenance and reboot

Ubuntu unattended upgrades began at 06:36:05 and covered core OS, authentication, networking, cryptography, SSH, kernel and package management components. The log reported all planned upgrades installed at 06:43:48. Automatic cleanup removed obsolete `6.8.0-106` kernel components. The successful `apt-daily-upgrade` service completion at 06:44:02 covered that run only. The owner observed another invocation, then found no active installers or matching package locks and a clean dpkg audit.

The owner approved and performed the reboot before Tailnet enrollment and firewall activation. VM 170 returned running on `6.8.0-163-generic` without a reboot indicator or failed services. `systemd-networkd-wait-online` succeeded. The earlier `fwupd-refresh` failure had also cleared with a successful run. Static IPv4, gateway, both Pi-hole resolvers and SSH hardening persisted. External DNS worked, NTP was synchronized, the QEMU guest agent was active and the package database audit remained clean.

### Administrative privileges

The inherited cloud-init sudoers file generated May 21, 2026 granted `ian` unrestricted `NOPASSWD`. After protecting a rollback copy, the owner removed that grant, retained conventional sudo group administration and removed unnecessary `lxd` membership. The LXD snap was absent and the on-demand installer stayed unchanged.

The owner validated sudoers syntax, invalidated cached credentials and demonstrated noninteractive rejection and successful password-authenticated sudo. A fresh SSH session worked and the account database excluded `lxd`. The SSH authentication model stayed intact. Forwarding restrictions await demonstrated requirements.

Future template review must cover inherited administrator and root authorized keys, unrestricted sudo, unnecessary supplementary groups and explicit separation of bootstrap and steady-state privileges. Guest corrections leave source template remediation unverified.

### Controller network security

**Policy promotion.** The owner accepted the added risk of remote promotion, retained a protected private rollback copy on Mint and verified semantic agreement between the live policy and reviewed pre-change base. The candidate Git blob matched merged PR #142 (`e77d401f0e058a852ee5c5f4166b3359988592bb`). The owner reported a successful save, fresh subnet-routed SSH to VM 170 and continued P360 administration. This evidence does not establish independent live API verification or completion of every administrative test. The [grant 1 extension](net-03-access-matrix.md#controller-extension-to-grant-1) adds no outbound controller management grants.

**Enrollment.** The owner installed Tailscale 1.106.6 from the official signed stable Ubuntu APT repository and enrolled `automation-mgmt-01` with dedicated `tag:automation-controller`. Native addresses were `100.69.182.119` and `fd7a:115c:a1e0::5c2b:b678`. The owner observed no health warnings and confirmed `tailscaled` enabled and active. Conventional OpenSSH remained in use with Tailscale SSH disabled. The guest accepted neither Tailnet DNS nor subnet routes and advertised neither subnet routes nor exit-node service. LAN `192.168.1.102/24`, the default route and Pi-hole DNS stayed intact.

Mint authenticated over both native families with the existing host fingerprint and its actual Tailscale source addresses visible. Routed SSH still worked at this point, with subnet SNAT exposing the Raspberry Pi LAN address `192.168.1.56`.

**Guest firewall.** Before activation the owner preserved UFW configuration and diagnostic packet-filter snapshots. With iptables-nft, Tailscale input chains ran first for both families and Tailscale managed UDP 41641 transport acceptance. IPv4 and IPv6 forwarding were off. UFW was inactive with no explicit user rules and `MANAGE_BUILTINS=no`.

The owner armed and verified an independent transient systemd timer to disable UFW after ten minutes. The owner enabled UFW with persistent activation (`ENABLED=yes`), low logging, incoming deny, outgoing allow and IPv6 filtering. UFW reported routing disabled. The sole explicit allowance permits inbound TCP 22 on `eth0` from Windows desktop `192.168.1.154` to `192.168.1.102` for direct LAN recovery. Physical LAN traffic bypasses Tailnet policy. No general LAN SSH, duplicate Tailscale interface or UDP 41641 allowance was added. Proxmox firewall settings stayed unchanged.

- Fresh Mint native IPv4 and IPv6 SSH succeeded. Fresh routed SSH timed out despite grant 2. UFW logged matching TCP 22 blocks on `eth0` from `192.168.1.56` to `192.168.1.102`.
- Both INPUT policies were DROP with `ts-input` first. The daemon remained active, DNS worked, external HTTPS returned HTTP 200 and NTP stayed synchronized.
- After validation the owner canceled the rollback timer and confirmed both timer and service inactive.

### VM 170 scoped acceptance

On January 1, 2027 the owner formally accepted `automation-mgmt-01` for owner-controlled administration, local Ansible execution, controller self-management, local assessments and protected reporting. The owner reported the following evidence after P360 maintenance.

- **Recovery and access.** The controller cold-booted successfully. Windows authenticated with OpenSSH over native Tailscale IPv4 and IPv6 and independently over the direct LAN recovery path. Mint native IPv4 and IPv6 access had already passed. The server observed the expected client identities. Tailscale and UFW were enabled and active after boot. Inbound deny and the desktop-specific LAN SSH allowance persisted.
- **Privileges.** At controller checkout `4a569dd`, project Python 3.12.3 and Ansible Core 2.21.7 used the existing localhost-only inventory. Administrative sudo required a password. Noninteractive sudo failed after credential invalidation. Local Ansible `id` returned UID 1000 without elevation and UID 0 with authenticated become. After invalidation, unauthenticated sudo again failed.
- **Boundary checks.** TCP 22 timed out from codex-lab to the controller and from the controller to the OptiPlex, P360 and codex-lab. TCP 2222 from the controller to the P360 relay also timed out. These results are consistent with intended filtering. They do not identify the enforcement layer. The owner explicitly deferred iPhone runtime denial testing.

Acceptance grants no new production access, remote onboarding, scheduling, package execution or deployment authority. Future centralized management needs individual target authorization. AUT-01 and Phase 3 remain open.

### Remaining controller commissioning

The owner retains the original SSH bootstrap backup, pre-hardening privilege backup, UFW configuration and diagnostic snapshots for recovery and comparison, and the private pre-promotion policy on Mint for [policy rollback](../../runbooks/net-03-tailnet-policy.md#rollback). Keep these protected outside Git. Preserve independent recovery and isolate the guest before restoring inherited SSH authorizations.

Protected VM 170 backup coverage, controlled repository synchronization, runtime adoption of PR #144 and deferred iPhone denial evidence remain outstanding. Proxmox `onboot` remains disabled.

### Deferred engineering improvements

[PR #144](https://github.com/IanHicks4/homelab/pull/144) completed repository engineering for [Linux assessment reliability and publication diagnostics](../../ansible/README.md). Package activity, changes or missing required observations now trigger partial results and reassessment advice. Publication failures have sanitized categories.

Milestone 5F.1C adds [offline-tested conservative planning](../../ansible/README.md#conservative-maintenance-preview) for codex-lab only. Runtime validation remains outstanding. Account for competing package operations and dependencies that conservative upgrades can defer, including new kernel packages. The [P360 maintenance](p360-network-incident-2027-01-01.md) illustrates why plans should preserve installation marks, verify fallback and final boot selections, and check actual services from a client after reboot. Immediate compatibility and long-term reliability require separate evidence.

Defer reusable SSH and firewall roles until additional onboarding demonstrates a reuse requirement. See the [roadmap](migration-roadmap.md#working-priorities) for proposed maintenance ownership.

## First exercise

Reproduce the owner-reported loss of two Compose definitions using synthetic files in a disposable workspace. Keep the expected files separate from the simulated deployment. Delete both destination files and verify the audit identifies each one without restoring either. A running container cannot prove its Compose file is present.

Use [the existing drift script](../../scripts/check_repo_drift.sh) as mapping evidence. Verify each source, destination, comparison method, owner and mode before adoption. For example, the script maps Immich to an extra `compose/` subdirectory. Retain the script pending coverage review. Avoid its raw diff output.

Compare static files to the reviewed revision using SHA-256 and check metadata separately. Compare unexpanded Compose source independently of runtime health. Templates require a reviewed rendering procedure. Never follow unexpected links. Report resource identifiers and sanitized results only.

| Result | Meaning |
|---|---|
| MATCH | All required checks passed |
| MISSING | Confirmed absence at the expected destination |
| CONTENT_DRIFT | Content differs |
| METADATA_DRIFT | Ownership or mode differs |
| UNEXPECTED_TYPE | A link or another unexpected object occupies the path |
| UNKNOWN | Inspection was incomplete, including denied access or unreachable hosts |

Retain simultaneous findings. Missing evidence cannot count as a pass. A failed prerequisite or incomplete inspection blocks promotion.

## Phase 3.2 synthetic evidence

The owner reported simultaneous content and mode drift in the single-file exercise, reconciled it with playbook 02 and confirmed a match with 04. The [local audit guide](../../ansible/README.md#phase-32--synthetic-drift-audit) describes the shared classification tasks and the three inert Compose examples in 05.

On codex-lab the [regression suite](../../tests/ansible/test_audit.py) passed eight test methods with no skips. All three destinations initially matched. After the harness removed Homepage and IT-Tools, two consecutive audits reported both missing and Jellyfin matching. The missing paths stayed absent. Restoring both through the harness returned three matches. Deployment snapshots including an unmanaged file remained stable across each inspection. Invalid prerequisites stopped reporting.

This evidence covers localhost synthetic behavior only. Ownership mismatches and concurrent replacement remain untested. The owner reran all eight tests, confirmed the three-match, two-missing, three-match sequence, removed both workspaces and merged [PR #107](https://github.com/IanHicks4/homelab/pull/107). Phase 3.2 is accepted. AUT-01 remains open.

## Restricted relay design

On December 25, 2026 the owner selected centralized lab execution and a
dedicated relay listener ([ADR-025](architecture-decisions.md)). From
Mint or desktop the owner connects to codex-lab, where Ansible runs for
lab work. The relay remains limited to lab use.

Opening administrative TCP 22 to codex-lab would require less maintenance
but would expose the hypervisor's general SSH listener to the controller.
A separate OpenSSH service adds a unit and startup dependency while
preserving the existing management boundary.

- Bind the dedicated listener only to P360's Tailnet IPv4 address. Confirm
  port availability before selecting TCP 2222. Test delayed Tailscale
  readiness and bounded recovery with no wildcard fallback.
- Admit only dedicated relay accounts using separate keys and forced
  dispatchers. Deny interactive shells, PTYs and built-in forwarding.
  Verify that relay identities cannot use administrative SSH. Any change
  to that service requires separate review and recovery access.
- Keep the backup dispatcher limited to the two approved backup guests.
  Give automation a separate identity, namespace and fixed destination
  on guest TCP 22. Authenticate the guest independently with a verified
  host key. Existing backup authorization does not transfer to automation.
The owner deployed the [restricted backup relay](../../runbooks/lab-relay.md) and verified both permanent backup aliases through the real dispatcher after a cold boot. The existing backup password lock was retained. The listener requires the independent ingress guard and uses PAM with public-key authentication.

The owner deployed the automation account and connector under separate approval. See the [live evidence and remaining checks](phase-3-network-validation.md#p360-cold-boot-and-backup-relay-recovery). The owner [closed NET-03a with residual checks](phase-3-network-validation.md#net-03a-owner-acceptance) on December 30, 2026. AUT-01 remains open. Follow the relay runbook for rollback. The prior aliases had a [connectivity failure](phase-3-network-validation.md#relay-dependency-check), so verify recovery independently.

## Remote exercises

The owner reported completion of exercises 1–4. Execution results for exercises 2–4 are from codex-lab on December 30, 2026.

1. **Inventory.** PR #125 (`21463c8`) added a [static remote inventory](../../ansible/inventories/lab/remote.yml) with only `automation-lab-01` in `automation_remote`. Localhost remained the default. The owner reported that offline selection and lint checks passed.
2. **Connectivity.** With the project virtual environment and configuration active, ansible-core 2.21.7 used host-key checking and the explicit remote inventory. Only `automation-lab-01` was selected. Ansible discovered `/usr/bin/python3.12` and `ansible.builtin.ping` returned `pong` with `changed=false`.
3. **Configuration.** [Playbook 06](../../ansible/playbooks/06-manage-remote-config.yml) (PR #126, `2d96957`) ran on that guest as unprivileged `ansible-runner`. Initial result was `ok=11 changed=2 unreachable=0 failed=0`. Independent SSH inspection confirmed that the account owned both the disposable directory `~/aut01-config-lab` (0700) and its `application.conf` (0640), with expected file content. Owner review independently matched the reported deployed SHA-256 to the [merged fixture](../../tests/ansible/fixtures/application.conf).
4. **Idempotency.** Two consecutive repeats of playbook 06 each returned `ok=11 changed=0 unreachable=0 failed=0` with no reported configuration differences.

The owner has not reported deliberate drift testing of playbook 06’s `application.conf`. See [artifact cleanup](#artifact-cleanup).

## Linux baseline validation on VM 160

Merged [PR #137](https://github.com/IanHicks4/homelab/pull/137) introduced the reusable [linux_baseline role](../../ansible/roles/linux_baseline/README.md) for Ubuntu 24.04 x86_64. [Playbook 12](../../ansible/playbooks/12-manage-linux-baseline.yml) requires the explicit lab inventory, the single approved SSH alias and host-key checking. The role verifies the platform, hostname and effective non-root account before changes. Playbook 12 requires `automation-lab-01` and `ansible-runner`.

The owner reported that the initial inventory check rejected the correct path before connecting because Ansible supplied a tuple. Merged [PR #138](https://github.com/IanHicks4/homelab/pull/138) converts the sources to a list before the same exact comparison. The [scope test](../../tests/ansible/test_linux_baseline.py) covers both representations and rejects wrong, multiple and empty sources. The subsequent live runs passed the guard.

Unprivileged inspection identifies missing packages among 18 administrative tools. Omitting installed packages protects existing installation marks. Only installation and an actual timezone correction use escalation. The role requests no APT refresh. Inspection and installation share no lock, so concurrent changes can affect marks. Core 2.21 can attempt recovery updates if indexes disappear or become corrupt after inspection.

### Isolated package preparation

VM 160 had stale APT indexes dated May 21, 2026 and no general outbound connectivity. Fourteen baseline packages were present. The four missing packages were `tree`, `dnsutils`, `traceroute` and `python3-venv`. The transaction also required `python3.12-venv`, `python3-pip-whl` and `python3-setuptools-whl`. There were no broken dependencies.

For this owner-approved lab exercise, codex-lab acquired four archives from Ubuntu Archive and three from Ubuntu Snapshot at `20260522T000000Z`. All seven archives (2,541,192 bytes) matched guest-index expectations for SHA-256, byte count, package name, version and architecture. This check relied on the guest’s existing indexes and did not independently verify upstream repository signatures. All seven were staged and verified in the guest APT archive cache without guest internet access or isolation changes. This technique was specific to the isolated exercise and sets no production package management policy.

### Deployment and timezone drift

The owner reported the following January 1, 2027 UTC runs of `12-manage-linux-baseline.yml` from codex-lab against `automation-lab-01` as `ansible-runner`. Every run had zero unreachable hosts and zero failures.

| Run | OK | Changed | Skipped | Result |
|---|---:|---:|---:|---|
| Initial check mode | 10 | 1 | 2 | Seven installations predicted, zero upgrades or removals, one package not upgraded |
| Deployment | 10 | 1 | 2 | Installed exactly the seven predicted packages, zero upgrades or removals |
| Second normal run | 9 | 0 | 3 | Skipped privileged installation and retained `Etc/UTC` |
| Drift check mode | 10 | 1 | 2 | Predicted `America/New_York` to `UTC` and skipped the setter |
| Remediation | 10 | 1 | 2 | Executed the timezone setter successfully |
| Convergence | 9 | 0 | 3 | Reported `UTC` and skipped installation and both timezone correction tasks |

After deployment the owner independently verified all 18 baseline packages were fully installed. All 14 existing installation marks were preserved. APT marked the four explicitly requested packages manual and the three new dependencies automatic. APT history confirmed the transaction and no dependencies were broken. The role accepts both `Etc/UTC` and `UTC`, preserving the original `Etc/UTC` through deployment. The unchanged second run demonstrated idempotency.

The owner then deliberately changed the timezone from `Etc/UTC` to `America/New_York` and independently confirmed that check mode left it configured. The next two runs demonstrated remote timezone remediation and convergence. Package removal and package drift remediation were not tested. Read-only time evidence showed NTP enabled and synchronization reported as `no`. The role does not manage synchronization and successful synchronization remains unverified.

### Artifact cleanup

On January 1, 2027 the owner completed Milestone 5B.11. On VM 160 all seven staged Ubuntu archives matched their recorded SHA-256 hashes before removal from the APT cache. No `.deb` archives remained immediately afterward. The original synthetic `application.conf` also matched its recorded SHA-256 before the owner removed it and the disposable workspace.

On codex-lab the owner verified the acquisition manifest, `SHA256SUMS` and all seven downloads, then removed the acquisition directory, archives and verification artifacts. Installed baseline packages were outside cleanup scope.

### Remaining limits

The guest indexes remain stale. This deployment did not demonstrate an independent clean guest rebuild. The [limited infrastructure acceptance](phase-3-network-validation.md#vm-160-limited-acceptance), deferred isolation evidence and reset requirements still apply. Formal Phase 3.4, Phase 3 and AUT-01 acceptance remain owner decisions.

## Sequence and gates

| Stage | Evidence needed to advance |
|---|---|
| 3.0A–B | Discovery and owner design approval recorded. Synchronize the local checkout by fast-forward before implementation. |
| 3.1 | Rebuild the isolated toolchain and verify dependency versions, configuration and target selection. |
| 3.2 | Exercise the audit locally on synthetic fixtures with no remote targets or production credentials. |
| 3.3 | Verify a disposable guest, permitted management, denied paths, persistence and reset. |
| 3.4 | Apply the baseline to a clean guest, repeat with zero changes and correct only deliberate drift in a separate approved run. |
| 3.5 | Review predicted changes, validate actual outcomes and exercise failure and rollback. Check mode alone cannot prove safety. |
| 3.6 | With separate approval, reconcile selected production paths and perform an audit-only pilot. |
| 3.7 | For any approved adoption, record the exact revision, targets, expected impact, recovery point, rollback triggers and operator. Verify health and access afterward. Record exceptions and request owner acceptance. |

The owner observed a LAN-connected DHCP template. Verify inherited
settings before first boot. [Change 9A](phase-3-network-validation.md#change-9a-backup-namespace)
proposes independent boot-time creation of the backup namespace. It
leaves the existing automation lifecycle and relay dependencies unchanged.

The owner verified [P360 cold-boot recovery](phase-3-network-validation.md#p360-cold-boot-and-backup-relay-recovery) on December 29, 2026. On December 30 the owner recorded [limited acceptance of VM 160](phase-3-network-validation.md#vm-160-limited-acceptance). Phase 3.3 remains open for deferred isolation evidence and a clean guest reset.

Preserve the backup guests and relay. Existing backup permissions do not authorize automation access. Infrastructure testing remains paused under the limited acceptance decision. Remote execution requires separate approval.

Keep runtime evidence outside Git. Follow [change control](../change-control.md) and the [review checklist](../pr-review-checklist.md). DNS modernization stays in Phase 4 and general guest lifecycle work in Phase 5.
