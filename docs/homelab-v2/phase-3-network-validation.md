# Phase 3.3 network validation

## 3.3B.1 · P360 bridge

On December 24, 2026 the owner activated `vmbr2` with targeted `ifup` on
P360. The [reviewed fragment](../../configs/proxmox/p360/network/interfaces.d/automation-lab)
represents `/etc/network/interfaces.d/automation-lab`. Its SHA-256 matches
the owner-supplied digest.

```text
fa6df2d8401b0617075be43d52c48ae0643da2638dc18a81a8ec9bc11cf0777e
```

The owner accepted remote lockout risk for this bridge change only.
Both management paths depended on the host network. A transient 10-minute
timer was configured to invoke Bash explicitly because /run was mounted noexec. The no-op
test passed. After fresh SSH and web access checks the owner disarmed the
timer and confirmed both units inactive. Actual timed teardown was untested.

| Owner observation | Interpretation |
|---|---|
| Configuration parsed, bridge up, no members or IPv4 address | Empty internal bridge, ready for review before attachment |
| Existing network file hashes and IPv4 routes unchanged | No observed change to the existing management or backup configuration |
| Only new IPv6 route was link-local on vmbr2 | P360 still participates in IPv6 on this link |
| VMs 130, 150, 151 and CT 200 remained running | Guest process state only |

The operator confirmed the fragment persisted on disk. Reboot behavior,
guest isolation and filtering remain unverified. The backup bridge has
its own persistent IPv6 disable setting. No matching setting was deployed
on vmbr2 during this change. No automation namespace, guest or relay was
added. Leave the backup environment and primary bridge untouched.

## Recovery boundary

A Git revert only changes the repository. For separately authorized live
rollback, confirm recovery access, compare the installed file to the digest
above and verify no ports, guest definitions, namespace or other dependents
rely on vmbr2. Stop on discrepancies. Bring down only vmbr2 with the reviewed
configuration still present. Verify removal before removing the matching
fragment. Recheck routes, both management paths and existing guest health.
Never use a global network reload for this rollback.
