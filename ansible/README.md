# Phase 3 · Ansible lab development

[AUT-01](../docs/homelab-v2/phase-3-automation.md) starts with a toolchain
check on codex-lab. Plays 01–05, 07 and 09–11 target localhost there.
Plays 06, 08 and 12 target the remote automation lab. Plays 13 and 14 are for
localhost on VM 170 only. Keep production inventory and credentials
off codex-lab. Production work
requires separate owner approval and independent workstation validation
until the owner accepts the [operational controller](../docs/homelab-v2/phase-3-automation.md#operational-controller).

## Set up from the repository root

The tested baseline is Ubuntu 24.04 LTS on x86-64 with Python 3.12.3.
Have Ubuntu's `python3.12` and `python3.12-venv` packages available.
Use a trusted checkout and package source. For a new environment only,
when `.venv` is absent, run the following.

```bash
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r ansible/requirements.txt
```

For an existing environment, activate it with `source .venv/bin/activate`.
Verify the pins against the package list, excluding pip itself.

```bash
python -m pip check
python -m pip list --format=freeze
ANSIBLE_CONFIG="$PWD/ansible/ansible.cfg" ansible-inventory --graph
```

## Check configuration and targets

Run the remaining commands from `ansible/`. Ansible discovers the local
`ansible.cfg` there unless overridden. From the repository root use the
explicit prefix above for each Ansible command. Check for unexpected
override names without printing their values.

```bash
cd ansible
compgen -e | grep '^ANSIBLE_'
ansible --version
ansible-config dump --only-changed | grep -E '^(CONFIG_FILE|DEFAULT_HOST_LIST|DEFAULT_MODULE_PATH|COLLECTIONS_|HOST_KEY_CHECKING|RETRY_FILES_ENABLED)'
ansible-inventory --graph
ansible-inventory --host localhost
ansible automation_lab --limit localhost --list-hosts
```

Stop on unexpected overrides, paths or hosts. Expect the active environment's
Ansible and Python, this configuration and `inventories/lab/hosts.yml`.
External module and collection roots are `library/` and `collections/` beside
the configuration. Neither directory is required for built-ins. Collection
scanning on Python's search path is off. Host key checking stays on and retry
files are disabled. See the [2.21 configuration reference](https://docs.ansible.com/projects/ansible-core/2.21/reference_appendices/config.html).

These defaults do not isolate execution. Other plugins and module utilities
can use user and system directories. Environment variables, command options
and local files can change behavior. Inspect these before running trusted
code with the current user's permissions.

## Inspect the remote inventory offline

The default inventory (`inventories/lab/hosts.yml`) and playbooks 01–05
remain localhost-only. On codex-lab, select the remote file
explicitly with `-i`. Selecting the whole directory would combine both
inventories. Remote execution requires separate owner approval.

These commands inspect inventory and list targets without connecting.

```bash
ansible-inventory -i inventories/lab/remote.yml --graph
ansible-inventory -i inventories/lab/remote.yml --host automation-lab-01
ansible automation_remote -i inventories/lab/remote.yml --list-hosts
ansible all -i inventories/lab/remote.yml --list-hosts
ansible all --list-hosts
ansible automation_lab --list-hosts
```

Both remote lists should show only the existing SSH alias
`automation-lab-01`, with `ansible_connection` set to `ssh` in the host
inspection. Both default lists should show only `localhost`.

## AUT-01 Exercise 3 · Manage remote configuration

[Play 06](playbooks/06-manage-remote-config.yml) uses the controller's
[`application.conf` fixture](../tests/ansible/fixtures/application.conf)
as the desired content for `~/aut01-config-lab/application.conf` on
`automation-lab-01`. The home directory comes from remote user facts.
The play runs without escalation and requires `ansible-runner` to own
both the directory (`0700`) and file (`0640`).

Validate offline from `ansible/` with the project environment active.

```bash
ansible-playbook -i inventories/lab/remote.yml playbooks/06-manage-remote-config.yml --syntax-check
ansible-playbook -i inventories/lab/remote.yml playbooks/06-manage-remote-config.yml --list-hosts
ansible-playbook -i inventories/lab/remote.yml playbooks/06-manage-remote-config.yml --list-tasks
ansible-playbook playbooks/06-manage-remote-config.yml --list-hosts
yamllint playbooks/06-manage-remote-config.yml
ansible-lint --offline playbooks/06-manage-remote-config.yml
```

Expect only `automation-lab-01` with the remote inventory and zero hosts
with the default inventory. The unmatched group warning is expected.

Remote execution and deliberate drift each require separate owner approval.
The owner reported initial creation and two unchanged repeats in the
[remote exercises](../docs/homelab-v2/phase-3-automation.md#remote-exercises).
The owner [removed the workspace](../docs/homelab-v2/phase-3-automation.md#artifact-cleanup).
Deliberate play 06 content or mode drift testing remains unreported.

Keep the workspace free of concurrent writers. If cleanup is authorized,
verify ownership, types and contents again. Remove only the known exercise
file and then the empty directory. Stop on links or unexpected entries.

## Validate localhost

Proceed only if the graph and preview show exactly one host, `localhost`
in `automation_lab`, with a local connection and `ansible_playbook_python`
as its interpreter. Expect success, `changed=false` and `pong`.

```bash
ansible automation_lab --limit localhost -m ansible.builtin.ping
yamllint inventories/lab/hosts.yml
ansible-lint --offline inventories/lab/hosts.yml
```

The commands above lint the inventory. The audit checks below cover plays and tasks.
Ansible Lint warns about disabled collection scanning and can add its own
collection search path. Verify runtime paths with Ansible itself.

With cryptography 51.0.1, Ansible's `_ssh_agent.py` imports deprecated DSA
support during initialization, even locally. Keep the warning visible and
recheck compatibility on updates. Local success says nothing about SSH
or compatibility after DSA removal.

## Linux maintenance assessment

On codex-lab with the project environment active, run from `ansible/`.

```bash
ansible-playbook playbooks/07-assess-linux-host.yml --list-hosts
ansible-playbook playbooks/07-assess-linux-host.yml --limit localhost
reports="$HOME/.local/state/homelab/assessments/codex-lab"
less "$reports/latest.md"
python -m json.tool "$reports/latest.json" | less
python -B ../tests/ansible/test_linux_assessment.py
```

Play 07 requires unprivileged localhost execution on codex-lab. Play 08
requires the existing verified SSH alias and the unprivileged
`ansible-runner` account on `automation-lab-01`. [Play 14](playbooks/14-assess-controller-linux.yml)
assesses only the operational controller itself. All three check inventory
scope before connecting and verify identity before importing the shared
[linux_assessment role](roles/linux_assessment/tasks/main.yml).

The role gathers selected Ubuntu facts and feeds its
[collector](roles/linux_assessment/files/collect_linux.py) to the target's
`/usr/bin/python3` on standard input. The target needs Ansible-compatible
Python 3. Local dpkg data and system Python APT bindings supply package
evidence. A disconnected guest can return partial results for stale or
missing indexes or missing bindings. Assessment never refreshes APT,
runs Pro, installs packages or reboots.

The controller renders Markdown from the same schema v1 result as JSON
and the terminal. Only the [publisher](../scripts/ansible/linux_assessment.py)
runs with explicit localhost delegation. The publisher uses the local kernel
hostname and effective UID independently of the submitted report. It rejects
root and requires the report host and category to match an approved route.

| Execution host | Inventory target | Report directory | Categories |
|---|---|---|---|
| `codex-lab` | `localhost` | `codex-lab/` | Linux, Docker, registry, releases |
| `codex-lab` | `automation-lab-01` | `automation-lab-01/` | Linux only |
| `automation-mgmt-01` as `ian` | `localhost` | `automation-mgmt-01/` | Linux only |

These directories are under the executing account’s local
`~/.local/state/homelab/assessments/`. Linux reports use `latest.json`
and `latest.md`. No reports are synchronized or transmitted elsewhere
by the publisher. A failed collection can leave earlier reports in place.

Offline checks for plays 07 and 08 from `ansible/` should list one host with the matching
inventory and zero with the other inventory.

```bash
for play in playbooks/07-assess-linux-host.yml playbooks/08-assess-remote-linux.yml; do
  ansible-playbook "$play" --list-hosts
  ansible-playbook -i inventories/lab/remote.yml "$play" --list-hosts
done
ansible-playbook playbooks/07-assess-linux-host.yml --syntax-check
ansible-playbook -i inventories/lab/remote.yml playbooks/08-assess-remote-linux.yml --syntax-check
```

**Future owner exercise only.** Remote execution requires separate approval.
Only offline checks and synthetic publication tests cover the remote path.
Guest identity, collection and delegated publication over SSH remain unverified.

```bash
ansible-playbook -i inventories/lab/remote.yml \
  playbooks/08-assess-remote-linux.yml --limit automation-lab-01
```

### Controller assessment on VM 170

Play 14 requires the sole inventory source `inventories/lab/hosts.yml`,
explicit localhost membership in `automation_lab`, one selected localhost,
a local connection and the project virtual environment interpreter. Before
collection it checks fresh evidence for `automation-mgmt-01`, non-root
`ian` and Ubuntu 24.04 x86_64. No task uses privilege escalation.

For offline validation on codex-lab, activate the pinned project environment
and run from `ansible/`. The remote preview can show implicit localhost.
The synthetic tests evaluate the assertion that rejects this inventory.

```bash
play=playbooks/14-assess-controller-linux.yml
inventory=inventories/lab/hosts.yml
yamllint "$play"
ansible-lint --offline "$play"
ansible-playbook -i "$inventory" "$play" --syntax-check
ansible-playbook -i "$inventory" "$play" --list-hosts
ansible-playbook -i "$inventory" "$play" --list-tasks
ansible-playbook -i inventories/lab/remote.yml "$play" --list-hosts
python -B ../tests/ansible/test_linux_assessment.py
```

**Repeat only after separate approval.** On VM 170 as
`ian`, verify the reviewed checkout, pinned environment and repository
configuration. From the repository root use the full play without extra
variables, task skipping, connection overrides or become.

```bash
source .venv/bin/activate
cd ansible
ansible-playbook -i inventories/lab/hosts.yml \
  playbooks/14-assess-controller-linux.yml --limit localhost
reports="$HOME/.local/state/homelab/assessments/automation-mgmt-01"
less "$reports/latest.md"
python -m json.tool "$reports/latest.json" | less
```

The owner [verified controller publication](../docs/homelab-v2/phase-3-automation.md#controller-maintenance-assessment) on January 1, 2027. The earlier APT
message about 247 packages not upgraded does not establish a security
update count, exploitable vulnerabilities or a maintenance transaction.
Review the evidence before recommending maintenance. Remediation requires
separate owner approval, as do production access, remote target expansion
and recurring runs.

### Interpreting Linux reports

- **Packages** count installed dpkg records (including held packages,
  excluding residual configuration). Findings list each name/architecture
  with a newer policy candidate or security version. Debian version ordering
  applies. Security columns show the highest newer version per local pocket,
  including Pro's separate ESM Apps and Infra indexes. A package can appear
  in multiple counts. Policy can select a different version. Holds and
  dependency resolution may change a future transaction.
- **Evidence** uses JSON null for unknown counts and states. A null security
  version means no newer match when coverage is true, otherwise unknown.
  Coverage records index presence only. The periodic APT success stamp must
  be less than 24 hours old before rounding. It cannot establish individual
  index freshness, completeness or subscription entitlement.
- **Readiness** records the running kernel and checks for `/run/reboot-required`. Absence describes only the
  marker. Root capacity uses `statvfs('/')` with bytes displayed in GiB and
  `100 × used / (used + available)` excluding reserved free blocks.
- **Maintenance** is an additive schema v1 field. The collector samples
  immediately before and after package collection. A matching held POSIX
  or OFD record lock in `/proc/locks` on the dpkg frontend, dpkg, APT lists
  or archives lock counts as activity. Matching uses device and inode.
  An existing lock file alone is harmless.
- **Required observations** include lock visibility and metadata comparisons
  for dpkg status, APT extended states, ordinary and local Pro ESM index
  files and the update-success stamp. The collector compares device, inode,
  size and modification and change times. Absence of extended states, ESM
  lists or the stamp is observable and creation or disappearance counts as
  change. Freshness and source coverage still apply independently. A missing
  dpkg status file or ordinary lists directory, or an unreadable required
  observation, makes stability unknown.
- **Supplementary observations** cover active or transitioning APT daily
  update and upgrade jobs. An unavailable systemd query gives null with
  no status penalty. Enabled timers and the persistent unattended-upgrades
  service are excluded. A daily job may be checking whether work is due.
- **Interpretation** follows `maintenance.before` and `after`, with
  `activity_observed`, `changed` and `unavailable` reported independently.
  Any activity, change or required gap sets `potentially_inconsistent`,
  makes the assessment PARTIAL and puts reassessment first. Retained counts
  can span different package states. Even stable observations cannot
  guarantee an atomic snapshot. Short jobs, namespace limits and alternate APT paths
  can evade sampling. The collector acquires no transaction locks.
- **COMPLETE** requires full coverage, stable observations without
  detected activity and a recent stamp. **PARTIAL**
  retains findings with gaps or stale metadata. **UNKNOWN** marks missing
  evidence. **FAILED** stops execution on prerequisite or publication errors.

The shared publisher returns 0 and prints the destination on success.
Linux assessments translate failures into fixed messages for identity (20),
route (21), payload (22), directory (23), existing destination (24),
staging (25), replacement (26) and internal failure (27). Rendering and
missing or unexpected results have separate safe fallbacks. Inspect local
permissions privately if a safety check fails. Keep raw errors private.

Report publication is the only intended persistent change. Replacing
the report files can produce `changed=1` even with unchanged package
configuration. The helper resolves the account home
from the effective UID, checks destination ownership and rejects links.
Dedicated directories use 0700 and reports use 0600. Both files are staged
before separate atomic replacements. After interruption or failure, check
both UTC timestamps against the run before using either file. Treat package
versions as private. Keep files outside Git and share only after review.
Preserve a private copy before a run if the prior pair must be recoverable.
With separate approval, verify the directory, ownership and file types,
then remove only the generated pair or restore a verified prior pair.
Reverting Git does not restore reports. Maintenance requires separate approval.

## Local Docker host assessment

Play 09 inventories installed Docker state on codex-lab only. Docker group
access is effectively root-level access. Use a trusted checkout and the
existing unprivileged account. The role requires no `DOCKER_*` overrides,
the existing CLI and a root:docker socket at `/var/run/docker.sock` (0660).
Every query explicitly selects `--host unix:///var/run/docker.sock`.
Stop on unexpected identity, socket or permission conditions.

From `ansible/` with the project environment active, verify localhost only.

```bash
ansible-playbook playbooks/09-assess-docker-host.yml --list-hosts
ansible-playbook playbooks/09-assess-docker-host.yml --limit localhost
reports="$HOME/.local/state/homelab/assessments/codex-lab"
less "$reports/docker-latest.md"
python -m json.tool "$reports/docker-latest.json" | less
python -B ../tests/ansible/test_docker_assessment.py
```

The role reads selected CLI fields into Docker schema v1. Only controller
publication changes files. The private pair (0600) shares the Linux report
directory (0700) with separate filenames. Check both timestamps after a
failed run. Treat object names, labels and versions as private.

- Counts include stopped (exited) containers. A stopped container can be
  intentional. Health `none` means no configured check. `unknown` means a
  check lacks usable status. Restart counts describe prior activity.
- Containers link to full local image IDs. Multiple tags can name one image.
  A moved tag now points elsewhere locally. A null comparison means there
  was no comparable local tag. Repository digests record content identity
  known locally and may be absent. No upstream manifest is requested.
- Floating includes implicit latest, latest and release. Major, version
  family, explicit version, digest pin, bare image ID and unknown styles
  describe syntax. Actual application version evidence comes from a selected
  OCI label when available. Tags alone cannot establish version or freshness.
- Empty inventories are valid. Missing optional metadata can be null.
  Detected inventory races or collection gaps produce PARTIAL results with
  counts for inspected objects. Required query failures stop publication.
  Dangling uses Docker’s filter. Other unassociated images are counted
  separately. Neither observation authorizes removal.

Registry updates and vulnerability applicability remain `NOT_ASSESSED`.
No container operations or maintenance are performed.

## Registry identity assessment

Play 10 reads the existing private Docker schema v1 snapshot on codex-lab
as `ian`. It never runs play 09. From `ansible/` with the project environment
active, use:

```bash
ansible-playbook playbooks/10-assess-registry-updates.yml --limit localhost
reports="$HOME/.local/state/homelab/assessments/codex-lab"
less "$reports/registry-latest.md"
python -m json.tool "$reports/registry-latest.json" | less
python -B ../tests/ansible/test_registry_assessment.py
```

Play 10 uses Python's standard-library HTTPS client and system TLS trust.
Its fixed linux/amd64 references and endpoints are:

| Reference | Manifest host | Anonymous pull token endpoint |
| --- | --- | --- |
| `docker.io/library/hello-world:latest` | `registry-1.docker.io` | `auth.docker.io/token` |
| `ghcr.io/immich-app/immich-server:v4.0.1` | `ghcr.io` | `ghcr.io/token` |
| `lscr.io/linuxserver/sonarr:latest` | `lscr.io` and its [GHCR backend](https://docs.linuxserver.io/FAQ/) | `ghcr.io/token` |

Only an exact LSCR-to-GHCR HTTPS redirect retaining the manifest path
is accepted. Bearer challenges must match the fixed realm, service and
repository pull scope. Tokens stay in memory for one repository. Requests
are sequential with no automatic retries. Per reference, allow eight
requests and 40 seconds total, with eight-second socket timeouts, 4 MiB
manifest and 64 KiB token response limits. Rate limits and unexpected
challenges or redirects can leave PARTIAL evidence.

The protected reports (0600) separate Docker inventory time, registry
observation times and query outcomes. Inventory cannot add targets.
References without matching container evidence are compatibility checks
(NO_LOCAL_BASELINE). A malformed or unsafe source stops publication.
Check timestamps after a failure.

The client hashes original manifest bytes and verifies immutable SHA-256
requests and any Docker-Content-Digest header. MATCH requires a matching
repository or selected platform descriptor. If a repository digest differs,
the client resolves that historical descriptor in the same repository when
needed. INDEX_CHANGED_PLATFORM_MATCH means different indexes select the same
platform manifest. CONTENT_CHANGED requires different comparable platform
manifests. A missing or ambiguous platform, unavailable history or insufficient
standalone manifest evidence can leave the comparison unknown even when the
current query succeeds. An image ID alone cannot identify a configuration
digest. No blobs or layers are downloaded. Content changes establish neither
release order nor maintenance advice. Vulnerabilities are outside scope.

## Immich release assessment

Play 11 compares public Immich releases with the owner's historical
[service inventory record](../docs/service-inventory.md#immich). It runs
only as `ian` on codex-lab. With the project environment active, run from
`ansible/`:

```bash
ansible-playbook playbooks/11-assess-application-releases.yml --limit localhost
reports="$HOME/.local/state/homelab/assessments/codex-lab"
less "$reports/releases-latest.md"
python -m json.tool "$reports/releases-latest.json" | less
python -B ../tests/ansible/test_release_assessment.py
```

Maintain `BASELINE` in the [collector](roles/release_assessment/files/releases.py)
after owner confirmation. The collector reads neither production nor Markdown.
It uses anonymous verified HTTPS only for the Immich GitHub releases listing
(up to six pages of 100) and latest release. It rejects redirects and limits
each response to 12 MiB, socket waits to 10 seconds and the run to 60 seconds.
It never follows note links or downloads assets.

GitHub latest and the highest observed stable numeric version are separate.
Drafts and prereleases are excluded. Nonstandard tags predating the baseline
release are counted separately. Undated or potentially overlapping exclusions,
disagreement, missing baseline coverage or incomplete pagination make evidence
PARTIAL. CURRENT requires agreement and sufficient history. BASELINE_AHEAD
flags a record beyond observed versions. A newer observed release still
requires review even with gaps. UNKNOWN means the comparison is inconclusive.
A failed run leaves previous reports in place. Check timestamps after failure.

Newer versions appear in ascending order with changes relative to the
preceding step. Each review topic retains at most one sanitized 140-character
excerpt per release. Check the complete notes and
[Immich upgrade guidance](https://docs.immich.app/install/upgrading/)
before any separately approved maintenance. Automated indicators cannot
establish compatibility or upgrade safety. Only publication replaces the
private release reports (0600).

## Update, recreate or roll back

Keep the working environment intact. For a rebuild, use a fresh directory
from `mktemp -d /tmp/aut01.XXXXXXXX` in place of `.venv` in the setup steps.
For updates, resolve the three reviewed direct pins in a fresh environment,
inspect `python -m pip list --format=freeze` and dependency metadata, then
review each added, removed or changed transitive pin. Exclude pip, local
references and unrelated packages. Rebuild again from the proposed file,
compare all package names and versions and repeat the checks before review.
Version pins do not verify artifact hashes.

If checks fail, deactivate the candidate, return to the previous reviewed
configuration and reactivate the preserved environment. Repeat the checks.
Revert a merged change through review if needed. If reverting the ignore
rule, keep virtual environments outside the checkout before staging files.

## Phase 3.2 · Synthetic drift audit

Run from a trusted checkout on codex-lab with the project environment active.
The owner exercises validate localhost (01), write a synthetic application
configuration (02) and inspect its metadata (03). Only 02 manages the file.
The following entry points are read-only.

- [04](playbooks/04-audit-config.yml) reports one result for `application.conf`.
- [05](playbooks/05-audit-resources.yml) reports totals and ordered results
  for the three inert Compose examples in [resources.yml](vars/resources.yml).
  Each fixture has an empty services map and a distinct synthetic marker.

Both import [audit.yml](playbooks/tasks/audit.yml). It validates local scope,
the private workspace and the full resource list. Each entry has a unique
`id`, a `reference` under `tests/ansible/fixtures`, a unique `destination`
under `AUT01_LAB_DIR`, a quoted mode and `ownership: operator`. Names are
single components starting with a lowercase letter or digit. The operator's
numeric UID and GID and the declared mode determine deployment metadata.
Git supplies expected file contents only.

[Reference checks](playbooks/tasks/reference.yml) require all fixtures to
be readable regular files before [classification](playbooks/tasks/classify.yml)
starts. Each iteration resets its evidence, checks type before reading,
compares SHA-256 and checks mode, UID and GID independently. The audit
verifies that result identifiers match the entire input list in order.

### Regression suite

From the repository root with the existing virtual environment, run

```bash
.venv/bin/python -B tests/ansible/test_audit.py
```

The standard-library suite uses the actual playbooks, project configuration,
explicit lab inventory and `--limit localhost`. Each test overrides the
workspace, isolates Ansible's home and removes both temporary directories
with verification. It decodes the default callback's JSON messages, checks
types and expected results, and compares filesystem snapshots around each
run. Keep the default output callback. Each subprocess has a 60-second
timeout. A user able to read mode 0000 will skip the unreadable-file test.

### Reproduce two missing definitions

From the repository root run this whole Bash subshell. It creates a new
private workspace, preserves any existing operator variable outside the
subshell and removes only its own directory on exit. The shell stages,
deletes and restores test files. The audits only inspect them.

```bash
(
  set -eu
  source .venv/bin/activate
  cd ansible
  lab=$(mktemp -d /tmp/aut01-lab.XXXXXXXX)
  trap 'rm -rf -- "$lab"' EXIT
  export AUT01_LAB_DIR="$lab"
  stage_example() {
    install -m 0640 "../tests/ansible/fixtures/$1" "$lab/$1"
  }
  audit_examples() {
    ansible-playbook playbooks/05-audit-resources.yml --limit localhost
  }
  stage_example application.conf
  ansible-playbook playbooks/04-audit-config.yml --limit localhost
  stage_example homepage.compose.yml
  stage_example it-tools.compose.yml
  stage_example jellyfin.compose.yml
  audit_examples
  rm -- "$lab/homepage.compose.yml" "$lab/it-tools.compose.yml"
  audit_examples
  test ! -e "$lab/homepage.compose.yml"
  test ! -e "$lab/it-tools.compose.yml"
  stage_example homepage.compose.yml
  stage_example it-tools.compose.yml
  audit_examples
)
```

Expect 04 to return one object like a row below with resource
`application.conf` and finding `MATCH`. Expect 05 to report three matches
before deletion and after restoration. The intermediate report is

```json
{
  "compliant": false,
  "total": 3,
  "compliant_count": 1,
  "noncompliant_count": 2,
  "results": [
    {"resource": "homepage", "compliant": false, "findings": ["MISSING"]},
    {"resource": "it-tools", "compliant": false, "findings": ["MISSING"]},
    {"resource": "jellyfin", "compliant": true, "findings": ["MATCH"]}
  ]
}
```

Only `MATCH` is compliant. `MISSING` confirms absence. Links and other
nonregular objects produce `UNEXPECTED_TYPE`. A regular file can have
`CONTENT_DRIFT`, `METADATA_DRIFT` or both. `UNKNOWN` means incomplete
evidence and can accompany confirmed drift. Read the report even when the
recap shows zero failures. Invalid prerequisites stop the play before a
report. No audit repairs files or determines deployment eligibility.

Use a stable private directory with no concurrent writers. Separate path
checks and reads cannot guarantee an atomic snapshot. Reading may update
access times. Tests do not change ownership or exercise remote hosts,
runtime health, rendered templates or real Compose deployments.

## Disposable Ubuntu managed node

For SSH practice on codex-lab, use the [foreground launcher](../tests/ansible/qemu_node.py).
The default inventory and playbooks 01–05 still require localhost. This
exercise creates no inventory and uses no relay, production credentials,
host sudo, bridge or host network reconfiguration.

From the repository root in **terminal 1**, run as an ordinary user.

```sh
python3 -IB tests/ansible/qemu_node.py
```

Allow several minutes for software emulation. Wait for `Ready`. In
**terminal 2**, copy the exact SSH command printed by terminal 1.
It has the following form, with a different private directory each run.

```sh
ssh -F /tmp/aut01-node-XXXXXXXX/ssh_config node
```

The generated SSH configuration selects `ansible-lab@127.0.0.1` on TCP
22222, its temporary identity and a strictly pinned host key obtained
from the private serial console. The launcher prints the identity and
known_hosts paths for your own exercises. Use only that run's paths.
Keep host key checking enabled and avoid reusing SSH control sockets
across runs. Do not copy runtime files into Git or change the existing
localhost safeguards. The guest has Python 3, a locked password and no
sudo authorization. Work under the guest user's home directory.

Type `exit` in terminal 2 to disconnect. **Press Ctrl+C in terminal 1**
to request poweroff and destroy the node. Wait for `Node removed` before
restarting. The launcher allows 90 seconds for shutdown before forcibly
stopping its own QEMU process. Guest changes and keys are disposable.
A new invocation starts from the original image. If TCP 22222 is
occupied, stop and identify its owner. Never terminate an unrelated
process or broaden the bind address.

### Prerequisites and validation

Use Python 3.11+, qemu-system-x86_64, qemu-img, genisoimage, ssh,
ssh-keygen and ss. Supply the existing read-only Ubuntu 24.04 QCOW2 at
`~/labs/aut01-validation/images/ubuntu-24.04-server-cloudimg-amd64.img`.
The launcher checks its pinned SHA-256 before and after each run.
It uses two TCG vCPUs, 2048 MiB RAM, a private 6 GiB overlay and a
read-only NoCloud CD. No shared host filesystem is attached.

To validate and automatically tear down one guest, run the following
from the repository root. Repeat for another independent instance.

```sh
python3 -IB tests/ansible/qemu_node.py --self-test
```

The single restricted user-mode NIC has IPv6 disabled. The guest uses
10.0.2.15/24 without a default route or DNS server. Only the explicit
IPv4 loopback SSH forward is intended to reach it. Other local host
processes can attempt connections, so protect the private workspace.
The launcher checks listener ownership, cloud-init status, identity and
guest network state. The self-test also rejects a different client key
and a missing host pin, tests the virtual host alias against a temporary
loopback listener and checks routes to documentation addresses without
sending external traffic. These are sampled checks of QEMU user networking.
The existing offline network regressions continue to use `-nic none`.

## Milestone 5B.1 · Ubuntu baseline

[Play 12](playbooks/12-manage-linux-baseline.yml) adopts administrative
packages and UTC on the single remote lab guest. See the
[role guide](roles/linux_baseline/README.md) for inputs, evidence,
privilege requirements, future exercises and rollback.

See [VM 160 validation](../docs/homelab-v2/phase-3-automation.md#linux-baseline-validation-on-vm-160)
for the isolated deployment and timezone drift results. Further remote
runs require separate owner approval.
From this directory with the project virtual environment active, use these
offline checks.

```bash
play=playbooks/12-manage-linux-baseline.yml
inventory=inventories/lab/remote.yml
yamllint "$play" roles/linux_baseline
ansible-lint --offline "$play" roles/linux_baseline
ansible-playbook "$play" --list-hosts
ansible-playbook -i "$inventory" "$play" --list-hosts
ansible-playbook -i "$inventory" "$play" --list-tasks
ansible-playbook -i "$inventory" "$play" --syntax-check
python -B ../tests/ansible/test_linux_baseline.py
```

Expect zero default targets and only `automation-lab-01` with the explicit
inventory. The synthetic tests evaluate conditions without running a play.

## Milestone 5C.3 · Controller self-management

[Play 13](playbooks/13-manage-controller-baseline.yml) applies the same
[Ubuntu role](roles/linux_baseline/README.md) locally on
`automation-mgmt-01` as `ian`. Play 12 remains restricted to VM 160 over
SSH. Neither caller delegates baseline tasks. Play 13 checks for exactly
one inventory source, explicit localhost membership in `automation_lab`,
one selected host, a local connection and the checkout’s `.venv/bin/python`
for Ansible and module execution. The role verifies fresh Ubuntu 24.04
x86_64, hostname and non-root account facts before configuration changes.

### Offline validation on codex-lab

Use the pinned project environment activated above and run from `ansible/`.
Only implementation and offline validation are authorized for this milestone.

```bash
play=playbooks/13-manage-controller-baseline.yml
inventory=inventories/lab/hosts.yml
yamllint "$play" roles/linux_baseline
ansible-lint --offline "$play" roles/linux_baseline
ansible-playbook -i "$inventory" "$play" --syntax-check
ansible-playbook -i "$inventory" "$play" --list-tasks
ansible-playbook -i "$inventory" "$play" --list-hosts
ansible-playbook -i inventories/lab/remote.yml "$play" --list-hosts
python -B ../tests/ansible/test_linux_baseline.py
```

The local inventory selects only localhost. Ansible can also show implicit
localhost with the remote inventory. Previews do not evaluate assertions.
The synthetic tests exercise the guard and reject the remote source.

### Future owner runs on VM 170 only

The owner demonstrated [deployment and idempotency](../docs/homelab-v2/phase-3-automation.md#controller-baseline-adoption).
The owner verified authenticated local Ansible elevation during
[scoped acceptance](../docs/homelab-v2/phase-3-automation.md#vm-170-scoped-acceptance).
Further deployment, production access and scheduling require separate approval. Follow the [controller approval requirements](../docs/homelab-v2/phase-3-automation.md#operational-controller).

After separate approval, verify the reviewed checkout and pins on VM 170,
activate its project environment and work from `ansible/` as `ian`.
Record the original timezone, package versions and marks. Use the
interactive sudo prompt when previewing the transaction.

```bash
ansible-playbook -i inventories/lab/hosts.yml playbooks/13-manage-controller-baseline.yml \
  --ask-become-pass --check --diff
```

Review dependencies and any related upgrades or service effects. Apply
only after explicit owner approval of the proposed changes.

```bash
ansible-playbook -i inventories/lab/hosts.yml playbooks/13-manage-controller-baseline.yml \
  --ask-become-pass
```

Verify the resulting packages, marks and timezone. On a compliant controller
expect `changed=0` with privileged APT and timezone correction skipped.
Follow the [role rollback guidance](roles/linux_baseline/README.md#rollback)
for selective recovery. Reverting Git alone leaves applied changes in place.

## Conservative maintenance preview

[Playbook 15](playbooks/15-plan-linux-maintenance.yml) is a local Ubuntu
24.04 x86_64 preview for unprivileged `ian` on codex-lab. Playbooks 07,
08 and 14 remain informational assessments. Baseline management remains
separate. There is no apply option, selected-package mode or remote target.

### Offline validation

From the repository root with the pinned environment active, run the
mocked planner suite and static checks without invoking APT.

```bash
python -B tests/ansible/test_linux_maintenance.py
cd ansible
yamllint roles/linux_maintenance playbooks/15-plan-linux-maintenance.yml
ansible-lint --offline roles/linux_maintenance playbooks/15-plan-linux-maintenance.yml
ansible-playbook -i inventories/lab/hosts.yml playbooks/15-plan-linux-maintenance.yml --limit localhost --syntax-check
```

### Native offline integration

From the repository root, run the [integration suite](../tests/ansible/test_apt_integration.py)
as an unprivileged user. The suite targets Ubuntu 24.04 and was exercised
with APT 2.8.4. Missing system Python, Python APT bindings, `apt-get` or
the local file method produces a skip. A skip provides no resolver evidence.

```bash
.venv/bin/python -IB tests/ansible/test_apt_integration.py -v
```

Each case uses a new system-Python process and private temporary directory.
The worker sets `APT_CONFIG` before libapt initialization, verifies resolved
paths and checks the source list. It generates dpkg status, automatic marks,
Release and Packages records directly. No update command, package archive
or installation is needed. The only acquisition method is local file access.
The dpkg executable path is deliberately absent. The suite restricts the
command to bounded simulations, checks for workspace changes and verifies
cleanup. Never run a fixture command against the host.

The planner reads native package state and validates real C-locale output.
One test replays an earlier simulation against a different synthetic
candidate. Activity, freshness, reboot and space observations are simulated.
Test-only path checks replace the operational configuration check. The
operational playbook, account checks and publisher do not run. Synthetic
`trusted=yes` file sources exercise origin comparisons without demonstrating
Ubuntu signature trust. A fixed synthetic identifier drives phasing.

### Future authorized local preview

Runtime validation requires separate approval. From `ansible/` in a trusted,
reviewed checkout with the pinned project environment active, use exactly
the explicit local inventory and limit below. Do not override variables,
interpreters, connection settings or task selection. Ansible variables
and task skipping are under operator control. Guards prevent ordinary
scope mistakes and cannot sandbox an untrusted operator.

```bash
ansible-playbook -i inventories/lab/hosts.yml playbooks/15-plan-linux-maintenance.yml --limit localhost
```

The only intended durable writes are private `maintenance-latest.json` and
`maintenance-latest.md` under `~/.local/state/homelab/assessments/codex-lab/`.
Publication can report changed. Check both timestamps and host after any
failure. Staging protects individual replacements. Earlier reports may
survive or the pair may contain different runs. Never commit package
evidence or raw resolver output.

### Reading a plan

Maintenance schema v1 records the resolver, UTC collection time, installed
count and database health, metadata, holds, deferrals, operations, marks,
review flags and gaps. Separate `status` (evidence completeness) and
`policy_eligible` (transaction checks) feed the outcome. Null means unknown.

| Outcome | Meaning |
| --- | --- |
| `REVIEW_READY` | Complete evidence and no detected policy violation. Owner review only. |
| `BLOCKED` | Complete evidence with a disallowed change. |
| `INSUFFICIENT_EVIDENCE` | Unstable or missing inputs, unsupported configuration or inconsistent resolver evidence. Repeat after investigation. |
| `TECHNICAL_FAILURE` | Resolver, binding or cache failure. The play fails after publishing diagnostic evidence when possible. Scope and publication failures can leave no new pair. |

`NO_OP` means zero validated operations. Deferrals and stale indexes can
still exist. An unknown transaction never counts as zero. A policy pass
alone cannot establish readiness. No outcome authorizes installation.

### Resolver and limitations

- The [helper](roles/linux_maintenance/files/plan_packages.py) reads system
  Python APT bindings with both binary caches disabled. It checks dpkg
  states, broken dependencies and local Ubuntu main indexes for release,
  updates and security. Each pocket must supply actual package versions for
  amd64 and each installed foreign architecture. Empty indexes can otherwise
  conceal upgrades. `metadata.missing_indexes` lists missing architecture and
  pocket pairs. Nonempty indexes can still be incomplete. Missing prerequisites
  never trigger repair.
- A fixed 90-second C-locale `apt-get --simulate --no-remove upgrade`
  uses existing indexes with new dependencies, automatic removal, hold
  overrides and broken-package recovery disabled. `Dir::Log::Planner=`
  disables the EIPP log that simulation can write to a writable log directory.
  APT's separate
  `APT::Get::HideAutoRemove=true` suppresses the unused-package advisory.
  Any surviving notice fails closed as unexpected output. The planner rejects
  conflicting options, apt-get binary overrides, alternate state paths
  and forced phasing. Native phasing and normal policy selection remain
  with APT. This assumes trusted system configuration. Unprivileged
  visibility, configuration changes and privileged resolution may differ.
- C-locale package lists, summary, unpack and matching configure records
  must agree. Standalone configuration, unknown output, stderr diagnostics
  and version or architecture conflicts prevent review. Text formats can
  change. APT 2.8.4 can append transient dependency annotations during
  simultaneous upgrades of the same package on two architectures. The
  parser treats these as insufficient evidence. The reported resolver
  version comes from system libapt.
- Only upgrades of installed packages to a single trusted Ubuntu origin
  in noble, noble-updates or noble-security qualify. Multiple sources
  (even overlapping pockets), ESM, third parties, held changes, new installs,
  removals, downgrades and reinstalls block review. APT trust and Release
  fields depend on configured sources. Installed versions may have only
  local dpkg records. Known installed origins are checked where available.
  Index matches cannot prove historical provenance. Automatic/manual marks
  describe current state. No marks are changed.
- A newer unselected candidate has unknown cause unless the resolver
  explicitly reports phasing. Holds are recorded independently. Review
  flags use package-name prefixes for kernel, boot, networking,
  authentication, storage and container runtime involvement. They cannot
  establish service impact or recovery requirements.
- The planner samples fresh [assessment evidence](#interpreting-linux-reports)
  around resolution. Activity, changed state, missing mandatory observations
  and a missing, future or at least 24-hour-old success stamp prevent review.
  The stamp cannot establish individual index freshness. A missing ESM
  assessment count does not affect this Ubuntu-only policy. Reboot markers
  and available bytes are advisory context for later recovery and capacity
  review. Neither is a transaction input.
- Simulation takes no transaction lock. Before any future execution design,
  separately validate real Ubuntu output, lock visibility, phasing, marks,
  source policy, private reporting and absence of package-state writes.
  Any future apply requires renewed state and transaction checks under
  appropriate locking, risk-based recovery preparation and owner approval.
