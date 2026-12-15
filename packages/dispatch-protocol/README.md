# cofy-dispatch-protocol

COFY's own contract for anything that speaks MQTT: relay scripts, site agents, devices with MQTT
firmware, all reached through the `cofy_broker` integration. It is small on purpose, versioned, and
scoped per community and asset so the broker can enforce who may publish what. The existing ELAN and
Shelly topics stay inside the `powermine` integration until those devices are moved over.

This package is the contract itself, transport-agnostic: topics, versioned messages, their JSON Schemas,
and the conformance suite a device driver runs against. It depends on nothing but pydantic, so a device
integration in any language can pin the schemas from `cofy.dispatch_protocol.SCHEMAS`.

## Topics

```
cofy/{community}/{asset}/lease    controller → site, retained, message expiry = lease lifetime
cofy/{community}/{asset}/state    site → controller, on every change
cofy/{community}/{asset}/status   site → controller, retained; last will carries online: false
cofy/{community}/controller       controller → sites, retained online; last will offline
```

Community and asset names are lowercase letters, digits, `-` and `_` only, and every topic is built
through `topics.py`, which checks them: a name can never inject a wildcard or an extra level into a
topic. The broker's ACLs give each asset read/write on its own subtree only — publishing into another
asset's subtree is denied (the conformance suite's broker integration tests this).

## Messages

Every message is JSON with `v: 1` and refuses unknown fields. See `messages.py` and the JSON Schemas in
`schemas.py`.

```json
{
  "v": 1,
  "seq": 4187,
  "target": { "kind": "power_limit", "percent": 0 },
  "until": "2026-11-05T14:17:00Z",
  "reason": "strategy:pv-negative-imbalance"
}
```

A lease's `target: null` is a release: the site falls back to its default state now.

## Clock and sequence semantics

- `until` is for people. A device measures a lease's expiry from the moment it received the lease, on a
  monotonic timer, never by comparing wall clocks — a site device has no trustworthy clock. The broker
  additionally expires the retained copy after the lease's lifetime, so a restart or handover leaves no
  stale command behind.
- `seq` increases strictly per asset and is allocated by the store, so a restarted dispatcher cannot
  reset it and a second writer is detectable: the fence the advisory lock cannot provide on its own.
  A site applies only a strictly higher seq; a lower or equal one is a replay and is ignored.
- Timestamps are UTC. A site carries no timestamp in its state message; the controller records when it
  observed the message.

## Liveness

Both ways, as in Sparkplug B: a site's last will tells the controller it is gone; the controller's own
retained status, with a last will of `offline`, tells every site the same about the controller. Sites
show that at once but keep their lease until it expires, so a controller restart does not toggle
anything.

## The conformance suite

`conformance.run_conformance(contract, controller=..., site=...)` runs `CHECKS` against a real site — one
built by your driver — and a controller connection:

- `lease_is_applied` — a lease's target is applied and reported
- `seq_is_a_fence` — lower and equal seqs are ignored, a higher one applies
- `expired_lease_falls_back` — the site falls back by itself when the lease expires
- `release_falls_back_immediately` — `target: null` releases at once
- `retained_lease_survives_reconnect` — a reconnecting site gets the retained lease again; its last
  will marks it offline
- `controller_will_tells_sites` — the controller's last will tells sites it is offline

`memory.py` provides an in-memory bus with retained messages, wildcards, last wills and per-client
ACLs, plus `SimulatedRelay`, the demo's device, which passes the whole suite. The `cofy_broker`
integration runs the same suite over real MQTT against its channel.
