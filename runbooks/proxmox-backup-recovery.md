# Proxmox backup and recovery

This runbook covers guest 130 (`codex-lab`), guest 200 (`pihole-lxc`) and the hypervisor configuration. The owner verified the initial captures and archive integrity on Proxmox VE 9.2.11. Guest restoration, boot and service checks are deferred under the owner's December 14 exception. Hypervisor recovery remains untested. [Production evidence](../docs/homelab-v2/backup-production-validation.md#phase-17-infrastructure-protection) · [Change control](../docs/change-control.md)

## Verify the weekly guest backups

1. In Proxmox, confirm `homelab-weekly` targets guests 130 and 200 and uses the approved destination, schedule and retention. Confirm `desktop-proxmox` points to the dedicated backup-only share with the expected identity, encryption and available space. Verify desktop availability for the window. Review LVM-thin data and metadata utilization and volume-group free space before a manual snapshot backup. Escalate capacity or snapshot errors without changing storage settings. [Approved policy](../docs/homelab-v2/recovery-objectives.md#infrastructure-backup-policy)
2. After the scheduled window, verify a successful task and readable archive for each guest. Check guest-agent freeze and thaw and LXC snapshot cleanup where applicable, confirm both guests are still running, and verify native notification receipt. Review the VM archive with Proxmox VMA verification and the LXC archive with Zstandard integrity and tar listing checks. Keep archive listings and exact task and file identities private. A missed run calls for investigation of scheduler, source and destination availability. Preserve the existing archives. [Proxmox backup and restore documentation](https://github.com/proxmox/pve-docs/blob/master/vzdump.adoc)

## Capture host configuration before and after significant changes

Use the SQLite CLI, private root-owned staging, a unique capture name and a protected passphrase source. Inventory the version and capture time. Back up the live `pmxcfs` database through SQLite's online backup facility and run `PRAGMA integrity_check` on the copy. Require exactly `ok`. The following example assumes `stage` is a newly created private directory with a path free of whitespace.

```bash
set -euo pipefail
umask 077
sqlite3 -readonly /var/lib/pve-cluster/config.db ".backup $stage/config.db"
test "$(sqlite3 -readonly "$stage/config.db" 'PRAGMA integrity_check;')" = ok
```

Stage the reviewed Proxmox configuration, network settings, host identity, fstab, APT sources and configuration, and package inventory alongside the database copy. Record original paths, ownership and permissions for recovery. Package only the reviewed staging tree in a fresh archive and check that it lists successfully before encryption. Configuration contents, including identity keys and storage credentials, stay in protected staging and encrypted storage. [SQLite Online Backup API](https://www.sqlite.org/backup.html) · [Proxmox cluster filesystem](https://github.com/proxmox/pve-docs/blob/master/pmxcfs.adoc)

### Encrypt and verify a configuration archive

Use Bash with tracing disabled. Set `archive` to the staged plaintext tar archive, `cipher` to a fresh output path and `passphrase_file` to an independently managed, protected input on the authorized host. GPG loopback with batch mode works without an interactive pinentry prompt and keeps the passphrase out of command arguments.

```bash
gpg --batch --pinentry-mode loopback --passphrase-fd 3 --cipher-algo AES256 \
  --output "$cipher" --symmetric "$archive" 3< "$passphrase_file"
```

Publish the ciphertext under a unique name to the verified desktop destination. Fetch the stored ciphertext to a fresh private path `readback`. Compare its SHA-256 with the local ciphertext. Where the native desktop file is available, PowerShell `Get-FileHash -Algorithm SHA256 -LiteralPath` can check that exact destination file. Verify the decrypted stream against the original plaintext archive before recording publication.

```bash
set -euo pipefail
test "$(sha256sum < "$cipher")" = "$(sha256sum < "$readback")"
plain_hash=$(sha256sum < "$archive")
readback_hash=$(gpg --batch --pinentry-mode loopback --passphrase-fd 3 \
  --decrypt "$readback" 3< "$passphrase_file" | sha256sum)
test "$plain_hash" = "$readback_hash"
```

Keep the archive hashes and capture inventory privately and preserve previous ciphertext copies. Secure the plaintext staging after verification under the operator's existing secret-handling practice. This readback validates access with the available passphrase. Independent credential retrieval remains unverified. [GnuPG passphrase and pinentry options](https://gnupg.org/documentation/manuals/gnupg/GPG-Esoteric-Options.html)

## Recovery planning

These steps require separate owner approval and have yet to be exercised.

- **Guest recovery.** Select the exact archive by guest ID and capture time and repeat its integrity check. Use a compatible isolated Proxmox target with adequate storage and spare guest IDs. Restore the VM with `qmrestore` or the LXC with `pct restore` on the isolated target. Review storage mapping, bridges, bind mounts, external dependencies and identities before boot. Validate VM access and expected services or validate Pi-hole and Unbound on the LXC using the DNS runbook. Record elapsed time, results and unresolved dependencies before considering any production cutover. [Proxmox backup and restore documentation](https://github.com/proxmox/pve-docs/blob/master/vzdump.adoc) · [DNS recovery checks](dns-backup-recovery.md#recovery-planning)
- **Hypervisor recovery.** Retrieve and decrypt the selected configuration archive in protected staging and recheck archive and SQLite integrity. Prepare a compatible isolated host, reconcile node identity, networking, storage mapping, package versions and cluster membership, then follow the Proxmox cluster filesystem recovery procedure. Review the database and configuration before applying them. Confirm management and storage access before restoring guests. [Proxmox cluster filesystem recovery](https://github.com/proxmox/pve-docs/blob/master/pmxcfs.adoc)
