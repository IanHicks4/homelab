# P360 network outage and kernel maintenance

**January 1, 2027 · Eastern time · Owner-reported evidence.** Service restored and corrective maintenance completed. Recurrence monitoring remains open.

The Lenovo ThinkStation P360 Tiny lost management access, LAN connectivity for hosted guests and host Tailnet connectivity. OptiPlex services and other LAN infrastructure remained operational.

## Timeline

| Time | Observation |
|---|---|
| 13:18:45 | First recorded hardware unit hang on `7.0.2-6-pve` |
| 13:21:26 | Uptime Kuma Pi-hole alert |
| 17:26 | Grafana Prometheus target notification received |
| 21:28:53 | Last supplied hardware hang |
| 21:28:55 | Previous journal ended |
| 21:29:58 | New boot began after the owner forced shutdown and power cycled the host |
| 21:54:57 | Boot into `7.0.14-37-pve` after the owner's graceful headless reboot |

## Failure mechanism

The [integrated Intel I219-LM](../../inventory/hardware.md#lenovo-thinkstation-p360-tiny) suffered a persistent Ethernet transmit queue hang. Repeated diagnostics showed unchanged head and tail values (`TDH b6`, `TDT d0`). The affected boot recorded 14,705 hardware hang messages. An earlier boot contained 82 matches. These counts describe messages, not separate outages.

The probable cause is the I219 hardware erratum involving TCP segmentation offload (TSO) and bridged traffic. The [Proxmox kernel changelog](https://github.com/proxmox/pve-kernel/blob/master/debian/changelog) records the applicable e1000e workaround in `7.0.14-28`. The exact trigger on this host remains unverified.

## Recovery and maintenance

1. Host and Pi-hole LXC filesystem recovery completed. VM 130 and CT 200 restarted automatically. The owner completed fresh snapshot-mode Zstandard backups of both on `desktop-proxmox` and retained previous backups. No restore test was performed.
2. Simulation showed one metapackage upgrade, one new signed kernel and zero removals. The owner persistently pinned the running kernel before upgrading `proxmox-kernel-7.0` from `7.0.2-6` to `7.0.14-37` and installing the corresponding signed kernel. Automatic installation marks were preserved.
3. The owner selected the new kernel for one boot. After reboot, `proxmox-boot-cleanup.service` succeeded, the temporary selection cleared and the persistent fallback took effect for subsequent boots.
4. The owner then removed the persistent pin and validated GRUB syntax. Default entry `0` resolves to `7.0.14-37-pve`. The previous `7.0.2-6-pve` image remains available.

## Validation

Ethernet negotiated 1000 Mbps full duplex. Storage was active and no host services had failed. From the desktop the owner verified Pi-hole DNS and TCP ports 80 and 9100. Direct P360 Tailscale connectivity returned. The owner made no explicit TSO, GSO, GRO or EEE changes.

No matching hangs were observed after the upgrade through validation. Longer-term reliability remains under [operational review](findings-register.md#p360-operational-follow-up).
