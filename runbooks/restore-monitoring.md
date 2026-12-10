# Restore Monitoring Stack

## Purpose And Scope

Restore the monitoring stack after a rebuild, failed update, Prometheus data loss, or damaged monitoring configuration.

This runbook is based on:

- `scripts/backups/backup-monitoring.sh`
- `compose/monitoring/compose.yaml`

Covered containers:

- `prometheus`
- `node-exporter`
- `cadvisor`

## Backup Archive Contains

Backup archives are stored under:

```bash
/mnt/backupshare/monitoring/archive/
```

Expected archive name:

```bash
monitoring-YYYY-MM-DD.tar.gz
```

The backup script archives:

```bash
/srv/docker/monitoring
```

Expected paths include:

```bash
/srv/docker/monitoring/prometheus.yml
/srv/docker/monitoring/rules/backup-status-candidates.rules.yml
/srv/docker/monitoring/data
```

Prometheus history is useful, but the configuration is usually more critical than historical time-series data.

## Backup Archive Does Not Contain

- Prometheus `./data/lock`.
- Prometheus `./data/queries.active`.
- Host filesystem mounts used by node-exporter and cAdvisor.
- The host-side node-exporter textfile collector directory and the process that writes backup-freshness metrics.
- Docker images, containers, or networks.
- Metrics from targets outside retained Prometheus data.

## Prerequisites

Verify the backup share and archive:

```bash
mountpoint /mnt/backupshare
ls -lh /mnt/backupshare/monitoring/archive
```

Verify the compose file exists:

```bash
ls -lh ~/homelab/compose/monitoring/compose.yaml
ls -lh ~/homelab/compose/monitoring/prometheus.yml
ls -lh ~/homelab/compose/monitoring/rules/backup-status-candidates.rules.yml
```

## Restore Assumptions

- Host filesystem mounts are provided by the current host and are not restored from backup.
- The selected archive is from the intended restore date.
- The external `proxy` network exists if compose expects it.
- Restore commands may require an account with permission to write `/srv/docker/monitoring` and manage containers.
- The repo files are source artifacts that must be copied or restored into `/srv/docker/monitoring` before Compose is run. The relative `./prometheus.yml`, `./rules` and `./data` mounts resolve from that deployed directory.
- The host path `/var/lib/node_exporter/textfile_collector` and its metric producer are restored or managed separately from this stack archive.

## Restore Procedure

Select an archive:

```bash
ls -lh /mnt/backupshare/monitoring/archive/monitoring-*.tar.gz
```

Stop containers in backup-script order:

```bash
docker stop cadvisor
docker stop node-exporter
docker stop prometheus
```

Move current directory aside:

```bash
mv /srv/docker/monitoring /srv/docker/monitoring.restore-old-$(date +%F-%H%M%S)
mkdir -p /srv/docker/monitoring
```

Extract the selected archive:

```bash
tar -xzf /mnt/backupshare/monitoring/archive/monitoring-YYYY-MM-DD.tar.gz -C /srv/docker/monitoring
```

Validate expected files:

```bash
test -f /srv/docker/monitoring/compose.yaml
test -f /srv/docker/monitoring/prometheus.yml
test -f /srv/docker/monitoring/rules/backup-status-candidates.rules.yml
test -d /srv/docker/monitoring/data
```

If repository-managed files are missing from the selected archive, restore the reviewed source artifacts without replacing retained Prometheus data:

```bash
cp ~/homelab/compose/monitoring/compose.yaml /srv/docker/monitoring/compose.yaml
cp ~/homelab/compose/monitoring/prometheus.yml /srv/docker/monitoring/prometheus.yml
mkdir -p /srv/docker/monitoring/rules
cp ~/homelab/compose/monitoring/rules/backup-status-candidates.rules.yml /srv/docker/monitoring/rules/
```

Confirm the separately managed host textfile directory exists before expecting backup-freshness metrics:

```bash
test -d /var/lib/node_exporter/textfile_collector
```

Start containers in backup-script order:

```bash
docker start prometheus
docker start node-exporter
docker start cadvisor
```

Use Compose if the containers need to be created or their bind mounts differ from the reviewed configuration.

```bash
cd /srv/docker/monitoring
docker compose up -d
```

Keep `/srv/docker/monitoring.restore-old-*` until restore is confirmed.

## Ownership And Permissions Notes

- Prometheus must be able to read `prometheus.yml` and the files in `rules/`, and write to `data/`.
- node-exporter and cAdvisor depend on host mounts defined in compose.
- If Prometheus refuses to start, inspect logs before changing ownership.

## Validation Steps

Verify containers and logs:

```bash
docker ps --filter name=prometheus
docker ps --filter name=node-exporter
docker ps --filter name=cadvisor
docker logs prometheus --tail 100
docker logs node-exporter --tail 100
docker logs cadvisor --tail 100
```

Validate local endpoints:

```bash
curl -I http://127.0.0.1:9090
curl -I http://127.0.0.1:8081
```

Validate Prometheus targets:

```bash
curl -s http://127.0.0.1:9090/api/v1/targets
```

Expected:

- Prometheus starts without TSDB corruption errors.
- Prometheus targets show expected scrape health.
- node-exporter and cAdvisor are running.
- node-exporter exposes expected textfile metrics when the separately managed producer has written a valid collector file.
- Historical graphs may be present depending on retained data.

## Rollback Steps

Stop containers:

```bash
docker stop cadvisor
docker stop node-exporter
docker stop prometheus
```

Move failed restore aside:

```bash
mv /srv/docker/monitoring /srv/docker/monitoring.failed-restore-$(date +%F-%H%M%S)
```

Restore previous directory:

```bash
mv /srv/docker/monitoring.restore-old-YYYY-MM-DD-HHMMSS /srv/docker/monitoring
```

Start containers:

```bash
docker start prometheus
docker start node-exporter
docker start cadvisor
```

## Security And Sensitivity Notes

- Prometheus data may reveal hostnames, internal IPs, service names, and operational patterns.
- Do not commit restored Prometheus data or host-derived runtime state to Git.
- Monitoring services should remain localhost/private as configured.

## Known Limitations

- Host filesystem mounts are not backed up.
- Excluded Prometheus lock and active query files are regenerated.
- Historical data may be less important than restoring working scrape configuration.
- Backup scheduling is not proven by this runbook; verify separately.
- The repository does not contain the backup-freshness textfile producer or its scheduler; restoring the monitoring stack alone does not recreate them.
