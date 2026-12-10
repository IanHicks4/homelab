# Deploy Grafana V2 backup alerts

The production owner runs this procedure after review and production approval. Run it in the reviewed homelab checkout on the Grafana host, from an interactive terminal. The utility uses Python 3.9 or later and the standard library, and connects to the native Grafana 13.2.2 API at `http://127.0.0.1:3002`, organization 1.

Use an authorized Grafana service account token with organization-wide alerting provisioning, folder, datasource read/query, policy and Alertmanager read access. An organization Admin service account worked in the lab. Have the approved webhook for the existing Discord destination available from the owner's secret store. Both credentials are entered at hidden prompts. Keep the protected production inventory exports on the host for owner reference. The utility reads live API inventory and keeps its own private rollback state outside Git.

Use one owner and one change window. Suspend concurrent Grafana UI, provisioning and automation changes to the resources covered here until verification or rollback is complete. The policy update uses the API's resource version. The other provisioning operations use separate API requests.

## Preflight

```bash
python3 scripts/monitoring/grafana-backup-v2.py preflight
```

Preflight only reads Grafana and Prometheus through the loopback API. It checks the version, datasource and folders, the five legacy rules, the named Discord contact and template, the editable default policy with its expected receiver and timings, and the health of all 38 candidate recording rules. It checks for existing V2 identities and overlapping alert titles. If the inventory differs, investigate with the owner's existing exports before applying. Record the printed preflight receipt. Apply compares a fresh inventory with this receipt before any write.

In Explore, query the production Prometheus datasource and confirm the expected signal for the first delivery check. The owner observed this signal firing before deployment, and it may change by the time of the change window.

```promql
homelab_backup_v2_candidate_signal{condition="recovery_age",severity="critical",service="vaultwarden"}
```

## Apply

Expect the current Vaultwarden critical freshness alert to reach Discord when it is still firing. Apply also enables the other reviewed definitions. Workload enablement continues to come from the existing monitoring signals.

```bash
state="$HOME/grafana-v2-d4-$(date -u +%Y%m%dT%H%M%SZ)"
read -r -p 'Preflight receipt: ' receipt
python3 scripts/monitoring/grafana-backup-v2.py apply --state "$state" --expect "$receipt"
```

Keep the value of `state` and this checkout revision for verification or rollback, including if the terminal disconnects. Apply requires a new directory, which it creates with owner-only access. The state contains the exact root policy, fingerprints of the redacted baseline inventory, and a journal of attempted writes. Credentials stay in memory.

Apply creates the `Homelab V2 Backups` folder, installs the reviewed template and adds `Discord - Homelab V2` with resolved delivery enabled. It adds five scoped first-match routes to the existing default policy before enabling the 23 rules in the one-minute `homelab-backup-v2` group. Generated `DatasourceError` and `DatasourceNoData` route by reviewed originating rule name and group by alert name and datasource. Pipeline, workload coverage and workload fallback retain their reviewed precedence and grouping. All five routes share the V2 receiver. The rules use policy delivery and take `service` from the Prometheus series when present. The manifest retains the lab rule UIDs and excludes the lab-only `environment=lab` label. New resources are UI-editable.

If apply fails after printing `Applying V2 resources`, use the same state directory for rollback. Review any stop message before retrying.

## Verify

```bash
python3 scripts/monitoring/grafana-backup-v2.py verify --state "$state"
```

The utility verifies all candidate rule definitions, group cadence, contact settings, template, policy routes and root defaults, and recording-rule health. It checks the five legacy rules, existing contact point and existing template against preflight. Grafana redacts webhook values in readback, so verification covers the returned contact configuration and the presence of the masked secret.

In Grafana, open the new folder and confirm the group is evaluating. If the Vaultwarden critical freshness value is still above `0.5`, verify the group shows it firing and that Discord receives `Backup alert notifications` with a critical `recovery_age` entry for `vaultwarden`. Allow a one-minute evaluation plus the 30-second group wait for a new group. Check existing silences and delivery status if it does not arrive. Record the outcome and verify resolved delivery when the predicate genuinely clears. The 5-minute group interval can delay the resolved message. A resolved alert during telemetry loss still requires independent backup evidence. [PR #68](https://github.com/IanHicks4/homelab/pull/68)

## Roll back

Use the original state directory and checkout revision. For a later shell, set `state` to the path recorded during apply.

```bash
python3 scripts/monitoring/grafana-backup-v2.py rollback --state "$state"
```

Rollback checks live resources against the journal before deleting the V2 evaluation group. It waits up to six minutes for candidate instances to leave the local Alertmanager while the V2 routes are still in place. It then restores the captured default policy and removes the V2 contact point, template and empty folder. It verifies that the original root and legacy inventory match preflight and that the V2 resources are absent. The journal handles interrupted requests, including one the server accepted before the response was lost. The command can be repeated with the same directory. For a drain timeout, keep the routes in place and retry after checking the remaining candidate instances. If rollback reports unexpected configuration drift or a nonempty folder, review the live changes with the owner before continuing.

## Sources and limits

The rule models and UIDs come from Phase 1.4h. The route order, matcher scope, grouping and exact notification template come from Phase 1.4i.2 and PR #68. Grafana trims surrounding whitespace when storing the submitted template. The verification compares the API's stored form. [Prior lab evidence](../docs/homelab-v2/backup-monitoring-runtime-validation.md) · [Reviewed rule specifications](../configs/monitoring/backup-status-alerts.candidates.yml) · [Reviewed template](../configs/monitoring/backup-status-notifications.candidate.tmpl)

The API preflight establishes a live baseline for the change window. The owner can compare it with the protected exports for earlier drift. The separate lab receiver can verify Grafana's Discord-format output and routing. External Discord delivery, grouped-message display and production acceptance require the owner checks above. [Grafana alerting provisioning API](https://grafana.com/docs/grafana/latest/developer-resources/api-reference/http-api/api-legacy/alerting_provisioning/) · [Grafana routing tree API](https://grafana.com/docs/grafana/latest/developer-resources/api-reference/http-api/alert-notifications/)

### Focused lab smoke test

On 2026-12-10 UTC, a disposable Grafana 13.2.2 instance used the existing isolated Prometheus and a synthetic receiver for Discord-format requests. Preflight rejected a folder UID collision and a changed legacy template. Apply and readback verified all 23 rules, five routes, the exact submitted template, editable resources and resolved delivery enabled. The real lab Vaultwarden freshness signal and two Grafana-generated test incidents (`DatasourceError` and `DatasourceNoData`) reached the V2 receiver. A native control and an unrelated datasource error reached only the legacy receiver.

Rollback restored the original root and matched all five legacy rules, the contact point and the template against preflight. Repeating rollback succeeded. A second exercise restored the baseline after a simulated lost policy-update response. The disposable resources were removed. The existing lab provisioning hashes matched before and after, Grafana's database was healthy, and all 38 recording rules remained healthy. This exercise verified firing receipts. Verify resolved receipt and external Discord rendering during the owner rollout.
