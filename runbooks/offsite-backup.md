# Immich and Vaultwarden offsite backups

The owner provisions and deploys this service after approval. It runs at 02:30, 08:30, 14:30 and 20:30 UTC with a catch-up run after downtime. The offsets give the 06:00 and 18:00 UTC Immich backup windows time to publish. Each run selects the newest completion-marked recovery set per workload. A newer unfinished set waits for a later run. An invalid newest completed set fails that workload and preserves its last verified timestamps. [Change control](../docs/change-control.md) · [Local scheduling evidence](../docs/homelab-v2/backup-production-validation.md)

The service triggers the CIFS automount and checks its visible mount ID, type and exact share source. Replication reads completion-marked sets without acquiring the application locks. Immich uses Restic shared locks during `copy`, so concurrent backups can proceed and exclusive maintenance can contend. Vaultwarden reads the completed archive directly. A host-local lock excludes concurrent replication invocations. The workloads run independently with a four-hour copy limit and a five-hour systemd start limit. Keep all source and cloud recovery points. [Restic 0.16.4 copy locking](https://github.com/restic/restic/blob/v0.16.4/cmd/restic/cmd_copy.go#L51-L83)

## Owner provisioning

Use Restic 0.16.4 and Python 3.11 or later. Confirm the exact CIFS mount and share source from both reviewed production backup configurations. Check that the source repository and both record roots resolve on that share. Check that node exporter can read the existing textfile directory. Back up any pre-existing offsite unit, rule or configuration before replacing it.

Use one B2 application key per private bucket with `listBuckets`, `listFiles`, `readFiles` and `writeFiles`. Omit `deleteFiles`, key administration, bucket administration and Object Lock capabilities. Restic's S3 backend removes repository locks by object name. B2 allows this with `writeFiles`, creating a delete marker. Permanent deletion by version ID requires `deleteFiles`. Keep normal Restic locking enabled. The scheduled writer can still hide or overwrite objects, including packs, indexes, snapshots and config. Existing lifecycle rules can eventually expire hidden versions. Owners should review the existing rules and accept this residual risk before enabling replication. Keep a separate bucket-scoped read-only recovery key per bucket or an independent means to issue one. If a writer key is compromised, revoke it and assess the retained object versions before accessing the affected repository. [Restic 0.16.4 S3 removal](https://github.com/restic/restic/blob/v0.16.4/internal/backend/s3/s3.go#L333-L343) · [Backblaze key capabilities](https://www.backblaze.com/docs/cloud-storage-map-iam-policies-and-s3-acls-to-backblaze-b2-access-controls) · [Backblaze S3 Delete Object](https://www.backblaze.com/apidocs/s3-delete-object)

These repositories grow as new points are published. At $6.95 per decimal TB-month, 258 GiB plus 3.4 MiB would cost about $1.93 per month if billed bytes matched that allocation. Actual cost depends on copied data, growth and retained object versions. Review billable storage in B2 during and after seeding and track it against the $5–10 monthly budget. At 612.85 Mbps, 258 GiB takes about one hour at line rate. Confirm actual throughput and completion inside the four-hour copy budget. Keep Object Lock and lifecycle settings as provisioned. [Backblaze B2 pricing](https://www.backblaze.com/cloud-storage/pricing)

Run the following on the approved backup host from a reviewed checkout as root, in Bash with tracing disabled. Use a new directory and run the password generation once. Save the two destination passwords, bucket names and resulting full repository IDs in an independently reachable protected store.

```bash
set -euo pipefail
umask 077
install -d -m 0700 /etc/homelab/offsite
(
  set -o noclobber
  cat configs/backups/offsite.example.json > /etc/homelab/offsite/config.json
  openssl rand -hex 32 > /etc/homelab/offsite/immich.password
  openssl rand -hex 32 > /etc/homelab/offsite/vaultwarden.password
)
```

Create the keys from an owner's authorized B2 CLI session. Use a new private provisioning directory on the owner's workstation and keep the administrative authorization off the replication host. The Native API supports the same explicit capability list. [B2 key API](https://www.backblaze.com/apidocs/b2-create-key) · [B2 CLI reference](https://b2-command-line-tool.readthedocs.io/en/master/)

```bash
(
  set -euo pipefail
  set -o noclobber
  umask 077
  b2 key create --bucket homelab-immich-art homelab-immich-writer \
    listBuckets,listFiles,readFiles,writeFiles > "$private_provisioning_dir/immich.key"
  b2 key create --bucket homelab-vaultwarden-art homelab-vaultwarden-writer \
    listBuckets,listFiles,readFiles,writeFiles > "$private_provisioning_dir/vaultwarden.key"
)
```

Use the protected credential editor or secret store to create `/etc/homelab/offsite/immich.aws` and `vaultwarden.aws` on the backup host, each root-owned and mode `0600` or `0400`. Use a `[default]` section with `aws_access_key_id` and `aws_secret_access_key` from the corresponding bucket key. The replication process reads those files directly and suppresses raw Restic/backend output.

Confirm both destinations are empty and the source ID matches the existing approved Immich configuration. Set `immich_source_password` to the existing protected source password file. Stop if a destination is already initialized. Authenticate it and reconcile its ID before deciding whether to adopt it.

```bash
immich_source=/mnt/homelab-backups/immich/repository
immich_repo=s3:https://s3.us-east-005.backblazeb2.com/homelab-immich-art
vaultwarden_repo=s3:https://s3.us-east-005.backblazeb2.com/homelab-vaultwarden-art

offsite_restic() {
  local workload=$1 repository=$2
  shift 2
  env -i PATH="$PATH" AWS_DEFAULT_REGION=us-east-005 \
    AWS_SHARED_CREDENTIALS_FILE="/etc/homelab/offsite/$workload.aws" \
    restic --no-cache --repo "$repository" \
      --password-file "/etc/homelab/offsite/$workload.password" "$@"
}

offsite_restic immich "$immich_repo" init --copy-chunker-params \
  --from-repo "$immich_source" --from-password-file "$immich_source_password"
offsite_restic vaultwarden "$vaultwarden_repo" init
offsite_restic immich "$immich_repo" cat config | jq -er '.id'
offsite_restic vaultwarden "$vaultwarden_repo" cat config | jq -er '.id'
```

Fill in both destination IDs, the approved Immich source ID and password-file path, and the exact CIFS share source in `/etc/homelab/offsite/config.json`. Verify the two destination IDs are distinct from each other and from the source ID.

## Owner deployment and monitoring

Install the standalone files from the reviewed revision. Using a separate install directory keeps this rollout independent of the shared backup release.

```bash
install -d -m 0755 /opt/homelab-offsite/scripts/backups/lib
install -m 0644 scripts/backups/replicate-offsite.py /opt/homelab-offsite/scripts/backups/
install -m 0644 scripts/backups/lib/backup-common.sh /opt/homelab-offsite/scripts/backups/lib/
install -m 0644 deploy/systemd/homelab-offsite-backup.{service,timer} /etc/systemd/system/
systemctl daemon-reload
systemctl start --no-block homelab-offsite-backup.service
journalctl -fu homelab-offsite-backup.service
```

Wait for both `outcome=verified` entries. Record the exact recovery and cloud snapshot IDs privately. Confirm the source capture timestamps in the textfiles under `/var/lib/node_exporter/textfile_collector/` and perform a representative offsite readback for each workload. Check a second invocation for the same snapshot IDs when the source records are unchanged. Confirm normal lock cleanup and that local backup schedules continue to publish. Enable the timer after the seed is verified.

```bash
systemctl enable --now homelab-offsite-backup.timer
systemctl list-timers homelab-offsite-backup.timer
# Set monitoring_dir to the existing deployed monitoring Compose directory.
install -m 0644 compose/monitoring/rules/offsite-backup.rules.yml "$monitoring_dir/rules/"
docker exec prometheus promtool check rules /etc/prometheus/rules/offsite-backup.rules.yml
docker kill --signal=HUP prometheus
curl -fsS http://127.0.0.1:9090/api/v1/rules
```

Confirm that the existing `node` scrape for `host.docker.internal:9100` returns both workloads. In Grafana, add two multidimensional Grafana-managed rules using instant queries `homelab_offsite_warning` and `homelab_offsite_critical`. Evaluate once per minute, set the threshold to `> 0.5` with no pending period, retain the `service` label and set `severity` to `warning` or `critical`. Use the existing Discord route and verify both firing and resolution plus Grafana No Data and Error routing. Absent capture metrics, including a missing node scrape, evaluate as critical. Keep the offsite alert names unique and add their exact names to a policy allowlist if the selected route requires it. [Existing monitoring](../docs/alerting.md)

The alert age comes from the original Immich database capture or Vaultwarden archive capture. Warning starts at 18 hours and critical takes over at 24 hours. A successful recheck updates `homelab_offsite_last_success_timestamp_seconds` without making that capture younger. On failure, inspect the workload and phase in the journal. Confirm the share, latest local recovery record, expected repository ID and B2 access before retrying the same unit. If a forced stop leaves a lock, check that all processes using that repository have stopped before using the owner's existing stale-lock recovery procedure. The 24-hour objective depends on timely local publication, connectivity and a completed transfer within the schedule.

## Recover from B2

Use a protected restore workspace and independently recovered credentials. Use the corresponding repository URL and password with normal Restic commands. With a bucket-scoped read-only key, use `--no-lock` for read-only inspection and restore after coordinating repository access with the owner. Verify `cat config` against the independently saved destination ID first.

- **Immich.** List `restic snapshots --host homelab-offsite --tag offsite-immich-record`. Select the exact record by `record-<recovery-id>` and capture time. Extract `recovery-point.txt` and `SHA256SUMS` from that metadata snapshot and verify them with `sha256sum -c SHA256SUMS`. Compare the manifest hash to independently retained evidence when available. The `cloud-<snapshot-id>` tag names the data snapshot. Confirm in `restic --json snapshots <cloud-id>` that `original` equals the source `snapshot_id` in the record and that the host, paths and `run-<run-id>` tag match. Restore the cloud ID with `restic restore <cloud-id> --verify --target <private-workspace>`. Verify the capture artifacts and continue with the application recovery steps. [Immich recovery](restore-immich.md)
- **Vaultwarden.** List `restic snapshots --host homelab-offsite --tag offsite-vaultwarden`. Choose the exact snapshot by `record-<recovery-id>` and the capture time in `capture.txt`. Restore it to a private directory using `restic restore <snapshot-id> --verify --target <private-workspace>`. Run `sha256sum -c SHA256SUMS` beside `vaultwarden.tar.gz` and `capture.txt`. Continue with archive inspection, extraction and database checks. [Vaultwarden recovery](restore-vaultwarden.md)

## Rollback

If source identity, first publication, recovery correlation or alert delivery fails acceptance, disable the offsite timer with `systemctl disable --now homelab-offsite-backup.timer`. Let an active copy finish when possible, or stop it with `systemctl stop homelab-offsite-backup.service` and confirm its children exited. Disable the two offsite Grafana rules, retain their definitions and alert evidence, and move only the offsite Prometheus rules and textfiles to a protected rollback directory. Reload Prometheus and verify existing local backup rules, metrics and schedules. Preserve the installed configuration, credentials, source records and cloud repositories. Roll back the standalone units or script to a previous reviewed version if one exists, then run `systemctl daemon-reload`.

## Validation evidence

- Local Restic 0.16.4 repositories preserved exact Immich snapshot correlation and the original recovery record. Representative media, database and configuration files read back from the copy. Vaultwarden's archive and metadata read back with matching hashes. A repeat invocation reused all destination snapshot IDs.
- A missing or unexpected source mount, a wrong destination ID, an unavailable destination and an injected publication failure preserved the affected workload's prior metrics. A retry after the Immich data copy completed the metadata publication without duplicating the data snapshot. Incomplete sets were skipped. Marked sets with invalid layout, checksum or validation metadata were rejected.
- During a throttled real copy, the offsite invocation lock excluded a second run. An ordinary Restic source backup succeeded during the copy and an exclusive repository check was refused. `promtool` verified the 18-hour and 24-hour boundaries and the missing-series fallback. `systemd-analyze` verified the units and calendar.

The tests used local repositories with synthetic data and emulated CIFS mount metadata plus a real rejection of a non-CIFS path. No isolated S3 fixture was available. The owner subsequently verified initial production replication, B2 authentication and lock cleanup, representative readback and Grafana rule evaluation. The owner reported that the first two unattended runs verified both workloads within the 24-hour site-loss RPO and confirmed independent access to offsite recovery credentials was addressed. Sustained RPO and functional production restoration remain unverified. [Production evidence and outstanding checks](../docs/homelab-v2/backup-production-validation.md#immich-and-vaultwarden-offsite-production-deployment)
