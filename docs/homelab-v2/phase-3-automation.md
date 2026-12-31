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

On December 31, 2026 the owner approved the direction in [ADR-026](architecture-decisions.md). The owner provisioned `automation-mgmt-01` on P360 to support future assessments while workstations are offline. Controller acceptance and AUT-01 remain open.

- **Administration.** The owner uses SSH and the CLI. Keep an independent way to administer and recover P360 when the guest is unavailable. Do not depend on the guest to complete or verify a reboot of its own host.
- **Access.** Keep production inventory and credentials separate from codex-lab, automation-lab-01 and the lab relay. Grant only the access required for each approved target and task. The controller must be able to run an approved revision without codex-lab online.
- **Operations.** Start with an owner-initiated read-only OptiPlex assessment. Validate the results before scheduling recurring assessments and protected reporting. The owner approves and starts maintenance manually. A finding, timer or Git merge cannot initiate remediation.
- **Expansion.** Add Docker workloads, P360, selected guests and other devices individually. Future approval workflows and end-to-end VM provisioning require separate decisions. Retain Proxmox, cloud-init and Ansible responsibilities defined above.

### VM 170 commissioning

The following evidence was reported by the owner on December 31, 2026.

- **Provisioning.** After reviewing P360 capacity and confirming independent recovery access, the owner created a full clone of template 999 with two vCPUs, 2 GiB RAM and a 32 GiB local-lvm disk. Automatic startup remained disabled. The owner verified serial console login and sudo on Ubuntu 24.04.4 with Python 3.12.3 and an active guest agent.
- **First boot.** With the NIC disconnected, both the administrator and root authorization files contained two inherited keys alongside the intended desktop key. The Proxmox cloud-init setting showed only the desktop key. Presence in root’s file alone does not establish successful root login. Review template hygiene separately before relying on clones to start with clean authorization.
- **SSH bootstrap.** The owner retained a protected rollback backup, replaced the administrator’s list with the dedicated Mint and Windows keys, and emptied root’s authorization file. OpenSSH validation confirmed the administrator-only allowlist, public key authentication and disabled root, password and keyboard-interactive login. Restoring the original authorization files would restore inherited keys. Isolate the guest before rollback.
- **LAN.** The owner connected the NIC and verified the [static address](../../inventory/ips.md#main-lan), gateway, both DNS resolvers, outbound HTTPS, clock synchronization and Mint administrative access. Windows SSH validation remains deferred. UFW was inactive. The offline boot timed out waiting for networking. Firmware metadata refresh also failed before reconnection and subsequent success remains unverified.

**Next steps.** Inspect controller prerequisites before installing anything. Review firewall policy and verify the approved Git revision, pinned dependencies, configuration and intended targets before requesting operational acceptance. No production target access or scheduled runs were approved.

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

Cleanup of the remote workspace was not reported. Current guest state is unknown. Deliberate drift detection and remediation were demonstrated locally on synthetic files only and remain deferred remotely. Formal Phase 3.4 acceptance and AUT-01 remain open.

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

