# Phase 3 infrastructure automation

The owner approved the AUT-01 design on December 20, 2026. Discovery and design are complete. Implementation, lab access, production inspection and deployment each remain subject to their own scope and approval. [ADR-018](architecture-decisions.md) records the decision.

## Configuration ownership

Git holds the reviewed desired state for explicitly adopted resources. A merge makes a revision available for promotion. It says nothing about what is currently deployed.

| Decision | Operating rule |
|---|---|
| Execution | Use codex-lab for development and lab validation only. The owner runs production tasks from Mint or a suitable Linux environment on the desktop. Verify each workstation independently against the same revision and dependencies. Defer a dedicated controller. |
| Dependencies | Use a project virtual environment with reviewed, pinned versions of ansible-core, ansible-lint and yamllint. Verify the active configuration and plugin paths. Add collections only for demonstrated needs. |
| Repository | Introduce configuration, dependencies, inventories, playbooks and roles under `ansible/` as needed. Put fixtures and regression tests under `tests/ansible/`. Reference existing Compose, configuration and deployment sources in place. |
| Inventory | Start with static YAML in `ansible/inventories/lab/`. Keep future production inventory separate. YAML owns execution targets, groups and variables. Markdown explains responsibilities and dependencies. Reconcile discrepancies before targeting a host. |
| Secrets | Use synthetic values first. Separate identities by environment and workstation, verify SSH host identity and grant only required access. Keep credentials in protected storage and only safe references in Git. Suppress sensitive output and diffs. Defer new secret tooling. |
| Drift | Existing resources start unmanaged and untouched. Audit-only resources permit inspection and reporting within approved scope. Managed resources additionally permit explicitly approved reconciliation. No automatic repair. |
| Provisioning | Proxmox provides virtual hardware, cloud-init bootstraps guest identity, networking and access, Ansible maintains adopted resources and Compose defines application stacks. Preserve existing backup release ownership. |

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
lab work. Production execution remains on an owner workstation.

Opening administrative TCP 22 to codex-lab would require less maintenance
but would expose the hypervisor's general SSH listener to the controller.
A separate OpenSSH service adds a unit and startup dependency while
preserving the existing management boundary.

- Bind the proposed listener only to P360's Tailnet IPv4 address. Confirm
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

This is design approval only. Validate in disposable guests before seeking
approval for a listener, policy amendment or alias migration. Restore and
verify both backup paths first. Require negative tests for administrative
access, forwarding and cross-lab selectors. For a failed rollout, restore
the prior aliases and policy, withdraw the new listener and recheck owner
access. The prior state includes the [backup connectivity failure](phase-3-network-validation.md#relay-dependency-check).
Rollback alone cannot establish recovery.

The [D5.2 listener candidate](../../runbooks/lab-relay.md) retains the
backup password lock, enables PAM account and session checks and selects
the existing backup dispatcher path. Authentication remains public-key
only. The [D5.5 guard](phase-3-network-validation.md#d55-restricted-relay-firewall-candidate)
requires independent host filtering before the listener starts.
Live dispatcher integration, administrative restrictions, policy
promotion and alias migration require separate review.
AUT-01 and NET-03a remain open.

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

The owner verified [P360 bridge and namespace deployment](phase-3-network-validation.md) through systemd enablement on December 25, 2026. Phase 3.3 remains open pending P360 cold-boot validation, guest port review, filtering, permitted management, denied paths and disposable guest reset.

Preserve the backup guests and relay. Existing backup permissions do not authorize automation access. Guest selection and desktop execution details remain open.

Keep runtime evidence outside Git. Follow [change control](../change-control.md) and the [review checklist](../pr-review-checklist.md). DNS modernization stays in Phase 4 and general guest lifecycle work in Phase 5.
