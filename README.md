# Telemetry v2 – an open push-telemetry specification for network devices

**Status: DRAFT (draft-telemetry-v2-00, revised December 2026).** Review is ongoing.

Telemetry v2 is a small, vendor-neutral protocol with which a network device (router, switch,
access point, customer-premises equipment) pushes its inventory, health, interface state and
connected hosts to a collector:

- **One JSON object per message**, typed by a `kind` member, as a cleartext JSON datagram
  over UDP, or in an HTTP/HTTPS POST.
- **Discovery by DNS TXT** at `_telemetry._udp.<model>.<vendor>.<domain>` (walking up to the
  vendor and the domain), carrying the same compact JSON configuration object as the HTTPS configuration endpoint;
  an A/AAAA fallback on the same names, used only by devices that cannot perform DNS TXT
  lookups; and a static fallback. No inbound connectivity to the device is needed, so it works behind NAT.
- **Small and robust:** messages fit one unfragmented packet, large tables are split between
  items, every message is self-describing, and the next cycle repairs any loss.
- **Open:** the specification, the JSON Schemas and the examples are published so that any
  device vendor or management system can implement either side.

It originates from the device telemetry protocol that izytech AB uses on enterprise
switches and customer-premises equipment. The first vendor target is a first-party agent in
MikroTik RouterOS v7 and later.

## What is here

| Path | Content |
|------|---------|
| [`spec/draft-telemetry-v2-00.md`](spec/draft-telemetry-v2-00.md) | The specification, RFC style, with normative MUST/SHOULD language |
| [`schemas/`](schemas) | JSON Schema 2020-12: `envelope`, `common`, one schema per message kind, `message` (any kind), and `agent-config` (the JSON configuration carried by TXT records and returned by the HTTPS endpoint, including the optional `mtu`) |
| [`examples/`](examples) | Valid example messages, one per kind, plus split, proxied/relayed and signed variants; `examples/discovery/` has discovery zone records and configuration replies |
| [`docs/reference-design.md`](docs/reference-design.md) | High-level design of an agent implementation |
| [`docs/routeros-mapping.md`](docs/routeros-mapping.md) | Informative mapping of the kinds to RouterOS v7 data sources |
| [`tools/validate.py`](tools/validate.py) | Validates the schemas and all examples |
| [`tools/hmac_sign.py`](tools/hmac_sign.py) | Reference signer/verifier for the optional `auth` member |
| [`CHANGELOG.md`](CHANGELOG.md) | Change history |

## Message kinds (draft 00)

Core: `device_identity`, `device_health`, `interface_state`, `interface_counters`.
Optional: `sfp_inventory`, `sfp_ddm`, `mac_table`, `mac_event`, `dhcp_binding_event`,
`dhcp_binding`, `qos_queue_stats`, `agent_stats`,
`port_violation`, `vlan_table`, `lldp_neighbors`, `stp_state`, `lag_state`,
`stack_topology`, `icmp_probe`.
Host and neighbour tables: `arp_table`, `dhcp_leases`, `neighbors`.
Optional command channel: `command_result`, `conn_test_result`.

## How to implement

**An agent (device side)**

1. Read the specification, sections 5–8, 12 and 14–15, and Appendix B ("Minimal agent").
2. Discover the collector and settings with DNS TXT. Only if the device cannot perform DNS
   TXT lookups at all, use A/AAAA with the HTTPS configuration endpoint. Otherwise use
   static configuration when TXT finds nothing.
3. Every base interval, build a `device_identity`, `interface_state` and `interface_counters`
   message, plus any other kinds you can fill truthfully. Omit what you do not know.
4. Keep every JSON body within the budget of specification §6.2: from `mtu` and/or
   `max_body` in the JSON configuration, optionally from path MTU discovery, otherwise
   from the default 1500-octet MTU minus IP and UDP headers (1472 octets for IPv4,
   1452 octets for IPv6). Split lists by item with `part` / `parts_total`.
5. Send each message in one UDP datagram from one socket. Never retry.
6. Validate your output against `schemas/<kind>.schema.json`.

**A collector**

1. Listen on UDP. Parse each datagram as one cleartext JSON object.
2. Attribute each message to a device by source address, not by `device.hostname`.
3. Decode by `kind`; ignore unknown kinds and unknown members; parse integers as 64-bit.
4. Optionally run the UDP echo responder (specification §9.1) and update the path RTT cache
   from every message.

## Validate the schemas and examples

```bash
pip install jsonschema referencing rfc3339-validator
python3 tools/validate.py
```

Alternatively, with Node: `npx ajv-cli validate --spec=draft2020 -c ajv-formats -s schemas/<kind>.schema.json -r "schemas/*.schema.json" -d examples/<file>.json`
(schemas reference each other by relative URI, so all schema files must be loaded).

## Licence

The whole repository (specification text, documentation, JSON Schemas, examples and tools)
is licensed under the Apache License, Version 2.0. See [`LICENSE`](LICENSE). "izytech" is a
name of izytech AB; the licence grants no trademark rights.

## Contributing and feedback

Open an issue or a pull request once the repository is public. Until then, send comments to
izytech AB. Changes to the wire format need a clear compatibility argument (specification §11).
