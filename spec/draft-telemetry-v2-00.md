# Telemetry v2: A Vendor-Neutral Push Telemetry Protocol for Network Devices

```
Document:   draft-telemetry-v2-00
Category:   Informational (working draft of an open specification)
Editor:     Thomas Alatalo Berg, izytech AB, Sweden
Date:       December 2026
Status:     DRAFT – first working draft, review ongoing
```

---

## Abstract

This document specifies "telemetry v2", a small, push-based protocol with which a
network device (router, switch, access point or customer-premises equipment) reports
its inventory, health, interfaces and connected hosts to a collector. Each message is
one JSON object, typed by a `kind` member, carried as a cleartext JSON datagram over
UDP, or sent by HTTP POST. The device finds its
collector and settings with DNS TXT records under `_telemetry._udp.<model>.<vendor>`,
with a fallback to A/AAAA records of the same names and an HTTPS configuration
endpoint only for devices that cannot perform DNS TXT lookups, and static
configuration as a last resort. The protocol
needs no inbound connectivity to the device, so it works behind NAT. This document
defines the discovery procedure, the transports, the message envelope, the message
types, rate limits, and the security and privacy considerations. JSON Schemas for every
message type accompany this document.

## Status of This Memo

This is a working draft of an open, vendor-neutral specification maintained by
izytech AB. It is written in the style of an RFC for clarity and so that it can later be
submitted to a standards body if the community wants that. It is **not** an IETF
Internet-Draft and has no standing in the IETF process. It may be updated, replaced or
withdrawn at any time. Feedback is welcome through the issue tracker of the repository
that holds this document.

## Copyright and Licence Notice

This document, and the JSON Schemas, examples and tools that accompany it, are
licensed under the Apache License, Version 2.0. See `LICENSE` in the repository
root.

## Table of Contents

1. Introduction
   1.1 Scope
   1.2 Relationship to Existing Work
2. Conventions and Definitions
3. Terminology
4. Architecture
5. Collector Discovery
6. Transport
7. Message Envelope
8. Message Types
9. Path RTT Measurement
10. Acknowledgements and Commands (OPTIONAL)
11. Versioning and Extensibility
12. Rate Limiting and Resource Use
13. Collector Processing Rules
14. Security Considerations
15. Privacy Considerations
16. References
- Appendix A. Examples
- Appendix B. Conformance Profiles

---

## 1. Introduction

Operators who run mixed fleets of equipment need the same small set of facts from every
device: what it is, whether it is healthy, what state its interfaces are in, and which
hosts are connected. Getting these facts into a management system today usually means a
different integration per vendor: SNMP MIB differences, screen scraping, polling APIs
through NAT, or per-vendor scripts.

Telemetry v2 replaces this with one wire format and one discovery mechanism. Its design
rules are:

- **Push only.** The device sends; it opens no listening port for telemetry and keeps no
  credentials for the UDP transports.
- **One JSON object per datagram.** Every datagram is self-describing and can be
  processed on its own; there is no session and no state that must survive datagram loss.
- **Small.** A message body fits in one unfragmented packet. Large tables are split
  between items, never inside one.
- **Omit what you do not know.** An agent MUST NOT send placeholders, sentinel values or
  invented data. A field or kind with no source on the device is left out.
- **Vendor-native naming.** Interfaces keep the names the device itself uses; the
  collector maps them to its inventory.
- **Transport-agnostic schema.** The JSON is the same whether it travels as a cleartext
  UDP datagram, over DTLS, or in an HTTP request body.

This document describes the format as used by izytech AB's agents on enterprise access
switches (OmniSwitch) and on Linux-based customer-premises equipment, generalised so that
a device vendor can implement a first-party agent, for example in a router operating
system, without depending on any one collector product.

### 1.1 Scope

In scope: discovery, transports, envelope, message types, limits, security. Out of scope:
how an agent obtains the data on a particular platform, how a collector stores it, and
user-interface behaviour.

### 1.2 Relationship to Existing Work

This section is informative. Telemetry v2 occupies a narrow niche: a
low-footprint, push-only report of device state, discovered with almost no
configuration through DNS, encoded as collector-agnostic JSON, and small
enough to send from constrained devices that cannot run a YANG/gRPC stack.
The work listed below covers overlapping problems with different assumptions;
telemetry v2 is not a replacement for them.

**gNMI and OpenConfig.** The gRPC Network Management Interface [GNMI] is the
usual way to stream operational state from devices that implement OpenConfig
YANG models [OPENCONFIG]. It is a rich system: gRPC over TLS, path-based
subscriptions (once, poll or stream; sample or on-change), and a tree of YANG
schema paths. That richness is also its cost. Telemetry v2 has no session, no
YANG, and no inbound RPC service. The two can coexist on a device that has
both. An informative mapping of telemetry v2 kinds to OpenConfig paths is
future work; the following correspondences are obvious enough to record now,
and are approximate:

| Kind | OpenConfig path (informative) |
|------|-------------------------------|
| `device_identity` | `/system/state` (hostname, software version); component state for serial and model |
| `device_health` | `/system/cpus`, `/system/memory`; `/components/component/state` for temperature, power and fans |
| `interface_state` | `/interfaces/interface/state` and `/interfaces/interface/ethernet/state` |
| `interface_counters` | `/interfaces/interface/state/counters` |
| `sfp_inventory`, `sfp_ddm` | `/interfaces/interface/transceiver` (or a platform component of type TRANSCEIVER) |
| `lldp_neighbors` | `/lldp/interfaces/interface/neighbors` |
| `lag_state` | `/lacp/interfaces`, together with the aggregate in `/interfaces` |
| `mac_table` | `/network-instances/network-instance/fdb/mac-table` |
| `arp_table` | `/interfaces/.../subinterfaces/.../ipv4/neighbors` and `.../ipv6/neighbors` |
| `vlan_table` | `/network-instances/network-instance/vlans` (or the OpenConfig VLAN model) |

Kinds such as `dhcp_leases`, `port_violation`, `icmp_probe`
and `stack_topology` have no single, equally obvious path and are left to that
future mapping.

**YANG-Push and UDP-Notif.** [RFC8639] and [RFC8641] (YANG-Push) define
subscriptions to YANG datastore updates, carried over NETCONF or RESTCONF.
[UDP-NOTIF] (draft-ietf-netconf-udp-notif, "UDP-based Transport for Configured
Subscriptions") is the closest work to telemetry v2 on the transport: it
carries YANG notifications in UDP, with a shim header, for high-frequency
updates in a controlled environment. As of 26 November 2026, revision 27
(17 November 2026) is an active Internet-Draft of the IETF NETCONF working
group, submitted to the IESG for publication as a Proposed Standard (IESG
state: AD Evaluation::AD Followup). Internet-Drafts expire and may be
replaced; the citation is to work in progress. The payload and the control
plane remain YANG- and NETCONF-centric, with configured subscriptions. Telemetry
v2 instead sends a small, fixed set of JSON objects and finds the collector
by DNS, without a subscription protocol.

**IPFIX, NetFlow and sFlow.** The IP Flow Information Export protocol
[RFC7011], NetFlow version 9 [RFC3954] and sFlow [RFC3176] export packet
or flow samples and traffic statistics. They answer "what traffic is
crossing the device", not "what is the device and what is attached to it".
Telemetry v2 does not export flows.

**Syslog and SNMP traps.** Syslog [RFC5424] is a log-stream protocol: devices
send text log lines to a log collector. Telemetry v2 is not syslog and does
not use syslog framing; it sends structured JSON messages that describe
device state. SNMP notifications (traps and informs) [RFC3416] are a widely
deployed push mechanism, but they carry individual events from a MIB, not a
structured, periodic snapshot of device state. Telemetry v2 can sit beside
both.

**OpenTelemetry and OTLP.** OpenTelemetry, and its protocol OTLP [OTLP],
standardise traces, metrics, logs and (in development) profiles from
applications and services. They are the right tool for software
observability. They are not a model of network-device inventory, forwarding
tables or optical diagnostics, and this document does not use them.

**Vendor streaming systems.** Several vendors ship their own streaming
telemetry, usually bound to that vendor's data model, transport and
collector. Telemetry v2 is deliberately vendor-neutral and collector-agnostic,
so that a mixed fleet can send the same JSON to any implementation of this
specification.

## 2. Conventions and Definitions

The key words "**MUST**", "**MUST NOT**", "**REQUIRED**", "**SHALL**", "**SHALL NOT**",
"**SHOULD**", "**SHOULD NOT**", "**RECOMMENDED**", "**NOT RECOMMENDED**", "**MAY**" and
"**OPTIONAL**" in this document are to be interpreted as described in BCP 14
[RFC2119] [RFC8174] when, and only when, they appear in all capitals, as shown here.

JSON terminology follows [RFC8259]. Receivers and senders SHOULD follow the I-JSON
profile [RFC7493] with the one deviation described in Section 7.7 (64-bit counters).
In this document "octet" means an 8-bit byte. Sizes of a "body" are counted in octets of
the UTF-8 encoded JSON text.

## 3. Terminology

Agent
: Software that runs on or for a device, gathers data, and sends telemetry messages. A
  *first-party agent* is part of the device's own operating system.

Collector
: A service that receives telemetry messages. It listens on a UDP port (and optionally
  other transports) and is found by agents through DNS discovery or static
  configuration.

Device
: The network equipment the data is about.

Cycle
: One pass of an agent over the data it reports. All messages of a cycle share a `run_id`.

Base interval
: The time between the starts of two cycles.

Kind
: The message type, carried in the `kind` member.

Part
: One of several messages that together carry a list too large for one datagram.

Snapshot kind
: A kind whose messages, taken together over all parts of one `run_id`, describe the
  complete current state. Anything not listed is gone.

Event kind
: A kind that reports changes since the previous report.

Proxy
: An agent that collects data from a device on the device's behalf, because the device
  cannot run an agent (Section 7.5).

Relay
: A service that forwards telemetry datagrams unchanged except for an appended hop record
  (Section 7.6).

Discovery domain
: The DNS domain under which an operator publishes the discovery records for its
  devices (Section 5.1).

## 4. Architecture

```
  +-----------+   DNS TXT / A / AAAA              +-----------+
  |  Device   |   _telemetry._udp.<...>           |    DNS    |
  |  (agent)  | <-------------------------------- |           |
  +-----+-----+   configuration, or an address    +-----------+
        |                 ^
        |                 |  A/AAAA only: HTTPS GET /agent/v1/config
        |                 |  (same configuration fields as the TXT record)
        |  one JSON object per message: cleartext UDP datagram
        |  [optional DTLS], or HTTP/HTTPS POST
        v
  +-----------+        (optional)         +-----------+
  |   Relay   | ------------------------> | Collector |
  +-----------+                           +-----+-----+
        ^                                       |
        |  optional ACK datagram (Section 10)   |
        +---------------------------------------+
```

1. At start-up, and then periodically (Section 5.9), the agent discovers its collector
   and settings.
2. Every base interval the agent runs a cycle: it reads local data, builds one message per
   kind (or several parts for lists), and sends each as one datagram from a single UDP
   socket, or by HTTP POST.
3. Optionally, before sending, the agent measures the round-trip time to the collector
   (Section 9) and embeds the result in every message.
4. The collector validates and decodes each datagram independently, attributes it to a
   device and stores or forwards it.
5. Optionally, the collector answers a cycle with an acknowledgement (Section 10).

There is no handshake. A collector that is down loses the messages sent while it was
down; the next cycle carries the full state again. This is why list kinds are snapshots
and why counters are cumulative.

## 5. Collector Discovery

Discovery tells an agent where to send telemetry and how often. This section defines
two mechanisms:

1. **DNS TXT records** (Section 5.2) are the **primary** discovery method. Every agent
   whose platform can query TXT records MUST use TXT. A TXT record carries the JSON
   configuration object (Section 5.3).
2. **DNS A/AAAA records** with the same name structure (Section 5.4), followed by
   HTTPS `GET /agent/v1/config`, are **strictly a fallback**. This fallback is used
   ONLY by devices whose DNS resolver or platform cannot perform DNS TXT lookups at
   all. The A/AAAA records name the host of the HTTPS configuration endpoint, from
   which the agent fetches the same JSON configuration.

A TXT-capable agent MUST NOT fall back to A/AAAA and the HTTPS configuration endpoint
when its TXT lookup returns no usable record. If it finds no TXT configuration, it uses
the settings configured on the device, or its built-in defaults, and keeps retrying the
TXT lookup with backoff (Section 5.9).

An explicitly configured collector takes precedence over discovery (Section 5.8). A
statically configured collector (Section 5.7) is used when discovery yields nothing.

### 5.1 Discovery names and discovery domain

All discovery names share one hierarchical structure:

```
_telemetry._udp.<model>.<vendor>.<domain>
_telemetry._udp.<vendor>.<domain>
_telemetry._udp.<domain>
```

The same names are used for TXT and A/AAAA queries; only the query type differs.
`<model>` and `<vendor>` are the device's model and vendor, lowercased, with every
character outside `a-z`, `0-9` and `-` replaced by `-`, and leading or trailing `-`
removed. An operator can therefore point different device families at different
collectors. Existing deployments use names of the form
`_telemetry._udp.<model>.<vendor>.<operator-domain>`.

**Discovery domain.** `<domain>` is determined as follows:

1. The discovery domain configured on the device, if any (Section 5.9).
2. Otherwise, the DNS domain (search domain) supplied to the device by DHCP or by its
   local configuration, if any.
3. Otherwise, the vendor-neutral domain `telemetry.internal`.

The `.internal` top-level domain is reserved for private-use DNS names and is not
delegated in the public DNS. It is distinct from `.local`, which [RFC6762] reserves for
multicast DNS. An operator that uses `telemetry.internal` serves it from its own DNS
resolvers.

This document defines no vendor-specific default domain.

**Name walk.** For each query type, the agent tries the three names above in order and
uses the first that returns at least one usable record. A name that does not exist, or
that exists without a usable record of the requested type, is skipped. An explicitly
configured lookup name (Section 5.9) MUST be used as given, without the walk.

### 5.2 TXT records (primary)

A TXT record [RFC1035] at a discovery name contains the agent configuration as JSON: the
**same compact UTF-8 JSON object** that the HTTPS configuration endpoint returns
(Section 5.5), described by `schemas/agent-config.schema.json`. One parser handles both
delivery paths.

The RDATA of a TXT record is a sequence of one or more `<character-string>`s, and each
`<character-string>` holds at most 255 octets [RFC1035], Section 3.3.14. A configuration
can be longer than that. Therefore:

- An agent MUST concatenate all `<character-string>`s **within one TXT record**, in the
  order they appear, with no delimiter between them, and MUST parse the result as one
  JSON text [RFC8259]. A chunk boundary can fall anywhere, including inside a string or a
  number.
- An agent MUST NOT concatenate different TXT records of the same name.
- The JSON SHOULD be compact (no insignificant whitespace). The concatenation MUST be a
  single JSON object; leading or trailing whitespace is ignored, and any other trailing
  data makes the record unusable.
- In a zone file, the JSON is written as one or more quoted strings, with each `"` of
  the JSON escaped as `\"` and each `\` as `\\`.

Multiple TXT records at one name (an RRset): the agent considers each record separately,
after concatenating its own character-strings. It ignores every record whose content is
not a JSON object that contains `telemetry_url`, so unrelated TXT records published at the
same name do not break discovery. It uses the first remaining record that is a valid
configuration (Section 5.3). If none is valid, the name is treated as having no usable TXT
record, and discovery continues as in Section 5.1.

Unknown members MUST be ignored, so that settings can be added without breaking older
agents.

A TXT response can be large. Operators SHOULD keep the compact JSON small enough for the
answer to fit in a standard UDP DNS response, or in an EDNS0 response (at most about
1232 octets), so that no TCP fallback is needed. Agents SHOULD accept DNS responses over
UDP and, when a response is truncated, retry over TCP [RFC7766] if the platform supports
it.

### 5.3 Configuration fields

The configuration is one JSON object with the same members, whether it arrives in a TXT
record (Section 5.2) or from the HTTPS configuration endpoint (Section 5.5).

| Member | Type | Default | Meaning |
|--------|------|---------|---------|
| `v` | integer | 1 | Configuration format version. A value other than 1 makes the configuration unusable. |
| `telemetry_url` | string | none | Where the agent sends telemetry: an `https://` or `http://` URL with a path (HTTP POST, Section 6.5), or a `udp://host[:port]` URL for cleartext JSON over UDP (Section 6.1). REQUIRED. |
| `base` | integer, seconds | 60 | Base interval between cycles. |
| `config_refresh` | integer, seconds | 900 | How often the agent fetches the configuration again. |
| `factors` | object of integers | per agent | How often a class of data is sent: every N cycles; 0 turns the class off. Class names are agent-defined, for example `identity`, `health`, `if`, `mac`, `sfp`. |
| `if_types` | string | agent-defined | Interface types in scope, comma-separated; `*` means all. |
| `if_exclude` | string | empty | Interfaces whose name matches this expression are left out. |
| `max_body` | integer, octets | none | Largest body the agent sends in one message; larger bodies are split into parts. Together with `mtu`, it sets the UDP body budget (Section 6.2). |
| `mtu` | integer, octets, 576 to 65535 | none | Path MTU used to derive the UDP body budget (Section 6.2). |
| `rtt_target` | string | empty | Target of the path RTT measurement (Section 9). Empty means the host of `telemetry_url`. |
| `rtt_count` | integer | 3 | Probes per measurement; 0 turns measurement off. |

Rules, as implemented by the configuration endpoint's clients:

- `telemetry_url` is REQUIRED. A configuration without it is unusable.
- A missing field, or a field of the wrong type, keeps its default. A value outside its
  limits is clamped to the nearest limit. Agents MAY define their own limits; the
  interval floor of Section 12 applies to `base`.
- A class runs in cycle *n* (counting from 1) when `(n - 1) mod factor = 0`, so the first
  cycle after boot runs every class.
- Platform-specific fields MAY be added by an operator. An agent ignores fields it does
  not know.
- `telemetry_url` uses `http://` or `https://` for HTTP POST, or `udp://` for cleartext
  JSON over UDP.

The JSON form of the configuration is described by `schemas/agent-config.schema.json`.

### 5.4 A/AAAA fallback

This mechanism is strictly only a fallback, used ONLY by devices whose DNS resolver or
platform cannot perform DNS TXT lookups at all. A TXT-capable agent MUST NOT use it.
Such a device
resolves the **same discovery names** (Section 5.1) as A and AAAA records, in the
same walk order. The first name that returns at least one address identifies the host of
the HTTPS configuration endpoint.

The agent then fetches its configuration:

```
GET https://<name>:<port>/agent/v1/config
    ?hostname=<hostname>&platform=<vendor>/<platform>&model=<model>&serial=<serial>
    &version=<software version>&agent=<agent version>
```

- `<name>` is the discovery name that resolved, and is also the name the TLS certificate
  MUST match. `<port>` is the configured HTTPS port, or 443 if none is configured.
- `hostname` and `platform` are REQUIRED. The other parameters are informational. Values
  are percent-encoded.
- The agent MUST validate the server certificate (Section 14.3).

Replies:

| Status | Meaning | Agent behaviour |
|--------|---------|-----------------|
| 200 | The configuration, a JSON object (Section 5.3) | Use it and keep it as the last good configuration. |
| 400 | `hostname` or `platform` missing, or unknown `platform` | Treat as an error (below). |
| 404 | The device is unknown to the collector, or the platform is not served | Send nothing, discard the last good configuration, and try again after `config_refresh`. |
| other, or no answer | Endpoint down, DNS, TCP or TLS failure | Keep the last good configuration. With none, send nothing and try again later. |

The agent fetches the configuration at the first cycle after boot, every
`config_refresh` seconds, promptly after repeated failed sends (the collector may have
moved), and at every cycle while it has no configuration and the last fetch failed. After
a reboot while the endpoint is unreachable, the agent uses the last good configuration if
it kept one.

If the A/AAAA walk finds no address, the agent uses its statically configured collector
(Section 5.7), or its device-configured settings or built-in defaults.

### 5.5 HTTPS configuration endpoint

The configuration endpoint is an HTTPS service that returns the configuration of
Section 5.3 as a JSON object with `Content-Type: application/json` and
`Cache-Control: no-store`. It identifies the device by the `hostname` parameter and the
TCP peer address, checked against the collector's inventory, and selects defaults by
`platform`. It is the mechanism that the A/AAAA fallback uses; the TXT record carries
the same fields so that a device that can read TXT needs no HTTPS request.

The endpoint is implemented by an existing collector for script-based agents whose
platform cannot perform DNS TXT lookups. Its behaviour, status codes and fields are as described in
Section 5.4. This document does not require a collector to offer it; a deployment that
publishes TXT records does not need it.

### 5.6 Why TXT

- A TXT record carries the collector, the port, the transport, the interval and the other
  settings in one answer, as a JSON object with named members. Nothing has to be inferred
  from numbers that have another meaning.
- Many constrained devices and scripting environments can query TXT records. A TXT
  answer is plain text and needs no binary decoding.
- Using the same JSON object as the HTTPS configuration endpoint means one configuration
  model, one set of defaults and one parser for both delivery paths.

### 5.7 Static configuration (fallback)

An agent MUST support a statically configured collector, used when no discovery result is
available and no last-good configuration exists. It is a host name or address with a
port, or a `telemetry_url`. This document defines no default port; implementations SHOULD require the port when
none is configured. Provisioning systems SHOULD configure a static fallback.

### 5.8 Vendor configuration options

A device vendor that implements an agent SHOULD
offer at least these settings, under names that fit the platform's configuration style:

| Option | Purpose |
|--------|---------|
| enable | Turns telemetry on or off. |
| collector | Explicit collector target: a `telemetry_url`, or `host[:port]`. When set, it is used directly and discovery is not consulted for the destination. It also serves as the static fallback. |
| discovery-domain | The domain `<domain>` used to build discovery names (Section 5.1). |
| lookup-name | An explicit discovery name, used as given instead of the name walk. |
| discovery | Turns DNS discovery on or off. A device that cannot query TXT records uses the A/AAAA fallback (Section 5.4). |
| interval | Base interval, used when neither DNS nor the configuration endpoint sets `base`. |
| topics / kinds | Which kinds to send, and their factors. |
| source address, routing context | Where telemetry leaves the device. |
| TLS trust | Trust anchors for HTTPS, TLS or DTLS transports and for the configuration endpoint. |

With nothing configured, an agent uses discovery with the domain rules of Section 5.1.

### 5.9 Caching, refresh and failure

- A successful discovery result SHOULD be cached for 60 seconds, or for the record TTL if
  that is shorter, and then repeated, but not more often than `config_refresh` when the
  configuration came from the HTTPS endpoint. An agent MUST NOT query DNS more than once
  per cycle.
- After a failed discovery the agent SHOULD retry after 15 seconds and SHOULD back off
  exponentially to at most 300 seconds while failures continue. A TXT-capable agent that
  found no usable TXT record keeps retrying TXT with this backoff.
- While rediscovery is failing, an agent SHOULD keep using the last configuration that
  worked, for at most one hour, and SHOULD report the failure (Section 5.10). Some deployed
  agents stop sending instead. A collector MUST NOT rely on either behaviour.
- If nothing was ever discovered and no static collector is configured, the agent sends
  nothing.

### 5.10 Reporting the discovery state

An agent SHOULD report how it found the collector, in the `extensions` member of
`device_identity` and `device_health` messages (Section 7.8), using these keys:

| Key | Value |
|-----|-------|
| `collector_source` | How the collector was found: `txt <name>`, `config <name>` (A/AAAA and the configuration endpoint), `static <host>:<port> (<reason>)`, or `last good: …` |
| `collector_target` | The collector host or static host |
| `resolve_error` | Present only when the last discovery attempt failed: why, for example `txt <name>: nxdomain` |

### 5.11 Notes on constrained resolvers

Some device operating systems expose a resolver interface that cannot query TXT
records, or that returns only an address for a lookup.
Such agents use the A/AAAA fallback and the configuration endpoint (Section 5.4). Where
an implementation can only obtain an address and no configuration endpoint is available,
it MUST take the port from static configuration and MUST NOT guess it. A first-party
agent has direct access to the resolver and SHOULD support TXT.

## 6. Transport

An agent sends each message as a cleartext JSON datagram over UDP [RFC768], from one UDP
socket kept for the agent's lifetime (so that NAT mappings stay open and an
acknowledgement can return, Section 10). The agent MUST send exactly one telemetry
message per datagram. Agents that cannot send UDP datagrams MAY use HTTP POST
(Section 6.5).

### 6.1 UDP datagrams

The datagram payload is the UTF-8 encoding of the JSON text of one message, without a
byte-order mark and without trailing data. A telemetry datagram is identified by the
first octet being `{`. A collector parses the payload as one JSON object.

### 6.2 Size, MTU and fragmentation

The UDP JSON body budget is determined in this order:

1. **Configured limit.** The JSON configuration, delivered by a DNS TXT record
   (Section 5.2) or, as the fallback, by the HTTPS configuration endpoint (Section 5.4),
   MAY carry `mtu`, `max_body`, or both (Section 5.3).
   - From `mtu`, the UDP payload limit is `mtu - 28` when the agent sends over IPv4
     (20-octet IPv4 header plus 8-octet UDP header), and `mtu - 48` when it sends over
     IPv6 or does not know the address family (40-octet IPv6 header plus 8-octet UDP
     header). If DTLS is used, the DTLS record overhead is subtracted as well.
   - If both `mtu` and `max_body` are set, the budget is the smaller of the limit
     derived from `mtu` and `max_body`. If only one is set, the budget is that one.
   - A configured limit replaces the default of item 3. It can make the budget smaller
     or larger than the default, for example with jumbo frames.
2. **Path MTU discovery (optional).** Once the collector destination is known from the
   configuration, an agent MAY perform Path MTU Discovery toward the collector address:
   classical PMTUD [RFC1191] [RFC8201], or Datagram PLPMTUD [RFC8899]. If `mtu` is not
   configured, the agent derives the UDP payload limit from the discovered path MTU
   minus the IP and UDP header overhead (and the DTLS overhead, if used), as in item 1,
   and combines it with `max_body` in the same way. If `mtu` is configured, discovery
   MAY be used to verify it, and the agent then uses the smaller of the configured and
   the discovered limit. The agent SHOULD repeat discovery periodically, and when the
   collector address or the egress interface changes.
3. **Default.** When neither the configuration (`mtu` or `max_body`) nor path MTU
   discovery supplies a limit, the agent MUST assume a path MTU of **1500 octets** and
   use the JSON body budget that fits in it: **1472 octets** when the agent sends over
   IPv4, and **1452 octets** when it sends over IPv6 or does not know the address
   family, minus the DTLS record overhead if DTLS is used. The exception for a single
   item that is larger by itself (Section 6.3) applies.

   Informative note: on a path that carries only the IPv6 minimum MTU of 1280 octets
   [RFC8200], the UDP payload can be at most 1232 octets. An operator of such a path
   SHOULD configure `mtu` (for example 1280), or the agent SHOULD use path MTU
   discovery.

Rules that apply whatever the budget:

- An agent MUST keep the JSON body of every message at or below the budget determined
  above, except for a single item that is larger by itself (Section 6.3).
- An agent SHOULD keep the UDP payload below the path MTU minus the IP and UDP headers
  (1472 octets for IPv4 on a 1500-octet MTU; 1452 for IPv6).
- Agents MUST NOT rely on IP fragmentation. Collectors SHOULD accept payloads up to
  2048 octets and MUST accept at least 1472. A collector that accepts larger datagrams,
  for example on paths with jumbo frames, can receive larger bodies.
- A collector MUST NOT reject a datagram merely because of its size, as long as it is
  within the size the collector accepts.
- For HTTP POST, `max_body` is the body limit (Section 6.5); `mtu` does not apply.

### 6.3 Splitting lists into parts

Messages that carry a list (for example `interface_counters`, `mac_table`, `arp_table`)
are split into parts when the body would exceed the budget:

- The budget is the one determined in Section 6.2. Splitting is by item: an item (one
  interface, one module, one neighbour, one event) is
  never divided. An item larger than the budget is sent alone in its own part.
- All parts of a split message carry the same `kind`, `run_id` and list name, and carry
  `part` (1-based) and `parts_total` (number of parts). A message that is not split MAY
  omit both or send `part: 1` and `parts_total: 1`.
- All parts of one split message share the same `seq`; `seq` advances once per message,
  not once per part (Section 7.3).
- Items are independent. A collector processes each part as it arrives. For a snapshot
  kind, "gone" means "not present in any part of that `run_id`", so a collector SHOULD
  wait for all parts or for the next cycle before deleting anything. A collector MUST NOT
  delete entries because a part is missing.
- `mac_table` is sent for **one interface per message**, split into parts for that
  interface when needed. The deduplication key within one `if_name` is
  `(mac, bind.type, bind.name)`; on devices that report `bridge`, the key is
  `(bridge, mac, bind.type, bind.name)` (Section 8.7).
- Because every part is a separate datagram, a lost datagram loses only its items, until
  the next cycle.

### 6.4 Secure transports

Cleartext UDP gives no confidentiality and no authentication. Operators that need them
use one of the following. See Section 14.

1. **DTLS** [RFC9147]: the same JSON datagram carried over DTLS 1.2 or later, keeping one
   message per datagram and the budget of Section 6.2 reduced by the DTLS record
   overhead.
2. **HTTPS POST** (Section 6.5), which protects the message with TLS.
3. **Message authentication in the message** (the `auth` member, Section 14.4), which
   works over plain UDP.

### 6.5 HTTP POST (OPTIONAL)

Collectors MAY accept telemetry over HTTP or HTTPS. An existing collector accepts one
message per request:

```
POST <telemetry_url>
Content-Type: application/json
```

where `telemetry_url` is the URL from the configuration (Section 5.3), typically with the
path `/telemetry/v2`. The request body is the JSON text of one message. The URL's scheme
selects HTTP or HTTPS; the port is the one in the URL, or the scheme default. For HTTPS,
the collector requires TLS 1.2 or later, and the agent validates the certificate
(Section 14.3). The collector attributes the device by the TCP peer address; it ignores
forwarding headers such as `X-Forwarded-For`, so the listener must be reachable without a
proxy in between.

A response with status 2xx means "accepted"; an agent MUST NOT retry a message after any
2xx or 4xx response. Agents that use HTTP MAY send bodies larger than the UDP budget of
Section 6.2, up to `max_body` (Section 5.3); splitting into parts still applies above
`max_body`. This transport suits devices whose scripting environment can send HTTPS
requests but not UDP datagrams.

## 7. Message Envelope

Every message is a single JSON object with the following members. Unknown members MUST be
ignored by receivers (Section 11).

### 7.1 Members

| Member | Type | Req. | Meaning |
|--------|------|------|---------|
| `v` | integer | MUST | Envelope version. `2` for all kinds except the two light-envelope kinds (Section 7.9), which use `3`. |
| `kind` | string | MUST | The message type (Section 8). |
| `ts` | string | MUST | Start of the cycle, UTC, RFC 3339 with `Z` and whole seconds, for example `2026-11-26T09:00:00Z`. |
| `run_id` | string | MUST | Identifies the cycle. A random UUID version 4 in text form is RECOMMENDED. All messages of a cycle share it. |
| `seq` | integer | MUST | Position of this message within the cycle, starting at 1 and increasing by 1 per message. All parts of a split message share its `seq`. |
| `seq_total` | integer | SHOULD | Number of messages in the cycle. REQUIRED when the agent accepts acknowledgements (Section 10). |
| `agent` | object | MUST | `name` (string) and `version` (string) of the agent software; optionally `install` (`baked`: built into the device firmware; `loaded`: installed onto the device afterwards) and `firmware` (version of the firmware the agent is built into, when `install` is `baked`). |
| `device` | object | MUST | The device: `hostname` (MUST), and `vendor`, `model`, `serial`, `software` (all SHOULD when known). |
| `path_rtt` | object | MAY | The agent's measurement of the path to the collector (Section 9). |
| `proxy` | object | MAY | Present when a proxy created the message (Section 7.5). |
| `relay` | array | MAY | Hops appended by relays (Section 7.6). |
| `extensions` | object | MAY | Vendor-specific or experimental data (Section 11.3). Omit when empty. |
| `auth` | object | MAY | Message authentication (Section 14.4). |

### 7.2 `ts` and clocks

`ts` is the time the cycle started, as the device clock shows it, converted to UTC. An
agent SHOULD write `ts` in UTC with `Z`. Some deployed agents write RFC 3339 with a
numeric offset instead (for example `2026-12-17T19:37:05+01:00`), which is valid
RFC 3339; a collector MUST accept a numeric offset and SHOULD normalise it to UTC. An
agent whose device clock holds local time MUST convert, using a configurable offset if the
device exposes no time zone information. A collector MUST NOT reject a message because
`ts` is in the past or future (unless it requires `auth`, Section 14.4), but SHOULD record
its own receive time and MAY flag clock skew.

### 7.3 `run_id`, `seq` and `seq_total`

A new `run_id` is generated per cycle. `seq` starts at 1 and increases by one per
message (per kind and, for `mac_table`, per interface), so a receiver can detect loss
within a cycle when `seq_total` is present. All parts of a split message carry the same
`seq`, together with their `part` and `parts_total`; `seq_total` counts messages, not
datagrams. `seq` is not a global counter across cycles.

### 7.4 `device`

`device.hostname` is the device's configured host name and is the **only** REQUIRED member
of `device`. A collector MUST NOT treat `hostname` as unique or as an authenticated
identity (Section 14.2). `vendor` is a lowercase token, for example `example-vendor`; the
registry of tokens is informal. `software` is the
version string the vendor shows to users.

### 7.5 `proxy`

A proxy collects data from a device on its behalf, for devices that cannot run an agent.
The envelope then carries:

| Member | Meaning |
|--------|---------|
| `name` | The proxy service. REQUIRED. |
| `instance` | The proxy replica. |
| `netobject_id` | The collector-side inventory identifier of the device, a decimal string without leading zeros. REQUIRED. |
| `mgmt_ip` | The management address of the device, i.e. the address the device itself would send from. REQUIRED. |
| `methods` | How the data was collected, for example `snmp`, `ssh`, `trap`. |

When `proxy` is present the collector resolves the device from it instead of from the
datagram source address, **but only if the datagram came from a configured proxy address**.
Otherwise the collector MUST ignore `proxy`.

### 7.6 `relay`

A relay appends one object to `relay` for each hop: `name`, `instance`, `src` (the address
the relay received the datagram from, without port) and `at` (time of forwarding). A relay
changes nothing else. A collector recovers the original sender by walking `relay` from the
last hop backwards: a hop's `src` is believed only while the hop that reports it is in the
collector's list of trusted relays, and the first untrusted address is the sender.

### 7.7 Data conventions

- **Names.** `if_name` is the interface name as the device itself shows it (for example
  `eth1`, `sfp1`, `1/1/5`). It MUST NOT be altered by the agent. `if_index`, when present,
  is the device's own numeric index.
- **MAC addresses** are hexadecimal with colons, `aa:bb:cc:dd:ee:ff`. Agents SHOULD write
  them in lowercase. Some deployed agents write them in uppercase, as the device prints
  them; a collector MUST accept both and SHOULD compare and store them in lowercase.
- **IP addresses** are in the canonical text form of [RFC5952] for IPv6, and dotted decimal
  for IPv4, without prefix length unless the member is documented as an interface address.
- **Counters** are cumulative since device or interface start, unsigned 64-bit. A value that
  decreases between cycles means a reset. JSON numbers above 2^53 are possible on fast
  links (a 10 Gb/s port exceeds 2^53 octets after about 83 days), so senders MUST write
  integers in plain decimal without fraction or exponent, and receivers MUST parse integer
  members as 64-bit integers, not IEEE 754 doubles. This is the one deviation from [RFC7493].
- **Status values.** `oper_status` and `admin_status` are `up`, `down`, `testing` or
  `unknown`. Component `status` is `ok`, `warning`, `critical`, `failed`, `absent`, `off`
  or `unknown`.
- **Units.** Seconds in `*_sec`, milliseconds in `*_ms`, bytes in `*_bytes`, megabit per
  second in `*_mbps`, degrees Celsius in `*_c`, watts in `*_w`, volts in `*_v`, dBm in
  `*_dbm`, percent in `*_pct`.
- **Absent data.** An unknown value is omitted. Zero is a measurement, not "unknown".
  Counters that are zero MAY be omitted except `rx_bytes` and `tx_bytes`.
- **Strings** are UTF-8 and SHOULD be truncated by the agent at 255 octets.

### 7.8 `extensions` keys defined by this document

`collector_source`, `collector_target`, `resolve_error` (Section 5.10), `truncated`
(Section 12) and `mac_pseudonymised` (Section 15.2). Other keys are for vendors
(Section 11.3).

### 7.9 Light envelope (v3)

The two kinds `command_result` and `conn_test_result` (Section 10) use a slim envelope
with `v: 3` containing only `v`, `kind`, `ts`, `run_id`, `seq` and `seq_total`, without
`agent` and `device`; the collector identifies the device from the source address. No
other kind uses `v: 3`.

## 8. Message Types

### 8.1 Overview

| `kind` | Scope | Style | Status in this draft |
|--------|-------|-------|----------------------|
| `device_identity` | device | single | Core (in production) |
| `device_health` | device | single, parts | Core (in production) |
| `interface_state` | interfaces | snapshot, parts | Core (in production) |
| `interface_counters` | interfaces | snapshot, parts | Core (in production) |
| `sfp_inventory` | modules | snapshot, parts | Optional (in production) |
| `sfp_ddm` | modules | snapshot, parts | Optional (in production) |
| `mac_table` | one interface | snapshot, parts | Optional (in production) |
| `mac_event` | events | event, parts | Optional (in production) |
| `dhcp_binding_event` | events | event, parts | Optional (in production) |
| `dhcp_binding` | bindings | snapshot, parts | Optional (in production) |
| `qos_queue_stats` | queues | snapshot, parts | Optional (in production) |
| `agent_stats` | agent | single | Optional (in production) |
| `port_violation` | ports | snapshot, parts | Optional (in production) |
| `vlan_table` | VLANs | snapshot, parts | Optional (in production) |
| `lldp_neighbors` | neighbours | snapshot, parts | Optional (in production) |
| `stp_state` | bridges | snapshot, parts | Optional (in production) |
| `lag_state` | aggregates | snapshot, parts | Optional (in production) |
| `stack_topology` | members | snapshot, parts | Optional (in production) |
| `icmp_probe` | targets | snapshot | Optional (in production) |
| `arp_table` | L3 neighbours | snapshot, parts | |
| `dhcp_leases` | leases | snapshot, parts | |
| `neighbors` | L2 neighbours | snapshot, parts | |
| `command_result` | command | single | Optional (Section 10) |
| `conn_test_result` | test | single | Optional (Section 10) |

An agent implements a subset. A conforming agent MUST implement `device_identity`,
`interface_state` and `interface_counters` (Appendix B, profile "Minimal"). A conforming
collector MUST accept every kind in the table, and MUST ignore, without error, a kind it
does not know (Section 11.2).

Each kind has a JSON Schema in `schemas/<kind>.schema.json`. The schemas are normative for
member names, types and enumerations; this section is normative for the rest. The
subsections list members only; types and enumerations are in the schemas.

### 8.2 `device_identity`

Reports who the device is. SHOULD be sent at the start of every cycle, or at least every
10th cycle, so that the collector's inventory stays fresh.

| Member | Meaning |
|--------|---------|
| `mgmt_addrs` | Management addresses of the device (IPv4 and IPv6 text). Loopback and unspecified addresses MUST NOT be listed. At most 8. |
| `extensions` | Platform-specific facts (for example architecture, boot time) and the discovery keys of Section 5.10. |
| `commands` | Optional array of non-empty strings: the names of the commands the agent accepts from the collector (Section 10), for example `["conn_test", "reboot"]`. An agent that supports commands MUST include it. |

Model, serial number and software version are in the envelope's `device` object.

### 8.3 `device_health`

Reports uptime, load and environment.

| Member | Meaning |
|--------|---------|
| `uptime_sec` | Seconds since boot. |
| `reboot_reason` | Text, if the device records it. |
| `cpu_pct`, `load{m1,m5,m15}` | CPU utilisation, load averages. |
| `mem_pct`, `memory{total_bytes,used_bytes,available_bytes}` | Memory use. The method (which pool, whether cache counts as used) SHOULD be described in `extensions`. |
| `temp_c`, `power_w` | Headline temperature (the hottest sensor) and total power. |
| `temps[]` | `name`, `unit`, `temp_c`, `warn_c`, `crit_c`, `status` |
| `psus[]` | `name`, `unit`, `status`, `type` (`ac`, `dc`, `external`, `poe`, `battery`), `input_v`, `output_w`, `capacity_w`, `charge_pct`; since library v0.13.0 also `input_a`, `input_w`, `output_v`, `output_a`, `temp_c` |
| `fans[]` | `name`, `unit`, `status`, `rpm`, `speed_pct`; since library v0.13.0 also `min_rpm` and `airflow` (`front_to_back`, `back_to_front`, `unknown`) |
| `cpus[]` | Per CPU or core (v0.8.0): `name`, `unit`, `pct`, `avg_1m_pct`, `avg_1h_pct`, `max_1h_pct` |
| `mems[]` | Memory per stack unit or module (v0.8.0): `unit`, `pct`, `total_bytes`, `used_bytes`, `available_bytes` |
| `modules[]` | Chassis modules (v0.8.0): `slot`, `unit`, `name`, `type` (`ni`, `expansion`, `linecard`, `cmm`, `other`), `model`, `serial`, `hw_rev`, `part_number` (v0.9.0), `status`, `admin` (`up`, `down`), `power_w` |
| `boot` | Boot and configuration state (v0.8.0): `running_image`, `next_image`, `image_committed`, `config_saved`, `reload_in_sec`, `rollback_in_sec` |
| `storage[]` | `name`, `unit`, `total_bytes`, `used_bytes` |
| `poe[]` | `unit`, `status`, `budget_w`, `used_w` |
| `poe_ports[]` | `if_name`, `if_index`, `status` (`delivering`, `searching`, `disabled`, `denied`, `fault`), `class`, `power_w`, `limit_w` |

`unit` is the stack member or slot. Devices differ widely in which sensors exist; an
agent sends only those the device has. The component lists MAY be spread over the parts of
a split message, with the scalar members in part 1.

### 8.4 `interface_state`

One row per interface (`interfaces[]`). A row has `if_name` (MUST) and a `state` object
(MUST, or the same members directly on the row, which receivers MUST also accept):

`oper_status`, `admin_status`, `speed_mbps`, `duplex` (`full`, `half`), `mac` (the
interface's own address), `media`, and the optional metadata `alias`, `pvid`, `port_mode`
(`access`, `trunk`, `hybrid`, `routed`, `unknown`), `lag` (name of the aggregate it
belongs to), `mtu`, `auto_neg`, and `bridge`.

`bridge` is an optional string naming the
bridge, virtual switch, bridge-domain or bridge-group the interface is currently a member
of: for example the RouterOS bridge from `/interface bridge port`, a Linux bridge, or a
Huawei bridge-group. It is omitted when the interface is not a member of a bridge, and on
devices with a single flat switching domain. It lets a collector group ports by the
switching instance they belong to, and relate them to the `bridge` of `mac_table` and
`mac_event` entries (Section 8.7).

Senders SHOULD write the nested `state` form; receivers MUST accept both.

### 8.5 `interface_counters`

One row per interface: `if_name`, optional `if_index`, and a `counters` object, all
cumulative (Section 7.7). Basic members: `rx_bytes`, `rx_packets`, `rx_errors`,
`rx_drops`, `tx_bytes`, `tx_packets`, `tx_errors`, `tx_drops`, `rx_unicast`,
`rx_broadcast`, `rx_multicast`, `rx_pause`, `tx_pause`. Detailed error counters, sent
only when the device has them: `rx_crc_errors`, `rx_align_errors`, `rx_oversize`,
`rx_undersize`, `rx_fragments`, `rx_jabbers`, `collisions`, `late_collisions`,
`tx_deferred`, `tx_underruns`, `rx_symbol_errors`, `rx_flow_drops`.

### 8.6 `sfp_inventory` and `sfp_ddm`

`sfp_inventory.modules[]`: `if_name`, `present`, `form_factor`, `vendor`, `part_number`,
`serial`, `revision`, `connector`, `wavelength_nm`, `bitrate_mbps`, `oui`; since library
v0.10.0 also the module's capabilities: `compliance[]` (for example `10GBASE-LR`),
`speeds_mbps[]`, `media` (`smf`, `mmf`, `copper`, `dac`, `aoc`), `reach_m` (an object keyed
by `smf`, `om1`, `om2`, `om3`, `om4`, `copper`), `nominal_bitrate_mbps`, `ddm_supported`,
and `a0_hex`, the 96-octet base ID page of the module as 192 lowercase hex digits.

`sfp_ddm.modules[]`: `if_name` and the readings `temp_c`, `voltage_v`, `tx_bias_ma`,
`tx_power_dbm`, `rx_power_dbm`, with optional `thresholds` per reading
(`alarm_high`, `warn_high`, `warn_low`, `alarm_low`, same unit as the reading) and
`alarm` / `warning` flag objects. A sensor the module does not support MUST be omitted;
senders MUST NOT use sentinel values such as `-40` or `"N/A"`.

### 8.7 `mac_table`

The bridge or switch forwarding database for **one interface** per message
(`if_name`, `entries[]`). An entry: `mac` (MUST), `bind`, `entry_type` (`dynamic`,
`static`, `secure`, `unknown`), and the optional `domain` (`vlan`, `bridge`, `vpls`, `spb`,
`vxlan`, `evpn_vxlan`, `evpn_mpls`, `l2gre`, `evb`, `local`, `unknown`), `operation`
(`forward`, `drop`, `quarantine`, `restricted`, `unknown`), `vlan_tag` and `service`.

`bind` rules:

- VLAN learning: `{"type":"vlan","name":"100"}`; `name` is always a string.
- Named sub-interface: `{"type":"subif","name":"eth1-vlan100"}`.
- Plain layer-2 on the port: omit `bind`.

`vlan_tag` is the tag stack, outermost first: `{id, type, tpid, any, inner}` with `type` one
of `cvlan`, `svlan`, `bvlan`, `unknown` (absent for a plain 802.1Q tag). `service` describes
service-domain entries: `{id, instance_id, attach, endpoint}`, where `instance_id` is the
I-SID, VNI or VPLS identifier and `attach` is `access` or `network`.

**`bridge`**: an optional string on each entry
naming the virtual switch, bridge, bridge-domain or bridge-group that owns the forwarding
entry. Examples are the RouterOS bridge name of a host entry (`bridge` in
`/interface bridge host`), a Huawei bridge-domain or bridge-group, and a Linux bridge. The
name is the one the device itself uses. An agent omits `bridge` on a device with a single
flat switching domain, and existing agents that do not send it stay fully compatible:
collectors treat a missing `bridge` as the device's default switching domain. `bridge` is
a name and is independent of `domain`, whose value `bridge` describes the *kind* of
forwarding domain (a VLAN-unaware bridge).

Collector identity: on a device with several bridges, the same MAC address, and the same
VLAN, MAY exist in more than one bridge at the same time. A collector SHOULD therefore
identify a forwarding entry by `(bridge, vlan, mac)`, together with the interface and the
`bind` values it already uses, and treat an omitted `bridge` as the device's default
switching domain. A collector MUST NOT merge entries that differ only in `bridge`.

Producers SHOULD also fill `bind` for entries that have a `vlan_tag`, with the outer VLAN
identifier, so that older consumers keep working.

### 8.8 `mac_event` and `dhcp_binding_event`

Event kinds reporting changes since the previous report. Each event (`events[]`) has
`type` (`learned`, `seen` or `lost`), `if_name`, `vlan` (0 if none), `mac`, `at`, and
optionally `reason`, `method`, `first_seen`, `last_seen`, `if_index`, and `bridge`
**[]**, the bridge, virtual switch, bridge-domain or
bridge-group in which the MAC was learned, moved or aged, with the same meaning as in
`mac_table` (Section 8.7). `dhcp_binding_event`
events also carry `ip` (MUST) and optionally `lease_seconds`, `lease_expires`,
`binding_type`, `vlan_tag`, `service`. They report DHCP snooping bindings; a device that
has no binding table does not send this kind (see `dhcp_leases`).

### 8.9 `port_violation`

A snapshot of ports and link aggregates currently in violation (`violations[]`): `if_name`,
`lag` (boolean), `source` (`port_security`, `bpdu`, `qos`, `loop`, `udld`, `link_fault`,
`oam`, `storm`, `stp`, `link_agg`, `dhcp`, `auth`, `unknown`), `vendor_source` (the device's
own name), `action` (`shutdown`, `discard`, `restrict`, `wtr`, `unknown`), `reason`,
`wtr_sec`, `recovery_sec`, `since`. An agent that supports the kind MUST send it every
cycle, also with an empty list; an empty list is how the collector learns that ports have
recovered.

### 8.10 `vlan_table`, `lldp_neighbors`, `stp_state`, `lag_state`, `stack_topology`

Snapshots, in production on switches:

- `vlan_table.vlans[]`: `id`, `name`, `admin_status`, `oper_status`, `type`, `tagged[]`,
  `untagged[]`, `mtu`, `ip_interface`, `stp`.
- `lldp_neighbors.neighbors[]`: `if_name`, `chassis_id`, `chassis_id_subtype`, `port_id`,
  `port_id_subtype`, `port_desc`, `sys_name`, `sys_desc`, `mgmt_addrs[]`, `capabilities[]`,
  `ttl_sec`, `port_vlan`, `poe`, `last_seen`.
- `stp_state.bridges[]`: `instance`, `mode` (`stp`, `rstp`, `mstp`, `pvst`, `off`),
  `bridge_id`, `priority`, `root_id`, `root_port`, `root_cost`, `is_root`,
  `topology_changes`, `last_change_sec`, `ports[]` (`if_name`, `role`, `state`, `path_cost`,
  `edge_port`, `point_to_point`). A large bridge is split into rows with the same `instance`
  and disjoint ports; the receiver merges rows by `instance`.
- `lag_state.lags[]`: `if_name`, `id`, `protocol` (`lacp`, `static`), `admin_status`,
  `oper_status`, `speed_mbps`, `partner`, `members[]` (`if_name`, `state`, `actor`,
  `partner`).
- `stack_topology`: `redundant`, `members[]` (`unit`, `role`, `model`, `serial`,
  `software`, `mac`, `oper_status`, `priority`, `uptime_sec`, `links[]`, `neighbors[]`,
  and since library v0.8.0 `hw_rev` and `part_number`).
  `unit` matches the `unit` in `device_health`.

### 8.11 `icmp_probe`

Results of probes the agent runs from the device (`results[]`): `target`, `label`,
`source_ip`, `ok`, `sent`, `received`, `loss_pct`, `rtt_min_ms`, `rtt_avg_ms`, `rtt_max_ms`,
`jitter_ms` (mean deviation), `payload_bytes`, `interval_ms`, `timeout_ms`, `ttl`,
`measured_at`, `duration_ms`, `error` (`timeout`, `unreachable`, `no_route`,
`dns_failed`, …). RTT members are omitted when nothing came back, and `loss_pct` is then
100. At most 4 targets are RECOMMENDED. `target` is the configured string (name or address).

### 8.11.1 `dhcp_binding`

A snapshot of the device's DHCP snooping binding table (library v0.7.0). `bindings[]`
rows: `mac` (MUST), `ip` (MUST), `vlan` (MUST), and optionally `if_name`, `if_index`,
`lease_seconds`, `binding_type` (`dynamic`, `static`, `unknown`). An empty table is sent as
`bindings: []`, so that the collector learns that the table is empty. Changes between
snapshots stay in `dhcp_binding_event` (Section 8.8).

### 8.11.2 `qos_queue_stats`

Egress queue counters per port (library v0.11.0). `queues[]` rows: `if_name` (MUST),
optional `if_index`, `queue` (MUST, queue number), optional `priority` (`high`, `low`),
`tx_packets`, `tx_bytes`, and optionally `drop_packets`, `drop_bytes`. The payload MAY
state the counter widths `packet_counter_bits` and `byte_counter_bits` (32 or 64) and
`refresh_seconds`, how often the device updates the counters.

### 8.11.3 `agent_stats`

The cost of the agent itself (library v0.12.0), so that an operator can see the load an
agent puts on a device. Members: `cycle_cpu_us`, `cycle_wall_us` and `calls_per_cycle`,
each an object `{last, avg, max}`; totals `cycles`, `calls_total`, `call_errors`,
`datagrams`, `bytes`, `send_errors`, `overruns`, `aborted`; `base_s`, the base interval;
and `classes[]` with per-class timing, byte and datagram counts. This document sets no
limits on these values.

### 8.12 `arp_table`

The IPv4 ARP table and IPv6 neighbour cache. A snapshot, complete over all parts of
the `run_id`; an empty list means no entries. Members of `entries[]`:

| Member | Req. | Meaning |
|--------|------|---------|
| `ip` | MUST | IPv4 or IPv6 address. The family is implied by the syntax. |
| `mac` | SHOULD | Link-layer address; omitted while resolution is incomplete. |
| `if_name` | MUST | Interface (including VLAN or bridge interface) on which the entry was learned. |
| `if_index`, `vlan` | MAY | |
| `entry_type` | MAY | `dynamic`, `static`, `unknown` |
| `state` | MAY | `reachable`, `stale`, `delay`, `probe`, `incomplete`, `failed`, `permanent`, `unknown` (the IPv6 neighbour states; devices without ARP states report `reachable` or omit). |
| `age_sec` | MAY | Seconds since last confirmation, if known. |

### 8.13 `dhcp_leases`

The lease table of a DHCP server running on the device (IPv4). A snapshot over all parts.
It is distinct from `dhcp_binding_event`, which reports snooping bindings. Members of
`leases[]`: `ip` (MUST), `mac` (MUST), `client_id`, `hostname`, `server` (name of the
server instance), `if_name`, `vlan`, `status` (`bound`, `offered`, `waiting`, `expired`,
`blocked`, `unknown`), `binding_type` (`dynamic`, `static`, `unknown`), `lease_seconds`,
`expires_in_sec`, `lease_expires`, `last_seen`, `relay_ip`. DHCPv6 leases are not covered
by this draft.

### 8.14 `neighbors`

Neighbour discovery across protocols, for devices whose discovery protocol is not LLDP, or
that hear several. A snapshot over all parts. Members of `neighbors[]`: `if_name` (MUST),
`protocol` (MUST: `lldp`, `cdp`, `edp`, `vendor`, `other`), `vendor_protocol` (the protocol
name when `protocol` is `vendor`), `mac`, `addresses[]`, `identity` (advertised system name),
`platform`, `software`, `board`, `port_id`, `port_desc`, `capabilities[]`, `age_sec`,
`last_seen`. An agent that sends LLDP neighbours MAY send them in either `lldp_neighbors`
or `neighbors`, but SHOULD NOT send the same neighbour in both.

## 9. Path RTT Measurement

Because UDP is one-way, the agent measures the round-trip time to the collector, so the
collector can show the quality of the management path without extra probes. The result is
the `path_rtt` envelope member, measured immediately before the cycle starts, and
embedded in every message of the cycle:

| Member | Meaning |
|--------|---------|
| `ok` | MUST. True when at least one reply came back. |
| `ms` | Headline round trip (the average when several probes were sent). |
| `method` | `udp_echo`, `icmp`, or `snmp_get` (a proxy measuring its poll). |
| `target` | The address, and port for `udp_echo`, that was probed. |
| `measured_at` | Time of measurement. |
| `sent`, `received`, `loss_pct`, `rtt_min_ms`, `rtt_avg_ms`, `rtt_max_ms`, `jitter_ms`, `payload_bytes`, `interval_ms`, `ttl` | Optional statistics when several echo requests were sent. |

On failure the agent sets `ok: false`; when the method is switched off it omits `path_rtt`.
A collector keeps the last good value and marks it stale after a time-to-live of about five
base intervals.

### 9.1 UDP echo protocol

Method `udp_echo` uses a small request and reply on a UDP port of the collector host.
The default port is 9514 and is not the telemetry port, so that the echo service can be
lightweight and separate. All fields are big-endian.

| Offset | Size | Field |
|--------|------|-------|
| 0 | 4 | Magic: the ASCII bytes `TLMT` (`0x544C4D54`) |
| 4 | 1 | Version: `1` |
| 5 | 1 | Type: `1` request, `2` reply |
| 6 | 4 | `probe_id` (uint32), chosen by the agent |
| 10 | 8 | `sent_ns` (uint64), optional, echoed unchanged |

The collector, on a datagram whose magic and version match and whose type is 1, sets the
type to 2 and returns the same octets to the source address and port. It ignores all other
datagrams. The agent computes the RTT from its own clock as the time between sending the
request and receiving the reply with the same `probe_id`, with a timeout of 2 seconds.

The echo target is the collector host on UDP port 9514 unless configured otherwise.

## 10. Acknowledgements and Commands (OPTIONAL)

This channel is OPTIONAL. It lets a collector acknowledge a cycle and send commands to
an agent. Because commands can change device state, an agent that accepts commands MUST
follow the authentication rules at the end of this section.

An agent that supports commands MUST advertise the names of the commands it accepts to
the collector, in the optional `commands` member of its `device_identity` messages
(Section 8.2). `commands` is an array of non-empty strings, for example
`["conn_test", "reboot"]`. A collector SHOULD send an agent only commands that the agent
advertised.

An agent that sets `seq_total` on every message and sends all messages of its life from
one socket receives, from the collector, an acknowledgement for each cycle, sent from the
collector's listening port to the source address the collector saw. An agent without
`seq_total` gets none. The acknowledgement is a JSON object, not a telemetry message:

```json
{"type":"ack","ack_cycle":"<run_id>","received":[1,2,3],
 "commands":[{"id":"cmd-1","action":"conn_test","params":{"vid":522}},
             {"id":"cmd-2","action":"reboot","params":{}}]}
```

- Members are written in the order `type`, `ack_cycle`, `received`, `commands`; the
  agent's parser may use the first match.
- The acknowledgement MUST fit in one UDP datagram within the body budget of
  Section 6.2, and carries at most 8 commands; commands are dropped from the end until
  it fits.
- A command `id` has at most 48 characters and contains neither `"` nor `\`.
- Defined actions: `conn_test` (parameter `vid`, an integer 2–4094, and optional `target`) and
  `reboot`. The list is extensible only by a future revision.
- The agent reports the progress of each command in a `command_result` message
  (`command_id`, `action`, `status` = `received`, `running`, `completed` or `failed`,
  optional `error` and `result`). `conn_test_result` carries the result of a connectivity
  test started on the device itself (`test`: free-form object). Both use the light
  envelope (Section 7.9), and each is a one-datagram cycle that the collector
  acknowledges in turn.

An agent MUST ignore an acknowledgement or command whose source address and port differ
from its collector, and MUST NOT execute `reboot` unless the acknowledgement was received
over an authenticated transport (Section 6.4) or carries a valid `auth` member
(Section 14.4).

## 11. Versioning and Extensibility

### 11.1 Version number

The envelope member `v` is an integer. Version 2 is the version described here. A change
that old receivers cannot handle (a renamed or removed member, a changed meaning, a changed
unit) requires a new `v`. A collector receiving a `v` it does not support MUST drop the
message and SHOULD log it at a limited rate. Adding members, kinds and enumeration values
does not change `v`.

### 11.2 Forward compatibility

- Receivers MUST ignore unknown members at any level.
- Receivers MUST NOT fail a message because an enumeration has a value they do not know;
  they SHOULD treat it as `unknown`. Senders SHOULD only use values defined here; where a
  device has a value that fits none, the sender uses `unknown` and puts the device's own
  value in a `vendor_*` member or in `extensions`.
- Receivers MUST ignore, with a rate-limited log entry, a message whose `kind` they do not
  know. Operators therefore update collectors before agents that send new kinds.
- Senders MUST NOT omit a member that this document marks MUST.

### 11.3 Extensions

Vendor-specific data goes in the `extensions` object. Keys SHOULD be lowercase with
underscores. A vendor-specific key SHOULD be prefixed with the vendor token and an
underscore (for example `example_vendor_fan_mode`) unless it is defined in this document.
Receivers MUST NOT require any key in `extensions`. Kinds that vendors add on their own
SHOULD start with `x_` followed by the vendor token, for example `x_example_vendor_poe`,
to avoid collisions with future kinds.

### 11.4 Schema evolution

This repository maintains the canonical list of standard message kinds: the kinds in
Section 8.1 and their schemas in `schemas/`. Vendors add private kinds with the
`x_<vendor>_` prefix (Section 11.3).

JSON Schemas deliberately do not forbid additional properties. The schema files in
`schemas/` are versioned together with this document; the `$id` URIs include the major
version (`.../v2/...`). Where a schema is stricter than the text (for example it does not
yet constrain MAC address format in every kind), the text wins.

## 12. Rate Limiting and Resource Use

Agents run on equipment whose first job is forwarding. The following limits protect the
device, the network and the collector.

**Agent limits**

1. The base interval MUST NOT be below 5 seconds, and SHOULD default to 60 seconds. A
   shorter interval requested by configuration (`base`, Section 5.3) MUST be clamped.
2. Different kinds MAY be sent at different multiples of the base interval. A RECOMMENDED
   starting point: counters, state and health every cycle, identity every 60th cycle,
   `icmp_probe` every 6th, `mac_table`, `arp_table`, `neighbors`, `dhcp_leases`
   every 10th, `sfp_*` every 30th.
3. An agent MUST NOT send more than 100 datagrams per cycle, and SHOULD cap each
   list kind (for example at 4096 MAC entries) and omit the rest, setting
   `extensions.truncated` to the list of affected kinds.
4. An agent SHOULD spread the datagrams of a cycle over time (at least 2 milliseconds
   apart) rather than in one burst, and SHOULD add random jitter of up to 10 % of the base
   interval to the start of the first cycle after boot, so that a fleet restarting after a
   power cut does not synchronise.
5. A cycle that runs longer than the base interval is followed immediately by the next
   cycle; the agent MUST NOT run cycles concurrently.
6. An agent MUST NOT retry or resend a lost message. The next cycle carries the state.
7. An agent MUST NOT query DNS, probe or send to the collector more often than once per
   base interval (except the 15-second resolution retry).
8. Reading data MUST be done in a way that does not noticeably load the device. An agent
   SHOULD skip or shorten a cycle when the device CPU is persistently above 90 %.
   Implementation figures such as memory use and datagrams per cycle on a given platform are
   deliberately not specified here.

**Collector limits**

1. A collector SHOULD limit the rate it accepts per source address (RECOMMENDED: no more
   than 4 datagrams per second sustained, bursts of 128), and drop the excess.
2. A collector SHOULD bound the memory used to reassemble parts, for example by keeping at
   most 4 `run_id`s per device and discarding incomplete ones after 5 minutes.
3. A collector MUST NOT reply to datagrams that are not valid messages (to avoid being an
   amplifier), and replies (Sections 9.1 and 10) MUST NOT be larger than the request that
   caused them, except for the acknowledgement of a valid cycle.

## 13. Collector Processing Rules

1. Parse the datagram payload (Section 6.1) as a single JSON object, with integer
   members as 64-bit integers. Drop a datagram that does not parse.
2. Check `v` (Section 11.1) and `kind` (Section 11.2).
3. Attribute the message to a device (Section 14.2). Drop a message that cannot be
   attributed.
4. On **every** accepted message, update the device's `path_rtt` cache (Section 9) and
   last-seen time.
5. Process snapshot kinds per part; apply deletions only once a `run_id` is complete or
   superseded (Section 6.3).
6. Treat a decreasing counter as a reset, not as a negative rate.
7. Never trust the length or content of strings: escape on output, bound on storage.
8. Index messages by device and `kind`; correlate with `run_id`.

## 14. Security Considerations

### 14.1 Threat model

Telemetry travels from devices at the edge, possibly over the public Internet, to a
collector that feeds an operator's management system. Attackers can (a) send forged
datagrams, (b) read datagrams on path, (c) change DNS answers, (d) send floods at the
collector, (e) abuse a collector or relay as an amplifier, and (f) attack the agent
through the collector's replies. Cleartext UDP (Section 6) gives no protection against
(a)–(c) by themselves.

### 14.2 Spoofing and device identity

UDP source addresses can be forged, and `device.hostname` is attacker-controlled text.

- A collector MUST attribute a message to a device by the **source address** of the
  datagram (or the verified `auth` key or TLS client identity), checked against an
  inventory, and MUST NOT accept `device.hostname` alone as identity. When the hostname and
  inventory disagree, the collector SHOULD drop the message or flag it.
- Operators SHOULD apply ingress filtering [BCP38] on the networks the devices are in, and
  SHOULD restrict the collector's listening port to known source networks.
- The `proxy` and `relay` members are honoured only from configured proxy and relay
  addresses (Sections 7.5, 7.6); otherwise a forged datagram could claim to be any device.
  An empty list of trusted proxies or relays MUST mean "trust none".
- A collector with no inventory and no authentication accepts all data, and MUST NOT be
  exposed to untrusted networks in that mode.

### 14.3 Confidentiality and integrity in transit

Telemetry reveals topology, host addresses and, in some kinds, end-user identifiers
(Section 15). Over untrusted networks operators SHOULD use HTTPS (Section 6.5) or
DTLS (Section 6.4), with certificate validation and mutual authentication where
the platform supports it. Where a device cannot do TLS, operators SHOULD carry the traffic
over a private management network or tunnel.

Agents running a TLS or DTLS transport MUST validate the collector's certificate against
the name in `telemetry_url`, the discovery name that led to the configuration endpoint
(Section 5.4), or the static host name, and MUST NOT disable
validation by default.

### 14.4 Message authentication (`auth`)

For plain UDP, a message MAY carry an HMAC so that the collector can verify origin and
integrity without TLS:

```json
..., "auth": {"kid": "k1", "alg": "hmac-sha256", "sig": "<base64url, 43 characters>"}}
```

- `auth` MUST be the **last** member of the serialized object.
- `sig` is the base64url encoding, without padding, of HMAC-SHA-256 [RFC2104] [RFC4868]
  computed with the device's key over the message **exactly as serialized**, with the final
  member `,"auth":{…}` removed (so the signed input is a complete JSON object that ends
  with `}`). The receiver verifies over the received octets and MUST NOT re-serialize first,
  so no canonicalisation is needed.
- `kid` names a key agreed out of band. Keys MUST be per device (or per device group) and
  revocable, MUST be at least 128 bits of random data, and MUST NOT be a password.
- A collector requiring authentication MUST drop a message with a missing or invalid
  `auth`, comparing signatures in constant time.
- **Replay.** The message's `ts`, `run_id` and `seq` allow limited replay protection: a
  collector SHOULD drop a message whose `ts` differs from its own clock by more than
  5 minutes (this assumes reasonably set device clocks) and a message whose `(run_id, seq)`
  it has already seen within that window.
- The acknowledgement of Section 10 MAY carry an `auth` member computed the same way, with
  a key the agent shares with the collector.
- HMAC authenticates but does not encrypt, and a shared key in a device is exposed when the
  device is compromised. Public-key signatures, which would avoid shared keys at the cost of
  larger messages, are for future study.
- `auth` costs about 90 octets of the body budget (Section 6.2).

A reference implementation of the signing rule, and a signed example, are in
`tools/hmac_sign.py` and `examples/device_identity.signed.json`.

### 14.5 DNS

DNS answers decide where telemetry goes and how it is sent. A forged TXT record can
redirect telemetry and change the interval and the kinds an agent sends; a forged A/AAAA
answer can point the agent at a false configuration endpoint. A forged answer redirects
all telemetry of a device. Operators SHOULD sign the zone with DNSSEC and agents on platforms with a validating
resolver SHOULD require validation. Agents MUST NOT follow a target to an address in
loopback or multicast space. Where DNSSEC is not available, an operator SHOULD use
TLS/DTLS with certificate validation or `auth`, so a redirected collector can neither read
nor spoof the data.

### 14.6 Denial of service

Collectors SHOULD apply the limits of Section 12. Agents MUST NOT reply to unsolicited
packets on the telemetry socket, except by handling an acknowledgement (Section 10) from
the collector's address. The UDP echo service (Section 9.1) answers only a request with a
valid header and never with more octets than it received.

### 14.7 Agent attack surface

An agent opens no listening port. It reads from its socket only the replies to its own
echo probes and the acknowledgements of Section 10. It MUST bound the size it reads
(RECOMMENDED: 1400 octets) and parse defensively. A first-party agent MUST NOT include
secrets (passwords, keys, tokens, SNMP communities, configuration text) in any message.

### 14.8 Injection through data

Hostnames, interface aliases, DHCP client host names, SSIDs and neighbour system names are
controlled by third parties. Collectors MUST treat them as untrusted text.

## 15. Privacy Considerations

### 15.1 Personal data in telemetry

Several kinds describe the devices of end users and are likely personal data under
data-protection law such as the EU General Data Protection Regulation (Regulation (EU)
2016/679) [GDPR]:

| Kind | Identifying content |
|------|---------------------|
| `mac_table`, `mac_event` | MAC addresses, the port and VLAN they are seen on |
| `arp_table` | IP address to MAC address binding |
| `dhcp_leases`, `dhcp_binding_event` | IP, MAC, client identifier, client host name |
| `neighbors`, `lldp_neighbors` | Mostly infrastructure; may include customer equipment names |

Hostnames and SSIDs can also name a person.

### 15.2 Requirements

1. **Data minimisation.** An agent MUST let the operator switch off each kind separately.
   The client-identifying kinds in the table above (`mac_table`, `arp_table`,
   `dhcp_leases` and the related event kinds) are on by default in vendor firmware;
   operators can disable them through configuration. An agent MUST NOT send data about
   hosts it was not configured to report.
2. **Purpose and retention.** A collector operator SHOULD document the purpose for which
   these data are processed, keep them no longer than needed, and restrict access to them.
3. **Transport protection.** Kinds that carry client identifiers SHOULD be sent only over
   transports that protect confidentiality (Section 6.4) when they cross networks the
   operator does not control.
4. **Pseudonymisation.** An agent MAY offer to replace the device-specific part of a MAC
   address (the lower 24 bits) with a keyed hash, keeping the vendor prefix; no format is
   defined in this draft. An agent that does so sets `extensions.mac_pseudonymised` to
   `true`, and collectors MUST then not treat MAC addresses as real addresses.
5. **No content.** No kind carries packet payloads, URLs, DNS queries or traffic
   content, and future kinds MUST NOT either.
6. The roles of manufacturer, operator and collector provider under data-protection law
   (controller, processor) depend on the deployment and are not decided by this document.

## 16. References

### 16.1 Normative References

- [RFC768] Postel, J., "User Datagram Protocol", STD 6, RFC 768, August 1980.
- [RFC1035] Mockapetris, P., "Domain names - implementation and specification", STD 13,
  RFC 1035, November 1987.
- [RFC7766] Dickinson, J., Dickinson, S., Bellis, R., Mankin, A., Wessels, D., "DNS
  Transport over TCP - Implementation Requirements", RFC 7766, March 2016.
- [RFC2104] Krawczyk, H., Bellare, M., Canetti, R., "HMAC: Keyed-Hashing for Message
  Authentication", RFC 2104, February 1997.
- [RFC2119] Bradner, S., "Key words for use in RFCs to Indicate Requirement Levels",
  BCP 14, RFC 2119, March 1997.
- [RFC3339] Klyne, G., Newman, C., "Date and Time on the Internet: Timestamps", RFC 3339,
  July 2002.
- [RFC4868] Kelly, S., Frankel, S., "Using HMAC-SHA-256, HMAC-SHA-384, and HMAC-SHA-512 with
  IPsec", RFC 4868, May 2007.
- [RFC5952] Kawamura, S., Kawashima, M., "A Recommendation for IPv6 Address Text
  Representation", RFC 5952, August 2010.
- [RFC8174] Leiba, B., "Ambiguity of Uppercase vs Lowercase in RFC 2119 Key Words", BCP 14,
  RFC 8174, May 2017.
- [RFC8200] Deering, S., Hinden, R., "Internet Protocol, Version 6 (IPv6) Specification",
  STD 86, RFC 8200, July 2017.
- [RFC8259] Bray, T., Ed., "The JavaScript Object Notation (JSON) Data Interchange Format",
  STD 90, RFC 8259, December 2017.
- [RFC9147] Rescorla, E., Tschofenig, H., Modadugu, N., "The Datagram Transport Layer
  Security (DTLS) Protocol Version 1.3", RFC 9147, April 2022.

### 16.2 Informative References

- [BCP38] Ferguson, P., Senie, D., "Network Ingress Filtering", BCP 38, RFC 2827,
  May 2000.
- [GDPR] Regulation (EU) 2016/679 of the European Parliament and of the Council,
  27 April 2016.
- [GNMI] OpenConfig, "gRPC Network Management Interface (gNMI)", specification version
  0.11.0, 5 March 2026 (and earlier revisions).
  <https://openconfig.net/docs/gnmi/gnmi-specification/>
- [JSON-SCHEMA] Wright, A., Andrews, H., Hutton, B., Dennis, G., "JSON Schema: A Media
  Type for Describing JSON Documents", draft-bhutton-json-schema, JSON Schema 2020-12.
- [OPENCONFIG] OpenConfig, "OpenConfig YANG models".
  <https://www.openconfig.net/>
- [OTLP] OpenTelemetry, "OpenTelemetry Protocol (OTLP) Specification".
  <https://opentelemetry.io/docs/specs/otlp/>
- [RFC1191] Mogul, J., Deering, S., "Path MTU Discovery", RFC 1191, November 1990.
- [RFC3176] Phaal, P., Panchen, S., McKee, N., "InMon Corporation's sFlow: A Method for
  Monitoring Traffic in Switched and Routed Networks", RFC 3176, September 2001.
- [RFC3416] Presuhn, R., Ed., "Version 2 of the Protocol Operations for the Simple Network
  Management Protocol (SNMP)", STD 62, RFC 3416, December 2002.
- [RFC3849] Huston, G., Lord, A., Smith, P., "IPv6 Address Prefix Reserved for
  Documentation", RFC 3849, July 2004.
- [RFC3954] Claise, B., Ed., "Cisco Systems NetFlow Services Export Version 9", RFC 3954,
  October 2004.
- [RFC5424] Gerhards, R., "The Syslog Protocol", RFC 5424, March 2009.
- [RFC5737] Arkko, J., Cotton, M., Vegoda, L., "IPv4 Address Blocks Reserved for
  Documentation", RFC 5737, January 2010.
- [RFC6762] Cheshire, S., Krochmal, M., "Multicast DNS", RFC 6762, February 2013.
- [RFC7011] Claise, B., Ed., Trammell, B., Ed., Aitken, P., "Specification of the IP Flow
  Information Export (IPFIX) Protocol for the Exchange of Flow Information", STD 77,
  RFC 7011, September 2013.
- [RFC7493] Bray, T., Ed., "The I-JSON Message Format", RFC 7493, March 2015.
- [RFC8201] McCann, J., Deering, S., Mogul, J., Hinden, R., Ed., "Path MTU Discovery for
  IP version 6", STD 87, RFC 8201, July 2017.
- [RFC8639] Voit, E., Clemm, A., Gonzalez Prieto, A., Nilsen-Nygaard, E., Tripathy, A.,
  "Subscription to YANG Notifications", RFC 8639, September 2019.
- [RFC8641] Clemm, A., Voit, E., "Subscription to YANG Notifications for Datastore
  Updates", RFC 8641, September 2019.
- [RFC8899] Fairhurst, G., Jones, T., Tüxen, M., Rüngeler, I., Völker, T., "Packetization
  Layer Path MTU Discovery", RFC 8899, September 2020.
- [UDP-NOTIF] Huang-Feng, A., Francois, P., Zhou, T., Graf, T., Lucente, P., "UDP-based
  Transport for Configured Subscriptions", Work in Progress, Internet-Draft,
  draft-ietf-netconf-udp-notif-27, 17 November 2026.
  <https://datatracker.ietf.org/doc/draft-ietf-netconf-udp-notif/>

---

## Appendix A. Examples

All addresses and names are documentation values ([RFC5737], [RFC3849], `example.net`,
`example.internal`). The files in `examples/` are valid against the schemas in
`schemas/`.

### A.1 Discovery records

TXT records (primary, Section 5.2). Each record carries the compact JSON configuration;
the JSON quotes are escaped as `\"` in zone-file syntax:

```
; discovery domain example.internal
; 262 octets of compact JSON, split into two character-strings (200 + 62)
_telemetry._udp.xr-100.example-vendor.example.internal. 3600 IN TXT (
    "{\"v\":1,\"telemetry_url\":\"https://collector.example.internal/telemetry/v2\",\"base\":60,\"config_refresh\":900,\"factors\":{\"health\":1,\"if\":1,\"mac\":5,\"sfp\":5,\"identity\":60},\"if_types\":\"ether,bond\",\"if_exclude\""
    ":\"\",\"max_body\":32768,\"mtu\":1500,\"rtt_target\":\"\",\"rtt_count\":3}" )
_telemetry._udp.example-vendor.example.internal. 3600 IN TXT "{\"v\":1,\"telemetry_url\":\"udp://collector.example.internal:9514\",\"base\":60,\"mtu\":1500}"
```

The agent concatenates the two character-strings of the first record before parsing the
JSON.

A device of model `XR-100` and vendor `example-vendor` finds the first record and sends
by HTTPS POST every 60 seconds. A device of another model of the same vendor walks up to
the second record and sends cleartext JSON datagrams over UDP to port 9514.

A/AAAA fallback (Section 5.4), same names:

```
_telemetry._udp.xr-100.example-vendor.example.internal. 3600 IN A     192.0.2.10
_telemetry._udp.xr-100.example-vendor.example.internal. 3600 IN AAAA  2001:db8:10::10
```

The agent then fetches its configuration:

```
GET https://_telemetry._udp.xr-100.example-vendor.example.internal/agent/v1/config
    ?hostname=edge-rtr-01&platform=example-vendor%2Fxr-os&model=XR-100
    &serial=EX0123456789&version=1.4.2&agent=1.0.0
```

and receives the same settings as the TXT record:

```json
{"v":1,"telemetry_url":"https://collector.example.internal/telemetry/v2",
 "base":60,"config_refresh":900,
 "factors":{"health":1,"if":1,"mac":5,"sfp":5,"identity":60},
 "if_types":"ether,bond","if_exclude":"","max_body":32768,"mtu":1500,
 "rtt_target":"","rtt_count":3}
```

More discovery examples are in
`examples/discovery/`.

### A.2 UDP datagram (`device_health`)

```
{"v":2,"kind":"device_health","ts":"2026-11-26T09:00:00Z","run_id":"3f6c1d2e-8a4b-4c57-9e10-5b7d2a9c4e61","seq":2,"agent":{"name":"example-agent","version":"1.0.0"},"device":{"hostname":"edge-rtr-01","vendor":"example-vendor","model":"XR-100","serial":"EX0123456789","software":"1.4.2"},"uptime_sec":518400,"cpu_pct":7.5,"mem_pct":34.2,"temp_c":48.0}
```

### A.3 One cycle, as a sequence

```
seq=1 device_identity       (mgmt_addrs, extensions: collector_source …)
seq=2 device_health
seq=3 interface_counters    part 1 of 2
seq=4 interface_counters    part 2 of 2
seq=5 interface_state
seq=6 arp_table             (if enabled)
```

`seq_total` is 6 on every message if the agent accepts acknowledgements.

### A.4 Files

| File | Shows |
|------|-------|
| `examples/device_identity.json` | identity with management addresses, extensions and the `commands` list of an agent that accepts commands |
| `examples/device_identity.proxied-relayed.json` | `proxy` and `relay` members |
| `examples/device_identity.signed.json` and `.signed.wire.txt` | the `auth` member; the second file is the exact datagram |
| `examples/mac_table.json`, `mac_table.part-2-of-2.json` | `bind` forms, double VLAN tag, a split list |
| `examples/mac_table.bridge.json`, `mac_event.bridge.json`, `interface_state.bridge.json` | the `bridge` member on a device with several bridges |
| `examples/arp_table.json`, `dhcp_leases.json`, `neighbors.json` | host and neighbour tables |
| all other `examples/<kind>.json` | one valid message per kind |

## Appendix B. Conformance Profiles

**Minimal agent** (suitable for a first proof of concept): `device_identity`,
`interface_state`, `interface_counters`; discovery by TXT, or by A/AAAA with the
configuration endpoint only on devices that cannot perform DNS TXT lookups, or by static
configuration; start at
boot; configurable interval; path RTT optional.

**Standard agent**: Minimal plus `device_health`, `sfp_inventory`, `sfp_ddm`, `icmp_probe`.

**Hosts agent**: Standard plus `mac_table`, `arp_table`, `dhcp_leases`, `neighbors`.
Subject to Section 15.

**Switch agent**: Standard plus `vlan_table`, `lldp_neighbors`, `stp_state`, `lag_state`,
`stack_topology`, `port_violation`, `mac_event`, `dhcp_binding_event`, `dhcp_binding`,
`qos_queue_stats`.

**Collector**: accepts UDP datagrams of Section 6 (and HTTP POST if offered), every kind of Section 8.1, applies
Section 13, and answers the echo protocol if it wants agents to use `udp_echo`.

A claim of conformance names the profile and the version of this document.

[RFC5737]: https://www.rfc-editor.org/rfc/rfc5737
[RFC3849]: https://www.rfc-editor.org/rfc/rfc3849
