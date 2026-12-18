# Changelog

All notable changes to this specification. Dates are in the Europe/Stockholm time zone.
The version is the draft number of the specification.

## draft-telemetry-v2-00 – 2026-12-18

Initial draft of the Network Device Telemetry v2 specification. Review is ongoing.

### Specification (`spec/draft-telemetry-v2-00.md`)
- Abstract, status, copyright and licence notice, BCP 14 conventions, terminology and
  architecture.
- Informative section "Relationship to Existing Work", comparing telemetry v2 with gNMI
  and OpenConfig, YANG-Push and UDP-Notif, IPFIX, NetFlow and sFlow, syslog and SNMP traps,
  OpenTelemetry, and vendor streaming systems.
- Collector discovery (Section 5):
  - DNS TXT records are the primary method. A TXT record at
    `_telemetry._udp.<model>.<vendor>.<domain>` carries the same compact JSON
    configuration object as the HTTPS configuration endpoint. The agent walks up to the
    vendor name and then the domain name.
  - DNS A/AAAA records with the same names, followed by
    `GET https://<name>:<port>/agent/v1/config`, are a fallback only for devices that
    cannot perform DNS TXT lookups at all.
  - Discovery domain: the configured domain, otherwise the DHCP search domain, otherwise
    `telemetry.internal`.
  - Static configuration, vendor configuration options, caching, refresh and failure
    handling, and reporting of the discovery state.
- Transports (Section 6): cleartext JSON datagrams over UDP, optionally over DTLS, and
  JSON over HTTP/HTTPS POST. The UDP body budget comes from the configured `mtu` and/or
  `max_body`, optionally from Path MTU Discovery, and otherwise from a default 1500-octet
  MTU minus IP and UDP headers (1472 octets for IPv4, 1452 for IPv6). Lists are split into
  parts by item.
- Message envelope (Section 7), including proxy and relay members, data conventions, and
  the light envelope used by command results.
- Message kinds (Section 8):
  - Core: `device_identity`, `device_health`, `interface_state`, `interface_counters`.
  - Optional: `sfp_inventory`, `sfp_ddm`, `mac_table`, `mac_event`,
    `dhcp_binding_event`, `dhcp_binding`, `qos_queue_stats`, `agent_stats`,
    `port_violation`, `vlan_table`, `lldp_neighbors`, `stp_state`, `lag_state`,
    `stack_topology`, `icmp_probe`, `arp_table`, `dhcp_leases`, `neighbors`.
  - Optional command channel: `command_result`, `conn_test_result`.
  - Optional `bridge` member on `mac_table`, `mac_event` and `interface_state`, naming
    the bridge, virtual switch, bridge-domain or bridge-group.
- Path RTT measurement with the UDP echo protocol (`TLMT` magic, port 9514) (Section 9).
- Optional acknowledgement and command channel; agents that support commands advertise
  them in `device_identity` (Section 10).
- Versioning and extensibility, rate limits, collector processing rules, security
  considerations (including the optional `auth` message authentication), and privacy
  considerations (Sections 11–15).
- References, examples, and conformance profiles (Appendices A and B).

### Schemas, examples, tools and documentation
- JSON Schema 2020-12 files: `envelope`, `envelope-light`, `common`, one per message kind, `message` (any kind), and `agent-config` (the JSON configuration carried by TXT records and returned by the HTTPS configuration endpoint).
- Example messages for every kind, with split, proxied/relayed and signed variants, and `examples/discovery/` with discovery zone records and configuration replies.
- `tools/validate.py` (schema and example validation) and `tools/hmac_sign.py` (reference signer and verifier for the optional `auth` member).
- `docs/reference-design.md` (agent design) and `docs/routeros-mapping.md` (informative mapping to MikroTik RouterOS v7 data sources).
- Licence: Apache License, Version 2.0, for the whole repository.
