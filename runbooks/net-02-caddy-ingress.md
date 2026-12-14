# NET-02 production Caddy promotion and rollback

The owner runs this procedure after reviewing the NET-02 PR and authorizing a production window. Use the reviewed commit containing the Caddyfile. Keep a working management session and access to a LAN client, a Tailnet client and an independent WAN client. Keep the address-form workflow and both existing 502 responses in the baseline. [Ingress evidence and isolated results](../docs/homelab-v2/net-02-ingress-matrix.md)

## 1. Record the baseline and verify peer provenance

On the OptiPlex, start a Bash shell. Fill in the approved commit and use the account with access to Docker and the deployed stack files. Save the printed directory for rollback. The comparison with the PR #87 baseline must pass. If it fails, reconcile the drift and review the candidate against the actual deployed version before continuing.

```bash
set -euo pipefail
umask 077
read -r -p 'Reviewed NET-02 commit SHA: ' reviewed_commit
checkout="$HOME/homelab"
live=/srv/docker/caddy/Caddyfile
mounted=/etc/caddy/Caddyfile
record=$(mktemp -d "$HOME/net-02-caddy.XXXXXXXX")
printf 'NET-02 rollback directory %s\n' "$record"

git -C "$checkout" merge-base --is-ancestor adb32e6 "$reviewed_commit"
git -C "$checkout" show "adb32e6:compose/caddy/Caddyfile" > "$record/baseline.Caddyfile"
git -C "$checkout" show "${reviewed_commit}:compose/caddy/Caddyfile" > "$record/candidate.Caddyfile"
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

For the peer check, use `tcpdump` installed on the OptiPlex and a second owner terminal. Keep capture output local. Identify the incoming connection's source IP and destination port 443 for one probe at a time. Run matched probes from the test clients below, including one host-originated request, one container-originated request through the actual Homepage monitor path, and each active address family. Compare the Caddy namespace source with the expected source and, where needed, observe the same flow on the host ingress interface using `sudo timeout 90 tcpdump -nn -i any -s 96 'tcp dst port 443'`.

```bash
caddy_pid=$(docker inspect --format '{{.State.Pid}}' caddy)
sudo timeout 90 nsenter --target "$caddy_pid" --net \
  tcpdump -nn -i any -s 96 'tcp dst port 443'
```

Use the validation commands in step 3 to record baseline status and redirects, trusted app and Authelia sign-in, public pages and existing monitoring. Baseline private WAN requests can reach applications. A WAN peer in the allowlist, uncertain WAN source provenance, or a required client whose peer falls outside the allowlist blocks promotion. Check direct LAN or Tailnet routes separately from hairpin access through the WAN address. If a host or container monitor would lose required access, record its destination and observed source and defer promotion pending owner disposition of that dependency. If Tailnet IPv6 is required and Docker translates its peer to a bridge address, resolve that path separately before promotion.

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

On trusted clients, compare all 11 results with the baseline for that source and confirm `source-gate=absent`. Confirm expected sign-in and authenticated app behavior in a browser. Check Homepage, Uptime Kuma and Grafana both signed out and signed in, including the Authelia portal redirect and return. Confirm the host and the actual Homepage container checks behave as approved in step 1. Homepage monitors Books, Vaultwarden, Authelia, Uptime Kuma, Grafana and Vikunja via private HTTPS. [Homepage monitor configuration](../configs/homepage/services.yaml)

On the WAN client, verify these public routes with public certificate verification. Compare the status and destination with the pre-change baseline. The known address-form failure is HTTP 502. Check public response bodies in the owner browser when an editor-like path returns 200, since frontend fallback can return a page for an unknown path. Only the address form or a frontend error should appear. Read-only GETs below avoid invoking the existing webhook itself.

```bash
probe_public() {
  local name=$1 path=$2
  curl --noproxy '*' --silent --show-error --max-time 15 \
    --resolve "$name.kai.coach:443:$target" --output /dev/null \
    --write-out "$name$path HTTP %{http_code} redirect=%{redirect_url}\n" \
    "https://$name.kai.coach$path"
}

for name in jellyfin immich seerr address; do
  probe_public "$name" /
done
for path in /signin /rest/settings /api/v1/workflows /api/wedding-address/ /webhook/wedding-address; do
  probe_public address "$path"
done
```

Check the exact address API rewrite in the adapted configuration. A live POST requires the owner's separate approval of a synthetic submission and its workflow side effects. Record that check as pending if the workflow or the existing 502 prevents it. Confirm public access still matches the baseline and that the allowed private IT Tools request reaches its existing 502 while WAN gets the gate's 403.

Record only the reviewed commit, image/version, timestamps, status and gate results, peer classes and service health in the change record. Keep raw observations local. Reject production acceptance if a private WAN test escapes the gate, a required trusted path fails, auth breaks, the public route differs unexpectedly, or a required monitor fails. Use step 4 if service recovery requires restoring the previous file. That file restores the prior WAN exposure, so the owner must record any rollback as an open ingress finding.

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
