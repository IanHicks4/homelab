# Proxmox backup and recovery

This runbook covers guest 130 (`codex-lab`), guest 200 (`pihole-lxc`) and the hypervisor configuration. The owner verified the initial captures and archive integrity on Proxmox VE 9.2.11. Guest restoration, boot and service checks are deferred under the owner's December 14 exception. Hypervisor recovery remains untested. [Production evidence](../docs/homelab-v2/backup-production-validation.md#phase-17-infrastructure-protection) · [Change control](../docs/change-control.md)

## Verify the weekly guest backups

1. In Proxmox, confirm `homelab-weekly` targets guests 130 and 200 and uses the approved destination, schedule and retention. Confirm `desktop-proxmox` points to the dedicated backup-only share with the expected identity, encryption and available space. Verify desktop availability for the window. Review LVM-thin data and metadata utilization and volume-group free space before a manual snapshot backup. Escalate capacity or snapshot errors without changing storage settings. [Approved policy](../docs/homelab-v2/recovery-objectives.md#infrastructure-backup-policy)
2. After the scheduled window, verify a successful task and readable archive for each guest. Check guest-agent freeze and thaw and LXC snapshot cleanup where applicable, confirm both guests are still running, and verify native notification receipt. Review the VM archive with Proxmox VMA verification and the LXC archive with Zstandard integrity and tar listing checks. Keep archive listings and exact task and file identities private. A missed run calls for investigation of scheduler, source and destination availability. Preserve the existing archives. [Proxmox backup and restore documentation](https://github.com/proxmox/pve-docs/blob/master/vzdump.adoc)

## Capture host configuration before and after significant changes

Run the capture steps in order in one dedicated root Bash session with tracing disabled. Create private local staging and record the host version and capture time. The Python standard-library SQLite backup API copies the live `pmxcfs` database through a read-only connection. Verify the copy with `PRAGMA integrity_check`.

```bash
set +x
set -euo pipefail
umask 077
stage=$(mktemp -d)
trap 'unset passphrase; rm -rf -- "$stage"' EXIT
trap 'exit 129' HUP
trap 'exit 130' INT
trap 'exit 143' TERM
mkdir -- "$stage/capture"

python3 - "$stage/capture/config.db" <<'PYTHON'
from contextlib import closing
from pathlib import Path
import sqlite3
import sys

source = Path("/var/lib/pve-cluster/config.db").as_uri() + "?mode=ro"
with closing(sqlite3.connect(source, uri=True)) as live, closing(sqlite3.connect(sys.argv[1])) as copy:
    live.backup(copy)
    if copy.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
        raise SystemExit("Proxmox configuration database failed integrity_check")
PYTHON
```

Stage the reviewed Proxmox configuration, network settings, host identity, fstab, APT sources and configuration, and package inventory alongside the database copy. Record original paths, ownership and permissions for recovery. Package only the reviewed capture tree and check that the archive lists successfully. Configuration contents, including identity keys and storage credentials, stay in protected staging and encrypted storage. [SQLite Online Backup API](https://www.sqlite.org/backup.html) · [Proxmox cluster filesystem](https://github.com/proxmox/pve-docs/blob/master/pmxcfs.adoc)

```bash
archive=$stage/config.tar
tar -cf "$archive" -C "$stage/capture" .
tar -tf "$archive" >/dev/null
```

### Encrypt and verify a configuration archive

Set `cipher` to a fresh path in private staging. Enter the passphrase at the terminal with echo disabled. Keep it in the shell for encryption and readback, then unset it. Bash feeds it through standard input to GPG batch loopback, without a persistent passphrase file. Use the verification function on a fresh copy read back from the destination.

```bash
cipher=$stage/config.tar.gpg
unset passphrase
IFS= read -r -s -p 'Archive passphrase: ' passphrase </dev/tty
printf '\n' >&2
test -n "$passphrase"
printf '%s\n' "$passphrase" | gpg --batch --pinentry-mode loopback \
  --passphrase-fd 0 --cipher-algo AES256 --output "$cipher" --symmetric "$archive"

verify_archive() {
  local stored=$1 expected actual
  expected=$(sha256sum < "$cipher") || return 1
  actual=$(sha256sum < "$stored") || return 1
  [[ $expected == "$actual" ]] || return 1
  expected=$(sha256sum < "$archive") || return 1
  actual=$(printf '%s\n' "$passphrase" | gpg --batch --pinentry-mode loopback \
    --passphrase-fd 0 --decrypt "$stored" | sha256sum) || return 1
  [[ $expected == "$actual" ]]
}
```

This readback verifies access with the available passphrase. Independent credential retrieval remains unverified. [GnuPG passphrase and pinentry options](https://gnupg.org/documentation/manuals/gnupg/GPG-Esoteric-Options.html)

### Publish the Proxmox capture to SMB

Set `backup_mount`, `backup_source` and `publish_dir` from the approved configuration archive destination. Use a new timestamped filename in `archive_name` ending in `.tar.gpg`, and set `release` to the reviewed homelab checkout. The shared helper triggers an automount if present and checks the visible mount ID, CIFS type and exact share source. Confirm the publication directory resolves canonically on that mount before writing. [Mount check](../scripts/backups/lib/backup-common.sh)

```bash
(
  source "$release/scripts/backups/lib/backup-common.sh"
  backup_require_mount destination "$backup_mount" cifs "$backup_source"
  [[ $publish_dir == "$backup_mount" || $publish_dir == "$backup_mount/"* ]]
  [[ $(realpath -e -- "$publish_dir") == "$publish_dir" ]]
  cd -- "$publish_dir"
  [[ $(findmnt --kernel --target . --uniq --noheadings --raw --output TARGET) == "$backup_mount" ]]
  [[ $archive_name =~ ^[A-Za-z0-9][A-Za-z0-9._-]*\.tar\.gpg$ ]]
  [[ ! -e $archive_name && ! -L $archive_name ]]

  partial=$(mktemp -- ".$archive_name.partial.XXXXXXXX")
  cp -- "$cipher" "$partial"
  cp -- "$partial" "$stage/readback.gpg"
  verify_archive "$stage/readback.gpg"
  mv -nT -- "$partial" "$archive_name"
  [[ ! -e $partial && ! -L $partial && -f $archive_name && ! -L $archive_name ]]
)
unset passphrase
```

Record success only after the verified partial archive becomes the final name. Preserve existing archives. If publication stops with a partial file, keep it separate from completed archives and investigate before retrying with a fresh name. Exit the capture shell when finished so its trap removes private staging, including the plaintext archive and readback copy.

## Recovery planning

These steps require separate owner approval and have yet to be exercised.

- **Guest recovery.** Select the exact archive by guest ID and capture time and repeat its integrity check. Use a compatible isolated Proxmox target with adequate storage and spare guest IDs. Restore the VM with `qmrestore` or the LXC with `pct restore` on the isolated target. Review storage mapping, bridges, bind mounts, external dependencies and identities before boot. Validate VM access and expected services or validate Pi-hole and Unbound on the LXC using the DNS runbook. Record elapsed time, results and unresolved dependencies before considering any production cutover. [Proxmox backup and restore documentation](https://github.com/proxmox/pve-docs/blob/master/vzdump.adoc) · [DNS recovery checks](dns-backup-recovery.md#recovery-planning)
- **Hypervisor recovery.** Retrieve and decrypt the selected configuration archive in protected staging and recheck archive and SQLite integrity. Prepare a compatible isolated host, reconcile node identity, networking, storage mapping, package versions and cluster membership, then follow the Proxmox cluster filesystem recovery procedure. Review the database and configuration before applying them. Confirm management and storage access before restoring guests. [Proxmox cluster filesystem recovery](https://github.com/proxmox/pve-docs/blob/master/pmxcfs.adoc)
