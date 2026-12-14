# Minecraft on-demand reactivation

The owner confirmed on December 14, 2026 that Minecraft is idle and disabled its public TCP 25565 forward to `192.168.1.251`. The owner confirmed the `Minecraft-Server` rule remained listed and disabled after applying the change. External reachability remains untested. Preserve the Proxmox VM, world data, router reservation and existing `mc.kai.coach` DDNS configuration throughout. [Network discovery](../docs/homelab-v2/phase-2-network-planning.md#phase-21-network-discovery)

1. **Start the existing VM.** From the approved Proxmox management path, start the retained Minecraft VM and check its LAN address. It should obtain reserved `192.168.1.251`. Stop if the address differs or conflicts with another host.
2. **Verify readiness on the LAN.** Start the existing Minecraft service if needed. Confirm it loads the expected world and accepts a connection from a LAN Minecraft client on TCP 25565. Resolve service or world issues before making it public. Follow the existing [world backup policy](../docs/homelab-v2/recovery-objectives.md) while active.
3. **Verify public DNS.** Check that `mc.kai.coach` resolves to the current intended WAN IPv4 address from an external resolver. Preserve the existing DDNS definition. Investigate a stale answer before opening the forward.
4. **Reactivate only the Minecraft forward.** With owner approval for the hosting window, enable TCP 25565 to `192.168.1.251:25565`. From outside the household LAN, connect with a Minecraft client using `mc.kai.coach` and confirm it joins the expected world. Disable that forward if the check fails.
5. **Close the hosting window.** Disable the Minecraft forward and confirm from outside the LAN that the public endpoint no longer accepts a connection. Save the world, stop the service and shut down the VM cleanly if it is no longer needed. Keep the reservation, DNS configuration and VM data for the next session.

[Change control](../docs/change-control.md) · [DDNS configuration](../compose/ddns/compose.yaml)
