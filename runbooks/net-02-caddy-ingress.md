# NET-02 production Caddy promotion and rollback

The owner runs this procedure after review and production approval. Complete the [Homepage monitoring preflight and deployment](#7-preflight-homepage-and-monitoring-dependencies) before promoting the source gate in steps 1–4. If the gate is already active, run only steps 7–9 for the Homepage change. Steps 5–6 cover the separately approved wedding-address retirement and its rollback. Keep a working management session and access to a LAN client, a Tailnet client and an independent WAN client. Preserve the pre-change observations in the change record. [Ingress evidence and isolated results](../docs/homelab-v2/net-02-ingress-matrix.md)

The owner completed the original production rollout. The stage-specific commands below use the original rollout baselines. Refer to the [production evidence and retained rollback directories](../docs/homelab-v2/net-02-ingress-matrix.md#owner-reported-production-implementation-and-acceptance) when reviewing the deployed state.

## 1. Record the baseline and verify peer provenance

On the OptiPlex, start a Bash shell after accepting the six direct Homepage probes and reviewing other monitors in steps 7–8. Use the account with access to Docker and the deployed stack files. Save the printed directory for rollback. The comparison with the PR #87 Caddy baseline must pass. If it fails, reconcile the drift and review the candidate against the actual deployed version before continuing.

```bash
set -euo pipefail
umask 077
read -r -p 'Reviewed NET-02 PR head SHA: ' reviewed_commit
source_gate_commit=6d3d5f86bd73f2bcc41b4f7b17f015bf7f4294c6
checkout="$HOME/homelab"
live=/srv/docker/caddy/Caddyfile
mounted=/etc/caddy/Caddyfile
record=$(mktemp -d "$HOME/net-02-caddy.XXXXXXXX")
printf 'NET-02 rollback directory %s\n' "$record"

git -C "$checkout" merge-base --is-ancestor adb32e6 "$source_gate_commit"
git -C "$checkout" merge-base --is-ancestor "$source_gate_commit" "$reviewed_commit"
git -C "$checkout" show "adb32e6:compose/caddy/Caddyfile" > "$record/baseline.Caddyfile"
git -C "$checkout" show "${source_gate_commit}:compose/caddy/Caddyfile" > "$record/candidate.Caddyfile"
sudo cat "$live" > "$record/previous.Caddyfile"
cmp "$record/baseline.Caddyfile" "$record/previous.Caddyfile"
docker exec caddy cat "$mounted" | cmp - "$record/previous.Caddyfile"
sha256sum "$record/previous.Caddyfile" "$record/candidate.Caddyfile"

docker exec caddy caddy version
docker inspect --format '{{.Image}} {{json .NetworkSettings.Ports}}' caddy
docker inspect --format '{{range .Mounts}}{{println .Source .Destination}}{{end}}' caddy
docker network inspect proxy --format '{{.Driver}} {{.EnableIPv6}} {{json .IPAM.Config}} {{json .Options}}'
```

Confirm the container uses the expected file bind mount and `proxy` network. Review the active Docker publishing and userland-proxy settings, router forwarding and source NAT, and the ingress interfaces for LAN, WAN and Tailnet clients. Verify that untrusted ingress cannot present a peer in `192.168.1.0/24`, `100.64.0.0/10` or `fd7a:115c:a1e0::/48`, including through an ISP CGNAT range, router hairpin or an intermediate proxy. Address ranges alone cannot establish the ingress interface.

For the peer check, use `tcpdump` on the OptiPlex and a second owner terminal. Keep capture output local. Identify the incoming connection's source IP and destination port 443 for one probe at a time. Run matched probes from the clients below, including a host-originated request and each active address family. Compare the Caddy namespace source with the expected source and, where needed, observe the same flow on the host ingress interface using `sudo timeout 90 tcpdump -nn -i any -s 96 'tcp dst port 443'`. The owner observed Homepage's old HTTPS request as the Docker gateway peer. The replacement monitors connect directly to application backends from the Homepage container.

```bash
caddy_pid=$(docker inspect --format '{{.State.Pid}}' caddy)
sudo timeout 90 nsenter --target "$caddy_pid" --net \
  tcpdump -nn -i any -s 96 'tcp dst port 443'
```

Use step 3 to record baseline statuses, redirects, trusted app and Authelia sign-in, and public pages. Record the direct Homepage results and the disposition of remaining monitor dependencies under steps 7–8. Baseline private WAN requests can reach applications. A WAN peer in the allowlist, uncertain WAN source provenance, or a required ingress client whose peer falls outside the allowlist blocks promotion. Check direct LAN or Tailnet routes separately from hairpin access through the WAN address. If Tailnet IPv6 is required and Docker translates its peer to a bridge address, resolve that path separately before promotion.

## 2. Stage, validate and reload

Continue in the OptiPlex Bash session. The staged copy is validated by the running Caddy image. Writing through the existing file preserves the inode seen by the bind mount. Keep the previous bytes available until the owner accepts the rollout.

```bash
stage="/tmp/${record##*/}.Caddyfile"
docker cp "$record/candidate.Caddyfile" "caddy:$stage"
docker exec caddy caddy adapt --config "$stage" --adapter caddyfile \
  > "$record/candidate.json"
docker exec caddy caddy validate --config "$stage" --adapter caddyfile
docker exec caddy cat "$stage" | cmp - "$record/candidate.Caddyfile"
sudo cmp "$live" "$record/previous.Caddyfile"

sudo tee "$live" < "$record/candidate.Caddyfile" > /dev/null
docker exec caddy cat "$mounted" | cmp - "$record/candidate.Caddyfile"
docker exec caddy caddy validate --config "$mounted" --adapter caddyfile
docker exec caddy caddy reload --config "$mounted" --adapter caddyfile
docker logs --since 2m --tail 100 caddy
```

If the write, mounted-file check, validation or reload fails, restore the previous bytes and verify runtime with step 4. A successful reload starts step 3 immediately.

## 3. Validate from each vantage point

On each test client, set the target to the OptiPlex LAN or Tailnet address for those tests, or the WAN destination for the external test. Supply the Caddy internal root CA already trusted by the owner. Run WAN tests with Tailscale stopped and use the exact hostnames to preserve SNI and the HTTP host. On the LAN and Tailnet, repeat using the normal browser URLs to verify the real DNS and TLS paths as well.

```bash
read -r -p 'Destination IP for this test client: ' target
read -r -p 'Path to owner-trusted Caddy root CA certificate: ' ca
[[ "$target" == *:* ]] && target="[$target]"
private_hosts=(vault paperless home status grafana n8n auth tools vikunja books shelf)

probe_private() {
  local name=$1 path=$2 body code gate
  shift 2
  body=$(mktemp)
  if code=$(curl --noproxy '*' --silent --show-error --max-time 15 \
      --cacert "$ca" --resolve "$name.kai.coach:443:$target" \
      --output "$body" --write-out '%{http_code}' "$@" "https://$name.kai.coach$path"); then
    gate=absent
    if [[ "$code" == 403 ]] && cmp -s "$body" <(printf '%s' 'Private ingress denied'); then
      gate=present
    fi
    printf '%s%s HTTP %s source-gate=%s\n' "$name" "$path" "$code" "$gate"
    rm -f -- "$body"
  else
    rm -f -- "$body"
    return 1
  fi
}

for name in "${private_hosts[@]}"; do
  probe_private "$name" /
done
```

On the WAN client after promotion, all 11 must report HTTP 403 with `source-gate=present`. Repeat over every enabled WAN address family. Then check that claimed forwarding addresses have no effect and the private n8n paths also get the source-gate response.

```bash
for name in "${private_hosts[@]}"; do
  probe_private "$name" / \
    -H 'X-Forwarded-For: 192.168.1.10, 100.64.0.10, fd7a:115c:a1e0::10' \
    -H 'Forwarded: for=192.168.1.10' \
    -H 'X-Real-IP: 192.168.1.10'
done
for path in /signin /rest/settings /api/v1/workflows; do
  probe_private n8n "$path"
done
```

On trusted clients, compare all 11 results with the baseline for that source and confirm `source-gate=absent`. Confirm expected sign-in and authenticated app behavior in a browser. Check Homepage, Uptime Kuma and Grafana both signed out and signed in, including the Authelia portal redirect and return. Then repeat the independent Homepage backend checks and monitor acceptance in step 8. Successful backend probes do not verify the browser ingress path. [Homepage monitor configuration](../configs/homepage/services.yaml)

On the WAN client, verify the three retained public routes with public certificate verification. Compare the status and destination with the pre-change baseline.

```bash
probe_public() {
  local name=$1 path=$2
  curl --noproxy '*' --silent --show-error --max-time 15 \
    --resolve "$name.kai.coach:443:$target" --output /dev/null \
    --write-out "$name$path HTTP %{http_code} redirect=%{redirect_url}\n" \
    "https://$name.kai.coach$path"
}

for name in jellyfin immich seerr; do
  probe_public "$name" /
done
```

Confirm public access still matches the baseline and that the allowed private IT Tools request returns HTTP 200 after the proxy network repair while WAN gets the gate's 403. Use step 5 for the former address hostname once the source gate is accepted.

Record only the reviewed commit, image/version, timestamps, status and gate results, peer classes and service health in the change record. Keep raw observations local. Reject production acceptance if a private WAN test escapes the gate, a required trusted path fails, auth breaks, the public route differs unexpectedly, or a required monitor fails. Use step 9 to roll back a Homepage configuration failure. Step 4 is the separate owner decision for an ingress rollback and restores the prior WAN exposure. Record any ingress rollback as an open finding.

After acceptance or successful rollback, remove the staged file with `docker exec caddy rm -- "$stage"` on the OptiPlex. Keep the protected rollback directory through the owner's change window.

## 4. Restore the previous Caddyfile

Run on the OptiPlex with the rollback directory printed in step 1. Use a fresh owner shell if a failed command ended the promotion shell.

```bash
set -euo pipefail
read -r -p 'NET-02 rollback directory from step 1: ' record
live=/srv/docker/caddy/Caddyfile
mounted=/etc/caddy/Caddyfile
cmp "$record/previous.Caddyfile" "$record/baseline.Caddyfile"
sudo tee "$live" < "$record/previous.Caddyfile" > /dev/null
docker exec caddy cat "$mounted" | cmp - "$record/previous.Caddyfile"
docker exec caddy caddy validate --config "$mounted" --adapter caddyfile
docker exec caddy caddy reload --config "$mounted" --adapter caddyfile
docker logs --since 2m --tail 100 caddy
```

If Caddy's admin endpoint is unavailable after the verified file restore, restart only the Caddy container with `docker restart caddy`. Then recheck its logs and compare the mounted file with the saved copy again. Repeat the trusted, public and monitoring baseline checks. Record the restored SHA-256 with `sha256sum "$record/previous.Caddyfile"`, restore time, test outcomes and the status of the WAN exposure. The source gate needs a reviewed correction and a new acceptance window before a further rollout.

## 5. Retire the public wedding-address endpoint

Schedule this step once the source gate is accepted. Keep the frontend's Compose configuration and HTML, the n8n service and workflow state, and collected data in place. Use the existing private n8n session to verify retained state without triggering the workflow. Caddy is the public access control for this retirement. Removing the DDNS entry stops managing that hostname, and an existing DNS record can still resolve. Preserve provider and internal DNS records. [Porkbun DDNS subdomain behavior](https://github.com/mietzen/porkbun-ddns)

In a fresh OptiPlex Bash shell, save the two live configuration files. The exact comparisons require the accepted gated Caddyfile and the reviewed pre-retirement DDNS Compose file. Reconcile any drift before proceeding. Inspect only the running updater's target list and image ID. The Compose render and recreation use the existing project and environment.

```bash
set -euo pipefail
umask 077
read -r -p 'Reviewed NET-02 PR head SHA with retirement: ' retirement_commit
source_gate_commit=6d3d5f86bd73f2bcc41b4f7b17f015bf7f4294c6
checkout="$HOME/homelab"
live=/srv/docker/caddy/Caddyfile
mounted=/etc/caddy/Caddyfile
ddns_dir=/srv/docker/ddns
ddns_file="$ddns_dir/compose.yaml"
retirement=$(mktemp -d "$HOME/net-02-retirement.XXXXXXXX")
printf 'NET-02 retirement rollback directory %s\n' "$retirement"

git -C "$checkout" merge-base --is-ancestor "$source_gate_commit" "$retirement_commit"
git -C "$checkout" show "${source_gate_commit}:compose/caddy/Caddyfile" > "$retirement/expected.Caddyfile"
git -C "$checkout" show "${source_gate_commit}:compose/ddns/compose.yaml" > "$retirement/expected.ddns.yaml"
git -C "$checkout" show "${retirement_commit}:compose/caddy/Caddyfile" > "$retirement/retired.Caddyfile"
git -C "$checkout" show "${retirement_commit}:compose/ddns/compose.yaml" > "$retirement/retired.ddns.yaml"
sudo cat "$live" > "$retirement/previous.Caddyfile"
sudo cat "$ddns_file" > "$retirement/previous.ddns.yaml"
cmp "$retirement/expected.Caddyfile" "$retirement/previous.Caddyfile"
cmp "$retirement/expected.ddns.yaml" "$retirement/previous.ddns.yaml"
docker exec caddy cat "$mounted" | cmp - "$retirement/previous.Caddyfile"
sha256sum "$retirement/"{previous,retired}.{Caddyfile,ddns.yaml}

ddns_project=$(docker inspect -f '{{index .Config.Labels "com.docker.compose.project"}}' porkbun-ddns)
test -n "$ddns_project"
ddns_compose=(docker compose --project-directory "$ddns_dir" --project-name "$ddns_project")
ddns_targets() {
  docker inspect --format '{{range .Config.Env}}{{if eq (index (split . "=") 0) "SUBDOMAINS"}}{{println .}}{{end}}{{end}}' porkbun-ddns
}
test "$(ddns_targets)" = 'SUBDOMAINS=jellyfin,seerr,immich,address,mc'
ddns_image=$(docker inspect --format '{{.Image}}' porkbun-ddns)
test "$(docker image inspect --format '{{.Id}}' mietzen/porkbun-ddns:latest)" = "$ddns_image"
"${ddns_compose[@]}" -f "$retirement/retired.ddns.yaml" config --quiet
"${ddns_compose[@]}" -f "$retirement/retired.ddns.yaml" config --format json |
  python3 -c 'import json, sys; e = json.load(sys.stdin)["services"]["porkbun-ddns"]["environment"]; sys.exit(0 if e["SUBDOMAINS"] == "jellyfin,seerr,immich,mc" else "Unexpected DDNS target list")'
```

Apply Caddy first. After reload, inspect the active configuration from the container's local admin endpoint and confirm the retired host and proxy targets are absent before sending a request to the former submit path. Keep the active configuration in the protected directory.

```bash
stage="/tmp/${retirement##*/}.Caddyfile"
docker cp "$retirement/retired.Caddyfile" "caddy:$stage"
docker exec caddy caddy validate --config "$stage" --adapter caddyfile
sudo cmp "$live" "$retirement/previous.Caddyfile"
sudo tee "$live" < "$retirement/retired.Caddyfile" > /dev/null
docker exec caddy cat "$mounted" | cmp - "$retirement/retired.Caddyfile"
docker exec caddy caddy reload --config "$mounted" --adapter caddyfile
docker exec caddy wget -q -O - http://127.0.0.1:2019/config/ > "$retirement/active.json"
test -s "$retirement/active.json"
if grep -Eq 'address\.kai\.coach|wedding-address' "$retirement/active.json"; then
  printf '%s\n' 'Retired hostname or route still appears in the active Caddy configuration.' >&2
  exit 1
fi
```

From the external client in step 3, use the same `target` and repeat the tests for all 11 private hosts and three public hosts. Check the former address hostname with its correct SNI and explicit WAN resolution. Use HTTPS without certificate verification only for the retired name to distinguish routing from TLS trust or stale certificate state. A TLS failure or a generic listener response with no application content can pass when the active configuration check above passes. Port 80 may still issue Caddy's automatic HTTPS redirect. A page or response from the form or n8n fails retirement. Use no live POST request.

```bash
body=$(mktemp)
for path in / /api/wedding-address /signin /rest/settings; do
  if ! curl --noproxy '*' --insecure --silent --show-error --max-time 15 \
    --resolve "address.kai.coach:443:$target" \
    --output "$body" --write-out "address$path HTTP %{http_code} bytes=%{size_download}\n" \
    "https://address.kai.coach$path"; then
    printf 'address%s connection failed; check TLS and the public control hosts\n' "$path"
  fi
done
rm -f -- "$body"
```

Once Caddy retirement passes, install the DDNS Compose candidate and recreate only its container with the same local image. The running updater continues normal checks for Jellyfin, Seerr, Immich and Minecraft. Verify the effective target list and health after an update interval. Read-only queries to the authoritative DNS server can record the address record before and after this step. A remaining record is compatible with retirement.

```bash
sudo cmp "$ddns_file" "$retirement/previous.ddns.yaml"
sudo tee "$ddns_file" < "$retirement/retired.ddns.yaml" > /dev/null
"${ddns_compose[@]}" -f "$ddns_file" config --quiet
"${ddns_compose[@]}" -f "$ddns_file" up -d --no-deps --force-recreate --pull never porkbun-ddns
test "$(ddns_targets)" = 'SUBDOMAINS=jellyfin,seerr,immich,mc'
test "$(docker inspect --format '{{.Image}}' porkbun-ddns)" = "$ddns_image"
test "$(docker inspect --format '{{.State.Running}}' porkbun-ddns)" = true
docker logs --since 6m --tail 100 porkbun-ddns
docker exec caddy rm -- "$stage"
```

Record the hashes, external checks, private n8n sign-in and retained state, the observed DDNS target list and whether both services passed. If only DDNS application fails, leave the Caddy retirement in place while diagnosing the updater. Restore the public route only on explicit owner decision.

## 6. Roll back wedding-address retirement

Restore only the saved, source-gated Caddyfile when the owner authorizes reopening the former public route. The previous Caddyfile brings its public webhook handler back, including the pre-existing application failure if it still applies. Keep the existing DNS records and the narrower running DDNS scope for this Caddy-only rollback.

```bash
set -euo pipefail
read -r -p 'NET-02 retirement rollback directory from step 5: ' retirement
live=/srv/docker/caddy/Caddyfile
mounted=/etc/caddy/Caddyfile
cmp "$retirement/expected.Caddyfile" "$retirement/previous.Caddyfile"
sudo tee "$live" < "$retirement/previous.Caddyfile" > /dev/null
docker exec caddy cat "$mounted" | cmp - "$retirement/previous.Caddyfile"
docker exec caddy caddy validate --config "$mounted" --adapter caddyfile
docker exec caddy caddy reload --config "$mounted" --adapter caddyfile
docker logs --since 2m --tail 100 caddy
```

Repeat the WAN checks for all 11 private denials, the three retained public services and the former form root using explicit WAN resolution. Verify the fixed webhook route in the loaded configuration. Preserve workflow state and collected submissions during the rollback and avoid triggering the workflow.

If recovery requires the old DDNS Compose file, restore and validate it offline before considering a restart. The live updater retains its current environment until recreated. Recreating it with the old target list could update or recreate a provider record and requires separate DNS change approval. Keep the narrower working configuration through a Caddy-only rollback. If the old file was restored for investigation, reinstall the narrower Compose file before the next recreation under the existing authorization.

```bash
ddns_dir=/srv/docker/ddns
ddns_file="$ddns_dir/compose.yaml"
cmp "$retirement/expected.ddns.yaml" "$retirement/previous.ddns.yaml"
sudo tee "$ddns_file" < "$retirement/previous.ddns.yaml" > /dev/null
sudo cmp "$ddns_file" "$retirement/previous.ddns.yaml"
docker compose --project-directory "$ddns_dir" -f "$ddns_file" config --quiet
```

## 7. Preflight Homepage and monitoring dependencies

On the OptiPlex, use the reviewed Homepage monitoring commit and a new Bash shell. The deployed file should match the pre-change version from merged PR #88. If it differs, review the actual file before replacing it so that local settings are preserved. Store rollback material in the protected directory printed below. The Caddy checksum identifies the active config before the Homepage-only change.

```bash
set -euo pipefail
umask 077
read -r -p 'Reviewed NET-02 Homepage monitoring commit SHA: ' homepage_commit
checkout="$HOME/homelab"
config=/srv/docker/homepage-stack/homepage-config
live="$config/services.yaml"
mounted=/app/config/services.yaml
record=$(mktemp -d "$HOME/net-02-homepage.XXXXXXXX")
printf 'Homepage rollback directory %s\n' "$record"

git -C "$checkout" merge-base --is-ancestor 9a44fc8 "$homepage_commit"
git -C "$checkout" show "9a44fc8:configs/homepage/services.yaml" > "$record/expected.yaml"
git -C "$checkout" show "${homepage_commit}:configs/homepage/services.yaml" > "$record/candidate.yaml"
sudo cat "$live" > "$record/previous.yaml"
cmp "$record/expected.yaml" "$record/previous.yaml"
test "$(docker inspect -f '{{range .Mounts}}{{if and (eq .Type "bind") (eq .Destination "/app/config")}}{{.Source}}{{end}}{{end}}' homepage)" = "$config"
docker exec homepage cat "$mounted" | cmp - "$record/previous.yaml"
docker exec caddy sha256sum /etc/caddy/Caddyfile > "$record/caddy.sha256"
sha256sum "$record/previous.yaml" "$record/candidate.yaml"
docker inspect --format '{{.Name}} {{.Image}}' homepage

containers=(homepage calibre-web-automated vaultwarden authelia uptime-kuma grafana vikunja)
for container in "${containers[@]}"; do
  test -n "$(docker inspect -f '{{with index .NetworkSettings.Networks "proxy"}}{{.IPAddress}}{{end}}' "$container")"
done
docker inspect --format '{{.Name}}{{range $name, $net := .NetworkSettings.Networks}}{{printf " %s=%s" $name $net.IPAddress}}{{end}}' "${containers[@]}"
```

Define and run the probe below from the same shell. It uses Homepage's DNS and network namespace, makes no authenticated requests, and treats redirects as failures. Compare the resolved addresses with the shared-network addresses shown above. Kuma can resolve through the Homepage stack's default network as well as `proxy`. A passing backend returns GET 200 and either HEAD 200 or a HEAD status that Homepage retries with GET. A missing route, authentication challenge or unrelated DNS answer blocks deployment pending review of the running backend and image.

```bash
check_homepage_backends() {
  docker exec -i homepage node --input-type=module - <<'JS'
import { lookup } from "node:dns/promises";

const endpoints = [
  "http://calibre-web-automated:8083/health",
  "http://vaultwarden:80/alive",
  "http://authelia:9091/api/health",
  "http://uptime-kuma:3001/api/entry-page",
  "http://grafana:3000/api/health",
  "http://vikunja:3456/health",
];
const probe = (url, method) =>
  fetch(url, { method, redirect: "manual", signal: AbortSignal.timeout(10000) });
for (const endpoint of endpoints) {
  try {
    const url = new URL(endpoint);
    const answers = await lookup(url.hostname, { all: true });
    const head = await probe(url, "HEAD");
    const get = await probe(url, "GET");
    const databaseOk = url.hostname !== "grafana" ||
      (get.status === 200 && (await get.json()).database === "ok");
    console.log(endpoint, answers.map(({ address }) => address).join(","),
                "HEAD", head.status, "GET", get.status);
    if (get.bodyUsed === false) await get.body?.cancel();
    if (get.status !== 200 || (head.status !== 200 && head.status <= 403) || !databaseOk) {
      process.exitCode = 1;
    }
  } catch (error) {
    console.error(endpoint, error.cause?.code ?? error.message);
    process.exitCode = 1;
  }
}
JS
}
check_homepage_backends
```

Review the five owner-confirmed Kuma dependencies using step 10 before applying the source gate. Confirm the owner disposition of each proposed change, including any existing HTTPS-specific checks. Also inspect deployed Grafana checks, external monitors and host jobs as applicable. [Monitoring dependency evidence](../docs/homelab-v2/net-02-ingress-matrix.md#other-monitoring-dependencies)

## 8. Deploy and accept the six Homepage monitors

Continue in the same shell. Replace only the file under Homepage's directory bind mount and restart the existing Homepage container. Keep the recorded Caddy checksum for the comparison below. Allow the dashboard to return after the restart before accepting the change.

```bash
sudo cmp "$live" "$record/previous.yaml"
staged="$config/.services.net02.${record##*.}.yaml"
sudo cp -p -- "$live" "$staged"
sudo tee "$staged" < "$record/candidate.yaml" > /dev/null
sudo cmp "$staged" "$record/candidate.yaml"
sudo mv -T -- "$staged" "$live"
docker exec homepage cat "$mounted" | cmp - "$record/candidate.yaml"
docker restart homepage
docker inspect --format '{{.State.Status}}{{if .State.Health}} {{.State.Health.Status}}{{end}}' homepage
docker logs --since 2m --tail 100 homepage
check_homepage_backends
docker exec caddy sha256sum /etc/caddy/Caddyfile | cmp - "$record/caddy.sha256"
```

Refresh `https://home.kai.coach` from a trusted client. Confirm the six tiles report up through the next monitor refresh. Verify the six browser links still open their original HTTPS destinations, the Calibre widget still loads and the other existing widgets behave as before. Confirm expected Kuma monitor and notification status from the owner UI. Save the candidate hash, six probe outcomes and the dependency dispositions without storing credentials or monitor tokens.

If the source gate is pending, continue with steps 1–3 in its approved window and recheck these six Homepage indicators afterward. If the source gate is already active, run the ingress acceptance checks in step 3 without a Caddy reload. A failed backend probe or tile, broken widget, or unresolved required monitor blocks acceptance.

## 9. Roll back the Homepage monitor change

Restore the saved Homepage file if its deployment regresses the dashboard or a required integration. Use a fresh owner shell and the protected path saved in step 7. The existing Caddy source gate remains in force during Homepage recovery.

```bash
set -euo pipefail
read -r -p 'Homepage rollback directory from step 7: ' record
config=/srv/docker/homepage-stack/homepage-config
live="$config/services.yaml"
mounted=/app/config/services.yaml
cmp "$record/expected.yaml" "$record/previous.yaml"
staged="$config/.services.rollback.${record##*.}.yaml"
sudo cp -p -- "$live" "$staged"
sudo tee "$staged" < "$record/previous.yaml" > /dev/null
sudo cmp "$staged" "$record/previous.yaml"
sudo mv -T -- "$staged" "$live"
docker exec homepage cat "$mounted" | cmp - "$record/previous.yaml"
docker restart homepage
docker logs --since 2m --tail 100 homepage
```

Verify Homepage loads from a trusted browser and its links and widgets match the baseline. With the source gate active, the restored private HTTPS probes are expected to return Caddy 403 from the observed gateway peer. Record that monitoring remains impaired until the backend probes are corrected and redeployed. With the gate pending, compare the six restored probes with the saved pre-change baseline and defer gate promotion until the monitoring dependency is resolved.

## 10. Review and migrate the five Uptime Kuma monitors

These are proposed URL changes for separate owner approval. Record the exact old URL, including any path or query, privately from each monitor's Edit screen. Record its ID, type, method, accepted statuses, redirects, proxy, authentication and response assertions. Confirm that a direct GET returning 200 fits the existing settings. Treat a proxy that cannot resolve Docker names, an HTTPS-specific assertion, or an auth header that would be sent over HTTP as a blocker for a URL-only edit. Review those settings separately before applying the row.

| Existing monitor | Proposed internal URL | Expected unauthenticated GET | Rollback in the same monitor |
| --- | --- | --- | --- |
| Authelia | `http://authelia:9091/api/health` | 200 when the Authelia HTTP server accepts requests | Restore the saved `auth.kai.coach` URL |
| Grafana | `http://grafana:3000/api/health` | 200 with `database: ok` | Restore the saved `grafana.kai.coach` URL |
| Vaultwarden (Private) | `http://vaultwarden:80/alive` | 200 from Vaultwarden's liveness endpoint | Restore the saved `vault.kai.coach` URL |
| Vikunja (Tasks) | `http://vikunja:3456/health` | 200 when healthy if optional health Basic Auth is unset | Restore the saved `vikunja.kai.coach` URL |
| n8n (Automation) | `http://n8n:5678/healthz/readiness` | 200 when ready and its database is connected and migrated, 503 when unready | Restore the saved `n8n.kai.coach` URL |

Check shared network membership and run the five unauthenticated probes from the existing Kuma container. Compare DNS answers with the matching service IPs on the shared network. A non-200 response, redirect or unexpected address requires review before migration. The n8n check needs no editor login, API key or webhook invocation. [Backend endpoint references](../docs/homelab-v2/net-02-ingress-matrix.md#homepage-backend-monitoring) · [n8n readiness handler](https://github.com/n8n-io/n8n/blob/master/packages/cli/src/abstract-server.ts)

```bash
docker inspect --format '{{.Name}}{{with index .NetworkSettings.Networks "proxy"}}{{printf " proxy=%s" .IPAddress}}{{end}}' \
  uptime-kuma authelia grafana vaultwarden vikunja n8n
docker exec -i uptime-kuma node --input-type=module - <<'JS'
import { lookup } from "node:dns/promises";

const endpoints = [
  "http://authelia:9091/api/health",
  "http://grafana:3000/api/health",
  "http://vaultwarden:80/alive",
  "http://vikunja:3456/health",
  "http://n8n:5678/healthz/readiness",
];
for (const endpoint of endpoints) {
  try {
    const url = new URL(endpoint);
    const answers = await lookup(url.hostname, { all: true });
    const response = await fetch(url, { redirect: "manual", signal: AbortSignal.timeout(10000) });
    const databaseOk = url.hostname !== "grafana" ||
      (response.status === 200 && (await response.json()).database === "ok");
    console.log(endpoint, answers.map(({ address }) => address).join(","), response.status);
    if (!response.bodyUsed) await response.body?.cancel();
    if (response.status !== 200 || !databaseOk) process.exitCode = 1;
  } catch (error) {
    console.error(endpoint, error.cause?.code ?? error.message);
    process.exitCode = 1;
  }
}
JS
```

After approval, open each existing monitor in Kuma, select **Edit**, change only its URL, and save one at a time. Wait for its next scheduled heartbeat to show **Up** and check the response before moving to the next row. Confirm the same ID, pre-change history, notification associations, interval, retry configuration and status-page membership. Keep the two direct self-checks, public monitors and unrelated monitors as configured. Use the Kuma UI for both deployment and rollback. [Kuma monitor edit interface](https://github.com/louislam/uptime-kuma/blob/master/src/pages/EditMonitor.vue)

If a row fails, edit that same monitor, paste its exact saved URL, save and check the next heartbeat. If Caddy's gate rejects the restored HTTPS route, record the monitoring issue and leave the gate in force. The owner can resolve the target separately. Document the URL cutover time because historical HTTPS and new backend results cover different paths.

## 11. Retain end-to-end private HTTPS coverage

Use step 3 from an existing approved LAN or Tailnet client with normal private DNS and CA trust to confirm the real HTTPS route. Run signed-out checks for the expected redirect or challenge and signed-in browser checks with an existing owner session. Keep the external negative probe separate to verify the WAN boundary.

For recurring coverage, first identify an existing owner-managed runner that already operates from an allowed source. The OptiPlex can use its verified LAN source for host-originated checks if the normal DNS path preserves that peer. Verify the peer from the runner and DNS path actually used. Use the original HTTPS names, validate certificates, and record the expected status or redirect without following it into a login page. This covers ingress reachability and signed-out auth behavior. Authenticated access remains a separate check. If there is no suitable existing runner, keep the periodic owner checks documented as manual coverage. A Docker-gateway Kuma probe cannot provide a trusted ingress result under the merged gate.

## Troubleshooting a Tailnet-only private ingress denial

For an owner-approved investigation, compare the same private hostname over Tailscale and LAN. If the private gate returns 403 only on the Tailnet path, correlate the client's connection at OptiPlex `tailscale0` and inside the Caddy namespace by TCP source port and sequence number. Check both source and destination. A gateway source after Docker DNAT warrants inspection of the `ts-forward` mark and matching `ts-postrouting` masquerade rule. Keep bridge gateways outside the private allowlist.

Confirm the target is the OptiPlex and it advertises no routes before using its documented SNAT preference. P360 and Raspberry Pi require SNAT for their advertised subnet. Verify effective preferences, inspect the postrouting chain and repeat the affected HTTPS, management and public-service checks. [Remediation and expected results](../docs/homelab-v2/net-02-ingress-matrix.md#optiplex-tailscale-snat-incident)

For approved rollback on the OptiPlex, `sudo tailscale set --snat-subnet-routes=true` restores the previous preference and may reintroduce private ingress denial. Recheck both client paths. The owner documented this rollback without exercising it.
