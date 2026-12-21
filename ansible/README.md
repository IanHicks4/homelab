# Phase 3.1 · Local Ansible development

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

Lint covers just the inventory file. There are no plays or roles to test.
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
