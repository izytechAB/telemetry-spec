# Examples

One valid message per kind, using documentation-only names and addresses
(RFC 5737 / RFC 3849 / example.net). `tools/validate.py` checks every `*.json` file against
the schema for its `kind` and against `schemas/message.schema.json`.

Files with extra meaning:

- `mac_table.part-2-of-2.json` – second part of a split list (the first is `mac_table.json`).
- `device_identity.proxied-relayed.json` – message created by a proxy and forwarded by a relay.
- `device_identity.signed.json` / `device_identity.signed.wire.txt` – the optional `auth`
  member. The `.wire.txt` file is the exact datagram. Test key (ASCII, no trailing newline):
  `example-shared-secret-do-not-use-0001`, key id `k1`. Verify with
  `python3 tools/hmac_sign.py verify keyfile < examples/device_identity.signed.wire.txt`.
- `command_result.json`, `conn_test_result.json` – light-envelope messages (`v: 3`) of the optional command channel.
- `device_identity.json` – includes `commands`, the commands an agent that supports the command channel accepts.

- `device_health.part-2-of-2.json` – second part of a split `device_health`; it shares
  `seq` with part 1, as all parts of one split message do.
- `dhcp_binding.json`, `qos_queue_stats.json`, `agent_stats.json` – kinds added in
  library versions v0.7.0, v0.11.0 and v0.12.0.
- `discovery/` – discovery records (TXT, A/AAAA) and configuration replies.
  `agent-config*.json` validate against `schemas/agent-config.schema.json`. Each TXT record
  in `discovery-zone.txt` carries the same compact JSON object; one record is split across
  two character-strings to show concatenation.

- `mac_table.bridge.json`, `mac_event.bridge.json`, `interface_state.bridge.json` – the
  optional `bridge` member, on a device with several bridges.
