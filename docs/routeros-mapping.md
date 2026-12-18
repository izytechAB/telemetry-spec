# Mapping telemetry v2 kinds to RouterOS v7 (informative)

*Informative working note for the first target vendor, MikroTik RouterOS v7 and later. It is
based on MikroTik's public documentation (help.mikrotik.com, manual.mikrotik.com) as read in
November 2026 and has **not** been reviewed or confirmed by MikroTik. Field names are to be
verified on a lab device for each version and model. Nothing here asks for RouterOS internals;
a first-party agent reads its own system's tables directly.*

**Status:** DRAFT. Items marked **verify** are open.

## 1. Configuration surface

An agent in RouterOS would be configured like other services, for example under a menu such
as `/system telemetry`:

| Setting | Meaning |
|---------|---------|
| `enabled` | Master switch |
| `collector` | Explicit collector target: a `telemetry_url` or `host[:port]`. When set, used directly |
| `discovery-domain` | Domain used to build the discovery names `_telemetry._udp.<model>.<vendor>.<domain>` etc. |
| `lookup-name` | Explicit discovery name, used as given |
| `discovery` | turns DNS discovery on or off (TXT; A/AAAA + configuration endpoint only if the device cannot do TXT lookups) |
| `interval` | Base interval in seconds, floor 5 |
| `topics` | Kinds to send, with per-kind multipliers |
| `src-address`, `vrf` | Source address and routing context |
| `interface-filter` | Interfaces to report |
| `rtt-method`, `rtt-target` | `udp-echo`, `icmp` or `off`; target |
| `transport` | `udp`, `https`, optionally DTLS |

Client-identifying topics (`mac_table`, `arp_table`, `dhcp_leases`) are on by default;
operators can disable them through configuration (specification §15.2).

## 2. Data sources

| Kind | RouterOS source (public documentation) | Notes |
|------|----------------------------------------|-------|
| `device_identity` | `/system identity`, `/system routerboard`, `/system resource`, `/system license` | `device.model` = board name, `device.software` = RouterOS version, `serial` from routerboard |
| `device_health` | `/system resource` (CPU load, memory, uptime), `/system health` | **`/system health` varies by model**; some boards expose nothing. Send what exists |
| `interface_state` | `/interface`, `/interface ethernet` (monitor: rate, duplex, link) | Names are RouterOS names (`ether1`, `sfp-sfpplus1`, bridge and VLAN interfaces). `interfaces[].state.bridge` = `/interface bridge port` `bridge` for member ports |
| `interface_counters` | `/interface` statistics (bytes, packets, errors, drops) | Counter names **verify** per version |
| `sfp_inventory`, `sfp_ddm` | `/interface ethernet monitor` SFP fields (vendor, part number, serial, temperature, TX/RX power, voltage, bias) | Likely complete for DDM-capable modules; **verify** |
| `mac_table` | `/interface bridge host`; on some models switch-chip host tables | Bridge `max-learned-entries` (7.16+) can hide MACs. One message per interface. `entries[].bridge` = `/interface bridge host` `bridge`, which matters when the device has several bridges |
| `arp_table` | `/ip arp`, `/ipv6 neighbor` | ARP states map to `reachable`, `stale`, `permanent`, `failed`, `incomplete` |
| `dhcp_leases` | `/ip dhcp-server lease` (address, MAC, host name, status, expiry) | `status` mapping **verify** |
| `neighbors` | `/ip neighbor` (MNDP, CDP, LLDP) | `protocol` is `lldp`, `cdp` or `vendor` (+ `vendor_protocol: "mndp"`) |
| `lldp_neighbors`, `vlan_table`, `stp_state`, `lag_state` | `/interface bridge vlan`, bridge and bonding menus | Optional, switch-style profile |
| `dhcp_binding_event` | — | Bridge DHCP snooping exists, but no public binding table has been found. **Not sent** on RouterOS unless MikroTik exposes one |
| `qos_queue_stats` | Queue statistics, where the model exposes them | **verify** |
| `icmp_probe`, `path_rtt` | `/tool ping`, or the agent's own probe | Native in a first-party agent |

## 3. Known gaps and implications

1. **DNS record types available to scripts.** Whether RouterOS scripting `:resolve` can
   return TXT records is **verify** on current 7.x. A first-party agent can read TXT
   records natively (specification §5.2). Only a device that cannot perform DNS TXT
   lookups at all uses the A/AAAA fallback: it resolves the same names as A/AAAA records
   and fetches `GET https://<name>/agent/v1/config` (specification §5.4), which is what the
   existing script-based RouterOS agent already does with a single A record. The port is
   never guessed.
2. **`/system health` is model dependent.** The specification already says "send only what
   exists".
3. **No DHCP snooping binding table.** `dhcp_leases` (server) plus `arp_table` and
   `mac_table` cover the connected-host use case.
4. **Sending UDP datagrams.** Telemetry v2 sends cleartext JSON datagrams over UDP
   (§6.1). A device that can only send HTTPS requests uses HTTP POST (§6.5).
5. **Large tables.** Bridge host and ARP tables can be big; use the per-cycle datagram cap
   and per-kind caps (§12).

## 4. Suggested minimal proof of concept

Matches the minimal profile (Appendix B of the specification):

- `device_identity`, `interface_state`, `interface_counters`
- Discovery by TXT, or by A/AAAA with the configuration endpoint, with static fallback,
  started at boot, configurable interval, configurable collector and discovery domain
- optional: a host count from the bridge host table or ARP table (to be modelled; today the
  collector derives it from `mac_table` or `arp_table`)
- test targets: CHR (virtual) and one RouterBOARD, against a test collector

## 5. Questions for MikroTik

1. Built-in or optional package?
2. Can an in-OS service read TXT records, and A/AAAA records, for discovery names?
   A TXT record carries the same compact JSON configuration object as
   `GET /agent/v1/config`, possibly split across several character-strings of the record
   (specification §5.2).
3. Which counters and states are authoritative for `interface_counters` and `interface_state`
   on switch-chip ports versus CPU-routed ports?
4. Is there a way to read DHCP snooping bindings, or is it out of scope?
5. Is the configuration menu in Section 1 acceptable?

## 6. Existing script-based RouterOS agent (December 2026)

*Informative.* A script-based agent for RouterOS 7.25 and later exists. It resolves one
A record, fetches its settings with `GET https://<name>:<port>/agent/v1/config` (HTTPS
with certificate checking), and sends each message with `POST <telemetry_url>`, normally
`/telemetry/v2`. Its configuration reply is the JSON object of specification §5.3. Its
messages follow telemetry v2 with a few platform habits that collectors should tolerate:
`ts` with a numeric UTC offset, MAC addresses in upper case, `agent.install` = `loaded`,
alphabetical key order, and `extensions` members specific to the platform. The parts of a
split message share `seq`. A first-party agent SHOULD follow the specification's SHOULD
rules (UTC `Z`, lowercase MAC addresses) instead.
