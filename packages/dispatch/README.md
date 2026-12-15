# cofy-dispatch

The dispatch loop, host-agnostic: one `Dispatcher` per community recomputes every asset's desired
state each tick from the dispatch module's groups, the current signal values and the active
overrides, then keeps a lease alive over a `DeviceChannel` and records twins, leases and decisions
in `cofy-store`.

- **Leases** carry a store-allocated sequence number (the fence against a second writer) and an
  expiry the device enforces itself; when the dispatcher dies mid-curtailment, the asset falls back
  by itself.
- **Overrides** are requested through the community API and decided (active/rejected, with reason)
  by the loop.
- **Failure rules**: without the store a tick does not run; after a channel outage the resume is
  staggered.

The process wrapper (Postgres advisory lock, `LISTEN/NOTIFY` wake plus polling ticks, one dispatcher
per community) lives in `cofy-dispatcher`. `SimulatedChannel` is the demo's device for tests and
demos until the `cofy_broker` integration speaks MQTT.
