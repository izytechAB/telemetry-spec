# Reference design of a telemetry v2 agent

*Informative. Part of the working draft of the specification
(`spec/draft-telemetry-v2-00.md`).*

This document describes, at design level, how an agent that implements the specification
can be built. It is based on how izytech AB's existing agents work: a native agent on
enterprise access switches (OmniSwitch) and a static agent on Linux-based customer-premises
equipment. It contains no source code, no secrets and no per-product resource figures; those
are deliberately left out until the project decides what to publish.

## 1. Goals

- Run unattended from boot, survive reboots and upgrades, and need no human in the loop.
- Cost the device as little as possible: forwarding comes first.
- Send only what the device really knows. No placeholders.
- Behave the same on every platform, so one collector understands all of them.

## 2. Building blocks

```
 +-----------------------------------------------------------+
 |                         agent                             |
 |                                                           |
 |  config --> scheduler --+--> collectors (one per kind)    |
 |     |                   |        |                        |
 |     |                   |        v                        |
 |     |                   |   encoder + chunker             |
 |     |                   |        |                        |
 |  discovery (TXT / A+config / -+--> sender (UDP socket or HTTPS POST) --> collector
 |   static)              |
 |                         |        ^                        |
 |  path probe (echo/ICMP)-+        | ACK reader (optional)  |
 +-----------------------------------------------------------+
```

| Block | Responsibility |
|-------|----------------|
| **Config** | Explicit collector target, discovery domain, lookup name, static fallback, base interval, enabled kinds and their multipliers, interface filter, source address or routing context, RTT method and target, limits. Read once at start and on change. |
| **Discovery** | Section 5 of the specification: TXT lookup (primary); only on devices that cannot perform DNS TXT lookups at all, A/AAAA lookup of the same names and `GET /agent/v1/config`; else static fallback. A TXT-capable agent that finds no usable TXT record uses its device-configured settings or built-in defaults and keeps retrying TXT with back-off. A TXT record carries the same compact JSON configuration object as `GET /agent/v1/config`; the resolver concatenates all character-strings of one TXT record before parsing it, and ignores records that are not a JSON object with `telemetry_url`. Parses the configuration fields (`telemetry_url`, `base`, `config_refresh`, `factors`, `max_body`, `mtu`, ...). Caching for 60 s, retry after 15 s with back-off, last-good configuration. Reports `collector_source`, `collector_target` and `resolve_error`. |
| **Scheduler** | Starts a cycle every base interval. A cycle that overruns starts the next one at once but never overlaps. Each kind has a multiplier: kind *k* runs in cycle *n* when `n mod factor_k = 0`; cycle 0 runs every kind. Starting multipliers as in specification §12. |
| **Collectors** | One small reader per kind. Each reads the platform's own status sources (system status, interface tables, bridge or forwarding tables, address tables, discovery tables, wireless tables) and returns neutral rows. A collector that has no source on this platform is simply not registered. |
| **Encoder and chunker** | Builds the envelope once per cycle (`run_id`, timestamps, `agent`, `device`), then one JSON object per kind. Splits lists by item to fit the byte budget (specification §6.2: from `mtu` and/or `max_body` in the JSON configuration, optionally from path MTU discovery toward the collector, otherwise from the default 1500-octet MTU minus IP and UDP headers: 1472 octets for IPv4, 1452 for IPv6); an oversize item goes alone. Assigns `seq` per message, shared by all parts of a split message, and `seq_total` at the end of the cycle. |
| **Path probe** | Measures RTT to the collector just before the cycle (UDP echo, or ICMP), keeps the last value between measurements, and embeds it in every datagram. |
| **Sender** | One UDP socket for the agent's lifetime. Paces datagrams (≥ 2 ms apart), optional DTLS. Never retries a lost datagram. |
| **ACK reader** (optional) | Reads the collector's cycle acknowledgement on the same socket and handles commands (specification §10). |
| **State** | `run_id` of the current cycle, the `seq` counter, the last-good collector, the last RTT. Nothing else survives between cycles, so the agent has no persistent storage needs. |

## 3. A cycle

1. Scheduler fires. Create a `run_id` and a `seq` counter. Capture `ts`.
2. If the resolver cache is older than 60 s, re-resolve (never more than once per cycle).
3. Run the path probe (if due).
4. For each enabled kind that is due, call its collector, convert to rows, encode, chunk.
5. Send the datagrams in order, paced. Stop at the per-cycle cap and set `extensions.truncated`.
6. Record cycle statistics for diagnostics (duration, bytes, datagrams per kind).

On a first-party platform the whole cycle is a read-only pass over tables the operating
system already maintains. An agent MUST NOT change device configuration, and SHOULD skip a
cycle when the device is under sustained load.

## 4. Platform notes

### 4.1 Data that is often missing

- Not every device has every sensor (temperatures, fan speed, power). Send what exists.
- Some devices cannot report a CPU or memory figure comparable with their own management
  display. State in `extensions` how a figure was derived (for example which memory pool),
  because collectors compare it with what the operator sees elsewhere.
- Optical diagnostics are only available for modules that support them. Omit unsupported
  sensors; never send sentinel strings.
- DHCP: a device that runs a DHCP **server** can send `dhcp_leases`. A device that only does
  DHCP **snooping** sends `dhcp_binding` (the binding table) and `dhcp_binding_event` if,
  and only if, it has a binding table; if
  it has none, nothing is sent and the collector uses `arp_table` and `mac_table` instead.

### 4.2 Clock

`ts` must be UTC. Devices whose clock holds local time need a configurable offset in the
agent. A device without a valid clock SHOULD NOT send, or SHOULD mark clock trouble in
`extensions`, because collectors correlate by time.

### 4.3 Resolver

First-party agents have direct access to the resolver and SHOULD read TXT records
(specification §5.2). Platforms whose scripting layer cannot read TXT records, or that
returns only an address for a lookup, use the A/AAAA fallback: they resolve the same
discovery names as A/AAAA records and fetch the configuration from
`GET https://<name>/agent/v1/config` (specification §5.4). Where only an address is
available and no configuration endpoint exists, the port comes from static configuration;
the specification does not allow guessing the port.

### 4.4 Path measurement

UDP echo needs a collector that runs the small echo service (specification §9.1). ICMP does
not, but some devices restrict raw sockets. An agent supports at least one of the two and
sets `path_rtt.ok = false` rather than omitting it when the probe fails.

### 4.5 Source address and routing context

Management traffic frequently leaves through a specific interface, address or routing
context (VRF). The agent has a configuration setting for it. Telemetry sent from the wrong
source address is dropped by collectors that attribute devices by source address.

## 5. Behaviour on failure

| Failure | Agent behaviour |
|---------|-----------------|
| Discovery fails (TXT, or A/AAAA and the configuration endpoint) | Retry after 15 s (back-off to 300 s); keep using the last good configuration for up to an hour; else static fallback; else skip cycles and count them. |
| Collector unreachable | Nothing special. UDP is fire-and-forget; the next cycle carries the full state. |
| A collector for a kind fails | Skip that kind for this cycle, send the others. Do not send empty or partial placeholder data. |
| Cycle overruns | Start the next at once; never run two concurrently. |
| Item larger than the datagram budget | Send it alone in its own datagram. |

## 6. Testing an agent

1. **Schema validation.** Every datagram body must validate against the schema of its
   `kind`; the repository's `tools/validate.py` shows how.
2. **Envelope checks.** `v`, complete envelope, body size within budget, `seq` non-decreasing within a `run_id`, equal across the parts of one split message, every part `1..parts_total` present.
3. **Discovery.** Run against a test zone with: a TXT record at the model name, at the
   vendor name and at the domain name (walk-up), TXT with unknown members, a JSON object split across several character-strings, an unrelated TXT record beside the configuration record,
   an unusable TXT (`v` other than 1, missing `telemetry_url`), A/AAAA records with the
   configuration endpoint answering 200, 404 and unreachable, a configured collector and
   discovery domain, the DHCP search domain, the `telemetry.internal` fallback, a
   TXT-capable agent whose TXT lookup finds nothing, and a resolver outage during a
   cycle.
4. **Limits.** Verify the per-cycle datagram cap, pacing, and interval floor.
5. **Golden samples.** Compare output for a known device state with the files in
   `examples/`.
6. **Interoperability.** Send to an independent collector implementation; the project
   intends to provide a small test collector and acceptance tests (not yet in this repository).

## 7. Reference collector

A collector needs: a UDP listener for cleartext JSON datagrams (specification §6.1), a schema or typed decoder per kind with unknown-kind tolerance, a
device attribution step (source address against inventory), the echo responder, a part
reassembly buffer with bounded memory, and a counter store that treats decreases as resets.
Collector products map interface names and addresses to their own inventory; that step is
outside the specification.

## 8. What is not in this document

Per-platform resource figures (memory, datagrams per cycle) and scheduling defaults that
depend on a particular product are not published here. They will be added if and when
izytech decides to publish them.
