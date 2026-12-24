# Phase 3 · Local Ansible development

[AUT-01](../docs/homelab-v2/phase-3-automation.md) starts with a toolchain
check on codex-lab. Only localhost is in scope. Keep production inventory
and credentials off this controller. Production work requires separate owner
approval and independent validation on the owner's workstation.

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
